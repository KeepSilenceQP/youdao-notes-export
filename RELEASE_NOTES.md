# Release Notes

## v0.1.0-rc

Experimental release candidate for exporting Youdao Cloud Notes to local artifacts.

Verified capabilities:

- portable dependency checking without auto-installing dependencies;
- config/env override contract for Python, Youdao CLI, output root, browser profile, batch size, and inventory retry/heartbeat settings;
- read-only inventory with stdout JSONL heartbeat;
- fixed-size group planning;
- background run-groups execution with stdout/log JSONL heartbeat;
- visible Playwright persistent-profile workflow for controlled legacy `.note` upgrade fixtures;
- final audit and evidence fields for converted notes.

Unreleased hardening after v0.1.0-rc:

- scoped inventory now preserves the atomic `inventory.tmp.jsonl` -> `inventory.jsonl` contract even when a search matches zero notes;
- supervisor delivery docs now require one delivery attempt per `group-complete` and distinguish stdout/log observation from real user-visible delivery;
- added `scripts/verify_supervisor_contract.py` for no-cloud verification of child stdout consumption, progress polling, sink success/failure records, env/config discovery, and delivery-required fail-closed behavior;
- added `scripts/local_outbox_delivery_sink.py` as a local/CI sink fixture. It verifies the sink contract only and is not evidence of real platform delivery.

Known limitations:

- requires a separately installed and configured `youdaonote` CLI;
- legacy note upgrade mutates cloud state and requires explicit `--allow-cloud-mutation`;
- `cleanup-renames` is conservative and should be verified before relying on it for broad cloud cleanup;
- third-party agents must consume runner heartbeat and relay it to users; this package provides a channel-neutral example but no platform-specific messaging integration.
