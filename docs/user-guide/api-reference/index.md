<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference

Every endpoint of the AgentCanvas API, release 0.32.3: 588 endpoints in 57 areas, and the [schemas](schemas.md) of their bodies. These pages are made from the server's OpenAPI document (`packages/ir-schema/openapi.json`, or `GET /v1/openapi.json` on your server), so they describe the release they come with.

- **Before you start:** [API conventions](../api.md) (addresses, sign-in, errors, pages, retries, rate limits and the deprecation policy), [client libraries](../clients.md) and the [cookbook](../cookbook.md).
- **Sign-in.** Each endpoint says what signs in to it. Most take `Authorization: Bearer <token>` (a personal API token `act_…`, a service account's `acs_…`, or the identity provider's access token) and need a permission; a token limited to some permissions only reaches endpoints whose permission it holds. Those calls may also send `X-Org-Id` to act in another of your organisations (by default, the one you used last). The roles are in [Organisations, roles and policies](../accounts.md#roles).
- **Errors.** Every error answers a problem document ([Errors](../api.md#errors)); the tables below list the statuses an endpoint declares; the others of that page's table (`401`, `403`, `404`, `429`, `500`…) can come from any endpoint.
- **Clients.** Each endpoint names its method in the generated Python client (`agentcanvas_client`) and TypeScript client (`@agentcanvas/client`).
- [Deprecated](deprecated.md) lists what is to go away and what replaces it.

| Area | Endpoints |
|---|---|
| [action connections](action-connections.md) | 5 |
| [agent protocols](agent-protocols.md) | 6 |
| [AI incidents](ai-incidents.md) | 4 |
| [annotation queues](annotation-queues.md) | 10 |
| [apps](apps.md) | 21 |
| [auth](auth.md) | 19 |
| [catalog](catalog.md) | 16 |
| [channels](channels.md) | 10 |
| [connections](connections.md) | 8 |
| [connectors](connectors.md) | 16 |
| [copilot](copilot.md) | 16 |
| [datasets](datasets.md) | 17 |
| [deployments](deployments.md) | 26 |
| [evaluation](evaluation.md) | 1 |
| [evaluators](evaluators.md) | 7 |
| [events](events.md) | 3 |
| [experiments](experiments.md) | 12 |
| [files](files.md) | 2 |
| [forms](forms.md) | 2 |
| [git](git.md) | 6 |
| [guide](guide.md) | 2 |
| [inbox](inbox.md) | 3 |
| [knowledge](knowledge.md) | 26 |
| [library](library.md) | 6 |
| [memory](memory.md) | 4 |
| [online evaluation](online-evaluation.md) | 9 |
| [operator](operator.md) | 10 |
| [ops](ops.md) | 3 |
| [organisation](organisation.md) | 60 |
| [organisation guards](organisation-guards.md) | 12 |
| [organisation models](organisation-models.md) | 8 |
| [packs](packs.md) | 7 |
| [playground](playground.md) | 3 |
| [presence](presence.md) | 4 |
| [projects](projects.md) | 14 |
| [projects as code](projects-as-code.md) | 4 |
| [prompts](prompts.md) | 13 |
| [release gates](release-gates.md) | 3 |
| [releases](releases.md) | 17 |
| [run queue](run-queue.md) | 5 |
| [runs](runs.md) | 32 |
| [scim](scim.md) | 15 |
| [secrets](secrets.md) | 3 |
| [server](server.md) | 2 |
| [service accounts](service-accounts.md) | 9 |
| [setup](setup.md) | 5 |
| [share](share.md) | 10 |
| [tables](tables.md) | 8 |
| [tokens](tokens.md) | 5 |
| [tools](tools.md) | 1 |
| [trace export](trace-export.md) | 4 |
| [triggers](triggers.md) | 13 |
| [variables](variables.md) | 3 |
| [versions](versions.md) | 16 |
| [wizards](wizards.md) | 4 |
| [workflows](workflows.md) | 28 |
| [workspace](workspace.md) | 10 |
