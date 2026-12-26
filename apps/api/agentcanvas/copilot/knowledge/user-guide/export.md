# Export and deploy in your own environment

**Export** turns a workflow into a project you deploy wherever you run software: your computer, a Linux server,
Kubernetes, Google Cloud Run, AWS or Azure. You choose where; the download holds everything for that place, and
step-by-step guides written for this workflow, with its keys, settings and outside services already named.

AgentCanvas never needs access to your environment or your cloud account: every step runs on your machine with your
own tools.

## Export

In the editor open **Publish** › **Export** › **⬇ Export to run in your own environment…**:

1. Pick the **version** (or the current draft).
2. Pick **where it will run**. The panel lists what you will need before you download: the tools to install, the
   keys and settings to provide, the outside services it calls, whether it needs a database and why, and a
   starting size.
3. **⬇ Download.**

Or call `GET /v1/workflows/{id}/export.zip?target=<target>&version=<x.y.z>`, and
`GET /v1/workflows/{id}/export/plan?target=<target>` for the list of needs.

| Target | What you get | Database |
|---|---|---|
| `local`: your computer (Docker) | Docker Compose with the service and Postgres | included |
| `server`: Linux server or VM | Docker Compose with Postgres and Caddy (automatic HTTPS for your domain) | included, or your own |
| `kubernetes` | A Helm chart: Deployment, Service, optional Ingress, autoscaling | your managed Postgres |
| `cloudrun`: Google Cloud Run | A script: Cloud Build, Secret Manager, Cloud Run | Cloud SQL for PostgreSQL |
| `aws`: ECS Fargate | A task definition and a script: ECR, Secrets Manager, ECS | Amazon RDS for PostgreSQL |
| `azure`: Container Apps | A script: Azure Container Registry build, Container Apps with secrets | Azure Database for PostgreSQL |

A database is needed when the workflow pauses for people (approvals, questions), keeps memories, or continues chats
across messages. Without one, the service keeps conversations in a SQLite file on one machine.

