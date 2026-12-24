# Projects as code

A project can be kept as a folder of files: its workflows, their tests, triggers, datasets, evaluators and release
gates, its saved prompts, its variables and the names of its secrets. You keep the folder in Git, review changes in pull requests, and
apply them to a project, on this server or another one. AgentCanvas first shows a **plan**, item by item, of what
applying the files would change. Applying does exactly that plan, nothing else.

Secret values never go into the files. Neither do a webhook's secret, a form's link or any token.

The [command line](cli.md) does it in two commands: `agentcanvas pull` writes a project's files into a folder,
`agentcanvas push` shows the plan for a folder and, with `--apply`, applies it.

## The files

Download a project's manifest with `GET /v1/projects/{id}/manifest` (a zip), or `?format=json` for the files as
`{"files": {"path": "text"}}`.

| File | What it holds |
| --- | --- |
| `agentcanvas.yaml` | the project's name, the organisation's environments, variables, the names of secrets, deployment pins, the version of the organisation library it pins |
| `workflows/<folder>/workflow.ir.json` | the workflow's draft, as the [Git round trip](export.md#git-round-trip-a-pull-request-for-every-change) writes it |
| `workflows/<folder>/layout.json` | where its steps sit on the canvas |
| `workflows/<folder>/tests.json` | its saved test cases |
| `workflows/<folder>/triggers.yaml` | its schedules, webhooks, e-mail, form and app triggers |
| `workflows/<folder>/gate.yaml` | its release gates, by environment |
| `workflows/<folder>/datasets.yaml` and `datasets/<file>.jsonl` | its datasets: name and description, and the examples, one per line |
| `workflows/<folder>/evaluators/<file>.yaml` | its evaluators |
| `workflows/<folder>/online/<environment>.yaml` | the online evaluators of its deployment in that environment |
| `prompts/<name>.yaml` | a [saved prompt](prompts.md): its description, labels and every version ([below](#saved-prompts)) |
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

Changing its settings or mapping changes the trigger in place; it then starts afresh, so the app's items from before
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

Files the server does not read (a `README.md`, say) are left alone; the plan lists any other file it does not know.
A workspace's code (scripts, custom blocks) is not in the manifest: it lives in the project's own Git workspace
([Workspace](workspace.md)).

## Plan

Send the files to `POST /v1/projects/{id}/manifest/plan`, as `{"files": {...}}` or as the zip in base64
(`{"archive": "..."}`). The answer lists every item with what applying would do (`create`, `update`, `delete` or
`none`) and, for a change, what differs (`diff`). A plan changes nothing: anyone who may read the project may plan.

Some items say `skipped`, with why apply leaves them:

- **A secret** the files name but the project does not have: *needs secret*. Set its value in **Settings > Secrets**.
  Apply never sets or deletes a secret.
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

- Without `prune`, nothing is deleted. With `prune`, what the files leave out is deleted (secrets never, and the
  organisation's policies only when `org/policies.yaml` is in the files).
- Each change needs its own permission: changing a release gate or a policy needs an admin, datasets and evaluators
  need **Manage evaluation**, and so on ([Organisations, roles and policies](accounts.md)). Without one, apply
  refuses (403) before it changes anything. A viewer may plan, never apply.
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

`POST /v1/projects/import` with `{"files": {...}, "name": "Support (staging server)"}` makes a project and creates
everything in the files (the name defaults to `project.name`). The answer lists what was made and what was skipped
(secrets to set, versions to publish). When something fails, the new project is deleted again.

Deployments are not created: publish the workflows in the new project, then apply the same files again to add the
triggers and online evaluators that wait for a deployment.
