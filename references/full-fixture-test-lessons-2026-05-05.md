# Full fixture test lessons — 2026-05-05

This note captures reusable implementation lessons from running the `test1.note` ~ `test11.note` controlled fixture through the export runner.

## What happened

The controlled chain ran as:

```bash
inventory --search-keyword test --title-regex 'test([1-9]|10|11)\.note'
plan-groups --batch-size 3
run-groups --allow-cloud-mutation
audit
```

Key outcomes:

- Inventory found 11 fixture notes and grouped them into 4 groups.
- Initial `python scripts/...` execution used the Hermes Agent venv, where Playwright was not installed.
- The previously working Playwright installation was under system `python3`, not Hermes' `python`.
- System `python3` had Playwright/Chromium but lacked PyYAML, so the runner needed a fallback parser for the simple example YAML config.
- After switching to `python3`, Playwright preflight passed and the full run completed.
- All 11 fixture items ended as `manual_review_page_target_mismatch` because the browser persistent profile redirected to Youdao sign-in:

```text
https://note.youdao.com/signIn/index.html?&callback=https://note.youdao.com/web/&from=web
```

This is a global browser login/profile issue, not 11 independent page-target mismatches.

## Reusable lessons

1. **Interpreter matters.** In Hermes sessions, `python` may point to Hermes' own venv. Use `python_bin` in config and prefer `python3` or an explicit venv path that has Playwright installed.
2. **Do not require PyYAML for the example config.** If PyYAML is absent, support a small YAML subset or document JSON config fallback.
3. **Browser login must be a global preflight.** If target navigation lands on `/signIn/` or obvious login text, pause the whole upgrade phase with `browser_login_required`; do not classify every item as `page_target_mismatch`.
4. **Clear stale pause fields when resuming.** `progress.json` merge semantics can leave an old `pause_reason` after a later successful run unless explicitly cleared.
5. **Scoped inventory is good for fixtures but weak for upgrade unless parentId is filled.** If scoped search rows lack `parentId`, the browser engine must either resolve it reliably or the inventory phase should enrich the rows before mutation.

## Recommended verification recipe

```bash
python3 -m py_compile scripts/youdao_export_all.py scripts/youdao_browser_upgrade.py scripts/youdao_progress_watch.py
python3 - <<'PY'
import importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location('runner', Path('scripts/youdao_export_all.py'))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert m.preflight_playwright() is None
cfg = m.load_config('templates/export_config.example.yaml')
assert cfg.get('python_bin') == 'python3'
PY
```

Before mutation fixture runs, also verify browser profile login explicitly:

```bash
python3 scripts/youdao_export_all.py browser-login --config templates/export_config.example.yaml
```

Then run the controlled fixture chain and inspect:

- `progress.json`
- `actions/browser_upgrade_ledger.jsonl`
- `group_results/*.results.jsonl`
- screenshots under `screenshots/`
- `final_audit.json`
