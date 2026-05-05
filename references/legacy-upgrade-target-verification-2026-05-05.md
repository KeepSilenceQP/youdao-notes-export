# Legacy upgrade target verification lessons — 2026-05-05

Context: while validating `youdao-notes-export` for public release, the old `.note` upgrade path initially failed with repeated `converted_lookup_failed` even after browser login succeeded.

## Root cause

Youdao Web may redirect a stale old-note URL:

```text
/web/#/file/<parentId>/note/<oldFileId>/
```

to the last opened converted `WEB...` note:

```text
/web/#/file/<parentId>/note/WEB.../
```

The earlier target check was too broad: it accepted page body/title text even when the current URL's `/note/<id>/` was not the target old fileId. This made the runner believe it was on the old note, but no `去升级` / `立即升级` controls existed, and post-upgrade lookup failed.

## Durable fix

1. Parse the current URL for `/note/<id>/`.
2. If a note id exists in the URL and it is not the old fileId, target verification must fail. Do not accept body/title text alone in this case.
3. Only accept body/title-base evidence when either:
   - the old fileId is in the current URL; or
   - the page has explicit old-note upgrade/completion UI such as `去升级`, `立即升级`, or `升级完成`.
4. Parent-folder fallback must actually click a visible target row, then re-check the editor URL/body. Opening the parent folder alone is not enough.
5. The post-upgrade `删除` click must be scoped to a visible dialog/modal. Do not click the first exact text match globally; hidden menus may also contain `删除`.
6. On single-item UI exceptions, record `failed_retryable` and continue the group; only global login/service/unknown post-mutation states should pause the whole run.

## Verification from this session

After the fix:

- `test8.note`~`test11.note`: 4/4 `upgrade_success`.
- `test1.note`~`test7.note`: 7/7 `upgrade_success`.
- Total controlled legacy fixture: 11/11 `upgrade_success`.

Release gate also passed:

```bash
python3 -m py_compile scripts/youdao_export_all.py scripts/youdao_browser_upgrade.py scripts/youdao_progress_watch.py
python3 scripts/youdao_export_all.py health --config templates/export_config.example.yaml --dry-run
```

Static scan of publishable files found no private markers in `SKILL.md`, `README.md`, `templates/export_config.example.yaml`, or `scripts/*.py`.
