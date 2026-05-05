#!/usr/bin/env python3
"""Watch a Youdao export run progress.json and print compact heartbeats."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Optional


def load_progress(run_dir: Path) -> dict:
    p = run_dir / "progress.json"
    if not p.exists():
        return {"error": "progress.json not found", "run_dir": str(run_dir)}
    return json.loads(p.read_text(encoding="utf-8"))


def format_heartbeat(d: dict) -> str:
    if d.get("error"):
        return f"进度不可用：{d['error']}"
    phase = d.get("phase", "unknown")
    paused = d.get("paused", False)
    suffix = "，已暂停" if paused else "，无红线"
    if str(phase).startswith("inventory"):
        attempt = d.get("attempt", "-")
        attempts_total = d.get("attempts_total", "-")
        dirs_seen = d.get("dirs_seen", 0)
        dirs_pending = d.get("dirs_pending", 0)
        items_seen = d.get("items_seen", d.get("inventory_count", 0))
        pages_done = d.get("pages_done", 0)
        last_error = d.get("last_error") or d.get("pause_reason")
        err = f"，last_error={last_error}" if last_error else ""
        return f"inventory 进度：attempt {attempt}/{attempts_total}，已扫描目录 {dirs_seen}，待扫描 {dirs_pending}，对象 {items_seen}，pages {pages_done}{err}{suffix}"
    cur = d.get("current_group", "-")
    gd = d.get("groups_done", 0)
    gt = d.get("groups_total", 0)
    idone = d.get("items_done", 0)
    itotal = d.get("items_total", 0)
    return f"还在跑：{phase} {cur}，groups {gd}/{gt}，items {idone}/{itotal}{suffix}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Watch Youdao export progress")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=int, default=60)
    args = ap.parse_args()
    rd = Path(args.run_dir).expanduser()
    if not args.watch:
        print(format_heartbeat(load_progress(rd)))
        return 0
    while True:
        print(format_heartbeat(load_progress(rd)), flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
