# Owner checklist after the enterprise-readiness work (2026-12-24)

What only the owner can do to finish the work that answers the
[enterprise review of 2026-12-23](enterprise-review-2026-12-23.md): accounts with outside services, live checks
against real tenants, purchases, commitments and publishing. Everything here is built and tested against fakes on
`claude/enterprise-readiness`; none of it has been tried against the real service. The judgment calls behind the work
are in [decisions.md](decisions.md) (2026-12-24), and what changed is in the CHANGELOG's "Enterprise readiness" section.
Tick an item when it is done, and move what is left into [hardening.md](hardening.md) when this page stops being
current.

## Repository and release

- [ ] Turn on code scanning, secret scanning and push protection for the repository (the CodeQL, Semgrep and
  gitleaks jobs report there). [security.yml](https://github.com/marunsct/AgentCanvas/blob/main/.github/workflows/security.yml)
- [ ] Let Actions use `packages: write` and `id-token: write` (the release workflow asks for them), push the first
  signed `v*` tag, then make the GHCR packages (images and the OCI Helm chart) public. Until a tag exists the chart's
  default images point at nothing. [Releases and verifying them](../user-guide/releases.md#cutting-a-release-maintainers)
- [ ] Run the release workflow's dry run once (Actions › release › Run workflow, `dry_run`) before the first tag.
  [Releases](../user-guide/releases.md)
- [ ] Decide what the support policy now calls "not offered yet" or "no fixed schedule yet": how often minor releases
  come out (the draft said every 4 to 8 weeks), the LTS line and its length (the draft said one minor line a year for
  24 months), source escrow (an escrow agent, a deposit on every minor release), commercial support contacts and
  hours. [Support policy](../user-guide/support-policy.md)
- [x] Confirmed by the owner on 2026-12-24: the API's versioning and deprecation commitments: new enum values count as additive; a `Sunset` date is
  no earlier than the release after the one that deprecates; a deprecated item stops working only in a new major
  release. [API › Versioning and deprecation](../user-guide/api.md#versioning-and-deprecation)
- [ ] Decide whether to publish the client libraries to PyPI and npm (they ship only inside the release for now; the
  generated package metadata leaves the licence fields out). [Client libraries](../user-guide/clients.md)
- [ ] Publish the GitHub Action to the Marketplace, if wanted. [Action README](https://github.com/marunsct/AgentCanvas/blob/main/.github/actions/agentcanvas/README.md)

- [ ] Check that the package names on PyPI and npm are free before publishing (not checked here).

- [ ] Merge PR 160 with a merge commit: a squash or rebase brings ten false secret-scan findings back.
- [ ] Dismiss these CodeQL alerts of PR 160 (Security > Code scanning), each checked in the code:

| Alert | Why it is safe |
|---|---|
| `services/knowledge.py` full request forgery | only public addresses, connected to by the checked IP, and each redirect is checked again |
| `api/v1/setup.py` and `api/v1/connectors.py`, request forgery | asking a chosen server is the feature; the address is checked when connecting, no redirects |
| `storage/blob.py` partial request forgery | the operator sets host and bucket; the project id is only an encoded query value |
| `apps/web/src/ui/Markdown.tsx` cross-site scripting through DOM text (PR 162) | the text becomes React elements, never HTML, and a link is kept only when it is http, https, mailto or a page of the app |
| `security/token_hash.py` weak hash | the values are the server's own 24-byte random ones |
| `services/teams.py` weak hash | a cache key in memory, never stored |
| `protocols.py` weak hash | the ETag of a public document |
| `sandbox/deps.py` file mode (2) | takes the right to write away; other users read public packages only |
| `sandbox/service.py` (2) and `api/v1/runs.py`, error shown | the caller's own code or condition, with secrets hidden |
| `ui/Markdown.tsx` DOM text as HTML | only http(s), mailto, `#` and same-site links |
| `canvas/layout.worker.ts` origin | a dedicated worker: only its own page can post to it |
| `adapters/langchain/codegen.py` and the build guide's `compiler/codegen.py`, templates | they write Python, not HTML |
| the build guide's `api/app.py` (2), error shown | tutorial code that is never deployed |

- [x] Decide whether the enterprise profile should also require MFA, audit forwarding and session time limits: it does.

## Editions, licence and sales

- [ ] Decide the editions. Until then the page says "not offered yet", "not published yet" and "ask through a GitHub
  issue" ([Editions and support](../user-guide/editions.md)). Open:
    - whether the licensor runs a hosted service, and its price (per seat or per run, per month?);
    - the price of Business (per server or per seat, per year?) and Enterprise (quoted?);
    - the Standard and Priority support tiers: channel (e-mail or a portal, a named contact), hours and time zone
      (24 × 7 for production down?), first-answer times (the drafts said 1 and 2 business days for Standard, 4 hours
      and 1 business day for Priority), advance notice of advisories, help with upgrades and evaluations, answers to
      security questionnaires;
    - the sales address or page.
- [ ] Set `AGENTCANVAS_LICENCE_CONTACT_URL` (Settings › About's Get a licence) to the licensor's address.
  [Server settings](../user-guide/server-settings.md), [Licensing](../user-guide/licensing.md)
- [ ] Approve How AgentCanvas compares (wording and the competitors' prices quoted) before each release that ships it,
  and check its sources again. The counts there, in the README and in the guide (connectors, actions, app triggers, MCP
  servers, templates, frameworks) are typed by hand on purpose: `test_editions_docs` fails when one is wrong. Its
  "What is not proven yet" goes when the live checks below are done. [How AgentCanvas compares](../user-guide/compare.md)
- [ ] Decide on a public gallery: a repository for its index and packs, and contribution terms. The server comes with
  an index and packs of its own (`apps/api/agentcanvas/registry/gallery`, `make gallery`) that can be hosted as they
  are. Say which licence those packs carry: they name none today.
  [Pack and gallery format](gallery-format.md)

## Trust and compliance

- [ ] Have a native German speaker review the wizards, the Inbox, `apps/web/src/i18n/de.json` and the server's German catalogue, and approve
  the wording of the AI notice in each language. [Languages](i18n.md)
- [ ] Decide which assurances to obtain and update the trust pack's "What the project does not have" as each arrives.
  [Trust pack](../trust/index.md#what-the-project-does-not-have)
- [ ] Commission an independent penetration test and fill its summary. [Penetration test readiness](../trust/pen-test.md#summary-template)
- [ ] SOC 2 (Type II, for a hosted edition) and ISO/IEC 27001 (for the maintainers' organisation), or a decision not
  to. [SOC 2 mapping](../trust/soc2.md), [ISO/IEC 27001 mapping](../trust/iso27001.md), [ISO/IEC 42001 mapping](../trust/iso42001.md)
- [ ] Decide whether to fill the official CSA CAIQ (and list in the CSA STAR registry); the shipped answers are the
  CAIQ-lite. [CAIQ-lite](../trust/caiq-lite.md)
- [ ] Decide whether a FIPS 140 build of the images is offered, and on which base (today: no FIPS-validated module; `LANGGRAPH_AES_KEY`
  checkpoints use AES-EAX, which is not FIPS-approved, unless run-content encryption is on).
  [Cryptography and FIPS 140](../trust/crypto.md#running-where-fips-140-is-required)
- [ ] A business associate agreement for any hosted offering. [BAA template](../trust/templates/baa.md),
  [HIPAA mapping](../trust/hipaa.md)
- [ ] The hosted offering's sub-processor list, and how customers hear of a change. [Sub-processors template](../trust/templates/sub-processors.md)
- [ ] The maintainers' own statements the mappings leave open (personnel security, the security programme).
  [Shared responsibility](../trust/shared-responsibility.md)

## OAuth apps for the business connectors

Each OAuth connector needs a client registered with the provider, entered by an admin in Settings › Connectors. The
redirect URL is `<AgentCanvas address>/oauth/callback` (`AGENTCANVAS_PUBLIC_URL`). Each connector's page lists the
scopes per action; these are all of them.

- [ ] **Slack**: `channels:history`, `channels:read`, `chat:write`, `reactions:write`, `users:read`,
  `users:read.email` (no PKCE). [slack.md](../user-guide/connectors/slack.md)
- [ ] **GitHub**: `repo` (PKCE assumed: confirm). [github.md](../user-guide/connectors/github.md)
- [ ] **Google** (one client can serve Gmail, Sheets, Drive and Calendar): Gmail `gmail.readonly`, `gmail.send`, `gmail.modify`;
  Sheets `spreadsheets`, `openid`, `email`; Drive `drive.readonly`, `drive.file`; Calendar `calendar.readonly`,
  `calendar.events`. Gmail and `drive.readonly` are restricted scopes: the app needs Google's verification before
  people outside the project can connect. [gmail.md](../user-guide/connectors/gmail.md),
  [google_sheets.md](../user-guide/connectors/google_sheets.md), [google_drive.md](../user-guide/connectors/google_drive.md),
  [google_calendar.md](../user-guide/connectors/google_calendar.md)
- [ ] **Microsoft Entra ID** (one app for Outlook, Excel, Teams and SharePoint/OneDrive): `offline_access`,
  `User.Read`, `Mail.Read`, `Mail.ReadWrite`, `Mail.Send`, `Files.Read.All`, `Files.ReadWrite.All`, `Sites.Read.All`,
  `Team.ReadBasic.All`, `Channel.ReadBasic.All`, `ChannelMessage.Read.All`, `ChannelMessage.Send`.
  [outlook.md](../user-guide/connectors/outlook.md), [excel.md](../user-guide/connectors/excel.md),
  [microsoft_teams.md](../user-guide/connectors/microsoft_teams.md), [sharepoint.md](../user-guide/connectors/sharepoint.md)
- [ ] **Atlassian** (Jira Cloud and Confluence): Jira `read:jira-work`, `write:jira-work`, `read:jira-user`;
  Confluence `read:page:confluence`, `read:space:confluence`, `search:confluence`, `write:page:confluence`,
  `write:comment:confluence`; both `offline_access` (no PKCE). [jira.md](../user-guide/connectors/jira.md),
  [confluence.md](../user-guide/connectors/confluence.md)
- [ ] **HubSpot**: `oauth`, `crm.objects.contacts.read`/`.write`, `crm.objects.deals.read`/`.write` (no PKCE); also
  the OAuth app for HubSpot's own remote MCP server in the gallery. [hubspot.md](../user-guide/connectors/hubspot.md)
- [ ] **Salesforce**: an External Client App with `api`, `refresh_token`, `openid` (PKCE).
  [salesforce.md](../user-guide/connectors/salesforce.md)
- [ ] **ServiceNow**: an OAuth endpoint on the instance, scope `useraccount` (no PKCE).
  [servicenow.md](../user-guide/connectors/servicenow.md)
- [ ] **Zendesk**: a confidential OAuth client, `read`, `write` (no PKCE). [zendesk.md](../user-guide/connectors/zendesk.md)
- [ ] **Notion** (public integration; no scopes, no PKCE; check its token exchange).
  [notion.md](../user-guide/connectors/notion.md)
- [ ] **Linear**: `read`, `write`, `issues:create`, `comments:create` (check `searchIssues`).
  [linear.md](../user-guide/connectors/linear.md)
- [ ] **Asana**: `workspaces:read`, `projects:read`, `tasks:read`, `tasks:write`, `users:read`, `stories:write`
  (check `stories:write`); also the OAuth app for Asana's remote MCP server. [asana.md](../user-guide/connectors/asana.md)
- [ ] **Box**: the OAuth app for Box's remote MCP server in the gallery.
  [Connect to other agents and tools](../user-guide/agents-and-connectors.md)
- Airtable and Stripe take an API key, Twilio an account SID and token: no app to register.

## Live checks (built against fakes)

- [ ] Apply each Terraform reference architecture once in a test account (AWS, Google Cloud, Azure) and run
  `helm test`; it has only been checked offline. On Google Cloud, `kms_location` must match the bucket's location.
  [Reference architectures](../user-guide/reference-architectures.md)
- [ ] If the run archive is turned on, include the bucket's `runs/` objects in backups (turn on bucket versioning).
- [ ] Load on real hardware (two API servers and two workers were measured on a shared desktop on 25 December): the
  medium and large sizing tiers (estimates today), a 24-hour soak, chaos on Kubernetes and the read replica under load. [Sizing](../user-guide/sizing.md)
- [ ] A smoke test of each of the 22 connectors on a real account: connect, Check the connection, one read, one write
  in a test space, and each trigger. `make connector-check` runs the offline part.
  [Connectors](../user-guide/connectors/index.md), [Writing a business connector](connector-authoring.md)
- [ ] Permission mirroring: confirm `drive.readonly` and `Files.Read.All` are enough to list a file's permissions on
  real Google Workspace and Microsoft 365 tenants. [Knowledge](../user-guide/knowledge.md)
- [ ] Knowledge sync from a real Drive folder, S3 bucket, SharePoint library and Confluence space.
  [Knowledge](../user-guide/knowledge.md)
- [ ] SAML sign-in against Okta, Entra ID, ADFS and Keycloak (sign-in, groups, step-up, single logout on both bindings).
  [Sign-in with SAML 2.0](../user-guide/deploy.md#sign-in-with-saml-20)
- [ ] Cookie sessions with a real OIDC provider (confidential client, back-channel logout).
  [Deploy and operate](../user-guide/deploy.md)
- [ ] Workload identity from a real GitHub Actions job and a Kubernetes service-account token, and the GitHub Action
  end to end. [CI](../user-guide/ci.md), [Command line](../user-guide/cli.md)
- [ ] The CI files the round trip writes for GitLab, Bitbucket and Azure DevOps, run on each provider.
  [CI](../user-guide/ci.md)
- [ ] The Git round trip on GitLab, Bitbucket Cloud (form fields, `%2F` in paths), Azure DevOps (diffs and commits on
  api-version 7.0) and GitHub Enterprise Server, and with a GitHub App. [Export](../user-guide/export.md)
- [ ] The wizards and pickers once each with real Google, Microsoft, Slack and Zendesk accounts. For Google, switch on the
      Drive API, add `drive.metadata.readonly` to the OAuth app (the sheet picker) and check whether Google's
      verification applies.
- [ ] Notices to a real Microsoft Teams workflow webhook; look at the new top bar on a laptop and a phone.
- [ ] Publish the workflows that use workspace code again: older versions still run the live files (FIX-14).
- [ ] Each instant app trigger once with a real GitHub, Slack, Stripe and Zendesk account.
- [ ] Slack and Teams channels on a real workspace and tenant (messages, threads, approvals on cards).
  [Talk to a deployment from Slack or Teams](../user-guide/channels.md)
- [ ] E-mail triggers from a real IMAP mailbox, Mailgun, SendGrid and Postmark; vendor webhook signatures (Zendesk's
  and Twilio's idempotency headers are unconfirmed). [Publish](../user-guide/publish.md)
- [ ] KMS: Azure Key Vault / Managed HSM and Vault Transit as master key, and an organisation's own key (revoke it
  and watch secrets become unreadable). [Security › Encryption](../user-guide/security.md#encryption)
- [ ] Secret references against real Vault KV v2, Azure Key Vault, AWS Secrets Manager and Google Secret Manager.
  [Security](../user-guide/security.md)
- [ ] Audit destinations: a TLS syslog receiver, Microsoft Sentinel, Datadog Logs, an S3 bucket, and checkpoints
  under real S3 Object Lock (`python -m agentcanvas.audit verify --checkpoints`). [Operations](../user-guide/operations.md)
- [ ] Blob store, object workspace storage and backups against a real S3-compatible bucket; one full restore drill
  on Helm, including the restore Job. [Disaster recovery](../user-guide/disaster-recovery.md)
- [ ] Helm on a real cluster: worker tier with KEDA and HPA, sandbox autoscaling, `helm test`, the backup alerts
  (they need kube-state-metrics), and the CI step that relaxes AppArmor for the sandbox tests.
  [Deploy and operate](../user-guide/deploy.md), [Operations](../user-guide/operations.md)
- [ ] The sandbox in Docker mode for real: pinned packages, JavaScript steps (Node 22.13 or later; the default image
  has it only with `WITH_MASTRA=true`), the runtime and seccomp settings.
  [Workspace](../user-guide/workspace.md), [Server settings](../user-guide/server-settings.md)
- [ ] The deploy kit of each export framework on Cloud Run, ECS and Container Apps (only the OpenAI Agents service ran
  under its real SDK here; CI builds the others).
  [Export](../user-guide/export.md)
- [ ] The browser specs written but not run here: `operator.spec.ts`, `apps.spec.ts`, the Publish-in-viewport check
  in `fit.spec.ts`, the HELP-9/10 spec changes and `settings.spec.ts` (it mocks the old stop answer).

## Known limits and follow-ups

Left open by the work packages and not fixed by a later one. Each is a candidate for [hardening.md](hardening.md).

### Security and identity
- Row-level security: the CI job `api-app-role` runs the database tests as the API's own role
  (`scripts/test-app-role.sh`), not the whole suite. In-process cross-organisation deployment calls inherit `REQUEST_ORG`.
- Cookie sessions need one origin (no CORS credentials); an open event stream is not cut when its session ends.
- SAML: no encrypted assertions (the libraries in use have no XML Encryption); one identity provider per server, not
  per organisation; switching a server from OIDC to SAML gives people new accounts; no route-scan test in SAML mode.
- Custom roles are not in the organisation export, and SSO group mapping and SCIM give built-in roles only.
- Service accounts: `GET /v1/me` with a confined token shows the organisation's permissions; GitLab and Bitbucket
  give a job one identity token, traded once: jobs with several commands need this version of the command line.
- Audit: an API token's first use is not a sign-in event; refused cookie sign-ins are not per organisation;
  sign-in events are recorded once per replica. No syslog mTLS or RELP; no API or page for the last checkpoint; batch
  payload sizes are not enforced; entries removed within the hour before the next checkpoint go unnoticed.
- KMS: no serve-stale during a KMS outage; the legacy share token column awaits a contract migration.
- Secret references: no ARN references, no KV v1, single-segment mounts, no per-organisation credentials; a run that
  starts when a reference is due waits for the read (up to 10 s).
- Run content encryption: sealing existing rows does not re-encrypt existing checkpoints; a policy change takes up to
  30 s to reach every server; a data-subject search on `Run.context` misses sealed rows (it finds them through
  `Thread.end_user`).
- Teams: the client secret's expiry is not warned about; GCC, multi-tenant bots and `Action.Execute` are not covered;
  one card with several approvals is replaced whole; no start-over command. Slack: Enterprise Grid `team_id`
  mismatches are refused; a crash after the 200 and before the run starts loses the message; approval updates are not
  sent through the outbox.
- Teams markdown links in AI-written text are not escaped; W130 does not cover connector write actions; project
  table rows are not under retention.

### Operations
- The worker tier: no alert when no worker is running; a dispatch waiting in the queue holds the IR and input in
  plain text; PgBouncer in transaction mode falls back to polling; a running run handed over after a restart skips the
  policy and hold checks (queued ones are re-checked).
- Shared run events write a row per token (write volume), a mirror retry may repeat events, and the default two API
  replicas now write run events to the database.
- Blob store: one store per process; blobs of cascade-deleted rows linger about 30 hours; usage over 400 days is slow.
- Workspaces in object storage: full bundles, not incremental; synchronous read paths may see a stale copy. Backups
  leave out the attached-file bucket (replicate it; `agentcanvas.ops.verify` lists what is missing), have no CI step,
  and `backup.sh`/`restore.sh` were not rewritten; a restore during an upgrade relies on `waitIdleSeconds`. Uploads in
  parts were tested against a fake bucket only.
- `infra/scripts/upgrade.sh` ran against compose prod in containers on 25 December: 1,060 requests during an upgrade, 4
  refused while the web server's container was replaced (under a second), and an image whose servers do not start stopped
  it with the old ones serving. Not tried there: its backup step, open streams, and two releases with different database
  schemas. The PgBouncer option ran against a real PgBouncer, not in a
  cluster, and its test is skipped where `pgbouncer` is not installed. Its image, `edoburu/pgbouncer`, is a third
  party's, pinned by digest: accept it or mirror your own.
- Operator console: switching organisation within a minute may not move the default.
- Sandbox: scale-down removes busy pods first (connector WebSockets are cut); when every sandbox is busy, `/readyz`
  is degraded, `helm test` fails and drains wait; no seccomp installer and no Grafana panel; children cannot change
  uid without `CAP_SETUID`; with concurrency above 1 the after-call cache check is weaker; Docker mode does not
  clean up install sets.

### Evaluation and AI quality
- Guards: no guard before the model call; the guard snapshot is cached for a few seconds. Not checked by organisation
  guards: Script steps, custom blocks, exported apps, pictures and audio. With only a safety block (no organisation
  guard), a failed run's full error text is still in its result (its stream says only what failed).
- Event handlers that run the draft are missing from the list of draft triggers.
- Rollouts: the shadow queue is not durable (at most 8 per server, in memory); shadow runs on share-link files may be
  refused, and may look faster, as their tools that change things are not called; one very slow run still moves the
  mean the time rule compares.
- Knowledge quality: filters and
  reranking work on LangGraph only; HTTP rerankers are not priced; pinned passages skip retrieval guards; a metadata
  filter is not access control.
- Model registry: the refusal of unpriced models is checked at run start only; custom models are not in the
  organisation export. Only LangGraph runs time their model calls (CrewAI and OpenAI Agents never qualify for
  "fastest"); quality reads at most 20,000 recent scores; after a hand-over `run.models` keeps only the continuing
  server's part; no retiring-model banner outside Settings.
- Online evaluation and the AI Act: incident drafts send no outbound webhook; the 183-day floor does not cover stored
  files or the event log and is lost if the deployment is deleted; a cancelled fresh run is scored with an empty
  input.
- Calibration runs in the request (a proxy may time out at 200 runs) and only the latest is kept. Dataset generation
  has no per-person rate limit and no `max_tokens`.
- Saved prompts: the code export and inline red-teaming see the text as last synced, not the label's current version.
- The Copilot: `num_ctx` is set for the Copilot's features only (workflow runs and the Playground on Ollama do not
  set it); the Deep Agents engine lacks the broken-JSON retry and the empty-reply nudge.

### Connectors and knowledge
- Imports: there is no Dify importer; n8n steps of Notion, HubSpot, Linear and others we have connectors for stay TODOs
  that name the connector; steps after a list read its first item only; a password written inside a text is not
  recognised as one.
- Bursts of run starts were measured on one API process only, not across several or with the worker tier. Accepting a
  Copilot proposal that has files still takes a second database connection while it holds a lock.
- An organisation's own connectors work as canvas blocks (FIX-4), but an OpenAPI import never declares triggers or
  knowledge sources, and the Copilot does not suggest them. Confluence browsing lists spaces only.
- Triggers: "Read now" runs inside the request; no true incremental delta; a poll reads up to 10 pages
  and says when older items were left. List actions read up to 5 pages. Knowledge sources use an app's default account.
- One OAuth client per provider per server (Google's is shared by four connectors).
- Knowledge sync: Sync now runs in the request (100 files); Drive browsing covers My Drive only; S3 reads whole
  objects. Permission mirroring: OIDC and SAML group claims are not stored; permission lists are read one page only;
  SharePoint site groups are not expanded; one permission call per file per sync (rate limits can hide files);
  people who can open the knowledge base in the app still see every document there.
- Exports put an API key in a query parameter when the provider wants it there (listed in `GAPS.md`).
- Packs: the screenshot is not shown.

### Developer platform
- The client and command line packages carry AgentCanvas's own licence (BSL). Many companies avoid such a licence in a
  client library: decide whether these packages get an open one before the first release publishes them.
- Importing a project from the settings page takes a zip of up to 14 MB.
- Environments: no page to run the draft as an environment;
  `$var` is not read in URL fields or in exports other than LangChain's, and no validator rule catches an unknown one;
  knowledge, digests, trace export and the Copilot's `list_secrets` read the all-environment value. Each environment
  compiles its own graph and sandbox runner.
- Release notifications are one attempt (no outbox), the requester is not told the decision, and release history is
  not backfilled.
- API conventions: the web app's audit and experiment pages still use `before`/`offset`; a lost idempotency claim
  blocks its key for 10 minutes.
- Projects as code: no web page for plan and apply; manifests carry no versions, uploaded documents, or hidden, binary
  or over 1 MB workspace files; id references inside the IR are carried as-is; the CLI could show IR diagnostics in its plan, and pins the
  client version (`make clients` after each release cut).
- Clients: the 13 event-stream routes are listed by hand; the sync client is not run in-process in tests.
- The Git round trip with the GitHub App lets any builder in an allowed organisation connect any repository the App
  is installed on; concurrent branches can conflict on a shared CI root file.
- The organisation library: pinning has no review step; a library version's `requirements.txt` is not installed
  automatically.
- Exported services: CI time grows by two image builds. The API reference's search index is about 3.2 MB.
- Webhook triggers: test vectors from vendors' documents exist only for Stripe, Shopify, Zendesk, Typeform and
  Mailgun; nginx's error log shows a secret webhook path.

### Helpfulness and the web app
- People who only run apps cannot switch on their own e-mail notices (the organisation's apply). The Live page, quoted
  provider errors, stored trigger errors and the approval-link page's refusals are in English only. **Read rows** has not met
  a real Google or Microsoft tenant.
- Runs' From column cannot tell a schedule from a webhook.
- Apps: the gallery shows no project name; share-link
  visitors cannot download files; the top bar is crowded at 1280 px.
- Bulk runs: repeated policy refusals do not stop a batch; the results CSV of a large batch is built in one request;
  no Runs-page control for builders' summary links.
- Wizards: alerts by e-mail only; a slow model server delays the
  Go-live checklist; turning on triggers points deployment-less triggers at production.
- Not done from HELP-9/10: an FAQ bot template; the ticket triage, onboarding buddy and résumé screening templates are
  unchanged; no inline rich prompt editor.
- An exported LangGraph app keeps send-once claims in memory; the other frameworks' exports keep them in their database or
  their runs folder. SMTP partial refusals count as sent.
- Languages: the canvas, run views, most of Settings, the Copilot, role names and most server error messages are still
  English only. Server plurals know one/other.
