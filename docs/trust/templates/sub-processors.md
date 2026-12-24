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

Neither is offered yet. If one is, this page lists every
sub-processor that may process customers' data, and says how customers are told of a change and how they may
object. The table is a form: nothing in square brackets is a real sub-processor.

| Sub-processor | What it does | Data it may process | Where | Transfer safeguard |
|---|---|---|---|---|
| [hosting provider] | [runs the servers and the database] | [all customer data, encrypted at rest] | [region] | [for example the EU Standard Contractual Clauses] |
| [e-mail delivery] | [approval and notification e-mails] | [names, e-mail addresses, message text] | [to fill in] | [to fill in] |
| [support desk] | [support tickets] | [what customers put in a ticket] | [to fill in] | [to fill in] |
| [model providers the hosted service uses by default, if any] | [to fill in] | [prompts, run messages and tool results] | [to fill in] | [to fill in] |

Last changed: [date].
