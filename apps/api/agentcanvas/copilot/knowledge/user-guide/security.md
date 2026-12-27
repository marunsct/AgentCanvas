# Security, privacy and compliance

This page is for whoever answers a security review or a customer's questionnaire about AgentCanvas. It says where
data is kept, how it is protected, where it goes and what AgentCanvas leaves to you. Each section links to the page
with the detail.

AgentCanvas is software you run yourself, on your own servers or in your own cloud account. The maintainers do not
host it, have no access to your installation and receive nothing from it: AgentCanvas sends no usage data, and it
switches off the usage telemetry of the agent frameworks that have one (CrewAI, Google ADK, Agno, Mastra, Strands,
and the OpenAI Agents SDK's tracing to OpenAI). Whoever runs the server controls every setting on this page.

## Where your data is stored

Everything AgentCanvas keeps is in two places you provision: the **Postgres database** and the **workspaces
volume** ([What runs](deploy.md#what-runs)). The run store (checkpoints and long-term memory) is in the same
database unless the operator points it at another one (`AGENTCANVAS_PERSISTENCE_URL`).

| Data | Where |
|---|---|
| Organisations, people, memberships and roles | the database |
| Projects, workflows and their versions, deployments, triggers, policies | the database |
| Conversations: runs, their inputs, outputs and step-by-step events, pending approvals, saved state (checkpoints) | the database |
| Files people attach to runs | the database |
| Long-term memory, knowledge bases (documents, passages and their embeddings) | the database |
| Datasets, evaluators, experiments, annotations, Copilot chats, the event log | the database |
| Project secrets, webhook signing secrets, app-connector sign-ins, connections, share links | the database, encrypted (below) |
| The audit log | the database |
| Each project's workspace (its code and `sandbox.json`) | a git repository per project on the workspaces volume |

Logs and metrics go wherever your platform collects the containers' output and scrapes `/metrics`. A local
installation with SQLite keeps the database in two files on that computer: `agentcanvas.db`, and
`agentcanvas.checkpoints.db` with the conversations' saved state and long-term memory.

## Encryption

**In transit.** The web container speaks plain HTTP: terminate TLS at your load balancer, ingress or proxy
([Option 1](deploy.md#option-1-docker-compose-on-one-host)). Behind HTTPS it sends HSTS and a strict
Content-Security-Policy, and the web app loads nothing from other sites. Connections to the database and to model
providers use TLS as you configure them (`sslmode` in `DATABASE_URL`; providers' HTTPS endpoints).

**At rest, by AgentCanvas.**

- **Secrets** (project secrets, webhook and callback signing secrets, app-connector and business-connector
  sign-ins, connections for mail, web APIs, Slack and Teams, share links) are encrypted with a data key of their
  organisation: AES-256-GCM for every value written from this release on (values written before stay readable:
  Fernet, AES-128 with an HMAC, until they are next saved). Each data key is stored only wrapped by a master key
  kept outside the database: a key file, AWS KMS, Google Cloud KMS, Azure Key Vault (or Managed HSM) or HashiCorp
  Vault's Transit engine (`AGENTCANVAS_KMS_KEY`; without one it is derived from `AGENTCANVAS_SECRET_KEY`), and it can
  be rotated without downtime ([Rotating the secrets master key](deploy.md#rotating-the-secrets-master-key)).
  Secret values cannot be read back through the app or the API, and they are masked as `***` in run events, traces
  and error messages ([Secrets](workspace.md#secrets)).
- **An organisation's own key (BYOK).** An admin can have a key of the organisation's own wrap its data key
  (Settings › Organisation › Security, or `PUT /v1/org/encryption-key`): an AWS KMS, Google Cloud KMS, Azure Key
  Vault or Vault Transit key that the server's own credentials may use. The key is tried before it is saved, and
  nothing is re-encrypted: the data key stays the same, only what wraps it changes. AWS calls carry the
  organisation's id as encryption context (`agentcanvas:org`) and Google calls as additional authenticated data, so
  the key's policy can allow this organisation only. **Revoking the server's access to the key makes the
  organisation's secrets unreadable**: within `AGENTCANVAS_KMS_CACHE_S` (5 minutes by default) every request that
  needs them answers 503 and runs that need a secret fail, until access is restored. The values a running server
  holds for its runs go with it: they are kept no longer than the data key, then the key service is asked again
  (once per organisation in that time, not once per run). After rotating the key, **Wrap
  again** (`POST /v1/org/encryption-key/rewrap`) moves the data key to its newest version. The operator chooses which
  kinds are allowed (`AGENTCANVAS_KMS_ORG_KEYS`); a key file on the server never is.
- **Secrets kept in your secret manager.** A project secret can name where its value lives instead of holding it:
  HashiCorp Vault (KV version 2), Azure Key Vault, AWS Secrets Manager or Google Secret Manager
  ([A secret kept in a secret manager](workspace.md#a-secret-kept-in-a-secret-manager)). The value is read with the
  server's credentials, kept only in memory for `AGENTCANVAS_SECRET_REF_TTL_S` and masked like any secret; it is
  never written to the database. Because the server's credentials may reach more than one organisation's secrets,
  the operator lists the references allowed (`AGENTCANVAS_SECRET_REFS`, with `{org}` for each organisation's own
  path); none are by default. Reads go through the checked outbound client (never a cloud metadata address) and only
  to the server's `VAULT_ADDR` or the providers' own hosts.
- **Rotation reminders.** `AGENTCANVAS_ROTATION_REMINDER_DAYS` (an organisation may choose its own) marks stored
  secrets, API tokens and deployment keys older than that as due for rotation, in the Secrets settings, in
  Settings › Organisation › Security and in each project's weekly run digest
  ([Rotation reminders](workspace.md#rotation-reminders)).
- **Cryptography and FIPS 140.** Encryption uses the Python `cryptography` package (OpenSSL): AES-256-GCM with a
  random 96-bit nonce per value, under a key derived from the data key with HKDF-SHA256; tokens are hashed with
  SHA-256. These are FIPS-approved algorithms, but the AgentCanvas images do not ship a FIPS 140-validated OpenSSL
  module. Where validation is required, keep the master key in a FIPS 140-validated KMS or HSM (AWS KMS, Google Cloud
  KMS, Azure Key Vault Premium or Managed HSM, Vault Enterprise with a validated seal) and build the API image on a
  base whose OpenSSL runs in FIPS mode.
- **Run content** (off by default). With `AGENTCANVAS_ENCRYPT_RUN_CONTENT=true`, or when an organisation switches
  it on for itself (Settings › Organisation, **Encrypt run content**; `PUT /v1/org/settings` with
  `{"limits": {"encrypt_run_content": true}}`), what runs are given and make is encrypted with the organisation's
  data key before it is stored: runs' input and context, answers and pauses, step-by-step events and recordings, the
  start arguments a queued run waits with, the shared live event stream, approvals' questions and answers, share-link
  transcripts, bulk-run rows, the event log, experiment outputs, remote agents' replies, cached model answers,
  conversation titles and paused state, the run search's text, and conversation checkpoints. An organisation may
  switch it on, never off when the server has it on. The same key controls it: **revoking an organisation's own key
  makes its run content unreadable too**, and stops its runs (503) until access is restored.
  Rows written before stay readable; to encrypt them, run `python -m agentcanvas.security.run_content seal` (add
  `--org <id>` for one organisation, `--dry-run` to count first). It goes through each table in order and
  remembers how far it got, so it can be stopped and run again. Some data stays plain because the server filters or
  totals it in the database, or because it is not run content: ids, statuses, times, token counts and costs, the
  tags (`labels`) a caller gives a run, error messages, scores and reviewers' comments, embedding vectors,
  workflows, test cases, datasets, project data tables, knowledge bases, Copilot chats, attached files' bytes (use
  the blob store's own encryption) and organisation exports. An encrypted value cannot be searched in the database:
  finding an end user's conversations for a data-subject request uses the end user each conversation records.
- **Conversation checkpoints** (the saved state a paused run continues from) are encrypted with AES when
  `LANGGRAPH_AES_KEY` is set. The production compose file refuses to start without it, and a staging or production
  server without it says so in its log. When run content is encrypted, checkpoints of that organisation's runs are
  encrypted with its data key instead.
- **Keys and tokens people present** are stored only as hashes (SHA-256), found by their hash and compared in
  constant time: deployment API keys, personal API tokens, the SCIM token, web sessions, webhook secret addresses,
  export download links, share links and form links. A share link's or form link's token is also kept encrypted
  with the organisation's data key, so a builder can copy the link again. The paths that carry such a token
  (`/s/…`, `/v1/share/…`, `/f/…`, `/v1/forms/…`, `/v1/hooks/…/…`, `/v1/exports/…`) show it as `***` in the API's and the web server's access logs (Referer
  included), in audit entries and in traces.
- **Errors from addresses people type.** A **Test** button's failure (a model's address and key) says the error's
  kind, the HTTP status and a fixed hint, never what the server answered, so an address field cannot be used to read
  what the API server can reach. Test buttons are rate-limited (10 a minute per person and project) and refused at a
  spending cap.

**At rest, by you.** Everything else in the database (workflows, run inputs and outputs unless run content is
encrypted, memory, knowledge, files) and the workspaces volume are not encrypted by AgentCanvas. Use your database's and your disks' encryption (every
managed Postgres offers it), and protect the backups the same way.

## Organisations and isolation

Everything belongs to an organisation, and nobody sees another organisation's data
([Organisations](accounts.md#organisations)). The API scopes every request to the organisation of the person or
key making it.

On Postgres, every table that holds an organisation's data also has a row-level security policy, forced on the
tables' owner too. Every request's database session is narrowed to its organisation as soon as the caller is
known, whatever the sign-in: OpenID Connect, Matura, the `dev` administrator, a personal API token, the SCIM token,
a deployment key, a share link or a signed webhook. So a query that forgot its filter still returns nothing from
another organisation, and the API's own filters are a second wall, not the only one. Only named background jobs
(schedules, retention, hand-over and the like) see every organisation. The policies hold only for a database role
that cannot skip them: the production compose file connects the API as such a role, and so does the Helm chart when
it is given the owner's credentials for migrations ([Database isolation](deploy.md#database-isolation)).
`python -m agentcanvas.doctor` warns when the API's role can skip them. SQLite, for local use, has no row-level
security.

## Sign-in, roles and access

- **Single sign-on** through any OpenID Connect provider (Keycloak, Okta, Entra ID, Auth0, Google...), a SAML 2.0
  provider (ADFS, Okta, Entra ID, Shibboleth...: signed assertions only, each used once, for this service and this
  browser's request; [Sign-in with SAML 2.0](deploy.md#sign-in-with-saml-20)), or through Matura. A production server
  refuses to run without sign-in ([Sign-in](deploy.md#sign-in)).
- **Roles**: user (runs shared apps only), viewer, reviewer, builder and admin, per organisation and per project,
  given by an admin or by your directory's groups; every request needs one **permission**, and an organisation may
  define **custom roles** (a built-in base plus or minus permissions) beside the ready-made auditor and publisher.
  Nobody gives a role that can do more than they can. **Separation of duties** can stop those who build from
  publishing ([Roles](accounts.md#roles), [Permissions and custom roles](accounts.md#permissions-and-custom-roles),
  [Roles from groups](accounts.md#roles-from-groups)).
- **SCIM 2.0** provisioning keeps members in step with your directory: deactivating someone there suspends their
  access and their API tokens at once ([SCIM](accounts.md#provisioning-from-your-directory-scim)).
- **Policies** an admin writes (for example a person's approval before every external write), and the organisation's
  **approved models and connectors**, are enforced by the editor, at publish and whenever a run starts, whatever
  starts it: a breach can refuse the run or be noted on it ([Policies](accounts.md#policies)).
- **Knowledge synced from Google Drive or SharePoint** can keep the app's permissions: a run then finds only the
  files the person who started it may open there (by verified address, domain and SCIM groups), runs no person
  started only what everyone may read unless the source allows more, and permissions are read again at every sync
  ([Permission mirroring](knowledge.md#who-finds-a-synced-file-permission-mirroring)).
- **Stop all runs** stops every run in flight and can **hold new runs** of the organisation, a workflow or a
  deployment until an admin releases the hold; schedules and webhooks skip meanwhile ([Settings](settings.md#settings)).
- **Programmatic access**: personal API tokens act as their owner with the lower of the two roles, and can be
  limited to some permissions, projects and environments; service accounts give CI and workloads an identity that
  is not a person's, and GitHub Actions or Kubernetes jobs can trade their own signed identity token for a one-hour
  token instead of storing a secret ([Service accounts](accounts.md#service-accounts)); each published
  deployment has its own API key, which can be rotated; public calls are rate-limited per deployment, webhook,
  project, share-link visitor and form visitor, and so is every other page that opens without a sign-in ([API tokens](accounts.md#api-tokens)).
- **Allowed networks**: an admin can accept the organisation's requests only from listed networks, for every kind of
  credential, sign-ins, API tokens, deployment keys, share links, forms, run summary links and SCIM alike
  ([Allowed networks](accounts.md#allowed-networks)).
- **Multi-factor sign-in**: the operator can require an authentication level or method (`acr`, `amr`) for every
  sign-in, and an admin can require a second factor of the organisation's members; a sign-in without it is sent back
  to the identity provider ([Multi-factor sign-in](accounts.md#multi-factor-sign-in)).
- **Sessions**: optionally kept on the server behind an `HttpOnly` cookie, so the browser holds no token of the
  identity provider ([Cookie sessions](deploy.md#cookie-sessions)). Sessions then end after an idle time and a
  maximum age the operator sets and an organisation may shorten, and at the provider's back-channel logout. Anyone can
  **sign out everywhere**, and an admin can sign a member out; both also refuse the provider's bearer tokens issued
  before, in every mode ([Sessions](accounts.md#sessions)). Every web sign-in is in the audit log.

## Workspace code and the sandbox

Builders can add Python code to a project (scripts, tools, custom blocks, event handlers). In the production
compose file and the Helm chart it runs in a separate **sandbox service** that holds no database credentials, no
keys and no other project's files, with time and memory limits. Its only way to the network is an egress proxy
that allows just the hosts the project lists. It never reaches cloud metadata addresses, and reaches private ones
only when the operator allows it. A staging or production server refuses to run workspace code as the API's own
user unless the operator explicitly allows it ([Sandbox](workspace.md#sandbox)).

Each sandbox runs one call at a time. After it, the sandbox ends every process the call left and removes what it
wrote, in its temporary folder and in shared memory and message queues, so the next call (perhaps another
project's) finds nothing of it. The code cannot read the sandbox's token, attach to it or stop it with a signal.
Operators can add a kernel of the sandbox's own (gVisor, Kata), a stricter seccomp profile and a user namespace
([Hardening the sandbox pods](deploy.md#hardening-the-sandbox-pods)).

## Audit log

Every successful change is recorded: who made it (a person, a token, a deployment key or SCIM), what it touched,
when and from which address. Approvals record a hash of exactly what was approved. So is every sign-in: a web
sign-in when its session starts, and the first request of each identity provider's token on each server (`sign_in`,
with the first characters of the token's SHA-256, never the token). A sign-in refused in an organisation (not a
member, the IP allow-list, multi-factor, an organisation being deleted, or a bad token sent with that organisation's
`X-Org-Id`) is recorded there as `sign_in_refused`, with the reason and what credential was tried; the same refusal
from the same address counts once a minute. Other failed attempts are not recorded.

**Reads.** Which reads are recorded is a setting: `AGENTCANVAS_AUDIT_READS` for the server, the least for every
organisation, and **Reads in the audit log** under **Settings › Organisation › General** for an organisation that
wants more ([What an organisation may override](settings.md#what-an-organisation-may-override)). `off` (the default)
records none; `sensitive` records reading a run's details, events or trace, a conversation's state, history or
checkpoints, downloading a file or a table, exporting a dataset, reading long-term memories, the audit log itself,
everyone's API tokens, a service account's tokens, a deployment's keys and a project's secret names; `all` records
every read of a signed-in person or token. A read entry has `detail.read`. Reads are not written on the request's
path: each server keeps them for at most two seconds and writes them in one go, and someone reading the same thing
again within a minute adds nothing (the entry counts the repeats it saw before it was written). A server that is
killed loses at most those two seconds of reads; one that stops normally writes them first. A person's data export
is always recorded, before the data is sent. Admins read it under **Settings › Audit log** ([Audit log](accounts.md#audit-log)); rows are kept 400
days by default (`AGENTCANVAS_AUDIT_RETENTION_DAYS`). Security-relevant entries (publishing, keys, share links,
secrets, approvals, members, settings and policies, the kill switch, deletions), or every entry, can also be
forwarded (with the sensitive reads and the sign-ins) to your SIEM: as signed CloudEvents, to Splunk's HTTP Event
Collector, to a syslog receiver over TLS (CEF or JSON), to Microsoft Sentinel, to Datadog Logs or to an S3 bucket
(optionally under Object Lock), reliably: they are queued in the database with the entry and retried until delivered
([Security events and audit forwarding](deploy.md#security-events-and-audit-forwarding)).

The audit log is tamper-evident. Each organisation's entries form a hash chain: every entry stores the SHA-256 hash
of its own contents together with the previous entry's hash, so an entry that is edited, deleted or slipped in
afterwards breaks the chain. Admins check it with `GET /v1/org/audit/verify`, which recomputes every hash and lists
the first entries that do not match (`changed`, `missing` or `unchained`); operators check every organisation with
`python -m agentcanvas.audit verify`, which exits with 1 when a chain is broken (run it from a scheduled job to be
alerted). Retention deletes the oldest entries without breaking the chain: it records where the chain now starts.
Entries written before the chain existed have no hash and are counted as `unchained` at the start. On Postgres,
when the API connects as its own role (`agentcanvas_app`, [Database isolation](deploy.md#database-isolation)),
the database itself refuses to let the API change or delete audit entries; retention deletes old ones through a
function that can do only that. Forwarded entries
carry their `row_hash` and `prev_hash`, so the copy in your SIEM also shows if someone with full database access
rewrote the whole chain; compare the `head_hash` that verifying reports with the last forwarded entry's `row_hash`.
Every hour, each organisation's chain head and number of entries can also be signed (HMAC-SHA256, and Ed25519 so
auditors can check with a public key alone) and written to an S3 bucket under Object Lock, where nobody can change or
delete them, the database's owner included; `python -m agentcanvas.audit verify --checkpoints` then also finds a
chain rewritten from an entry on, or its newest entries cut off
([Tamper-evident checkpoints](deploy.md#tamper-evident-checkpoints)).

## Steps that act

**Send email**, **Post message**, **Add row** and **HTTP request** steps (and business app steps that change
something) do things outside the run, so they are held to more than other steps
([Steps that act](actions.md)):

- Test cases, experiments, Copilot test runs, dry runs and the demo server only preview them: nothing is sent.
- Each live send is recorded before it goes out, so continuing or retrying a run never sends the same e-mail or
  request twice; a run makes at most `AGENTCANVAS_MAX_ACTIONS_PER_RUN` (50) of them; **Stop all runs** stops them;
  each one is in the audit log (`flow_action`) and forwarded as a security event.
- Their keys, passwords and webhook addresses are kept in project connections, encrypted with the organisation's
  data key and never returned by the API. A web API key is sent only to the hosts its connection lists. Only builders and admins manage
  connections.
- An HTTP request goes only to its allowed domains, through the same address checks as the Web API tool (no private,
  internal or cloud-metadata addresses unless allowed; the address it was checked against is the one it connects to;
  no redirects). A mail server is checked the same way on a hosted server.
- E-mail can be kept to some domains (`AGENTCANVAS_ACTION_EMAIL_DOMAINS`, narrowed per organisation), and the
  validator warns (**W130**) when AI-written text would be sent with no approval step before it.
- Text from a run cannot mention `@channel` or hide a link in a Slack message, and a table's CSV download defuses
  cells a spreadsheet would run as formulas.

## Third parties your data reaches

AgentCanvas sends data only to the services you configure. There is no subprocessor of the maintainers; the list
below is the services **you** choose, each of which processes data under your own agreement with it.

| Service | What it receives | When |
|---|---|---|
| **Model providers** (Anthropic, OpenAI, Google, Mistral, Groq, DeepSeek, xAI, Azure OpenAI, any OpenAI-compatible API) | prompts, the run's messages and tool results, attached files the model is shown | whenever a workflow, the Copilot, an LLM judge or a simulated user calls a hosted model. Models on your own machines (Ollama, LM Studio, vLLM, llama.cpp) send nothing out; the Copilot's **Private** setting allows only those ([Models](models.md)) |
| **Embedding models** | memory items, knowledge passages and search queries | only when a knowledge base or long-term memory uses a provider's embedding model; the built-in embedder works on the server ([Knowledge](knowledge.md#chunking-and-embeddings)) |
| **LangSmith** | runs as traces, with their inputs and outputs (secrets masked) | only when the operator sets `LANGSMITH_TRACING` and a key |
| **Trace export**: Langfuse, Arize Phoenix, Datadog or any OTLP endpoint | a project's runs as traces, with inputs and outputs (secrets masked), or timings, models and tokens only | only when an admin sets one up for a project (**Settings › Project › Observability**) |
| **Your OpenTelemetry collector** | the server's own request, database and outgoing-call spans | only when the operator sets `OTEL_EXPORTER_OTLP_ENDPOINT` |
| **Tools, app connectors, MCP servers, other agents (A2A), web pages** | what the workflow sends them | only those a builder adds to a workflow or a knowledge base |
| **Mail servers, chat tools and web services that steps act on** (Send email, Post message to Slack or Teams, Add row to a webhook, HTTP request) | the e-mail, message, row or request the step builds from the run's data | only live runs of workflows with such a step (▶ Run in the editor is one); saved tests, experiments and dry runs only preview ([Steps that act](actions.md)) |
| **Your mail server or mail service** (an IMAP mailbox; Mailgun, SendGrid or Postmark inbound) | AgentCanvas signs in to the mailbox and reads new mail; the services post the mail they receive | only for e-mail triggers a builder makes ([Triggers](publish.md#triggers)) |
| **GitHub** | a workflow's files | only when a builder connects a workflow to a repository |
| **The MCP registry** (`registry.modelcontextprotocol.io`, or the one the operator sets) | the words a builder searches for; nothing about your workflows or people | only when someone opens **Browse the MCP registry**; `AGENTCANVAS_MCP_REGISTRY_URL` empty, or the organisation's *MCP registry* limit off, stops it ([Browse the MCP registry](agents-and-connectors.md#browse-the-mcp-registry)) |
| **Visitors' browsers' speech services** (Google's in Chrome, Apple's in Safari) | what a visitor says into a share link's chat page | only on links whose builder switched voice on, and only when the visitor presses the microphone; the browser sends it, not AgentCanvas ([Voice](publish.md#share-as-an-app-or-a-chat-widget)) |
| **LangSmith Sandbox** | the project's workspace files | only when the operator sets `AGENTCANVAS_SCRIPT_EXECUTION=langsmith` |
| **Your identity provider, Matura** | sign-in; Matura also receives forwarded audit entries when that is set up | as configured |

## Retention and deletion

| What | Kept |
|---|---|
| Conversations (runs, their events, checkpoints and pending decisions) | deleted after 90 days without activity (`AGENTCANVAS_RETENTION_DAYS`; each organisation may set its own, or keep them forever, except in [the enterprise profile](#the-enterprise-profile)). Running and waiting conversations are kept |
| Files attached to runs | deleted once no conversation has used them for as long as the organisation keeps conversations |
| Audit log | 400 days (`AGENTCANVAS_AUDIT_RETENTION_DAYS`) |
| Long-term memory | forever, unless `AGENTCANVAS_MEMORY_RETENTION_DAYS` is set ([Memory retention](memory.md#retention)) |
| Workflows and versions, deployments, datasets, experiments, evaluators, knowledge bases, Copilot chats, the event log, workspaces | until someone deletes them, or deletes the project |

Details are in [Retention, restore and disaster recovery](operations.md#retention-restore-and-disaster-recovery).

**Legal holds** keep data that would otherwise go while a legal matter is open. Under **Settings › Organisation ›
General › Legal holds** (admins, or a custom role given **Legal holds**, `legal.hold`) hold the whole organisation, a
project, a workflow, a deployment, a member (by user id, also one who has left) or a deployment's end user (by the
`user_id` the deployment API was sent, in every deployment), with a reason; release it the same way, with a reason.
Holds are never deleted, so the list (`GET /v1/org/legal-holds?released=true`) also shows what was held when, and
placing and releasing are in the audit log. While a hold is on:

- retention leaves what it covers: the conversations of a held project, workflow or deployment, started by a held
  member or of a held end user, with their runs and checkpoints; a held project's or member's files (with an end user
  held, every file given to a deployment); a held project's event log; guard decisions of what is held; long-term
  memories whose namespace names a held member or end user. The audit log of an organisation with any hold on is not
  expired at all, and a hold on the whole organisation stops every deletion retention would make in it;
- erasing a held member or end user, or anyone in a held organisation, is refused (409, `legal-hold`); erasing
  someone else keeps what a hold covers and says how many conversations and files it kept (`held`);
- deleting a held conversation, workflow or project (or one inside a held scope) is refused (409), and so is deleting
  held long-term memories in the memory inspector (`DELETE /v1/memory/namespaces` and `/v1/memory/items`: a namespace,
  or a prefix over one, that names a held member or end user, or any memory in a held organisation), and deleting
  the organisation while any hold is on. A hold can be placed during a deletion's grace period: the deletion then
  waits, the organisation staying suspended, until the last hold is released.

Holds stop no runs and change nobody's access; what arrives while a hold is on is held too. The API:
`GET`/`POST /v1/org/legal-holds` and `POST /v1/org/legal-holds/{id}/release`.

**Erasing one person's data** is one action for a member ([Your data](#your-data)). What they added to datasets,
knowledge bases and workspaces is the project's and stays; remove it by hand if it names them.

## Your data

What AgentCanvas offers to answer data-protection requests (GDPR Art. 15, 17, 20 and 28(3)(g)) and to return or
delete an organisation's data when it leaves. Every action is for admins and is recorded in the audit log with
counts, never the content; exports are recorded too, whatever the reads setting. A legal hold comes first (Art.
17(3)(e)): erasing what one keeps is refused (see [Retention and deletion](#retention-and-deletion)).

| Request | How |
|---|---|
| A person's own data (Art. 15 and 20) | `GET /v1/me/export`, for anyone signed in: their account and memberships, and in the organisation they act in the projects they were added to, their API tokens (never the secret), app-connector sign-ins, Copilot chats, the conversations they started with each run's input, answer and steps, their approval decisions, long-term memories, files, the bulk runs they started on apps with each row's input, and audit entries, as one JSON file |
| A member's data, for an admin answering a request | `GET /v1/org/members/{user_id}/export`: the same, limited to this organisation (other memberships are not shown) |
| A deployment end user's data | `POST /v1/org/end-users/export` (admins; body `user_id`, optional `deployment_id`, `reason`) or `POST /v1/deployments/{id}/end-users/export` with the deployment's key: their conversations, long-term memories and the names and sizes of the files their runs used |
| Erase a member (Art. 17) | `POST /v1/org/members/{user_id}/erase`: removes them with their tokens, sign-ins, memories, Copilot chats and bulk runs of apps with each row's input (and, if asked, the conversations they started); a bulk run in a deployment, workflow or project a legal hold covers stays and is counted in `held`, and pseudonymises their account when they belong to no other organisation ([Members](accounts.md#members)) |
| Erase a deployment's end user (Art. 17) | by the `user_id` the deployment API was sent: `POST /v1/org/end-users/erase` (admins; one deployment or every one) or `POST /v1/deployments/{id}/end-users/erase` with the deployment's key, so your own systems can answer the request. Their conversations, long-term memories and the files their runs used are deleted. The audit log names them by a hash of the id ([Call a deployment](publish.md#call-a-deployment)) |
| Return the organisation's data (Art. 20, end of contract) | `POST /v1/org/export`: a zip of NDJSON files with every kind of data, the attached files and the workspaces, without credentials, built in the background, downloaded once through a link that works for 15 minutes and deleted after 24 hours (`AGENTCANVAS_ORG_EXPORT_KEEP_HOURS`) ([Exporting the organisation](settings.md#exporting-the-organisation)) |
| Delete the whole organisation (end of contract) | `DELETE /v1/org`: suspended at once, deleted for good after a grace period of 7 days (`AGENTCANVAS_ORG_DELETION_GRACE_DAYS`), which an admin can take back until then ([Deleting the organisation](settings.md#deleting-the-organisation)) |

## Backups and recovery

`infra/scripts/backup.sh` dumps the database and archives the workspaces; `infra/scripts/restore.sh` restores both.
On a managed Postgres, use its point-in-time recovery as well. Keep the master key and `LANGGRAPH_AES_KEY` with the
backups but stored apart from them: without them the secrets and checkpoints in a backup cannot be read
([Backups](deploy.md#backups)).

## The enterprise profile

Most of the protections on this page are settings, and a server starts without them. `AGENTCANVAS_PROFILE=enterprise`
(Helm: `config.profile`) turns them into conditions: every API server and worker checks its settings and its database
role when it starts, and refuses to start while one is missing or weaker, listing all of them at once with what each
is and what it must be. Without the profile (the default) nothing changes.

| The profile asks for | Setting | Left unset |
|---|---|---|
| A production server | `AGENTCANVAS_ENV` is `prod` or `staging` | `prod` |
| Sign-in through your identity provider | `AGENTCANVAS_AUTH_MODE` is `oidc` or `saml`, with the provider's settings. Matura sign-in keeps its tokens in the browser, so it is refused | refused |
| No token in the browser | `AGENTCANVAS_SESSION_MODE` is `cookie` (`HttpOnly` cookies). With `oidc` it needs `AGENTCANVAS_OIDC_CLIENT_SECRET` | `cookie` |
| A second factor at every sign-in | `AGENTCANVAS_OIDC_REQUIRED_AMR` or `AGENTCANVAS_OIDC_REQUIRED_ACR` names what your provider says of one, and nothing a password alone meets. For a provider that enforces it without saying so: `AGENTCANVAS_IDENTITY_PROVIDER_MFA=true`, your own statement ([Multi-factor sign-in](deploy.md#multi-factor-sign-in)) | refused |
| Sign-ins that end | `AGENTCANVAS_SESSION_MAX_HOURS` from 1 to 168 | 24 hours |
| Identity tokens that work once | `AGENTCANVAS_WORKLOAD_TOKENS_ONCE` is `true` ([Service accounts](accounts.md#service-accounts)) | `true` |
| No decision by whoever holds a message | `AGENTCANVAS_APPROVAL_LINKS` is `open` or `off` ([Approval notifications](settings.md#approval-notifications)); links already sent follow it | `open` |
| Sensitive reads in the audit log | `AGENTCANVAS_AUDIT_READS` is `sensitive` or `all` | `sensitive` |
| An audit log outside the database too | one of `AGENTCANVAS_AUDIT_SYSLOG_ADDRESS`, `_SENTINEL_ENDPOINT`, `_DATADOG_API_KEY`, `_S3_BUCKET`, `_SPLUNK_HEC_URL` and `_SINK_URL` ([Security events and audit forwarding](deploy.md#security-events-and-audit-forwarding)) | refused |
| Run content encrypted at rest | `AGENTCANVAS_ENCRYPT_RUN_CONTENT` is `true` | `true` |
| Keys of your own | `AGENTCANVAS_SECRET_KEY` of 32 characters or more, not the development one, and a master key in `AGENTCANVAS_KMS_KEY` | refused |
| Run data that goes | `AGENTCANVAS_RETENTION_DAYS` and `AGENTCANVAS_APPROVAL_EXPIRY_DAYS` from 1 to 180; `AGENTCANVAS_AUDIT_RETENTION_DAYS` not shorter than the conversations' (or 0, for ever). Conversations of a system marked high risk are kept 183 days whatever these say ([The retention floor](ai-act.md#the-retention-floor)) | 90, 90 and 400 days |
| Postgres that keeps organisations apart | `DATABASE_URL` (and `AGENTCANVAS_DATABASE_READ_URL`, `AGENTCANVAS_PERSISTENCE_URL` when set) name Postgres. The role in `DATABASE_URL` is not a superuser, has no `BYPASSRLS`, does not own the tables, and row-level security is on for every one of them ([Database isolation](deploy.md#database-isolation)) | refused |
| Migrations by the owner | `AGENTCANVAS_AUTO_MIGRATE` is `false`: the server's role could not migrate | `false` |
| Code outside the API process | `AGENTCANVAS_SCRIPT_EXECUTION` is `remote`, `docker` or `langsmith`; `AGENTCANVAS_ALLOW_UNISOLATED_SCRIPTS` is off; `AGENTCANVAS_SANDBOX_MCP` is on when `AGENTCANVAS_ALLOW_LOCAL_MCP` is | refused (the sandbox); off (the others) |
| No private addresses | `AGENTCANVAS_EGRESS_ALLOW_PRIVATE`, `AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE` and `AGENTCANVAS_NOTIFY_ALLOW_PRIVATE` are `false` | `false` |
| https | `AGENTCANVAS_PUBLIC_URL` is the `https://` address people use | refused |

The profile also counts every model call. Where an organisation gave [models without a
price](models.md#models-without-a-price) no price of their own, a run under a cost limit that may call one is refused;
**Count nothing for it** cannot be chosen.

A setting you set is never changed: a weaker value stops the start. The column on the right says what a setting you
left alone becomes; those marked *refused* need something only you have.

**Before you switch it on** for a server that already has data:

1. Set the profile where you run the preflight, and run `python -m agentcanvas.doctor`. It lists what the server would
   refuse, and names the organisations that keep their conversations longer than the profile allows.
2. In the profile an organisation may choose to keep conversations for fewer days than `AGENTCANVAS_RETENTION_DAYS`,
   not more. One that chose more, or for ever, **before** the profile was switched on keeps its own number until you
   confirm: nothing is deleted because of the switch alone. The doctor and a warning in the server's log name these
   organisations. Export what they need or place a legal hold, then set `AGENTCANVAS_RETENTION_SHORTEN_CONFIRMED=true`
   and restart: from then on the server's number holds for them too, and their older conversations are **deleted for
   good** within about an hour. Conversations of a system marked high risk are still kept for 183 days, as the AI Act
   asks ([EU AI Act](#eu-ai-act)).
3. When `AGENTCANVAS_KMS_KEY` was empty, follow [Rotating the secret key](deploy.md#rotating-agentcanvas_secret_key),
   so that secrets stay readable under the new master key.
4. Run content written before stays as it was until `python -m agentcanvas.security.run_content seal` encrypts it.
5. Business connectors at private addresses stop working, and everyone signs in once more.
6. Give models of your own a price (0 counts) in **Settings › Models**, or runs under a cost limit that use them are
   refused.

**Settings › Server** shows the profile and whether it holds. The profile does not cover everything: what only you can
decide or check (signed audit checkpoints, token lifetimes, spending caps, your cluster) is in
[the hardening checklist](../trust/hardening.md). On a self-hosted server a builder may still let one step reach your
private network; `AGENTCANVAS_EDITION=hosted` forbids that too.

## Compliance

AgentCanvas holds no certification or attestation of its own: no SOC 2 report, no ISO/IEC 27001 or 42001
certificate, no HIPAA attestation, and no independent penetration test has been published. No data processing
agreement with the maintainers applies, since no data reaches them. Your installation runs under your
organisation's controls: the database, network, backups, access to the servers and the agreements with the model
providers you choose are yours.

The [trust pack](../trust/index.md) is the evidence AgentCanvas provides for your own assessments:

- **Control mappings**: how the built-in controls support [SOC 2](../trust/soc2.md),
  [ISO/IEC 27001](../trust/iso27001.md), [ISO/IEC 42001](../trust/iso42001.md) and the
  [HIPAA Security Rule](../trust/hipaa.md), each control with the code and the test that show it, and the command
  or call that gives evidence from your installation.
- **[Shared responsibility](../trust/shared-responsibility.md)**: what the software does, what you do, and what the
  maintainers do.
- **[A security questionnaire](../trust/caiq-lite.md)** answered by Cloud Controls Matrix domain, and the
  **[cryptography and FIPS 140 statement](../trust/crypto.md)**.
- **[The hardening checklist](../trust/hardening.md)**, which `python -m agentcanvas.doctor --security` checks on a
  running server, naming the setting that closes each gap.
- **[Penetration test readiness](../trust/pen-test.md)** (scope, test accounts, the threat model) and templates for
  a [business associate agreement](../trust/templates/baa.md) and a
  [sub-processor list](../trust/templates/sub-processors.md).

With them, this page, the [Operations reference](operations.md) and the audit log are what your assessment (GDPR,
SOC 2, ISO/IEC 27001, ISO/IEC 42001, HIPAA) can rely on.

AgentCanvas is source-available under the Business Source License 1.1: free for development and evaluation by
anyone, free in production for individuals and for non-profits and education, and under a commercial licence for
every company; each version becomes Apache-2.0 four years after its release. See
[Licensing](licensing.md).

## EU AI Act

When you publish an agent to people in the EU, Article 50 of the AI Act applies to you as its provider or deployer:
people must be told they are interacting with an AI system unless it is obvious (since 2 August 2026), and content
an AI system generates must be marked as such in a machine-readable way (systems already on the market have until
2 December 2026). What AgentCanvas does by default:

- **Disclosure.** The share-link chat page and the chat widget always show an AI notice under the message box,
  which builders may reword per link but not remove (a deployment whose
  [AI-system record](publish.md#ai-system-record) says it serves only your own staff gets wording for colleagues);
  the widget's button is named *AI assistant* unless your site names it otherwise
  ([Share as an app or a chat widget](publish.md#share-as-an-app-or-a-chat-widget)).
- **Marking.** Every answer a deployment gives through its API, MCP, A2A or share link has the header
  `X-AI-Generated: true`, and API results carry `generated_by` with the models that answered
  ([Call a deployment](publish.md#call-a-deployment)).

What stays yours: deciding whether your use is high-risk (Annex III) or needs more than Article 50, labelling deep
fakes and AI-written text published on matters of public interest, keeping the mark when you pass content on, and
telling people about AI in channels AgentCanvas does not render (your own app built on the API, emails or messages
your workflow sends).

## AI-system inventory

ISO/IEC 42001 (Annex A: impact assessment, lifecycle records, event logs), NIST AI 600-1 (governance, pre-deployment
testing, third-party models) and the EU AI Act's deployer duties all ask you to keep an inventory of your AI systems:
what each is for, who answers for it, how risky it is, which models and providers it uses and what testing backs it.
In AgentCanvas each deployment has an [AI-system record](publish.md#ai-system-record) that does most of that work:

| An auditor asks | The record answers from |
|---|---|
| What is it for, who owns it, how risky is it? | The purpose, owner, risk class and rationale people write |
| What data does it handle, and for whom? | The data categories and whether it faces the public |
| Which models and providers (subprocessors)? | The published version's model blocks, backups, app connectors, web APIs, remote agents, judge models and trace export |
| What changed, and who released it? | The version, its changes since the one before, and the audit log's publish entries |
| What stops it misbehaving? | Safety steps, agent add-ons, the budget, the organisation's policies, approval steps and the steps nobody approves |
| What evidence was it tested on? | The release gate, the latest experiment and red-team run, online evaluators' scores |
| How long is its data kept? | Conversation, audit and memory retention, approval expiry, trace redaction |
| What went wrong, and was it reported? | Its AI incidents: written down, or drafted when a high-risk system was rolled back, an alert opened or its guards blocked far more than usual |

A record marked high risk without evaluation evidence or an approval step gets a note, not an error: whether a use is
high-risk under Annex III, and what it then needs, stays your decision. The record is evidence for your own
assessment, not a conformity assessment. For a deployment you mark high risk, AgentCanvas also keeps its logs six
months, drafts a FRIA and a DPIA from the record and keeps an incident register: see
[High-risk AI systems and the AI Act](ai-act.md).

## Reporting a vulnerability

Report it privately through GitHub's private vulnerability reporting, as the
[security policy](https://github.com/marunsct/AgentCanvas/security/policy) describes: never in a public issue. The
policy also lists the supported versions and how quickly reports are answered.

The web server publishes the same contact at `/.well-known/security.txt` (RFC 9116), so scanners and researchers
find it. To have reports about your installation reach your own security team instead, set `SECURITY_CONTACT` and
`SECURITY_POLICY` on the web container ([Deploy and operate](deploy.md#essential-settings)).
