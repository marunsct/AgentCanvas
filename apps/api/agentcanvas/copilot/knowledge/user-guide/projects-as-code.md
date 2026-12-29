# Projects as code

A project can be kept as a folder of files: its workflows, their tests, triggers, datasets, evaluators and release
gates, its saved prompts, its workspace's code, its connections, knowledge bases and tables, its default model, its
variables and the names of its secrets. You keep the folder in Git, review changes in pull requests, and apply them to a project, on this server or another one. AgentCanvas first shows a **plan**, item by item, of what
applying the files would change. Applying does exactly that plan, nothing else.

Secret values never go into the files. Neither do a connection's password, key or webhook address, a webhook's secret,
a form's link or any token. Code goes into the files as it is, so keep keys out of it: use the project's secrets.

The [command line](cli.md) does it in two commands: `agentcanvas pull` writes a project's files into a folder,
`agentcanvas push` shows the plan for a folder and, with `--apply`, applies it.

## In the app

**Settings › Project › General › The project as files** does it without a command line:

- **Download the files** gives the project's zip. Everyone who may read the project may download it.
- **Import files…** takes such a zip and first shows what it would change: each item to create, change or delete, what
  differs, and what is left as it is, with why. Nothing happens until you press **Import these changes**. When the
  project changed meanwhile, nothing is imported and the new list is shown.
