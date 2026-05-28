#!/usr/bin/env python3
"""Unified Youdao Notes export runner.

This is a first runnable reference orchestration entry aligned with the
`youdao-notes-export` skill. It is deliberately safe by default: all cloud
mutations require --allow-cloud-mutation.

The first version provides the durable run layout, grouping, progress, health,
inventory, audit, cleanup planning, and verified browser-upgrade integration.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover
    yaml = None

DEFAULT_CONFIG = {
    "python_bin": "python3",
    "cli_path": "youdaonote",
    "output_root": "./runs",
    "browser_profile_dir": "~/.youdao-notes-export/browser-profile",
    "batch_size": 10,
    "inventory_max_attempts": 3,
    "inventory_retry_delay_seconds": 30,
    "inventory_heartbeat_seconds": 600,
    "allow_cloud_mutation": False,
    "sensitive_keywords": ["密码", "口令", "账号", "账户", "帐号", "身份证", "银行卡", "token", "secret", "credential", "password", "passwd"],
    "attachment_extensions": [".pdf", ".doc", ".docx", ".jpg", ".jpeg", ".png", ".zip", ".xlsx", ".pptx"],
}

TERMINAL_STATUSES = {
    "direct_read_success", "readable_empty", "upgrade_success", "already_converted_readable",
    "skipped_sensitive_metadata_only", "skipped_non_note_attachment", "skipped_media_or_photo_library",
    "source_note_unavailable", "manual_review_page_target_mismatch", "manual_review_name_conflict",
    "failed_retryable",
}

SUFFIX_RE = re.compile(r"^(?P<base>.+)\((?P<n>\d+)\)(?P<ext>\.[^.]+)$")


def now() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def parse_scalar(value: str) -> Any:
    value = value.strip()
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if value.lower() in {"null", "none"}:
        return None
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    return value


def parse_simple_yaml(text: str) -> Dict[str, Any]:
    """Tiny YAML subset parser for portable example configs when PyYAML is absent.

    Supports top-level scalars, top-level lists, and one-level nested maps. It is
    intentionally small; install PyYAML for full YAML syntax.
    """
    data: Dict[str, Any] = {}
    current_key: Optional[str] = None
    current_container: Optional[Any] = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0 and ":" in stripped:
            key, value = stripped.split(":", 1)
            key = key.strip()
            value = value.strip()
            if value:
                data[key] = parse_scalar(value)
                current_key = None
                current_container = None
            else:
                current_key = key
                current_container = []
                data[key] = current_container
            continue
        if current_key is None:
            continue
        if stripped.startswith("- "):
            if not isinstance(current_container, list):
                current_container = []
                data[current_key] = current_container
            current_container.append(parse_scalar(stripped[2:]))
        elif ":" in stripped:
            if not isinstance(current_container, dict):
                current_container = {}
                data[current_key] = current_container
            key, value = stripped.split(":", 1)
            current_container[key.strip()] = parse_scalar(value.strip())
    return data


ENV_CONFIG_MAP = {
    "YOUDAO_EXPORT_PYTHON_BIN": "python_bin",
    "YOUDAO_EXPORT_CLI": "cli_path",
    "YOUDAO_EXPORT_OUTPUT_ROOT": "output_root",
    "YOUDAO_EXPORT_BROWSER_PROFILE_DIR": "browser_profile_dir",
    "YOUDAO_EXPORT_BATCH_SIZE": "batch_size",
    "YOUDAO_EXPORT_INVENTORY_MAX_ATTEMPTS": "inventory_max_attempts",
    "YOUDAO_EXPORT_INVENTORY_RETRY_DELAY_SECONDS": "inventory_retry_delay_seconds",
    "YOUDAO_EXPORT_INVENTORY_HEARTBEAT_SECONDS": "inventory_heartbeat_seconds",
}


def apply_env_overrides(cfg: Dict[str, Any]) -> None:
    """Apply portable YOUDAO_EXPORT_* overrides.

    The skill does not install dependencies or mutate shell profiles. Operators can
    inject environment-specific paths through these variables, config files, or CLI
    flags/wrappers.
    """
    for env_name, key in ENV_CONFIG_MAP.items():
        value = os.environ.get(env_name)
        if value is None or value == "":
            continue
        if key in {"batch_size", "inventory_max_attempts", "inventory_retry_delay_seconds", "inventory_heartbeat_seconds"}:
            cfg[key] = int(value)
        else:
            cfg[key] = value


def load_config(path: Optional[str]) -> Dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if path:
        p = Path(path).expanduser()
        if p.exists():
            text = p.read_text(encoding="utf-8")
            if p.suffix in {".yaml", ".yml"}:
                data = yaml.safe_load(text) if yaml else parse_simple_yaml(text)
                data = data or {}
            else:
                data = json.loads(text)
            cfg.update(data)
    apply_env_overrides(cfg)
    cfg["browser_profile_dir"] = os.path.expanduser(str(cfg.get("browser_profile_dir")))
    cfg["output_root"] = os.path.expanduser(str(cfg.get("output_root")))
    cfg["python_bin"] = os.path.expanduser(str(cfg.get("python_bin") or "python3"))
    cfg["cli_path"] = os.path.expanduser(str(cfg.get("cli_path") or "youdaonote"))
    return cfg


def redact_config(value: Any) -> Any:
    """Return a copy safe to persist in run artifacts.

    Config files may contain credentials. Keep shape/defaults for reproducibility,
    but redact sensitive-looking keys before writing config.resolved.json.
    """
    sensitive_key = re.compile(r"(token|secret|password|passwd|credential|cookie|api[_-]?key|access[_-]?key|auth)", re.I)
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for k, v in value.items():
            out[k] = "[REDACTED]" if sensitive_key.search(str(k)) else redact_config(v)
        return out
    if isinstance(value, list):
        return [redact_config(v) for v in value]
    return value


def run_cmd(args: List[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)


def is_service_unavailable_output(text: str) -> bool:
    """Return True only for explicit service-unavailable failures.

    Do not fail closed merely because the raw output contains the substring
    "503": normal Youdao fileIds or parentIds can contain those digits.
    """
    patterns = [
        r"SSE error",
        r"Non-200 status code\s*\(?503\)?",
        r"Service Unavailable",
        r"HTTP\s*503",
        r"status code\s*503",
        r"\b503\s+Service Unavailable\b",
    ]
    return any(re.search(p, text, re.I) for p in patterns)


def parse_search_output(text: str) -> List[Dict[str, Any]]:
    """Parse human-readable `youdaonote search` output.

    Expected lines look like:
      📄 <fileId>\t<title>
      📁 <fileId>\t<folder>
    """
    rows: List[Dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] not in {"📄", "📁"}:
            continue
        kind = line[0]
        rest = line[1:].strip()
        if "\t" in rest:
            fid, title = rest.split("\t", 1)
        else:
            parts = rest.split(maxsplit=1)
            if len(parts) != 2:
                continue
            fid, title = parts
        rows.append({
            "fileId": fid.strip(),
            "title": title.strip(),
            "path": title.strip(),
            "parentId": None,
            "dir": kind == "📁",
            "source": "search",
        })
    return rows


def ensure_run_dir(cfg: Dict[str, Any], run_id: Optional[str] = None) -> Path:
    root = Path(cfg["output_root"]).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    if run_id:
        run_dir = root / run_id
    else:
        run_dir = root / ("youdao_export_" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    for sub in ["groups", "group_results", "group_summaries", "failures", "actions", "exports", "logs"]:
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    (run_dir / "config.resolved.json").write_text(json.dumps(redact_config(cfg), ensure_ascii=False, indent=2), encoding="utf-8")
    return run_dir


def safe_file_id(file_id: str) -> str:
    return re.sub(r"[^0-9A-Za-z_.-]+", "_", file_id or "")[:160] or "unknown"


def same_executable(a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b:
        return False
    try:
        ar = shutil.which(a) or a
        br = shutil.which(b) or b
        return Path(ar).expanduser().resolve() == Path(br).expanduser().resolve()
    except Exception:
        return str(a) == str(b)


def preflight_playwright(python_bin: Optional[str] = None) -> Optional[str]:
    py = python_bin or sys.executable
    script = """
