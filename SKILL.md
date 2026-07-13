---
name: youdao-notes-export
description: "Export Youdao Cloud Notes end-to-end using the verified CLI + visible Playwright workflow: inventory, direct read, legacy note upgrade, retries, cleanup, progress sync, and final audit."
---

# Youdao Notes Export

Use this skill when the task is to export, read, upgrade, clean up, or audit Youdao Cloud Notes. This skill focuses only on Youdao Cloud Notes export artifacts and audit reports.

**Public status rule:** unless broader clean-room mutation coverage exists, describe public packages as `v0.1.0-rc / experimental release candidate`, not production-ready or turnkey. Third-party users must install/configure the external `youdaonote` CLI, run scoped validation, pass expected-count fixture gates, and approve every cloud mutation explicitly.

This skill intentionally documents only workflows that were verified in practice during the 2026-05 Youdao export project. Do not add speculative APIs or unverified browser fallback paths.

## Goal and success definition

Given a configured `youdaonote` CLI and a logged-in visible Playwright browser profile, the export runner should complete the whole account export in one resumable batch run:

1. inventory all cloud notes/files;
2. directly read everything readable through CLI;
3. upgrade legacy normal `.note` items that require Youdao Web UI upgrade;
4. reconcile old/new fileIds and delete only verified old originals/duplicates to the recycle bin;
5. keep `.clip` as `.clip`;
6. clean converted suffixes such as final English `(1)/(2)/(3)` when safe;
7. write final exported content, metadata, ledgers, failure classifications, and an audit report.

At final audit, remaining non-exported items should be only:

- **policy skips**: sensitive credentials/ID/bank data, photo/media libraries, non-note attachments, welcome templates, intentionally skipped low-value items;
- **source-note problems**: the note itself is unavailable/corrupt, including cases where the official Youdao client also reports note-open failure.

A failed script decision, stale ledger, empty-body misclassification, service-503 fail-open, or unverified rename/delete must not be a reason for non-export.

## Verified dependencies

Dependency policy: this skill is easy to check and configure, but it does **not** install packages, browser binaries, CLIs, write shell profiles, or log in automatically. The user/operator installs dependencies explicitly, then points the runner at them through config or environment variables.

For agent-facing installation and first-run guidance, read `README.md` as part of the skill, especially its `Agent setup guide`. The README is the executable onboarding surface for agents/operators; this `SKILL.md` is the durable operating contract.

Required:

- Python 3.9+.
- Playwright installed in the selected Python interpreter.
- Playwright Chromium installed for that interpreter.
- Verified `youdaonote` CLI installed and configured.
  - CLI path must be configured by `export_config.yaml`, `YOUDAO_EXPORT_CLI`, or resolvable from `PATH`.
  - The config file may contain credentials; never print it.
- Network access to Youdao Cloud Notes.
- Writable local output directory.

Portable configuration inputs:

| Setting | Config key | Environment variable | Default |
| --- | --- | --- | --- |
| Python interpreter for runner/browser automation | `python_bin` | `YOUDAO_EXPORT_PYTHON_BIN` | `python3` |
| Youdao CLI command/path | `cli_path` | `YOUDAO_EXPORT_CLI` | `youdaonote` |
| Local run output root | `output_root` | `YOUDAO_EXPORT_OUTPUT_ROOT` | `~/.youdao-notes-export/runs` |
| Persistent browser profile directory | `browser_profile_dir` | `YOUDAO_EXPORT_BROWSER_PROFILE_DIR` | `~/.youdao-notes-export/browser-profile` |
| Group size | `batch_size` | `YOUDAO_EXPORT_BATCH_SIZE` | `10` |
| Inventory retry attempts | `inventory_max_attempts` | `YOUDAO_EXPORT_INVENTORY_MAX_ATTEMPTS` | `3` |
| Inventory retry delay seconds | `inventory_retry_delay_seconds` | `YOUDAO_EXPORT_INVENTORY_RETRY_DELAY_SECONDS` | `30` |
| Inventory heartbeat seconds | `inventory_heartbeat_seconds` | `YOUDAO_EXPORT_INVENTORY_HEARTBEAT_SECONDS` | `600` |
| Host delivery command | `delivery_command` | `YOUDAO_EXPORT_DELIVERY_COMMAND` / `AGENT_DELIVERY_COMMAND` / `HERMES_DELIVERY_COMMAND` | unset |
| Require delivery sink | `delivery_required` | `YOUDAO_EXPORT_DELIVERY_REQUIRED` / `AGENT_DELIVERY_REQUIRED` / `HERMES_DELIVERY_REQUIRED` | `false` |

Recommended local paths:

- Skill package: source/docs/templates only.
- User config: `~/.config/youdao-notes-export/export_config.yaml`.
- Runtime artifacts: `~/.youdao-notes-export/runs/`.
- Persistent browser profile: `~/.youdao-notes-export/browser-profile`.

Recommended dependency check:

Qin Peng's local canonical browser-use/Playwright interpreter is:

