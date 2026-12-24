# Evaluate AgentCanvas

AgentCanvas lets you **design visually, gate with evaluations, ship as code on your framework**. This page is a
30-minute path through the parts that set it apart, then a checklist for a proof of concept with your own data.
Evaluating is free for everyone ([Editions](editions.md)).

## 30 minutes

| Minutes | Do this | You have seen |
|---|---|---|
| 0–5 | [Run it on your computer](run-locally.md#run-everything-in-docker) with one command, and pick a model on the first-run screen (or the built-in demo model, no key needed). | A self-hosted install with its own database and sandbox |
| 5–10 | Start from a template ([Getting started](getting-started.md#option-c-start-from-a-template)), press **▶ Run** and watch each step. | The canvas, live runs, cost and time per step |
| 10–15 | Set a breakpoint, run again, step back through the timeline and fork from a step ([Running and debugging](run-and-debug.md)). | Debugging like code |
| 15–20 | Save two runs as test cases, add an evaluator and run an experiment; then add a release gate ([Evaluation Studio](evaluation.md#release-gates)). | Releases that score worse are refused |
| 20–25 | Open the **Code** tab, switch the framework (LangGraph to Pydantic AI, say) and export the project ([Export](export.md)). | Your workflow as an ordinary project you can run without AgentCanvas |
| 25–30 | Publish it behind an API key, open its chat page, and look at **Settings › Policies** and the audit log ([Publish](publish.md), [Policies](accounts.md#policies)). | One workflow from canvas to API, with governance |

Coming from n8n, Flowise, Langflow or OpenAI Agent Builder? [Import a flow](switching.md) in place of the template.

## Proof of concept checklist

Take one real process, with your own documents and apps, and check each line that matters to you.

| Area | Check | Where |
|---|---|---|
| Sign-in | People sign in with your identity provider; roles come from its groups; SCIM adds and removes them | [Organisations, roles and policies](accounts.md) |
| Access | Custom roles, separation of duties (builders do not publish), allowed networks, multi-factor sign-in | [Roles](accounts.md#roles) |
| Models | Your models, including local ones; approved models only; spending caps | [Models](models.md), [Approved models and connectors](accounts.md#approved-models-and-connectors) |
| Apps | The apps you need: business connectors, the gallery, the MCP registry, any MCP server or web API | [Connect to other agents and tools](agents-and-connectors.md) |
| Knowledge | Your documents answer questions, with citations | [Knowledge](knowledge.md) |
| Quality | A dataset of your real cases, evaluators that score them, a release gate | [Evaluation Studio](evaluation.md) |
| People in the loop | Approvals and questions reach the right people (inbox, e-mail links) | [Running and debugging](run-and-debug.md#human-decisions) |
| Shipping | API, MCP server, A2A, chat page or widget; schedules and webhooks | [Publish and integrate](publish.md) |
| Your framework | The export runs in your own pipeline, on the framework you standardise on | [Export](export.md), [Choosing a framework](frameworks.md) |
| Operations | Backups and restore, metrics, upgrades, high availability | [Deploy and operate](deploy.md), [Operations reference](operations.md) |
| Security review | Data flows, encryption, retention, isolation, the AI Act | [Security, privacy and compliance](security.md) |
| Licence and support | The edition and support tier you would need | [Editions and support](editions.md) |

Write down, for each line, *works*, *works with a change* or *missing*. Anything missing or unclear: ask through
[Contact](editions.md#contact) with your list; it is the fastest way to a precise answer.
