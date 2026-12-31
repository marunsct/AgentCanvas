# Running the service for many organisations

When one AgentCanvas server serves several organisations (a hosted service, or one team running it for others), its
**operators** look after all of them: who is there, what each one uses and may use, suspending one, and looking
inside one for support. This page is the operator console and the operator API (`/v1/operator`) under it; every call is listed in the API reference.

## Who is an operator

The people whose email is in `AGENTCANVAS_OPERATOR_EMAILS` (a JSON list, e.g. `["ops@example.com"]`), signed in
with that email verified by the identity provider. Their role in their own organisation does not matter: an operator
can be a plain `user` there. Nobody else reaches these routes (403, `operator_only`). Empty (the default): there
are no operators.

For scripts (a nightly chargeback export, quota changes), an operator can make an API token for this API alone:
under **Settings › You › API tokens**, open **Limit what it can do**, tick **Only these permissions** and then only
**Operator API only**, or `POST /v1/me/tokens` signed in with `{"name": "chargeback", "scopes": ["operator"]}`. Such a
token reaches `/v1/operator/...` and nothing in any organisation, and it stops when your email leaves
`AGENTCANVAS_OPERATOR_EMAILS`. Every other API token, and every service account's, is refused here: a token that
leaked must not open every organisation. Support access is always taken with a sign-in.

With development sign-in (`AGENTCANVAS_AUTH_MODE=dev`) the built-in developer is an operator when
`dev@localhost` is listed, so the API can be tried on a laptop.

## The operator console

Operators find **Operator console** in their menu (the round button at the top right); nobody else sees it. It
does what the API below does, and each page's calls are recorded the same way:

- **Organisations**: every organisation on this server, oldest first, with its status, members and projects. Find
  one by part of its name or id. **New organisation** makes one with a default project and invites its first admin
  (not in Matura mode).
- **One organisation**: its use (runs in the last 30 days, runs going and waiting, spending today and this month,
  bytes of attached files and exports), its status, your **Quotas** for it beside what applies now, **Suspend** and
  **Resume**, **Support access**, and its members and projects. **Usage** opens its usage.
- **Usage and chargeback**: usage for a period of whole UTC days, per organisation, project or organisation and day,
  with a total; **Download CSV** saves the same as a spreadsheet.

With support access, **Work in this organisation** moves the whole app into it as a viewer (your sign-in's default
organisation becomes that one). The console's **The app works in** list moves you back to your own. With
development sign-in there is one organisation, and in Matura mode the sign-in names it, so there you act in it
with the `X-Org-Id` header instead.

## What an operator sees and does

| Call | What it does |
|---|---|
| `GET /v1/operator/orgs?q=` | every organisation, oldest first: name, status, members, projects |
| `POST /v1/operator/orgs` | a new organisation with a default project; `admin_email` invites its first admin (they join at their first sign-in). Not in Matura mode, where organisations come from Matura |
| `GET /v1/operator/orgs/{org_id}` | one organisation: members, projects, runs in the last 30 days, runs running and waiting (and the oldest wait), spending today and this month, bytes of attached files and exports, quotas, what applies, status |
| `PUT /v1/operator/orgs/{org_id}/quotas` | the operator's ceilings for it (below) |
| `POST /v1/operator/orgs/{org_id}/suspend` | suspend it, with a reason (below) |
| `POST /v1/operator/orgs/{org_id}/resume` | open it again |
| `GET /v1/operator/usage` | usage for chargeback (below) |
| `POST /v1/operator/orgs/{org_id}/support-access` | a viewer seat for support (below); `DELETE` ends it |

Every call, reads too, is recorded in the audit log of the organisation it concerns (`operator_read_org`,
`operator_suspend_org`, ...; `"caller": "operator"`), in that organisation's own hash chain, and forwarded to the
SIEM like other security events. The organisation's admins see them in Settings > Audit log. The list of
organisations and usage across all of them are recorded in the operator's own organisation.

## Quotas

`PUT /v1/operator/orgs/{org_id}/quotas` sets the operator's ceilings for one organisation, each below the server's
own (a value above it is refused): runs at once (`max_concurrent_runs`), the longest run (`max_run_seconds`),
spending a day and a month (`max_cost_usd_day`, `max_cost_usd_month`), actions a run, the four rate limits, the
longest API token lifetime and the two web session timeouts. The body replaces the earlier ceilings: a field left
out has none.

The lowest of the server's, the operator's and the organisation's own value applies, at once and on every server
within 15 seconds. An organisation that set nothing gets the operator's ceiling; one that set more is cut to it, and
saving a higher value is refused with "the operator of this service limits this to ... for your organisation".
The organisation's admins read the operator's ceilings in `limits.operator` of `GET /v1/org/settings`.

## Suspending an organisation

`POST /v1/operator/orgs/{org_id}/suspend {"reason": "..."}` refuses everything at once, as for an organisation being
deleted: sign-ins, API tokens, deployment keys, share links and webhooks answer 403 with
`organisation_suspended_by_operator`. Signed-in members (and their API tokens) also read the reason, so write it for
them; visitors, webhook senders and callers with a deployment's key do not. And
schedules and events start no runs. Its runs in flight stop. Nothing is deleted, and its admins cannot lift it: only
`POST .../resume` does. Runs stopped by the suspension stay stopped.

If you suspend the organisation you work in yourself, the app closes for you too, except the operator console and the
operator API (your sign-in and your operator token): resume it there. The same holds while your organisation is being
deleted. So that somebody can always operate the service, deleting the only organisation its operators belong to, and
removing or erasing the last operator who has signed in, are refused (409, `last_operator`): give an operator a seat in
another organisation first. What an identity provider does over SCIM, and Matura, are not checked.

This is not the organisation's own deletion (Settings > Organisation > Delete), which its admins can take back during
the grace period; an organisation can be both.

## Usage and chargeback

`GET /v1/operator/usage?since=&until=&group_by=org|project|day&org_id=&format=json|csv` adds up, per organisation, per
project, or per organisation and UTC day: runs, tokens and their cost, as each organisation's spending report counts
them (runs by when they started, conversations deleted since included), and model calls outside runs (the Copilot,
AI judges) apart, then the total. The default period is this month so far; at most 400 days at a time. `format=csv`
downloads a spreadsheet (UTF-8; a name a spreadsheet would run as a formula starts with `'`).

Costs are what the model catalog's prices say; a model with no price adds tokens but no cost.

## Support access

`POST /v1/operator/orgs/{org_id}/support-access {"hours": 4, "reason": "ticket 4711"}` gives the operator a
**viewer** seat in the organisation for that long (at most 72 hours). Act in it with the `X-Org-Id` header (the web
app's organisation switcher). The organisation's admins see the seat on the Members page, with its reason and when
it ends, and can remove it sooner. It ends by itself at its time (the retention job then deletes it and records
`support_access_ended`); `DELETE .../support-access` ends it now. An API token made in the seat does not work, and an
operator who is already a member of the organisation gets no seat on top of their own role (409).

## The public status

`GET /v1/status` answers anyone with one word, for a status page or a monitor: `operational`, `degraded` (running,
but the sandbox service or the blob store does not answer) or `unavailable` (the database does not). No version and
no names; it is worked out at most every 10 seconds whoever asks.
