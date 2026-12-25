# Hardening checklist

What to set before an AgentCanvas server holds real people's data, in the order a security reviewer asks about it.
Most items are one setting. The server checks the ones its settings show:

```
python -m agentcanvas.doctor --security          # in compose: docker compose -f infra/compose.prod.yml exec api ...
python -m agentcanvas.doctor --security --json   # one JSON object per check, for a pipeline
```

It reads the settings and the database only (no identity provider, no model, nothing else), prints one line per
item, and names the setting that closes each gap. `ERROR` lines (a combination the server refuses to start with, a
database it cannot reach) make it exit 1; `WARN` lines are the gaps below. Keep its output with your change record:
it is evidence of how the server was configured on that day.

`AGENTCANVAS_PROFILE=enterprise` makes H1, H2, H3, H4, H10, H12, H13, H15, H17, H18, H19, H22, H23, H25 and H32
conditions of starting: the server refuses to start while one is not met
([The enterprise profile](../user-guide/security.md#the-enterprise-profile)). The others stay yours to set.

The **doctor** column names the line of `--security` that checks an item; items with none are yours to check, and
say how. Settings are environment variables ([Server settings](../user-guide/server-settings.md)); Helm values are in
`infra/helm/agentcanvas/values.yaml`.

## Identity and access

| # | Item | How | doctor |
|---|---|---|---|
| H1 | The server runs as production | `AGENTCANVAS_ENV=prod` (or `staging`): development defaults (sign-in `dev`, the default `AGENTCANVAS_SECRET_KEY`, workspace code in the API's process) are then refused at start | `environment` |
| H2 | People sign in through your identity provider | `AGENTCANVAS_AUTH_MODE=oidc` or `saml` ([Sign-in](../user-guide/deploy.md#sign-in)) | `identity` |
| H3 | Every sign-in shows a second factor | `AGENTCANVAS_OIDC_REQUIRED_AMR` (for example `["mfa"]`) or `AGENTCANVAS_OIDC_REQUIRED_ACR`. For a provider that enforces it without saying so, state it with `AGENTCANVAS_IDENTITY_PROVIDER_MFA=true` and keep the provider's policy as evidence. Otherwise each organisation can require it of its members ([Multi-factor sign-in](../user-guide/accounts.md#multi-factor-sign-in)) | `multi-factor` |
| H4 | The browser holds no identity-provider token; sessions end | `AGENTCANVAS_SESSION_MODE=cookie` with `AGENTCANVAS_SESSION_IDLE_MINUTES` and `AGENTCANVAS_SESSION_MAX_HOURS` above 0 ([Cookie sessions](../user-guide/deploy.md#cookie-sessions)) | `sessions` |
| H5 | API tokens expire | `AGENTCANVAS_MAX_TOKEN_DAYS` (an organisation may set less) ([API tokens](../user-guide/accounts.md#api-tokens)) | `token lifetime` |
| H6 | Nobody approves their own run's request | `AGENTCANVAS_APPROVE_OWN_RUNS=false` (or per organisation); and separation of duties per organisation ([Separation of duties](../user-guide/accounts.md#separation-of-duties)) | `four eyes` |
| H7 | Organisations' IP allow-lists are in force | leave `AGENTCANVAS_IGNORE_ORG_NETWORKS` off; it is an emergency switch ([Allowed networks](../user-guide/accounts.md#allowed-networks)) | `network allow-lists` |
| H8 | Members come and go with your directory | SCIM from your identity provider, roles from its groups ([SCIM](../user-guide/accounts.md#provisioning-from-your-directory-scim), [Roles from groups](../user-guide/accounts.md#roles-from-groups)) | none: check **Settings › Organisation › Security** |
| H9 | CI and workloads use service accounts, not a person's token | [Service accounts](../user-guide/accounts.md#service-accounts), with workload identity where your CI offers it | none: `GET /v1/org/tokens` lists every token and its owner |

## Data protection

| # | Item | How | doctor |
|---|---|---|---|
| H10 | The master key is outside the database and the server | `AGENTCANVAS_KMS_KEY` naming AWS KMS, Google Cloud KMS, Azure Key Vault or Vault Transit (a `file:` key is the minimum) ([Cryptography](crypto.md)) | `master key` |
| H11 | Conversation checkpoints are encrypted | `LANGGRAPH_AES_KEY` (32 characters) in the server's Secret | `checkpoints` |
| H12 | Run content is encrypted under each organisation's key | `AGENTCANVAS_ENCRYPT_RUN_CONTENT=true`, then `python -m agentcanvas.security.run_content seal` for older rows ([Encryption](../user-guide/security.md#encryption)) | `run content` |
| H13 | Organisations stay apart in the database | Postgres (not SQLite), the API connected as an ordinary role without `BYPASSRLS` (`python -m agentcanvas.db.app_role`) ([Database isolation](../user-guide/deploy.md#database-isolation)) | `row-level security`, `database` |
| H14 | Secrets are rotated | `AGENTCANVAS_ROTATION_REMINDER_DAYS` ([Rotation reminders](../user-guide/workspace.md#rotation-reminders)); after a leak, the runbook in [Operations](../user-guide/operations.md#runbooks) | `rotation reminders` |
| H15 | People reach the app over TLS | `AGENTCANVAS_PUBLIC_URL` on `https://`, TLS ended at your load balancer or ingress; the web server then sends HSTS | `https` |
| H16 | The database, disks and backups are encrypted at rest | your platform's encryption (every managed Postgres has it); the backup bucket's own encryption ([Backups and disaster recovery](../user-guide/disaster-recovery.md)) | none: your platform |

## Workspace code and the network

| # | Item | How | doctor |
|---|---|---|---|
| H17 | Workspace code runs in the sandbox | `AGENTCANVAS_SCRIPT_EXECUTION=remote` (the sandbox service; the Helm chart's default) ([Sandbox](../user-guide/workspace.md#sandbox)) | `workspace code` |
| H18 | Sandboxed code reaches no private address | leave `AGENTCANVAS_EGRESS_ALLOW_PRIVATE` off; Helm `networkPolicy.enabled` on a CNI that enforces it | `sandbox network` |
| H19 | Local app connectors run in the sandbox, or not at all | `AGENTCANVAS_ALLOW_LOCAL_MCP` off, or with `AGENTCANVAS_SANDBOX_MCP=true` | `local connectors` |
| H20 | The sandbox pods have a kernel of their own and a strict profile | Helm `sandbox.runtimeClassName` (gVisor, Kata), `sandbox.seccompProfile`, `sandbox.hostUsers` false; Docker mode: `AGENTCANVAS_SANDBOX_DOCKER_RUNTIME`, `AGENTCANVAS_SANDBOX_DOCKER_SECCOMP` ([Hardening the sandbox pods](../user-guide/deploy.md#hardening-the-sandbox-pods)) | none: your cluster |
| H21 | Spending cannot run away | `AGENTCANVAS_MAX_COST_USD_DAY` or `AGENTCANVAS_MAX_COST_USD_MONTH`; organisations and projects may set less ([Spending caps](../user-guide/settings.md#spending-caps)) | `spending caps` |
| H22 | Business connectors reach no private address | `AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE=false`: an organisation's admin chooses the address of its own connectors ([Your own connector](../user-guide/agents-and-connectors.md#your-own-connector-from-an-openapi-document)) | `connector addresses` |

## Audit and monitoring

| # | Item | How | doctor |
|---|---|---|---|
| H23 | Security events reach your SIEM | one of `AGENTCANVAS_AUDIT_SYSLOG_ADDRESS`, `AGENTCANVAS_AUDIT_SENTINEL_ENDPOINT`, `AGENTCANVAS_AUDIT_DATADOG_API_KEY`, `AGENTCANVAS_AUDIT_S3_BUCKET`, `AGENTCANVAS_AUDIT_SPLUNK_HEC_URL`, `AGENTCANVAS_AUDIT_SINK_URL` ([Security events and audit forwarding](../user-guide/deploy.md#security-events-and-audit-forwarding)) | `audit forwarding` |
| H24 | The audit chain is anchored outside the database | `AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET` under Object Lock, `AGENTCANVAS_AUDIT_CHECKPOINT_HMAC_KEY`, optionally `AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_KEY`; a scheduled `python -m agentcanvas.audit verify --checkpoints` ([Tamper-evident checkpoints](../user-guide/deploy.md#tamper-evident-checkpoints)) | `audit checkpoints` |
| H25 | Sensitive reads are recorded | `AGENTCANVAS_AUDIT_READS=sensitive` (or `all`) | `audit reads` |
| H26 | The audit log is kept long enough | `AGENTCANVAS_AUDIT_RETENTION_DAYS` of 365 or more (400 by default), or 0 for ever | `audit retention` |
| H27 | Someone is told when the server is unwell | metrics scraped (Helm `observability.metrics.enabled`) and the alerts of `infra/observability/alerts.yaml` routed to someone (Helm `observability.prometheusRule.enabled`), each with its runbook ([Observability](../user-guide/operations.md#observability)) | none: your monitoring |

## Platform and releases

| # | Item | How | doctor |
|---|---|---|---|
| H28 | You run a release you verified | `cosign verify` and the provenance attestation before installing ([Verify a release](../user-guide/releases.md#verify-a-release-before-you-install-it)) | none |
| H29 | Backups run, and a restore was rehearsed | `python -m agentcanvas.ops.backup` on a schedule (Helm `backup.enabled`), keys stored apart; rehearse with `python -m agentcanvas.ops.restore check` ([Rehearse it](../user-guide/disaster-recovery.md#rehearse-it)) | none |
| H30 | The server's secrets are in a Secret, not in values | Helm `secrets.existingSecret`, and `secrets.migrateExistingSecret` so the API pods never see the database owner's password | none |
| H31 | Reports about your installation reach your security team | `SECURITY_CONTACT` and `SECURITY_POLICY` on the web container ([Reporting a vulnerability](../user-guide/security.md#reporting-a-vulnerability)) | none |

## Decisions

| # | Item | How | doctor |
|---|---|---|---|
| H32 | No approval is decided by whoever holds a message | `AGENTCANVAS_APPROVAL_LINKS=open` (every approval link opens the Inbox, behind the sign-in) or `off` ([Approval notifications](../user-guide/settings.md#approval-notifications)) | `approval links` |

After a change of settings, run `python -m agentcanvas.doctor --security` again. `helm test` runs the ordinary
preflight (`python -m agentcanvas.doctor`) after every install and upgrade (Helm `tests.doctor.enabled`).
