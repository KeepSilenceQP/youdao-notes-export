# Suffix cleanup: readable keeper selection after legacy upgrade (2026-05-05)

Context: During public-release validation, `test10(1).note` and `test11(1).note` remained after legacy `.note` upgrade. The first assumption was that the `(1)` files were redundant duplicates to delete. A delete preflight safety gate prevented data loss.

## What happened

Initial search/read appeared to show both suffixed and unsuffixed titles with matching content, but a later pre-mutation reread showed the actual cloud state had changed/settled:

- `test10.note` / `test11.note` old unsuffixed ids returned stdout containing `获取笔记内容失败` despite exit code 0.
- `test10(1).note` / `test11(1).note` were the readable converted notes.
- `youdaonote search` is fuzzy: searching `test10(1).note` can return a row whose actual title is `test10.note` after rename. Always inspect returned title, not just the search term.

## Correct rule

For converted suffix cleanup, do not blindly keep the unsuffixed name and delete the `(1)` entry.

1. Reread every candidate immediately before mutation.
2. Treat `youdaonote read` as failed if stdout contains `获取笔记内容失败`, even when exit code is 0.
3. If unsuffixed is unreadable/old shell and suffixed is readable, keep the suffixed fileId and rename it to the clean unsuffixed title if the name is available in the visible/searchable cloud state.
4. Only delete a suffixed entry when both suffixed and unsuffixed entries are readable and content-equivalent under the verified read rule.
5. If equality/readability changes between checks, abort mutation and rerun discovery; do not continue on stale assumptions.

## Verified outcome

The safe outcome was rename, not delete:

- `WEBb2a6adbfcf9f913abf3528f4417643e1`: `test10(1).note` -> `test10.note`, readable empty note.
- `WEBb1f890c3862f648bf1a110f69c8e20de`: `test11(1).note` -> `test11.note`, readable 204-char note.

Post-checks used both `read <fileId>` and `search <keyword>`. Search for old suffixed terms remained fuzzy but returned actual clean titles, so verification must parse returned titles/fileIds.