```text
/Users/bytedance/.hermes/tools/browser-use/.venv/bin/python
```

For local Youdao export runs on Qin Peng's Mac, prefer setting:

```bash
export YOUDAO_EXPORT_PYTHON_BIN=/Users/bytedance/.hermes/tools/browser-use/.venv/bin/python
```

```bash
python3 scripts/check_env.py --config ~/.config/youdao-notes-export/export_config.yaml
```

The checker reports missing dependencies and install hints, but never installs anything. If dependencies are missing, install them explicitly, for example:

```bash
<python_bin> -m pip install playwright
<python_bin> -m playwright install chromium
```

Required for legacy normal-note upgrade:

- Playwright with Chromium installed in the configured `python_bin` interpreter.
- Before `run-groups --allow-cloud-mutation`, preflight that Playwright imports and Chromium launches in that same interpreter. If missing, stop before mutation and ask the user/operator to install dependencies; do not classify missing Playwright as an item-level export failure.
- A **visible Playwright persistent profile**. The user scans the Youdao login QR once; the script reuses that profile for DOM-level old-note upgrade.
- Browser login/profile availability is a global preflight. If navigation lands on `/signIn/` or obvious login UI, pause the whole upgrade phase as `browser_login_required`; do not turn every item into `page_target_mismatch`.
- Do not use unverified browser schemes in the main flow. The verified approach is visible Playwright + persistent user data dir.

## Safety defaults

- Default mode is read-only/dry-run.
- Any cloud mutation requires an explicit flag such as `--allow-cloud-mutation`.
- Cloud mutations include UI upgrade, old-note deletion, duplicate deletion, and rename cleanup.
- Deletion means Youdao recycle bin only. Never clear the recycle bin.
- Do not print note bodies that may contain secrets. Sensitive-looking notes are metadata-only skips unless the user explicitly opts in.

## One-shot batch architecture

Use fixed immutable groups, isolated result files, and resumable ledgers.

Recommended run layout:

```text
~/.youdao-notes-export/runs/<run_id>/
  config.resolved.yaml
  inventory.jsonl
  groups/group_001.json
  groups/group_002.json
  group_results/group_001.results.jsonl
  group_summaries/group_001.summary.json
  failures/retryable_failed_items.jsonl
  failures/manual_review_items.jsonl
  failures/source_note_unavailable_items.jsonl
  failures/skipped_items.jsonl
  actions/pre_delete_journal.jsonl
  actions/post_delete_journal.jsonl
  progress.json
  final_audit.json
```

Run-id/path rule: pass a **bare run id** to commands that expect `--run-id`. Do not pass a full output-root path such as `~/.youdao-notes-export/runs/<id>` unless the command explicitly expects `--run-dir`; otherwise some implementations may create nested output paths. For later phases, prefer the emitted `run_dir` path from the prior command output.

Batch rules:

1. Generate groups once from inventory/classification; do not dynamically reload candidates in each loop.
2. Each group is independent and immutable.
3. Default group size is 10, but users can override it in natural language. If the prompt says "每 N 个一组" / "batch size N", pass that to `plan-groups --batch-size <N>`. Command-line `--batch-size` overrides config `batch_size`, which overrides the default 10.
4. Ordinary item failures are written to failure ledgers and processing continues.
5. Retry uses a separate retry group set; do not pollute the primary pass.
6. Resume reads existing group results and continues unfinished groups/items.
7. A group is done only when every item has a terminal status.

## Unified state machine

The runner should expose these phases:

```text
health -> inventory -> direct-read -> classify -> plan-groups -> run-groups
-> reconcile -> retry -> active/manual classification -> cleanup-renames -> audit -> package
```

Each phase must update `progress.json` with at least:

```json
{
  "run_id": "...",
  "phase": "run-groups",
  "current_group": "group_012",
  "groups_done": 11,
  "groups_total": 58,
  "items_done": 107,
  "items_total": 580,
  "success": 93,
  "skipped": 9,
  "failed_non_blocking": 5,
  "paused": false,
  "last_update": "..."
}
```

## Progress sync and background execution

Long exports must run in a background subprocess so the main agent remains responsive.

At start, record:

- process/session id;
- log path;
- `progress.json` path;
- stop condition;
- heartbeat cadence.

Recommended heartbeat:

- every completed group or every 10 minutes, whichever comes first;
- immediately on service outage, login loss, pause, process exit, or completion.

Do not merely promise progress updates. The runner/watch script must produce compact, channel-neutral heartbeat messages through stdout and `progress.json`. Do not bake WeChat, Telegram, Slack, or any other messaging platform into this skill; concrete delivery is the responsibility of the installed Hermes environment, wrapper script, cron job, or calling agent.

### Portable runner heartbeat contract

The runner must emit channel-neutral heartbeat events that can be consumed by any agent, wrapper, or scheduler. At minimum, emit a compact stdout line and update `progress.json`:

- when the job starts, including `run_dir`, process/session id when available, phase, total groups/items, and stop condition;
- after inventory completes;
- after group planning completes;
- after each completed item or group;
- every configured heartbeat interval if no item/group completes;
- immediately on login required, service outage, pause, retry exhaustion, unsafe mutation state, or other user-action-required condition;
- when the process exits, including exit code and final phase;
- after final audit completes.

Recommended stdout format is either a single-line human-readable message prefixed with `HEARTBEAT` or one JSON object per line, for example:

```text
HEARTBEAT phase=run-groups items_done=3 items_total=11 groups_done=0 groups_total=2 paused=false
```

or:

```json
{"type":"heartbeat","phase":"run-groups","items_done":3,"items_total":11,"groups_done":0,"groups_total":2,"paused":false}
```

The heartbeat payload should be safe to forward directly: no note body, no credentials, no sensitive paths beyond the local run directory when needed for debugging.

### Calling-agent supervisor contract

When an agent uses this skill for a long-running export/test/upgrade/publish run, it must act as a **supervisor**, not just a command launcher. The skill is channel-neutral: it does not know whether the host uses WeChat, Telegram, Slack, Discord, email, local desktop notifications, or an internal agent bus. The host/calling agent owns user notification.

A valid supervisor must:

1. Record the process/session id when available, stdout log path, `run_dir`, `progress.json` path, group-result path, `agent_delivery_log.jsonl` path, stop condition, and heartbeat cadence.
2. Observe progress through at least one portable source:
   - **foreground child mode**: run `scripts/agent_heartbeat_consumer_example.py --sink-command <host-deliver-command> -- ... youdao_export_all.py run-groups ...` so the supervisor consumes runner stdout JSONL heartbeat directly; or
   - **background/detached mode**: start `youdao_export_all.py` in the host's background-process system, then run `scripts/agent_heartbeat_consumer_example.py --poll-progress <run_dir>/progress.json --sink-command <host-deliver-command> ...` or an equivalent poller; or
   - **external scheduler/watcher mode**: cron/job runner/agent gateway periodically reads `progress.json`, group results, and audit output and emits the same delivery records.
3. Relay compact heartbeat messages to the user through the host's active conversation/channel at the agreed cadence. By default, deliver phase completion, every `group-complete`, pause/error/login-required/service-outage/unsafe-mutation, `run-groups-complete`, `audit-complete`, and process exit.
4. Verify delivery when the host platform exposes delivery errors. If delivery fails, record `delivered=false` with the error and use a documented fallback.
5. Treat `agent_delivery_log.jsonl` or an equivalent host-agent delivery record as release/test evidence. Runner stdout/log heartbeat alone does not prove user-visible sync. Default stdout sink must be recorded as observation-only (`delivered=false`) unless explicitly used for a local CLI user who is directly watching the terminal.
6. Do **not** hold the active chat turn open with long `process.wait` loops solely to watch progress. Long waits can cause the platform to show an interrupt message when the user sends a new chat message. Prefer background process + independent supervisor/poller + short visible updates.

Anti-patterns:

- Launching a long job and only reporting the final result.
- Assuming stdout/log lines mean the user was notified.
- Depending on one platform adapter inside this skill.
- Treating delivery failures as success because progress is still available in local files.


### Host delivery sink discovery

The supervisor supports host sink discovery without binding the skill to any platform. Discovery order:

1. `--sink-command <host-agent-deliver-command>` CLI argument.
2. Environment variables: `YOUDAO_EXPORT_DELIVERY_COMMAND`, `AGENT_DELIVERY_COMMAND`, `HERMES_DELIVERY_COMMAND`.
3. Config key: `delivery_command`.

Delivery can be required by `--delivery-required`, `YOUDAO_EXPORT_DELIVERY_REQUIRED=true`, `AGENT_DELIVERY_REQUIRED=true`, `HERMES_DELIVERY_REQUIRED=true`, or config key `delivery_required: true`. When required and no sink is discovered, the supervisor must fail closed before launching or polling a long task.

Use `python3 scripts/agent_heartbeat_consumer_example.py --config ~/.config/youdao-notes-export/export_config.yaml --check-delivery` as preflight. For user-visible notification tests, set delivery required; otherwise the run may only prove local observation, not actual user notification.

Host command contract: receive one compact summary on stdin; exit 0 only after the host platform/agent accepted/sent the message; exit non-zero with an error reason when delivery failed. Real platform delivery is owned by the host agent and cannot be universally verified by this public skill.

### Per-group notification rule

For long `run-groups` jobs, every `group-complete` event must trigger one delivery attempt. Do not silently merge multiple completed groups into one user-visible update. If the host channel rate-limits messages, the host sink should pace/retry/back off while preserving the one-group-one-attempt semantics and recording failures in `agent_delivery_log.jsonl`. A notification validation is not complete unless a real host sink has been attached and expected `group-complete` records are `delivered=true`.

When testing this class of skill, validate both layers:

1. **Skill progress layer**: runner/group files and `agent_delivery_log.jsonl` record each group independently.
2. **Host-agent delivery layer**: an external AI agent or host bridge reads the README/SKILL contract, provides `AGENT_DELIVERY_COMMAND`/`--sink-command`, and proves user-visible delivery by successful host-sink exit codes. Local file/outbox sinks may be useful as unit probes, but they are not evidence that a user received progress messages.

## CLI rules

Use the verified high-level CLI for normal operations:

```bash
youdaonote check
youdaonote list -f <parentId>
youdaonote read <fileId>
youdaonote rename <fileId> <newName>
```

Observed rule:

- `youdaonote read <fileId>` is successful when exit code is 0 and output does not contain `获取笔记内容失败`.
- Empty stdout is still a readable-empty note. Do **not** require `chars > 0`.
- Do not rely on low-level MCP `renameNote` for converted `WEB...` entries; it was observed returning success/null while the displayed cloud name did not change. Use high-level `youdaonote rename` and verify with `list -f <parentId>`.

## Inventory and classification

Inventory is a read-only discovery phase. Its job is to list every cloud-visible object into a local immutable manifest with stable identifiers and enough metadata for later direct-read, upgrade, grouping, and audit. It must not read note bodies, upgrade legacy notes, delete, rename, or perform final failure attribution.

Keep inventory intentionally simple. In practice this phase has few edge cases, so do not build complex page-level checkpoint/resume or a durable cursor state machine. The preferred behavior is run-level clean retry:

- write partial results only to `inventory.tmp.jsonl`;
- on success, atomically rename it to `inventory.jsonl`;
- on recoverable/self-closable failures such as transient timeout, parse failure, or service hiccup, discard the tmp file and restart from the cloud root;
- record every try in `inventory_attempts.jsonl`;
- update `progress.json` during the run with attempt number, scanned directories, pending directories, seen items, pages done, and last error when applicable.

Only pause inventory for issues the user must fix, such as login/session expiry, missing CLI/configuration, unwritable local output, or repeated clean retries that fail in the same phase. Do not ask the user to handle transient network/service/page errors that can be self-closed by a clean retry.

For full exports, recursive inventory is the default. For controlled validation runs, keep the same runner chain but scope the `inventory` phase instead of hand-writing groups. Use `--search-keyword <keyword>` plus `--title-regex <full-match-regex>` to collect only the prepared fixture notes, then continue with `plan-groups -> run-groups -> audit`. This avoids full-account traversal timeouts while still testing the package path end-to-end.

Zero-result scoped inventory is a valid no-mutation smoke path and must exit cleanly. If a runner writes only `inventory.tmp.jsonl` on success and then renames it, ensure the zero-result case still creates an empty tmp file before rename; otherwise a harmless no-match smoke can fail with `FileNotFoundError: inventory.tmp.jsonl -> inventory.jsonl`. Classify that as a runner boundary bug, not a browser-use/Playwright migration failure.

Important pitfall: a broad `youdaonote search <keyword>` result can be incomplete even when exact fixture titles exist. If expected-count validation fails and the user says the missing documents are present, do not conclude they are absent. Run exact-title searches such as `youdaonote search 'test3.note'`, and when the fixture parent folder is known, prefer `youdaonote list -f <parentId>` as the authoritative read-only source because it verifies all sibling fixture names and provides the parentId needed by browser upgrade. Only proceed to mutation after the corrected inventory count equals the expected count. See `references/scoped-search-parent-list-fallback-2026-05-05.md`.

Service outage detection must be precise: do not pause merely because output contains the substring `503`; Youdao ids can contain those digits. Fail closed only on explicit service-unavailable signals such as `SSE error`, `Non-200 status code (503)`, `Service Unavailable`, `HTTP 503`, or `status code 503`.

Classify every item after inventory and before mutation.

Classifications:

- `readable_text`: CLI read succeeds with non-empty or empty body.
- `legacy_note_upgrade_required`: `.note` read fails with content-fetch failure and is not sensitive/attachment.
- `non_note_attachment`: `.pdf`, `.doc`, `.docx`, `.jpg`, `.png`, `.zip`, `.xlsx`, `.pptx`, etc.; do not run note-body upgrade.
- `sensitive_metadata_only`: titles/paths suggesting passwords, accounts, credentials, tokens, ID cards, bank cards, root passwords.
- `media_or_photo_library`: image library/photo/media notes where policy is metadata-only unless opted in.
- `source_note_unavailable`: the note itself cannot be opened/recovered; record metadata and continue.

## Legacy normal-note upgrade: verified browser workflow

Use visible Playwright with a persistent profile. The user logs in once by QR and the profile is reused.

For each legacy `.note` item:

1. Snapshot parent folder with `youdaonote list -f <parentId>` before UI work. If list fails with 503 or unexpected empty result, pause globally.
2. Before opening item URLs, verify that the persistent browser profile is logged in. A redirect to `/signIn/` or visible login/QR text is a global `browser_login_required` pause, not an item-level `page_target_mismatch`.
3. Open the standard target URL first:

   ```text
   https://note.youdao.com/web/#/file/<parentId>/note/<fileId>/
   ```

