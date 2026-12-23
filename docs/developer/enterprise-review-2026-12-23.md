# AgentCanvas — independent enterprise and product review, 2026-12-23

Six independent reviews by Fable 5.2 agents, each from one angle, on branch `claude/review-fixes`: enterprise
security and compliance, enterprise operations and scale, helpfulness to real users, competitive position, developer
platform, and AI quality and governance. They read the code, user docs and deploy files; none of them saw the earlier
reviews of today. The competitive review used public web sources (listed at the end); the others used general
knowledge for market comparisons. Nothing was run.

**Checked by hand afterwards** (the claims the conclusions lean on): no git tags; triggers are
`Literal["webhook", "cron"]` (`apps/api/agentcanvas/services/triggers.py:167`); sign-in is `dev | oidc | matura`, no
SAML anywhere (`settings.py:36`); 30 app connectors (`registry/mcp_gallery.json`) and 44 blocks, none of which sends
an email, posts a message or writes a row as a flow step; publishing takes only an environment, a message and an
override reason, with no promote endpoint (`api/v1/deployments.py:70`); the licence requires a commercial licence for
every company's production use (`LICENSE:47`); a failed run raises an internal `run.failed` event
(`services/events.py:298`) but no notification is sent. All hold.

## Scorecard

| Angle | Score | In one line |
|---|---|---|
| AI quality, trust and governance | **7/10** | Evaluate-and-govern loop is excellent; production change control and guardrail depth are not |
| Enterprise security and compliance | **6.5/10** | Controls are strong and verifiable; no SAML, no assurance evidence, coarse roles, opt-in AI controls |
| Enterprise operations and scale | **6/10** | Day-2 mechanics 8/10; release, support, licensing and scale proof 3–4/10 |
| Developer platform | **6/10** | API, export and testing foundations are excellent; no environments promotion, CLI/SDK or service identities |
| Helpfulness to real users | **5.5/10** | ~8 for AI engineers, ~3.5 for business users: the first and last mile of every job is missing |
| Competitive position | **5/10** | Deepest engineering of any visual builder; far behind on reach and on being buyable |
| **Overall enterprise readiness** | **≈6/10** | Ready for an engineering-led departmental pilot behind the company's IdP; not for enterprise-wide rollout or regulated procurement |

## Verdict

AgentCanvas is an unusually deep product for its stage. Every reviewer independently found the engineering above its
peer group: a hash-chained audit log with SIEM forwarding, SCIM and MFA step-up, KMS envelope encryption, an
egress-proxied sandbox, durable runs that survive redeploys, a database-backed run queue, spending caps, real metrics
and runbooks, a clean and fully documented OpenAPI contract, release gates with evaluation, online evaluation with
drift alerts, red teaming, an AI-system record for the EU AI Act — and export to ten agent frameworks, which no
competitor offers.

The gap is not depth but **reach and packaging**. Three things stop an enterprise today, and every reviewer hit at
least one of them:

1. **It can't be bought or installed as a product.** No tagged release, no published or signed image, no chart in a
   registry, no price list, no support terms or SLA, no certification or pen-test summary, a licence that requires
   every company to negotiate through a GitHub issue, and no hosted trial. (Operations, security, competitive,
   developer platform.)
2. **Agents can't reach where work happens.** Triggers are webhook (with a custom signature no SaaS can send) and
   cron; there is no "when an email arrives", no Slack or Teams bot, no action step that sends an email or posts a
   message, 30 developer-leaning connectors against hundreds or thousands elsewhere, and no knowledge sync from
   SharePoint, Drive or Confluence. Every template ends at "ready to send". (Helpfulness, competitive, developer
   platform, AI quality.)
3. **Production change control is thin for teams.** One builder can publish to production alone, publish always
   ships the current draft (no promoting the version staging tested), secrets are shared across environments,
   tokens are personal, there are four fixed roles, and policies are enforced at publish but not at run time.
   (Security, developer platform, AI quality.)

## Where AgentCanvas wins

- **Portability.** One workflow compiles to ten frameworks with a report of what does not carry over; imports from
  n8n, Flowise, Langflow and OpenAI Agents. The answer to lock-in fears. (`adapters/`, `importers/`,
  `docs/user-guide/switching.md`)
