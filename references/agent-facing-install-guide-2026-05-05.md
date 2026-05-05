# Agent-facing install guide update (2026-05-05)

## Context

During the Youdao Notes Export packaging session, the user clarified the expected installation experience: a future AI agent should be able to find/install the skill, read the skill documentation, check dependencies, ask before installing anything with side effects, configure the environment, and then run the export flow.

## Reusable lesson

A publishable skill README must be machine-actionable for an agent, not just descriptive for a human. For this class of skill, document:

1. The dependency model: check/declare/consume dependencies, but do not auto-install packages, browser binaries, CLIs, shell profile changes, or logins.
2. Explicit install commands for verified dependencies:
   - Python 3.9+ platform examples.
   - Playwright/Chromium using the selected interpreter:
     - `<python_bin> -m pip install playwright`
     - `<python_bin> -m playwright install chromium`
3. Do not invent unverified CLI installation commands. For `youdaonote`, require official/project-specific instructions or an already installed path, then configure `cli_path` or `YOUDAO_EXPORT_CLI`.
4. Provide config/env contract: defaults < config file < `YOUDAO_EXPORT_*` environment variables.
5. Provide a portable checker command before any mutation:
   - `python3 scripts/check_env.py --config export_config.yaml`
   - `python3 scripts/youdao_export_all.py health --config export_config.yaml --dry-run`
6. Provide an agent setup recipe that includes user approval before installs or persistent local changes.
7. Include background execution and heartbeat forwarding instructions for calling agents.
8. Include publishing hygiene: do not publish local `runs/`, browser profiles, backups, logs, screenshots, or resolved configs.

## Files updated

- `README.md` now includes an `Agent setup guide`, install/config/check commands, heartbeat handling, and publishing hygiene.
- `SKILL.md` should point future agents to `README.md` as the agent-facing install/run guide, while keeping stable operational rules in the skill itself.
