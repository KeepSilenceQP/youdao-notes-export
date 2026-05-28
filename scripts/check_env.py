#!/usr/bin/env python3
"""Portable dependency checker for youdao-notes-export.

This script reports missing dependencies and suggested commands. It never installs
packages, edits shell profiles, or logs into Youdao automatically.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULTS = {
    "python_bin": "python3",
    "cli_path": "youdaonote",
    "output_root": "~/.youdao-notes-export/runs",
    "browser_profile_dir": "~/.youdao-notes-export/browser-profile",
    "batch_size": 10,
    "inventory_max_attempts": 3,
    "inventory_retry_delay_seconds": 30,
    "inventory_heartbeat_seconds": 600,
}
ENV_MAP = {
    "YOUDAO_EXPORT_PYTHON_BIN": "python_bin",
    "YOUDAO_EXPORT_CLI": "cli_path",
    "YOUDAO_EXPORT_OUTPUT_ROOT": "output_root",
    "YOUDAO_EXPORT_BROWSER_PROFILE_DIR": "browser_profile_dir",
    "YOUDAO_EXPORT_BATCH_SIZE": "batch_size",
    "YOUDAO_EXPORT_INVENTORY_MAX_ATTEMPTS": "inventory_max_attempts",
    "YOUDAO_EXPORT_INVENTORY_RETRY_DELAY_SECONDS": "inventory_retry_delay_seconds",
    "YOUDAO_EXPORT_INVENTORY_HEARTBEAT_SECONDS": "inventory_heartbeat_seconds",
}
INT_KEYS = {
    "batch_size",
    "inventory_max_attempts",
    "inventory_retry_delay_seconds",
    "inventory_heartbeat_seconds",
}


def parse_simple_config(path: Optional[str]) -> Dict[str, Any]:
    cfg = dict(DEFAULTS)
    if path and Path(path).expanduser().exists():
        for raw in Path(path).expanduser().read_text(encoding="utf-8").splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, value = line.split(":", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key in cfg and value:
                cfg[key] = int(value) if key in INT_KEYS else value
    for env, key in ENV_MAP.items():
        value = os.environ.get(env)
        if value:
            cfg[key] = int(value) if key in INT_KEYS else value
    cfg["python_bin"] = os.path.expanduser(str(cfg["python_bin"]))
    cfg["cli_path"] = os.path.expanduser(str(cfg["cli_path"]))
    cfg["output_root"] = os.path.expanduser(str(cfg["output_root"]))
    cfg["browser_profile_dir"] = os.path.expanduser(str(cfg["browser_profile_dir"]))
    return cfg


def run(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)


def check_python_and_playwright(python_bin: str) -> Dict[str, Any]:
    resolved = shutil.which(python_bin) or (python_bin if Path(python_bin).exists() else None)
    out: Dict[str, Any] = {"name": "python_playwright", "python_bin": python_bin, "resolved": resolved, "ok": False}
    if not resolved:
        out["error"] = "python_not_found"
        out["hint"] = "Set YOUDAO_EXPORT_PYTHON_BIN or config python_bin to a Python 3.9+ interpreter."
        return out
    script = """
import sys
print('executable=' + sys.executable)
print('version=' + sys.version.split()[0])
try:
    from playwright.sync_api import sync_playwright
except Exception as e:
    print('playwright_import_error=' + repr(e))
    raise SystemExit(10)
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        browser.close()
except Exception as e:
    print('chromium_launch_error=' + repr(e))
    raise SystemExit(11)
print('playwright_chromium=ok')
""".strip()
    try:
        cp = run([python_bin, "-c", script])
    except Exception as e:
        out["error"] = f"preflight_exception: {e}"
        return out
    out["output"] = cp.stdout.strip()
    out["ok"] = cp.returncode == 0
    if not out["ok"]:
        out["hint"] = f"Install explicitly: {python_bin} -m pip install playwright && {python_bin} -m playwright install chromium"
    return out


def check_cli(cli_path: str, remote: bool) -> Dict[str, Any]:
    resolved = shutil.which(cli_path) or (cli_path if Path(cli_path).exists() else None)
    out: Dict[str, Any] = {"name": "youdaonote_cli", "cli_path": cli_path, "resolved": resolved, "ok": False}
    if not resolved:
        out["error"] = "youdaonote_cli_not_found"
        out["hint"] = "Set YOUDAO_EXPORT_CLI or config cli_path to the installed youdaonote command."
        return out
    if not remote:
        out["ok"] = True
        out["remote_check"] = "skipped"
        return out
    try:
        cp = run([cli_path, "check"], timeout=60)
        out["output"] = cp.stdout.strip()
        out["ok"] = cp.returncode == 0
        if not out["ok"]:
            out["hint"] = "Run the youdaonote CLI's own login/configuration flow, then retry."
    except Exception as e:
        out["error"] = f"cli_check_exception: {e}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Check youdao-notes-export dependencies without installing anything.")
    ap.add_argument("--config", default="templates/export_config.example.yaml")
    ap.add_argument("--remote", action="store_true", help="Also run `youdaonote check`.")
    args = ap.parse_args()
    cfg = parse_simple_config(args.config)
    result = {
        "dependency_model": "check_only_no_auto_install",
        "config": cfg,
        "checks": [
            check_python_and_playwright(str(cfg["python_bin"])),
            check_cli(str(cfg["cli_path"]), bool(args.remote)),
        ],
    }
    result["ok"] = all(c.get("ok") for c in result["checks"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
