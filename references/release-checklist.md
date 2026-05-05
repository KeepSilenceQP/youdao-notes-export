# Release checklist

Use this checklist before publishing the Youdao Notes Export package.

## Privacy and portability

- [ ] No publisher-specific names, company names, usernames, absolute home paths, or local machine environment paths.
- [ ] No note bodies, API keys, CLI config contents, cookies, screenshots with private content, or real user fileIds in examples.
- [ ] CLI path, output root, browser profile dir, and batch size are config-driven.
- [ ] Example config contains placeholders/defaults only.

## Functional readiness

- [ ] `python -m py_compile scripts/*.py` passes.
- [ ] `python scripts/youdao_export_all.py --help` works.
- [ ] `health --dry-run` works from example config.
- [ ] `browser-login` opens visible Playwright persistent profile.
- [ ] `inventory` can recursively list a test account and fails closed on 503/list errors.
- [ ] `plan-groups -> run-groups -> audit -> progress_watch` passes on a local fake inventory.
- [ ] One controlled real legacy `.note` upgrade sample passes with the package paths/config.

## Safety behavior

- [ ] Cloud mutation requires explicit `--allow-cloud-mutation`.
- [ ] Delete only moves items to the Youdao recycle bin; never clear recycle bin.
- [ ] Empty CLI read output with exit code 0 is treated as `readable_empty`, not failure.
- [ ] Low-level MCP/API rename is not used for final cleanup; high-level CLI rename is verified with `list -f`.
- [ ] Standard URL is tried first; `?search=<encoded title>` is used only after redirect/target verification failure.
- [ ] Parent-folder target selection is attempted when text search cannot locate the note.
- [ ] Item-level failures are recorded and the batch continues.
- [ ] Only global service/login failure, unknown post-mutation state, unsafe delete/rename identity, or corrupt local state pauses the run.

## Final audit

- [ ] Final non-exported items are only policy skips or source-note problems.
- [ ] Audit reports counts and metadata for readable text, readable-empty, upgraded, already-converted readable, attachments, sensitive skips, media/photo skips, source-note unavailable, manual review conflicts, and suffix cleanup.