- **Also delete what the files leave out** is `prune` ([Apply](#apply)); it asks once more before it deletes.
- **As a new project** makes a project from the files instead, under a name you choose. Afterwards the page lists what
  is left for you to do, such as secrets to set and versions to publish.

Importing needs the Builder role, in this project or, for a new one, in the organisation, and each change its own
permission. The app takes a zip of up to 14 MB, the command line files of up to about 20 MB.

## The files

Download a project's manifest with `GET /v1/projects/{id}/manifest` (a zip), or `?format=json` for the files as
`{"files": {"path": "text"}}`.

| File | What it holds |
| --- | --- |
| `agentcanvas.yaml` | the project's name, the organisation's environments, variables, the names of secrets, its connections (settings only), its [tables](#tables) (names and columns, no rows), its [default model](#default-model) (without its key), deployment pins, the version of the organisation library it pins |
| `workflows/<folder>/workflow.ir.json` | the workflow's draft, as the [Git round trip](export.md#git-round-trip-a-pull-request-for-every-change) writes it |
| `workflows/<folder>/layout.json` | where its steps sit on the canvas |
| `workflows/<folder>/tests.json` | its saved test cases |
| `workflows/<folder>/triggers.yaml` | its schedules, webhooks, e-mail, form and app triggers |
| `workflows/<folder>/gate.yaml` | its release gates, by environment |
| `workflows/<folder>/datasets.yaml` and `datasets/<file>.jsonl` | its datasets: name and description, and the examples, one per line |
| `workflows/<folder>/evaluators/<file>.yaml` | its evaluators |
| `workflows/<folder>/online/<environment>.yaml` | the online evaluators of its deployment in that environment |
| `prompts/<name>.yaml` | a [saved prompt](prompts.md): its description, labels and every version ([below](#saved-prompts)) |
| `knowledge/<name>.yaml` | a knowledge base: its settings and the sources it follows, not its documents ([below](#knowledge-bases)) |
| `workspace/<path>` | the workspace's code: scripts, tools, custom blocks, event handlers, `sandbox.json`, `requirements.txt` ([below](#workspace-code)) |
| `org/policies.yaml` | the organisation's policies: only in the download of someone who manages them |

Everything is named, never numbered by id, so the same files apply to another project. A workflow's folder is its
name in lower case with dashes (`Support bot` is `support-bot`; a second workflow of the same name is
`support-bot-2`). A trigger has a name too (`cron`, `webhook`, `webhook-prod`... or one you give it).

A short `agentcanvas.yaml`:

```yaml
format: 1
project:
  name: Support
variables:
  CRM_URL:
    '*': https://crm.example.com          # every environment
    prod: https://crm.example.com/live    # prod's own value
secrets:
  CRM_TOKEN: ['*', prod]                  # names only: the values stay on the server
connections:
  Support mailbox:                        # settings only: the password stays on the server
    kind: smtp
    config: {host: smtp.example.com, port: 587, security: starttls, username: help@example.com, from: help@example.com}
tables:
  Leads: [Name, Email]                    # the columns, in order: no rows
default_model:
  model: openai:gpt-5.5                   # its key stays on the server
deployments:
  support-bot:
    prod: 1.4.0
library: v3                               # the organisation library's version the project pins
```

`library` is only the tag of the [organisation library](workspace.md#organisation-library) version the project pins,
never the library's files. Applying another tag pins that version, as **Workspace > Organisation library** does: its
files are copied under the workspace's `org/` folder, before the workflows that use them change. It needs **Edit
code**. A tag the organisation's library does not have is `skipped`: publish it first. A file without `library`
leaves the pin alone; `library: null` unpins, with `prune` only.

A trigger in `triggers.yaml`:

```yaml
- name: weekday-morning
  kind: cron
  enabled: true
  config:
    schedule: 0 9 * * 1-5
    timezone: Europe/Berlin
```

`environment: prod` makes it run what `prod` serves; without it, it runs the draft. Where the project has release rules
a new trigger that is on and names no environment is skipped, and the plan says why
([What a trigger runs](publish.md#what-a-trigger-runs)).

An app trigger (a new item in a connected app) names its connector, its event and the event's settings. The
organisation's service connection reads the app, so no credential is in the file:

```yaml
- name: new-issues
  kind: app
  enabled: true
  config:
    connector: github
    trigger: new_issue
    params: {owner: acme, repo: support}
    input_mapping:
      question: '{{ body.title }}'
```

When the organisation has several connections to the app, `connection: Sales` in `config` names one; without it the
default reads the app. The connection itself, its key and its projects are the organisation's and are never in the
files, so it must be there before you apply them. An [instant app trigger](publish.md#instant-app-triggers) is a
`webhook` with a `source`; another `source` makes a new trigger, with a new address.

Changing its settings, connection or mapping changes the trigger in place; it then starts afresh, so the app's items from before
the change start nothing. Another connector or event makes a new trigger.

### Saved prompts

Each saved prompt is `prompts/<name>.yaml`, with every version in order, oldest first:

```yaml
description: Sorts a ticket by urgency
labels:
  production: 2
  staging: 3
versions:
  - version: 1
    text: 'Sort this ticket: {{ state.ticket }}'
  - version: 2
    message: says what urgent means
    text: |
      Sort this ticket by urgency. Urgent means a customer cannot work.
      {{ state.ticket }}
  - version: 3
    text: ...
```

Versions are never changed or taken away, so applying only adds the versions past the project's newest, then sets the
description and labels. When a saved version in the project differs from the file's, or the project has versions the
file does not, the plan says `skipped`: pull the project's files first. Two versions in a row with the same text, a
label naming a version that is not there, or a text with a broken placeholder are refused. A folder without
`prompts/` leaves the project's prompts alone, even with `prune`; with `prompts/` and `prune`, a prompt the files leave
out is deleted (refused while a workflow's draft follows it).

### Connections

`connections` in `agentcanvas.yaml` lists the project's connections (**Settings > Mailboxes and webhooks**) with their kind and
settings. One that differs by environment is written like a variable: `'*'` for every environment, `prod` for prod's
own.

- A connection the project does not have is made without its secret. The plan says *needs secret* and which one: enter
  it in **Settings > Mailboxes and webhooks**. The workflows and triggers that name the connection are applied all the same.
- A changed setting is applied and the secret stays, except when the change would send the secret somewhere new
  (another mail server, one more host for an API key). The plan then says `skipped`: change the host in **Settings >
  Connections** and enter the secret again.
- A connection the files leave out is never deleted, even with `prune`: its secret could not be brought back.

Without the `connections` key, the project's connections are left alone. The organisation's app connections (the ones
people sign in to) are not the project's and are not in the files: an admin sets them up on each server.

### Tables

`tables` in `agentcanvas.yaml` lists the project's tables with their columns. **The rows are never in the files**: they
are often about people. In another project a table starts empty; to move its rows, download them as CSV on the
**Tables** page. Applying another list of columns changes which columns are shown and in what order; a row keeps the
value of a column the list leaves out. A table the files leave out is never deleted, even with `prune`. Without the
`tables` key, the project's tables are left alone.

### Default model

`default_model` is the model of the steps that follow the project's model: `model`, and `base_url` when it is at a
server of its own. Its key is not in the files, nor its name. Where the project already has a key for that same
server, it stays in use; at another server the model is set without a key, so enter it in **Settings > Models**. A
model the organisation does not allow is `skipped`. Without `default_model`, the project's own is left alone.

### Knowledge bases

Each knowledge base is `knowledge/<name>.yaml`:

```yaml
description: How we work
embedding:
  model: openai:text-embedding-3-small
  api_key: {$secret: OPENAI_API_KEY}      # a project secret's name, never a key
chunking: {strategy: markdown, size: 800, overlap: 100}
recrawl_hours: 24                         # fetch its web pages again
sitemaps: [https://www.example.com/sitemap.xml]
sources:
  - name: Policies
    connector: s3
    config:
      bucket: handbook-docs
      prefix: policies/
      access_key_id: {$secret: S3_ID}
      secret_access_key: {$secret: S3_KEY}
    every_hours: 24
```

The documents are not in the files. In another project the knowledge base starts empty: sync its sources and re-crawl
its sitemaps (both happen on their schedule too), and add uploaded files and single web pages again by hand.

- A knowledge base or source whose secret the project does not have is `skipped` with *needs secret*: set the secret,
  then apply again.
- A source in an app (Google Drive, SharePoint) reads with the organisation's service connection, so only an admin of
  the organisation applies a new or changed one. For anyone else the plan says so.
- A new embedding model or chunking marks the knowledge base for reindexing: reindex it on the **Knowledge** page.
- A knowledge base is never deleted by apply. A source the files leave out is removed, with its documents, with
  `prune` only. A sitemap the files leave out is no longer followed; its pages stay.

A folder without `knowledge/` leaves the project's knowledge bases alone.

### Workspace code

The workspace's text files are under `workspace/`, with the paths they have in the [Workspace](workspace.md). Apply
writes all changed files as one commit of the workspace. It needs **Edit code**.

A workflow's own code is in `flows/<its id>/` on the server, and an id differs from project to project. In the files the
folder is named after the workflow's folder instead, with underscores: the code of `support-bot` is in
`workspace/flows/wf_support_bot/`, and the workflow and the code import it as `flows.wf_support_bot.scripts.greet`.
Where code names a workflow by its id (an event handler that starts it), the files say `{{workflow_id:support-bot}}`.
Apply puts the project's own names back. Files that still have the project's own ids work too.

These are not in the files:

- what every new workspace starts with (the example script, empty `__init__.py` files), unless you changed it;
- `org/`, the organisation library's copy (`library` names its version);
- hidden files, files that are not text, and files over 1 MB: add them in the workspace by hand.

A folder without `workspace/` leaves the project's code alone. A file the folder leaves out is deleted with `prune`
only.

Files the server does not read (a `README.md`, say) are left alone; the plan lists any other file it does not know.

## Plan

Send the files to `POST /v1/projects/{id}/manifest/plan`, as `{"files": {...}}` or as the zip in base64
(`{"archive": "..."}`). The answer lists every item with what applying would do (`create`, `update`, `delete` or
`none`) and, for a change, what differs (`diff`). A plan changes nothing: anyone who may read the project may plan.

Some items say `skipped`, with why apply leaves them:

- **A secret** the files name but the project does not have: *needs secret*. Set its value in **Settings > Secrets**.
  Apply never sets or deletes a secret. A new connection is made, with a note that says which secret it needs.
- **A deployment pin** that differs from what is live: publish or promote that version through the release flow
  ([Environments and promotion](publish.md#environments-and-promotion)). Apply never changes what is live, so the
  environment's release rules, gates and approvals still decide.
- **A trigger or an online evaluator for an environment** where the workflow has no deployment yet: publish there
  first, then apply again.
- **Something the files leave out**: kept, unless you apply with `prune`.

The plan also has a `plan_hash`.

## Apply

Send the same files with the plan's hash to `POST /v1/projects/{id}/manifest/apply`
(`{"files": {...}, "plan_hash": "...", "prune": false}`). AgentCanvas plans again and refuses (409) when the plan is
no longer the one you reviewed, for example because someone changed the project meanwhile. Plan again and review it.

- Without `prune`, nothing is deleted. With `prune`, what the files leave out is deleted (secrets,
  connections, knowledge bases and tables never, and the organisation's policies only when `org/policies.yaml` is in the files).
- Each change needs its own permission: changing a release gate or a policy needs an admin, datasets and evaluators
  need **Manage evaluation**, and so on ([Organisations, roles and policies](accounts.md)). Without one, apply
  refuses (403) before it changes anything. A viewer may plan, never apply.
  So does an API token limited to some environments when an item reaches another one: a value for every environment,
  another environment's value, trigger or gate ([Tokens for some environments](accounts.md#tokens-for-some-environments)).
- A trigger is changed in place when it can be (a webhook's mapping, a schedule switched off), so its address and
  secret stay. A change it cannot take (another way of signing in, another environment) makes a new trigger; the
  plan says *replaced*. A new webhook's secret and address are not in apply's answer: it says *needs secret*, and
  you see them in the trigger's settings (**Rotate**).
- `gate.yaml` holds every field of a release gate, the red-team and judge conditions included. A field the file leaves
  out keeps the project's value (files written before a field existed never switch it off); write `null` to clear one.
  The gate measures with the latest version of its dataset when apply saves it, or with `dataset_version` when the
  project has that version. A project made from the files has only the examples they carry, so its gate measures with
  those.
- Apply stops at the first failure. The error names what was already done; plan again to see what is left.
- Apply takes an `Idempotency-Key` ([API reference](api.md)): a retried request is done once.

## A new project from a manifest

`POST /v1/projects/import/plan` with the files answers what the new project would hold, item by item, and makes
nothing. `POST /v1/projects/import` with `{"files": {...}, "name": "Support (staging server)"}` makes a project and creates
everything in the files (the name defaults to `project.name`). The answer lists what was made and what was skipped
(secrets to set, versions to publish). A connection's `note` says which secret to enter. When something fails, the new project is deleted again.

Deployments are not created: publish the workflows in the new project, then apply the same files again to add the
triggers and online evaluators that wait for a deployment.