3. Verify target using URL/fileId and editor-pane title/title-base. Do not trust only the left list or full body text. If the current URL contains `/note/<id>/` and that id is not the old fileId, target verification must fail; Youdao can redirect stale old-note URLs to the last opened `WEB...` note, and body/title text alone is not sufficient evidence.
4. Only if the standard URL redirects or target verification fails, retry with search query:

   ```text
   https://note.youdao.com/web/#/file/<parentId>/note/<fileId>/?search=<urlencoded-title-base>
   ```

   Encode with `quote(title_base, safe='')`. This is a targeted fix for redirect/jump issues, not a suffix to append blindly to every URL.
5. Some notes cannot be found by text search. If `?search=` still cannot target the note, open the parent folder:

   ```text
   https://note.youdao.com/web/#/file/<parentId>/
   ```

   Click a visible exact target row by fileId when available, otherwise by strict title/title-base, then verify the editor target again. Opening the parent folder without selecting the row is not a valid target check.
6. If the target still cannot be verified, do **not** click upgrade. Record `page_target_mismatch` for this item and continue with the next item.
7. After target verification, click exact visible `去升级`, then exact visible `立即升级` when shown.
8. If the completion dialog asks whether to delete the old note, click exact visible `删除` scoped to the visible upgrade-completion dialog/modal, explicitly excluding `暂不删除` and avoiding hidden menu items that may also contain `删除`.
9. Snapshot the parent folder again and identify the new item by same parent + different/new fileId + strict normalized title-base equality after stripping extension and a final English numeric conversion suffix like `(1)`.
10. Verify the new item reads successfully by CLI using the rule above. Empty body is OK.
11. Verify old fileId absence if deletion was completed. If old still exists and a unique replacement is verified readable, delete only the old fileId to the recycle bin and verify.
12. Record old/new fileIds, old/new names, parentId, read result, deletion result, screenshots/logs if available, and final status.

## Automatic item-level recovery rules

The runner should close these cases without user intervention:

- Direct read failure for old `.note`: enqueue upgrade.
- Read success with empty body: mark `readable_empty`, export metadata/raw empty text, continue.
- Search text cannot find target: try parent-folder row selection.
- UI exact `删除` click hits a hidden element or fails after upgrade: reconcile live cloud state; if a unique new readable replacement exists, delete only old fileId via CLI and verify.
- Historical old fileId gone but exact same-title readable replacement exists: mark `already_converted_readable`, record replacement, continue.
- Old fileId exists and a unique readable same-parent/same-title-base replacement exists: delete old to recycle bin, verify, then cleanup rename if safe.
- Multiple readable replacements: choose keeper by fuller readable text first, then newer/higher version when available; delete old and duplicate replacements to recycle bin only when the duplicates are verified redundant; verify keeper remains.
- Non-note attachments: metadata-only skip, continue.
- Source note opens fail even in official client / cannot be recovered: write `source_note_unavailable_items.jsonl`, do not mutate, continue.

## Cleanup converted suffixes

After upgrades and reconciliation, scan current cloud names for a final English numeric suffix before extension, e.g.:

- `X(1).note` -> `X.note`
- `X(2).clip` -> `X.clip`

Rules:

1. Only match final English parentheses with digits. Do not remove Chinese parentheses such as `（二）`.
2. Do not remove normal middle-title parentheses such as `redhat e(enterprise) ...`.
3. Reread every candidate immediately before any delete/rename mutation. Treat `youdaonote read` as failed if stdout contains `获取笔记内容失败`, even when exit code is 0.
4. Do **not** blindly keep the unsuffixed title and delete the `(1)` entry. Legacy upgrade can leave the old unsuffixed fileId as an unreadable shell while the suffixed fileId is the real readable converted note.
5. If the unsuffixed candidate is absent from the current visible/searchable state or reads as failed, and the suffixed candidate is readable, keep the suffixed fileId and rename it to the clean target name, then verify by both `read <fileId>` and search/list returned title.
6. If target name does not exist in the same parent/current visible state, run high-level CLI `youdaonote rename <fileId> <targetName>` and verify by `list -f <parentId>` or precise search returned title/fileId.
7. If target exists and both entries are readable, compare content/hash. Only if content is identical, delete the redundant duplicate to recycle bin and verify keeper remains readable.
8. If content differs, readability changes between prechecks, search results are fuzzy/ambiguous, or candidates cannot be safely compared, abort mutation for that item and record `manual_review_name_conflict` / `state_changed_before_mutation`.
9. Remember `youdaonote search` is fuzzy: searching `X(1).note` may return `X.note` after rename. Verification must parse the returned actual title/fileId rather than trusting the query string.
10. If list/read returns explicit 503 or state is unknown after a mutation, pause cleanup phase and resume after service recovery.

## Real pause conditions

