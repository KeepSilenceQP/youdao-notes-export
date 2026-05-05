# Verified browser workflow for legacy Youdao note upgrade

Only the verified browser approach should appear in the main skill: visible Playwright with a persistent profile.

## Why visible persistent Playwright

The old normal-note upgrade requires Youdao Web UI. A visible persistent profile lets the user scan QR login once and lets the script reuse session state.

## Targeting sequence

1. Open standard URL first:

```text
https://note.youdao.com/web/#/file/<parentId>/note/<fileId>/
```

2. Verify URL/fileId and editor-pane title/title-base.
3. If the standard URL redirects/jumps or fails verification, retry with search query:

```text
https://note.youdao.com/web/#/file/<parentId>/note/<fileId>/?search=<urlencoded-title-base>
```

Use `quote(title_base, safe='')`.

4. If search text cannot find the note, open the parent folder:

```text
https://note.youdao.com/web/#/file/<parentId>/
```

Click the exact target row by fileId or strict title/title-base, then verify editor target.

5. Only after target verification, click upgrade actions.

## Upgrade actions

Click exact visible:

- `去升级`
- `立即升级`
- completion-dialog `删除`

Do not click `暂不删除`. Do not use broad contains-text deletion selectors.

## Post-UI verification

Always return to CLI:

- `list -f <parentId>` before/after;
- identify new fileId;
- `read <newFileId>`;
- verify old absence if deleted;
- rename cleanup only after safe conflict checks.

## Non-recommended paths

Other paths may be useful for debugging but are not part of the portable skill: headless isolated sessions, coordinate clicking, Arc AppleScript, screenshot-only control, or unverified Browserbase QR flows.
