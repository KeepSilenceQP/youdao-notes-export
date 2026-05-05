# Scoped inventory and batch-size testing notes

Use this reference when validating the export package on a controlled subset of Youdao notes while preserving the full runner chain.

## Why scoped inventory exists

A full recursive account inventory can be too slow for small validation runs. If the goal is to test a prepared fixture set such as `test1.note` through `test11.note`, do not bypass the runner by hand-writing groups. Keep the full chain:

```text
inventory -> plan-groups -> run-groups -> audit
```

but scope the `inventory` phase with a search keyword and title regex.

Example:

```bash
python scripts/youdao_export_all.py inventory \
  --config export_config.yaml \
  --run-id <run_id> \
  --search-keyword test \
  --title-regex 'test([1-9]|10|11)\.note'

python scripts/youdao_export_all.py plan-groups \
  --config export_config.yaml \
  --run-id <run_id> \
  --batch-size 3
```

This keeps validation faithful to the package while avoiding unrelated full-account traversal timeouts.

## Batch-size prompt mapping

If the user says in natural language, for example:

- "每三个一组测试"
- "按 5 条一组跑"
- "batch size 用 20"

map that to `plan-groups --batch-size <N>`. If unspecified, use config `batch_size`, defaulting to 10.

## Service 503 detection pitfall

Do not treat any raw output containing the substring `503` as a service outage. Youdao fileIds/parentIds can contain those digits. Fail closed only on explicit service-unavailable signals such as:

- `SSE error`
- `Non-200 status code (503)`
- `Service Unavailable`
- `HTTP 503`
- `status code 503`

Normal JSON results containing an id like `AF503...` must not pause inventory.

## Legacy upgrade preflight

Before running `run-groups --allow-cloud-mutation` on legacy `.note` items, verify Playwright is importable and Chromium is installed. If missing, stop before mutation and ask for permission to install dependencies:

```bash
python - <<'PY'
from playwright.async_api import async_playwright
print('playwright ok')
PY
python -m playwright install chromium
```

A missing Playwright dependency should be treated as environment setup failure, not an item-level export failure.
