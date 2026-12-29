# Publish and integrate

Shipping starts in the editor: saved test cases on the **Test cases** tab, version history on the **Versions** tab,
and everything that takes the workflow out of the editor under **Publish** in the top bar. Publish opens a panel with
five tabs: **Publish & API** (deployments, keys and the pre-publish checklist), **Share & embed** (a chat page and a
website widget), **Triggers & schedules** (webhooks, cron, e-mail and forms), **Results & alerts** (where results and
failures are sent) and **Export**.

## Tests before you ship

- After a run, **Save as test case** (Run tab) stores the input and the expected final status, route and output.
  **+ New test case from an input** (Test cases tab) makes one from an input typed in the workflow's input form.
- The **Test cases** tab lists the cases and runs them all with **▶ Run tests**, against the draft or a version.
- **Record as test** turns a recorded run, including a production run, into a regression test that replays the
  recorded model and tool answers, so it is deterministic and needs no network.

## Versions

**Save version** freezes the workflow together with its workspace commit as a semantic version (`1.0.0`, …).
**Compare** draws a field-level diff between a version and the draft on the canvas and lists the workspace files that
differ (choose one to see its lines), and **Restore** puts an old version into the draft. Restoring brings back the
workflow, not its workspace files.

The **Contract** panel shows the workflow's API: input and output fields and where it may pause. Publishing
reports breaking contract changes (a removed input, a changed type) against the version currently live.

## Export

**Publish › Export**, **⬇ Export to run in your own environment…**, downloads a project you deploy yourself (your computer, a Linux
server, Kubernetes, Cloud Run, AWS or Azure), with a service that answers the same API as a deployment and guides
written for the workflow. See [Export and deploy](export.md).

## Pull requests for versions

