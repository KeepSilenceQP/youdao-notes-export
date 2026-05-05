# GitHub readiness for Youdao Notes Export

The package should be publishable without publisher-specific state or local machine environment assumptions.

## Must not include

- API keys or CLI config contents.
- the user's note bodies.
- user-specific fileIds as required defaults.
- downstream-ingestion logic or references in the export skill.

## Should include

- `SKILL.md` for agent usage.
- `README.md` for human installation.
- `scripts/youdao_export_all.py` as the unified entry.
- `scripts/youdao_browser_upgrade.py` as the verified visible-Playwright upgrade engine.
- `scripts/youdao_progress_watch.py` for progress reporting.
- `templates/export_config.example.yaml`.
- References summarizing verified behaviors and known limitations.

## Portability notes

- CLI path must be configurable.
- Output root must be configurable.
- Browser profile dir must be configurable.
- Cloud mutation must require explicit opt-in.
- Default mode should be dry-run/read-only.

## Release gate

Do not publish or describe the package as install-and-use until:

- portable scripts have no required user-specific absolute paths;
- all advertised one-shot phases are implemented or explicitly marked unsupported;
- a dry-run works from a clean config file;
- a controlled legacy-note upgrade sample works through visible Playwright persistent profile;
- final audit classifies remaining non-exported items only as policy skips or source-note problems.

## User-visible guarantee

With a working CLI, available Youdao service, and logged-in visible Playwright profile, the runner should complete the export. Remaining non-exported items should be policy skips or source-note problems, both reported with metadata.
