# Youdao export skill packaging follow-up — 2026-05-05

This reference captures corrections and packaging lessons from the session that split the previous combined workflow into a dedicated Youdao export skill.

## User corrections that must shape future work

- The export skill must stay focused on Youdao export artifacts only; do not add downstream ingestion concerns.
- Browser documentation should expose only the verified effective path: visible Playwright + persistent profile. Do not publish a menu of failed or speculative browser approaches.
- `?search=<encoded title>` is not a universal URL suffix. Use the standard note URL first; only retry with `?search=` when the standard URL redirects/jumps or fails target verification.
- Some notes cannot be found by text search. After `?search=` fails, fall back to opening the parent folder and selecting the exact row, then verify the editor target before clicking upgrade.
- Batch execution should first create immutable groups and isolate results per group. Non-blocking item failures go to separate ledgers; only global/unsafe states pause the run.
- Red-lines should be minimal: if the skill has an automatic recovery path, close it inside the runner instead of asking the user.
- Notes that fail even in the official Youdao client are source-note problems. Record metadata as `source_note_unavailable` and continue; do not block the batch.
- A package cannot be called install-and-use until scripts and skill are aligned and there are no unresolved scaffold placeholders for advertised core phases.

## Packaging work completed in this session

- Created `youdao-notes-export` as the class-level pure-export skill.
- Added README, config template, references, and scripts under the new skill package.
- Added `inventory` and `browser-login` commands to the unified script.
- Made script defaults portable: no required user-specific absolute paths or local machine environment paths.
- Connected the unified entry to the verified browser upgrade engine derived from the practiced runner.
- Ran smoke tests for `plan-groups -> run-groups -> audit -> progress_watch` using a fake local inventory.

## Remaining release gate

Before GitHub publication or claiming full install-and-use readiness, run at least one controlled real legacy-note upgrade sample using the new package paths and config. Verify standard URL, conditional `?search=`, parent-folder fallback when needed, exact `去升级/立即升级/删除`, new fileId read success, old fileId recycle-bin deletion, rename/list verification, and final audit classification.