import sys
try:
    from playwright.sync_api import sync_playwright
except Exception as e:
    print(f'Playwright import failed for {sys.executable}: {e}')
    raise SystemExit(10)
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        browser.close()
except Exception as e:
    print(f'Playwright Chromium launch failed for {sys.executable}: {e}')
    raise SystemExit(11)
""".strip()
    try:
        cp = run_cmd([py, "-c", script], timeout=120)
    except FileNotFoundError:
        return f"Python interpreter not found: {py}. Set YOUDAO_EXPORT_PYTHON_BIN or config python_bin to a Python 3.9+ interpreter."
    except subprocess.TimeoutExpired as e:
        return f"Playwright preflight timed out for {py}: {e}"
    if cp.returncode == 0:
        return None
    install_hint = (
        "Install dependencies explicitly; this skill will not install them automatically. "
        f"Example: {py} -m pip install playwright && {py} -m playwright install chromium. "
        "Then set YOUDAO_EXPORT_PYTHON_BIN or config python_bin if needed."
    )
    return f"{(cp.stdout or '').strip()} {install_hint}".strip()


def delegate_to_python_bin_if_needed(args: argparse.Namespace, cfg: Dict[str, Any], reason: str) -> Optional[int]:
    """Re-exec this command with configured python_bin when Playwright work is required.

    Some agents launch the runner with their own Python while Playwright is installed
    in a separate configured interpreter. The portable contract is that
    python_bin/YOUDAO_EXPORT_PYTHON_BIN owns browser automation, so commands that
    import Playwright must transfer to that interpreter before doing the work.
    """
    target = str(cfg.get("python_bin") or "python3")
    if os.environ.get("YOUDAO_EXPORT_PYTHON_BIN_DELEGATED") == target:
        return None
    if same_executable(target, sys.executable):
        return None
    cmd = [target, __file__, args.command]
    if args.config:
        cmd += ["--config", args.config]
    if args.run_id:
        cmd += ["--run-id", args.run_id]
    if args.run_dir:
        cmd += ["--run-dir", args.run_dir]
    if args.inventory:
        cmd += ["--inventory", args.inventory]
    if args.batch_size is not None:
        cmd += ["--batch-size", str(args.batch_size)]
    if args.search_keyword:
        cmd += ["--search-keyword", args.search_keyword]
    if args.title_regex:
        cmd += ["--title-regex", args.title_regex]
    if args.allow_cloud_mutation:
        cmd.append("--allow-cloud-mutation")
    if args.background:
        cmd.append("--background")
    if args.dry_run:
        cmd.append("--dry-run")
    print(json.dumps({"type": "python_bin-delegate", "reason": reason, "from": sys.executable, "to": target, "cmd": cmd}, ensure_ascii=False), flush=True)
    env = os.environ.copy()
    env["YOUDAO_EXPORT_PYTHON_BIN_DELEGATED"] = target
    cp = subprocess.run(cmd, env=env)
    return cp.returncode


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def update_progress(run_dir: Path, **kw: Any) -> None:
    p = run_dir / "progress.json"
    data: Dict[str, Any] = {}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {"progress_parse_error": True}
    clear_keys = kw.pop("clear_keys", []) or []
    for key in clear_keys:
        data.pop(key, None)
    data.update(kw)
    data["last_update"] = now()
    write_json(p, data)


def emit_heartbeat(run_dir: Path, event: str, **fields: Any) -> None:
    """Emit one channel-neutral JSONL progress message to stdout.

    Calling agents can parse these lines and forward compact updates to any
    platform (WeChat, Telegram, Slack, terminal, cron logs, etc.). Keep this
    function free of platform-specific delivery code.
    """
    row: Dict[str, Any] = {
        "type": "heartbeat",
        "event": event,
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "ts": now(),
    }
    row.update(fields)
    print(json.dumps(row, ensure_ascii=False, default=str), flush=True)


class BrowserLoginRequiredError(Exception):
    """Raised when the persistent browser profile is not logged into Youdao."""

    def __init__(self, detail: Any):
        super().__init__("browser_login_required")
        self.detail = detail


class InventoryAttemptError(Exception):
    def __init__(self, reason: str, detail: str = "", user_action_required: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail
        self.user_action_required = user_action_required


def is_user_action_required_inventory_error(text: str) -> bool:
    patterns = [
        r"not\s+logged\s+in",
        r"login\s+required",
        r"unauthorized",
        r"forbidden",
        r"token\s+(expired|invalid)",
        r"认证失败",
        r"登录",
        r"未授权",
        r"权限",
    ]
    return any(re.search(p, text or "", re.I) for p in patterns)


def health(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    cli = cfg["cli_path"]
    python_bin = str(cfg.get("python_bin") or "python3")
    print("Dependency model: this skill checks dependencies but does not install them automatically.")
    print(f"Python bin: {python_bin}")
    py_found = shutil.which(python_bin) or (python_bin if Path(python_bin).exists() else None)
    if not py_found:
        print("ERROR: Python interpreter not found. Set YOUDAO_EXPORT_PYTHON_BIN or config python_bin.")
        return 2
    print(f"Python resolved: {py_found}")
    if not args.dry_run:
        py_err = preflight_playwright(python_bin)
        if py_err:
            print(f"ERROR: {py_err}")
            return 2
        print("Playwright preflight: ok")
    else:
        print("Playwright preflight: skipped by --dry-run")
    print(f"CLI: {cli}")
    found = shutil.which(cli) or (cli if Path(cli).exists() else None)
    if not found:
        print("ERROR: youdaonote CLI not found. Set YOUDAO_EXPORT_CLI or config cli_path.")
        return 2
    print(f"CLI resolved: {found}")
    if args.dry_run:
        print("dry-run: not calling remote check")
        return 0
    cp = run_cmd([cli, "check"], timeout=60)
    print(cp.stdout.strip())
    return cp.returncode


def classify_item(item: Dict[str, Any], cfg: Dict[str, Any]) -> str:
    title = str(item.get("title") or item.get("name") or "")
    path = str(item.get("path") or "")
    lower = title.lower()
    ext = Path(title).suffix.lower()
    hay = (title + " " + path).lower()
    for kw in cfg.get("sensitive_keywords", []):
        if str(kw).lower() in hay:
            return "sensitive_metadata_only"
    if ext in set(cfg.get("attachment_extensions", [])):
        return "non_note_attachment"
    if any(k in hay for k in ["照片", "图片库", "photo", "image library"]):
        return "media_or_photo_library"
    if ext == ".note" or title.endswith(".note"):
        return "note_candidate"
    return "unknown_or_non_note"


def plan_groups(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    run_dir = Path(args.run_dir).expanduser() if args.run_dir else ensure_run_dir(cfg, args.run_id)
    for sub in ["groups", "group_results", "group_summaries", "failures", "actions", "exports", "logs"]:
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    inv = Path(args.inventory).expanduser() if args.inventory else run_dir / "inventory.jsonl"
    if not inv.exists():
        print(f"ERROR: inventory not found: {inv}")
        print("Run `youdao_export_all.py inventory --config ...` first, or provide --inventory inventory.jsonl.")
        return 2
    items: List[Dict[str, Any]] = []
    for line in inv.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        row["classification"] = classify_item(row, cfg)
        items.append(row)
    batch = int(args.batch_size or cfg.get("batch_size") or 10)
    for i in range(0, len(items), batch):
        gid = f"group_{i//batch+1:03d}"
        write_json(run_dir / "groups" / f"{gid}.json", {"group_id": gid, "created_at": now(), "items": items[i:i+batch]})
    groups_total = (len(items)+batch-1)//batch
    update_progress(run_dir, run_id=run_dir.name, phase="plan-groups", groups_total=groups_total, items_total=len(items), items_done=0, paused=False)
    emit_heartbeat(run_dir, "plan-groups-complete", phase="plan-groups", groups_total=groups_total, items_total=len(items), batch_size=batch, paused=False)
    print(str(run_dir))
    return 0


def read_note(cli: str, file_id: str) -> Dict[str, Any]:
    cp = run_cmd([cli, "read", file_id], timeout=120)
    out = cp.stdout or ""
    ok = cp.returncode == 0 and "获取笔记内容失败" not in out
    return {"ok": ok, "exit_code": cp.returncode, "text": out, "chars": len(out), "readable_empty": ok and len(out) == 0}


def process_item(item: Dict[str, Any], cfg: Dict[str, Any], run_dir: Path, allow_mutation: bool) -> Dict[str, Any]:
    cli = cfg["cli_path"]
    cls = item.get("classification") or classify_item(item, cfg)
    base = {"fileId": item.get("fileId"), "title": item.get("title") or item.get("name"), "path": item.get("path"), "parentId": item.get("parentId"), "classification": cls, "timestamp": now()}
    if cls == "sensitive_metadata_only":
        return {**base, "status": "skipped_sensitive_metadata_only"}
    if cls == "non_note_attachment":
        return {**base, "status": "skipped_non_note_attachment"}
    if cls == "media_or_photo_library":
        return {**base, "status": "skipped_media_or_photo_library"}
    fid = str(item.get("fileId") or "")
    if not fid:
        return {**base, "status": "failed_retryable", "error": "missing_fileId"}
    rr = read_note(cli, fid)
    if rr["ok"]:
        status = "readable_empty" if rr["readable_empty"] else "direct_read_success"
        if status == "direct_read_success":
            out_path = run_dir / "exports" / f"{safe_file_id(fid)}.txt"
            out_path.write_text(rr["text"], encoding="utf-8")
            return {**base, "status": status, "chars": rr["chars"], "export_path": str(out_path)}
        return {**base, "status": status, "chars": 0}
    if cls == "note_candidate":
        if not allow_mutation:
            return {**base, "status": "failed_retryable", "error": "legacy_note_upgrade_required_but_mutation_disabled"}
        from importlib import util
        from playwright.async_api import async_playwright
        engine_path = Path(__file__).with_name('youdao_browser_upgrade.py')
        spec = util.spec_from_file_location('youdao_browser_upgrade', engine_path)
        engine = util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(engine)  # type: ignore[union-attr]
        engine.CLI = cli
        engine.PROFILE_DIR = Path(cfg['browser_profile_dir']).expanduser()
        engine.OUT_BASE = run_dir
        engine.RAW_DIR = run_dir / 'exports'
        engine.SHOT_DIR = run_dir / 'screenshots'
        engine.LEDGER = run_dir / 'actions' / 'browser_upgrade_ledger.jsonl'
        engine.RAW_DIR.mkdir(parents=True, exist_ok=True)
        engine.SHOT_DIR.mkdir(parents=True, exist_ok=True)
        async def _upgrade_one():
            async with async_playwright() as p:
                ctx = await p.chromium.launch_persistent_context(
                    user_data_dir=str(engine.PROFILE_DIR),
                    headless=False,
                    viewport={'width': 1440, 'height': 1000},
                    args=['--disable-blink-features=AutomationControlled', '--no-first-run', '--no-default-browser-check'],
                )
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                try:
                    return await engine.convert_one(page, {'fileId': fid, 'title': base.get('title') or '', 'path': base.get('path') or '', 'parentId': base.get('parentId')})
                finally:
                    await ctx.close()
        import asyncio
        upgraded = asyncio.run(_upgrade_one())
        status = upgraded.get('status')
        if status == 'browser_login_required':
            raise BrowserLoginRequiredError(upgraded)
        mapped = {
            'success': 'upgrade_success',
            'already_converted_readable': 'already_converted_readable',
            'page_target_mismatch': 'manual_review_page_target_mismatch',
            'ambiguous_same_title_unreadable': 'failed_retryable',
            'before_snapshot_failed': 'failed_retryable',
            'converted_lookup_failed': 'failed_retryable',
        }.get(status, 'failed_retryable')
        return {**base, 'status': mapped, 'browser_upgrade_status': status, 'browser_upgrade_result': upgraded}
    return {**base, "status": "source_note_unavailable", "read_error_exit": rr["exit_code"]}


def run_groups(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    run_dir = Path(args.run_dir).expanduser() if args.run_dir else ensure_run_dir(cfg, args.run_id)
    groups = sorted((run_dir / "groups").glob("group_*.json"))
    if not groups:
        print(f"ERROR: no groups under {run_dir / 'groups'}")
        return 2
    allow = bool(args.allow_cloud_mutation)
    total_items = 0
    for gf in groups:
        data = json.loads(gf.read_text(encoding="utf-8"))
        total_items += len(data.get("items", []))
    if allow:
        err = preflight_playwright(str(cfg.get("python_bin") or sys.executable))
        if err:
            print(f"ERROR: {err}")
            update_progress(run_dir, run_id=run_dir.name, phase="run-groups", paused=True, pause_reason="playwright_preflight_failed")
            emit_heartbeat(run_dir, "pause", phase="run-groups", paused=True, pause_reason="playwright_preflight_failed", user_action_required=True, error=err, groups_total=len(groups), items_total=total_items)
            return 2
        if not args.background:
            delegated = delegate_to_python_bin_if_needed(args, cfg, "run-groups mutation requires configured python_bin for Playwright")
            if delegated is not None:
                return delegated
    if args.background:
        cmd = [str(cfg.get("python_bin") or sys.executable), __file__, "run-groups", "--run-dir", str(run_dir)]
        if args.config:
            cmd += ["--config", args.config]
        if allow:
            cmd.append("--allow-cloud-mutation")
        log = run_dir / "logs" / "run-groups.log"
        with log.open("ab") as f:
            p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        update_progress(run_dir, run_id=run_dir.name, phase="run-groups", background_pid=p.pid, log_path=str(log), paused=False)
        emit_heartbeat(run_dir, "background-start", phase="run-groups", pid=p.pid, log=str(log), progress=str(run_dir/"progress.json"), groups_total=len(groups), items_total=total_items, mutation_enabled=allow, paused=False)
        print(json.dumps({"run_dir": str(run_dir), "pid": p.pid, "log": str(log), "progress": str(run_dir/"progress.json")}, ensure_ascii=False, indent=2))
        return 0
    done_items = 0
    update_progress(run_dir, run_id=run_dir.name, phase="run-groups", paused=False, groups_total=len(groups), items_total=total_items, items_done=0, clear_keys=["pause_reason", "user_action_required", "last_error"])
    emit_heartbeat(run_dir, "run-groups-start", phase="run-groups", groups_total=len(groups), items_total=total_items, items_done=0, groups_done=0, mutation_enabled=allow, paused=False)
    for idx, gf in enumerate(groups, 1):
        data = json.loads(gf.read_text(encoding="utf-8"))
        gid = data["group_id"]
        emit_heartbeat(run_dir, "group-start", phase="run-groups", current_group=gid, group_index=idx, groups_done=idx-1, groups_total=len(groups), items_done=done_items, items_total=total_items, group_items=len(data.get("items", [])), paused=False)
        res_path = run_dir / "group_results" / f"{gid}.results.jsonl"
        existing = set()
        if res_path.exists():
            for line in res_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line); existing.add(str(r.get("fileId")))
        counts: Dict[str, int] = {}
        for item in data.get("items", []):
            fid = str(item.get("fileId"))
            if fid in existing:
                continue
            try:
                r = process_item(item, cfg, run_dir, allow)
            except BrowserLoginRequiredError as e:
                pause = {"phase": "run-groups", "current_group": gid, "reason": "browser_login_required", "detail": e.detail, "timestamp": now()}
                write_json(run_dir / "PAUSED.json", pause)
                update_progress(run_dir, run_id=run_dir.name, phase="run-groups", current_group=gid, groups_done=idx-1, groups_total=len(groups), items_done=done_items, items_total=total_items, paused=True, pause_reason="browser_login_required", user_action_required=True)
                emit_heartbeat(run_dir, "pause", phase="run-groups", current_group=gid, groups_done=idx-1, groups_total=len(groups), items_done=done_items, items_total=total_items, paused=True, pause_reason="browser_login_required", user_action_required=True, detail=e.detail)
                print(f"ERROR: browser login required; run browser-login first. See {run_dir / 'PAUSED.json'}")
                return 3
            except Exception as e:
                r = {**item, "classification": item.get("classification") or classify_item(item, cfg), "timestamp": now(), "status": "failed_retryable", "error": f"{type(e).__name__}: {e}"}
            append_jsonl(res_path, r)
            status = r.get("status", "unknown")
            counts[status] = counts.get(status, 0) + 1
            if status.startswith("skipped_"):
                append_jsonl(run_dir / "failures" / "skipped_items.jsonl", r)
            elif status == "source_note_unavailable":
                append_jsonl(run_dir / "failures" / "source_note_unavailable_items.jsonl", r)
            elif status.startswith("manual_review"):
                append_jsonl(run_dir / "failures" / "manual_review_items.jsonl", r)
            elif status == "failed_retryable":
                append_jsonl(run_dir / "failures" / "retryable_failed_items.jsonl", r)
            done_items += 1
            update_progress(run_dir, run_id=run_dir.name, phase="run-groups", current_group=gid, groups_done=idx-1, groups_total=len(groups), items_done=done_items, items_total=total_items, paused=False, clear_keys=["pause_reason", "user_action_required", "last_error"])
            emit_heartbeat(run_dir, "item-complete", phase="run-groups", current_group=gid, group_index=idx, groups_done=idx-1, groups_total=len(groups), items_done=done_items, items_total=total_items, title=r.get("title"), fileId=r.get("fileId"), status=status, paused=False)
        write_json(run_dir / "group_summaries" / f"{gid}.summary.json", {"group_id": gid, "counts": counts, "updated_at": now()})
        update_progress(run_dir, groups_done=idx, current_group=gid)
        emit_heartbeat(run_dir, "group-complete", phase="run-groups", current_group=gid, group_index=idx, groups_done=idx, groups_total=len(groups), items_done=done_items, items_total=total_items, counts=counts, paused=False)
    update_progress(run_dir, phase="run-groups-complete", paused=False, groups_done=len(groups), groups_total=len(groups), items_done=done_items, items_total=total_items, clear_keys=["pause_reason", "user_action_required", "last_error"])
    emit_heartbeat(run_dir, "run-groups-complete", phase="run-groups-complete", groups_done=len(groups), groups_total=len(groups), items_done=done_items, items_total=total_items, paused=False)
    print(str(run_dir))
    return 0


def cleanup_renames(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    run_dir = Path(args.run_dir).expanduser() if args.run_dir else ensure_run_dir(cfg, args.run_id)
    # Scaffold mode: plan from inventory/group results when available. Real cloud cleanup must
    # use high-level CLI rename/delete and list -f verification as documented in SKILL.md.
    planned: List[Dict[str, Any]] = []
    for gf in sorted((run_dir / "groups").glob("group_*.json")):
        data = json.loads(gf.read_text(encoding="utf-8"))
        for item in data.get("items", []):
            title = str(item.get("title") or item.get("name") or "")
            m = SUFFIX_RE.match(title)
            if m:
                planned.append({**item, "targetName": m.group("base") + m.group("ext"), "status": "rename_planned"})
    write_json(run_dir / "cleanup_renames_plan.json", planned)
    emit_heartbeat(run_dir, "cleanup-renames-complete", phase="cleanup-renames", planned=len(planned), plan=str(run_dir / 'cleanup_renames_plan.json'), mutation_enabled=bool(args.allow_cloud_mutation), paused=False)
    print(json.dumps({"planned": len(planned), "plan": str(run_dir / 'cleanup_renames_plan.json'), "mutation_enabled": bool(args.allow_cloud_mutation)}, ensure_ascii=False, indent=2))
    return 0


def audit(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser()
    counts: Dict[str, int] = {}
    for rp in sorted((run_dir / "group_results").glob("*.results.jsonl")):
        for line in rp.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            st = row.get("status", "unknown")
            counts[st] = counts.get(st, 0) + 1
    report = {"run_dir": str(run_dir), "generated_at": now(), "counts": counts}
    write_json(run_dir / "final_audit.json", report)
    emit_heartbeat(run_dir, "audit-complete", phase="audit", counts=counts, paused=False)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def browser_login(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    delegated = delegate_to_python_bin_if_needed(args, cfg, "browser-login requires configured python_bin for Playwright")
    if delegated is not None:
        return delegated
    profile = Path(cfg["browser_profile_dir"]).expanduser()
    profile.mkdir(parents=True, exist_ok=True)
    python_bin = str(cfg.get("python_bin") or sys.executable)
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        print(f"ERROR: Playwright is required for browser-login in python_bin={python_bin}: {e}")
        print(f"Install explicitly: {python_bin} -m pip install playwright && {python_bin} -m playwright install chromium")
        return 2
    print("Opening visible Chromium persistent profile. Scan/login in the browser window, then press Ctrl+C here when done.")
    print(f"Profile dir: {profile}")
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(profile),
            headless=False,
            viewport={"width": 1440, "height": 1000},
            args=["--disable-blink-features=AutomationControlled", "--no-first-run", "--no-default-browser-check"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://note.youdao.com/web/", wait_until="domcontentloaded", timeout=60000)
        try:
            while True:
                time.sleep(2)
        except KeyboardInterrupt:
            pass
        ctx.close()
    print("Browser profile saved.")
    return 0


def inventory_attempt(args: argparse.Namespace, cfg: Dict[str, Any], run_dir: Path, tmp_path: Path, attempt: int) -> Dict[str, Any]:
    cli = cfg["cli_path"]
    title_re = re.compile(args.title_regex) if args.title_regex else None
    heartbeat_seconds = int(cfg.get("inventory_heartbeat_seconds") or 600)
    last_heartbeat = 0.0

    def heartbeat(**kw: Any) -> None:
        nonlocal last_heartbeat
        t = time.time()
        forced = kw.pop("force", False)
        if forced or t - last_heartbeat >= heartbeat_seconds:
            update_progress(run_dir, run_id=run_dir.name, phase="inventory", attempt=attempt, paused=False, **kw)
            emit_heartbeat(run_dir, "inventory-progress", phase="inventory", attempt=attempt, paused=False, **kw)
            last_heartbeat = t

    if tmp_path.exists():
        tmp_path.unlink()

    if args.search_keyword:
        heartbeat(scoped=True, search_keyword=args.search_keyword, items_seen=0, force=True)
        cp = run_cmd([cli, "search", args.search_keyword], timeout=120)
        text = cp.stdout or ""
        if cp.returncode != 0 or is_service_unavailable_output(text):
            raise InventoryAttemptError(
                "search_failed_or_service_unavailable",
                text[:1000],
                user_action_required=is_user_action_required_inventory_error(text),
            )
        rows = parse_search_output(text)
        total = 0
        seen = set()
        for row in rows:
            title = str(row.get("title") or "")
            if title_re and not title_re.fullmatch(title):
                continue
            fid = str(row.get("fileId") or "")
            if not fid or fid in seen:
                continue
            seen.add(fid)
            append_jsonl(tmp_path, row)
            total += 1
            heartbeat(scoped=True, search_keyword=args.search_keyword, items_seen=total)
        return {"count": total, "dirs_seen": 0, "scoped": True, "search_keyword": args.search_keyword, "items_seen": total, "pages_done": 1}

    seen_dirs = set()
    q = [("0", "")]
    total = 0
    pages_done = 0
    heartbeat(dirs_seen=0, dirs_pending=len(q), items_seen=0, pages_done=0, force=True)
    while q:
        parent, path_prefix = q.pop(0)
        if parent in seen_dirs:
            continue
        seen_dirs.add(parent)
        last_id = None
        while True:
            cmd = [cli, "call", "listNotes", "--args", json.dumps({"parentId": parent, **({"lastId": last_id} if last_id else {})}, ensure_ascii=False), "--json"]
            try:
                cp = run_cmd(cmd, timeout=120)
            except subprocess.TimeoutExpired as e:
                raise InventoryAttemptError("list_timeout", f"parentId={parent}; {e}") from e
            text = cp.stdout or ""
            if cp.returncode != 0 or is_service_unavailable_output(text):
                raise InventoryAttemptError(
                    "list_failed_or_service_unavailable",
                    f"parentId={parent}; {text[:1000]}",
                    user_action_required=is_user_action_required_inventory_error(text),
                )
            try:
                data = json.loads(text or "{}")
            except Exception as e:
                raise InventoryAttemptError("json_parse_failed", f"parentId={parent}; {e}; {text[:500]}") from e
            entries = data.get("entries", []) or []
            pages_done += 1
            if not entries:
                heartbeat(dirs_seen=len(seen_dirs), dirs_pending=len(q), items_seen=total, pages_done=pages_done)
                break
            for e in entries:
                name = e.get("name") or e.get("title") or ""
                row = {"fileId": e.get("id"), "title": name, "path": (path_prefix + "/" + name).strip("/"), "parentId": e.get("parentId") or parent, "dir": bool(e.get("dir")), "version": e.get("version")}
                append_jsonl(tmp_path, row)
                total += 1
                if row["dir"] and row["fileId"]:
                    q.append((str(row["fileId"]), row["path"]))
            heartbeat(dirs_seen=len(seen_dirs), dirs_pending=len(q), items_seen=total, pages_done=pages_done)
            last_id = entries[-1].get("id")
            if not last_id or len(entries) < 15:
                break
    return {"count": total, "dirs_seen": len(seen_dirs), "scoped": False, "pages_done": pages_done}


def inventory(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    run_dir = ensure_run_dir(cfg, args.run_id)
    out_path = run_dir / "inventory.jsonl"
    tmp_path = run_dir / "inventory.tmp.jsonl"
    attempts_path = run_dir / "inventory_attempts.jsonl"
    max_attempts = int(cfg.get("inventory_max_attempts") or 3)
    retry_delay = int(cfg.get("inventory_retry_delay_seconds") or 30)

    for attempt in range(1, max_attempts + 1):
        if tmp_path.exists():
            tmp_path.unlink()
        append_jsonl(attempts_path, {"attempt": attempt, "status": "started", "timestamp": now()})
        update_progress(run_dir, run_id=run_dir.name, phase="inventory", attempt=attempt, attempts_total=max_attempts, paused=False, inventory_tmp=str(tmp_path))
        emit_heartbeat(run_dir, "inventory-start", phase="inventory", attempt=attempt, attempts_total=max_attempts, paused=False)
        try:
            summary = inventory_attempt(args, cfg, run_dir, tmp_path, attempt)
            # A scoped inventory may legitimately match zero notes. Keep the
            # atomic tmp -> final contract even when no rows were appended.
            tmp_path.touch(exist_ok=True)
            tmp_path.replace(out_path)
            append_jsonl(attempts_path, {"attempt": attempt, "status": "success", "summary": summary, "timestamp": now()})
            update_progress(run_dir, run_id=run_dir.name, phase="inventory-complete", attempt=attempt, inventory_count=summary["count"], inventory=str(out_path), paused=False, **{k: v for k, v in summary.items() if k != "count"})
            emit_heartbeat(run_dir, "inventory-complete", phase="inventory-complete", attempt=attempt, inventory_count=summary["count"], inventory=str(out_path), paused=False, **{k: v for k, v in summary.items() if k != "count"})
            print(json.dumps({"run_dir": str(run_dir), "inventory": str(out_path), **summary}, ensure_ascii=False, indent=2))
            return 0
        except InventoryAttemptError as e:
            if tmp_path.exists():
                tmp_path.unlink()
            row = {"attempt": attempt, "status": "failed", "reason": e.reason, "detail": e.detail[:1000], "user_action_required": e.user_action_required, "timestamp": now()}
            append_jsonl(attempts_path, row)
            if e.user_action_required:
                write_json(run_dir / "PAUSED.json", {"phase": "inventory", "attempt": attempt, "reason": e.reason, "detail": e.detail[:1000], "timestamp": now()})
                update_progress(run_dir, run_id=run_dir.name, phase="inventory", attempt=attempt, paused=True, pause_reason=e.reason, user_action_required=True)
                emit_heartbeat(run_dir, "pause", phase="inventory", attempt=attempt, paused=True, pause_reason=e.reason, user_action_required=True)
                print(f"ERROR: inventory paused for user action; see {run_dir / 'PAUSED.json'}")
                return 3
            if attempt < max_attempts:
                update_progress(run_dir, run_id=run_dir.name, phase="inventory-retrying", attempt=attempt, attempts_total=max_attempts, paused=False, last_error=e.reason, retry_delay_seconds=retry_delay)
                emit_heartbeat(run_dir, "inventory-retrying", phase="inventory-retrying", attempt=attempt, attempts_total=max_attempts, paused=False, last_error=e.reason, retry_delay_seconds=retry_delay)
                time.sleep(retry_delay)
                continue
            write_json(run_dir / "PAUSED.json", {"phase": "inventory", "attempts": max_attempts, "reason": e.reason, "detail": e.detail[:1000], "timestamp": now()})
            update_progress(run_dir, run_id=run_dir.name, phase="inventory", attempt=attempt, paused=True, pause_reason="inventory_attempts_exhausted", last_error=e.reason)
            emit_heartbeat(run_dir, "pause", phase="inventory", attempt=attempt, attempts_total=max_attempts, paused=True, pause_reason="inventory_attempts_exhausted", last_error=e.reason)
            print(f"ERROR: inventory exhausted clean retries; see {run_dir / 'PAUSED.json'}")
            return 3
    return 3


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Unified Youdao Notes export runner")
    p.add_argument("command", choices=["health", "browser-login", "inventory", "plan-groups", "run-groups", "resume", "cleanup-renames", "audit"])
    p.add_argument("--config")
    p.add_argument("--run-id")
    p.add_argument("--run-dir")
    p.add_argument("--inventory")
    p.add_argument("--batch-size", type=int)
    p.add_argument("--search-keyword", help="Scope inventory by `youdaonote search <keyword>` instead of recursive full-account listing")
    p.add_argument("--title-regex", help="Optional full-match regex filter applied to inventory titles")
    p.add_argument("--allow-cloud-mutation", action="store_true")
    p.add_argument("--background", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "health":
        return health(args)
    if args.command == "browser-login":
        return browser_login(args)
    if args.command == "inventory":
        return inventory(args)
    if args.command == "plan-groups":
        return plan_groups(args)
    if args.command in {"run-groups", "resume"}:
        return run_groups(args)
    if args.command == "cleanup-renames":
        return cleanup_renames(args)
    if args.command == "audit":
        if not args.run_dir:
            parser.error("audit requires --run-dir")
        return audit(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
