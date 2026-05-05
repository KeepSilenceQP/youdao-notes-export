# Full rerun audit evidence lessons — 2026-05-05

Context: Qin Peng prepared `test1.note` ~ `test11.note` again and asked for a full rerun of the Youdao legacy-note upgrade workflow.

Verified run:

- Health passed.
- Scoped inventory found 11 items.
- Groups: 10 + 1.
- Browser `run-groups --allow-cloud-mutation` reported 11/11 `upgrade_success`.
- `cleanup-renames` planned 0 suffix changes.
- `audit` counted `upgrade_success: 11`.

Important lessons:

1. `upgrade_success` alone is not enough evidence for release readiness.
   - In this run, result rows had `status=upgrade_success`, but `browser_upgrade_result` did not persist `new`, `replacement`, `post_read`, `old_absent`, or `deleted_old` fields.
   - Future audit/release gates must require durable evidence: new fileId, new displayed title, read result/hash/failed flag, old fileId absence from parent list, and suffix residual check.

2. `youdaonote search` is not authoritative for final verification.
   - Immediately after successful conversion, exact/fuzzy search for `test1` ~ `test11` returned no target lines, while parent-folder `youdaonote list -f <parentId>` showed all 11 converted notes.
   - Search can be stale, fuzzy, or index-delayed. Use it only as a convenience signal, not final proof.

3. Use parent-folder list + fileId read as the authority for final cloud-state verification.
   - `youdaonote list -f <parent-folder-id>` showed exactly 11 clean titles: `test1.note` ~ `test11.note`.
   - Reading those new `WEB...` ids succeeded: test1~9 and test11 had 204 chars; test10 was readable-empty (`"\n"`).
   - Old legacy ids were absent from the parent list and `read <oldId>` returned `获取笔记内容失败`.

4. Run-id path pitfall.
   - Passing `--run-id runs/<id>` caused the script to create `runs/runs/<id>`.
   - For scoped inventory, pass a bare run id if the CLI expects `--run-id`, or use the actual emitted `run_dir` from command output for subsequent phases.

Recommended future release gate after `run-groups`:

```text
for every planned item:
  - exactly one clean final title exists in parent list;
  - no final English numeric suffix remains unless intentionally kept;
  - final fileId is readable and stdout does not contain 获取笔记内容失败;
  - old fileId is absent from parent list;
  - result/audit artifacts persist these checks, not only aggregate status.
```

Do not claim GitHub-ready based only on `final_audit.json` counts until the audit implementation records and checks this evidence.