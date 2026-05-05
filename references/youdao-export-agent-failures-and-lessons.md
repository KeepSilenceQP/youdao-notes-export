# Agent and script failures observed during Youdao export

This reference records failures encountered by the agent/scripts and the corrective rule now required by the export skill.

## Empty body misclassified as failure

Bug: helper logic required `bool(text)` / `chars > 0`, so readable-empty notes were treated as failures.

Fix: read success is exit code 0 and no `获取笔记内容失败`. Empty body is `readable_empty`.

## 503 fail-open

Bug: `listNotes` / `list -f` failures caused by `SSE error: Non-200 status code (503)` were sometimes treated as empty lists, leading to false “cleanup complete” conclusions.

Fix: any 503/list failure is fail-closed; pause mutation and do not mark success.

## Low-level rename false success

Bug: low-level MCP/API `renameNote` returned exit 0/null but the displayed cloud title remained unchanged.

Fix: use high-level `youdaonote rename <fileId> <newName>` and verify with `list -f <parentId>`.

## Loose title-prefix matching

Bug: converted note matching by prefix/startswith could map the wrong note, especially for titles where one title is a prefix of another.

Fix: require same parent + different/new fileId + strict normalized title-base equality after stripping extension and final numeric suffix.

## URL/title symbol normalization

Bug: title symbols such as `/`, `_`, `+`, quotes, `C/C++`, or `extern "C"` can be normalized differently by Web UI/search. There was also a task-local case where generated candidate names confused `_` and `/`.

Fix: preserve original cloud title in inventory/ledger. Never perform irreversible global title replacement. Web display variants can only assist target verification when URL/fileId or parent-row selection confirms identity.

## Search-only targeting was insufficient

Bug: some notes cannot be found by search text, while they exist in the parent folder.

Fix: standard URL first, `?search=` only for redirect cases, then parent-folder exact row selection if search fails.

## Hidden delete element click

Bug: exact text `删除` sometimes resolved to hidden menu text rather than the visible completion-dialog button.

Fix: click exact visible action when possible; if UI completion partially succeeded but click failed, reconcile live state with CLI, verify new readable replacement, then delete only old fileId via CLI.

## Dynamic candidate reload caused confusion

Bug: repeated dynamic `load_candidates()` and stale failed indexes reintroduced already-processed notes.

Fix: immutable fixed groups, terminal ledgers, and separate retry/manual/skip ledgers.

## Ordinary failures stopped too much work

Bug: single-item failures sometimes paused the whole batch.

Fix: item-level failures go to manual/failure ledgers and batch continues. Only global service/login failure, unknown post-mutation state, unsafe delete/rename identity, or corrupt local state pauses.

## Progress sync was initially verbal

Bug: saying “I will keep running / sync progress” without an actual watcher/process mechanism led to user-visible uncertainty.

Fix: long runs must be background subprocesses with `progress.json`, logs, and heartbeat watcher. Delivery status should be checked when available.
