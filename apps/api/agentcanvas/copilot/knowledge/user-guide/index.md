# AgentCanvas user guide

**Design visually, gate with evaluations, ship as code on your framework.**

AgentCanvas is a visual builder for AI agents and agentic workflows. You draw a workflow on a canvas (models,
agents, tools, routers, human approvals, memory) and AgentCanvas turns it into a real program for the framework you
pick: [LangGraph](https://langchain-ai.github.io/langgraph/) / LangChain / Deep Agents, the OpenAI Agents SDK, CrewAI,
Google ADK, Pydantic AI, Agno, the Microsoft Agent Framework, Strands, LlamaIndex (all Python) or Mastra
(TypeScript). You can run it, debug, test, evaluate, export and publish it behind an API
([Choosing a framework](frameworks.md)).

![Home page](img/home.png)

## What you can do

| | |
|---|---|
| **Use any model** | Claude, GPT, Gemini, Mistral, Groq, DeepSeek, Grok, any OpenAI-compatible API, or models on your own computer (Ollama, LM Studio, vLLM, llama.cpp). Choose one on the first-run screen, with its API key. |
| **Build** | Drag widgets onto a canvas, wire them up, and configure them in the Inspector. Start from one of 39 templates (beginner to advanced) in the [template gallery](templates.md), a guided four-step build, or the [Beginner's guide](beginner-guide.md). Hover or click any dot on a block to see what it does and what can connect to it. Add your own Python scripts, tools and custom widgets in the project workspace. |
| **Run and debug** | Run a workflow and watch each step light up. Pause for human approvals, set breakpoints, step back through the timeline, edit state and fork, and read a plain-language explanation of what happened. See tokens, cost and latency per step. |
| **Connect** | Work in business apps with [connectors](connectors/index.md), answer from documents kept in step with Drive, SharePoint, Confluence or S3 ([Knowledge](knowledge.md)), and end a flow with an e-mail, a message, a table row or a web request ([Steps that act](actions.md)): tests only show what would be sent. |
| **Test and evaluate** | Save runs as test cases, build datasets, score runs with evaluators (exact match, regex, schema, LLM judge, tool trajectory, your own code), compare versions in experiments, and block releases that score worse. |
| **Ship** | Freeze versions, export a standalone project, or publish to an environment: an app page, a chat page, a website widget, Slack, Teams or an API. Start runs from a form, an e-mail, a schedule, a webhook or something new in an app, and keep scoring live traffic in production. |
| **Govern** | Sign in with your identity provider (OIDC or SAML), keep organisations apart, give people roles, write policies the editor and publishing enforce, and read the audit log. How your data is stored, protected and shared is in [Security, privacy and compliance](security.md). |

## Where to start

1. [Run AgentCanvas on your computer](run-locally.md): one Docker command, or from source with a two-minute smoke
   test.
   Coming from OpenAI Agent Builder or Flowise (both have closed), Langflow or n8n? [Import your flows](switching.md).
2. [Getting started](getting-started.md): build and run your first workflow.
3. [Core concepts](concepts.md): the handful of ideas everything else builds on.

Choosing a platform for a team? [Evaluate AgentCanvas](evaluate.md) in 30 minutes, see
[how it compares](compare.md) and its [editions and support](editions.md).

Then dive into the area you need:

- [Models and API keys](models.md)
- [Building on the canvas](canvas.md) and the [widget reference](widgets.md)
- [Running and debugging](run-and-debug.md)
- [Workspace: code, secrets and events](workspace.md)
- [Memory](memory.md)
- [Evaluation Studio](evaluation.md)
- [Publish and integrate](publish.md); for developers, the [API conventions](api.md) (errors, pages, retries,
  versioning), the [client libraries](clients.md), the [cookbook](cookbook.md), the [command line](cli.md) and
  [every endpoint](api-reference/index.md)
- [Event webhooks](events.md): tell your own systems when runs fail, versions publish and more
- [Settings and moving around](settings.md)
- [Organisations, roles and policies](accounts.md)
- Running AgentCanvas for a team: [Deploy and operate](deploy.md), the [Operations reference](operations.md)
  (metrics, restore, runbooks) and every [server setting](server-settings.md)
- [FAQ](faq.md)

To change AgentCanvas itself, see the
[developer documentation](https://github.com/marunsct/AgentCanvas/blob/main/docs/developer/README.md).

## Current release

This guide describes AgentCanvas as of **v0.32.3** and the changes not yet released. See the
[changelog](https://github.com/marunsct/AgentCanvas/blob/main/CHANGELOG.md) for what changed in each release.
