# Portable dependency contract: check-only, no auto-install

Session lesson from the 2026-05-05 Youdao Notes Export packaging work.

## Problem

The first public-skill draft mixed two concerns:

1. the portable dependency requirements of the skill; and
2. a local machine incident where the active agent runtime Python differed from the Python interpreter that had Playwright installed.

That made the skill less reusable: public documentation should not encode one user's machine layout, agent venv path, Xcode/system Python path, or private collaboration rules.

## Recommended contract

For this class of skill package, dependencies are **declared and checked**, not silently installed.

The skill/package should:

- declare required dependencies;
- provide a deterministic checker, e.g. `scripts/check_env.py`;
- support config-file and environment-variable injection;
- preflight before any cloud mutation;
- emit explicit install hints when dependencies are missing;
- stop/pause before mutation if the selected environment is not ready.

The skill/package should not:

- install Python packages automatically during skill load/use;
- install browser binaries automatically;
- mutate shell startup files or global environment variables;
- assume the agent runtime Python is the same interpreter used for browser automation;
- document publisher/local-machine-specific paths in public instructions;
- treat missing dependencies as item-level export failures.

## Environment variable contract

Use portable `YOUDAO_EXPORT_*` variables as operator-provided overrides:

```bash
YOUDAO_EXPORT_PYTHON_BIN
YOUDAO_EXPORT_CLI
YOUDAO_EXPORT_OUTPUT_ROOT
YOUDAO_EXPORT_BROWSER_PROFILE_DIR
YOUDAO_EXPORT_BATCH_SIZE
YOUDAO_EXPORT_INVENTORY_MAX_ATTEMPTS
YOUDAO_EXPORT_INVENTORY_RETRY_DELAY_SECONDS
YOUDAO_EXPORT_INVENTORY_HEARTBEAT_SECONDS
```

Recommended precedence:

```text
defaults < config file < YOUDAO_EXPORT_* environment variables < explicit CLI flags/wrapper arguments
```

The current runner implements defaults, config, and environment variables. If future CLI flags are added, keep them as the highest-precedence override.

## Preflight behavior

Before `run-groups --allow-cloud-mutation`, check the selected `python_bin`, not merely `sys.executable`:

```bash
<python_bin> -c 'from playwright.sync_api import sync_playwright; ... launch chromium ...'
```

If it fails, return a dependency error with explicit commands such as:

```bash
<python_bin> -m pip install playwright
<python_bin> -m playwright install chromium
```

Do not run any item/cloud mutation until this check passes.

## Documentation rule

Public `SKILL.md` should phrase this generically:

> Configure `python_bin` or `YOUDAO_EXPORT_PYTHON_BIN` to a Python interpreter where Playwright and Chromium are installed. The checker reports missing dependencies but never installs them automatically.

Avoid local phrasing such as:

- a specific user's name;
- a specific home path;
- a specific agent venv path;
- a specific system Python path;
- private chat-channel obligations.

Those belong in private memory or session notes, not the public skill package.

## Verification checklist

- `python3 -m py_compile scripts/youdao_export_all.py scripts/check_env.py` passes.
- `python3 scripts/check_env.py --config templates/export_config.example.yaml` reports JSON with `dependency_model=check_only_no_auto_install`.
- `health --dry-run` states that dependencies are checked but not installed.
- environment overrides such as `YOUDAO_EXPORT_BATCH_SIZE=2` are consumed by `load_config()`.
- a no-mutation chain still runs: `inventory -> plan-groups -> run-groups -> cleanup-renames -> audit`.
- `SKILL.md` has no local-machine or publisher-specific dependency assumptions.