- **Evaluation and release discipline in a self-hostable visual builder.** Datasets, eleven evaluator kinds,
  experiments with pass@k and simulated users, red team, release gates with max-drop against live, record-as-test,
  online evaluation with drift alerts, annotation queues. Only LangSmith, Google and AWS reach this level, and none of
  them is a visual builder you can self-host.
- **Debugging.** Breakpoints, time travel and fork, pinned and mocked steps, cost per step, Explain in plain words,
  "Ask the Copilot why".
- **Governance evidence.** Audit chain with verify, SCIM, MFA, IP allow-lists, kill switch, spend caps, CEL policies,
  four-eyes approvals, EU AI Act Article 50 marking and a per-deployment AI-system record.
- **Protocol-first publishing.** REST, SSE, MCP server, A2A, AG-UI, chat page and widget; per-person OAuth for
  connectors; fingerprint-pinned MCP tools.
- **Human-in-the-loop.** Inbox, deciders, escalation, reminders, approve by email and Slack, MCP elicitation —
  better than most competitors.
- **Operations.** Drain and hand-over on SIGTERM, orphan takeover, expand/contract migrations, concurrent index
  builds, backup and restore with manifests, ~30 metrics, OTel, GenAI trace export, 13 alerts with runbooks, a
  hardened Helm chart.

## What blocks enterprise adoption, ranked

| # | Gap | Severity | Raised by |
|---|---|---|---|
| 1 | **No release artefacts**: no tags, no published/signed multi-arch images, no OCI chart, no SLSA provenance, SBOM only in CI, no air-gap bundle | Blocker | Ops, security, developer |
| 2 | **No commercial path**: BSL with every company paying, purchase via GitHub issue, no price list, support tiers, SLA, LTS or continuity statement; single-maintainer risk | Blocker | Ops, competitive, developer |
| 3 | **No assurance evidence**: no SOC 2 / ISO 27001, no pen-test summary, no control mappings (SOC 2, ISO 27001/42001, HIPAA), no CAIQ, no shared-responsibility matrix | Blocker (regulated) | Security, competitive |
| 4 | **No SAML 2.0** (OIDC only; Google needs a broker) | Blocker (many enterprises) | Security, competitive |
| 5 | **No action/channel layer**: no send-email, post-message, HTTP or add-row flow steps; no Slack or Teams bot; results go nowhere; no failure notification | Blocker (business users) | Helpfulness, competitive |
| 6 | **Developer-only triggers**: webhook with a custom HMAC header only, cron; no app-event, email or form triggers | Blocker (business users) | Helpfulness, competitive, developer |
| 7 | **No environment promotion**: publish pins the current draft; no promote, rollback-by-repoint, per-environment secrets or publish approval; no canary or traffic split | Major (blocker for regulated) | Developer, AI quality |
| 8 | **Coarse identity for automation**: four fixed roles, no custom roles, no publisher or auditor role, personal tokens only, no service accounts, no scopes | Major | Security, developer |
| 9 | **AI controls are opt-in**: policies not enforced on draft runs; guardrails are regex/phrase-list blocks a builder may leave out; no external guard provider, no mandatory org guards, no MCP allow-list registry; red team is a canary smoke test | Major | Security, AI quality |
| 10 | **Integration breadth**: 30 MCP connectors (3 with OAuth) vs 400–8,000 elsewhere; no knowledge sync (SharePoint, Drive, Confluence, Notion, S3); no reranker or metadata filters | Major | Helpfulness, competitive, AI quality, developer |
| 11 | **Isolation and data protection**: row-level security only in Matura mode, not OIDC; run content plaintext in Postgres; no per-org BYOK; no Azure Key Vault or HashiCorp Vault; audit omits reads and sign-ins | Major | Security |
| 12 | **Scale architecture and proof**: runs execute in the API process with only a per-org cap; single Postgres and an RWX volume; no multi-region, RPO/RTO or sizing guide; one k6 test; static sandbox capacity | Major | Ops |
| 13 | **No CLI, SDK or declarative apply**: only workflows are files; triggers, gates, policies, datasets and deployments are not; no project import | Major (platform teams) | Developer |
| 14 | **No operator plane**: no cross-org admin console or API (tenants, usage, quotas, suspend, chargeback) | Major (platform teams, MSPs) | Ops |
| 15 | **No way for a non-engineer to get an instance or share a tool**: no hosted trial; share is chat-only; no run-only role, form apps or bulk CSV runs | Major (business users) | Helpfulness |

