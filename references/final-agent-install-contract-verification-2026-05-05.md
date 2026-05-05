# Final agent install contract verification — 2026-05-05

## Context

During the public-readiness pass for `youdao-notes-export`, the README was upgraded from a short usage note into an agent-facing installation guide. The user explicitly wanted the install guide to be complete enough that an AI agent can install/use the skill safely after installing dependencies.

## Core lesson

For an agent-installable skill, documentation and scripts must agree on the same portable runtime contract:

```text
defaults < export_config.yaml < YOUDAO_EXPORT_* environment variables
```

The README/SKILL/checker/runner should all list and honor the same environment variables. A mismatch between docs and code is a release blocker, even if the local machine works.

## Required environment contract

The final verified contract includes:

- `YOUDAO_EXPORT_PYTHON_BIN` -> `python_bin`
- `YOUDAO_EXPORT_CLI` -> `cli_path`
- `YOUDAO_EXPORT_OUTPUT_ROOT` -> `output_root`
- `YOUDAO_EXPORT_BROWSER_PROFILE_DIR` -> `browser_profile_dir`
- `YOUDAO_EXPORT_BATCH_SIZE` -> `batch_size`
- `YOUDAO_EXPORT_INVENTORY_MAX_ATTEMPTS` -> `inventory_max_attempts`
- `YOUDAO_EXPORT_INVENTORY_RETRY_DELAY_SECONDS` -> `inventory_retry_delay_seconds`
- `YOUDAO_EXPORT_INVENTORY_HEARTBEAT_SECONDS` -> `inventory_heartbeat_seconds`

`check_env.py` must parse all of them, and integer fields must become integers rather than strings.

## Python interpreter pitfall

Do not assume the Python interpreter that launches the agent is the same interpreter that has Playwright installed.

The runner must treat `python_bin` / `YOUDAO_EXPORT_PYTHON_BIN` as the browser-automation interpreter. This affects:

- `health` / Playwright preflight;
- `browser-login`;
- `run-groups --allow-cloud-mutation` foreground path;
- `run-groups --background` subprocess path.

A subtle release blocker found in the final check: `check_env.py` and `health` could pass against configured `python_bin`, but `browser-login` and foreground mutation still imported Playwright from the current interpreter. Fix by delegating Playwright commands to `python_bin` when current `sys.executable` differs.

Add a one-shot delegation guard such as `YOUDAO_EXPORT_PYTHON_BIN_DELEGATED` because macOS shims/wrappers can make `python3` path resolution differ from `sys.executable` even after delegation.

## Agent-facing README requirements

The README should be machine-actionable for a calling agent and include:

1. Dependency policy: the skill checks dependencies but does not auto-install packages, browser binaries, CLIs, shell profile changes, or login state.
2. Python 3.9+ install examples for common platforms.
3. Playwright/Chromium install commands using the selected interpreter:

   ```bash
   <python_bin> -m pip install playwright
   <python_bin> -m playwright install chromium
   ```

4. `youdaonote` CLI guidance without inventing an unverified package-manager command. Ask for official/project-specific install instructions or an explicit installed path.
5. `export_config.yaml` plus temporary `YOUDAO_EXPORT_*` examples.
6. `scripts/check_env.py --config export_config.yaml` as the first dependency check.
7. `browser-login` instructions for persistent visible profile.
8. Full flow: inventory -> plan-groups -> run-groups -> progress watch -> cleanup-renames -> audit.
9. Calling-agent obligations: ask before installs/persistent changes, run long jobs in background, record run_dir/log/progress, consume stdout heartbeat, relay compact progress, and avoid long blocking `process.wait` loops in the active chat.
10. Publishing hygiene: do not publish `runs/`, screenshots, `*.bak*`, `__pycache__`, logs, resolved config, browser profiles, or local private artifacts.

## Verification recipe used

A final no-mutation verification used a fake `youdaonote` CLI and temporary output root:

- `python3 -m py_compile scripts/youdao_export_all.py scripts/check_env.py scripts/youdao_progress_watch.py scripts/youdao_browser_upgrade.py`
- create fake `youdaonote` supporting `check`, `search`, and `read`;
- set all `YOUDAO_EXPORT_*` overrides;
- run `scripts/check_env.py --config <tmp-config>`;
- run scoped inventory against fake search;
- assert:
  - checker sees all env overrides;
  - integer env values are ints;
  - runner `load_config()` sees all env overrides;
  - `config.resolved.json` records overridden values;
  - `progress.json.phase == inventory-complete`;
  - stdout contains heartbeat events including `inventory-complete`;
  - README, runner, and checker all mention the same env variables;
  - README fenced code blocks are balanced;
  - runner contains `python_bin` delegation and recursion guard.

## Future maintenance rule

Whenever README/SKILL adds a config or environment variable, update all three surfaces in the same patch:

1. `README.md` / `SKILL.md` docs;
2. `templates/export_config.example.yaml`;
3. `scripts/check_env.py` and `scripts/youdao_export_all.py` parsing/behavior.

Then run the no-mutation fake-CLI contract verification before claiming installability.
