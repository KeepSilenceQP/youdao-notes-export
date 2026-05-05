# Scoped Search Miss and Parent-List Inventory Fallback — 2026-05-05

## Context

During controlled Youdao export validation, the user prepared `test1.note` through `test21.note` in a known folder. The normal scoped inventory path used:

```bash
python3 scripts/youdao_export_all.py inventory \
  --search-keyword test \
  --title-regex 'test([1-9]|1[0-9]|2[0-1])\.note'
```

It returned only 14/21 items. The user confirmed the missing titles existed. Follow-up read-only checks showed the generic `search test` result was incomplete, while exact title searches such as `youdaonote search test3.note` found the missing items. A parent-folder list was authoritative and returned all 21 fixtures.

## Learning

Do not treat a scoped search count mismatch as proof that fixtures are absent. `youdaonote search <broad keyword>` can be incomplete or rank/limit results in ways that omit exact fixture titles. When the user confirms the items exist, continue read-only verification instead of stopping at the first search result.

## Recommended fallback sequence

1. Keep the expected-count gate. If inventory count differs from expected, stop before mutation.
2. For each missing expected title, run exact-title read-only search:

   ```bash
   youdaonote search 'test3.note'
   ```

3. If exact-title search finds the item, the broad scoped search path is incomplete; do not blame fixture setup.
4. If the fixture parent folder is known, run:

   ```bash
   youdaonote list -f <parentId>
   ```

   Parse exact `testN.note` rows from the parent folder listing. This is preferred because it also supplies the parentId needed by browser upgrade.
5. Build or retry inventory from parent-folder list only after verifying the exact expected count.
6. Continue with `plan-groups -> run-groups -> audit` only after count equals expected.

## Safety boundary

This fallback is read-only until `run-groups --allow-cloud-mutation`. It may create local inventory/progress files, but it must not upgrade, delete, rename, or clear recycle bin while diagnosing count mismatches.

## User-facing reporting

When the user corrects a missing-fixture conclusion, acknowledge it directly. Report the corrected diagnosis as: broad scoped search was incomplete; exact-title search and/or parent-folder list confirmed the documents. Then proceed with the verified inventory rather than asking the user to recreate files.
