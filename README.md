# AgentCanvas

[![CI](https://github.com/marunsct/AgentCanvas/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/marunsct/AgentCanvas/actions/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-marunsct.github.io-4338ca)](https://marunsct.github.io/AgentCanvas/)
[![License: BSL 1.1](https://img.shields.io/badge/license-BSL%201.1-blue)](docs/user-guide/licensing.md)

**Draw an AI agent workflow, run and debug it, then take it with you as code for the framework you choose.**
Design visually, gate with evaluations, ship as code on your framework.

Build a flow that starts from a form, an e-mail, a schedule or an app, reads your documents, works in tools like Slack,
Google Workspace, Microsoft 365 and Salesforce, asks a person before it matters, and sends the result. Drag blocks,
wire them up, press **▶ Run** and watch each step light up.

Behind the picture is a real project for **LangGraph** (with LangChain and Deep Agents), the **OpenAI Agents SDK**,
**CrewAI**, **Google ADK**, **Pydantic AI**, **Agno**, **Microsoft Agent Framework**, **Strands**, **LlamaIndex** or
**Mastra** (TypeScript). Switch frameworks with one setting, read the code in the **Code** tab, and export it.

<p align="center">
  <img src="docs/assets/demo.gif" width="100%"
       alt="Picking the Support triage template, running it through a tool approval, reading its LangGraph code, then switching it to Pydantic AI and Agno">
</p>

## Why AgentCanvas

- **Code you can leave with.** Every workflow compiles to an idiomatic project for the framework you pick, with the
  small runtime it needs. Export it, read it, run it without AgentCanvas.
- **One picture, ten frameworks.** Try the same workflow on LangGraph, CrewAI or Pydantic AI before you commit.
  AgentCanvas says what does not carry over: business app steps, MCP and web API tools, subflows, memory and time
  travel are LangGraph only ([what each framework can do](docs/user-guide/frameworks.md#what-each-framework-can-do)).
- **Works in your apps.** 22 [business connectors](docs/user-guide/connectors/index.md) with 150 actions, 40 checked
  MCP servers, your own connector from an OpenAPI document, and any MCP server or web API.
- **Answers from your documents.** Knowledge bases with citations, kept in step with Google Drive, SharePoint,
  Confluence or S3 ([knowledge](docs/user-guide/knowledge.md)).
- **Finishes the job safely.** Send an e-mail, post to Slack or Teams, add a row or call a web service. A test only
  shows what it would send, a send happens once, and a person can approve it first, in the Inbox or in Slack or Teams
  ([steps that act](docs/user-guide/actions.md)).
- **Debug it like code.** Breakpoints, time travel, pinned and mocked steps, cost per step, Explain mode, dry runs
  and tool approvals.
- **Any model, local ones too.** Claude, GPT, Gemini, Mistral, Groq, DeepSeek, Grok, any OpenAI-compatible API, or
  Ollama, LM Studio, vLLM and llama.cpp on your own machine. No key needed to try it: a demo model runs every template.
- **Bring your flows.** Import n8n, Flowise and Langflow exports and OpenAI Agents SDK code. n8n's Slack, Gmail,
  Google Sheets, Airtable, GitHub and web request steps keep their settings. Apps plugged into an n8n AI Agent become
  the agent's business app blocks, which ask a person before they change something. Schedules, webhooks and app
  triggers come along switched off, and a note lists
  [what stays a placeholder](docs/user-guide/switching.md#what-becomes-what). Flowise and OpenAI Agent Builder have
  closed: [here is the way over](docs/user-guide/switching.md#moving-from-flowise-or-openai-agent-builder).
- **Ship it.** Publish a workflow as an app page, a chat page, a website widget, a Slack or Teams bot, an API, an MCP
  server, an A2A agent or an AG-UI endpoint. Start it from a form, an e-mail, a schedule, a webhook or something new in
  an app.
- **Test it.** Datasets, evaluators, experiments, red teaming and release gates in the Evaluation Studio.
- **Ready for a team when you are.** Sign-in with OIDC or SAML, SCIM, organisations, custom roles, release approvals,
  organisation-wide guards, spending caps and an audit log.

**What is not proven yet:** the connectors, Slack and Teams, e-mail triggers, knowledge sync and SAML sign-in have been
tested against stand-ins for those services, not against live accounts. Try the ones you need early, and
[tell us](https://github.com/marunsct/AgentCanvas/issues) what you find. How it sets beside n8n, Dify, Copilot Studio
and LangSmith: [How AgentCanvas compares](docs/user-guide/compare.md).

Not sure where to start? Describe what you want and the **AI Copilot** builds the workflow, or pick one of 41
[templates](docs/user-guide/templates.md).

## Quick start with Docker

```bash
git clone https://github.com/marunsct/AgentCanvas.git && cd AgentCanvas
make docker-up    # Postgres (pgvector), the API, two sandboxes, an egress proxy, the web app: http://localhost:7777
```

The image carries every framework (several GB); `FRAMEWORKS=none WITH_MASTRA=false make docker-up` builds a
small one with LangGraph and the OpenAI Agents SDK only.

Open http://localhost:7777 and choose your model on the first-run screen: Claude, GPT, Gemini, Mistral, Groq,
DeepSeek, Grok, any OpenAI-compatible API, or a local model with Ollama, LM Studio, vLLM or llama.cpp. See
[Models and API keys](docs/user-guide/models.md).

## Quick start from source (no API keys needed)

Prerequisites: Python tooling [`uv`](https://docs.astral.sh/uv/), Node 22 + pnpm 10.

```bash
git clone https://github.com/marunsct/AgentCanvas.git && cd AgentCanvas
make setup        # uv sync + pnpm install
make dev-fake     # API with scripted fake models on :8000
make dev-web      # web app on http://localhost:5173 (in another terminal)
```

Step-by-step version with prerequisites, a smoke test and troubleshooting:
[Run AgentCanvas on your computer](docs/user-guide/run-locally.md).

Open the web app and click **Start the guided build** for a four-step tour that runs a workflow in its first step,
or pick a template, press **▶ Run**, approve the tool call and watch the nodes light up.

Use real models with `make dev-api`, then choose the model and enter its key under **Model** in the web app (or export
provider keys such as `OPENAI_API_KEY` before starting it).

## Deploy

Container images, a production compose file (`infra/compose.prod.yml`, two API replicas behind nginx) and a Helm
chart (`infra/helm/agentcanvas`) are in `infra/`; [Deploy and operate](docs/user-guide/deploy.md) walks through both,
and the [Operations reference](docs/user-guide/operations.md) has the metrics and runbooks.

## Develop

```bash
make test         # backend + frontend tests
make lint         # ruff, pyright, tsc
make e2e          # Playwright end-to-end (starts both servers)
make check        # lint, types, schema drift, tests, build
make ci           # local CI: check + strict docs + audit + Helm (make ci-full: everything incl. Postgres, exports, e2e; make hooks: run lint before push)
make docs         # documentation site on http://localhost:8001
```

The repository map, conventions and CI are in the [handover](docs/developer/handover.md); the
[developer documentation](docs/developer/README.md) maps the rest.

## Documentation

| Documentation | For | Start with |
|---|---|---|
| [User guide](docs/user-guide/index.md) | People who build workflows, and whoever runs AgentCanvas for a team | [Run AgentCanvas on your computer](docs/user-guide/run-locally.md), then [Getting started](docs/user-guide/getting-started.md); operators: [Deploy and operate](docs/user-guide/deploy.md) |
| [Developer documentation](docs/developer/README.md) | People who change AgentCanvas | [Handover](docs/developer/handover.md) (setup, conventions), [status and roadmap](docs/developer/hardening.md), [build guide](docs/developer/build-guide/README.md), [spec](docs/developer/spec/README.md), [ADRs](docs/developer/adr/README.md) |
| [Changelog](CHANGELOG.md) | Everyone | Code at **v0.32.3** plus the unreleased changes at the top; no release has been tagged yet (tags are the owner's call) |

## Community

- **Questions, ideas and things you built:** [Discussions](https://github.com/marunsct/AgentCanvas/discussions).
- **Bugs and feature requests:** [issues](https://github.com/marunsct/AgentCanvas/issues/new/choose).
- **Contributing:** read [CONTRIBUTING](.github/CONTRIBUTING.md); issues labelled
  [good first issue](https://github.com/marunsct/AgentCanvas/labels/good%20first%20issue) are a place to start.
- **Security issues:** report them privately, as [SECURITY](.github/SECURITY.md) says.

If AgentCanvas is useful to you, a ⭐ helps other developers find it.

## License

AgentCanvas is source-available under the [Business Source License 1.1](LICENSE):

- **Free for everyone** to develop, test, evaluate and learn.
- **Free in production** for individuals working for themselves, and for non-profit or educational non-commercial work, as long as you do not offer AgentCanvas itself as a hosted service.
- **Every company**, whatever its size, needs a commercial license for production use.
- **Your workflows, prompts and data are yours.**
- **Each version** becomes Apache-2.0 four years after its release.

[Licensing](docs/user-guide/licensing.md) explains it in plain words; the LICENSE file governs.
Evaluating a commercial licence? See [Editions and support](docs/user-guide/editions.md),
[Evaluate AgentCanvas](docs/user-guide/evaluate.md) and [How AgentCanvas compares](docs/user-guide/compare.md).
