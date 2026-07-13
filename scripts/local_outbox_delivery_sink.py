#!/usr/bin/env python3
"""Local host delivery sink example for Youdao export supervisor tests.

This is a channel-neutral sink command. It simulates a host agent's delivery
endpoint by accepting one summary on stdin and appending it to a JSONL outbox.
It is useful for local/CI validation that the skill can discover and call a
host sink, but it is NOT proof of WeChat/Telegram/Slack/etc. delivery.

Usage:

  python3 scripts/local_outbox_delivery_sink.py --outbox /tmp/youdao_outbox.jsonl

Input: one message summary on stdin.
Exit 0: message was accepted into the local outbox.
Exit non-zero: local sink failed.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Append a host-delivery summary to a local JSONL outbox.")
    parser.add_argument("--outbox", required=True, help="JSONL file to append delivered messages to.")
    parser.add_argument("--fail", action="store_true", help="Simulate delivery failure for tests.")
    args = parser.parse_args()
    summary = sys.stdin.read().strip()
    if args.fail:
        print("local_outbox_sink_simulated_failure", file=sys.stderr)
        return 42
    if not summary:
        print("empty summary", file=sys.stderr)
        return 2
    outbox = Path(args.outbox).expanduser()
    outbox.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "accepted_at": datetime.now().isoformat(timespec="seconds"),
        "sink": "local-outbox",
        "summary": summary,
    }
    with outbox.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({"accepted": True, "outbox": str(outbox)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