A workflow connected to a Git branch (on GitHub, GitLab, Bitbucket or Azure DevOps) opens or updates a pull request
with its export and the diff of what changed on every publish. See [Git round trip](export.md#git-round-trip-a-pull-request-for-every-change).

To keep a whole project in Git (its workflows, tests, triggers, datasets, evaluators, gates and variables) and apply
reviewed changes to it, see [Projects as code](projects-as-code.md).

## Publish

**Publish** (or **Publish to prod**) creates a **deployment**: one per environment (`prod`, `staging`, `dev`, …),
always pinned to a version. Editing the draft never changes what callers get until you publish again, and neither
does an app connector's server: the version offers only the tools you browsed, as they were then
([Published tools are pinned](agents-and-connectors.md#published-tools-are-pinned)).

**Workspace code is pinned with the version.** A version's runs load the project's workspace files as they were when
the version was saved: Run code steps, custom widgets, Python tools, file knowledge bases, the organisation library's
copy in `org/`, `requirements.txt` and `sandbox.json`. Saving a file, or pinning another version of the library,
changes the draft; what is live changes when you publish or promote. This holds however the run starts (API, schedule,
trigger, app, form, embed, batch, canary, shadow, experiment or test of a version) and in every framework and sandbox.
A paused conversation goes on with the code it began with, also after a newer version went live.

**So is the project's model.** A block that follows the project's model (**Settings › Models**) names, in a version,
the model and address the project had when the version was saved. Its runs, tests, gate, experiments and exports all
use that one. Changing the project's model changes drafts at their next run, and nothing that is published; publishing
again takes the new model through the checks and approvals of the environment. A model your organisation withdraws is
refused at the run whatever a version holds. An evaluation or red-team run counts for a release gate only when it ran
with the model being released.

What a version does not freeze: secrets, variables and connections (they are the environment's), the organisation's
policies and approved packages, and event handlers, which belong to the project.

- **Files a version can hold.** Everything the workspace's git history holds. A file that `.gitignore` names, a
  symbolic link and a nested repository are not part of a version. A pinned run cannot write into its workspace files.
- **Versions saved before this existed are not pinned.** They keep running the workspace, and following the project's
  model, as they are now, as before. **Live**, the environment's **History** and the
  [Go-live list](#the-go-live-checklist) say so when such a version uses workspace code or follows the project's
  model; publish the workflow again to pin both. Promoting or rolling back to such a version does not pin it.
- **When the files are gone.** If a version's commit is no longer in the workspace's history (it was rewritten, or the
  workspace was restored from an older backup than the database), its runs are refused with *Workspace code missing*
  (HTTP 409) and the audit log gets a `run_code_missing` entry; the live files are never used in its place. Publish the
  workflow again, or restore a workspace that has the commit.

Publishing first runs a checklist, and refuses on a failure (a warning, ⚠️, does not refuse):

| Check | Passes when |
|---|---|
| validation | the workflow has no errors; every app connector's tools were browsed, so they can be [pinned](agents-and-connectors.md#published-tools-are-pinned) |
| policies | every organisation policy holds |
| secrets | every `{"$secret": …}` reference has a value in the environment published to (its own, or the value for every environment) |
| variables | every `{"$var": …}` reference has a value in that environment (only when the workflow uses variables) |
| tests | the saved test cases pass |
| contract | always: a breaking change against the live version is a warning that lists what breaks. The editor asks you before it publishes, promotes or starts a canary with one; the API and the command line say it in the checklist and go ahead |
| release gate | the evaluation meets the environment's gate, if one is set |
| system record | always (a reminder, never a refusal): lists the notes of the environment's [AI-system record](#ai-system-record), once someone has filled it in |

After a publish the drawer says the version is live and offers what usually comes next: a webhook or schedule
([Triggers](#triggers)), result and failure messages ([Results and alerts](#results-and-alerts)), a share link and the
**Live** page. A link to a workflow with `?publish=triggers` (or `api`, `share`, `notify`, `export`) opens the drawer
on that tab.

The deployment's first **API key** is shown **once**, when the deployment is created. Store it safely. Beside it is a
`curl` command for a first call, with the workflow's sample input.
**Unpublish** removes the deployment and revokes its keys; publishing it again makes a new key.

Publishing (and saving a version) first copies into the draft the text of each [saved prompt](prompts.md) its blocks
follow, as its label points at now, so the deployment runs that text until you publish again. A block that follows a
prompt or label the project does not have refuses the publish (E134).

A deployment's runs use its environment's [secrets](workspace.md#a-value-per-environment),
[variables](workspace.md#variables) and [connections](actions.md#connections): an environment's own value where it
has one, the value for every environment otherwise. Promoting a version from staging to prod therefore runs it with
prod's keys and addresses, and the checklist checks prod's.

### The Go-live checklist

The **Go live** list sits at the top of the **Publish** drawer, over every tab. Where the publish checklist above
says whether a version may be published, this one says what is left before the workflow does its job on its own.
Each line says why, and offers one fix: a button that does it, a change you can undo like any edit, or a link to
where it is done.

The same list, with the drawer's tabs below it, has a page of its own: **Go live** beside a workflow on the **Live**
page, and the end of a [wizard](getting-started.md). Its address is the workflow's with `/go-live` after it
(`?publish=triggers` opens that tab). Only a run, a test or a step's settings lead from there into the editor.

| Check | Done when | Its fix |
|---|---|---|
| The AI model answers | the workflow's model answers now (checked live) | set up or fix the model |
| Its connections work | every connection its steps use was tested and worked | open Connections, or the step |
| Its apps work without you | each app a step, an agent's tools or an app trigger uses is switched on and connected for the organisation, and no step acts as "whoever starts the run" where nobody does; it says whose account each uses. Shown when the workflow uses an app | open Connectors (or see whom to ask), or **Use the organisation's account on its own** (an editor change) |
| A sample run worked | a recent run, or a test case, ended well | open the Run tab |
| It has a saved test | at least one test case is saved | **Save the last good run as a test** |
| A person approves what the AI writes before it goes out | every step that sends AI-written text out has an approval before it | open the step |
| The people who approve are told | when a step waits for a person, those who may decide hear of it by e-mail, Slack, Teams or a webhook ([Approval notifications](settings.md#approval-notifications)) | **E-mail everyone who may decide** (an admin), or **E-mail me when something waits** |
| People know an AI is involved | its chat page, app or bot says so, or a person approves what goes out | add an approval, or say in the message that an AI wrote it |
| Spending has a limit | the workflow has a daily cost limit | **Limit it to 10 USD a day** (an editor change) |
| Someone hears when it fails | a failure alert is set | **Send failures to** your address (needs a mail server), or open Results & alerts |
| It is published | a version is live, and its workspace code is [pinned](#publish) | open Publish & API |
| Shared where people ask | a job made to be asked (answers from documents) is shared as an app, a widget or in Slack or Teams | open Share & embed |
| Something starts it | a trigger or schedule is on, and runs a published version | **Turn it on** (at the published version), **Run what prod serves** for one that runs the draft, or add a trigger |

A wizard's trigger is made switched off; **Turn it on** switches it on and points it at the published version (or
the draft, before the first publish). The Copilot reads the same list in Ask and Build mode (`go_live_check`): ask it
*can this go live?*

### Environments and promotion

**Publish › Publish & API › Environments** shows your organisation's environments in order (for example `dev`,
`staging`, `prod`), the version each one serves and what its rule asks.

- **Promote to <next>** releases the version one environment serves to the next one **unchanged**: the same version,
  not a new snapshot of the draft, and with the same workspace files, so what staging tested is exactly what prod
  runs. The question before it names the workspace files that change in the target. The checklist above runs first,
  against that version and the target environment (its policies, secrets, tests, contract and release gate, compared
  with what the target serves now). An admin may promote over a failed release gate with a reason, which is audited.
  You can also promote a version by number: `POST /v1/workflows/{id}/promote` with `{"version": "1.4.0",
  "to_environment": "prod"}`, or `{"from_environment": "staging", "to_environment": "prod"}`.
- **Roll back** points an environment back at the version it served before, in one call
  (`POST /v1/deployments/{id}/rollback`). Its keys, share link and endpoints stay. A second rollback goes further
  back: a version you rolled back from is skipped. **History** lists every publish, promotion and rollback, with who
  asked and who approved, and **Roll back to this** picks one of them. A rollback needs no new approval (the version
  was released there before) and runs only the quick checks (validation, policies, secrets), so it is fast when
  something is wrong. Where a release rule or a release gate protects the environment, a rollback reaches the last 5
  versions it served and any it served in the last 30 days; promote an older one instead, past the gate and approvers.

#### Release rules and approvals

An admin sets a rule per environment in **Settings › Organisation › Release rules**. An environment without a rule
takes releases as before.

| Rule | What it does |
|---|---|
| Approvals needed | 1 to 5 people other than the requester approve a publish or promotion before it goes live |
| Who approves | admins (of the organisation or the project) always; add builders or reviewers if you like |
| Self-approval | off (the default): the person who asks cannot approve their own release |
| Versions come from | only versions released to that environment may be promoted here; publishing the draft is refused |
| Draft may be published here | off: only promoted versions, and only ones an environment of the workflow has served: a version you just saved has to go through another environment first (unless the organisation has only this one) |
| A request expires after | hours (default 168, a week) |

When an environment needs approval, **Publish** or **Promote** pins the version and answers *waiting for approval*
(HTTP 202 with the request). Approvers see it in their **Inbox** and get a notification on the organisation's
channels. A request shows the **evidence** taken when it was asked: what changed against the live version (steps
added, removed and changed, workspace files added, removed and changed, breaking contract changes, Copilot changes),
the checklist, the release gate's result,
the latest red-team run, and any override of a failed gate with its reason. The last approval it needs releases that
exact version, after the quick checks run once more. Approving needs a real sign-in, not an API token.

A request ends when it is approved, rejected, withdrawn by the person who asked (or an admin), or when it expires. If
the environment changes while a request waits (someone rolled it back, say), approving it is refused and it closes:
its evidence no longer describes what would change, so ask again. One request waits per workflow and environment at
a time. A rule changed later applies to later requests; waiting ones keep the rule they were asked under.

Every release, request and approval is in the audit log, and organisation webhooks receive `deployment.promoted`,
`deployment.rolled_back`, `release.requested` and `release.approved` ([Events](events.md)).

#### Staged rollouts: canary and shadow

A staged rollout tries a version on part of an environment's traffic before it serves everyone. The live version
keeps serving the rest, so stopping a rollout needs no rollback.

- **Canary** sends a share of **new conversations** to the candidate: by default 5 %, then 25 %, 50 % and 100 %
  (`steps`). Who gets it is decided by the end user (the `user_id` you send, the person signed in, the share link
  visitor) when there is one, so a person keeps getting the same version; otherwise each new conversation is drawn
  on its own. A conversation stays on the version it started on while the rollout lasts. It covers every way in:
  the API, MCP and A2A, AG-UI, share links, apps, Slack and Teams, schedules, webhooks and bulk runs.
- **Shadow** runs a share of the live version's new conversations again on the candidate, with the same input, as
  **dry runs**: tools that change things are recorded, not called. Nobody sees a shadow run's answer; it sends no
  webhook, result message or Inbox item, and does not count against an end user's limits. Its cost is counted like
  any run's. Shadow runs are listed with the source *shadow*.

**In the editor:** open **Publish › Publish & API** and, under the environment's deployment, **Staged rollout**. Pick
a saved version that is not live there, **Canary** (with its steps, e.g. `5, 25, 50, 100`) or **Shadow** (with the
share of runs to mirror), and the rules below (an empty box turns that rule off), then **Start rollout**. While it
runs, the panel shows the candidate against the live version (finished runs, error rate, runs stopped by a guard,
mean online score, mean cost and time of a run) and whether a rule is broken, every 15 seconds. **Move to N %** goes to the next step; at the last
step (and for a shadow rollout) **Complete: release vX** asks first, then releases it. **Stop rollout** stops it, with
a reason. A rollout waiting for approval links to its release request in the Inbox, which says what approving it
starts (the mode, the steps or share, and the rules) rather than that the version goes live. Below, **Before** lists
the deployment's earlier rollouts and how each ended.

Through the API, start one with `POST /v1/deployments/{id}/rollout`, for example `{"version": "1.4.0", "mode": "canary", "steps": [5,
50, 100]}` or `{"version": "1.4.0", "mode": "shadow", "percent": 20}`. The candidate is checked like a promotion: the
environment's rule must allow promoting it, and the checklist and release gate must pass (an admin may override a
failed gate with a reason). Where the environment's rule asks for approvals, the rollout waits behind a release
request (*action: rollout*); approving it starts the rollout, and the approvals are kept on the release when it
completes. A request that is rejected, withdrawn or expires cancels the rollout.

- `POST …/rollout/advance` moves a canary to its next step. At the last step, and for a shadow rollout, it
  **completes** the rollout: the candidate is released to the environment (a promotion in its history) after the
  quick checks run once more.
- `POST …/rollout/abort` stops it. New conversations get the live version again; conversations that began on the
  candidate continue on the live version when it can resume them.
- `GET …/rollout` shows the latest rollout, with how the candidate compares with live now; `GET …/rollouts` lists
  them.

**Rules.** Every 30 seconds a server compares the candidate's runs since the rollout began with the live version's
since then: the error rate, the share of runs an organisation guard or safety block stopped, the online evaluators'
mean score ([Production](evaluation.md#production-online-evaluation)), and what a successful run costs and how long it
takes on average. Until the live version has `min_runs` runs (or `min_scores` scores) of its own since the rollout
began, its error rate, guard rate and score are taken from the week before. What a run costs and how long it takes is
not: a busy hour slows both versions, so these two rules wait for the live version's runs of the same time. Only a
canary at 100%, which leaves the live version no new conversations, is compared with the week before. Once the
candidate has
`min_runs` finished runs (default 20), it is **rolled back on its own** when:

| Rule | Default |
|---|---|
| `max_error_rate_increase`: its error rate is this much above live's | 0.05 (5 points) |
| `max_guard_block_rate_increase`: guards stop this much more of its runs | 0.05 |
| `max_score_drop`: its mean online score is this much lower, with `min_scores` (10) on each side | 0.1 |
| `max_cost_increase`: a successful run costs this share more on average (`0.5`: half as much again), with `min_runs` on each side | off |
| `max_latency_increase`: a successful run takes this share longer on average, from its start to its end (`1`: twice as long), with `min_runs` on each side | off |
| `abort_on_eval_alert` (canary): the candidate's own scores break an online evaluator's alert rules: below its floor while live is not, or further below live than it allows | on |

Only the candidate's own runs and scores count against it: a drift alert of the environment, which sees both versions
together, does not roll it back. The comparison shows the 95% interval of each rate, and `waiting_for` says when there
is too little data, for example *4 of 10 online scores of the candidate*. A canary does not move on by itself while it
waits for something; you can still move it on. The rules compare the rates themselves, so ask for enough runs: no
failure in 20 runs is still compatible with 1 in 6 failing.

While either version uses a model without a price, the cost rule cannot judge: the cost shows as "–", `waiting_for`
names the model, and a canary does not move on by itself. Give the model a price ([Models without a
price](models.md#models-without-a-price)); runs from before that still have no known cost, so the rule judges once
`min_runs` later ones are there. In a shadow rollout the candidate's tools that change things are not called,
so its runs may look faster than they will be.

Set a rule to `null` to turn it off. A rollback by a rule is in the audit log (`rollout_rolled_back`), sends the
`rollout.rolled_back` event, and for a high-risk system drafts an AI incident. With `advance_after_minutes`, a healthy
canary moves on to its next step by itself; it never completes by itself. Publishing, promoting or rolling back the
environment while a rollout runs ends it (`aborted`). Organisation webhooks receive `rollout.started`,
`rollout.advanced`, `rollout.completed`, `rollout.rolled_back` and `rollout.aborted` ([Events](events.md)).

### Deployment keys

A deployment can have several keys at once (up to 20 that work), each with a name and, if you like, an expiry, so
each caller can have its own and a key can be replaced without downtime. Only a fingerprint (SHA-256) of a key is
stored, and a key is shown once, when it is made. Builders manage them under the deployment in the Publish panel:
**API keys** lists the working keys (name, first characters, expiry, last use; **Show revoked and expired keys** adds
the others), **Add key** makes one with a name and an expiry (never, 30 days, 90 days or a year) and shows it once,
and **Revoke** stops one. **Rotate key** asks how many hours the current keys keep working (0 stops them at once) and
shows the new key. The same through the API:

| Request | Does |
|---|---|
| `GET /v1/deployments/{id}/keys` | The keys, newest first: name, first characters, who made it, when it expires, when it was last used (to the minute), and whether it was revoked. Never the key itself |
| `POST /v1/deployments/{id}/keys` with `{"name": "CI", "expires_in_days": 90}` | Another key next to the ones that work (`expires_in_days` left out: it never expires). The answer holds `api_key`, shown this once |
| `DELETE /v1/deployments/{id}/keys/{key id}` | Revoke the key: calls with it are refused at once, on every server |
| `POST /v1/deployments/{id}/rotate-key`, optionally with `{"overlap_hours": 24}` | A new key; the other keys stop working at once, or after the overlap (at most 720 hours) |

To replace a key without downtime: make a new one, move the callers to it, check that the old one's last use stops
moving, then revoke it (or rotate with an overlap, which does the same on a timer). A revoked or expired key gets
`401` with a message that says which. Making, revoking and rotating keys are in the audit log
(`create_deployment_key`, `revoke_deployment_key`, `rotate_key`) with the key's first characters, never the key.

### AI-system record

Each deployment keeps an **AI-system record**: the page an auditor, a risk owner or your AI inventory asks for
(ISO/IEC 42001, NIST AI 600-1, the EU AI Act's deployer duties; see
[AI-system inventory](security.md#ai-system-inventory)). People write a few fields, all optional:

| Field | What to write |
|---|---|
| Purpose | What the system is for, and what it must not be used for |
| Owner | The member who answers for it |
| Risk class | `minimal`, `limited` or `high`, with a rationale (required with a class): *high* is for decisions about people's access to work, credit, education, essential services or safety |
| Data categories | The kinds of data it handles, e.g. personal data, health data, financial data |
| End-user facing | Whether its end users are the public (customers, visitors) or only your own staff; for staff only, the share link's AI notice defaults to wording for colleagues (it is still shown) |
| Review date | When the record is next reviewed |
| Who its outputs affect, when and how often it is used, how people question a result, legal basis for personal data | What the [impact assessments](ai-act.md#impact-assessments-fria-and-dpia) (FRIA, DPIA) ask besides |

In the Publish panel, open **System record** under a deployment: builders fill in the fields and press **Save
record**; everyone sees its notes and a line summing up the evidence, and can **Download** it as Markdown or as an
HTML page (open it in a browser and print it to get a PDF), or draft a fundamental rights impact assessment (**Draft
FRIA**) or a data protection impact assessment (**Draft DPIA**) from it. A deployment marked high risk also keeps its
conversations at least 183 days and gets an AI incident register entry when something goes wrong: see
[High-risk AI systems and the AI Act](ai-act.md).

Everything else is read from what the server keeps, at the moment you open the record, so it never falls out of
date: the published version and what changed since the version before it; the models and their providers, and every
other service its runs send data to (app connectors, web APIs, remote agents, judge models, the trace export); its
tools, with the fingerprints of the app connector tools pinned at publish; its guardrails (safety steps, agent
add-ons, the budget) and the organisation's policies for its environment; where a person approves, and which steps
act outside without anyone approving; evaluation evidence (the release gate, the latest experiment and red-team run,
online evaluators' scores over 30 days); who published it, unpublished it and changed its record; its AI incidents;
and its retention and data handling.

The record also lists **notes**: reminders, never errors, of what an auditor would ask about. A deployment marked
high risk with no evaluation evidence, with no step that asks a person, or without an owner gets one; so does an
owner who left the organisation and a review date that passed. Publishing lists them in its checklist
(**system record**) and goes ahead, unless the organisation refuses high-risk releases with an incomplete record
([Refusing incomplete records](ai-act.md#refusing-incomplete-records)).

| Request | Does |
|---|---|
| `GET /v1/deployments/{id}/system-record` | The whole record as JSON (viewers and above) |
| `GET /v1/deployments/{id}/system-record/export?format=markdown` (or `html`) | The record as a document to hand an auditor or file in your AI inventory: Markdown, or an HTML page that prints as a PDF; `document=fria` or `document=dpia` drafts an impact assessment from it instead. Each download is in the audit log (`export_system_record`) |
| `PUT /v1/deployments/{id}/system-record` with `{"purpose": "…", "owner_id": "usr_…", "risk_class": "high", "risk_rationale": "…", "data_categories": ["personal data"], "end_user_facing": true, "review_date": "2027-05-01"}` | Replace the fields people write (builders and above); a field left out is cleared. Refused when the owner is not a member or a risk class has no rationale; lowering the risk class, or clearing it, needs an admin (**Manage policies**) |

Changing the record is in the audit log (`update_system_record`, with the risk class, the one before when it changed,
the owner and the review date) and is
forwarded as a security event.

### Sign-in with OAuth

A deployment can also let people sign in with your identity provider instead of sharing a key: its
[MCP server and A2A agent](agents-and-connectors.md#call-a-workflow-from-other-agents), its
[AG-UI endpoint](#connect-a-copilotkit-style-front-end-ag-ui) and its [deployment API](#call-a-deployment)
(`runs/wait` and the others). It is **off** until a builder turns it on for a deployment; the deployment's keys keep
working beside it. With it on:

- **Clients find where to sign in on their own.** A call without a token, or with one that is not accepted, answers
  `401` with `WWW-Authenticate: Bearer resource_metadata="…", scope="…"`. That address is the endpoint's protected
  resource metadata (RFC 9728), which names the **authorization server**: the issuer you set for the deployment, or
  else the one people sign in to AgentCanvas with (`AGENTCANVAS_OIDC_ISSUER`). Clients that follow the MCP
  authorization spec (Claude, ChatGPT, VS Code and others) then sign the person in and call with
  `Authorization: Bearer <access token>`.
- **Only tokens for this endpoint work.** The token must be a JWT signed with a key the issuer publishes (its
  discovery document's `jwks_uri`), from that issuer, not expired, and for this endpoint: its audience (`aud`) is the
  endpoint's address, as clients ask for it with RFC 8707's `resource`, or the **audience** you set for the
  deployment. A token issued for another server is refused, and so is one endpoint's token on another. The addresses:

  | Endpoint | Its address (the token's audience) |
  |---|---|
  | MCP server | `https://<your AgentCanvas>/api/v1/deployments/<id>/mcp` |
  | A2A agent | `…/v1/deployments/<id>/a2a` |
  | AG-UI | `…/v1/deployments/<id>/ag-ui` |
  | Deployment API (`runs/wait`, `runs`, `runs/stream`, `runs/{run_id}`, `cancel`, `feedback`, `threads/…/resume`, `files`, `end-users/…`) | `…/v1/deployments/<id>`: one address for all of them |

- **Scopes.** A token without every **scope** the deployment requires (by default `agentcanvas:deployment:run`;
  `scope` or `scp` claims both count) gets `403` with `error="insufficient_scope"`. Reading through the deployment
  API (`GET …/runs/{run_id}` and `end-users/export`) also takes `agentcanvas:deployment:read` alone, so a client that
  only shows results can be given just that.
- **Every person is their own end user.** The token's subject becomes the run's `user_id`, written
  `oidc:<issuer>:<subject>` (a `user_id` in the request, or AG-UI's `forwardedProps.user_id`, is ignored): their
  memories are their own, and they can continue, read, stop and rate only the conversations, runs and tasks they
  started (another person's answers `404`, like an unknown one; an AG-UI `threadId` of another person's is "taken",
  `409`). The files they upload are theirs too: another person's run cannot use them. `end-users/export` and
  `end-users/erase` with no `user_id` give or erase their own data, and they may name no one else (`403`). A
  deployment key acts for your own systems as before: it can continue, read and erase any of the deployment's
  conversations and end users, so give keys only to your own back end.
- **Callbacks need a key.** A run started with a token cannot ask for a `callback_url` (`422`): callbacks are signed
  with the deployment's secret, which your own systems trust. Read the result with `GET …/runs/{run_id}`.

Builders turn it on under the deployment in the Publish panel: **Sign-in with OAuth** takes the issuer
(empty: the one people sign in to AgentCanvas with), an optional audience and the required scopes, and **Turn on**
checks the issuer and shows the addresses to register with your identity provider; **Turn off** goes back to keys
only. The **Use from other agents** panel then says that clients which support sign-in need only the address. The
same through the API:

| Request | Does |
|---|---|
| `GET /v1/deployments/{id}/oauth` | Whether it is on, the issuer tokens must come from, the audience and scopes, and the addresses of the endpoints and the deployment API with their metadata addresses (what your identity provider needs to know) |
| `PUT /v1/deployments/{id}/oauth` with `{"enabled": true}` | Turn it on with the server's sign-in issuer and the default scope. Optional: `"issuer": "https://login.example.com/…"` (another authorization server), `"audience": "api://agentcanvas"` (for identity providers that issue tokens for a fixed audience rather than an address, such as Microsoft Entra ID or an Okta authorization server), `"scopes": ["…"]` (every one required; `[]` for none) |
| `PUT /v1/deployments/{id}/oauth` with `{"enabled": false}` | Turn it off: only the keys work again |

Turning it on loads the issuer's signing keys at once, so a wrong address is told then (`502`); the issuer must be an
`https://` address, and on the hosted edition a public one. In staging and production `AGENTCANVAS_PUBLIC_URL` must be
set: tokens are bound to the endpoint's public address, which must not come from what a caller sends. Changes are in
the audit log (`put_deployment_oauth`, forwarded as a security event), and each signed-in call's entry names its end
user. **Unpublish** turns sign-in off with the keys; publishing again does not turn it back on.

Each server keeps an issuer's keys for `AGENTCANVAS_OIDC_JWKS_CACHE_S` (one hour), and loads them again at once when a
token is signed with a key it has not seen (the issuer rotated its keys). Register the endpoint with your identity
provider as an API (resource) whose identifier is the endpoint's address or your audience, with the scope the
deployment requires; the web server serves the metadata at `/.well-known/oauth-protected-resource/api/v1/deployments/…`
(a proxy in front of it must pass that path on). The deployment API's metadata is the deployment's own
(`…/oauth-protected-resource/api/v1/deployments/<id>`), and lists `agentcanvas:deployment:read` beside the required
scopes.

**Enterprise-Managed Authorization.** With MCP's enterprise-managed authorization extension (Identity Assertion
Authorization Grant, ID-JAG), the organisation's identity provider decides which agents its people may connect,
and the client trades the person's sign-in for an access token without a consent screen. Nothing is needed on the
AgentCanvas side: the token comes from your identity provider and is checked like any other, so name that identity
provider as the deployment's issuer.

### Limits for each end user

A deployment's rate limit is shared by everyone who calls it, so one heavy user of a public assistant could use up
what all the others have. Under **Limits for each end user** (Publish, under each deployment; builders), set what each
end user may use:

| Limit | Counts |
|---|---|
| **Calls a minute** | calls that start or continue a run, in one-minute windows |
| **Runs a day** | runs started since midnight UTC |
| **USD a day** | what their runs spent since midnight UTC (a run still going counts what it had spent when it last saved) |

An end user is the `user_id` a caller passes to the API (or AG-UI's `forwardedProps.user_id`), the person signed in
with [OAuth](#sign-in-with-oauth), the end user of the conversation a call continues, or a [share link](#share-as-an-app-or-a-chat-widget)
visitor. A call over a limit is refused with `429` and `Retry-After` before its run starts, and `limit` says which
(`enduser:runs_per_day`, …). Calls that name no end user count only against the deployment's own limits, so pass a
`user_id` for each of your users. A share link visitor who clears their browser's storage starts again as a new
visitor; the link's limit for each network address still holds. `GET` and `PUT /v1/deployments/{id}/limits` read and
set the three limits (every field; `null` is no limit).

**Runs at once** in the same panel is for everyone together: the most of the deployment's runs that go at once
(`GET` and `PUT /v1/deployments/{id}/run-limit`; empty is no limit of its own). More wait in the run queue, and the
project's and the organisation's limits still hold ([Settings](settings.md)).

## Call a deployment

```bash
curl -X POST http://localhost:8000/v1/deployments/<deployment id>/runs/wait \
  -H "Authorization: Bearer <api key>" \
  -H "Content-Type: application/json" \
  -d '{"input": {"messages": [{"role": "user", "content": "Hello"}]}}'
```

The answer:

```json
{"run_id": "run_…", "thread_id": "th_…", "status": "success",
 "output": {"messages": [ … ]}, "interrupts": [], "error": null,
 "generated_by": {"kind": "ai", "models": ["anthropic:claude-sonnet-4-6"]}}
```

**AI-generated output is marked.** Every run answer of a deployment (`runs/wait`, `runs/stream`, `resume`, MCP
`tools/call`, A2A `message/send` and `SendMessage`, AG-UI, and the share-link chat) has the response header
`X-AI-Generated: true`. API results and the stream's `RUN_FINISHED` event also carry `generated_by`: `kind` is always
`"ai"`, and `models` lists the models that answered in the run, in the order they first answered (empty when the run
called no model). Keep the mark with the content when you pass it on, so your own systems and your users can tell it
was generated by AI ([EU AI Act](security.md#eu-ai-act)).

| Endpoint | Use |
|---|---|
| `POST /v1/deployments/{id}/runs/wait` | Run and wait for the result. |
| `POST /v1/deployments/{id}/runs` | Start a run and answer at once (`202`, `"status": "running"`); read the result later. |
| `GET /v1/deployments/{id}/runs/{run_id}` | A run's status, and once it ended its `output`, `interrupts` or `error`. The error says what kind it was (`the run failed (ValueError)`, a limit that was reached), not a step's own words: those are on the run's page, for your organisation's members. |
| `POST /v1/deployments/{id}/runs/{run_id}/cancel` | Stop a run: `{"cancelled": true, "pending": false}`, or `"pending": true` when it runs on another server, which stops it within a few seconds. |
| `POST /v1/deployments/{id}/runs/stream` | Run and receive Server-Sent Events as it goes. When a safety block in the workflow or an [organisation guard](accounts.md#organisation-guards) on answers covers the run, the stream carries the steps (without their data) and the checked result at the end, never text written before the checks. At a pause it names the pause, and what it asks comes with the last event; `output` is empty there unless an organisation guard checked it. An error says what failed without quoting the run's text. |
| `POST /v1/deployments/{id}/threads/{thread_id}/resume` | Answer a pause: body `{"value": true}`, plus `interrupt_id` naming the pause. You may leave the id out while only one pause waits; with several waiting the call is refused with `409` and the waiting ids in `pending` ([Several pauses at once](run-and-debug.md#several-pauses-at-once)). A step that names who decides it answers `403` unless it lets the caller answer too ([Who may decide](run-and-debug.md#who-may-decide)); it waits in the Inbox instead. The MCP `answer` tool and an A2A reply are refused the same way, and the paused run's MCP result or A2A task says that a person decides it in AgentCanvas instead of asking the caller to answer. |
| `POST /v1/deployments/{id}/ag-ui` | Run for an AG-UI front end (CopilotKit and others): an AG-UI `RunAgentInput` in, AG-UI events out. See [Connect a CopilotKit-style front end](#connect-a-copilotkit-style-front-end-ag-ui). |
| `POST /v1/deployments/{id}/runs/{run_id}/feedback` | Send `{"rating": "up" \| "down", "comment": "…"}`. |
| `POST /v1/deployments/{id}/end-users/export` | One of your end users' data as JSON: body `{"user_id": "…"}`. Their conversations on this deployment (each run's input, answer and steps), long-term memories and the names and sizes of the files their runs used. A person [signed in with OAuth](#sign-in-with-oauth) sends `{}` and gets their own. |
| `POST /v1/deployments/{id}/end-users/erase` | Erase one of your end users: body `{"user_id": "…"}`, the id you sent with their runs. Their conversations on this deployment, long-term memories and the files their runs used are deleted; the answer gives the counts. A person signed in with OAuth sends `{}` and erases their own. |

Request fields: `input` (the workflow's input channels), `thread_id` (continue a conversation), `context`, and
`user_id` (your end user: their memories are kept apart, and a conversation remembers whose it is, so you can
erase it on their request). When `status` is `interrupted`, `interrupts` says what the
run is waiting for, and `output` is what the steps have written so far. It is empty (`null`) while a safety block in
the workflow still has to check it and no organisation guard did, streamed or not. When the organisation has a runs-at-once limit and it is reached, a run waits for a free slot
first (see [Settings](settings.md)), and the wait counts towards `runs/wait`'s 5 minutes (after them it answers
`"status": "running"`); a run that waits too long for its slot ends with an error whose code is `queue_timeout`.

### Long runs: start now, read the result later

A run that may take longer than 5 minutes, or wait in the run queue, is better started with `POST …/runs`, which
answers at once with the `run_id` (and its address in the `Location` header). Ask
`GET /v1/deployments/{id}/runs/{run_id}` every few seconds: it says `running` while the run works or waits for a
slot, then gives the same answer `runs/wait` would have. Any API server answers, also after the one that ran it
restarted: a finished run's result is kept with the run, for as long as the organisation keeps conversations. A
run that a server restart stopped is continued by another server, and the `GET` answers with the run that continues
it (its own `run_id`). A run that paused for a person or at a Wait step stays `interrupted`: once someone answers (in
the Inbox, by a link, in Slack) or the time comes, the conversation goes on as another run, and the `GET` names it in
`continued_as`, with its state in `continued_status`. Read that run for the final output. Only runs of the deployment whose key you send are found (signed in with OAuth, only your
own); any other id answers `404`.

### Be called back when a run ends

Instead of asking, a caller can be told: add `"callback_url": "https://…"` to the run request (`runs`, `runs/wait`,
`runs/stream`, or a `resume`). When the run ends (finished, paused for a person, failed or stopped), AgentCanvas
sends that address a `POST` with the run's result as `GET …/runs/{run_id}` gives it, plus `"type": "run.finished"`
and `deployment_id`:

```json
{"type": "run.finished", "deployment_id": "dep_…", "run_id": "run_…", "thread_id": "th_…",
 "status": "success", "output": {…}, "interrupts": [], "error": null}
```

A run that pauses calls back with `"status": "interrupted"`. When its pause is answered later, the run that goes on
calls back at the same address once it ends, with its own `run_id`, the same `thread_id`, and `first_run_id`, the run
you started; when that one pauses too, again. If you answer the pause yourself with `resume`, its answer is the
result: a callback comes only when you name a `callback_url` there too.

- **First create the deployment's callback secret:** **Callback secret** next to the deployment under **Publish ›
  Publish & API** (or `POST /v1/deployments/{id}/callback-secret`, as a builder). It is shown once; creating a new one replaces
  it at once, also for callbacks not sent yet. A run that asks for a callback before the deployment has a secret is
  refused (`422`).
- **Check the signature** before you trust a callback, exactly as for [incoming webhooks](#triggers):
  `X-AgentCanvas-Signature` is `sha256=` and the hex HMAC-SHA256, keyed with the callback secret, of the
  `X-AgentCanvas-Timestamp` value, a `.` and the raw body. Refuse a timestamp more than 5 minutes old. `verify_webhook` in the
  [client libraries](clients.md) checks both.
- **Only `https://` addresses** are accepted, never a link-local or cloud metadata address, and on the hosted
  edition only public ones (checked again on every delivery).
- **At least once:** an answer other than `2xx` (or none within 10 seconds) is tried again after about 30 seconds,
  1.5 minutes, 4.5 minutes and so on, up to an hour apart, 8 times in all (about 3 hours). The same callback can
  arrive twice: `X-AgentCanvas-Delivery` (the run id) tells repeats apart. Redirects are not followed.
- Builders see each run's callback (sent, still being tried, or given up, with the receiver's last answer) in
  `GET /v1/runs/{run_id}` under `callback`.

### Connect a CopilotKit-style front end (AG-UI)

`POST /v1/deployments/{id}/ag-ui` speaks [AG-UI](https://docs.ag-ui.com) 1.0, the protocol that CopilotKit and
other agent front ends use to talk to an agent. The request is an AG-UI `RunAgentInput`, sent with the deployment's
key (or, with [sign-in](#sign-in-with-oauth) on, a person's access token for the endpoint's address); the answer is a
stream of AG-UI events (Server-Sent Events). It runs the published version like any other
deployment call: the run shows in **Runs**, counts for rate limits, spending caps and online evaluators, and is
marked as AI-generated (`X-AI-Generated`, and `generated_by` in `RUN_FINISHED`'s `metadata.agentcanvas`).

Keep the key on your server: point CopilotKit's runtime (or your own backend) at the endpoint with an AG-UI
`HttpAgent`, and let the browser talk to your backend, never to AgentCanvas with the key.

```ts
import { HttpAgent } from "@ag-ui/client";

const agent = new HttpAgent({
  url: "https://agentcanvas.example.com/api/v1/deployments/<deployment id>/ag-ui",
  headers: { Authorization: `Bearer ${process.env.AGENTCANVAS_KEY}` },
});
// CopilotKit: new CopilotRuntime({ agents: { support: agent } })
```

**What goes in.**

- `threadId` is the conversation. A new id (1-128 letters, digits, `.`, `_`, `:` or `-`) starts one, an id this
  deployment already used continues it. An id taken by another conversation is refused (`409`), without saying
  whose; start with another id.
- `messages`: a chat workflow (one whose input is a message list) gets the whole conversation the first time, then
  only the new user messages (the thread keeps the rest). Any other workflow gets the newest user message in its
  text input (the one a share link would use). Only the text of a message is taken for now, not images or files.
- `state` sets the workflow's other input fields (unknown names are ignored).
- `tools` are tools your front end runs itself, for example in the person's browser. Every **AI Agent** and **Deep
  Agent** block of the workflow is offered them beside its own tools (its own tool of the same name wins). When the
  model calls one, the run ends as a success with the call in `pendingToolCallIds`; your front end runs the tool and
  sends the result as a tool message (`role: "tool"`, the call's `toolCallId`) on the next run of the thread, which
  continues the agent with it. CopilotKit's front-end actions do this for you. When the model calls several at once,
  answer them all in the same request. A tool call nobody answers expires like an approval
  (`AGENTCANVAS_APPROVAL_EXPIRY_DAYS`, 90 days), and the conversation then takes new messages again. Tools need the
  LangGraph framework; on another framework they are not offered and the stream carries a `CUSTOM` `ac.warning`.
- `context` entries are shown to the agents as information from your application (data, not instructions).
- `forwardedProps` may carry `user_id` (your end user, as in the deployment API's `user_id`) and `metadata` (run
  labels, up to 20 strings). Anything else in it is ignored.

**What comes out.** `RUN_STARTED` (with `protocolVersion` `1.0`; `metadata.agentcanvas.run_id` is the run's id in
AgentCanvas, also in the `x-run-id` header), then:

| Events | From |
|---|---|
| `STEP_STARTED` / `STEP_FINISHED` | each step of the workflow |
| `TEXT_MESSAGE_START` / `CONTENT` / `END` | each reply of the AI steps that give the answer (those that end the run), as the model writes it, or in one piece when it does not stream. A workflow with a safety block, or a run an organisation guard on answers covers, streams nothing (no state updates either) and sends its final, checked answer as one message at the end; so does a workflow without AI steps |
| `TOOL_CALL_START` / `ARGS` / `END` / `RESULT` | the tool calls of those steps, and the calls of your front-end tools (without a result: yours to give) |
| `REASONING_*` | the model's thinking, when it streams it |
| `STATE_SNAPSHOT` / `STATE_DELTA` | the workflow's input and output fields (never its private ones, nor the message list, which comes as messages) |
| `CUSTOM` | warnings, a wait for a run slot (`ac.queued`) and your workflow's own custom events |
| `RUN_FINISHED` / `RUN_ERROR` | the end: the run's output (minus the messages) in `result`, the tokens used per model in `usage` |

**Pauses.** When the run pauses for a person (an approval, a question, a tool approval), `RUN_FINISHED` has the
`interrupt` outcome with one interrupt per pause: `id`, `reason` (`approval`, `tool_approval` or `input`), a
`message` for the person and a `responseSchema` for the answer. Continue the thread with a `resume` entry for every
interrupt (all of them in one request: one left out is refused with `422`, and a new message is refused while the
run waits):

```json
{"threadId": "th-42", "runId": "r-2", "messages": [],
 "resume": [{"interruptId": "<id>", "status": "resolved", "payload": {"approve": true, "comment": "ok"}}]}
```

An approval takes `{"approve": true | false}` (or just `true` / `false`); `status: "cancelled"` rejects it. A
question takes its answer (`{"answer": "…"}`, or the form's fields when it asks for several). A step that names who
decides it is refused (`403`) unless it lets the caller answer too ([Who may decide](run-and-debug.md#who-may-decide));
its interrupt says so (`metadata.agentcanvas.decided_in_agentcanvas`), and a person decides it in the Inbox. Every
answer given here is in the audit log (action `api_ag_ui`, the interrupt ids and a fingerprint of the answers); plain
runs are not, like the other run calls.

Through the web server (production setups) the same paths are under `/api/`. The public API is rate-limited per
key, per webhook and per project (`429` with `Retry-After` when exceeded). Errors, versioning and where to get the
full OpenAPI document (production included): [API conventions](api.md); every endpoint:
[API reference](api-reference/index.md); whole tasks in code: the [cookbook](cookbook.md).

## Share as an app or a chat widget

Once a workflow is published, people who are not developers can use it from a link. Under **Publish › Share & embed**,
open **Share as an app or a chat widget** under the deployment. (For your own colleagues, **An app for your
colleagues** above it lists it in their Apps gallery, as a form or a chat: see [Apps](apps.md). When that app is a
form, the share link shows the same form instead of a chat.) To answer people in Slack or Microsoft Teams instead, see [Talk to a deployment from Slack or Teams](channels.md).

1. Tick **Anyone with the link can chat with this deployment**. Sharing starts switched off.
2. Give the page a **Title**, a **Greeting** (the first thing visitors read) and up to six **Suggested questions**
   (one per line; visitors click one to start). Press **Save**.
   The **AI notice** under the messages tells visitors they are chatting with an AI: by default *You are chatting
   with an AI assistant. Answers can be wrong.*, or, when the deployment's [AI-system record](#ai-system-record) says
   its end users are only your own staff, *You are using an AI assistant. Answers can be wrong: check them before you
   rely on them.* It is always shown, on the page and in the chat widget. You can reword it (up to 200 characters,
   for example in your visitors' language) but not remove it; the audit log keeps each wording you save.
3. **Copy link** and send it to people, or **Open the page** to try it yourself. The page works on phones and
   follows the visitor's light or dark setting. Each message, the greeting and the message box take the direction
   of their own text, so Arabic or Hebrew reads right to left. The page's own buttons and notes are in the language
   your organisation chose for its public pages, or the visitor's (English or German;
   [Languages](settings.md#languages)); what you write yourself, such as the greeting, is shown as you wrote it.

Visitors need no account. Each message they send runs the published version, and the answer streams in as it is
written (when the workflow has a safety block, the answer appears once it has passed the checks). **New
conversation** starts over. Thumbs up and down go to the run's feedback, like feedback sent through the API (a
thumbs-down can put the run in an annotation queue). If the workflow asks a question, the visitor answers it in the
chat. Approvals are not the visitor's to give: the chat says the conversation waits for approval, and it waits in
your inbox. Nor is a question whose step names who answers it, unless that step lets the caller answer too. A run
that reaches a [Wait](widgets.md#wait) step tells the visitor it does the rest on its own later; that part does not
appear in the chat (read it on the Runs page). Each visitor's address has its own rate limit (`AGENTCANVAS_RATE_LIMIT_PER_SHARE_CLIENT`, 30 a minute by default; an IPv6 address counts with its whole /64), and a link's visitors together use at most half of the deployment's and the project's limits, so callers with the deployment's key always have the other half.

**Files.** When the published version has a *file* or *image* input ([File and image fields](canvas.md#file-and-image-fields)),
the chat page shows an **Attach a file** box above the message line (drag and drop works too; an image shows a
preview). The visitor can send a file with or without a message. Files are limited like uploads in the editor
(10 MB, images, PDF, Word and text files, or only images when the input says so), belong to the visitor who sent them
(at most 30 per link), and are kept as long as conversations. One network keeps at most 50 MB of files on a link, and
a link's visitors together at most a quarter of the project's file space. Nobody can download them through the link.

**Voice.** Tick **Visitors may speak their messages and hear the answers read aloud** to add two buttons to the
page and the widget: a microphone beside the message box, and **Read answers aloud** at the top. Both are off until
you tick the box, and nothing changes for links you leave alone.

- Speaking puts what the visitor said in the message box, after anything they typed; they still press **Send**, so
  they can correct it first. The browser asks for the microphone the first time.
- Reading aloud reads each new answer (and each question the workflow asks), without Markdown marks or link
  addresses, while the visitor has it on. **Read answers aloud** again stops it.
- Both use the visitor's own browser, so support varies. Speaking works in Chrome, Edge and Safari but not in
  Firefox; there the microphone button is not shown. Those browsers may send the recording to their maker's speech
  service (Google's, Apple's) to turn it into text, so tell visitors if that matters to them. Reading aloud works in
  every current browser and stays on the device. AgentCanvas only ever receives the text.
- In the chat widget the frame may ask for the microphone; add `data-voice="off"` to the script tag to stop that on
  your site. A page whose own `Permissions-Policy` header forbids the microphone stops it too.

**Put a chat button on your website.** Paste the snippet shown under **Chat widget** before `</body>` on any page:

```html
<script src="https://your-agentcanvas.example.com/widget.js" data-share="sh_…" async></script>
```

A round chat button appears in the bottom-right corner; it opens the same chat in a small panel, with the link's AI
notice under the message box. Optional attributes: `data-label` (the button's name, shown on hover and read by screen
readers; default *AI assistant*), `data-position="left"`, `data-color` (any CSS colour) and `data-voice="off"`
(never let the chat use the microphone, see **Voice** above).

**Talk to the widget from your page.** The widget takes commands and reports what happens with `window.postMessage`,
so your page can open the chat from its own button, start it with a question, or react to an answer. Every message
is an object with `agentcanvas: 1` and a `type`; post to your own window (`location.origin`):

| You send | What happens |
|---|---|
| `{ agentcanvas: 1, type: "open" }` (optional `text`) | Opens the chat (and puts `text` in the message box) |
| `{ agentcanvas: 1, type: "close" }` | Closes it |
| `{ agentcanvas: 1, type: "prefill", text: "…" }` | Opens the chat and puts `text` in the message box; the visitor still presses Send |

| You receive | When |
|---|---|
| `{ agentcanvas: 1, type: "ready" }` | The chat page has loaded (after the first open) |
| `{ agentcanvas: 1, type: "reply", text, runId, threadId, question }` | An answer arrived (`question: true`: the assistant asks the visitor something) |
| `{ agentcanvas: 1, type: "opened" }` / `"closed"` | The chat was opened or closed, by a visitor (the button, or Escape, also inside the chat) or by a command |

```html
<button id="help">Ask about my order</button>
<script>
  document.getElementById("help").onclick = () =>
    window.postMessage({ agentcanvas: 1, type: "prefill", text: "Where is my order?" }, location.origin);

  window.addEventListener("message", (e) => {
    if (e.source !== window || e.origin !== location.origin || e.data?.agentcanvas !== 1) return; // only the widget
    if (e.data.type === "reply") console.log("The assistant said:", e.data.text);
  });
</script>
```

Check `event.source` and `event.origin` as above: other frames on your page can post messages too. The widget acts only
on commands from its own page, never from another frame. Inside the chat frame, **Sites that may show the chat widget**
(below) decide who may talk to it: a `prefill` from a site that is not on your list is ignored, and the chat page
sends its events only to a site on the list. If you build the iframe yourself instead of using `widget.js`, send
`{ agentcanvas: 1, type: "prefill", text }` to the frame (`frame.contentWindow.postMessage(message, "<chat origin>")`)
and listen for the `ready`, `reply` and `escape` (the visitor pressed Escape: close your panel) messages from it; the
same rules apply.

**Which input gets the message.** The visitor's message goes to the workflow's text input: one named like
`message`, `question`, `query` or `input` if there is one, else a chat message list (`messages`), else its only
text input. The share box says which one it picked; when the workflow has more than one, choose another under
**Messages go to** (it is saved at once). The answer shown is the last assistant message, else an output
field such as `answer`, `reply` or `response`, else the only text output.

**Keep in mind.**

- The link is the key. Anyone who has it can chat, and their runs count against the deployment's usage limits.
  Share it only with the people it is meant for. The page never shows your workflow, its keys or its secrets.
- **New link** makes a new address. The old link stops working at once, and so do conversations started on it.
  Switching sharing off, or unpublishing the deployment, closes the page too. Unpublishing also revokes the link
  and ends its conversations, like the key: after publishing again, switch sharing on and hand out the new link.
- Visitors only ever see their own conversations. Each browser gets its own random visitor id; you see their runs
  in **Runs**, with the end user `share:<deployment>:<visitor>` (useful for per-user memory).
- **Sites that may show the chat widget.** Until you list any, every website can put the chat page in a frame (the
  widget works anywhere). List your sites (`https://www.example.com`, or `https://*.example.com` for all its
  subdomains) and only those sites, plus this app, can frame it; others see a blocked frame. The link itself still
  opens for anyone who has it.
- **Reloading keeps the conversation.** The chat page shows a visitor's latest conversation again after a reload and
  carries on in the same thread (a question the assistant was waiting on is still open). An answer still being
  written at the reload appears when it is ready (the page checks every 2 seconds, for up to 3 minutes); the checks
  leave a visitor who scrolled up to re-read where they are. It is kept on the server
  under the visitor's id, which their browser remembers, and goes when conversations expire (Settings › Organisation).
  **New conversation** closes it for good; a new link (**New link**) ends every saved conversation. A visitor who
  clears their browser data or uses another browser starts afresh; you still see the earlier runs in **Runs**.

## Triggers

Under **Publish › Triggers & schedules**:

- **+ Webhook** creates a web address other apps call (`POST`) to start a run. First choose **Who calls it**:
  - **Anyone with a secret address** (the default): for form tools and no-code apps that cannot sign their calls.
    The address, `…/v1/hooks/{trigger_id}/{token}`, is shown once, in full: the address itself is the key, so keep
    it like a password. **New secret address** makes another one and the old one stops working. The token is kept
    only as a fingerprint, and never written to the server's access logs.
  - **An app that signs its calls**: pick the app — GitHub, Stripe, Slack (Events API, slash commands,
    interactivity; Slack's URL check is answered for you), Shopify, Zendesk, Typeform, Twilio, Mailgun, SendGrid
    (signed Event Webhook), Postmark, or **Other app** for any app that signs with an HMAC header (you say the
    header, the hash, hex or base64, any prefix, and an optional timestamp header). The panel shows where to paste
    the address in that app. Some apps give you their secret (Stripe, Slack, Shopify, Zendesk, Twilio, Mailgun,
    SendGrid's verification key): paste it when you make the webhook, or later, once the app shows it; until then
    the webhook refuses every call. For GitHub, Typeform and Other app, AgentCanvas makes the secret and shows it
    once, to paste into the app. Postmark does not sign: it gets an address with a user name and password in it.
  - **My own code, signed the AgentCanvas way**: senders sign each request with header
    `X-AgentCanvas-Timestamp: <unix seconds>` and `X-AgentCanvas-Signature: sha256=<hex HMAC-SHA256 of
    "<timestamp>." + body>` using the trigger's secret. Requests older than five minutes are refused.

  Every refused call gets the same `401`, whatever the reason. A call sent again (a retry, a redelivery) never runs
  twice. An app from the list is told `200` with `{"duplicate": true}`, because it would take a refusal for a failure
  and send the call again; its calls are told apart by the app's own delivery id (GitHub, Shopify, Stripe's event
  id…) or their body, and remembered for four days, longer than any of them goes on trying. Everyone else, your own
  code included, is refused with `409`: the same delivery id within a day, or the same body within ten minutes (send
  an `Idempotency-Key` header to say two identical bodies are different calls). A call that starts a run is answered
  `202`; Mailgun and Postmark, which take nothing but `200` for received, get that. The body may be JSON or a form (`application/x-www-form-urlencoded`, or
  `multipart/form-data` as a Mailgun route or a form tool's upload sends it: its text fields are read as a form's,
  and each file is described by its name, kind and size).

  Without a mapping the request body is the input. To build the input from the body, press **Listen for a test
  delivery** and send a test from the app within ten minutes: that call is kept (encrypted, for a day) instead of
  run. **Map fields** then shows it as a tree: pick an input field, click the value that should fill it, and
  **Save mapping**. Each choice is kept as a template, e.g. `{"ticket": "{{ body.issue.title }}"}`; a template that
  is just one value keeps its type (a number stays a number). **Edit as text** writes templates by hand (`{{ body.x
  }} and {{ headers['x-github-event'] }}`).
- **Schedule** runs the workflow on a schedule: pick **Every few minutes**, **Every hour**, **Every day**, **Every
  weekday** or **Every week** and a time, or **Custom (cron)** and write a 5-field cron schedule (minute hour day
  month weekday, e.g. `*/5 9-17 * * 1-5` or `0 8 * * MON-FRI`; `@hourly`, `@daily`, `@weekly`, `@monthly` and
  `@yearly` work too). Below it the panel says what the schedule means and its next three runs; **+ Schedule** adds
  it, with a fixed **Input for each scheduled run**, asked for with the same form as the Run tab's (and filled with
  what you last tried there; **JSON** writes it out instead). **+ Schedule** stays off, and says why, until the
  schedule, its time zone and its input can all be read; a message confirms the schedule once it is added. Each schedule in the list shows its next runs, when it
  last ran and how that run ended. The schedule is read in the **time zone** next to it (an IANA name such as `Europe/Berlin`; the field
  starts with your browser's, and `UTC` is used when none is sent), so `0 8 * * *` stays 08:00 there through
  daylight saving changes. When the clocks go forward, a time that does not happen that day does not fire; when
  they go back, a set time in the repeated hour fires once (a schedule that runs every hour keeps running through
  both passes). Each scheduled minute fires once, however many API replicas run. When a scheduled run cannot
  start (its deployment was unpublished, a security check refused it), the trigger shows why and how many times in
  a row, until a run starts again. An occurrence missed while no server
  was running (a restart or an outage at that minute) fires once when one is back, if it is less than an hour old
  (the operator's `AGENTCANVAS_CRON_CATCHUP_S`); older ones are skipped, as is anything due while the trigger was
  switched off.

- **E-mail** starts a run for each e-mail that arrives. Choose where the mail comes from:
  - **A mailbox I connect (IMAP)**: pick a **Mailbox (IMAP)** connection ([Connections](actions.md#connections)) and
    a folder (`INBOX` by default). The trigger shows the mailbox's address to copy: send or forward mail there. Mail
    is read about once a minute (the operator's `AGENTCANVAS_MAIL_POLL_S`), starting with mail that arrives after
    the trigger is made, and left unread in the mailbox. If the mailbox cannot be read (a changed password), the
    trigger says so and tries again next minute without losing its place.
  - **A Mailgun route**, **SendGrid Inbound Parse** or **Postmark inbound**: the mail service receives the mail and
    posts it to the address the trigger shows (to copy into the service). Mailgun's posts are checked with its HTTP
    webhook signing key (paste it when you make the trigger, or later); SendGrid's address is secret (shown once);
    Postmark's address holds a user name and password (shown once).

  Each part of the e-mail that should fill an input field is picked from a list (**Message**, without the quoted
  replies below it; **Subject**; **Sender's address** or **name**; **Whole message text**; **Attachments**…), with
  a first guess from the field's name (a forwarded message is kept whole: only a reply's quoted text is cut);
  **Wait for a test e-mail** keeps the next e-mail to check the fields instead
  of running it. Without a choice the e-mail's own fields (`from`, `from_name`, `to`, `cc`, `subject`, `text`,
  `full_text`, `message_id`, `in_reply_to`, `date`, `attachments`) are the input. HTML mail is read as
  text: a table's cells are kept apart with `|`, and a link's address stands after its words.
  Attachments become files of the run (up to ten, of the kinds a run takes and at most the upload limit each;
  others are listed in `attachments_skipped`) when a field takes files. **Only from** keeps mail from other senders
  out (addresses or domains; a sender's address can be forged, so this is a filter, not a check of who sent it).
  The trigger lists the last ten e-mails of the past week that did not start a run, with the reason: automatic mail, a
  sender it does not take, too large, new runs on hold, or a run that could not start. Automatic mail (out-of-office replies, bounces, mailing lists and newsletters) never starts a run, and an e-mail
  seen before (the same `Message-ID`, within 30 days) runs once, however many servers read it.
- **Form** makes a public page, behind a link, that asks for the input fields you tick, by the labels you give
  them, with a title, a text above the fields, the button's text and what people see once it is sent. Under a field
  you can put a line for the person who fills it in (a data field's own description is your note, and stays out of
  the page), and say what a text field takes: a short answer (one line), an e-mail address (checked), a date
  (picked, and one that exists) or a longer text. A data field whose schema lists choices (`enum`) is a list to choose
  from, and one with `format: date` or `date-time` a date; another answer is refused, on an app's and a share link's form too.
  A run started over the API is not checked for this. Tick **Needed** for what must be filled in: a form sent without it is refused, saying which field. Each time it is sent a run starts. The link (`/f/…`) is shown to builders, with **Copy** and **Open**; **New link** stops the
  old one; **Edit the form** changes the page without changing the link. What is sent is read strictly: only the
  form's fields, each of its type; files are sent with the form. Each visitor may send it a few times a minute
  (the operator's `AGENTCANVAS_RATE_LIMIT_PER_FORM_CLIENT`); a form whose workflow's new runs are on hold says it
  is not taking answers. Do not ask for passwords or card numbers on a form.

  Tick **Give the visitor a page that says how it went** and whoever sends the form gets a private link
  (`/f/status#…`) that works for 30 days. The page says *still in progress*, *done*, *not accepted* (a person rejected
  it at an **Ask for approval** step) or *not finished*, and once it is done shows the output fields you tick under
  *Also show there*. Nothing is ticked to begin with: some outputs, such as a summary for the approver, are not for the
  visitor. The page never shows a reason, a step or a person, and a request that was not accepted shows no output.
  Nobody else gets the link, and it is shown once. Switching the page off, or deleting the form, closes the links
  given before. In the API: the answer to `POST /v1/forms/{token}` carries `status_token`, and `POST /v1/form-status`
  (`{"token": …}`) reads it.

- **When something happens in an app** starts a run for each new item in an app the organisation connected: a new
  e-mail in Gmail or Outlook, a new row in a Google Sheet, a new file in a Drive folder, a new issue in GitHub or
  Jira, a new contact or deal in HubSpot, a new record in Salesforce, a new incident in ServiceNow, a new ticket in
  Zendesk, a new message in a Slack channel. An admin first switches the app on and connects it
  for the organisation under **Settings › Connectors** ([Connectors](connectors/index.md)): the trigger always reads
  the app with that service connection, since no person starts its runs. Pick the app, the event, and the event's
  settings (the repository, the sheet, the channel…: **Choose…** lists what is in the app). **Choose what fills each field** shows an item as the app
  sends it: pick an input field and click the value that should fill it, as for webhooks; without a choice the item
  itself is the input.
  - When the organisation has [several connections](agents-and-connectors.md#several-connections-to-one-app) to the
    app, choose which one reads it. Changing it starts the trigger afresh.
  - **Check every minute** or **Instant (webhook)**: see [Instant app triggers](#instant-app-triggers).
  - The app is read about once a minute (the operator's `AGENTCANVAS_APP_TRIGGER_INTERVAL_S`), by one server at a
    time. **The first read starts nothing**: it notes where the app is, so only items that arrive after it start
    runs. Switching the trigger off and on again, or changing its settings, starts afresh the same way.
  - Each new item starts one run, oldest first, at most 25 each read (`AGENTCANVAS_APP_TRIGGER_MAX_ITEMS`; the rest
    come in the next reads), and never twice: its id is remembered for 30 days, however many servers read the app.
    Two items made in the same second both start their run. A read goes through up to ten pages of the app's list; if
    more than that arrived since the last read, the trigger says that the oldest were not read.
  - **Read now** reads the app at once (and keeps the newest item, encrypted, for a day, so its real fields can be
    picked). On a trigger that is switched off it only fetches that sample and starts nothing (**Fetch a sample**).
  - A run that cannot start is not lost: the item is tried again at the next read, and the trigger shows why (a
    refusal, such as an unpublished deployment or a policy, also goes to its "could not start" alerts). After five
    refused tries the item is skipped, so one item cannot hold back the rest. An item whose fields cannot fill the
    input is skipped and the trigger says so. While new runs are held, items are skipped, not failed.
  - If the organisation's connection stops working (the app refused it and renewing failed, or it was never
    made), the trigger **switches itself off** and says so, its "could not start" alerts go out, and the
    `trigger.disabled` event is sent. Connect the app again, then switch the trigger on. Other failures (the app
    answered with an error, too many requests, the app switched off by an admin) are shown on the trigger and the
    next read tries again.

  A workflow may write to the app that starts it. In Slack, what the app itself posted starts nothing. In the other apps
  a new item counts whoever made it: a workflow that a new issue starts, and that opens an issue in the same
  repository, starts itself again and again.

  A workflow with an AI step that an e-mail, form or app trigger starts reads text anyone can write. The trigger
  warns until the workflow checks its input with **Check for prompt injection** before the AI step reads it.

### Instant app triggers

GitHub (new issue), Slack (new message), Stripe (new customer, successful payment) and Zendesk (new ticket) can call
AgentCanvas the moment something happens. For these, **When something happens in an app** offers **Instant
(webhook)** beside **Check every minute**. The run gets the same fields either way, so a field mapping works for both.

1. Choose the app, the event and its settings, then **Instant (webhook)**, and make the trigger. Its address is
   shown; for GitHub its secret too, once.
2. In the app, add a webhook with that address, for the events the form names. AgentCanvas does not do this for you.
3. Slack, Stripe and Zendesk have a secret of their own: paste it under the trigger. Until then every call is
   refused. Slack checks the address as you save it there, so paste its signing secret first.

It is a webhook trigger, so everything about webhooks applies: the app's signature is checked before anything is
read, a delivery that comes twice is refused, and **Listen for a test delivery** works. It also differs in a few ways:

- Only the trigger's event starts a run, in the repository or channel you gave. Any other call is answered with
  `202` and `"ignored"`, so the app does not send it again.
- It needs no service connection, but the app must be switched on in **Settings › Connectors**. When an admin
  switches it off, calls are refused.
- An event the app fails to deliver is not looked for later. Where you cannot miss any, check every minute.
- Slack: edited and deleted messages, replies in a thread and what the app itself posted start nothing, as when the
  channel is read.

Through the API it is a webhook trigger with a `source`; `GET /v1/webhook-push-triggers` lists what can be instant:

```json
{"kind": "webhook", "config": {"auth": "preset", "preset": "github",
  "source": {"connector": "github", "trigger": "new_issue", "params": {"owner": "acme", "repo": "app"}},
  "input_mapping": {"question": "{{ body.title }}"}}}
```

#### What a trigger runs

A trigger runs its deployment's pinned version when it names an environment (`environment` or `deployment_id` in the
API), otherwise the draft: the panel warns when nothing is published, and marks each trigger that runs the draft, since
every edit changes what it runs. **Run prod v1.2.0 instead** on such a trigger binds it to that environment in one step.

A draft never passed a release gate, an approval or a policy for `prod`. So where the project has release rules (a
[release gate](evaluation.md#release-gates) on any of its workflows, or an environment whose
[release rules](#release-rules-and-approvals) ask for approvals, a promotion or no direct publishing), a new trigger,
or one switched on again, must name an environment: without one the answer is `422`, with the environments to choose
from. Triggers made before, or before the rule was, keep running as they did. They are listed for the whole
organisation under **Settings › Policies › Triggers that run a draft** (`GET /v1/org/draft-triggers`), with the same
button, and the Go-live checklist asks for them.

An admin chooses how strict the organisation is in **Settings › Organisation › Limits and policies › Triggers that run a
draft** (`draft_triggers`; the server's `AGENTCANVAS_DRAFT_TRIGGERS` is the least):

| Setting | New triggers on a draft | Those there are |
|---|---|---|
| `unless_rules` (the default) | allowed, unless the project has release rules | run |
| `no_new` | refused | run |
| `never` | refused | start nothing, and say why; event handlers too |

An event handler's `start_workflow` follows the same table. A handler that started drafts before the rule was there goes
on until its file is changed; a new or changed one names an environment, or the event ends with an error that says why.
Handlers are not in the list above: look for `start_workflow` in `events/`.

An organisation policy for the environment `draft` covers the runs of drafts ([Policies](accounts.md#policies)). For
starting workflows from your own domain events, see [Events](workspace.md#events).

## Results and alerts

Under **Publish › Results & alerts** you choose who hears about the workflow's runs, without code. Each schedule and
webhook in **Triggers & schedules** also has a **Then send the result to…** line that adds a rule for that trigger
only.

A rule says:

- **When**: *Every result* (each run that finished), *When it fails* (with the error, what it means and how to fix
  it), *When a schedule cannot start* (its deployment was unpublished, a spending cap was reached…) and *When it works
  again* (the first good run after a failure message). For failures you can wait for **2 or more in a row** before
  hearing about it. While a workflow keeps failing you hear again at most once an hour, not after every run.
- **Where**: **E-mail** (the server's mail server sends it to the addresses you list), **Slack** (paste an
  [incoming webhook](https://api.slack.com/messaging/webhooks) address), **Microsoft Teams** (paste the address of a
  Teams *Post to a channel when a webhook request is received* workflow; the message is an Adaptive Card) or a
  **Webhook** of your own (a signed JSON `POST`, below).
- **Which runs**: every unattended run of the workflow (its schedules, webhooks, event handlers and its published
  versions' API calls), or only one schedule's, webhook's or environment's. Runs you start in the editor, test
  cases and evaluations are never sent.
- **What to include**: the result's fields (all of them, or the ones you tick) and a line of your own at the top.
  Fields listed under the workflow's *never in a trace* setting are never sent: the message says they were left out.

**Send a test** sends a sample message at once and says whether it arrived. The list shows each rule's last message
and whether it was delivered. Slack, Teams and webhook addresses are stored encrypted and never shown again (only
their host); e-mail addresses are shown to the project's members.

Messages are queued when the run ends and sent at least once, by whichever server picks them up, and tried again for
about two hours if the destination does not answer. A webhook rule's `POST` carries
`{"type": "run.success" | "run.failure" | "run.could_not_start" | "run.recovery", "id", "workflow": {"id", "name"},
"run_id", "status", "started_by", "result": {field: text}, "error", "help": {"what", "fix"}, "failures_in_a_row",
"url"}`, signed like webhook triggers: `X-AgentCanvas-Signature: sha256=<hex HMAC-SHA256 of
"<X-AgentCanvas-Timestamp>." + body>` with the signing secret shown once when you save the rule.
`X-AgentCanvas-Delivery` stays the same on a retry. Private and internal addresses are refused unless the operator
sets `AGENTCANVAS_NOTIFY_ALLOW_PRIVATE=true`.

The API: `GET` and `PUT /v1/workflows/{id}/notify-rules` (the whole list; a rule sent with its `id` and no `url`
keeps its address), `POST /v1/workflows/{id}/notify-rules/test`. For organisation-wide events (every workflow's
failures, publishes, approvals) see [Event webhooks](events.md).
