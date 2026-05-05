# One-shot Youdao export architecture

This document describes the architecture that keeps a large export run deterministic, resumable, and safe.

## Run directory

```text
runs/<run_id>/
  config.resolved.yaml
  inventory.jsonl
  groups/
  group_results/
  group_summaries/
  failures/
  actions/
  exports/
  progress.json
  PAUSED.json
  final_audit.json
```

## Immutable groups

After inventory and classification, write fixed `group_NNN.json` files. Do not dynamically rebuild groups during execution. This prevents old failures from mixing into new batches and makes resume deterministic.

Each group item carries at least:

- fileId
- title
- path
- parentId
- source type/classification
- original metadata snapshot

## Terminal statuses

Every item must reach one terminal status:

- `direct_read_success`
- `readable_empty`
- `upgrade_success`
- `already_converted_readable`
- `skipped_sensitive_metadata_only`
- `skipped_non_note_attachment`
- `skipped_media_or_photo_library`
- `source_note_unavailable`
- `manual_review_page_target_mismatch`
- `manual_review_name_conflict`
- `failed_retryable`

## Failure ledgers

Use separate files:

```text
failures/retryable_failed_items.jsonl
failures/manual_review_items.jsonl
failures/source_note_unavailable_items.jsonl
failures/skipped_items.jsonl
```

Ordinary item failures do not stop the run.

## Mutation journals

Before any delete/rename, write a pre-action journal. After the CLI returns, write a post-action journal. Final success requires list/read verification.

```text
actions/pre_delete_journal.jsonl
actions/post_delete_journal.jsonl
actions/rename_journal.jsonl
```

## Retry phase

Retry is a separate phase with separate groups. Do not merge retry failures back into primary groups.

## Pause policy

Pause only for:

- global service/CLI outage;
- browser login/profile unavailable during upgrade;
- unknown state after attempted cloud mutation;
- unsafe identity ambiguity for delete/rename that cannot be isolated to one item;
- corrupt local group/ledger/progress state.

## Progress

`progress.json` is the single source for heartbeat and user updates. It must be updated after each item/group and before pause/exit.
