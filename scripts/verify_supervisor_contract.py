#!/usr/bin/env python3
"""Verify the generic calling-agent supervisor contract without cloud mutation.

This deterministic probe exercises:

1. foreground child stdout heartbeat consumption;
2. stdout-only observation recorded as delivered=false;
3. successful host sink recorded as delivered=true;
4. failing host sink recorded as delivered=false with error;
5. detached/background style progress.json polling;
6. host delivery discovery from environment/config;
7. delivery_required fail-closed behavior before launching a child command.

Run from the skill root:

  python3 scripts/verify_supervisor_contract.py

It creates only temporary files under /tmp and does not access Youdao Cloud Notes.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "scripts" / "agent_heartbeat_consumer_example.py"


def run(cmd: List[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, **kwargs)


def read_jsonl(path: Path) -> List[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def assert_all(rows: List[dict], key: str, expected) -> None:
    values = [row[key] for row in rows]
    if values != [expected] * len(rows):
        raise AssertionError(f"expected all {key}={expected!r}, got {values!r}")


def assert_contains_error(rows: List[dict], needle: str) -> None:
    errors = [str(row.get("error")) for row in rows]
    if not any(needle in err for err in errors):
        raise AssertionError(f"expected error containing {needle!r}, got {errors!r}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="youdao_supervisor_verify_") as td:
        work = Path(td)
        fake = work / "fake_heartbeat.py"
        fake.write_text(
            "import json\n"
            "for obj in [\n"
            " {'type':'heartbeat','event':'group-complete','phase':'run-groups','run_id':'fake','run_dir':'/tmp/fake','items_done':1,'items_total':2,'groups_done':1,'groups_total':2,'paused':False},\n"
            " {'type':'heartbeat','event':'run-groups-complete','phase':'run-groups','run_id':'fake','run_dir':'/tmp/fake','items_done':2,'items_total':2,'groups_done':2,'groups_total':2,'paused':False},\n"
            "]:\n print(json.dumps(obj), flush=True)\n",
            encoding="utf-8",
        )
        sink_ok = work / "sink_ok.sh"
        sink_ok.write_text("#!/bin/sh\ncat >> \"$SUPERVISOR_SINK_OUT\"\nexit 0\n", encoding="utf-8")
        sink_fail = work / "sink_fail.sh"
        sink_fail.write_text("#!/bin/sh\necho simulated host delivery failure >&2\nexit 42\n", encoding="utf-8")
        should_not_run = work / "should_not_run.sh"
        should_not_run.write_text("#!/bin/sh\necho launched > \"$SUPERVISOR_SHOULD_NOT_RUN\"\nexit 0\n", encoding="utf-8")
        for p in [sink_ok, sink_fail, should_not_run]:
            p.chmod(0o755)

        env = dict(
            os.environ,
            SUPERVISOR_SINK_OUT=str(work / "sink_received.txt"),
            SUPERVISOR_SHOULD_NOT_RUN=str(work / "should_not_run_marker"),
        )
        for key in [
            "YOUDAO_EXPORT_DELIVERY_COMMAND",
            "AGENT_DELIVERY_COMMAND",
            "HERMES_DELIVERY_COMMAND",
            "YOUDAO_EXPORT_DELIVERY_REQUIRED",
            "AGENT_DELIVERY_REQUIRED",
            "HERMES_DELIVERY_REQUIRED",
        ]:
            env.pop(key, None)

        pyc = run([sys.executable, "-m", "py_compile", str(WRAPPER)], env=env)
        if pyc.returncode != 0:
            raise SystemExit(pyc.stderr or pyc.stdout)

        cases: Dict[str, List[dict]] = {}
        cmds = {
            "child_stdout": [sys.executable, str(WRAPPER), "--delivery-log", str(work / "child_stdout.jsonl"), "--", sys.executable, str(fake)],
            "child_sink_ok": [sys.executable, str(WRAPPER), "--sink-command", str(sink_ok), "--delivery-log", str(work / "child_sink_ok.jsonl"), "--", sys.executable, str(fake)],
            "child_sink_fail": [sys.executable, str(WRAPPER), "--sink-command", str(sink_fail), "--delivery-log", str(work / "child_sink_fail.jsonl"), "--", sys.executable, str(fake)],
        }
        for name, cmd in cmds.items():
            proc = run(cmd, env=env)
            if proc.returncode != 0:
                raise AssertionError(f"{name} returned {proc.returncode}: {proc.stderr or proc.stdout}")
            cases[name] = read_jsonl(work / f"{name}.jsonl")

        progress = work / "progress.json"
        progress.write_text(json.dumps({"run_id":"fake_poll","run_dir":str(work),"phase":"run-groups","items_done":2,"items_total":2,"groups_done":2,"groups_total":2,"paused":False}), encoding="utf-8")
        for name, extra in {
            "poll_stdout": [],
            "poll_sink_ok": ["--sink-command", str(sink_ok)],
        }.items():
            cmd = [sys.executable, str(WRAPPER), "--poll-progress", str(progress), "--poll-interval", "0.1", "--max-polls", "1"] + extra + ["--delivery-log", str(work / f"{name}.jsonl")]
            proc = run(cmd, env=env)
            if proc.returncode != 0:
                raise AssertionError(f"{name} returned {proc.returncode}: {proc.stderr or proc.stdout}")
            cases[name] = read_jsonl(work / f"{name}.jsonl")

        # Delivery discovery: env sink.
        env_sink = dict(env, AGENT_DELIVERY_COMMAND=str(sink_ok))
        check_env = run([sys.executable, str(WRAPPER), "--check-delivery"], env=env_sink)
        if check_env.returncode != 0:
            raise AssertionError(check_env.stderr or check_env.stdout)
        check_env_json = json.loads(check_env.stdout)
        if check_env_json.get("source") != "env:AGENT_DELIVERY_COMMAND" or not check_env_json.get("delivery_available"):
            raise AssertionError(f"bad env discovery: {check_env_json}")
        proc = run([sys.executable, str(WRAPPER), "--delivery-log", str(work / "env_sink.jsonl"), "--", sys.executable, str(fake)], env=env_sink)
        if proc.returncode != 0:
            raise AssertionError(proc.stderr or proc.stdout)
        cases["env_sink"] = read_jsonl(work / "env_sink.jsonl")

        # Delivery discovery: config sink + required.
        config = work / "config.yaml"
        config.write_text(f"delivery_command: {sink_ok}\ndelivery_required: true\n", encoding="utf-8")
        check_config = run([sys.executable, str(WRAPPER), "--config", str(config), "--check-delivery"], env=env)
        if check_config.returncode != 0:
            raise AssertionError(check_config.stderr or check_config.stdout)
        check_config_json = json.loads(check_config.stdout)
        if check_config_json.get("source") != "config:delivery_command" or not check_config_json.get("delivery_required"):
            raise AssertionError(f"bad config discovery: {check_config_json}")
        proc = run([sys.executable, str(WRAPPER), "--config", str(config), "--delivery-log", str(work / "config_sink.jsonl"), "--", sys.executable, str(fake)], env=env)
        if proc.returncode != 0:
            raise AssertionError(proc.stderr or proc.stdout)
        cases["config_sink"] = read_jsonl(work / "config_sink.jsonl")

        # Fail closed: no sink + delivery required must not launch child.
        fail_closed = run([sys.executable, str(WRAPPER), "--delivery-required", "--", str(should_not_run)], env=env)
        if fail_closed.returncode != 2:
            raise AssertionError(f"expected fail-closed exit 2, got {fail_closed.returncode}: {fail_closed.stderr or fail_closed.stdout}")
        if (work / "should_not_run_marker").exists():
            raise AssertionError("delivery_required fail-closed still launched child command")

        # Assertions.
        assert_all(cases["child_stdout"], "delivered", False)
        assert_all(cases["child_sink_ok"], "delivered", True)
        assert_all(cases["child_sink_fail"], "delivered", False)
        assert_contains_error(cases["child_sink_fail"], "simulated host delivery failure")
        assert_all(cases["poll_stdout"], "delivered", False)
        assert_all(cases["poll_sink_ok"], "delivered", True)
        assert_all(cases["env_sink"], "delivered", True)
        assert_all(cases["config_sink"], "delivered", True)
        if {row.get("sink_source") for row in cases["env_sink"]} != {"env:AGENT_DELIVERY_COMMAND"}:
            raise AssertionError("env sink source not recorded correctly")
        if {row.get("sink_source") for row in cases["config_sink"]} != {"config:delivery_command"}:
            raise AssertionError("config sink source not recorded correctly")

        summary = {
            name: {
                "rows": len(rows),
                "events": [r["heartbeat"].get("event") for r in rows],
                "delivered": [r["delivered"] for r in rows],
                "sink_sources": sorted({str(r.get("sink_source")) for r in rows}),
                "sinks": sorted({r["sink"] for r in rows}),
                "errors": sorted({str(r["error"]) for r in rows}),
            }
            for name, rows in cases.items()
        }
        summary["check_env"] = check_env_json
        summary["check_config"] = check_config_json
        summary["fail_closed_exit"] = fail_closed.returncode
        summary["fail_closed_child_launched"] = (work / "should_not_run_marker").exists()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
