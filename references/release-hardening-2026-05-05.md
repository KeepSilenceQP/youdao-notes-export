# v0.1.0-rc Release Hardening Lessons — 2026-05-05

## Trigger

Use this note when preparing `youdao-notes-export` for public/GitHub distribution or judging whether the package is "download and use" ready.

## Lessons captured

1. **Do not publish the working skill directory directly.** It may contain `runs/`, `runs_cleanroom/`, screenshots, `__pycache__`, `*.bak*`, local `export_config.yaml`, `config.resolved.*`, logs, browser profiles, or note export bodies.
2. **Publish as experimental unless broader clean-room mutation coverage exists.** The controlled legacy upgrade flow is verified, but public wording should be `v0.1.0-rc / experimental release candidate`, not `production-ready` or turnkey for all accounts.
3. **Clean-room verification can itself dirty the release directory.** If clean-room tests are run from the candidate directory, remove generated `runs*`, copied local config, caches, and exports before the final scan.
4. **Expected-count gate is mandatory for controlled fixtures.** After scoped inventory, compare actual `inventory.jsonl` count with an expected fixture count. Do not proceed to mutation if the count is wrong; fix fixture setup or scope first.
5. **Reference heartbeat consumer belongs in the package.** Runner stdout heartbeat is not enough for third-party agent use; provide a channel-neutral wrapper example that consumes JSONL heartbeat and emits compact summaries without embedding WeChat/Telegram/Slack credentials.
6. **Scan after adding verification notes.** Even documentation can introduce local absolute paths or secret-like examples. Re-scan after every late file write.

## Minimal release gate

Before reporting GitHub-ready for `v0.1.0-rc`:

```text
1. Create a clean package/repo directory.
2. Include only README.md, SKILL.md, scripts/, templates/, references/, .gitignore, LICENSE, RELEASE_NOTES.md.
3. Exclude runtime outputs and local/private config.
4. Run py_compile for scripts.
5. From the clean package, run check_env, health --dry-run, inventory, expected-count check, plan-groups, heartbeat wrapper run, and audit.
6. Remove all clean-room outputs.
7. Scan for runtime artifacts, private absolute home paths, and obvious secret values.
8. State the release as experimental/RC unless broad account mutation has been independently audited.
```

## Safe public wording

Recommended:

```text
Experimental release candidate for exporting Youdao Cloud Notes to local artifacts. Verified on controlled fixtures. Requires separately installed/configured youdaonote CLI. Cloud mutation requires explicit --allow-cloud-mutation and user approval.
```

Avoid:

```text
production-ready
one-click for all accounts
fully automated cleanup
turnkey cloud migration
```
