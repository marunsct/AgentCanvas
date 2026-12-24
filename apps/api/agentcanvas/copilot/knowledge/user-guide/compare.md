# How AgentCanvas compares

**Last checked: 2026-12-25.** Products change quickly: each fact about another product comes from a page linked under
[Sources](#sources), as it read on that date. Tell us when one is out of date ([Contact](editions.md#contact)).

AgentCanvas's promise to a team: **design visually, gate with evaluations, ship as code on your framework**. You draw
a flow that reads your documents, works in your apps, asks a person where it matters and sends the result. You test it
against real cases before each release. You run it here, or export it as an ordinary project on LangGraph, CrewAI,
Pydantic AI or one of seven other frameworks, which runs without AgentCanvas.

If you mostly connect SaaS apps with fixed steps, a workflow tool with thousands of ready-made integrations may suit
you better. If your team writes all its agents in code, an observability and deployment platform may.

## What it does today

| You want to | What there is | More |
|---|---|---|
| Start a flow from the outside world | A form page, an e-mail that arrives (mailbox, Mailgun, SendGrid or Postmark), a schedule, a signed webhook, or something new in an app (18 app triggers) | [Triggers](publish.md#triggers) |
| Work in business apps | 22 business connectors with 153 actions (Slack, Microsoft 365, Google Workspace, Salesforce, Jira…), your own from an OpenAPI document, 40 checked MCP servers, any MCP server or web API | [Connectors](connectors/index.md) |
| Send something at the end | **Send email**, **Post message** (Slack, Teams, any webhook), **Add row** and **HTTP request** steps: tests only show what would be sent, a send happens once, a run has a cap | [Steps that act](actions.md) |
| Answer from your documents | Knowledge bases kept in step with Google Drive, SharePoint or OneDrive, Confluence and S3, with citations, and people finding only what they may open at the source | [Knowledge](knowledge.md) |
| Keep people in charge | Approvals and questions in an Inbox, by e-mail link, or on buttons in Slack and Teams | [Human decisions](run-and-debug.md#human-decisions) |
| Let people use it | An app page, a chat page, a website widget, Slack, Microsoft Teams, an API, an MCP server, A2A and AG-UI | [Publish](publish.md), [Slack and Teams](channels.md) |
| Know that it is good enough | Datasets, evaluators, experiments, red teaming, scores on live runs, and gates that refuse a worse release | [Evaluation Studio](evaluation.md) |
| Govern it | Sign-in with OIDC or SAML, SCIM, custom roles, release approvals, approved models and connectors, organisation-wide guards, spending caps, an AI-system record for the EU AI Act, an audit log you can forward | [Organisations, roles and policies](accounts.md), [Security](security.md) |
| Take it with you | The same flow as a project for ten frameworks, with deploy files and tests, and a `GAPS.md` that says what differs | [Export](export.md) |

## What is not proven yet

Read this before you plan around a feature:

- **Connectors, Slack and Teams, e-mail triggers, knowledge sync and SAML sign-in have been tested against stand-ins
  for those services, not against live accounts yet.** The requests follow each provider's documentation. Try the ones
  you need early in a [proof of concept](evaluate.md#proof-of-concept-checklist), and tell us what you find.
- There is no certification, no independent penetration test and no tagged release yet
  ([Trust pack](https://github.com/marunsct/AgentCanvas/blob/main/docs/trust/index.md#what-the-project-does-not-have)).

## Portability, and its limits

A flow made of AI steps, agents with Python tools, knowledge search, paths, loops, approvals, questions and steps
that act runs on any of the ten frameworks, here and in the exported project. Some parts run on **LangGraph only**:
business app steps, MCP and web API tools, planning agents, subflows, maps, memory, Wait, safety blocks, saved
conversation history, breakpoints and time travel. The editor shows which framework can run your flow before you
choose it, and each export's `GAPS.md` lists what is different there
([What each framework can do](frameworks.md#what-each-framework-can-do)).

An exported project has no AgentCanvas server around it: no Inbox, no audit log, no organisation rules. Business apps
become web API calls with a token you supply.

## At a glance

| | AgentCanvas | n8n | Dify | Microsoft Copilot Studio | LangSmith |
|---|---|---|---|---|---|
| What it is | Visual builder for agents and workflows that compiles to your framework | Workflow automation with AI steps | Visual builder for AI apps and agents | Microsoft's agent builder | Tracing, evaluation and deployment for agents you write in code |
| Run it yourself | Yes, every edition | Yes (Community Edition; also Business and Enterprise) | Yes (Community and Enterprise) | No: Microsoft runs it | Enterprise plan only |
| Self-hosted licence | Business Source License 1.1 ([Licensing](licensing.md)) | Sustainable Use License (fair-code) | Dify Open Source License | — | Commercial |
| Ready-made integrations | 22 business connectors, 40 checked MCP servers, any MCP server or web API | 2,000+ | A marketplace of plugins and templates | 1,500+ connectors, MCP servers | Through your code |
| Evaluation | Datasets, evaluators, experiments, red team, live scores, and gates that refuse a worse release | Test datasets and metrics | See its documentation | Test sets and scores, safety evaluators, an API to run them from CI | Datasets, evaluators, experiments, online evaluation |
| Sign-in | OIDC, SAML and SCIM in every edition | SSO and LDAP on Business and Enterprise; audit logs on Enterprise | SSO on Enterprise | See its documentation | Custom SSO on Enterprise |
| Published price | Free edition; prices for companies are not published yet ([Editions](editions.md)) | Starter €20 and Pro €50 a month (paid yearly); Business €667 a month, self-hosted; Enterprise quoted | Cloud: Professional $590 and Team $1,590 a workspace a year; Enterprise quoted | $200 a month for 25,000 Copilot Credits, or pay as you go | Developer free; Plus $39 a seat a month and usage; Enterprise quoted |

"See its documentation" means the pages used here do not say; it is not a claim that the product lacks it.

## Where AgentCanvas is ahead

- **You can leave.** The same flow exports to ten frameworks as code you can read, run and change without AgentCanvas.
- **Quality before release.** Evaluations are part of publishing: a release gate refuses a version that scores worse
  than the one it replaces ([Release gates](evaluation.md#release-gates)).
- **Governance in the product you host.** Nothing of it is held back for a paid edition ([Editions](editions.md)).

## Where others are ahead

- **Integration count.** n8n and Copilot Studio list far more ready-made app integrations. A long tail of apps needs an MCP server or a web API here.
- **Managed service and support.** The others offer a service their maker runs, and paid support. AgentCanvas is
  self-hosted, and support is through GitHub for now ([Editions](editions.md#support-tiers)).
- **Licence for companies.** n8n and Dify can be self-hosted in production at no cost under their licences'
  conditions; AgentCanvas's licence makes production use by companies a paid licence ([Licensing](licensing.md)).

## Coming from Flowise or OpenAI Agent Builder

Both products have ended:

- **OpenAI Agent Builder** was shut down on 30 November 2026.
- **Flowise** reached its end of life on 31 August 2026. Its repository was archived on 13 August 2026 and takes no
  more changes.

AgentCanvas reads the files of both:
[Moving over, step by step](switching.md#moving-from-flowise-or-openai-agent-builder).

## Sources

Checked on 2026-12-25:

- n8n: [n8n.io/pricing](https://n8n.io/pricing/), [n8n.io/integrations](https://n8n.io/integrations/),
  [evaluations](https://docs.n8n.io/advanced-ai/evaluations/overview/)
- Dify: [dify.ai/pricing](https://dify.ai/pricing), [marketplace.dify.ai](https://marketplace.dify.ai/)
- Microsoft Copilot Studio: [product page](https://www.microsoft.com/en-us/microsoft-copilot/microsoft-copilot-studio),
  [agent evaluation](https://learn.microsoft.com/en-us/microsoft-copilot-studio/analytics-agent-evaluation-intro)
- LangSmith: [langchain.com/pricing](https://www.langchain.com/pricing),
  [evaluation](https://docs.langchain.com/langsmith/evaluation)
- OpenAI Agent Builder: [OpenAI's deprecations page](https://developers.openai.com/api/docs/deprecations)
- Flowise: [the Future of Flowise announcement](https://github.com/FlowiseAI/Flowise/discussions/6727), and its
  [repository](https://github.com/FlowiseAI/Flowise)
- AgentCanvas: this user guide and the code of the release it describes; a test counts the connectors, actions,
  triggers, MCP servers and frameworks named here

Checked on 2026-12-24: the licences of [n8n](https://github.com/n8n-io/n8n) and
[Dify](https://github.com/langgenius/dify).