Most item-level failures should be recorded and skipped/continued. Pause only when automatic continuation is unsafe or impossible:

1. Global Youdao service outage or CLI connection failure, especially `SSE error: Non-200 status code (503)` across list/search/read.
2. Browser login/profile unavailable during an upgrade phase.
3. A cloud mutation was attempted, but follow-up verification cannot determine whether delete/rename succeeded or failed.
4. The runner cannot identify the object about to be deleted/renamed and the ambiguity cannot be isolated to a single manual-review item.
5. Local group/ledger/progress files are corrupt or mutually contradictory, making resume unsafe.
6. Browser login/profile redirects to Youdao sign-in or otherwise proves the persistent profile is not authenticated. Pause globally as `browser_login_required` and ask the user to run `browser-login`; do not keep processing items into `page_target_mismatch`.

Not pauses:

- one item cannot be opened;
- one item cannot be targeted by Web UI;
- one item is an attachment;
- one item is sensitive;
- one item has a name conflict with different content.

- Progress updates should clear stale pause fields (`pause_reason`, `user_action_required`, etc.) when a run resumes or completes; otherwise old failures can remain visible after later successful progress.

## Release and implementation completeness gate

Before claiming this skill/script package is GitHub-ready or install-and-use, verify all of these are true:

- No user-specific absolute paths remain as required defaults in portable scripts; CLI path, output root, browser profile dir, and report/inventory paths must be config-driven.
- The unified entry must not contain unresolved scaffold placeholders for core phases it advertises. If a phase is not implemented, the README/SKILL must label it clearly as unsupported rather than implying one-shot completion.
- Browser upgrade code must use the verified visible Playwright persistent-profile workflow, not unverified browser fallbacks.
- Inventory service-outage detection must not treat arbitrary `503` substrings in fileIds/parentIds as service failures; only explicit outage messages should pause the run.
- For controlled tests, scoped inventory via search/regex is acceptable and preferred over full-account traversal, but the test must still run `inventory -> expected-count fixture check -> plan-groups -> run-groups -> audit`.
- If scoped broad search misses expected fixture titles, run exact-title search and/or authoritative parent-folder `list -f <parentId>` before declaring the fixtures absent; parent-list inventory is acceptable when it preserves exact titles/fileIds/parentId and still passes expected-count.
- Do not proceed from controlled inventory to mutation when discovered fixture count differs from the expected count; fix fixture setup or scope first.
- A small end-to-end dry-run and at least one controlled legacy-note upgrade sample have been run after packaging changes.
- Runner stdout/log heartbeat has been verified, not just `progress.json`: run-groups start, item/group completion, run completion, cleanup completion, and audit completion should each emit single-line JSON heartbeat events that a calling agent can consume.
- User-visible heartbeat delivery has been verified through `scripts/agent_heartbeat_consumer_example.py --sink-command <host-deliver-command> --delivery-log ...` or an equivalent host-agent consumer: every `group-complete`, `run-groups-complete`, `audit-complete`, pause/error, and process exit must appear in `agent_delivery_log.jsonl` or the host delivery record with `delivered=true`; stdout-only records are observation-only and not sufficient for chat/agent platforms.
- After changing supervisor/delivery behavior, run the no-cloud probe `python3 scripts/verify_supervisor_contract.py`; it must prove child-stdout and progress-polling modes, stdout-only `delivered=false`, sink success `delivered=true`, sink failure `delivered=false` with error, env/config sink discovery, `--check-delivery`, and `delivery_required` fail-closed before child launch.
- The final audit must prove that any remaining non-exported items are policy skips or source-note problems, not runner omissions.

## Historical cleanup after a completed export

When Qin Peng wants to remove old temporary Youdao export files, do not delete historical `conversion_*` run directories directly. First build a self-contained clean package from the final value-filter candidate list by copying every candidate's full `raw_path` into a new `raw/` directory, copying value-filter outputs and gbrain reingest pages, preserving small audit ledgers/residue, and writing `manifest.json`/`manifest.jsonl` with newly computed `clean_sha256`. Verify the clean package independently, then move old run directories into a `.cleanup_trash_YYYYMMDD/` staging directory, verify again, and only then delete the trash. See `references/historical-export-cleanup-clean-package-2026-05-11.md` for the exact counts, layout, pitfalls, and deletion set from the practiced cleanup.

## Final audit checklist

A run is complete only when:

- all groups have terminal statuses;
- direct-read, upgrade, retry, active/manual classification, rename cleanup, and audit phases have run;
- retry candidates are exhausted or classified;
- remaining non-exported items are only policy skips or source-note problems;
- every cloud mutation has a pre/post journal and list/read verification;
- final verification uses parent-folder `youdaonote list -f <parentId>` plus direct `youdaonote read <fileId>` as authority. Do not rely on `youdaonote search` for final proof because search can be fuzzy, stale, or index-delayed after conversion/rename;
- every `upgrade_success` result persists evidence fields, not just a status: old fileId/name/parentId, final/new fileId/name, final read code/chars/hash/failed-text flag, old-id absence from parent list, delete/rename action result if any, and suffix-residual check;
- if result rows or `final_audit.json` contain only aggregate `upgrade_success` counts without new/post-read/old-absence evidence, treat the run as functionally promising but **not release-gate complete** until an independent parent-list + fileId-read verification is recorded;
- final audit reports counts and metadata-only details for:
  - exported readable text;
  - readable-empty notes;
  - upgraded notes;
  - already-converted readable notes;
  - non-note attachments;
  - sensitive skips;
  - media/photo skips;
  - source-note unavailable/corrupt;
  - manual-review name/content conflicts;
  - final suffix cleanup results.
- For Qin Peng's historical 2026-05 export, never use the initial `20260502-224831/report.json` as the final completeness denominator by itself. It recorded only the first direct-read phase (`notes_read=29`) while later conversion/retry runs produced the real readable corpus. Cross-check raw files, state ledgers, and the value-filter corpus; see `youdao-notes-to-gbrain` reference `references/youdao-export-completeness-audit-from-value-corpus-2026-05-11.md` for the compact audit counts and method.

## Recommended commands

```bash
# 1. Copy and edit local config, or provide YOUDAO_EXPORT_* environment variables.
export YOUDAO_EXPORT_CONFIG="$HOME/.config/youdao-notes-export/export_config.yaml"
mkdir -p ~/.config/youdao-notes-export
cp templates/export_config.example.yaml "$YOUDAO_EXPORT_CONFIG"

# 2. Check dependencies. This reports missing pieces but does not install them.
python3 scripts/check_env.py --config "$YOUDAO_EXPORT_CONFIG"

# 3. Optional remote CLI check.
python3 scripts/check_env.py --config "$YOUDAO_EXPORT_CONFIG" --remote

# 4. Standard flow.
python3 scripts/youdao_export_all.py health --config "$YOUDAO_EXPORT_CONFIG"
python3 scripts/youdao_export_all.py browser-login --config "$YOUDAO_EXPORT_CONFIG"
python3 scripts/youdao_export_all.py inventory --config "$YOUDAO_EXPORT_CONFIG"

# Controlled fixture validation can scope inventory while preserving the full chain.
# Use a bare run id with --run-id; use the emitted run_dir path for later phases.
python3 scripts/youdao_export_all.py inventory --config "$YOUDAO_EXPORT_CONFIG" --run-id <run_id> --search-keyword test --title-regex 'test([1-9]|10|11)\.note'
python3 scripts/youdao_export_all.py plan-groups --config "$YOUDAO_EXPORT_CONFIG" --run-dir ~/.youdao-notes-export/runs/<run_id> --batch-size 10
python3 scripts/agent_heartbeat_consumer_example.py \
  --sink-command <host-deliver-command> \
  --delivery-log ~/.youdao-notes-export/runs/<run_id>/agent_delivery_log.jsonl \
  -- \
  python3 scripts/youdao_export_all.py run-groups \
    --config "$YOUDAO_EXPORT_CONFIG" \
    --run-dir ~/.youdao-notes-export/runs/<run_id> \
    --allow-cloud-mutation
python3 scripts/youdao_export_all.py resume --config "$YOUDAO_EXPORT_CONFIG" --run-dir ~/.youdao-notes-export/runs/<run_id> --allow-cloud-mutation
python3 scripts/youdao_export_all.py cleanup-renames --config "$YOUDAO_EXPORT_CONFIG" --run-dir ~/.youdao-notes-export/runs/<run_id> --allow-cloud-mutation
python3 scripts/youdao_export_all.py audit --config "$YOUDAO_EXPORT_CONFIG" --run-dir ~/.youdao-notes-export/runs/<run_id>
python3 - <<'PY'
from pathlib import Path
log = Path('~/.youdao-notes-export/runs/<run_id>/agent_delivery_log.jsonl').expanduser()
if not log.exists() or log.stat().st_size == 0:
    raise SystemExit('missing agent-visible delivery log')
PY
```

## References

