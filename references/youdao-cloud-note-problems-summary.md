# Youdao cloud-note problems observed and verified

This reference summarizes Youdao Cloud Notes behaviors verified during the 2026-05 export project.

## CLI first

Use the verified `youdaonote` CLI for inventory, read, list, delete, and rename. It is more reliable than ad-hoc browser scraping for metadata and post-action verification.

Verified commands:

```bash
youdaonote check
youdaonote list -f <parentId>
youdaonote read <fileId>
youdaonote rename <fileId> <newName>
```

Do not expose the CLI config/API key.

## Legacy normal `.note` needs Web upgrade

Many old normal `.note` entries appear in list/search but fail body reading until upgraded in Youdao Web/UI. There is no verified official batch-upgrade API. The verified route is visible Playwright operating Youdao Web.

## New fileId after upgrade

Upgrade creates a different/new fileId. Matching must be based on same parent + new/different fileId + strict normalized title-base equality, not loose title prefix.

## Empty text can still be success

Image/media/empty notes can read successfully with empty body. Correct success condition:

- CLI exit code is 0;
- output does not contain `获取笔记内容失败`.

Do not require `chars > 0`.

## `.clip` should remain `.clip`

Some old notes become `.clip`. Keep the type Youdao creates. Do not force `.clip` back to `.note`.

## Non-note attachments are not note bodies

PDF/Office/image/zip attachments are not text-note bodies. Do not run legacy-note upgrade on them. Record metadata and leave attachment extraction/OCR to a separate task.

## Converted suffixes

Upgrade can leave final English suffixes such as `(1)`, `(2)`, `(3)` before extension. They can be cleaned only after conflict checks:

- no same-folder target: high-level CLI rename + list verification;
- same-folder target: compare content/hash; delete suffixed duplicate only if verified identical.

Do not remove Chinese parentheses or normal middle-title parentheses.

## Web routing instability

Some old-note URLs open correctly. Some redirect/jump to a recent `WEB...` note. For those redirect cases only, retry with:

```text
https://note.youdao.com/web/#/file/<parentId>/note/<fileId>/?search=<urlencoded-title-base>
```

If search cannot find the note, open the parent folder and click the exact target row.

## Service instability

`SSE error: Non-200 status code (503)` was observed. Treat it as a global temporary service failure. Do not interpret failed/empty list output as “no notes”. Pause and resume after recovery.

## Source-note corruption/unavailability

Some notes may be broken at the source: even the official client opens them with a note-open failure. These are not script failures. Record metadata as `source_note_unavailable` and continue.
