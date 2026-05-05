# Agent-visible heartbeat delivery gate update — supervisor contract

Date: 2026-05-05

## Problem found

During user-simulated long-run testing, the runner produced heartbeat output and the wrapper printed compact progress summaries, but the active chat user still did not reliably receive notifications. The first attempted fix over-focused on whether a specific WeChat adapter could send messages. That was the wrong abstraction for a public skill.

The correct abstraction is a **calling-agent supervisor contract**:

- the runner emits portable progress signals;
- the calling/host agent actively observes those signals;
- the host agent delivers compact updates through whatever platform it owns;
- delivery success/failure is recorded separately from local observation.

## Layering

### Runner layer

`youdao_export_all.py` must remain channel-neutral and only produce:

- stdout JSONL heartbeat;
- `progress.json`;
- group result files;
- final audit files.

It must not contain WeChat/Telegram/Slack/Discord/Hermes-specific delivery code.

### Supervisor / calling-agent layer

Any agent running this skill must do at least one of:

1. **Foreground child stdout consumer** — wrap the runner with `agent_heartbeat_consumer_example.py` so stdout JSONL heartbeat is consumed directly.
2. **Background process + progress polling** — if the runner is started in a detached/background process, run a supervisor that polls `<run_dir>/progress.json` and group results.
3. **External scheduler / watcher** — a cron/job runner/gateway periodically reads progress files and emits equivalent delivery records.

The supervisor must record process/session id, stdout log path, run_dir, progress path, delivery log path, stop condition, and heartbeat cadence.

### Delivery layer

Delivery is host-specific. The skill only defines a generic sink interface:

```bash
--sink-command <host-agent-deliver-command>
```

The sink receives a compact summary on stdin and exits 0 only after the host platform/agent accepted the message.

## Delivery evidence semantics

Delivery records must distinguish:

- `delivered=true`: host delivery sink accepted/sent the user-visible message.
- `delivered=false`: stdout-only observation or host delivery failure.

Default stdout output is observation-only:

```json
{
  "sink": "stdout",
  "delivered": false,
  "error": "stdout_observed_only_not_user_visible_delivery"
}
```

`--stdout-is-delivery` is allowed only for a local CLI user directly watching the terminal, not for chat/agent platforms.

## Anti-patterns

- Launching a long job and only reporting final summary.
- Holding the active chat turn open with long blocking waits as the only progress mechanism.
- Assuming stdout/log lines mean the user was notified.
- Depending on one platform adapter inside this public skill.
- Treating delivery failures as success because progress is still available in files.

## Verification performed

No cloud mutation was used.

1. Fake child stdout heartbeat through wrapper:
   - default stdout sink wrote delivery records with `delivered=false`;
   - fake successful `--sink-command` wrote delivery records with `delivered=true`.
2. Fake `progress.json` polling through wrapper:
   - polling mode produced delivery records without launching a runner;
   - default stdout remained `delivered=false`;
   - fake sink-command success produced `delivered=true`.

## Release gate

A release/third-party-agent validation is incomplete unless key progress events are backed by either:

- `delivered=true` records from a real host sink; or
- explicit `delivered=false` failure records plus documented fallback action.

Runner logs and stdout-only wrapper logs are not enough.
