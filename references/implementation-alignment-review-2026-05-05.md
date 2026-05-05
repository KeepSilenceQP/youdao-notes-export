# Implementation alignment review — 2026-05-05

This note captures the implementation lessons from aligning `youdao-notes-export` scripts with the skill contract.

## Key user preference captured

Progress reporting must be channel-neutral. The runner and watcher should write `progress.json` and print compact heartbeat messages to stdout. Do **not** bake WeChat/Weixin, Telegram, Slack, or any concrete delivery channel into this portable skill. Message delivery, delivery verification, and fallback belong to the installed Hermes environment, wrapper script, cron job, or calling agent.

## Inventory implementation contract

Inventory is read-only discovery. It should:

- write partial results to `inventory.tmp.jsonl`;
- atomically replace `inventory.jsonl` only after success;
- discard tmp results and restart from cloud root on recoverable/self-closable failures;
- record every attempt in `inventory_attempts.jsonl`;
- update `progress.json` with attempt, scanned directories, pending directories, seen items, pages done, last error;
- pause only for user-action-required issues or exhausted clean retries.

Avoid page-level durable cursor/checkpoint machinery for inventory unless a future real failure proves it necessary.

## Implementation pitfalls found and fixed

1. **Login regex escaping**
   - Wrong: `r"not\\s+logged\\s+in"` in a raw string matches literal `\s`.
   - Correct: `r"not\s+logged\s+in"`.
   - Apply the same rule to `login required` and `token expired|invalid`.

2. **`plan-groups --run-dir` must use the existing run directory**
   - If `--run-dir` is passed, use it directly and ensure subdirectories exist.
   - Do not call `ensure_run_dir(cfg, args.run_id)` in that path, or the runner can silently create a new run instead of using inventory from the intended run.

3. **Do not overclaim implementation completeness**
   - If cleanup/audit/retry/reconcile are still scaffold or partial, script docs should say “first runnable reference orchestration entry,” not “GitHub-ready.”

4. **Persisted config must be redacted**
   - `config.resolved.json` is useful for reproducibility but may include credentials.
   - Redact sensitive-looking keys recursively before writing: `token`, `secret`, `password`, `passwd`, `credential`, `cookie`, `api_key`, `access_key`, `auth`, etc.

5. **Mutation preflight before processing items**
   - If `run-groups --allow-cloud-mutation` is requested, preflight Playwright/Chromium before processing any item.
   - On failure, pause/fail the phase before item-level side effects.

6. **Browser upgrade should use inventory identity**
   - Pass `parentId` along with `fileId`, `title`, and `path` to the browser upgrade engine.
   - The engine should first resolve by `parentId + fileId`; only fall back to search when parentId is unavailable.

7. **Safe export filenames**
   - Do not write `exports/{fileId}.txt` without sanitizing `fileId`.
   - Use a conservative filename sanitizer to avoid path traversal or illegal path characters.

8. **Inventory heartbeat formatting**
   - Watcher output should special-case inventory and display attempt, dirs, pending dirs, object count, pages, and last error.
   - Avoid showing `groups 0/0 items 0/0` for inventory.

## Verification commands used

```bash
python -m py_compile scripts/youdao_export_all.py scripts/youdao_browser_upgrade.py scripts/youdao_progress_watch.py

python scripts/youdao_export_all.py inventory \
  --config templates/export_config.example.yaml \
  --run-id <run_id> \
  --search-keyword test \
  --title-regex 'test([1-3])\.note'

python scripts/youdao_progress_watch.py --run-dir runs/<run_id>
python scripts/youdao_export_all.py plan-groups --config templates/export_config.example.yaml --run-dir runs/<run_id> --batch-size 2
python scripts/youdao_export_all.py run-groups --config templates/export_config.example.yaml --run-dir runs/<run_id>
python scripts/youdao_export_all.py audit --config templates/export_config.example.yaml --run-dir runs/<run_id>
```

Expected no-mutation scoped result for legacy `.note` fixtures: `failed_retryable` is acceptable because `--allow-cloud-mutation` is intentionally omitted.

## Remaining known gaps

- Scoped inventory via text search can still lack `parentId`; acceptable for fixture discovery but not ideal for legacy upgrade.
- `cleanup-renames` is currently plan-only and should not be presented as full cloud cleanup until implemented and verified.
- `audit` is currently a status summary and does not yet prove all final audit guarantees from the SKILL.
- `run-groups` resume accounting still needs improvement: existing results should count toward progress and group summaries should reflect full result files, not only newly processed items.
- Standalone `youdao_browser_upgrade.py` still contains historical defaults and should either be explicitly marked legacy/manual or further generalized.
