<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: channels

The 10 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/channels/slack/{binding_id}/events`](#slack_events) | `slack_events` |
| [`POST /v1/channels/slack/{binding_id}/interactions`](#slack_interaction) | `slack_interaction` |
| [`POST /v1/channels/teams/{binding_id}/messages`](#teams_messages) | `teams_messages` |
| [`GET /v1/deployments/{dep_id}/channels/slack`](#get_slack_channel) | `get_slack_channel` |
| [`PUT /v1/deployments/{dep_id}/channels/slack`](#put_slack_channel) | `put_slack_channel` |
| [`DELETE /v1/deployments/{dep_id}/channels/slack`](#delete_slack_channel) | `delete_slack_channel` |
| [`GET /v1/deployments/{dep_id}/channels/teams`](#get_teams_channel) | `get_teams_channel` |
| [`PUT /v1/deployments/{dep_id}/channels/teams`](#put_teams_channel) | `put_teams_channel` |
| [`DELETE /v1/deployments/{dep_id}/channels/teams`](#delete_teams_channel) | `delete_teams_channel` |
| [`GET /v1/deployments/{dep_id}/channels/teams/package`](#get_teams_package) | `get_teams_package` |

## `POST /v1/channels/slack/{binding_id}/events` { #slack_events }

Slack's Events API: a mention of the bot or a direct message to it starts (or continues) a conversation with
the deployment; the answer comes in the thread. Answered at once; Slack's retries start nothing.

- **Sign-in:** Slack's request signature
- **Clients:** Python `slack_events`, TypeScript `slackEvents`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `binding_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/channels/slack/{binding_id}/interactions` { #slack_interaction }

Slack's interactivity: Approve and Deny decide as the member of the organisation whose e-mail address Slack has
for the person who pressed the button, after the same checks as the Inbox. Anyone else is told so, privately.

- **Sign-in:** Slack's request signature
- **Clients:** Python `slack_interaction`, TypeScript `slackInteraction`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `binding_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/channels/teams/{binding_id}/messages` { #teams_messages }

Teams' Bot Connector: a person's message to the bot (a personal chat, or a mention in a channel or a group
chat) starts or continues a conversation with the deployment, answered in the same place; a card's Approve or
Deny decides as the matching member, after the Inbox's checks. Every request carries Microsoft's signed token,
checked before anything else. Answered at once; a message seen before starts nothing.

- **Sign-in:** Microsoft Teams' signed request
- **Clients:** Python `teams_messages`, TypeScript `teamsMessages`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `binding_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/channels/slack` { #get_slack_channel }

The deployment's Slack app: whether it is set up and working, the manifest to create it from, and the two
addresses Slack calls. Never its token or secret. Reading it creates nothing.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_slack_channel`, TypeScript `getSlackChannel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SlackOut`](schemas.md#slackout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/deployments/{dep_id}/channels/slack` { #put_slack_channel }

Set up the deployment's Slack app (the first call makes its addresses and manifest), save the bot token and
signing secret Slack shows once the app exists (the token is checked with Slack, which says its workspace), switch
it on or off, or say whether approvals are decided in Slack.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `put_slack_channel`, TypeScript `putSlackChannel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SlackIn`](schemas.md#slackin)

| Field | Type | Required | Description |
|---|---|---|---|
| `approvals` | boolean or null |  | approvals may be decided with Slack's buttons |
| `bot_token` | string or null |  | the app's Bot User OAuth Token (xoxb-…), from OAuth & Permissions |
| `enabled` | boolean or null |  | off: Slack's messages are not answered |
| `signing_secret` | string or null |  | the app's Signing Secret, from Basic Information |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SlackOut`](schemas.md#slackout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/deployments/{dep_id}/channels/slack` { #delete_slack_channel }

Remove the deployment's Slack app here: its token and secret are deleted and Slack's calls are refused (the
conversations stay). Remove the app in Slack too.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `delete_slack_channel`, TypeScript `deleteSlackChannel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/channels/teams` { #get_teams_channel }

The deployment's Teams bot: whether it is set up and working, and the messaging endpoint for its Azure Bot.
Never its client secret. Reading it creates nothing.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_teams_channel`, TypeScript `getTeamsChannel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TeamsOut`](schemas.md#teamsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/deployments/{dep_id}/channels/teams` { #put_teams_channel }

Set up the deployment's Teams bot (the first call makes its messaging endpoint), save its App ID, tenant ID
and client secret (checked with Microsoft's sign-in once all three are known), switch it on or off, or say
whether approvals are decided in Teams.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `put_teams_channel`, TypeScript `putTeamsChannel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`TeamsIn`](schemas.md#teamsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `app_id` | string or null |  | the Azure Bot's Microsoft App ID (Configuration), a GUID |
| `app_password` | string or null |  | a client secret of the app registration (Certificates & secrets) |
| `approvals` | boolean or null |  | approvals may be decided with the cards' buttons |
| `enabled` | boolean or null |  | off: Teams messages are not answered |
| `tenant_id` | string or null |  | the Directory (tenant) ID the bot's app registration is in |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TeamsOut`](schemas.md#teamsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/deployments/{dep_id}/channels/teams` { #delete_teams_channel }

Remove the deployment's Teams bot here: its client secret is deleted and Teams' calls are refused (the
conversations stay). Remove the app in Teams and the Azure Bot too.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `delete_teams_channel`, TypeScript `deleteTeamsChannel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/channels/teams/package` { #get_teams_package }

The Teams app package (manifest.json and two icons, in a zip) to upload in Teams (Apps &gt; Manage your apps &gt;
Upload an app) or the Teams admin centre. Needs the bot's App ID; it holds no secret.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_teams_package`, TypeScript `getTeamsPackage`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | the Teams app package | any; any (`application/zip`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
