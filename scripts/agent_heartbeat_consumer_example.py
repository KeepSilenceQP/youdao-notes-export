#!/usr/bin/env python3
"""Channel-neutral supervisor for Youdao export heartbeat/progress delivery.

Generic host delivery contract
==============================

This script is intentionally NOT tied to WeChat, Telegram, Slack, Discord, or
Hermes. It defines the generic contract a calling agent should follow:

1. Observe progress from one of two portable sources:
   - child stdout JSONL heartbeat when this wrapper launches the runner;
   - `progress.json` polling when the runner is already backgrounded/detached.
2. Convert key progress events into compact summaries.
3. Send summaries through a host-provided delivery sink, if available.
4. Write a delivery log that distinguishes real delivery from observation only.

Delivery discovery order:

1. `--sink-command ...` CLI argument.
2. Environment variables: `YOUDAO_EXPORT_DELIVERY_COMMAND`,
   `AGENT_DELIVERY_COMMAND`, `HERMES_DELIVERY_COMMAND`.
3. Config file key: `delivery_command`.

`delivery_required=true` can be set by `--delivery-required`, env
`YOUDAO_EXPORT_DELIVERY_REQUIRED=true` / `AGENT_DELIVERY_REQUIRED=true`, or
config key `delivery_required: true`. When required and no sink is available,
the supervisor exits before launching/polling the long task.

Important distinction:

- Runner heartbeat exists != user was notified.
- Wrapper stdout summary exists != user was notified.
- `delivered=true` only means a real host sink accepted/sent the message.
- Default stdout output is observation-only and records `delivered=false`.

Host sink command contract:

- receives the compact summary on stdin;
- exits 0 only after the host platform/agent accepted/sent the message;
- exits non-zero and writes stderr when delivery failed.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

DEFAULT_DELIVER_EVENTS = {
    "inventory-complete",
    "plan-groups-complete",
    "group-complete",
    "run-groups-complete",
    "audit-complete",
    "pause",
    "paused",
    "error",
    "process-exit",
    "progress-poll",
}
DELIVERY_ENV_KEYS = [
    "YOUDAO_EXPORT_DELIVERY_COMMAND",
    "AGENT_DELIVERY_COMMAND",
    "HERMES_DELIVERY_COMMAND",
]
DELIVERY_REQUIRED_ENV_KEYS = [
    "YOUDAO_EXPORT_DELIVERY_REQUIRED",
    "AGENT_DELIVERY_REQUIRED",
    "HERMES_DELIVERY_REQUIRED",
]


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on", "required"}


def parse_simple_config(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return {}
    p = Path(path).expanduser()
    if not p.exists():
        return {}
    data: Dict[str, Any] = {}
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if value == "":
            data[key] = None
        elif value.lower() in {"true", "false", "yes", "no", "on", "off"}:
            data[key] = parse_bool(value)
        else:
            data[key] = value
    return data


def command_from_string(value: str) -> List[str]:
    return shlex.split(value)


def resolve_delivery(cli_sink: Optional[List[str]], config: Dict[str, Any], cli_required: bool) -> Tuple[Optional[List[str]], str, bool]:
    required = cli_required
    for key in DELIVERY_REQUIRED_ENV_KEYS:
        if key in os.environ:
            required = parse_bool(os.environ.get(key))
            break
    if "delivery_required" in config and config.get("delivery_required") is not None and not cli_required:
        required = parse_bool(config.get("delivery_required"))

    if cli_sink:
        return cli_sink, "cli:--sink-command", required
    for key in DELIVERY_ENV_KEYS:
        value = os.environ.get(key)
        if value:
            return command_from_string(value), f"env:{key}", required
    value = config.get("delivery_command")
    if value:
        return command_from_string(str(value)), "config:delivery_command", required
    return None, "none", required


def load_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def progress_to_heartbeat(progress: Dict[str, Any], event: str = "progress-poll") -> Dict[str, Any]:
    h = {"type": "heartbeat", "event": event, "ts": now()}
    for key in ["run_id", "run_dir", "phase", "current_group", "groups_done", "groups_total", "items_done", "items_total", "paused", "pause_reason", "user_action_required", "last_error"]:
        if key in progress:
            h[key] = progress[key]
    if progress.get("paused"):
        h["event"] = "paused"
    return h


def heartbeat_key(h: Dict[str, Any]) -> Tuple[Any, ...]:
    return (h.get("event"), h.get("phase"), h.get("current_group"), h.get("groups_done"), h.get("groups_total"), h.get("items_done"), h.get("items_total"), h.get("paused"), h.get("pause_reason") or h.get("last_error"))


def summarize(h: Dict[str, Any]) -> str:
    event = h.get("event", "heartbeat")
    phase = h.get("phase", "-")
    run_id = h.get("run_id", "-")
    run_dir = h.get("run_dir")
    items_done = h.get("items_done")
    items_total = h.get("items_total")
    groups_done = h.get("groups_done")
    groups_total = h.get("groups_total")
    paused = h.get("paused", False)
    pause_reason = h.get("pause_reason") or h.get("user_action_required") or h.get("last_error") or h.get("error")
    counts = h.get("counts")
    status = h.get("status")
    title = h.get("title")
    parts = [f"Youdao export {run_id}: {event}", f"phase={phase}"]
    if run_dir:
        parts.append(f"run_dir={run_dir}")
    if items_done is not None and items_total is not None:
        parts.append(f"items={items_done}/{items_total}")
    if groups_done is not None and groups_total is not None:
        parts.append(f"groups={groups_done}/{groups_total}")
    if counts:
        parts.append(f"counts={counts}")
    if title or status:
        parts.append(f"last={title or '-'}:{status or '-'}")
    if paused:
        parts.append(f"PAUSED={pause_reason or 'true'}")
    return ", ".join(parts)


def should_deliver(h: Dict[str, Any], deliver_events: Set[str], deliver_items: bool) -> bool:
    event = str(h.get("event", ""))
    if event == "item-complete" and deliver_items:
        return True
    if event in deliver_events:
        return True
    if h.get("paused") or event in {"pause", "paused", "error"}:
        return True
    return False


def append_delivery_log(path: Optional[Path], heartbeat: Dict[str, Any], summary: str, sink: str, delivered: bool, error: Optional[str], sink_source: str) -> None:
    if not path:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"recorded_at": now(), "sink": sink, "sink_source": sink_source, "delivered": delivered, "error": error, "summary": summary, "heartbeat": heartbeat}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def deliver(summary: str, sink_command: Optional[List[str]], sink_source: str, stdout_is_delivery: bool) -> Tuple[str, bool, Optional[str]]:
    if sink_command:
        try:
            proc = subprocess.run(sink_command, input=summary + "\n", text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        except Exception as exc:  # noqa: BLE001
            return ("sink-command", False, repr(exc))
        if proc.returncode == 0:
            return ("sink-command", True, None)
        err = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()
        return ("sink-command", False, err[:500])
    print(summary, flush=True)
    if stdout_is_delivery:
        return ("stdout", True, None)
    return ("stdout", False, "stdout_observed_only_not_user_visible_delivery")


def deliver_if_needed(h: Dict[str, Any], delivery_log: Optional[Path], deliver_events: Set[str], deliver_items: bool, sink_command: Optional[List[str]], sink_source: str, stdout_is_delivery: bool) -> None:
    if not should_deliver(h, deliver_events, deliver_items):
        return
    summary = summarize(h)
    sink, ok, err = deliver(summary, sink_command, sink_source, stdout_is_delivery)
    append_delivery_log(delivery_log, h, summary, sink, ok, err, sink_source)


def run_and_consume(cmd: List[str], delivery_log: Optional[Path], deliver_events: Set[str], deliver_items: bool, sink_command: Optional[List[str]], sink_source: str, stdout_is_delivery: bool) -> int:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    assert proc.stdout is not None
    last_heartbeat: Optional[Dict[str, Any]] = None
    for line in proc.stdout:
        line = line.rstrip("\n")
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            print(line, flush=True)
            continue
        if isinstance(obj, dict) and obj.get("type") == "heartbeat":
            last_heartbeat = obj
            deliver_if_needed(obj, delivery_log, deliver_events, deliver_items, sink_command, sink_source, stdout_is_delivery)
        else:
            print(line, flush=True)
    code = proc.wait()
    exit_h = {"type": "heartbeat", "event": "process-exit", "phase": "process-exit", "exit_code": code, "run_id": (last_heartbeat or {}).get("run_id"), "run_dir": (last_heartbeat or {}).get("run_dir"), "items_done": (last_heartbeat or {}).get("items_done"), "items_total": (last_heartbeat or {}).get("items_total"), "groups_done": (last_heartbeat or {}).get("groups_done"), "groups_total": (last_heartbeat or {}).get("groups_total"), "paused": code != 0, "ts": now()}
    deliver_if_needed(exit_h, delivery_log, deliver_events, True, sink_command, sink_source, stdout_is_delivery)
    return code


def poll_progress(progress_path: Path, delivery_log: Optional[Path], deliver_events: Set[str], sink_command: Optional[List[str]], sink_source: str, stdout_is_delivery: bool, interval: float, max_polls: Optional[int], stop_when_terminal: bool) -> int:
    seen: Optional[Tuple[Any, ...]] = None
    polls = 0
    while True:
        progress = load_json(progress_path)
        if progress is None:
            h = {"type": "heartbeat", "event": "error", "phase": "progress-poll", "error": f"cannot_read_progress:{progress_path}", "paused": True, "ts": now()}
        else:
            h = progress_to_heartbeat(progress)
        key = heartbeat_key(h)
        if key != seen:
            seen = key
            deliver_if_needed(h, delivery_log, deliver_events, True, sink_command, sink_source, stdout_is_delivery)
        polls += 1
        if h.get("paused"):
            return 3
        if stop_when_terminal:
            phase = h.get("phase")
            done_items = h.get("items_done") is not None and h.get("items_total") is not None and h.get("items_done") == h.get("items_total")
            done_groups = h.get("groups_done") is not None and h.get("groups_total") is not None and h.get("groups_done") == h.get("groups_total")
            if phase in {"run-groups-complete", "audit-complete", "completed", "audit"} or (done_items and done_groups):
                complete = dict(h)
                complete["event"] = "process-exit"
                complete["phase"] = "progress-poll"
                complete["exit_code"] = 0
                deliver_if_needed(complete, delivery_log, deliver_events, True, sink_command, sink_source, stdout_is_delivery)
                return 0
        if max_polls is not None and polls >= max_polls:
            return 0
        time.sleep(interval)


def parse_events(value: str) -> Set[str]:
    if not value:
        return set(DEFAULT_DELIVER_EVENTS)
    return {x.strip() for x in value.split(",") if x.strip()}


def main() -> int:
    parser = argparse.ArgumentParser(description="Consume Youdao export heartbeat or poll progress.json and deliver summaries through a host sink.")
    parser.add_argument("--config", help="Optional config file containing delivery_command and delivery_required.")
    parser.add_argument("--check-delivery", action="store_true", help="Print delivery discovery status as JSON and exit. Does not send a message.")
    parser.add_argument("--delivery-required", action="store_true", help="Fail closed when no real delivery sink is configured.")
    parser.add_argument("--delivery-log", help="Write heartbeat delivery attempts as JSONL for verification.")
    parser.add_argument("--sink-command", nargs="+", help="Command that receives each summary on stdin and exits 0 only after real user-visible delivery succeeds.")
    parser.add_argument("--stdout-is-delivery", action="store_true", help="Treat stdout as delivered=true. Use only for local CLI users directly watching this terminal; do not use for chat/agent platform delivery.")
    parser.add_argument("--deliver-events", default=",".join(sorted(DEFAULT_DELIVER_EVENTS)), help="Comma-separated heartbeat events to deliver.")
    parser.add_argument("--deliver-items", action="store_true", help="Also deliver every item-complete event. Default is off to reduce noise.")
    parser.add_argument("--poll-progress", help="Poll an existing run's progress.json instead of launching a child command. Use this for background/detached runners.")
    parser.add_argument("--poll-interval", type=float, default=10.0, help="Polling interval in seconds for --poll-progress.")
    parser.add_argument("--max-polls", type=int, help="Maximum poll iterations for --poll-progress; omit to keep watching until terminal/paused.")
    parser.add_argument("--no-stop-when-terminal", action="store_true", help="In polling mode, do not exit automatically when progress appears complete.")
    parser.add_argument("cmd", nargs=argparse.REMAINDER, help="Command to run after -- when not using --poll-progress.")
    args = parser.parse_args()

    config = parse_simple_config(args.config)
    sink_command, sink_source, delivery_required = resolve_delivery(args.sink_command, config, args.delivery_required)
    status = {
        "delivery_available": bool(sink_command),
        "delivery_required": delivery_required,
        "source": sink_source,
        "command": sink_command,
        "env_keys": DELIVERY_ENV_KEYS,
        "required_env_keys": DELIVERY_REQUIRED_ENV_KEYS,
    }
    if args.check_delivery:
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0 if sink_command or not delivery_required else 2
    if delivery_required and not sink_command:
        print(json.dumps({**status, "error": "delivery_required_but_no_sink_configured"}, ensure_ascii=False), file=sys.stderr)
        return 2

    delivery_log = Path(args.delivery_log) if args.delivery_log else None
    deliver_events = parse_events(args.deliver_events)
    if args.poll_progress:
        return poll_progress(Path(args.poll_progress), delivery_log, deliver_events, sink_command, sink_source, args.stdout_is_delivery, args.poll_interval, args.max_polls, not args.no_stop_when_terminal)
    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.error("provide a command after -- or use --poll-progress")
    return run_and_consume(cmd, delivery_log, deliver_events, args.deliver_items, sink_command, sink_source, args.stdout_is_delivery)


if __name__ == "__main__":
    raise SystemExit(main())