Smaller items the reviewers raised: exports themselves are under the BSL, which weakens "code you can leave with";
only the LangGraph export has a deploy kit; custom blocks cannot be shared across projects or bring their own
dependencies; Git sync is GitHub-only with a PAT; no organisation-wide event webhooks (`run.failed`,
`deployment.published`); inconsistent pagination and no idempotency keys; OIDC tokens in `sessionStorage` and no
"sign out everywhere"; no gVisor/Kata option for the sandbox; the kill switch doesn't block new runs; default
retention (90 days) is below the six months the EU AI Act asks of high-risk deployers; no FRIA/DPIA template or
incident register; UI in English only; no voice.

## Most valuable additions, by value and effort

| # | Addition | Who wants it | Effort |
|---|---|---|---|
| 1 | **Release train**: tagged semver, signed multi-arch images with SLSA provenance and SBOM, OCI Helm chart, per-release upgrade notes, air-gap bundle, an LTS/support policy | Procurement, security, on-prem buyers | M |
| 2 | **Commercial clarity**: published editions and prices, an order path that isn't a GitHub issue, support tiers, a free small-team or evaluation tier; consider a permissive licence for the export runtime | Every buyer | S (policy) |
| 3 | **Result delivery and failure alerts**: per workflow and schedule, send the output to email, Slack or a webhook; notify on failure or N failures in a row | Everyone running schedules | S |
| 4 | **Inbound webhooks anyone can call**: secret-URL token and vendor signature presets (GitHub, Stripe, Slack, Zendesk), field mapping without Jinja | Automation builders | S |
| 5 | **Service accounts with scoped, project-bound tokens**, idempotency keys, one pagination convention | CI owners, security reviewers | S–M |
| 6 | **Action steps and channels**: Send email, Post to Slack/Teams, HTTP request, Add row; a Slack app and a Teams bot per deployment with in-thread approvals; email-in trigger | Business users, IT, the Copilot Studio comparison | M–L |
| 7 | **Environment promotion**: promote a tested version, one-click repoint/rollback, environment-scoped secrets and connections, required reviewer per environment; later canary with auto-rollback on online-eval alerts | Platform leads, risk | M (canary L) |
| 8 | **MCP registry browser** with one-click remote connectors (reusing the OAuth plumbing), then ~20 first-class business connectors (Gmail/Outlook, Sheets, Jira, ServiceNow, Zendesk, HubSpot, Salesforce) | Builders, ops teams | S–M, then L |
| 9 | **SAML 2.0** (native or a supported Keycloak/Dex recipe), **custom roles**, RLS in every sign-in mode | IAM teams, security architects | M–L |
| 10 | **Runtime AI policy gateway**: org-enforced model allow-list, mandatory guards around every model and tool call, approved connector catalogue, pluggable DLP (Presidio, Bedrock Guardrails, Azure Content Safety), guard telemetry; agentic red-team packs (indirect injection via tools and knowledge) | CISO, AI governance | L |
| 11 | **Knowledge sync**: SharePoint/OneDrive, Google Drive, Confluence, Notion, S3 with schedules, then permission mirroring; reranking and metadata filters; an "unanswered questions" report | Enterprise RAG buyers | M each |
| 12 | **Form apps and a run-only role**: a form and results page per deployment, an internal apps gallery, bulk CSV runs | Teams adopting a builder's work | M |
| 13 | **`agentcanvas` CLI, GitHub Action, Python and TypeScript clients**, a project manifest that round-trips everything | Platform and DevOps engineers | M (clients alone S) |
| 14 | **Outcome wizards**: "handle my support inbox" asks for the mailbox, knowledge and approver and produces a triggered, delivering workflow with a Go-live checklist | Analysts, business users | M |
| 15 | **Trust pack**: pen-test summary, SOC 2 / ISO 27001 / ISO 42001 / HIPAA control mappings, CAIQ, shared-responsibility matrix | Procurement, GRC | M (the audits themselves are external) |
| 16 | **Run-worker tier** scaling on queue depth with per-project quotas and fair queueing; object-storage workspaces; sizing guide, soak and chaos results, SLOs; operator console | SREs, platform teams | L |

## A suggested sequence

- **Now (weeks):** 1, 2, 3, 4, 5. Small, and each removes an objection in every sales conversation: you can install
  it, buy it, trust its releases, and it tells you when something fails.
