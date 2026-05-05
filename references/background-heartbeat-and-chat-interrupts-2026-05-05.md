# Background heartbeat and active-chat interrupts — 2026-05-05

## Context

During a full controlled Youdao legacy-note test (`test1.note` through `test11.note`, batch size 3), the runner was correctly started as a background process. The calling agent then used repeated `process.wait` calls in the active WeChat conversation to monitor progress.

When the user sent new messages while a `process.wait` call was active, Hermes displayed an interrupt notice similar to:

```text
⚡ Interrupting current task (... running: process). I'll respond to your message shortly.
```

The background Youdao process itself was not stopped; only the agent's current blocking wait/poll turn was interrupted.

## Lesson

For long-running tasks, “background process” and “non-disruptive active chat” are different properties:

- Running the work in a background process prevents the task itself from blocking.
- Holding the active chat turn open with long `process.wait` calls still makes the conversation feel occupied and can produce interrupt notices when the user speaks.

## Recommended pattern

1. Start the runner in background mode and record `session_id`, `pid`, `run_dir`, and `progress.json`.
2. Do short non-blocking `process.poll` or quick file checks when responding or at deliberate heartbeat points.
3. Return control to the user instead of continuously waiting in the active turn.
4. If autonomous heartbeat delivery is required, use a separate watcher/cron/gateway delivery mechanism that consumes stdout/progress and sends compact updates.
5. If the current platform exposes delivery errors, verify heartbeat delivery and fall back when needed.

## Also observed

The Youdao runner updated `progress.json` and result files accurately, but the background process stdout originally emitted only the final `run_dir` line. This was not enough for the calling-agent contract. The runner was then updated to emit single-line JSON heartbeat events to stdout/log in addition to `progress.json`; see `references/stdout-heartbeat-runner-verification-2026-05-05.md` for the required event set and no-mutation verification recipe.
