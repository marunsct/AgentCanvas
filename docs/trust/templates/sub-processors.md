# Sub-processors (template)

**For self-hosted AgentCanvas the maintainers have no sub-processors**, because they process none of your data: the
software sends them nothing and switches off the usage telemetry of the agent frameworks that have one
([Security, privacy and compliance](../../user-guide/security.md)).

The services that do receive data are the ones **you** choose, under your own agreements with them:

- the categories are in [Third parties your data reaches](../../user-guide/security.md#third-parties-your-data-reaches);
- the exact services of each deployment (its models and their backups, embedding models, app connectors, web APIs,
  remote agents, judge models and trace export) are in its AI-system record, read from the published version
  (`GET /v1/deployments/{dep_id}/system-record`);
- an organisation can keep everyone to the models and connectors it approved (`GET /v1/org/run-policy`).

## If the licensor hosts AgentCanvas or supports it with access

**OWNER:** if a hosted edition or support with access to customers' installations is offered, list here every
sub-processor that may process customers' data, and keep the list current: say how customers are told of a change
(for example 30 days' notice by e-mail) and how they may object. Nothing below is a real sub-processor until the
owner fills it in.

| Sub-processor | What it does | Data it may process | Where | Transfer safeguard |
|---|---|---|---|---|
| **OWNER:** hosting provider | **OWNER:** runs the servers and the database | **OWNER:** all customer data, encrypted at rest | **OWNER:** region | **OWNER:** for example the EU Standard Contractual Clauses |
| **OWNER:** e-mail delivery | **OWNER:** approval and notification e-mails | **OWNER:** names, e-mail addresses, message text | **OWNER** | **OWNER** |
| **OWNER:** support desk | **OWNER:** support tickets | **OWNER:** what customers put in a ticket | **OWNER** | **OWNER** |
| **OWNER:** model providers the hosted service uses by default, if any | **OWNER** | **OWNER:** prompts, run messages and tool results | **OWNER** | **OWNER** |

Last changed: **OWNER:** date.
