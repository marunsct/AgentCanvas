# Settings and moving around

## The top bar

Every page has the same bar: the project you are working in (click it to switch to another project or, if you
build, make a new one), the pages (**Workflows**, **Playground**, **Live**, **Runs**, **Evaluation**, **Inbox** with the number of decisions waiting,
**Knowledge**, **Memory**, **Workspace**, **Events**), **Settings**, and your initial. Your initial opens a menu with
your email and role, the organisation (and, with Matura, a switch to your other organisations), the colour theme,
the **Language** (saved with your account; see [Languages](#languages)), **User guide** (this guide, inside the app, with a search) and **Sign out**. The workflow editor keeps its own bar of canvas tools and has the same menu at its right.

Links your role cannot use are not shown: viewers see no Playground, for example.

## Your workflows, Live and the Runs page

**Workflows** (Home) lists your workflows 25 to a page, newest change first: search by name, filter by when they
changed (last 7 days, last 30 days, older) and sort. Each row shows its **status** (*Draft*, *Live 1.2.0* — with
*· edited* when the draft has changes not yet published — or *Switched off*), its **last run** (outcome and when;
tests and experiments do not count) and its **triggers** (*Schedule*, *Webhook*; hover for the next run). Each row's
**⋯** menu renames, duplicates or deletes it (deleting asks first). Deleting a workflow, or its project, stops its
running conversations and deletes them with their saved state, so a new conversation that reuses one of their ids
starts empty. Below the list are the Copilot box and the template gallery; a project with fewer than three workflows
shows them first.

**Live** lists everything the project has [published](publish.md), scheduled or listening for webhooks, per
workflow: each deployment's version and its API, MCP and A2A addresses (with **Copy**) and its share link (builders
only), each schedule with its next and last run, each webhook's address, and the workflow's last run. **Open** goes to
the workflow, where the Versions tab changes them.

**Runs** lists the project's conversations, newest first: status (done, running, waiting for a person, failed),
which workflow, where it came from (**From**: the editor, the API, a trigger — a schedule or webhook —, an event
handler, a test, a share link, AG-UI, MCP or A2A; read from its first run, so a conversation a schedule started and a
person continued from the Inbox stays the trigger's), how long it took and what
it cost. Filter by status, workflow or when it started (last 24 hours, 7 or 30 days); open one to see it in the editor's timeline, or delete it. Builders can tick
conversations and add them to an [evaluation dataset](evaluation.md#datasets) as examples. The Inbox, Runs and a share page are laid out
for a phone (the rest of the app is a desktop tool; the editor is usable on a phone but not designed for it).

## Settings

**Settings** groups everything that is configured rather than built, by who it applies to. Sections your role
cannot change are shown read-only, with a sentence saying who can; sections your role cannot read are not listed. For
the Project sections that is your role in the project, which can differ from your role in the organisation
([Projects and their members](accounts.md#projects-and-their-members)); the person menu shows both when they differ.

| Section | What it holds | Who changes it |
|---|---|---|
| Project › **General** | The project's name and id; deleting the project with everything in it (you type its name to confirm; an organisation keeps at least one project). Below them, **The project as files**: download the project as a zip, or import one after seeing what it would change ([Projects as code](projects-as-code.md#in-the-app)) | organisation admins; importing files: builders |
| Project › **Models** | The project's model and its key (the first-run screen), and the [default model for each purpose](models.md#which-model-is-used-when-nothing-names-one): judges, simulated users, knowledge embeddings | builders |
| Project › **Copilot** | Whether the Copilot is on, its model (the project's, or a separate one with its own address and key), a model for questions, privacy, the project notes it always reads, its token limit | builders |
| Project › **Secrets** | API keys and passwords workflows use; values are write-only. A secret can have its own value in an environment ([A value per environment](workspace.md#a-value-per-environment)). Deleting one asks first | builders |
| Project › **Variables** | Plain settings that differ between environments (a CRM's address, a region), as a table with a column per environment; workflows use them as `{"$var": "NAME"}` ([Variables](workspace.md#variables)) | builders (everyone in the project sees them) |
| Project › **Prompts** | The project's [saved prompts](prompts.md): their versions, labels, the changes between versions and where each is used | builders (everyone in the project sees them) |
| Project › **Mailboxes and webhooks** | The project's connections: the mail servers Send email steps send through, how HTTP request steps sign in to a web service, and the Slack, Teams and webhook addresses Post message and Add row steps send to, each for every environment or one only; keys, passwords and addresses are write-only; **Test** tries one without sending ([Steps that act](actions.md#connections)) | builders (everyone in the project sees the list) |
| Project › **Sandbox** | Time and memory limits for workspace code, and the hosts it may reach, where the server can enforce that ([Workspace › Sandbox](workspace.md#sandbox)) | builders |
| Project › **Knowledge** | How new knowledge bases split their documents (by heading, paragraph, sentence or fixed windows; passage size; overlap). Existing knowledge bases keep their own ([Knowledge](knowledge.md#chunking-and-embeddings)) | builders |
| Project › **Observability** | Sending traces to Langfuse, Phoenix or any OpenTelemetry collector | organisation admins |
| Project › **Members** | The people and SCIM groups of this project, each with a role here; whether only they (and organisation admins) see it is the organisation's **Projects are private** setting ([Projects and their members](accounts.md#projects-and-their-members)) | the project's admins |
| Project › **Spending** | This project's [spending caps](#spending-caps) a day and a month, what it spent today and this month, and the organisation's caps that bind it too | the project's admins |
| Organisation › **General** | The organisation's name, how long conversations are kept (the server's default, a number of days, or forever), and the **Environments** workflows can be published to (publishing to a name not on the list is refused), with each environment's **Release rules**: approvals needed and who gives them, whether versions must be promoted from another environment, and when a request expires (see [Release rules and approvals](publish.md#release-rules-and-approvals)). Below it, **Limits and policies**: this organisation's own setting for local MCP servers, approving your own runs, run summary links for anyone, the four rate limits, how many runs may be in flight at once, the longest an API token may live, and how long the audit log and long-term memories are kept (see below). Last, **Stop all runs**: the kill switch for an emergency; every run in flight in the organisation stops within about 10 seconds on every server (runs waiting to be handed over, and runs paused at a [Wait](widgets.md#wait) step, are cancelled), with a reason kept in the audit log. Tick **Also hold new runs until released** to refuse new runs as well: until an admin presses **Release** beside the hold, every new run of the organisation is refused (`409`, problem type `runs-held`, with the reason), schedules and webhooks skip (the trigger shows `skipped: …`, which is not counted as a failure, and the `trigger.skipped` event is sent), and runs paused at a Wait step wait on. Other servers see a hold within 15 seconds. `POST /v1/org/runs/stop` takes the same `reason`, optionally a `deployment_id` or `workflow_id` to stop only those runs, and `hold: true` (with `hold_until` for a hold that ends by itself); `GET`, `POST` and `DELETE /v1/org/runs/holds` list, take and release holds without stopping anything. At the bottom, **The organisation's data**: export everything as a zip, and delete the organisation (below) | admins |
| Organisation › **Spending** | What the organisation's runs cost over a date range (the last 30 days to start with; **Last 7 / 30 / 90 days** buttons), in total and by project, by workflow, by person and by deployment, with runs, tokens, answers taken from the cache and answers from backup models. A person is whoever started the conversation; runs from deployments, schedules and events are listed as no person, and the deployment table shows which deployment (the workflow and its environment) they came through, with the rest listed as not through a deployment. Cost counts models with a price. What the Copilot, AI judges, knowledge rerankers outside runs (a search on the knowledge page) and dataset generation spent is listed apart, under **Outside runs** (it is not in the runs' total). Conversations deleted since (by hand or by the retention period) still count, by the hour their runs started. The same report is `GET /v1/org/spending?since=&until=`. Above it, **Spending caps**: one row for the organisation and one per project, each with its cap a day and a month (empty: no cap; **Save** on the row), how much of it is used today and this month, and below them the **Alert at** percent and the latest cap alerts (see [Spending caps](#spending-caps)) | admins |
| Organisation › **Security** | The **allowed networks** the organisation may be used from: sign-ins, API tokens, deployment keys, share links and SCIM ([Allowed networks](accounts.md#allowed-networks)); whether members must sign in with a second factor ([Multi-factor sign-in](accounts.md#multi-factor-sign-in)); whether **projects are private** (seen only by organisation admins and each project's own members, [Projects and their members](accounts.md#projects-and-their-members)); whether **those who build may not publish** ([Separation of duties](accounts.md#separation-of-duties)); the **encryption key** that wraps the organisation's data key: the server's, or a key of the organisation's own in AWS KMS, Google Cloud KMS, Azure Key Vault or Vault Transit, with **Wrap again** after a rotation ([Encryption](security.md#encryption)) | admins |
| Organisation › **Safety** | The organisation's **guards**: safety checks on every run they cover (what people send in, what the AI sends out, what tools give an agent and what steps bring in from outside, what knowledge searches find) that no workflow can leave out, each picked from lists, with **Try** to check a sample text; the **guard connections** to outside checking services (Presidio, Amazon Bedrock Guardrails, Azure AI Content Safety, your own), with **Test**; and **what the guards decided** this week, never the text they checked ([Organisation guards](accounts.md#organisation-guards)) | admins (everyone in the organisation sees it) |
| Organisation › **Models** | The organisation's model registry: every model with its price, retirement day and replacement, region and whether the provider keeps prompts; models of its own; **Approve** and **Block** (the same approved list Policies shows); how a model without a price is counted ([Your organisation's models](models.md#your-organisations-models-settings-models)) | admins (everyone in the organisation sees it) |
| Organisation › **Members**, **Policies**, **Audit log** | See [Organisations, roles and policies](accounts.md) | admins |
| Organisation › **AI incidents** | The organisation's AI incident register: incidents people wrote down, and drafts the server made when a high-risk system was rolled back, an online evaluator's alert opened or its guards blocked far more than usual ([The AI incident register](ai-act.md#the-ai-incident-register)) | admins (everyone in the organisation sees it) |
| Organisation › **Roles** | What each role may do; the ready-made auditor and publisher; the organisation's own roles ([Permissions and custom roles](accounts.md#permissions-and-custom-roles)) | everyone reads; who manages members defines |
| Organisation › **Service accounts** | Identities for CI and workloads that are not people: their role and limits, their tokens, and the identity providers (GitHub Actions, Kubernetes) whose tokens they trust ([Service accounts](accounts.md#service-accounts)) | admins |
| Organisation › **Notifications** | Who is told that an approval or a question waits in the Inbox ([Notifications](#approval-notifications)): e-mail to the people who may decide, a Slack or Teams channel, a signed webhook; and whether each project's weekly run digest goes there too. **Send a test** tries each one | admins |
| Organisation › **Business connectors** | The business apps (Slack, Gmail, Jira…) workflows can read from and act in: switching each on, what it needs, and connecting it ([Business connectors](agents-and-connectors.md#business-connectors)) | admins switch apps on; everyone connects their own account |
| Organisation › **Event webhooks** | Addresses of your own systems that get signed events as they happen (a run failed, a version was published, an approval waits…), with each delivery's log, **Send test** and **Send again** ([Event webhooks](events.md)) | admins |
| Organisation › **Server** | How this server is set up (sign-in, where workspace code runs, frameworks offered, limits, retention), each with the environment variable an operator sets it with. Read-only | admins can read |
| You › **Appearance** | Your colour theme, and whether the editor opens in Simple or Full mode (both saved with your account) | you |
| You › **Keyboard shortcuts** | Every shortcut of the editor and the canvas (Ctrl/⌘+K opens the command palette) | read only |
| You › **My notices** | Whether you get an e-mail when an approval or a question you may decide waits, whatever the organisation chose; and a line that says how the organisation tells people ([Approval notifications](#approval-notifications)) | you |
| You › **My app sign-ins** | The accounts you connected to business apps, and disconnecting them; an admin also enters the credentials some providers need ([App connectors](agents-and-connectors.md)) | you; credentials: admins |
| You › **Sessions** | Where you are signed in: each browser, when it was last used, and signing one or all others out ([Sessions](accounts.md#sessions)) | you |
| You › **API tokens** | Your personal tokens for scripts and the command line: each with a role, limits and an expiry, shown once when made ([API tokens](accounts.md#api-tokens)) | you |
| You › **Your data** | **Download my data**: what the organisation holds about you, as one JSON file ([Your data](security.md#your-data)) | you |
| You › **About** | The release the server runs and the commit its image was built from, and the same for the web app; quote them when you report a problem. If the two releases differ, reload the page; if they still differ, an upgrade is not finished. The same is `GET /v1/version` | everyone |

The addresses pages had before Settings existed (`/setup`, `/members`, `/audit`, `/policies`) still work and open
the matching section.

### What an organisation may override

The server's environment variable is the default for these, and for most of them the ceiling: the operator who
runs the server decides how much an organisation may ask of it.

| Setting | The organisation may | Never |
|---|---|---|
| Local MCP servers (`AGENTCANVAS_ALLOW_LOCAL_MCP`) | switch them off for itself | switch them on when the server has them off |
| Approving your own runs (`AGENTCANVAS_APPROVE_OWN_RUNS`, allowed by default) | switch it off: someone else must approve a run you started ([Run and debug](run-and-debug.md)) | switch it on when the server has it off |
| Run summary links for anyone (`AGENTCANVAS_PUBLIC_RUN_SUMMARIES`, allowed by default) | switch them off: nobody makes a [run summary](apps.md#share-a-runs-summary) link that opens without a sign-in, and those made before stop opening | switch them on when the server has them off |
| The four rate limits (`AGENTCANVAS_RATE_LIMIT_PER_DEPLOYMENT`, `_PER_WEBHOOK`, `_PER_PROJECT`, `_PER_SHARE_CLIENT`) | set a lower limit | set one above the server's (unless the server's is 0, no limit) |
| Runs at once (`AGENTCANVAS_MAX_CONCURRENT_RUNS`) | set a lower limit | set one above the server's (unless the server's is 0, no limit) |
| Longest API token lifetime (`AGENTCANVAS_MAX_TOKEN_DAYS`, in days) | set a shorter one: tokens then must expire within it | set one above the server's (unless the server's is 0, no limit) |
| Audit log kept (`AGENTCANVAS_AUDIT_RETENTION_DAYS`) | keep it longer, or forever | keep it shorter than the server does |
| Long-term memories kept (`AGENTCANVAS_MEMORY_RETENTION_DAYS`) | choose any number of days, or forever | |
| Spending caps a day and a month (`AGENTCANVAS_MAX_COST_USD_DAY`, `_MONTH`, in USD; no cap by default) | set a lower cap, or one when the server has none | set one above the server's |
| Cap alert share (`AGENTCANVAS_COST_WARN_PERCENT`, 80) | choose any percent from 1 to 100 | |
| Reads in the audit log (`AGENTCANVAS_AUDIT_READS`, off) | record more: sensitive reads, or every read ([Audit log](security.md#audit-log)) | record fewer than the server does |
| Approval links in messages (`AGENTCANVAS_APPROVAL_LINKS`, `decide`) | be stricter: links that only open the Inbox, or none ([Approve and Deny in messages](#approval-notifications)) | be looser than the server is |
| Triggers that run a draft (`AGENTCANVAS_DRAFT_TRIGGERS`, `unless_rules`) | be stricter: no new ones, or none at all ([What a trigger runs](publish.md#what-a-trigger-runs)) | be looser than the server is |
| Encrypt run content (`AGENTCANVAS_ENCRYPT_RUN_CONTENT`, off) | switch it on: runs' inputs, answers, events, approvals and transcripts are stored encrypted with the organisation's key ([Encryption](security.md#encryption)) | switch it off when the server has it on |
| High-risk releases need a complete record (`AGENTCANVAS_COMPLETE_HIGH_RISK_RECORDS`, off) | switch it on: publishing or promoting a system marked high risk is refused while its record is incomplete ([Refusing incomplete records](ai-act.md#refusing-incomplete-records)) | switch it off when the server has it on |
| Language (`AGENTCANVAS_DEFAULT_LOCALE`, `en`) | choose English, German, or the reader's browser ([Languages](#languages)) | |

**Runs at once and the run queue.** With a limit, a run past it waits in the organisation's queue instead of starting,
on every server alike: the run panel says "Waiting for a free run slot" and its place in line. The next free slot goes
to the highest priority, then the oldest run. A run's priority is `high`, `normal` (the default) or `low` (experiments
and the test cases you run, which can wait; the test cases a publish runs and the Copilot's test runs are `normal`, as
someone waits for them); `priority` on `POST /v1/workflows/{id}/runs/stream` sets it, and a run handed over to another
server keeps its own priority and its place in line. The time limits of experiment examples, test cases and Copilot
test runs count from when the run takes its slot, not while it waits. A server that is shutting down starts no waiting
run: it hands each one over at once, with the message or answer it was sent, and the run waits for a slot on another
server. A waiting run counts as in flight for **Stop all runs** and can be stopped like any other. A run that waits
longer than `AGENTCANVAS_MAX_QUEUE_WAIT_S` (an hour by default; 0 waits as long as it takes) ends with an error that
says so (code `queue_timeout`): send it again later, or ask an admin to raise the limit. Runs of a server that stopped
answering stop counting after about a minute. A run that calls another deployment of the organisation (a **Remote
agent** step over A2A, or an MCP tool that points at a deployment) keeps its slot while it waits for the answer, so
the run it calls works within that slot instead of waiting behind it: the call carries the caller's run id, signed by
the server, in an `X-AgentCanvas-Run` header (sent on every A2A and MCP call a run makes; only this server can check
it).

**Fair queueing, and limits per project and deployment.** Free slots go round the projects, so one project that
starts a hundred runs does not keep the others waiting: after priority, each project's oldest waiting run comes first,
then each project's second oldest, and so on, and the runs a project has going already count as its first turns. A
project can also have a runs-at-once limit of its own (**Settings › Project › General › Runs at once**, project and
organisation admins; `PUT /v1/projects/{id}/run-limit`), and so can a deployment, for all its callers together
(**Limits for each end user** under the deployment on the Publish page; `PUT /v1/deployments/{id}/run-limit`). Each
holds even when the organisation has no limit, never above the organisation's, and a run held back by one says so
("this project runs N at once"); runs of other projects go by. **Settings › Organisation › General › Run queue**
(`GET /v1/org/queue`) shows, for each project, its runs going and waiting and how long its longest-waiting run has
waited.

Leave a field empty to use the server's value. The **Applies now** column shows what is in force. If the operator
later lowers a server limit, an organisation's higher value stops applying at once. A per-environment limit the
operator set with `AGENTCANVAS_RATE_LIMIT_BY_ENVIRONMENT` keeps applying to that environment's deployments. Other
replicas of the server pick up a change within about 15 seconds.

### Languages

AgentCanvas speaks English and German (the German is a first version, still to be reviewed). Translated so far: the
top bar and its menu, Home, Apps, results, and the pages people outside open: share links, forms, run summaries and
the page an **Approve** or **Deny** link opens; also approval notifications and result messages. The rest of the
app is in English for now. Words a builder wrote (titles, labels, a greeting, a reworded AI notice) show as written.

- **You** choose in your initial's menu, **Language**; it is saved with your account.
- **The organisation** chooses in **Limits and policies**, **Language**: the language of its public pages, of the
  messages it sends, and of the app for anyone who has chosen none. **The reader's browser** shows public pages in
  the visitor's own language when AgentCanvas speaks it (English otherwise); messages are then in English.
- **The server** (`AGENTCANVAS_DEFAULT_LOCALE`, `en`) applies when the organisation chooses none.

### Exporting the organisation

An admin can take a copy of everything the organisation holds, for example before it leaves or to move it
elsewhere: **Export everything** under **The organisation's data** builds it, and **Download** fetches it when it is
ready. Through the API, signed in (an API token cannot do it):

1. `POST /v1/org/export` asks for the export. A background job on one of the servers builds it, usually within a
   minute; `GET /v1/org/export/{id}` says when it is `ready` (or `failed`, with the reason). One export is made at a
   time.
2. `POST /v1/org/export/{id}/link` gives a link, `/v1/exports/acx_…` (`/api/v1/…` behind the web server), that
   downloads the zip once, within 15 minutes, without signing in, so `curl -o export.zip` works. A new link replaces
   the one before. The export answers its size and SHA-256 to check the download against.
3. The archive is deleted once it is downloaded, and in any case `AGENTCANVAS_ORG_EXPORT_KEEP_HOURS` (24) after it
   was built; the record of the export stays in the list (`GET /v1/org/export`). Until then the zip is kept in the
   database (so every server can hand it out), which needs room for it: about the size of the organisation's data,
   compressed.

The zip holds `manifest.json` (what is in it and how many of each), `organisation.json`, `members.ndjson`, one
NDJSON file per kind of data (projects, workflows and their versions, deployments, triggers, conversations
(`thread.ndjson`) with their runs, inputs, answers and events, decisions, datasets, evaluators, experiments, scores,
annotations, knowledge bases with their documents and passages, Copilot chats, policies, the event log, the audit
log...), `memories.ndjson`, the files people attached under `files/` and each project's workspace under
`workspaces/` (its files, not its git history). Credentials are never in it: key and token hashes, encrypted
secrets and app-connector sign-ins (secrets appear by name only), share-link tokens, webhook signing secrets and
the data key. Embedding vectors are left out too; they can be made again from the text. Asking for an export, making
a link and the download are in the audit log. An export also works while the organisation waits to be deleted.

### Deleting the organisation

An admin can delete the organisation with everything in it, for example when a contract ends. It happens in two
steps, so a mistake can be undone:

1. **The request suspends the organisation at once.** Click **Delete the organisation…**, type its name exactly
   as it is shown and give a reason for the audit log; through the API, send `DELETE /v1/org`, signed in (an API
   token cannot do it):
   `{"confirm": "Acme", "reason": "contract ended"}`. From then on nobody can use it: sign-ins, API tokens,
   deployment keys, share links (they answer as if switched off), SCIM and run starts of any kind (schedules,
   webhooks, events) are refused with a message that says the organisation is being deleted. The runs in flight stop
   within about 10 seconds, as with **Stop all runs**. The answer says when the deletion happens.
2. **After the grace period it is deleted for good.** `AGENTCANVAS_ORG_DELETION_GRACE_DAYS` (7 days by default)
   later, a background job on one of the servers deletes the conversations with their saved state, long-term
   memories, projects with their workflows, versions, deployments, files, knowledge, datasets, evaluations, secrets,
   run-search index and workspaces, the members' API tokens and app-connector sign-ins, the policies, the SCIM groups
   and the organisation's data key. People who belong to no other organisation are pseudonymised (their email,
   name and preferences are removed; a later sign-in makes a new account). The audit log goes too, except the
   request to delete and the job's record of what it deleted (counts, no content), which stay with an empty
   organisation record as proof of the deletion.

During the grace period an admin who signs in gets one page in place of the app, with what is still possible: see
when it happens (`GET /v1/org/deletion`), export the organisation (above), place or release a legal hold, and click **Take the deletion back** (`DELETE /v1/org/deletion`);
everyone else is refused. An organisation with a legal hold on cannot be deleted (409), and a deletion that is due
waits, suspended, until its last hold is released ([Retention and deletion](security.md#retention-and-deletion)).
Taken back, the organisation opens again as it was, but the runs that were stopped stay stopped. Once the job has started, the deletion can no longer be taken back.

With Matura, organisations are removed in Matura instead, and the button answers 409. When Matura's grace period is
over it sends `tenant.deleting`; AgentCanvas then closes the organisation and the same job deletes everything above
at its next round (about a minute), with no second grace period. Afterwards AgentCanvas tells Matura the data is gone
(`placements/{tid}:deleted`), and removes the organisation's members from its copy of Matura's tables
(`matura_membership`, `matura_role_grant`, `matura_workspace`, and the name and email of anyone who belongs to no other
organisation). Matura waits for that call before it destroys the organisation's keys; if it fails, the job tries again
every few minutes. A suspension, and a deletion that is only requested and can still be taken back, delete nothing. Copies of the database in your backups keep the data until those backups expire
([Backups and recovery](security.md#backups-and-recovery)).

## Approval notifications

Under **Settings › Organisation › Notifications** an admin chooses who is told that an approval or a question waits
in the Inbox. Each message names the workflow, its project, the step, who may decide it and when it expires (the
server's approval expiry), with a link to the item in the Inbox. It never contains what the run asks, which can hold
personal data. A conversation is announced once, whatever the number of API servers.

In an organisation made on this version or later, e-mail is on from the start; it is sent once the server has a mail
server. An organisation that already existed keeps what its admin chose. **Your own notices** need no admin: under
**Settings › You › My notices** (the Inbox offers it too) anyone who may decide switches e-mail on for themselves. The
[Go-live checklist](publish.md#the-go-live-checklist) says when nobody would be told of an approval, and switches e-mail on in one
click.

- **E-mail** goes to the people who may decide: those the step names ([Who may decide](run-and-debug.md#who-may-decide)),
  or, for a step that names nobody, the addresses you list (a team mailbox), else every reviewer, builder and admin of
  the organisation (at most 100). Each person is in Bcc. It needs the server's mail server: the operator sets
  `AGENTCANVAS_SMTP_HOST`, `AGENTCANVAS_SMTP_FROM` and, when it needs a sign-in, `AGENTCANVAS_SMTP_USERNAME` and
  `AGENTCANVAS_SMTP_PASSWORD` (`AGENTCANVAS_SMTP_PORT`, 587, and `AGENTCANVAS_SMTP_SECURITY`: `starttls`, `tls` or
  `none`).
- **Slack**: paste a Slack [incoming webhook](https://api.slack.com/messaging/webhooks) address
  (`https://hooks.slack.com/services/…`). Every waiting item is posted to its channel. The address holds Slack's
  token: it is stored encrypted with the organisation's key and never shown again; paste a new one to replace it.
- **Microsoft Teams**: in the channel's **… › Workflows**, add *Post to a channel when a webhook request is received* and
  paste the address it shows. Every waiting item is posted there as a card with a button that opens it in the Inbox.
  The address is kept like Slack's. Requests to approve a release are not posted to Teams.
- **Webhook**: an `https` address of your own gets a JSON `POST` for every waiting item:
  `{"type": "approval.waiting", "id", "interrupt_id", "kind", "organisation_id", "project": {"id", "name"},
  "workflow": {"id", "name"}, "step", "thread_id", "run_id", "deciders", "created_at", "expires_at", "escalates_at",
  "escalate_to", "url"}`, `"type": "approval.escalated"` when its step escalates it, and `"approval.reminder"` for a
  reminder (below). It is signed like webhook triggers: `X-AgentCanvas-Signature: sha256=<hex HMAC-SHA256 of "<X-AgentCanvas-Timestamp>." +
  body>` with the signing secret shown once when you save the address (send `webhook_secret` to set your own, 24
  characters or more). `X-AgentCanvas-Delivery` is the same on a retry: use it to ignore a repeat. Private and internal
  addresses are refused unless the operator sets `AGENTCANVAS_NOTIFY_ALLOW_PRIVATE=true`; link-local and cloud
  metadata addresses always are. Redirects are not followed.

When a step escalates an item nobody decided ([Who may decide](run-and-debug.md#who-may-decide)), the escalation
role's members get an e-mail of their own, and Slack and the webhook get the item again as *escalated*. A message
before the escalation says when it will happen instead of when the item expires.

**Approve and Deny in messages** (off until an admin ticks **Add Approve and Deny links to approval messages**, or sends
`"actions": true` on `PUT /v1/org/notifications`) lets people decide an approval where they read about it. What such
a link may do is a setting of the server, `AGENTCANVAS_APPROVAL_LINKS`, and **Approval links in messages** under
**Limits** makes it stricter for one organisation, never looser:

| Setting | What a link does |
|---|---|
| `decide` (the default) | A link e-mailed to a person decides as them, without a sign-in. **It works for whoever holds the message**: someone it was forwarded to, everyone who reads a shared mailbox, a delegate. |
| `open` | Every link opens the item in the Inbox, where the person signs in first. |
| `off` | Messages carry no links. |

The setting is read when a link is used, so links already sent follow it. The
[enterprise profile](security.md#the-enterprise-profile) refuses `decide` and takes `open` when nothing is set. With
`decide`:

- **E-mail** goes to each person on their own, with an **Approve** and a **Deny** link made for them. A link opens
  a page of AgentCanvas that says what it decides and asks to confirm: opening it decides nothing, so a mail scanner or
  a link preview cannot approve. The button decides as the person the link was sent to, after the same checks as the
  Inbox (their role in the project, who the step names, approving your own runs), from the organisation's [allowed
  networks](accounts.md#allowed-networks) only, and the audit log records it as `decide_by_link` with them as the actor.
  A link works once (after that, or once anyone decided the item, it says so), only for the item, the action and the
  person it was made for (it is signed with the server's `AGENTCANVAS_SECRET_KEY`; changing any part breaks it), and
  until the item expires, a week at most: a reminder (below) brings fresh ones. Denying an agent's tool call asks a
  reason the agent reads. The team addresses listed for steps that name nobody are not a person: they get links that
  open the Inbox, like Slack's.
- **Slack** gets **Approve**, **Deny** and **Open in the Inbox** buttons (no Slack app is needed), and the **webhook**
  `"actions": {"approve": "<url>", "deny": "<url>"}`. A channel is not a person, so these links open the item in the
  Inbox, where whoever decides signs in first and decides as themselves.
- A link that does not decide names the item's address in the Inbox and nothing else: which workflow, project and step it
  is about is shown after signing in.
- An organisation that requires [multi-factor sign-in](accounts.md#multi-factor-sign-in), a server that requires a
  stronger sign-in, and Matura sign-in get no decision without a sign-in: every link then opens the item in the Inbox.
  So do questions (*Ask a person*), which need a written answer. Switching the setting off stops links already sent from
  deciding.

**Reminders.** An item still waiting 24 hours before it escalates or expires is announced once more, on the same
channels and to the same people (*Approval still waiting: …*; the webhook's `type` is `approval.reminder`). Each
item gets one reminder, sent by one server whatever their number; an escalated item gets one more before it expires.
An item that waits less than twice that time in all (a step that escalates after 30 hours, say) gets none, since its
first message is recent. The operator sets the lead time with `AGENTCANVAS_APPROVAL_REMINDER_HOURS` (24; `0` sends no
reminders).

A notification that fails (a refused address, a server error) is tried again after 30 s, 2 min, 10 min, 30 min and
2 h, then given up; an item decided meanwhile is not announced any more. Draft runs you start in the editor are not
announced unless their step names who decides them (you are watching the run), nor are test and evaluation runs. The
same settings are `GET` and `PUT /v1/org/notifications` (admins; only what you send changes, `null` removes the Slack
address or the webhook) and `POST /v1/org/notifications/test`.

**Weekly run digests** (off until an admin ticks **Send each project's weekly run digest here too**): each project's
[weekly digest](run-and-debug.md#weekly-digest) also goes to these channels once it is made, on Monday after the
week ends. It says how many runs there were, how many failed, what they spent, how long they took, how many runs each
kind of failure hit and in which workflows, and which workflows' runs were flagged most, with a link to the Runs
page; never the errors' text or what a run was asked or answered. E-mail goes to the addresses listed above, else to
every admin and builder (at most 100, in Bcc). The webhook gets `{"type": "digest.weekly", "id", "digest_id",
"organisation_id", "project": {"id", "name"}, "week_start", "week_end", "runs", "failed", "failure_rate", "cost_usd",
"tokens", "latency_p50_ms", "latency_p95_ms", "failure_groups": [{"runs", "workflows"}], "flagged": [{"run_id",
"thread_id", "workflow_id", "workflow_name", "flags"}], "workflows", "url"}`, signed the same way
(`X-AgentCanvas-Event: digest.weekly`). Failures are retried like approval notifications; switching the digest off
drops the ones not sent yet. In the API it is `"digest": true` on the same `PUT /v1/org/notifications`.


### Spending caps

A workflow's own [budget](canvas.md#budgets) is set, and can be removed, by whoever builds the workflow. Spending caps
are the administrator's: what the whole organisation, or one project, may spend on models a **UTC day** and a
**calendar month** (UTC), in USD. Set them in **Settings › Organisation › Spending**: the organisation's caps (also
`limits.max_cost_usd_day` and `limits.max_cost_usd_month` of `PUT /v1/org/settings`) and each project's
(`PUT /v1/projects/{id}/spending-caps {"max_cost_usd_day": 50, "max_cost_usd_month": 800}`; `null` removes one). A
project's cap is never above the organisation's (the save is refused), and the organisation's caps bind every project
too. An operator can cap every organisation of the server with `AGENTCANVAS_MAX_COST_USD_DAY` and
`AGENTCANVAS_MAX_COST_USD_MONTH`; an organisation can then only set a lower cap. Only admins set or see caps: the
organisation's admins all of them, and a project's own admins ([project members](accounts.md#projects-and-their-members)
with the admin role) their project's, in **Settings › Project › Spending** or with
`GET /v1/projects/{id}/spending-caps` (its caps, the organisation's that bind it, and what it spent today and this
month). Every change is in the audit log.

What counts: every run of the organisation or project, whatever started it (the editor's draft and debug runs, test
cases, experiments, deployments, share links, schedules, webhooks and event handlers), at the cost of models with a
price (the organisation's in Settings › Models, the catalog's, or `AGENTCANVAS_MODEL_PRICES`; a model without one adds no cost unless [Settings › Models](models.md#models-without-a-price) says otherwise). Conversations deleted since,
by hand or by the retention period, still count. So do the model calls made outside runs: the **Copilot**'s answers
(and its code help), the **AI judges** of experiments, online evaluators and evaluator tests, and the models that
[generate dataset examples](evaluation.md#generate-examples), in the project of their workflow. At a cap a new
Copilot question, or a request to generate examples, is refused like a run; judges are counted but not stopped, as
they only score runs, which the cap stops.

At a cap:

- **New runs are refused** with `429` (problem type `/errors/spending-cap`, with `scope`, `period` and a `Retry-After`
  until the day or month ends): in the editor, on the deployment API, MCP and A2A, on share links, and for schedules,
  webhooks, event handlers and experiments, which record the refusal as their outcome. Answering an Inbox item that
  would continue a run is refused the same way; the item stays open.
- **Runs in flight stop** after the model call that reached the cap, with the error code `spending_cap`. Runs on
  one server count each other's spending at once, however quickly they follow each other; runs on several servers
  within a few seconds. Together they can pass a cap by about one model call each.
- Runs start again when the next day or month begins (UTC), or as soon as an admin raises or removes the cap.

**Alerts.** When spending reaches the alert share of a cap (80% unless the organisation sets its own **Alert at**
percent, `limits.cost_warn_percent`) and when it reaches the cap, a cost alert is raised, once per organisation or
project, period and share, however many runs cross it together. It shows in the run that crossed it, on the
Spending page, and as an audit-log entry (`spend_cap_warning`, `spend_cap_reached`) that is also forwarded to your
SIEM or webhook like the other security-relevant entries ([Security](security.md)); Prometheus counts them in
`agentcanvas_spend_cap_alerts_total`.
