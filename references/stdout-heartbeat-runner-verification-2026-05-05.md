# Stdout heartbeat runner verification — 2026-05-05

## Context

The skill already required channel-neutral progress sync, but a full batch-size-3 fixture run showed that the runner's background stdout contained only the final `run_dir` line. `progress.json`, `group_summaries`, and `group_results` were accurate, but the calling agent had no portable stdout heartbeat stream to consume and forward.

## Required implementation pattern

The runner should expose a small platform-neutral emitter, for example:

```python
def emit_heartbeat(run_dir: Path, event: str, **fields: Any) -> None:
    row = {
        "type": "heartbeat",
        "event": event,
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "ts": now(),
    }
    row.update(fields)
    print(json.dumps(row, ensure_ascii=False, default=str), flush=True)
```

Keep the emitter free of WeChat/Telegram/Slack/iMessage logic. Platform delivery belongs to the calling agent, wrapper, scheduler, or Hermes gateway.

## Minimum heartbeat events

For Youdao export runs, verify these stdout/log events exist:

- `inventory-start`
- `inventory-progress`
- `inventory-complete`
- `plan-groups-complete`
- `background-start`
- `run-groups-start`
- `group-start`
- `item-complete`
- `group-complete`
- `run-groups-complete`
- `cleanup-renames-complete`
- `audit-complete`
- `pause` for login/preflight/retry-exhaustion/user-action-required states

Each event should include enough safe progress fields for a calling agent to summarize: `phase`, `run_dir`, `groups_done/groups_total`, `items_done/items_total`, `current_group`, `status`, `title` when safe, `paused`, and `pause_reason` when applicable. Do not include note bodies or credentials.

## Verification recipe

Use a no-mutation scoped fixture so verification does not alter cloud state:

```bash
RUN_ID="heartbeat_full_verify_$(date +%Y%m%d-%H%M%S)"
python3 scripts/youdao_export_all.py inventory \
  --config templates/export_config.example.yaml \
  --run-id "$RUN_ID" \
  --search-keyword test \
  --title-regex 'test(1|2|3)\.note' > /tmp/youdao_hb_inventory.out
RUN_DIR="runs/$RUN_ID"
python3 scripts/youdao_export_all.py plan-groups \
  --config templates/export_config.example.yaml \
  --run-dir "$RUN_DIR" \
  --batch-size 2 > /tmp/youdao_hb_plan.out
python3 scripts/youdao_export_all.py run-groups \
  --config templates/export_config.example.yaml \
  --run-dir "$RUN_DIR" \
  --background > /tmp/youdao_hb_background.out
```

Then verify:

```bash
grep '"type": "heartbeat"' /tmp/youdao_hb_inventory.out
grep '"event": "plan-groups-complete"' /tmp/youdao_hb_plan.out
grep '"event": "background-start"' /tmp/youdao_hb_background.out
grep '"event": "run-groups-complete"' "$RUN_DIR/logs/run-groups.log"
python3 scripts/youdao_export_all.py cleanup-renames --config templates/export_config.example.yaml --run-dir "$RUN_DIR" | grep '"event": "cleanup-renames-complete"'
python3 scripts/youdao_export_all.py audit --run-dir "$RUN_DIR" | grep '"event": "audit-complete"'
```

Expected shape in `logs/run-groups.log`:

```json
{"type":"heartbeat","event":"run-groups-start",...}
{"type":"heartbeat","event":"group-start",...}
{"type":"heartbeat","event":"item-complete",...}
{"type":"heartbeat","event":"group-complete",...}
{"type":"heartbeat","event":"run-groups-complete",...}
```

## Pitfall

Do not consider progress sync complete just because `progress.json` and final audit are accurate. The runner must also emit stdout/log heartbeat lines; otherwise an installed agent cannot reliably satisfy the user-visible proactive sync contract without polling private implementation files.