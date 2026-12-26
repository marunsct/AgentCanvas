# Workspace: code, secrets and events

Each project has a **workspace**: a git repository of Python code used by its workflows. Open it from the
**Workspace** link in the top bar.

![Workspace page](img/workspace.png)

| Folder | What goes there | Appears as |
|---|---|---|
| `scripts/` | Script functions `def run(state: dict) -> dict` (sync or async), or in JavaScript `export default async function run(state)` in a `.mjs` file | *Workspace scripts* in the palette; use with the **Run code** block |
| `tools/` | LangChain `@tool` functions | *Python tool* resources for agents |
| `nodes/` | Custom widgets declared with `@canvas_node(...)` | New widgets in the palette, in the category you choose |
| `events/` | Event handlers declared with `@on("type")`; JSON schemas in `events/schemas/` | The **Events** page |

Click a file to edit it (with lint markers), **New file** to add one (the path of a file that exists opens it as it is). Changes are kept only when you press **Save**
(or Ctrl/Cmd+S): leaving a file with unsaved changes (opening another file, going to another page, **Back to
workflow**, the browser's Back, or closing the tab) asks first. Every save is a git commit, and a workflow
**version** keeps the workspace files it was made with. Drafts and test runs in the editor use the files as they are
now; a published workflow runs those of its version, so saving a file changes a deployment only when you publish again
([Publish](publish.md#publish)).

If the file changes elsewhere while it is open (a teammate saves it, you accept a Copilot proposal that edits it, or a
Git pull updates it), the editor shows the new version as long as you have not typed anything. With unsaved changes,
your text stays and the page says the file changed: **Load the new version** replaces your text (Undo brings it
back), and **Keep mine** lets the next **Save** replace the new version. A save never silently overwrites a newer
copy. Over the API, send the `version` from `GET /v1/projects/{id}/files/{path}` as `If-Match` on the `PUT`: a file
changed or deleted since then is refused with 409 and its current `version`. To make a new file and never replace one,
send `If-None-Match: *`: a file that is there already is refused with 409. A `PUT` with neither saves unconditionally.

## Each workflow's own code, and shared code

Open the Workspace from a workflow (the **Workspace** button in the editor, or **Open … in the Workspace** on a
Script block) and you see two groups:

- **This workflow's code** lives in `flows/<workflow>/` with its own `scripts/`, `tools/` and `nodes/`. A Script
  block's **+ Create the code file** puts the file there, and its import path starts with `flows.<workflow>.`.
  Other workflows do not see it in their palette.
- **Shared code** is everything in the folders at the root (`scripts/`, `tools/`, `nodes/`, `events/`). Every
  workflow in the project can use it, and event handlers always live here.

Code can import other workspace code the usual Python way, for example `from scripts.textutil import shout` or
`from .helpers import clean`, and it works the same on the canvas, in the sandbox and in an export.

**← Back to *workflow*** at the top (or the browser's Back button) returns you to the canvas with the same zoom,
position and selected block. The Workspace opened from the home page shows every file in the project.

The **+ Script step**, **+ Tool for the AI** and **+ Custom block** buttons start a new file with working starter
code for that kind of file.

## Copilot help with code

Below the editor of a Python file, the **✦ Copilot** box helps you write it:

- **Write with Copilot**: describe what the code should do (select lines in the editor to focus on them).
- **Explain**: what the file, or the selected lines, does, step by step.
- **Fix N problems**: fixes the problems the linter reports, changing as little as possible.

The Copilot answers with an explanation and, when it changes code, a diff. **Accept changes** puts the new code in
the editor as an ordinary, undoable edit; nothing is saved until you press **Save**. It uses the Copilot's model and
privacy settings (see [Copilot](copilot.md)). Viewers can use **Explain** only.

## A script

```python
# scripts/clean.py
def run(state: dict) -> dict:
    text = str(state.get("text") or "")
    return {"text": text.strip()}   # return only the channels you want to update
```

### A script in JavaScript

Set the **Run code** step's **Language** to `javascript`, and **Create the code file** makes `scripts/<name>.mjs`:

```js
// scripts/greet.mjs
export default async function run(state) {
  return { greeting: `Hello ${state.name}` };   // the fields to update
}
```

A named export works too (`export function run(state)`). The file may import other `.mjs` files of the workspace by
relative path, and Node.js's built-in modules.

JavaScript runs only in a sandbox container: the server must run code with Docker or the sandbox service
(`AGENTCANVAS_SCRIPT_EXECUTION=docker` or `remote`; with Docker, `AGENTCANVAS_SANDBOX_JS_IMAGE` names an image with
Node.js 22.13 or later). Elsewhere the editor shows E086 and the step is refused when it runs. There it runs under
Node.js's permission model: it reads the workspace and nothing else, and cannot write files, start programs or
workers, or load native addons. It has **no network**, whatever `sandbox.json` lists, no secrets and no Python
packages; call out from a Python step instead. Workflows that run on LangGraph or Mastra take JavaScript steps,
and so do their exports (LangGraph's runs each call with Node.js, so install it where you deploy; Mastra's imports
the file itself). The other frameworks refuse them.

## A tool

```python
# tools/orders.py
from langchain_core.tools import tool

@tool
def order_status(order_id: str) -> str:
    """Look up the status of an order."""
    return "shipped"
```

## A custom widget

```python
# nodes/crm.py
from agentcanvas.sdk import canvas_node

@canvas_node(name="acme.score_lead", label="Score lead", category="CRM", writes=["score"])
def score_lead(state: dict, cfg: dict) -> dict:
    return {"score": 0.8}
```

`config` can be a Pydantic model or a JSON Schema; its fields become the widget's settings form. Declare
`side_effects` so the [blast radius](canvas.md#blast-radius) and policies know what it does.

## Organisation library

Tools, scripts and custom blocks your organisation shares between projects live in its **library**. The library has
**versions** (`v1`, `v2`, `2.1.0` …): each one is a set of files that never changes once published. A project
**pins** one version, and nothing in the project moves until someone pins another one there.

**Pin a version.** In the Workspace, under **Organisation library** on the left, choose a version and **Pin**. Its
files are copied into the project's `org/` folder as one change in the workspace's history, and its blocks appear in
the palette under **Organisation library**. The panel says when a newer version is out (**Pin v3**), when the pinned
one was removed from the library (the project keeps its copy), and which Python packages the library's code needs
that the project's `requirements.txt` does not list yet. **Unpin** removes the `org/` folder. The project's
[manifest](projects-as-code.md) names the pinned version (`library: v2` in `agentcanvas.yaml`), so `agentcanvas pull`
and `push` carry it.

The files in `org/` are read-only: they change only when another version is pinned. A workflow uses them like the
project's own code, with `org.` in front:

| Library file | In a workflow |
|---|---|
| `tools/crm.py` with `@tool def lookup(...)` | `org.tools.crm:lookup` (a Python tool) |
| `scripts/tidy.py` with `def run(state)` | `org.scripts.tidy:run` (a **Run code** step) |
| `nodes/enrich.py` with `@canvas_node(name="acme.enrich", ...)` | the block `org.acme.enrich` |

Runs import the pinned copy (in the sandbox when the project has one), an export carries the files the workflow uses
with `org/block.yaml` (which version they are), and a workflow version keeps the library files it was made with, as for
any workspace code: pinning another library version reaches a deployment when its workflow is published again. A workflow that uses library code the project does not pin, or that the pinned version does not have,
gets the error **E150**. A [pack](templates.md#packs-and-the-gallery) leaves the library's code out: the project it goes into pins its own
organisation's library.

**Publish a version.** Open a file in `tools/`, `nodes/` or `scripts/` (a workflow's own folder too) and choose
**Publish to library…**: give the new version a tag and say what changed. The new version is the newest version's
files with this file added or replaced, at the same path inside the library (`flows/<workflow>/tools/crm.py` becomes
`tools/crm.py`). Publishing needs the **Publish to the library** permission (builders and admins have it); removing a
version from the library is for admins, and projects that pinned it keep their copy.

Library code imports the library itself (`from org.tools.crm import lookup`) or its neighbours relatively
(`from .helpers import clean`), never a project's own code (`from scripts.x import y`): the library does not know
which project it will be in, so publishing such a file is refused. Publishing also refuses code that does not parse
and custom blocks without a valid name. A version holds at most 200 files and 2 MB. List the Python packages the
code needs in the library's `requirements.txt` (and in each project's own, for the sandbox).

Over the API: `GET /v1/org/library` lists the versions (newest first), `GET /v1/org/library/{tag}` returns one with its
files, `POST /v1/projects/{id}/library/versions` publishes (`tag`, `message`, `paths` of the project's files,
`files` by their path in the library, `remove`, and `base`: `latest`, another tag, or `null` for none), `GET` and
`PUT /v1/projects/{id}/library` read and change the pin (`{"tag": "v2"}`, or `{"tag": null}`), and
`DELETE /v1/org/library/{tag}` removes a version.

## Secrets

Store API keys and passwords in **Settings › Secrets** (**Save secret**; the Workspace page links there). Names are
`UPPER_SNAKE_CASE`, values at least 6 characters. Secrets are encrypted at rest, can't be read back through the API,
and are masked as `***` in run events, traces and error messages, also when they appear base64- or URL-encoded.

- In widget settings: `{"$secret": "NAME"}`, e.g. an HTTP tool's header. A AI model block's **API key** field lets you
  pick a secret by name; a secret named after the provider (`OPENAI_API_KEY`, `GOOGLE_API_KEY`…) is used by that
  provider's models automatically. See [Models and API keys](models.md).
- In scripts and custom widgets: `from agentcanvas.sdk import secret` then `secret("NAME")`.

### A value per environment

A secret has a value for **every environment**, and may have its **own value in an environment**: pick **Only prod**
(or another environment) beside the value. The table shows, for each name, the value for every environment and each
environment's own. A deployment's runs, and the runs of its triggers, use their environment's own value where it has
one, and the value for every environment otherwise. So prod can call your CRM with the production key while dev uses
a test key, with the same `{"$secret": "CRM_TOKEN"}` in the workflow. Deleting an environment's own value makes its
runs use the value for every environment again.

The draft, and test runs in the editor, use the values for every environment. Someone who may publish can try the
draft with an environment's values (`"environment": "staging"` when starting a run through the API), but only in an
environment that takes the draft without approval: an environment whose release rule asks for approvals, or takes
versions only by promotion, keeps its values for its deployments.

Every value of every environment is masked in run events, conversations, traces and logs, whichever environment a
run used.

### A secret kept in a secret manager

Instead of a value, a secret can name where its value lives: pick **Reference** beside the value and type one of

| reference | where it is read |
|---|---|
| `vault://secret/app/db#password` | HashiCorp Vault, a KV version 2 engine (the mount, the path, `#` the field; with one field the `#` part may be left out) |
| `azurekv://myvault/db-password` | Azure Key Vault (`myvault.vault.azure.net`); add `/<version>` for one version |
| `awssm://eu-west-1/prod/db#password` | AWS Secrets Manager (the region, the secret's name; `#` picks a key of a JSON value) |
| `gcpsm://my-project/db-password` | Google Secret Manager (the latest version; add `/3` for version 3; `#` as for AWS) |

The server reads it with its own credentials when you save it (a mistake shows straight away), and again every few
minutes (`AGENTCANVAS_SECRET_REF_TTL_S`, 5 by default), so a value rotated in the secret manager is used from then on
without touching AgentCanvas. The value is never stored in AgentCanvas, only kept in the server's memory, and it is
masked in runs, traces and logs like any other secret. The table shows the reference, and why the last read failed if
it did. If the secret manager refuses (no access, no such secret), runs that need the secret fail as if it were not
set; if it is down, the last value read is used for up to an hour.

References work only where the server's operator allows them: `AGENTCANVAS_SECRET_REFS` lists the beginnings a
reference may have, such as `["vault://secret/agentcanvas/{org}/"]`, where `{org}` is your organisation's id. With the
list empty (the default) only stored values can be used. Credentials come from the server's environment, as for
master keys: `VAULT_ADDR` with `VAULT_TOKEN` or Kubernetes auth (`VAULT_K8S_ROLE`), the Azure, AWS and Google
credentials their own tools use. Every read goes through the same checked HTTP client as other outbound calls: never a
link-local or cloud metadata address, and Vault only at the server's own `VAULT_ADDR`.

### Rotation reminders

An admin can ask to be reminded to rotate credentials: **Rotation reminder** in Settings › Organisation › General ›
Limits (`AGENTCANVAS_ROTATION_REMINDER_DAYS` is the server's default; 0, no reminders). A secret whose value was set
longer ago than that is marked **rotate** in Settings › Secrets, and a secret may have its own period (**Remind after**
when you save it, or `rotate_after_days` in `PUT /v1/projects/{id}/secrets/{name}`; sending only that changes the
reminder and keeps the value). API tokens and deployment keys older than the organisation's period are listed too:
Settings › Organisation › Security › **Due for rotation** (`GET /v1/org/rotation`, admins) shows everything due, and each
project's weekly run digest names its secrets and deployment keys due. A secret read from a secret manager is rotated
there and gets no reminder. A reminder only says so: nothing is rotated or revoked for you.

## Variables

**Settings › Project › Variables** keeps plain settings that differ between environments, such as the address of
your CRM, a region or an account number. It is a table: one row per variable, a column for every environment and one
per environment. Type the value for every environment, and a value in an environment's column only where it needs
its own; an empty cell uses the value for every environment. **Save** keeps the row's changes.

- In widget settings, where a secret reference works (an HTTP tool's or app connector's headers, an app connector's
  environment): `{"$var": "CRM_URL"}`.
- Names are `UPPER_SNAKE_CASE`. Values are shown to everyone in the project and are not masked, so a name that says it
  holds a key or a password (`…_KEY`, `…_TOKEN`, `…_SECRET`, `…_PASSWORD`) is refused: keep those as secrets.
- Publishing checks that every variable a workflow uses has a value in the environment it goes to (see
  [Publish](publish.md#publish)). An export reads each variable from its own environment variable of the same name
  and lists it in `.env.example`.

## Sandbox

Workspace code runs where the server is configured to run it (`AGENTCANVAS_SCRIPT_EXECUTION`): in the API process
(local default), a child process, a Docker container, the **sandbox service** (production default: a separate
container or pod with none of the server's secrets), or a LangSmith Sandbox (experimental). **Settings › Sandbox**
edits the project's `sandbox.json`: time and memory limits, and the hosts code may reach.

Outside the API process, every piece of workspace code runs there: Script steps, custom widgets, event handlers and
Python tools (each tool call is one sandbox run; the tool's name and arguments are read from its source). A child
process gets time, memory, file and process limits (its code may start about 256 processes or threads; a fork
loop stops there) and no network, but runs as the server's user and is not an isolation
boundary. The sandbox service is: each call sends it only the project's files, it runs them with the same limits,
and it holds no database credentials, keys or other projects' files. Use it, or Docker, for code you do not trust.

**Network.** Code has no network unless the project lists hosts (`api.github.com`, `files.example.com:8443`,
`*.googleapis.com`). With Docker, the sandbox service or LangSmith it then reaches those hosts and nothing else:
its only way out is the egress proxy, which checks every connection against the list (signed by the server for
each call, so code cannot widen it). It never reaches a link-local or cloud metadata address (`169.254.169.254`),
and reaches a private one (the database, `10.x`, `172.16.x`) only when whoever runs the server allows it with
`AGENTCANVAS_EGRESS_ALLOW_PRIVATE=1`: naming the address in `sandbox.json` is not enough, since the project writes
that file. HTTP clients that read `HTTPS_PROXY` (requests, httpx, urllib) work as usual; others get
no connection. The in-process and child-process modes cannot limit the network: Settings does not offer the list
there, and a staging or production server refuses to run code that has one. Headers injected into outgoing
requests (`inject`, so code can call an API without seeing its key) are applied by the LangSmith Sandbox only.

**App connectors.** On a server that runs local app connectors in the sandbox
([Local connectors](agents-and-connectors.md#local-connectors-in-the-sandbox)), each connector's program gets the
same egress list and the limits of the `mcp` section, which you edit in the file itself (Settings › Sandbox keeps
it when you save the form):

```json
{
  "egress": ["example.com", "*.example.com"],
  "mcp": {"memory_mb": 1024, "idle_s": 300, "lifetime_s": 1800}
}
```

`memory_mb` (128 to 16384, default 1024) is the memory of the program and everything it starts; `idle_s` (default
300 s) stops it after that long without a tool call; `lifetime_s` (default 30 minutes, at most 4 hours) stops it in
any case.

### Python packages

A project lists the packages its code needs in `requirements.txt` at the workspace root. They always go into
exports. Whether the sandbox installs them is up to whoever runs the server (`AGENTCANVAS_SANDBOX_DEPENDENCIES`):
`off` (the default) installs nothing, `allowlist` only packages an admin approves in **Settings › Policies**, and
`any` every package. Installs happen with Docker or the sandbox service only, never on the server itself.

What the sandbox takes is strict, so an install runs no code and reaches no host but the server's package index:

- one package a line, pinned to one version: `requests==2.32.3`;
- every dependency listed too: nothing is resolved, so list what your packages need (`uv pip compile
  requirements.in -o requirements.txt` writes the full list);
- optionally the hashes, `--hash=sha256:…` on each line (`uv pip compile --generate-hashes`): then every line needs
  them, and the server may require them (`AGENTCANVAS_SANDBOX_DEPS_REQUIRE_HASHES`);
- no options (`-r`, `--index-url`, `-e`), URLs, paths, extras (`pkg[extra]`) or markers (`; python_version …`);
- wheels only, from the index the server names (`AGENTCANVAS_SANDBOX_PACKAGE_INDEX`), within its size limit
  (`AGENTCANVAS_SANDBOX_DEPS_MAX_MB`, 200 MB by default).

The editor marks a line it will not take (E087), a server that cannot install packages (E088) and a package your
organisation has not approved (E089). The first call after a change installs the packages, which can take a while;
later calls with the same list find them installed. In `allowlist` mode an empty list approves nothing: an admin adds
a name (any version) or `name==1.2.3`.

For whoever runs the server: installs reach the index through the egress proxy (`AGENTCANVAS_EGRESS_PROXY` and
`AGENTCANVAS_EGRESS_SECRET` with the sandbox service), with a credential for the index's host and
`AGENTCANVAS_SANDBOX_PACKAGE_HOSTS` only. For PyPI that is `AGENTCANVAS_SANDBOX_PACKAGE_INDEX=https://pypi.org/simple`
and `AGENTCANVAS_SANDBOX_PACKAGE_HOSTS=["files.pythonhosted.org"]`; a mirror on a private address also needs
`AGENTCANVAS_EGRESS_ALLOW_PRIVATE=1`. `file:///path` names a folder of wheels the sandbox can read, with no network
at all. The sandbox service keeps up to four installed lists in its temporary folder (give `/tmp` room for them),
checks them after every call and throws away one that code changed; Docker keeps them on the server's temporary
folder and mounts them read-only.

## Events

Events start or resume workflows when something happens elsewhere ("a lead was created", "a payment failed").

```python
# events/leads.py
from agentcanvas.sdk import on

@on("crm.lead.created", filter="event.data.amount > 50000", dedup_key="event.data.lead_id")
def qualify(event, act):
    act.start_workflow("Lead qualification", input={"lead": event.data})
```

`start_workflow` runs the workflow's draft, past release gates and approvals, unless it names an environment:
`act.start_workflow("Lead qualification", input={...}, environment="prod")` runs what `prod` serves. Where the
project has release rules, or the organisation lets no new trigger run a draft, a new or changed handler must name one
([What a trigger runs](publish.md#what-a-trigger-runs)); the event log says so when it does not.

Handlers only *describe* actions (`act.start_workflow`, `act.resume`, `act.emit`); the platform performs them, so
handler code never holds credentials. Steps can emit events during a run with `agentcanvas.sdk.emit(type, data)`.
`act.resume(thread_id, value, interrupt_id=...)` answers the pause that `interrupt_id` names; the `interrupt.raised`
event carries the id. You may leave it out while only one pause waits; with several waiting, the action fails and the
event log shows the waiting ids ([Several pauses at once](run-and-debug.md#several-pauses-at-once)).

An event also ends the [Wait](widgets.md#wait) steps of the project that wait for its type, with or without handlers:
those with a key only when the event's data has the same `"key"` ([Waiting runs](run-and-debug.md#waiting-runs)).

`dedup_key` runs the handler once per value: the same lead delivered again is skipped. Values are remembered for 30
days (the operator's `AGENTCANVAS_EVENT_DEDUP_DAYS`), or the organisation's conversation retention when that is
shorter; after that the same value runs the handler again.

The **Events** page shows the **event map** (which events start or resume which workflows), lets you **Send a
test event** (or **Dry run** it to see what would happen), and keeps an **event log**. Other systems send events
with `POST /v1/projects/{project_id}/events`.
