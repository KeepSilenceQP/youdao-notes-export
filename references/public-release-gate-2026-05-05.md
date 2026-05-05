# Public release gate lessons — 2026-05-05

Context: converting the Youdao Notes Export local skill/package from Qin Peng's local working copy into a package suitable for public GitHub release.

## Lessons to reuse

1. **Do not publish the working skill directory directly.** It may contain `runs/`, screenshots, `config.resolved.json`, group results, ledgers, `__pycache__/`, and backup files. Create a clean release staging repo and copy only publishable sources/docs/templates.
2. **Interpreter mismatch is common in Hermes sessions.** `python` may point at the Hermes Agent venv while Playwright was installed under system `python3` or another venv. Make `python_bin` config-driven and run preflight in the same interpreter used by `run-groups`.
3. **PyYAML may be absent in the interpreter that has Playwright.** Either document PyYAML as a dependency or provide a minimal parser for the example config subset.
4. **Browser login loss is a global pause, not item failure.** If the persistent profile lands on Youdao `/signIn/` or visible login UI, pause `run-groups` as `browser_login_required` before processing additional items.
5. **Clear stale progress pause fields.** When a run resumes or completes, remove `pause_reason`, `user_action_required`, and similar stale fields so watcher output reflects current state.
6. **Keep progress output channel-neutral, but keep active chat updates.** Public scripts should emit stdout + `progress.json`; the calling agent/wrapper decides whether to deliver via WeChat/Slack/etc. In Qin Peng's active chat, still proactively send low-noise updates at key nodes.
7. **Version honestly.** If dry-run, preflight, and login-pause behavior are verified but a logged-in successful legacy-note mutation sample has not yet passed after packaging, publish as `v0.1.0`/early release rather than `v1.0.0`.

## Minimal publishable file set

```text
README.md
SKILL.md
templates/export_config.example.yaml
scripts/youdao_export_all.py
scripts/youdao_browser_upgrade.py
scripts/youdao_progress_watch.py
references/*.md   # only generic docs; exclude private run transcripts/data
.gitignore
LICENSE
```

## Must exclude

```text
runs/
__pycache__/
*.pyc
*.backup-*
*.log
.DS_Store
config.resolved.json
screenshots/
group_results/
```

## Release-gate probes used

- `python3 -m py_compile scripts/*.py`
- scoped fixture chain: `inventory -> plan-groups -> run-groups(no mutation) -> audit -> progress_watch`
- mutation-mode login-pause probe: expect rc=3, `PAUSED.json`, `pause_reason=browser_login_required`, zero item result rows
- static scan publishable files for local paths, personal names, company names, credentials, note bodies, and machine-specific assumptions
