# Host delivery discovery contract verification

Date: 2026-05-05

## Purpose

Make the Youdao export supervisor usable by third-party agents without hard-coding WeChat, Telegram, Slack, Discord, Hermes, or any other platform.

The public skill can verify the generic contract, but it cannot universally verify every host platform's real user-visible delivery. Real delivery is owned by the host agent via a sink command.

## Discovery order

`agent_heartbeat_consumer_example.py` discovers a host delivery sink in this order:

1. CLI: `--sink-command <host-agent-deliver-command>`
2. Environment variables:
   - `YOUDAO_EXPORT_DELIVERY_COMMAND`
   - `AGENT_DELIVERY_COMMAND`
   - `HERMES_DELIVERY_COMMAND`
3. Config file key:
   - `delivery_command`

Delivery can be required by:

- `--delivery-required`
- `YOUDAO_EXPORT_DELIVERY_REQUIRED=true`
- `AGENT_DELIVERY_REQUIRED=true`
- `HERMES_DELIVERY_REQUIRED=true`
- `delivery_required: true`

When required and no sink is discovered, the supervisor exits before launching/polling the long task.

## Host sink command contract

The command receives one compact summary on stdin.

- Exit `0`: host platform/agent accepted or sent the user-visible message.
- Non-zero: delivery failed.
- stderr/stdout: concise failure reason.

Delivery log semantics:

- `delivered=true`: sink command returned 0.
- `delivered=false`: stdout-only observation or sink command failed.

## Verification performed locally

No Youdao cloud mutation was used. Fake heartbeat and fake progress files were used.

Verified cases:

1. No sink, `delivery_required=false`:
   - child command runs;
   - delivery log records `delivered=false`, `sink_source=none`, error `stdout_observed_only_not_user_visible_delivery`.
2. No sink, `delivery_required=true`:
   - supervisor exits with code 2;
   - child command is not launched.
3. Env sink via `AGENT_DELIVERY_COMMAND`:
   - `--check-delivery` reports available;
   - delivery log records `delivered=true`, `sink_source=env:AGENT_DELIVERY_COMMAND`.
4. Config sink via `delivery_command` and `delivery_required: true`:
   - `--check-delivery` reports available and required;
   - delivery log records `delivered=true`, `sink_source=config:delivery_command`.
5. Failing env sink:
   - delivery log records `delivered=false` and error text.
6. Polling mode via `--poll-progress progress.json` with config sink:
   - progress is observed without launching a child runner;
   - delivery log records `progress-poll` and `process-exit` with `delivered=true`.

## Boundary

This verifies the skill-side interface and fail-closed behavior. It does not prove a third-party platform actually delivered messages unless that platform's host sink command itself is tested and returns accurate exit codes.