Every framework gets these targets. A workflow on another framework (OpenAI Agents SDK, CrewAI, Google ADK, Pydantic
AI, Agno, Microsoft Agent Framework, Strands, LlamaIndex or Mastra) exports as a project of that framework: the
generated flow, a command-line runner and offline tests, and with them the same service, deploy files, guides,
`make doctor` and `make smoke` as a LangGraph export. **Framework** in the export dialog can also write the same
workflow for another installed framework; see [Export for any framework](frameworks.md#what-each-framework-can-do).

How the service differs by framework:

| Framework | The service | Where a paused run waits |
|---|---|---|
| LangGraph | `src/<name>/app.py` (FastAPI) | Postgres (`DATABASE_URL`), else a SQLite file |
| OpenAI Agents SDK, CrewAI, Google ADK, Pydantic AI, Agno, Microsoft Agent Framework, Strands, LlamaIndex | `src/<name>/app.py` (FastAPI) | Postgres (`DATABASE_URL`), else files in `RUNS_DIR` |
| Mastra | `src/server.ts` on Node.js 22.18 or later, no extra packages | files in `RUNS_DIR`, so the deploy files run one copy of the service |

A flow of another framework starts afresh on each run: a thread is one run and its pauses, and a new run on a thread
that waits for an answer is refused until `/resume` answers it. Its `DEMO_MODE` scripts one reply per model block
(a value the step's schema accepts when the step has a typed answer; a pass when a CrewAI task's guardrail asks), and `make doctor ARGS=--live` calls each model
block's OpenAI-compatible address. A Mastra export keeps its doctor, smoke and settings in `kit/`.

## Take one AI agent to Claude Managed Agents

An AI agent can also be exported as files for Anthropic's Claude Managed Agents: in the block's settings, choose
**Designed for → Claude Managed Agents**, then **Export for Claude Managed Agents (ant apply)**. The download holds
`agents/<agent>/agent.md` (model, tools, MCP servers, skills and the instructions), `environment.yaml`, a vault file
when an MCP server needs a credential, the workspace's skills, a session runner (`run.py`) for the custom tools,
tests, and a README. `make doctor` checks the `ant` CLI and its version, a way to sign in, the files, the settings the
tools read and the hosts they call; `make plan` and `make apply` run `ant apply`. Details and what does not carry
over: [Design an agent in any agent framework](frameworks.md#take-an-agent-to-claude-managed-agents).

## Push to GitHub

Instead of downloading, the export can go straight into a GitHub repository (or, through the API, any of the
[Git hosts](#git-hosts) below). In **Export**, open **Push to GitHub…**, enter the repository (`owner/name`), a
branch and, if you like, a folder, and press **Push**. The same
files the download would hold are committed in one commit. A branch that does not exist yet starts from the
repository's default branch, so you can open a pull request from it; pushing again to the same branch adds a new
commit on top.

It needs a project secret named `GITHUB_TOKEN` (Settings › Secrets) holding a GitHub token that can write to the
repository: a fine-grained personal access token with **Contents: Read and write** on that repository is enough.
The token never leaves the server. Through the API: `POST /v1/workflows/{id}/github` with
`{"repo": "acme/agents", "branch": "agentcanvas/support", "folder": "agents/support"}` (and optionally `version`,
`target`, `message`, `token_secret` to use another secret, and `provider` and `host` for another Git host).

## Git round trip: a pull request for every change

**Connect to Git…** (under **Push to GitHub…** in the Export box) ties the workflow to a branch of a repository on
GitHub, GitLab, Bitbucket or Azure DevOps (see [Git hosts](#git-hosts)), so a change goes out as a pull request and
a merged one comes back in:

1. Pick the **Git host** (and, for a self-managed server, its address), then enter the repository, a branch that is
   **not** the repository's default branch (for example `agentcanvas/support`), an optional folder, and when to open
   pull requests: on every **publish** (the default), on every saved **version**, or **off** (on demand with **Open
   pull request**). On GitHub it uses the same project secret as Push to GitHub, `GITHUB_TOKEN`; the token also needs
   **Pull requests: read and write**, and **Workflows: read and write** for the CI file below. Each other host has its
   own secret and scopes, and on GitHub the server's GitHub App can sign in instead of a token.
2. **Open pull request** (or a publish) commits the export of that version, or of the draft, to the branch and opens
   a pull request into the default branch, or updates the open one. The commit holds the export, `workflow.ir.json`
   (the workflow itself) and the host's CI file (see the status check below).
3. **The description is the diff.** It lists what changed in the workflow compared with what the default branch holds:
   steps, resources, connections, state fields and settings, a table of field changes for each changed step, and the
   changes that would break callers. It is the same comparison the Versions tab draws on the canvas.
4. **The status check.** The CI file runs the export's own tests (`uv sync`, `uv run pytest -q`, or `npm test` for a
   TypeScript export: offline, no API keys) on the pull request. Require it before merging to block a change that
   breaks them. Each host has its own file:

   | Host | CI file | What to do once |
   | --- | --- | --- |
   | GitHub | `.github/workflows/agentcanvas-<workflow>.yml`, the check `export tests` | require the check in branch protection |
   | GitLab | `.gitlab/agentcanvas/<workflow>.yml`, included by `.gitlab-ci.yml` | none, unless you have your own `.gitlab-ci.yml` (below) |
   | Bitbucket | `bitbucket-pipelines.yml`, one pull request pipeline per connected branch | none, unless you have your own `bitbucket-pipelines.yml` (below) |
   | Azure DevOps | `.azure-pipelines/agentcanvas-<workflow>.yml` | create a pipeline from the file, and add it to the default branch's build validation policy |

   GitLab and Bitbucket read one pipeline file at the repository's root. A push writes it only when the repository has
   none or AgentCanvas wrote it; your own is never replaced. Then the pull request says what to add: on GitLab one
   `include` line for `.gitlab/agentcanvas/*.yml`, on Bitbucket the branch's pipeline. To also check, plan and release
   the project itself from CI, see [CI recipes](ci.md).
5. **Import from branch** reads `workflow.ir.json` from the branch into the draft, for example after the pull
   request was changed on GitHub or merged.

Neither direction overwrites what the other side changed since the last sync. A push is refused (409) when the branch
holds changes AgentCanvas does not have; an import is refused when the draft **and** the branch both changed (the
message says what the import would change). Save a version to keep the draft, then choose **overwrite**. An import
changes only the draft: it is an ordinary edit, so **Undo** and the version history keep what was there.

Files the export no longer has are removed from the folder; files elsewhere in the repository are never touched.
If publishing cannot reach the Git host, the publish still succeeds and the Git panel shows the error. Through the
API: `PUT /v1/workflows/{id}/git` (connect, with `provider`, `host` and `auth` for other hosts and the GitHub App),
`POST …/git/push` with `{"version": "1.2.0"}` (or none for the draft), `POST …/git/pull`, `GET` and `DELETE …/git`;
`GET /v1/git/hosts` lists the hosts and whether the GitHub App is offered.

### Git hosts

| Host | Repository | Project secret | What the token needs |
| --- | --- | --- | --- |
| GitHub, GitHub Enterprise Server | `owner/name` | `GITHUB_TOKEN` | Contents and Pull requests: read and write; Workflows: read and write (the CI file) |
| GitLab.com, GitLab self-managed | `group/project` (subgroups too) | `GITLAB_TOKEN` | a personal, project or group access token with the `api` scope and at least the Developer role |
| Bitbucket Cloud | `workspace/repository` | `BITBUCKET_TOKEN` | a repository, project or workspace access token with Repositories: write and Pull requests: write |
| Azure DevOps, Azure DevOps Server | `organisation/project/repository` | `AZURE_DEVOPS_TOKEN` | a personal access token with Code: Read & write |

- **Self-managed servers.** Enter the server's address, such as `https://gitlab.example.com` or
  `https://ado.example.com/tfs` (for Azure DevOps Server the repository is then `collection/project/repository`).
  Only `https` is accepted, as the token goes with every call. A server on the company's network is fine, but never a
  link-local or cloud metadata address; in the hosted edition the server must have a public address. Bitbucket Data
  Center is not supported: it has another API.
- **Bitbucket with an account.** A secret of the form `email:api-token` (an Atlassian API token) or
  `user:app-password` is sent as basic authentication instead of a bearer token.
- **Azure DevOps with Microsoft Entra.** A secret that is an Entra access token (a JWT) is sent as a bearer token.
- On GitLab a pull request is a merge request. Azure DevOps takes at most 4000 characters in a pull request's
  description, so a long diff is cut there.
- Each push is one commit, and a push that would change nothing makes no commit. If someone pushed to the branch
  between AgentCanvas reading it and committing, the host refuses the push: push again.

#### A GitHub App instead of a token

The server's operator can register a GitHub App (on github.com or on their GitHub Enterprise Server), give it
**Contents**, **Pull requests** and **Workflows** read and write, install it on the repositories AgentCanvas may write
to, and set `AGENTCANVAS_GITHUB_APP_ID` and `AGENTCANVAS_GITHUB_APP_PRIVATE_KEY` (and `AGENTCANVAS_GITHUB_APP_HOST`
for Enterprise Server; see [server settings](server-settings.md)). **Sign in with: this server's GitHub App** then
needs no secret: for each push or import the server asks GitHub for a token that reaches that one repository and
lasts an hour. The App is offered only for links on the host it is registered on. Every organisation on the server
can use the App's installations, so `AGENTCANVAS_GITHUB_APP_ORGS` can list the organisations that may, and the hosted
edition does not offer it.

## Export a whole workflow to another framework (preview)

In the Export box, **Framework** also offers **LangGraph (through Agent Spec)**, **WayFlow** and **OpenAI Agents
SDK**, marked *preview*. These write the workflow as an [Open Agent Spec](https://oracle.github.io/agent-spec) flow
and let that framework's own Agent Spec loader run it, so you get a project for that framework instead of the
AgentCanvas service.

Before you download, the box lists what does not carry over:

- **Before it runs there**: things the other framework cannot do with this workflow. Typical ones are routers
  whose rules are more than `state.x == "value"`, steps that run side by side, and steps that only AgentCanvas
  runs (memory, loops over a list, connectors). A step of the last kind is left for you as a function in
  `steps.py`; "Set values" steps are written for you. OpenAI Agents SDK flows take only AI steps, agents and
  simple paths.
- **What works differently**: for example an agent's tools are not carried over, approvals become plain
  questions, and runs, history and traces stay in the other framework.

The download holds `flow.json`, a runner (`main.py`, `flowkit.py`), `steps.py`, pinned packages, a README,
`GAPS.md` with the same list, and tests that run the flow against a fake model server (`uv run pytest`, no key
needed).

Not offered: AutoGen and Microsoft Agent Framework (their Agent Spec loaders take single agents, not flows) and
CrewAI (no Agent Spec loader). To take a single AI agent to any of nine frameworks, use **Export as … project** in
the agent's settings instead (see [Choosing a framework](frameworks.md#design-an-agent-in-any-agent-framework)).

## What is in the download

| Path | What it is |
|---|---|
| `docs/1-PREREQUISITES.md` … `4-VERIFY-AND-OPERATE.md` | The four guides: what you need, setup, deploy, then check, scale, upgrade, roll back, back up and rotate keys |
| `Makefile` | `make doctor`, `setup`, `test`, `gate`, `run`, `deploy`, `smoke`, `logs` |
| `.env.example` | Every setting, each with where to get it |
| `src/<name>/app.py` (Mastra: `src/server.ts`) | The service (below) |
| `deploy/<target>/` | Deploy files for the target you chose, and only those |
| `Dockerfile` | Port 8000, a non-root user, a health check, pinned base images |
| `tests/` | The saved test cases (with scripted model replies) and the service's own tests, all offline |
| `workflow.ir.json` | The exported workflow; import it into AgentCanvas to see which version is deployed |
| `src/<name>/graph.py`, `src/agentcanvas/` | The generated LangGraph code and the node library it uses |
| `src/flows/<id>/…`, `src/scripts/…` and other workspace folders | Your workspace code that this workflow uses (below) |
| `tests/test_workspace_code.py` | Checks that every code path the workflow names (`flows.<id>.scripts.x:run` …) imports inside the export |
| `contracts.json`, `parts/<agent>/` | A mixed flow's parts: each agent's framework, where it runs and its typed contract; agents whose framework clashes with LangGraph get their own folder and environment ([Mixed flows](frameworks.md#mixed-flows-parts-and-contracts)) |

**File and image fields** travel in a LangGraph export. The service takes a file as `{"kind": "file", "name": "…",
"media_type": "…", "data": "<base64>"}` (up to 2 MB, kept in the checkpoint) or `"url": "https://…"` (fetched when a model
needs it), and Ask AI and AI Agent steps show it to their model as on the canvas. `pypdf` and `python-docx` are added to
`pyproject.toml` for PDFs and Word documents; the README has an example. Exports to other frameworks cannot do this:
their `GAPS.md` lists the file fields as carried but never shown to a model.

### Your workspace code in the export

The export carries exactly the [Workspace](workspace.md) code the workflow uses, not the whole workspace:

- the files its steps, tools and custom blocks name, from the workflow's own folder or the shared folders;
- every workspace module those files import, found by following their `import` lines;
- data files in the workflow's own folder (prompts, JSON, CSV …);
- the Python packages listed in `requirements.txt` at the workspace root or in the workflow's folder, added to the
  export's `pyproject.toml` (one line per package, like `rapidfuzz>=3`; options and URLs are skipped);
- a JavaScript code step's `.mjs` file and the `.mjs` files it imports by relative path. A LangGraph export runs each
  call with Node.js 22 or later (`NODE`, else `node` on the PATH), without the sandbox's limits (its `GAPS.md` says
  so); a Mastra export imports the file itself; the other frameworks refuse JavaScript steps.

Other workflows' code is left out. If the workflow names code that is not in the workspace (a deleted file, say),
the export stops and names it, so a broken download never leaves AgentCanvas. `make test` runs
`tests/test_workspace_code.py` with the other tests.

## Deploy, step by step

```bash
make doctor      # checks tools, settings, database, outside services and the port; says which guide section fixes each problem
make setup       # creates .env with a fresh API key; fill in the empty values
make test        # the graph builds and the saved test cases pass
make deploy      # runs deploy/<target>/deploy.sh: read it first, every line is a plain command
make smoke URL=https://…   # calls the deployed service once and prints the answer
```

`make doctor ARGS=--live` also makes one tiny call to each AI model with your keys. To try the service before you
have model keys, set `DEMO_MODE=true` in `.env`: the models answer with canned replies.

The service checks its settings when it starts and stops with a plain message naming what is missing, instead of
failing on the first request.

## The service's API

The service answers the same API as an AgentCanvas [deployment](publish.md), so a client moves to it by changing
only the base URL and the key:

| Call | Does |
|---|---|
| `POST /v1/deployments/<name>/runs/wait` | Runs the workflow; returns the answer, or the questions it is waiting on |
| `POST /v1/deployments/<name>/runs/stream` | The same run as Server-Sent Events |
| `POST /v1/deployments/<name>/threads/<id>/resume` | Answers an approval or a question: `{"value": ..., "interrupt_id": ...}`. The id may be left out while one pause waits; with several waiting (steps on parallel branches) the call is refused with `409` |
| `POST /v1/deployments/<name>/runs/<id>/feedback` | A thumbs up or down (logged, and written to `FEEDBACK_FILE` if set) |
| `GET /healthz`, `GET /docs` | Health and the interactive API page (a Mastra service has no `/docs`) |

Every call except `/healthz` and `/docs` needs `Authorization: Bearer <key>`, one of the comma-separated
`API_KEYS`. `<name>` can be anything. The MCP and A2A addresses of an AgentCanvas deployment
([Connect to other agents and tools](agents-and-connectors.md)) are not part of the exported service.

## Keys and secrets

Secret values never leave AgentCanvas: the export names every secret the workflow uses, and you copy the values from
**Settings › Secrets** into `.env`. The deploy scripts put them in the platform's secret store (Secret Manager,
Secrets Manager, Container Apps secrets, or a Kubernetes secret).

An **External safety check** block in an exported app reads its service from `AGENTCANVAS_GUARD_<NAME>`, the
connection's name in capitals with `_` for anything else (`Presidio` → `AGENTCANVAS_GUARD_PRESIDIO`): JSON such as
`{"provider": "presidio", "config": {"endpoint": "https://presidio.example.com"}, "secret": {"token": "…"}}`.
Without it the block fails, and the run stops unless the block lets text through when its service cannot answer.
Your organisation's guards (Settings › Safety) are checked by the AgentCanvas server: an exported app does not have
them, so put safety blocks in the workflow for what it must check wherever it runs.

### Business apps in an export

An exported project has no AgentCanvas server, so its [business app blocks](agents-and-connectors.md#business-apps-on-the-canvas)
become plain web API tools: each action a **Business app** block offers becomes a tool that calls the app's address,
and a **Do something in an app** step becomes a step that calls one such tool. Writes still ask a person first, as on
the canvas. Each app takes one secret, `CONNECTOR_<APP>_AUTHORIZATION` (for example
`CONNECTOR_GITHUB_AUTHORIZATION`), holding the whole sign-in header value, such as `Bearer <token>`; `.env.example`
lists it. Your organisation's settings for the app (a subdomain, for example) are filled into the addresses.
Your organisation's [own connectors](agents-and-connectors.md#your-own-connector-from-an-openapi-document) travel the
same way: the export holds the requests as they are now, and `GAPS.md` says that a connector imported again later needs
a new export. One that is switched off or removed is left out, with the reason.

What does not travel is listed in `GAPS.md`: the export never renews a token and always acts as the account whose
token you give (never as the person who started the run), reads only the first page of a list, returns the app's whole
answer, and cannot send actions that AgentCanvas builds or signs with its own code (those are left out). This works for
LangGraph workflows and for single agents exported to any agent framework or to Claude Managed Agents; a workflow
set to another flow framework says that its business app blocks run on LangGraph.

## Release gate

`make gate` runs the saved test cases and the service's API tests, and fails unless every one passes; run it before
`make deploy` (or in your CI). Evaluations that need an AI judge stay in AgentCanvas's Evaluation Studio.
