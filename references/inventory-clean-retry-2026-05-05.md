# Inventory clean-retry design note (2026-05-05)

## Trigger

During the Youdao export skill hardening session, the user clarified the desired inventory behavior:

- keep inventory simple;
- inventory is read-only discovery only;
- do not add complex checkpoint/resume or page-level state machines;
- for self-closable failures, discard the current partial result and start fresh;
- proactively synchronize progress so large accounts do not feel stuck;
- pause only when the user must actually intervene.

## Stable rule

Inventory should produce a local manifest, not modify cloud state.

It should write partial output to `inventory.tmp.jsonl`, then atomically replace `inventory.jsonl` only after a full successful pass. If a recoverable failure happens, delete the tmp file and retry the whole inventory from the cloud root. Record every attempt in `inventory_attempts.jsonl` and keep `progress.json` current.

## Progress fields worth preserving

`progress.json` should expose enough state for a watcher or wrapper to say whether the task is still alive:

- `phase`: `inventory`, `inventory-retrying`, or `inventory-complete`;
- `attempt` / `attempts_total`;
- `dirs_seen` / `dirs_pending`;
- `items_seen` or `inventory_count`;
- `pages_done`;
- `last_error` and `retry_delay_seconds` when retrying;
- `paused` plus `pause_reason` when intervention is needed.

The skill itself should remain channel-neutral: runner/watch scripts output compact heartbeat text to stdout and update `progress.json`; they should not embed WeChat, Telegram, Slack, email, or any other concrete delivery channel. Platform delivery, delivery verification, and fallback policy belong to the installed Hermes environment, wrapper script, cron job, or calling agent.

## Pause boundary

Pause only for user-action-required conditions:

- login/session/authorization expiry;
- missing CLI/configuration;
- local output not writable;
- repeated clean retries exhausted.

Transient timeout, explicit service hiccup, and JSON parse failure are self-closable by clean retry unless they exhaust the configured attempt limit.

## Implementation note from the session

The current runner implements this through `inventory_attempt(...)` plus an outer `inventory(...)` attempt loop. Defaults added to config:

```yaml
inventory_max_attempts: 3
inventory_retry_delay_seconds: 30
inventory_heartbeat_seconds: 600
```

Verification performed after patching:

```bash
python -m py_compile scripts/youdao_export_all.py scripts/youdao_progress_watch.py scripts/youdao_browser_upgrade.py
python scripts/youdao_export_all.py --help
```

Both passed with exit code 0.