- **Next (a quarter):** 6, 7, 8, 9, 12, 13. Reach (Slack/Teams, actions, connectors) and team workflow (promotion,
  roles, CLI) — the two things that lose head-to-head comparisons today.
- **Later:** 10, 11, 14, 15, 16. The runtime AI gateway, knowledge sync, outcome wizards, certifications and the
  scale-out architecture.

## Positioning

The reviewers agree on the wedge: **"design visually, gate with evaluations, ship as code on your framework."**
AgentCanvas is ahead of everyone on that combination, and it is what an engineering team standardising on a code
framework wants. Competing head-on as a general automation tool against n8n, Zapier or Copilot Studio means closing
the integrations and channels gap first; selling to regulated enterprises means the trust pack, SAML and promotion.

## By angle (summaries)

### Enterprise security and compliance — 6.5/10
Above its peer group (Flowise, Langflow, Dify community, n8n self-hosted) on controls; honest security page. Passes a
departmental pilot behind the company's IdP and network; would not pass procurement at a bank or hospital. Main gaps:
assurance evidence, SAML, coarse roles and personal tokens, runtime AI policy, audit of reads and sign-ins, PII
detection limited to six regex types, no Azure Key Vault or Vault, no signed artefacts or SAST, tokens in
`sessionStorage`, container-level sandbox only.

### Enterprise operations and scale — 6/10
Durable execution, run queue, spending caps, metrics, alerts with runbooks and scripted backup are unusually thorough.
It serves hundreds of users well; thousands and multi-region are unproven. Main gaps: release artefacts, commercial
and support terms, no managed option or operator plane, runs inside API pods, single Postgres plus RWX volume, thin
scale evidence, static sandbox capacity, no SLOs, Compose upgrades take downtime, Helm backups only to a local PVC.

### Helpfulness — 5.5/10
Time to first value is excellent (a no-key demo model runs all 38 templates; a four-step guided build; a Copilot
that plans, builds, tests and explains). Time to production for a business job is days of engineering. By job:
document Q&A is the strongest; approvals are excellent until nothing happens after approval; support inbox, research,
Slack/Teams and "every morning" all stop at the first or last mile.

### Competitive position — 5/10
Ahead on export (unique), evaluation in a self-hostable visual builder, debugging, governance evidence and protocols.
Behind on integrations (30 vs 400–8,000), channels, app triggers, enterprise data connectors, marketplace, managed
cloud with public pricing, certifications and licence (competitors are free to self-host or open-core).

### Developer platform — 6/10
OpenAPI 3.1 with 340 documented operations, drift-checked in CI; RFC 9457 errors; ETags; a versioned IR with
migrations; exports with deploy kits and tests that CI really deploys; release gates; record-as-test; Git round trip
with semantic-diff pull requests; MCP/A2A/AG-UI; workspace nodes, tools and events; an adapter SPI with a conformance
kit. Main gaps: promotion and environment-scoped config, CLI/SDK/declarative apply, service accounts, connector
breadth and webhook verification, BSL on exports and second-tier non-LangGraph exports, no shared block library or
per-project dependencies, GitHub-only sync.

### AI quality, trust and governance — 7/10
The strongest angle: regression gates on the exact workflow being published, serious evaluators, online evaluation,
annotation, time travel, Explain, a model gateway with backups and routing, budgets, four-eyes, CEL policy, AI-system
record and disclosure. Main gaps: no change approval or staged rollout; shallow, voluntary guardrails; red team is a
smoke test without indirect injection; a static model catalogue where unpriced local models escape USD budgets; no
reranker or source sync; partial readiness for high-risk AI Act use; best-effort online evaluation without judge
calibration; no per-end-user limits; no prompt registry. Worth checking: whether streamed tokens reach an end user
before an output guard runs.

## Sources (competitive review)
n8n.io/pricing; dify.ai/pricing and dify.ai/pricing/dify-enterprise; microsoft.com Copilot Studio; langchain.com/pricing
and docs.langchain.com/langgraph-platform/plans; aws.amazon.com/bedrock/agentcore/pricing; cloud.google.com Gemini
Enterprise; zapier.com/l/agents-pricing; relevanceai.com pricing; zenml.io CrewAI pricing. Several competitor figures
are vendor-stated or conflict between sources; Flowise and Langflow are from prior knowledge.
