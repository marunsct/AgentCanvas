# Event webhooks

An organisation's own systems can hear what happens in AgentCanvas as it happens: a run failed, a version was
published, an approval waits. An admin adds an address under **Settings › Organisation › Event webhooks** (or with
`POST /v1/org/webhooks`), picks the event types it gets, and optionally limits it to one project.

For messages people read (a result by e-mail, a failure alert in Slack), use a workflow's
[Results and alerts](publish.md#results-and-alerts) instead.

## What is sent

Each event is a JSON `POST` to your `https` address:

```json
{
  "id": "evt_01J…",
  "type": "run.failed",
  "time": "2026-12-24T09:00:03.120000+00:00",
  "org_id": "org_…",
  "project_id": "prj_…",
  "data": {"run_id": "run_…", "thread_id": "th_…", "workflow_id": "wf_…", "status": "error",
           "deployment_id": "dep_…", "version_id": "ver_…", "trigger_id": "trg_…", "origin": "trigger"}
}
```

`data` carries ids, statuses and names only: never what a run was asked or answered, nor an error's text, which can
hold personal data. Read the rest through the [API](api.md) with the ids.

Headers:

| Header | What it is |
|---|---|
| `X-AgentCanvas-Event` | the event type |
| `X-AgentCanvas-Delivery` | this delivery's id (the same on every retry of it) |
| `X-AgentCanvas-Timestamp` | Unix seconds when it was sent |
| `X-AgentCanvas-Signature` | `sha256=<hex HMAC-SHA256 of "<timestamp>." + body>` with the webhook's signing secret |

Check the signature and refuse timestamps more than five minutes old: `verify_webhook` (Python) and `verifyWebhook`
(TypeScript) in the [client libraries](clients.md) do both, and the
[cookbook](cookbook.md#react-to-what-happens-event-webhooks) has a receiver with each. The signing secret is shown once, when the
webhook is added or its secret replaced (**New secret**, or `PATCH` with `"new_secret": true`).

## Event types

| Type | When | `data` |
|---|---|---|
| `run.completed` | a run finished successfully (test and evaluation runs are left out) | `run_id`, `thread_id`, `workflow_id`, `status`, `deployment_id`, `version_id`, `trigger_id`, `origin` |
| `run.failed` | a run ended with an error | as `run.completed` |
| `deployment.published` | a version was published to an environment | `workflow_id`, `deployment_id`, `version_id`, `environment`, `semver`, `release_id`, `from_environment`, `request_id` (when it was approved) |
| `deployment.promoted` | a tested version was promoted to another environment | as `deployment.published` |
| `deployment.rolled_back` | an environment went back to an earlier version | as `deployment.published` |
| `deployment.unpublished` | a deployment was unpublished | `workflow_id`, `deployment_id`, `version_id`, `environment` |
| `release.requested` | someone asked for a release to be approved | `release_request_id`, `workflow_id`, `version_id`, `environment`, `action`, `from_environment`, `requested_by` |
| `release.approved` | a release request was approved, and the version released | as `release.requested`, plus `decided_by` and `deployment_id` |
| `rollout.started` | a staged rollout began trying a candidate version on part of a deployment's traffic | `rollout_id`, `workflow_id`, `deployment_id`, `environment`, `mode`, `candidate_version_id`, `live_version_id`, `percent`, `status` |
| `rollout.advanced` | a staged rollout moved on to its next step | as `rollout.started`, plus `by` (none: it moved on by itself) |
| `rollout.completed` | a staged rollout finished: its candidate serves everyone | as `rollout.started`, plus `reason` |
| `rollout.rolled_back` | a staged rollout broke one of its rules and was rolled back on its own | as `rollout.completed` (`reason` names the rule) |
| `rollout.aborted` | a staged rollout was stopped by a person, or because its deployment changed | as `rollout.completed` |
| `gate.failed` | a release gate stopped a publish | `workflow_id`, `environment`, `gate_id`, `requested_by` |
| `approval.requested` | a run waits for a person's approval or answer in the Inbox | `interrupt_id`, `kind`, `thread_id`, `run_id`, `deployment_id` |
| `approval.decided` | someone decided an Inbox item | `interrupt_id`, `kind`, `thread_id`, `run_id`, `decision`, `decided_by` |
| `eval.alert` | an online evaluator's score fell below its threshold | `alert_id`, `workflow_id`, `deployment_id`, `evaluator`, `kind`, `value`, `baseline` |
| `spend_cap.reached` | an organisation or project reached a spending cap | `alert_id`, `scope`, `period`, `period_start`, `limit_usd`, `run_id` |
| `version.created` | a version of a workflow was saved | `workflow_id`, `version_id`, `semver`, `created_by` |
| `run.refused` | a run was refused when it started because it breaks an organisation policy | `workflow_id`, `deployment_id`, `origin`, `policies` |
| `runs.held` | an admin held new runs of the organisation, a workflow or a deployment | `hold_id`, `scope`, `target_id`, `until` |
| `runs.released` | a hold on new runs was released | `hold_id`, `scope`, `target_id` |
| `trigger.skipped` | a schedule or webhook did not start its run because new runs are held | `trigger_id`, `workflow_id`, `kind`, `minute` (schedules), `item_id` (app triggers) |
| `trigger.disabled` | an app trigger was switched off: its connection to the app needs to be made again | `trigger_id`, `workflow_id`, `kind`, `connector` |
| `webhook.test` | **Send test** | `subscription_id`, `message` |

`*` subscribes to every type, including ones added later. `GET /v1/org/webhook-event-types` lists them.

## Delivery, retries and the log

An event is queued in the same transaction as the change it reports, so it is sent only if that change happened, and
it is sent at least once: whichever API server picks it up sends it, and an answer other than `2xx` (or none within
10 seconds) is tried again after 30 seconds, 90 seconds, 4.5 minutes and so on, up to an hour apart, eight times in
all (about three hours). Make your receiver idempotent: a repeat has the same `id`.

Each webhook's page lists its deliveries for 30 days: the event, the status, the attempts, the last HTTP status and
error. **Send again** (or `POST /v1/org/webhooks/{id}/deliveries/{delivery_id}/redeliver`) sends one again now, as a
new delivery with the same event `id`. A webhook switched off or deleted stops at once; what was queued for it is
given up.

Addresses must be `https`, without a user name or password; link-local and cloud metadata addresses are refused, and
in the hosted edition so are private ones (checked when you save the address and again on every delivery). Redirects
are not followed.

## The API

| Call | What it does |
|---|---|
| `GET /v1/org/webhooks` | the webhooks |
| `POST /v1/org/webhooks` | add one: `{"url", "types", "project_id"?, "description"?, "active"?}`; answers its `secret` once |
| `PATCH /v1/org/webhooks/{id}` | change it; `"new_secret": true` replaces the secret |
| `DELETE /v1/org/webhooks/{id}` | delete it and its log |
| `POST /v1/org/webhooks/{id}/test` | send `webhook.test` now and answer how it went |
| `GET /v1/org/webhooks/{id}/deliveries` | its deliveries, newest first (`status`; a page at a time with `limit` and `cursor`) |
| `POST /v1/org/webhooks/{id}/deliveries/{delivery_id}/redeliver` | send one again |

All of them are for admins; `GET /v1/org/webhook-event-types`, the list of event types with what each means, is open to
every role from viewer up. Each change is in the audit log (the address's host, never the secret). Each call's fields are in the
[API reference](api-reference/organisation.md#create_webhook).
