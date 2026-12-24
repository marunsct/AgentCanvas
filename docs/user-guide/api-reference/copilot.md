<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: copilot

The 16 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/copilot-settings`](#get_copilot_settings) | `get_copilot_settings` |
| [`PUT /v1/projects/{project_id}/copilot-settings`](#put_copilot_settings) | `put_copilot_settings` |
| [`POST /v1/projects/{project_id}/runs/ask`](#ask_about_runs) | `ask_about_runs` |
| [`GET /v1/workflows/{wf_id}/copilot`](#get_conversation) | `get_conversation` |
| [`DELETE /v1/workflows/{wf_id}/copilot`](#new_chat) | `new_chat` |
| [`POST /v1/workflows/{wf_id}/copilot/code`](#code_help) | `code_help` |
| [`POST /v1/workflows/{wf_id}/copilot/messages`](#send_message) | `send_message` |
| [`PUT /v1/workflows/{wf_id}/copilot/model`](#choose_chat_model) | `choose_chat_model` |
| [`GET /v1/workflows/{wf_id}/copilot/models`](#copilot_models) | `copilot_models` |
| [`POST /v1/workflows/{wf_id}/copilot/proposals/{proposal_id}`](#decide_proposal) | `decide_proposal` |
| [`POST /v1/workflows/{wf_id}/copilot/proposals/{proposal_id}/accept`](#accept_proposal) | `accept_proposal` |
| [`POST /v1/workflows/{wf_id}/copilot/stop`](#stop_turn) | `stop_turn` |
| [`GET /v1/workflows/{wf_id}/copilot/threads`](#list_copilot_threads) | `list_copilot_threads` |
| [`PATCH /v1/workflows/{wf_id}/copilot/threads/{conv_id}`](#rename_thread) | `rename_thread` |
| [`DELETE /v1/workflows/{wf_id}/copilot/threads/{conv_id}`](#delete_copilot_thread) | `delete_copilot_thread` |
| [`POST /v1/workflows/{wf_id}/copilot/threads/{conv_id}/open`](#open_thread) | `open_thread` |

## `GET /v1/projects/{project_id}/copilot-settings` { #get_copilot_settings }

Get Copilot Settings

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_copilot_settings`, TypeScript `getCopilotSettings`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SettingsOut`](schemas.md#settingsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/copilot-settings` { #put_copilot_settings }

Turn the Copilot on or off, pick its model (the project's or a separate one) and its token limit. Fields left
out keep their saved value (an explicit null clears one), so a client that does not know a field cannot erase it.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `put_copilot_settings`, TypeScript `putCopilotSettings`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`CopilotSettings`](schemas.md#copilotsettings)

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | {"$secret": NAME} |
| `ask_model` | string or null |  | split mode: a cheaper model for Ask-mode questions |
| `base_url` | string or null |  |  |
| `context_tokens` | integer or null |  | the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it |
| `enabled` | boolean |  | Default `true`. |
| `model` | string or null |  | provider:model when separate |
| `notes` | string |  | project conventions the Copilot always reads Default `""`. |
| `privacy` | one of `"standard"`, `"local_only"` |  | local_only: the Copilot may only use models running on your own machines Default `"standard"`. |
| `source` | one of `"workflow"`, `"separate"` |  | Default `"workflow"`. |
| `token_cap` | integer |  | per conversation, in + out Default `400000`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SettingsOut`](schemas.md#settingsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/runs/ask` { #ask_about_runs }

Ask the Copilot about the project's runs (the Runs page's Ask box): it searches them with `search_runs` only
and answers in a few sentences, with the runs it found. Nothing is kept. Counts against the spending caps.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `ask_about_runs`, TypeScript `askAboutRuns`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`RunAskIn`](schemas.md#runaskin)

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes | e.g. "failed runs about refunds last week" |
| `workflow_id` | string or null |  | keep the searches to this workflow (the page's filter) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunAskOut`](schemas.md#runaskout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/copilot` { #get_conversation }

Get Conversation

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_conversation`, TypeScript `getConversation`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ConversationOut`](schemas.md#conversationout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/workflows/{wf_id}/copilot` { #new_chat }

Start over: the open conversation is archived (listed under the person's conversations), or dropped when it
has no messages.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `new_chat`, TypeScript `newChat`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/copilot/code` { #code_help }

Copilot help in the code editor: write code from a description, explain it, or fix it. The answer is a
proposal the editor shows as a diff; nothing is written to the workspace here.

- **Sign-in:** permission `code.edit` (built-in roles from builder up)
- **Clients:** Python `code_help`, TypeScript `codeHelp`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`CodeHelpIn`](schemas.md#codehelpin)

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"write"`, `"explain"`, `"fix"` | yes |  |
| `content` | string |  | the file as it is in the editor, unsaved edits included Default `""`. |
| `instruction` | string |  | what to write, or what to change Default `""`. |
| `path` | string | yes |  |
| `problems` | array of string |  | ruff findings shown for the file |
| `selection` | string or null |  | the selected lines, when any |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`CodeHelpOut`](schemas.md#codehelpout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/copilot/messages` { #send_message }

Ask the Copilot (`ask`: questions only, any role) or have it build (`build`: builders) — an SSE stream.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `send_message`, TypeScript `sendMessage`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`MessageIn`](schemas.md#messagein)

| Field | Type | Required | Description |
|---|---|---|---|
| `allow_real_runs` | boolean |  | the person allows test runs that call real models Default `false`. |
| `mode` | one of `"build"`, `"ask"` |  | Default `"build"`. |
| `text` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/workflows/{wf_id}/copilot/model` { #choose_chat_model }

Switch the model of the open conversation (PLAN §2.3). It must pass the project's model policies and privacy
setting; "New chat" goes back to the project's.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `choose_chat_model`, TypeScript `chooseChatModel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ChatModelIn`](schemas.md#chatmodelin)

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string or null |  | provider:model for this conversation; null: the project's |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ModelInfoOut`](schemas.md#modelinfoout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/copilot/models` { #copilot_models }

The models the conversation can switch to (PLAN §2.3): only those set up to answer here, so the menu does not
offer a model that would fail for want of a key or a running server.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `copilot_models`, TypeScript `copilotModels`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ModelOption`](schemas.md#modeloption) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/copilot/proposals/{proposal_id}` { #decide_proposal }

Record what the person did with a proposal: rejected, or accepted with its commands already applied by the
client (tests, notes and workspace files are saved here). The editor accepts through `…/accept` instead, which
applies the commands too, all or nothing.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `decide_proposal`, TypeScript `decideProposal`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `proposal_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ProposalDecision`](schemas.md#proposaldecision)

| Field | Type | Required | Description |
|---|---|---|---|
| `commands` | array of integer or null |  | accepted: the indices of the changes kept (the editor applied those); null = all |
| `files` | array of integer or null |  | accepted: the indices of the files to write; null = all |
| `notes` | boolean |  | accepted: add the proposal's notes to the project's Copilot notes Default `true`. |
| `status` | one of `"accepted"`, `"rejected"` | yes |  |
| `tests` | array of integer or null |  | accepted: the indices of the tests to save; null = all |
| `triggers` | array of integer or null |  | accepted: the indices of the triggers to make; null = all |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/copilot/proposals/{proposal_id}/accept` { #accept_proposal }

Accept a proposal, or the ticked part of it, all or nothing: the kept changes are applied to the draft the
editor has (`If-Match`), its tests and notes saved, its triggers made (switched off), its workspace files
written and the proposal marked accepted, or none of it happens. Refused (409) when the draft or a file changed
since in a way the proposal no longer fits; refused (422) when leaving changes out would break the
workflow (a step without the field it writes, a wire without its step).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `accept_proposal`, TypeScript `acceptProposal`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `proposal_id` | path | string | yes |  |
| `If-Match` | header | string or null |  |  |

**Body** (`application/json`, required): [`AcceptIn`](schemas.md#acceptin)

| Field | Type | Required | Description |
|---|---|---|---|
| `commands` | array of integer or null |  | the indices of the changes to apply; null = all |
| `files` | array of integer or null |  | the indices of the files to write; null = all |
| `notes` | boolean |  | add the proposal's notes to the project's Copilot notes Default `true`. |
| `tests` | array of integer or null |  | the indices of the tests to save; null = all |
| `triggers` | array of integer or null |  | the indices of the triggers to make, switched off; null = all |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AcceptOut`](schemas.md#acceptout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/copilot/stop` { #stop_turn }

End the Copilot's answer to your last message (the panel's Stop button): the model call is cancelled, so no
more tokens are spent; what was said so far stays in the conversation, marked stopped. `stopped: false` when
nothing is answering on this server (it already finished, or another replica answers: closing the stream ends it
there too).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `stop_turn`, TypeScript `stopTurn`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`StopOut`](schemas.md#stopout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/copilot/threads` { #list_copilot_threads }

The person's Copilot conversations about this workflow, newest first.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_copilot_threads` (every page: `iter_list_copilot_threads`), TypeScript `listCopilotThreads`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`CopilotThreadOut`](schemas.md#copilotthreadout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/workflows/{wf_id}/copilot/threads/{conv_id}` { #rename_thread }

Rename Thread

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `rename_thread`, TypeScript `renameThread`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `conv_id` | path | string | yes |  |

**Body** (`application/json`, required): [`CopilotThreadPatch`](schemas.md#copilotthreadpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `title` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`CopilotThreadOut`](schemas.md#copilotthreadout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/workflows/{wf_id}/copilot/threads/{conv_id}` { #delete_copilot_thread }

Delete Thread

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `delete_copilot_thread`, TypeScript `deleteCopilotThread`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `conv_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/copilot/threads/{conv_id}/open` { #open_thread }

Reopen an archived conversation; the open one is archived (or dropped when empty).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `open_thread`, TypeScript `openThread`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `conv_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