- `references/scoped-inventory-batch-testing.md`
- `references/youdao-cloud-note-problems-summary.md`
- `references/youdao-export-agent-failures-and-lessons.md`
- `references/youdao-one-shot-export-architecture.md`
- `references/youdao-browser-verified-workflow.md`
- `references/youdao-github-readiness.md`
- `references/youdao-skill-packaging-session-2026-05-05.md`
- `references/inventory-clean-retry-2026-05-05.md` — compact design note for the simplified read-only inventory clean-retry and progress-sync behavior.
- `references/implementation-alignment-review-2026-05-05.md` — implementation review notes covering channel-neutral progress output, config redaction, mutation preflight, parentId-based browser upgrade, safe filenames, and remaining runner gaps.
- `references/full-fixture-test-lessons-2026-05-05.md` — full `test1.note`~`test11.note` fixture run lessons covering Python interpreter mismatch, PyYAML fallback, Playwright preflight, browser login global pause, stale progress pause fields, and scoped inventory parentId limitations.
- `references/legacy-upgrade-target-verification-2026-05-05.md` — target-verification and visible-dialog delete lessons from the public-release validation run that converted `test1.note`~`test11.note` successfully after fixing stale `WEB...` redirects.
- `references/suffix-cleanup-readable-keeper-2026-05-05.md` — suffix cleanup lesson: `(1)` entries may be the readable converted keepers while unsuffixed ids are unreadable shells; prefer pre-mutation reread + rename over blind delete.
- `references/full-rerun-audit-evidence-2026-05-05.md` — full `test1.note`~`test11.note` rerun lesson: aggregate `upgrade_success` is insufficient; final proof must use parent-folder list + fileId read and persist new/old/suffix evidence.
- `references/background-heartbeat-and-chat-interrupts-2026-05-05.md` — background progress-sync lesson: long `process.wait` calls in the active chat can trigger interrupt notices even when the real job is backgrounded; prefer short polls or a separate watcher.
- `references/stdout-heartbeat-runner-verification-2026-05-05.md` — runner implementation and verification recipe for channel-neutral stdout/log heartbeat events; progress sync is not complete if only `progress.json` is accurate.
- `references/portable-dependency-contract-2026-05-05.md` — dependency packaging rule: declare/check Python, Playwright, Chromium, CLI, and env overrides; do not auto-install or encode local-machine incidents in public skill instructions.
- `references/agent-facing-install-guide-2026-05-05.md` — README/installation lesson: publishable skills need a machine-actionable agent setup guide with explicit dependency checks, approved install steps, env/config contract, heartbeat forwarding, and publishing hygiene.
- `references/scoped-search-parent-list-fallback-2026-05-05.md` — controlled fixture lesson: broad `youdaonote search <keyword>` can miss existing exact titles; when expected-count fails, verify with exact-title search and authoritative parent-folder `list -f <parentId>` before mutation.
- `references/final-agent-install-contract-verification-2026-05-05.md` — final installability contract: README/SKILL/checker/runner must share the same `YOUDAO_EXPORT_*` env surface; Playwright commands must delegate to configured `python_bin`; verify with a fake-CLI no-mutation contract test.
- `references/agent-visible-heartbeat-delivery-gate-2026-05-05.md` — progress-sync hardening lesson: runner stdout heartbeat is not enough; long runs must use `agent_heartbeat_consumer_example.py` or an equivalent delivery sink with `agent_delivery_log.jsonl` evidence.
- `references/host-delivery-discovery-contract-2026-05-05.md` — host delivery discovery/fail-closed contract: CLI/env/config sink lookup, `--check-delivery`, `delivery_required`, fake sink verification, and truthful `delivered=true/false` semantics. Fake/local sinks only verify the contract; they do not prove user-visible delivery.
- `references/release-supervisor-host-sink-lessons-2026-05-05.md` — release-hardening lessons for two-layer progress reporting, per-group host-sink delivery, third-party-agent README validation, and packaging hygiene.
- `references/host-agent-progress-delivery-validation-2026-05-06.md` — clarified two-layer validation rule: durable per-group progress records plus a real host-agent sink; local outbox/file sinks are not user-delivery evidence; every `group-complete` requires one delivery attempt.
- `references/supervisor-contract-batch1-real-fixture-2026-05-05.md` — real three-note fixture validation of the generic supervisor contract: batch size 1 produced one `group-complete` event per note; stdout-only records remained `delivered=false` because no host sink was attached.
- `references/calling-agent-supervisor-contract-2026-05-05.md` — session-specific supervisor contract: public skills should require the calling/host agent to actively consume stdout or poll `progress.json`, deliver through a host-owned sink, and record `delivered=true/false` without binding the skill to WeChat/Telegram/Slack/etc.

## Included scripts

- `scripts/check_env.py` — portable dependency checker; reports missing Python/Playwright/Chromium/CLI dependencies but never installs them.
- `scripts/youdao_export_all.py` — unified orchestration entry.
- `scripts/youdao_browser_upgrade.py` — verified visible Playwright upgrade engine derived from the practiced conversion runner.
- `scripts/youdao_progress_watch.py` — compact heartbeat/progress reader.
- `scripts/agent_heartbeat_consumer_example.py` — channel-neutral supervisor wrapper that can either consume runner JSONL heartbeat from a foreground child process or poll an existing run's `progress.json` via `--poll-progress`; it can call a real host delivery sink via `--sink-command`, records `delivered=true/false` in `agent_delivery_log.jsonl`, and treats default stdout output as observation-only rather than chat/user delivery evidence.
- `scripts/verify_supervisor_contract.py` — no-cloud deterministic probe for the supervisor/delivery-discovery contract; verifies child stdout consumption, progress.json polling, stdout-only `delivered=false`, sink success `delivered=true`, sink failure recording, env/config sink discovery, `--check-delivery`, and `delivery_required` fail-closed before child launch.
