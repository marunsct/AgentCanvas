# How AgentCanvas compares

<!-- OWNER: approve this page's wording (and the prices quoted) before each release that ships it. -->

**Last checked: 2026-12-24.** Products change quickly: each fact about another product comes from the page linked
under [Sources](#sources), as it read on that date. Tell us when one is out of date ([Contact](editions.md#contact)).

AgentCanvas's promise to a team: **design visually, gate with evaluations, ship as code on your framework**. One
picture of an agent, tested against real cases before each release, exported as an ordinary
LangGraph, OpenAI Agents SDK, CrewAI, Pydantic AI (or six other frameworks) project that runs without AgentCanvas.
If you mostly connect SaaS apps with fixed steps, a workflow tool with thousands of ready-made integrations may suit
you better; if your team writes all its agents in code, an observability and deployment platform may.

## At a glance

| | AgentCanvas | n8n | Dify | Microsoft Copilot Studio | LangSmith |
|---|---|---|---|---|---|
| What it is | Visual builder for agents and workflows that compiles to your framework | Workflow automation with AI steps | Visual builder for AI apps and agents | Microsoft's agent builder for Microsoft 365 | Tracing, evaluation and deployment for agents you write in code |
| Run it yourself | Yes, every edition | Yes (Community Edition) | Yes (Community edition) | No: Microsoft runs it | Enterprise plan only |
| Self-hosted licence | Business Source License 1.1 ([Licensing](licensing.md)) | Sustainable Use License (fair-code) | Dify Open Source License | — | Commercial |
| Your workflow as code you keep | Yes: ten frameworks, with a report of what does not carry over | No: runs on n8n | No: runs on Dify | No: runs on Microsoft's service | It is your code already |
| Ready-made integrations | 22 business connectors, connectors from OpenAPI documents, 40 checked MCP servers, the MCP registry, any MCP server or web API | Every integration on every plan (no count on the pricing page) | A marketplace of tools and plugins | 1,500+ connectors, MCP servers | Through your code |
| Evaluation and release gates | Datasets, evaluators, experiments, red team, gates that refuse a worse release, online evaluation | See its documentation | See its documentation | See its documentation | Datasets, evaluators, experiments, online evaluation |
| Debugging | Breakpoints, time travel, edit and fork state, mocked steps, cost per step | Execution history | Run logs | Test pane | Traces; LangGraph Studio |
| Sign-in and governance | OIDC sign-in, SCIM, custom roles, policies, approved models and connectors, audit log, spending caps | SSO and LDAP on Business and Enterprise; audit logs on Enterprise | SSO on Enterprise | Microsoft Entra ID, Microsoft 365 admin | See its documentation |
| Channels | API, MCP server, A2A, AG-UI, chat page, website widget (with voice), schedules, webhooks | Triggers, webhooks and a chat trigger | API, web app, embedding | Teams, SharePoint, Copilot Chat, websites | Agent Server API |
| Published price | **OWNER** ([Editions](editions.md)) | Starter €20 and Pro €50 a month (yearly); Business €667 a month self-hosted; Enterprise quoted | Professional $590 and Team $1,590 a workspace a year; Enterprise quoted | $200 a month for 25,000 Copilot Credits, or pay as you go | Developer free; Plus $39 a seat a month and usage; Enterprise quoted |

"See its documentation" means the pricing page used here does not say; it is not a claim that the product lacks it.

## Where AgentCanvas is ahead

- **No lock-in to AgentCanvas's runtime.** The same workflow exports to ten frameworks, and the gap report says what
  a framework cannot do before you choose it ([Choosing a framework](frameworks.md), [Export](export.md)).
- **Quality before release.** Evaluations are part of publishing: a release gate refuses a version that scores
  worse than the one it replaces ([Evaluation Studio](evaluation.md#release-gates)).
- **Governance in the product you host.** Policies, approved models and connectors checked at every run, separation
  of duties, an AI-system record for the EU AI Act, and an audit log you can forward ([Security](security.md)).

## Where others are ahead

- **Integration count.** n8n and Copilot Studio offer far more ready-made app integrations. AgentCanvas narrows the
  gap with the MCP registry and business connectors, but a long tail of apps needs an MCP server or a web API.
- **Managed service and certifications.** Copilot Studio and LangSmith are run for you, with their providers'
  compliance certifications; AgentCanvas is self-hosted unless a hosted service is offered ([Editions](editions.md)).
- **Licence for companies.** n8n and Dify can be self-hosted in production at no cost under their licences'
  conditions; AgentCanvas's licence makes production use by companies a paid licence ([Licensing](licensing.md)).

## Sources

Checked on 2026-12-24:

- n8n: [n8n.io/pricing](https://n8n.io/pricing/); licence: [github.com/n8n-io/n8n](https://github.com/n8n-io/n8n)
- Dify: [dify.ai/pricing](https://dify.ai/pricing); licence: [github.com/langgenius/dify](https://github.com/langgenius/dify)
- Microsoft Copilot Studio: [microsoft.com/microsoft-copilot/microsoft-copilot-studio](https://www.microsoft.com/en-us/microsoft-copilot/microsoft-copilot-studio)
- LangSmith: [langchain.com/pricing](https://www.langchain.com/pricing)
- AgentCanvas: this user guide, for the release it describes
