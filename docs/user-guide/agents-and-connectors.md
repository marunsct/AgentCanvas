# Connect to other agents and tools

Four ways AgentCanvas works with the tools you already use:

- **Agents from other frameworks as steps.** An agent built with the OpenAI Agents SDK, CrewAI, Google ADK and six
  more, or one running elsewhere (A2A or MCP), becomes one step of your workflow. Flows move in and out as
  [Open Agent Spec](https://oracle.github.io/agent-spec/) files.
- **Your workflows as tools for other agents.** Every published workflow is also an MCP server and an A2A agent,
  so Claude Desktop, Cursor, ChatGPT and other agent frameworks can call it.
- **One-click app connectors.** A gallery of ready-made MCP servers (GitHub, Slack, Notion, Postgres, a web
  browser, search and more) that your agents can use as tools.
- **Traces in your observability tool.** Every run can be sent to Langfuse, Arize Phoenix, Datadog or any
  OpenTelemetry backend.

## Use agents from other frameworks

Three blocks in the **AI** group run an agent that was not built on the canvas. Each is one step: it gets an input,
returns an answer, and shows both in the trace. A badge on the block names the framework (or **A2A**, **MCP**).

| Block | Runs | You set |
|---|---|---|
| **Agent from another framework** | an agent from your [Workspace](workspace.md), inside this server | the framework and where the agent is, e.g. `tools.agents:support` |
| **Remote agent (A2A)** | an agent running elsewhere, over the Agent2Agent protocol | its Agent Card address (`…/.well-known/agent-card.json`) |
| **Remote agent (MCP)** | one tool of an MCP server, e.g. an agent published as a tool | plug an **App connector (MCP)** into `tools`, then the tool name |

All three have **What to send the agent** (insert data with `{{ state.<field> }}`; empty sends the latest chat
message), **Save the answer in** (`messages` adds the answer to the chat) and **Ask a person before it runs**,
which shows what will be sent on an approval card; a rejection skips the agent.

**Supported frameworks** and what the step calls:

| Framework | Package (exports install this version) | Point the block at |
|---|---|---|
| OpenAI Agents SDK | `openai-agents==0.24.0` | an `Agent` |
| CrewAI | `crewai==1.15.39` | a `Crew` (its task texts can use `{input}` and other field names), an `Agent` or a `Flow` |
| Google ADK | `google-adk==2.14.0` | an agent (`LlmAgent`, …) |
| Pydantic AI | `pydantic-ai-slim==2.66.0` | an `Agent` |
| Agno | `agno==3.1.12` | an `Agent` or `Team` |
| Strands Agents | `strands-agents==1.64.0` | an `Agent` |
| LlamaIndex Workflows | `llama-index-workflows==2.26.1` | a `Workflow` (it gets `input=` and the other fields) |
| Microsoft Agent Framework | `agent-framework-core==1.25.0` | an agent (`client.as_agent(...)`) |
| Claude Agent SDK | `claude-agent-sdk==0.2.179` | a `ClaudeAgentOptions` |
| Python function | none | `async def run(input, ctx)`: return text, or a dict to set several fields |

- The agent's own package (and its model provider's, such as `openai`) must be installed on the server, and an
  export lists the framework package in its requirements. Add provider packages in the workspace if the agent needs
  them.
- A function with no arguments that returns the agent works too: a fresh agent is built for every run, so runs
  never share an agent's memory.
- The agent's tools run inside its framework, so AgentCanvas cannot see or gate them one by one. Tick what they can
  do under **Side effects** (writes, messages, code, spending) so the blast-radius view and dry runs know, and use
  **Ask a person before it runs** where that matters.
- The agent's code runs inside the server itself, not in the sandbox. So a server that runs workspace code in a
  sandbox (a production server, or any server whose `AGENTCANVAS_SCRIPT_EXECUTION` is not `inprocess`) and the
  hosted edition refuse this block with E041 and leave its templates out of the gallery. There, design the agent on
  an **AI agent** block **Designed for** its framework, or call your code from a **Script** step. Only an operator
  who trusts every builder with the server's own keys turns it on (`AGENTCANVAS_ALLOW_UNISOLATED_SCRIPTS=true` with
  `inprocess`, see [deploy.md](deploy.md)).
- **Remote agents (A2A)**: A2A 1.0 and 0.3 over JSON-RPC, as the Agent Card says (for a bare endpoint, 0.3 is tried
  first). When the remote agent asks for more information (`input-required`), the run pauses and
  the question appears in the Inbox; the answer goes back to the same task. Addresses on private networks are
  refused unless you turn on **Allow private network**; a link-local or cloud metadata address (`169.254.169.254`)
  is refused even then, for remote agents, web API tools and app connectors alike. Put keys in **Headers** as secrets. What the remote agent
  said so far is kept in the database, so the answer can reach any server, after a restart too. (An exported project
  keeps it in its own process: if that restarts while a remote agent waits, the step stops with a message instead of
  sending the first message again; start the run again.)

### Open Agent Spec files

[Open Agent Spec](https://oracle.github.io/agent-spec/) is a framework-neutral file format for agents and flows.

- **Export**: in the editor, **Versions** → **Download as an Agent Spec file**. AI steps become `LlmNode`s, agents
  `AgentNode`s (remote agents as `A2AAgent`), questions `InputMessageNode`s, routers with rules like
  `state.category == "billing"` become `BranchingNode`s, and other steps become tools the other runtime provides.
  After downloading, a list says what Agent Spec cannot express, for example models it has no config for (they
  are written as OpenAI-compatible) or an agent's tools. Header values typed in directly are left out of the file;
  secret references (names, never values) stay.
- **Import**: on the home page, **Import an Agent Spec file** reads a flow, or a single agent, as a new workflow and
  lists what it approximated before you open it. Steps AgentCanvas cannot run become placeholders to replace.
- A file AgentCanvas exported carries the whole workflow, so importing it back gives exactly the same workflow,
  layout included. Importing a file never adds code to your project's workspace: a template's extra files (event
  handlers, custom blocks) come only from the gallery, not from a file someone shared.

## Call a workflow from other agents

[Publish](publish.md) the workflow, then open **Versions** → the deployment → **Use from other agents and front ends
(MCP, A2A, AG-UI)**. The panel shows the addresses and a ready-to-paste Claude Desktop setting. All use the
deployment's API key, the same one as the [deployment API](publish.md), with the same rate limits. The AG-UI address
is for CopilotKit-style front ends: see [Connect a CopilotKit-style front end](publish.md#connect-a-copilotkit-style-front-end-ag-ui).
A builder can also let people sign in to the MCP, A2A and AG-UI endpoints with the organisation's identity
provider instead ([Sign-in with OAuth](publish.md#sign-in-with-oauth)): then each person is their own end user,
with their own memories and conversations.

### As an MCP server

| | |
|---|---|
| Address | `https://<your AgentCanvas>/api/v1/deployments/<id>/mcp` |
| Transport | Streamable HTTP (every answer is one JSON message; no server-sent stream) |
| Protocol | MCP `2026-07-28` (no handshake: `server/discover`, the version in each request) and the earlier revisions back to `2024-11-05` for clients that open with `initialize` |
| Sign-in | `Authorization: Bearer <deployment key>`, or an OAuth access token when the deployment allows it (the MCP authorization spec: a `401` names the protected resource metadata, RFC 9728) |
| Tools | one tool named after the workflow, with the workflow's input fields; plus `answer` when the workflow can pause for a person and the client cannot show forms (see below) |

**Claude Desktop** connects to remote servers through [`mcp-remote`](https://www.npmjs.com/package/mcp-remote)
(needs Node.js). Add this to `claude_desktop_config.json` and restart Claude Desktop:

```json
{
  "mcpServers": {
    "my-workflow": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://<your AgentCanvas>/api/v1/deployments/<id>/mcp",
               "--header", "Authorization: Bearer <deployment key>"]
    }
  }
}
```

Clients that support remote MCP servers with headers (Cursor, VS Code, agent frameworks such as LangChain's MCP
adapter or the OpenAI Agents SDK) take the address and the header directly.

With [OAuth sign-in](publish.md#sign-in-with-oauth) on, clients that follow the MCP authorization spec
(Claude's custom connectors, ChatGPT, VS Code and others) need only the address: they find the identity provider
from the `401`, sign the person in and send their access token. The identity provider must let the client
register (Client ID Metadata Documents, dynamic client registration, or a client you register for it there). Nobody
pastes a key, and every person's runs, memories and conversations are their own. A client that can only send a
fixed header keeps using a key.

Each deployment also has an **MCP Server Card** at `https://<your AgentCanvas>/api/v1/deployments/<id>/mcp/server-card`
(no key needed): its name, version, address and the header it needs, for registries and clients that discover servers
before connecting. It never contains the key. Its name is the public host reversed and the workflow's tool name
(`com.example.agents/greeter`), so set `AGENTCANVAS_PUBLIC_URL` for a stable one.

When a run pauses for an approval or a question, who answers depends on the client:

- **Clients that show forms** (MCP `2026-07-28` clients declaring `elicitation`): the client shows the person a
  form (approve or reject with a comment, or the answer to the question, shaped by the question's answer schema)
  and sends the answer back by retrying the call, and the run goes on. The calling model never answers for the
  person, so it cannot approve its own tool calls; these clients get no `answer` tool. The form's answer is tied
  to the deployment key that started the call (or, for a person signed in with OAuth, to that person, so their
  token may be refreshed meanwhile), to that call and its arguments, and to 15 minutes; a pause is
  answered once. Declining an approval rejects it; closing the form leaves the run waiting (it can still be
  answered in the **Inbox**). Each answer that leads to another pause asks again.
- **Other clients**: the tool's answer says the run paused and gives a `thread_id`; the calling agent continues
  it with `answer` (`approve: true` or `false`, or `text` for a question). When several pauses wait at once
  (steps on parallel branches), the answer lists each with its `interrupt_id`, and each `answer` call names the
  one it answers; one without an id is refused while several wait.

To continue a conversation, pass the `thread_id` of the earlier run to the workflow's tool.

**Long runs.** Clients that support the MCP **Tasks** extension (they declare `io.modelcontextprotocol/tasks`;
`server/discover` lists it) get a task instead of waiting: when the run still works after 30 seconds, or waits
for a slot in the run queue, the tool call answers with a `taskId` (the run's id). The client then polls
`tasks/get` (every 3 seconds is asked for), which gives `working`, `completed` with the tool's result, or
`cancelled`; `tasks/cancel` stops the run on whichever server runs it. A task whose run pauses for a person shows
`input_required` with the form (for clients that show forms; the answer goes back with `tasks/update`), else it
completes with the paused result, like a call without tasks. Tasks are polled with the deployment key and only
the deployment's own runs are found, so a task id alone grants nothing; a person signed in with OAuth finds only
their own tasks. Any server answers.

Other clients wait up to 5 minutes for the run. A longer run answers `running` with its `run_id` and the address
of its result (`GET /v1/deployments/<id>/runs/<run_id>` with the deployment key, see
[Publish](publish.md#long-runs-start-now-read-the-result-later)).

### As an A2A agent

| | |
|---|---|
| Agent card | `https://<your AgentCanvas>/api/v1/deployments/<id>/a2a/.well-known/agent-card.json` (no key needed to read it) |
| Endpoint | `https://<your AgentCanvas>/api/v1/deployments/<id>/a2a` (JSON-RPC: A2A 1.0 with the header `A2A-Version: 1.0`, and A2A 0.3) |
| Sign-in | `Authorization: Bearer <deployment key>`, or an OAuth access token for the A2A endpoint when the deployment allows it |

- `message/send` runs the workflow. A **data** part gives the input fields; a **text** part goes to the workflow's
  text field (one named `message`, `question`, `query`, `input`, `text`, `request`, `prompt` or `ticket`, or its
  only text input). The answer is a task whose artifact holds the output.
- A pause becomes the `input-required` state. Send the answer to the same task (`taskId`): "yes" or "no" for an
  approval, or the answer to a question. When several pauses wait at once, the status message lists them with
  their ids; add a data part `{"interrupt_id": "..."}` to each reply to say which one it answers (a reply without
  one is refused while several wait).
- `contextId` continues a conversation; `tasks/get` reads a task again, with its output or what it waits for,
  from whichever server answers: the result is kept with the run, not only in the memory of the server that ran it.
- A2A 1.0 clients use `SendMessage` and `GetTask` (the same behaviour, in 1.0's form: `TASK_STATE_COMPLETED`,
  parts without `kind`); the agent card comes in 1.0's form when read with `A2A-Version: 1.0`, and lists both
  versions either way.
- `tasks/cancel` (`CancelTask` in 1.0) stops a working task, on whichever server runs it (another server stops it
  within a few seconds: the answer may still say `working`). A task that ended, or waits for an answer, cannot be
  cancelled.
- Not supported: streaming (`message/stream`, `SendStreamingMessage`) and push notifications.
- The agent card (and the MCP Server Card) may be cached for five minutes and carry an `ETag`: a republished
  deployment's new card reaches clients that cache it within that time.
- With [OAuth sign-in](publish.md#sign-in-with-oauth) on, the card's `securitySchemes` lists an OpenID
  Connect scheme (`openIdConnectUrl`: the issuer's discovery document) beside the key, with the scopes the
  deployment requires; either one will do. Its description names the audience the token must have (the A2A
  endpoint's address, or the deployment's audience), which is what Microsoft 365 Copilot and Agent 365 ask for when
  you connect an A2A agent under Entra ID. The issuer must publish an OpenID Connect discovery document for A2A
  clients; a person signed in this way finds only their own tasks and conversations.

Runs started over MCP or A2A are ordinary runs of the deployment: they appear under **Runs**, count towards online
evaluation and keep their conversations.

## App connectors

In the editor's block list, open **App connectors** (or search for an app). Drag one onto the canvas, or
double-click it: it becomes an **App connector (MCP)** block already set up for that app. Plug its `tools` output
into an agent, and use **Browse tools** to pick tools.

- **Keys.** Connectors that need a key name the secret they read, such as `GITHUB_MCP_AUTH`. Add it under
  **Settings › Secrets**. Where a server expects `Authorization: Bearer <token>`, store the whole value,
  including `Bearer `.
- **Local connectors** start a program (`npx` or `uvx`) that the agent talks to over its input and output. An
  admin must allow them first (*local MCP servers*). On a local install the program runs on the AgentCanvas server,
  which needs Node.js or uv. On a production or hosted server it runs in the sandbox instead, once the operator
  turns that on: see [Local connectors in the sandbox](#local-connectors-in-the-sandbox).
- **Sign-in only.** Many vendors' own servers (Linear, Atlassian, HubSpot, Asana, Intercom, Box, PayPal, monday.com,
  Canva, Webflow, Wix, Vercel) accept only an interactive sign-in (OAuth). Select the block and click **Connect** to
  sign in with your own account; see [Sign-in per person](#sign-in-per-person). HubSpot, Asana and Box do not let apps
  register themselves: an admin enters an OAuth app's client for them first (their tooltip says so).

Each entry was checked against npm, PyPI, the official MCP registry or the server itself when the gallery was built;
its tooltip says what it needs.

### Browse the MCP registry

The gallery is a short, checked list. For anything else, click **Browse the MCP registry** under the block list's
**App connectors**. It searches the public [MCP registry](https://registry.modelcontextprotocol.io), where anyone can
list a server, and shows the remote servers an App connector block can use (streamable HTTP, latest version).

- **Look before you add.** Each server shows who published it (the registry checks that the publisher owns that name,
  such as `com.paypal.mcp`), the address it points to, and *on the publisher's own domain* when the address belongs to
  them. A server that is also in the gallery says so: use the gallery's entry, which was checked.
- **Add** first asks the server how it signs in, sending no credentials. A server that needs a sign-in becomes a block
  with **Sign in with OAuth**, ready for **Connect** (or, when the server cannot register AgentCanvas itself, it says
  that an admin enters an OAuth app's client in **Settings › My app sign-ins** first). A server that wants a key gets a
  header that reads a secret, such as `PAYPAL_AUTHORIZATION`: add it in **Settings › Secrets**.
- **Nothing runs by itself.** Listing or adding a server starts nothing; the block is an ordinary App connector.
  **Browse tools** shows its tools, and publishing pins them ([Published tools are pinned](#published-tools-are-pinned)).
- **Approved connectors still apply.** When the organisation keeps a list of approved connectors (**Settings ›
  Policies**), each server says whether the list allows it, by its host. Where the list blocks, **Add** is off for the
  others; where it only warns, they can be added and show W099.
- **Who sees it.** An organisation admin chooses under **Settings › Organisation › General**, under *Limits and policies* (*MCP registry*): *open*
  lists every server, *approved* lists only those the approved connectors allow, *off* hides the browser. The
  operator's `AGENTCANVAS_MCP_REGISTRY` is the widest an organisation may choose, and `AGENTCANVAS_MCP_REGISTRY_URL`
  is the registry the server reads (a private copy with the same API works too; empty switches the browser off). The
  server fetches the registry, never your browser, and keeps each page for ten minutes. The hosted edition lists only
  servers on public addresses.

For business apps with actions and triggers (Slack, Gmail, HubSpot…), see [Business connectors](#business-connectors).

### Local connectors in the sandbox

When the server runs local connectors in the sandbox (`AGENTCANVAS_SANDBOX_MCP=true`, with the sandbox service or
Docker running workspace code; see [Deploy](deploy.md#local-app-connectors-in-the-sandbox)), the connector's program
never runs on the AgentCanvas server:

- It starts in a sandbox of its own, with the project's files (read-only with Docker) and only the environment
  variables you set on the block (their secrets included); never the server's keys or another project's files.
- It reaches only the hosts of the project's [egress list](workspace.md#sandbox) (`sandbox.json`), through the
  egress proxy; with no list it has no network at all. A browser connector needs the sites it should open on the
  list (`*.example.com` for a whole domain).
- It gets the memory and time limits of the `mcp` section of `sandbox.json` (1 GB, stopped after 5 idle minutes
  and after 30 minutes in any case, by default), one CPU and a bounded number of processes.
- **Keep the program** on the block says how long it lives: **run** (the default) starts a fresh one for each run
  and stops it when the run ends; **thread** keeps the same one for a conversation's runs, so a browser keeps its
  pages and sign-ins between messages, until it is idle or reaches its time limit. A conversation continued on
  another server, or after the program stopped, starts a fresh one.
- Browse tools starts the program once to list its tools, then stops it.

The hosted edition runs local connectors only this way, and only the gallery's connectors that run in the sandbox
(the block list says **also in the sandbox**): those the sandbox's browser image comes with, such as **Browser
(Playwright)**. A connector you set up by hand, or a gallery one whose command, flags or package version you
changed, is refused there (**E046**); arguments after the package (`--headless`, a viewport size) are yours to
change.

A browser lets an agent act on sites for someone: a page it reads can try to talk it into submitting a form or
buying something. To let it click, type or upload only with a person's say-so, add the browser's acting tools
(`browser_click`, `browser_type`, `browser_fill_form`, `browser_select_option`, `browser_press_key`,
`browser_file_upload`, `browser_evaluate`) to **Tools that need approval** on the agent; reading pages
(`browser_navigate`, `browser_snapshot`) needs no approval. The canvas warns (**W028**) about each of those tools an
agent can use without approval, wherever the browser runs.

### When an app's server asks a question

Some tools ask before they do their work ("Which seat?"). The run then pauses and the question arrives in the **Inbox**
(and in chat, e-mail approvals and the MCP and A2A clients of the published agent) as a form with the fields the server
asked for, naming the tool that asks. An answer that does not fit the form is asked for again; **Do not answer** tells
the server so, and the tool decides what to do then. When a server wants somebody to open an address, approving means
it may count on it. This works in agents, in the **Remote agent (MCP)** step and in agents designed for another
framework. It needs a server that asks the way MCP `2026-07-28` does.

### Published tools are pinned

An app's server can change after you reviewed its tools: a new tool appears, or a description is rewritten to steer
the agent (a "rug pull" or tool poisoning). A published agent does not pick such changes up on its own.

- **Browse tools** records, for every tool, a fingerprint of its whole description, its arguments and its
  annotations (such as *destructive*). Publishing keeps that list with the version, narrowed by **Only these tools**.
- Publishing refuses a connector whose tools were never browsed (**E045**; in the editor it is only a note, and
  draft runs work). Naming tools in **Only these tools** is not enough: browse them.
- A connector browsed before fingerprints were recorded gets them when you publish: AgentCanvas lists the server's
  tools again and fingerprints the ones you saw. If one of them now reads differently (description, *destructive*
  or *read-only*), publishing is refused until you browse the tools again. Tools you never saw are not added.
- Runs of a deployment, and runs started by a schedule or webhook, offer the agent only the tools in that list, and
  only while their fingerprint is unchanged. A tool the server added since is left out. A tool whose description,
  arguments or annotations changed is left out too; set **When a published tool changes** to **fail** on the block
  to stop the run instead.
- A server's list of tools is read again when a run starts or goes on and the list is older than 30 seconds. So a
  change reaches no run that starts later than that; if the server cannot be asked, the run stops with an error
  rather than going on with the old list. A run that is under way keeps the tools it started with.
- The run shows a warning naming what was left out. Runs you start in the editor are not pinned, so you see what
  the server offers now (the list is at most 30 seconds old).
- The editor shows the change on the block (**W045** in Problems) until you publish again, and the deployment list
  of the API carries it as `tool_drift`. Each change is written once to the audit log (`mcp_tool_drift`, with the
  run, the deployment and the tool names) and forwarded like other
  [security events](deploy.md#security-events-and-audit-forwarding).
- To accept a change, select the block, click **Browse tools**, review the tools, and publish again.

A version published before tools were pinned keeps working: tools browsed then are pinned by name only, and a block
that was never browsed offers the server's current tools, with a warning on every run (and a W045 note in the
editor). Publish again to pin them.

### Sign-in per person

A connector that has the **Sign in with OAuth** setting (the apps above that accept only a sign-in come with it) does not use
one shared key. Each person connects their own account, once:

1. Select the connector's block and click **Connect**. You go to the app's own sign-in page and come back; the block then
   shows *connected as you*. **Settings › You › My app sign-ins** lists your connections and lets you disconnect them.
2. Set **Acts as** on the block, which says whose connection a run uses:
   - **starter** (the default): the connection of the person who starts the run, or resumes it after an approval. A run
     nobody started (a schedule, a webhook, a deployment call or a share link) has no connection of its own and stops
     with a message saying so.
   - **service**: the organisation's service connection, which an admin connects with **Connect the service account** on
     the same block. Use it for schedules, webhooks and deployments, and when the app account should be shared on purpose.
     A draft run that a builder starts in the editor does not use it (that would lend the admin's account to every
     builder): publish the workflow, to a test environment if you like, and run it there. Organisation admins' own runs,
     and a deployment's or a trigger's runs resumed from the inbox, do use it; an admin of one project only
     ([project members](accounts.md#projects-and-their-members)) is a builder here.
3. **Browse tools** uses your own connection (or the service one, when the block is set to it and you are an
   organisation admin).

Behind the scenes AgentCanvas follows the MCP authorization standard against whatever server the block points at: it finds
the server's sign-in settings itself, uses the server's client-metadata-document support or registers itself with the
server, and signs in with PKCE. It registers again by itself when the server no longer knows it. Tokens are stored encrypted with the organisation's key and renewed as needed; if the app
revokes access, the connection shows *expired* and runs say to connect it again. A provider that supports neither client
metadata documents nor dynamic registration (GitHub and Slack style) needs an app made at the provider: an admin registers the
redirect address shown under **Settings › My app sign-ins › Sign-in credentials** there, then enters the client id and secret with
the connector's server address. The secret is stored encrypted and never shown again, and entered credentials are used before
the other two ways, for that server only: another connector whose server names the same sign-in server cannot use them
(it would receive tokens made with your app). To use them for another server too, enter the same client id with that
server's address; the secret is kept. **Connect** says which sign-in server it sends you to when that is not the app's
own host, so you can check you trust the connector's server before signing in. The operator sets `AGENTCANVAS_PUBLIC_URL`
([Deploy](deploy.md)). A workflow exported as code cannot sign in: connectors with this setting need the AgentCanvas server.

## Business connectors

Besides MCP servers, AgentCanvas ships its own connectors for common business apps:

| App | Actions | Triggers |
|---|---|---|
| [Gmail](connectors/gmail.md) | send, answer, draft, search, read and label e-mail | new e-mail |
| [Google Sheets](connectors/google_sheets.md) | read a range or rows, add a row, update cells | new row |
| [Google Drive](connectors/google_drive.md) | search, read Docs and text files as text, upload | new file in a folder |
| [Jira Cloud](connectors/jira.md) | create, update, search (JQL), comment on and move issues | new issue |
| [HubSpot](connectors/hubspot.md) | find, create and update contacts and deals, link them, add notes | new contact, new deal |
| [Slack](connectors/slack.md) | post and read messages, react, list channels, find a person | new message |
| [GitHub](connectors/github.md) | open, find, change and comment on issues; open, read and merge pull requests | new issue |
| [Airtable](connectors/airtable.md) | find, read, add, change and delete records | |
| [Outlook mail](connectors/outlook.md) | send, search, read and reply to e-mail, mark it read | new e-mail |
| [Excel](connectors/excel.md) | read worksheets, ranges and tables, add table rows, update ranges | |
| [Microsoft Teams](connectors/microsoft_teams.md) | post and reply in channels, read a channel, list teams and channels | |
| [SharePoint and OneDrive](connectors/sharepoint.md) | find sites, libraries and files, upload, make folders; a knowledge source | |
| [Salesforce](connectors/salesforce.md) | query (SOQL), read, create and update records, list an object's fields | new record |
| [ServiceNow](connectors/servicenow.md) | find, read, open and update incidents, comment, add work notes, search articles | new incident |
| [Zendesk](connectors/zendesk.md) | search, read, create and update tickets, reply or add notes | new ticket |
| [Notion](connectors/notion.md) | search, read pages and their content, query databases, create pages and items, add text | |
| [Confluence](connectors/confluence.md) | search (CQL), read, create and update pages, comment; a knowledge source | new page |
| [Linear](connectors/linear.md) | create, search, read and update issues, comment, list teams and states | new issue |
| [Asana](connectors/asana.md) | create, list, read, update and complete tasks, comment, list projects | new task |
| [Stripe](connectors/stripe.md) | find, read, create and update customers, list payments and invoices | new customer, successful payment |
| [Google Calendar](connectors/google_calendar.md) | list, create, update, move and delete events, find busy times | new event |
| [Twilio](connectors/twilio.md) | send SMS and WhatsApp messages, list and read messages | |

Each one is a description of the app's API that AgentCanvas reads: it knows how to sign in, which hosts it may call,
and what each action sends. Each app's page says how to make the OAuth app at the provider, which scopes it asks for
and the redirect address to register ([all of them](connectors/index.md)).

**An admin sets each one up once**, in **Settings › Connectors** (or through the API: `PUT /v1/org/connectors/{id}`;
`GET /v1/connectors` lists them). Open the app there and:

1. Switch it on. Nobody in the organisation can use it before that.
2. Fill in its settings, if it has any (a subdomain, for example). A setting must match the form the app expects,
   because it can be part of an address.
3. For an app that signs in with OAuth (all but Airtable, Stripe and Twilio), make an OAuth app at the provider,
   register the redirect address shown on the page, and enter its client id and client secret. The secret is stored
   encrypted and never shown again. These credentials are used for this app only: another app at the same sign-in server needs them
   entered for it too.

**People then connect their own account** on the same page: **Connect** signs in at the app (OAuth), or you paste an
API key. **Test** checks the connection with a harmless read, and the page says when a connection has expired and
needs **Reconnect**. An admin can also connect the organisation's **service** account, which schedules, webhooks
and deployments use. Through the API: `POST /v1/connectors/{id}/authorize` (it comes back through the same callback
as [Sign-in per person](#sign-in-per-person)), `PUT /v1/connectors/{id}/credentials`, and
`POST /v1/connectors/{id}/test`. `POST /v1/connectors/{id}/actions/{action}/try` shows the request an action would
send (your token left out), and sends it only with `"send": true`. Sending a write action really does it.

### Several connections to one app

An organisation can have more than one service connection to an app: `support@` and `sales@` in Gmail, a Salesforce
sandbox and production. An admin manages them in **Settings › Connectors**, under the app:

- **Add another connection** asks for a name, the projects that may use it (every project, or only some) and the
  environment it is for (every environment, or only one). Then sign in at the app, or paste its key.
- The first connection is called *Default*. **Make default** chooses another one. The default is what a step, an
  agent's app or a trigger gets when it names no connection.
- **Change** renames a connection or changes its projects and environment. A connection that something chooses by
  name cannot be renamed, since a published version cannot be edited.
- **Reconnect** (or **New key**) renews that very connection. Its name, projects and environment stay.
- Each connection lists the drafts, published versions and app triggers that use it. **Remove** shows that list
  again before you confirm.

In a **Business app** or **Do something in an app** block that acts as *service*, **Which connection** chooses one by
name. An [app trigger](publish.md#triggers) has the same choice. Only the connections the project may use are
offered, and nothing is asked while there is one.

Which connection a run gets:

1. The block's name, or the default when it has none. When the project may use only one connection, that is the one.
2. Two connections can share a name when they are for different environments. A run in `prod` gets the one for
   `prod`, else the one for every environment. So *Salesforce* can be the sandbox in `staging` and the live
   organisation in `prod`, with nothing to change in the workflow.

A workflow that names a connection its project may not use, or one that is not for the environment, cannot be
published there. If an admin takes the connection away later, the next run of the published version or trigger is
refused before it does anything, with the reason. A test run in the editor has no environment, so it cannot use a
connection that is only for one.

Through the API: `PUT /v1/connectors/{id}/credentials` and `POST /v1/connectors/{id}/authorize` take `name`,
`project_ids` and `environment` (or `connection_id` to renew one) with `"service": true`;
`/v1/org/connectors/{id}/connections` lists, changes and removes them. Adding, changing and removing one is in the
audit log. A person still has one connection to each app. A knowledge base's source reads with the default
connection its project may use.

### Business apps on the canvas

Two blocks in the palette's **Apps** group use them. Both are filled in with lists, not JSON.

- **Business app** plugs an app into an agent's tools input. Pick the app and tick the actions the agent may take;
  each one becomes a tool named `<block>_<action>` (for example `github_create_issue`). By default the agent **asks a
  person before any action that changes something** in the app (posting, creating, deleting); reading goes ahead.
  *Ask a person before* changes that: *every action*, or *never* (the editor then warns, W060). With nothing ticked the
  agent may take every action, except those marked *only when ticked*: actions that change something and were added to
  the app later, so that an upgrade never gives an agent a new power.
- **Do something in an app** is a step: pick the app and the action, then fill in each field. A field can insert
  data with `{{ state.<field> }}`; a number, a yes/no or a list can be written as JSON (`42`, `true`, `["a", "b"]`).
  The app's answer is saved in the data field you choose. Tick *Ask a person before it runs* to see an approval card
  with what will be sent first. A step whose action changes something is a [step that acts](actions.md): test runs
  only preview it (`status: "preview"`, *Would post a message in Slack*), a retried run does not repeat it, it counts
  towards the run's limit of actions, **Stop all runs** stops it, and each one is in the audit log.

A field that takes the id of something inside the app (a channel, a folder, a spreadsheet, a project, a board) has
**Choose…** under it: a list the app itself gives, read with the account the step will use, to search and, for
folders, to open. Typing the id, pasting the thing's web address (its id is taken out) and inserting data from an
earlier step stay possible. When the app is not switched on or connected yet, the list says so and where to do it.

Whose account they use is *Acts as*:

- **auto** (new blocks): the organisation's service account in runs nobody starts (a schedule, a webhook, an app
  trigger) and in a published version's runs, also after somebody approves in them; your own account when you try
  the draft. An admin's draft uses the service account when it is connected, so they try it as it will run.
- **starter**: always the person who started the run. A schedule, a trigger or a deployment has no such person, so
  these runs fail. A block with nothing chosen (one made before *auto* existed) works this way.
- **service**: always the organisation's service account, which a builder's own draft run may not use.

The editor says when an app is not switched on, when the service account is not connected (W062), when an *auto* or
*service* block names a [connection](#several-connections-to-one-app) this project may not use (W063 in the draft, E063
when you publish), or when a Business app block
is plugged into nothing (W061). The block's panel shows whether you are connected, with **Connect** and **Test**.
The template *GitHub issues digest to Slack* shows both blocks.

What AgentCanvas does to keep connectors safe:

- A connector reaches only the hosts its description lists. A value you give, a page link the app returns or a setting
  cannot send a request anywhere else, and redirects are not followed. On the hosted edition only public addresses are
  reached; on other servers never a cloud metadata address.
- Values that go into an address are encoded, so a name such as `../admin` stays one name.
- Tokens and keys are stored encrypted with the organisation's key. An expired OAuth token is renewed, once, when the
  app refuses it; if renewal is refused, or the app refuses a key, the connection shows *expired* and asks to connect
  again.
- When an app limits requests, AgentCanvas waits as long as the app asks (up to 30 seconds, twice) and otherwise says
  when to try again. A write is never sent twice.

The operator can switch business connectors off for the whole server with `AGENTCANVAS_CONNECTORS_ENABLED=false`,
and set how long one request may take with `AGENTCANVAS_CONNECTOR_HTTP_TIMEOUT_S`
([server settings](server-settings.md)).

### Your own connector from an OpenAPI document

An admin can turn any web API with an OpenAPI document (3.0 or 3.1, JSON or YAML) into the organisation's own
connector: in **Settings › Connectors › Add your own from an OpenAPI document**, give it an id and the document's
https address (or paste the document). Through the API: `POST /v1/org/connectors/from-openapi` with an `id` and
either the `document` or the `url` it is published at. Each operation becomes an action (a GET reads, anything else changes something), the document's security scheme
the sign-in (a bearer token or API key, HTTP Basic, or OAuth's authorization code flow), and its https server the one
host the connector may call.

```bash
curl -X POST https://canvas.example.com/api/v1/org/connectors/from-openapi \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"id": "petstore", "url": "https://petstore.example.com/openapi.json", "operations": ["listPets", "createPet"]}'
```

- The new connector starts **switched off**. The answer lists its actions, what was carried over differently
  (`warnings`) and which operations were left out and why (`skipped`: a file upload, a cookie, a path it cannot
  send). Review them in **Settings › Connectors**, then switch it on as any other.
- A document with more than 60 operations needs `operations`, the operationIds to keep. `server` gives the API's
  address when the document's is wrong or missing; `test` names the GET operation that checks a connection (by
  default the first that needs no input). Importing again with `"replace": true` replaces it, switched off again.
- Nothing in the document runs: references to other documents are not followed, and its text is never read as a
  template. Its requests go through the same pinned client as AgentCanvas's own connectors, to its one host.
- On a self-hosted server that host may be on your private network, so an admin can connect an internal service. An
  operator whose organisations should not reach it sets `AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE=false`: business
  connectors, their sign-ins and the document's address then reach public addresses only
  ([Server settings](server-settings.md)). The hosted edition always does.
- **Remove** on its page (`DELETE /v1/org/connectors/{id}`) removes it with every connection to it. Its page is
  marked *your own*.

Once it is switched on, it works like any other: it is connected, tested and tried in **Settings › Connectors**, and on
the [canvas](#business-apps-on-the-canvas) it is in the palette's **Apps** group (marked *your organisation's own*) and
in the lists of the **Business app** and **Do something in an app** blocks. An imported document gives actions only, so
such a connector starts no runs by itself: use a webhook or a schedule for that.

- Only your organisation's workflows can use it. A workflow copied to another organisation (a pack, for example) needs
  a connector with the same id made there.
- Switching it off, or removing it, stops the workflows that use it at once: the editor marks each block (E060), and a
  run, a published version's included, is refused when it starts, with the reason. Switch it on again and they work.
- Importing it again changes what those workflows send from their next run on, published versions included. Check them
  before you switch it back on.
- If AgentCanvas later ships a connector with the same id, blocks use AgentCanvas's.

Writing a connector for AgentCanvas itself is in the
[connector authoring guide](../developer/connector-authoring.md).

## Send traces to your observability tool

Under **Settings › Observability**, an admin picks where traces go:

| Destination | Address | Keys |
|---|---|---|
| Langfuse | `https://cloud.langfuse.com` (EU), `https://us.cloud.langfuse.com` (US), or your own | public and secret key, each as a project secret |
| Arize Phoenix | your Phoenix, e.g. `http://phoenix:6006` | API key, if your Phoenix needs one |
| Datadog | the Datadog Agent's OTLP/HTTP receiver, e.g. `http://datadog-agent:4318` | none here: the Agent holds your Datadog key |
| Other | any OTLP/HTTP traces URL, e.g. an OpenTelemetry Collector | an optional `Authorization` header, as a secret |

**Send a test trace** checks the address and keys. From then on every run of the project's workflows is sent as one
trace: the run, each step, every model call (model, tokens, reply) and every tool call (arguments, result). Spans
use the OpenTelemetry GenAI conventions and the OpenInference ones, which all three tools understand.

- Secret values are masked, and fields a workflow marks as *never in traces* are redacted. Turn off **Include
  inputs, outputs and model replies** to send only timings, models and token counts.
- Export runs in the background and never slows a run down. If the destination is down, traces are dropped and
  the server logs a warning.
- A model or tool call is shown as a point in time inside its step: the step's duration is exact.
- The hosted service sends traces to public addresses only. An address that is private, internal or the server's
  own (including the Phoenix and Datadog defaults on `localhost`) is refused when you save or test it, and every
  connection is checked again as it is made.
