# HIPAA Security Rule mapping

How AgentCanvas supports the safeguards of the HIPAA Security Rule (45 CFR Part 164, Subpart C) when a covered entity
or business associate runs it with electronic protected health information (ePHI). **AgentCanvas is not "HIPAA
compliant" or certified on its own**: no software is. Compliance is your organisation's, through its risk analysis,
policies, workforce, facilities and agreements. The maintainers receive no ePHI from a self-hosted installation, so
no business associate agreement with them is needed for the software itself (a template for services that would
need one is in [Business associate agreement](templates/baa.md)).

Before ePHI reaches AgentCanvas:

- **Every hosted service a workflow sends data to needs a BAA with you**: model providers, embedding models, trace
  export, connectors. A deployment's [AI-system record](../user-guide/publish.md#ai-system-record) lists them. Models
  on your own machines send nothing out; an organisation's approved models can keep everyone to those.
- Run the [hardening checklist](hardening.md), with run content encrypted (`AGENTCANVAS_ENCRYPT_RUN_CONTENT=true`)
  and reads in the audit log (`AGENTCANVAS_AUDIT_READS=sensitive`).

Paths are from the repository's root; `agentcanvas/` is `apps/api/agentcanvas/` and `tests/` is `apps/api/tests/`.

## Administrative safeguards (§ 164.308)

| Standard | What AgentCanvas does | Evidence in the code | Evidence from your installation |
|---|---|---|---|
| (a)(1) Security management process: risk analysis, risk management, sanction policy | Yours. The software gives you its [threat model](../developer/spec/19-threat-model.md) and the [hardening checklist](hardening.md) | `agentcanvas/doctor.py` | `python -m agentcanvas.doctor --security` |
| (a)(1)(ii)(D) Information system activity review | The audit log of every change, sign-in and sensitive read; forwarding to your SIEM | `agentcanvas/api/audit.py`, `agentcanvas/services/read_audit.py`, `agentcanvas/services/audit_sink.py`; `tests/test_audit.py`, `tests/test_audit_forwarding.py` | `GET /v1/org/audit` |
| (a)(3) Workforce security: authorisation, clearance, termination | Roles and permissions; SCIM deactivation suspends a person and their API tokens at once | `agentcanvas/security/permissions.py`, `agentcanvas/services/scim.py`; `tests/test_scim.py::test_a_suspended_person_loses_their_api_tokens_too` | `GET /v1/org/members` |
| (a)(4) Information access management | Least privilege by role, project access and scoped tokens; row-level security keeps organisations apart | `tests/test_service_accounts.py::test_a_scoped_token_does_only_what_its_scopes_name`, `tests/test_project_access.py`, `tests/test_rls_modes.py` | `GET /v1/org/roles` |
| (a)(5)(ii)(C) Log-in monitoring | Every sign-in, and every sign-in refused in an organisation, is in the audit log | `tests/test_sign_in_audit.py::test_a_refused_sign_in_is_noted_in_the_organisation_it_names` | `GET /v1/org/audit` |
| (a)(5)(ii)(D) Password management | Yours, at your identity provider: AgentCanvas keeps no passwords | `agentcanvas/security/auth.py` | |
| (a)(6) Security incident procedures | Stop all runs and hold new ones; revoke tokens; sign everyone out; the incident register; runbooks | `agentcanvas/services/kill_switch.py`; `tests/test_kill_switch.py`, `tests/test_incidents.py` | `POST /v1/org/runs/stop` |
| (a)(7) Contingency plan: backup, disaster recovery, emergency mode, testing | Backups and checked restores ([Backups and disaster recovery](../user-guide/disaster-recovery.md)); CI restores a backup on every change; an emergency switch for an admin locked out by their own allow-list (`AGENTCANVAS_IGNORE_ORG_NETWORKS`) | `agentcanvas/ops/backup.py`, `agentcanvas/ops/restore.py`; `tests/test_ops_backup.py`, `tests/test_networks.py::test_the_operator_can_switch_every_list_off` | `python -m agentcanvas.ops.restore check` |
| (a)(8) Evaluation | Yours; the doctor and the audit chain's verification are repeatable checks | `agentcanvas/audit.py` | `python -m agentcanvas.audit verify --checkpoints` |
| (b)(1) Business associate contracts | Yours, with each service a workflow sends ePHI to | `agentcanvas/services/system_record.py` | `GET /v1/deployments/{dep_id}/system-record` |

## Physical safeguards (§ 164.310)

Facility access, workstation use and security, device and media controls are yours: AgentCanvas runs on servers and
disks you provide. Deleting data is the retention jobs' and erasure's work (below); destroying media is yours.

## Technical safeguards (§ 164.312)

| Standard | What AgentCanvas does | Evidence in the code | Evidence from your installation |
|---|---|---|---|
| (a)(1) Access control: unique user identification | Each person is one account tied to your identity provider's subject or SAML NameID; workloads use service accounts, not shared credentials | `agentcanvas/security/auth.py`, `agentcanvas/services/service_accounts.py`; `tests/test_service_accounts.py` | `GET /v1/org/service-accounts` |
| (a)(2)(ii) Emergency access procedure | Admins of the organisation; the server's operators get time-limited support access that the organisation's admins see | `agentcanvas/services/operator.py`; `tests/test_operator_api.py` | `GET /v1/org/members` |
| (a)(2)(iii) Automatic logoff | Server-side sessions end after an idle time and a maximum age (`AGENTCANVAS_SESSION_IDLE_MINUTES`, `AGENTCANVAS_SESSION_MAX_HOURS`), which an organisation may shorten | `agentcanvas/services/sessions.py`; `tests/test_sessions.py::test_idle_and_absolute_timeouts_end_a_session` | `python -m agentcanvas.doctor --security` |
| (a)(2)(iv) Encryption and decryption | Run content encrypted under each organisation's key (`AGENTCANVAS_ENCRYPT_RUN_CONTENT`); credentials always; [Cryptography](crypto.md) | `agentcanvas/security/run_content.py`, `agentcanvas/db/sealed.py`; `tests/test_run_encryption.py` | `python -m agentcanvas.security.run_content seal --dry-run` |
| (b) Audit controls | The audit log, with reads (`AGENTCANVAS_AUDIT_READS`); entries kept as long as you set (`AGENTCANVAS_AUDIT_RETENTION_DAYS`; 0 keeps them for ever) | `tests/test_audit.py`, `tests/test_audit_chain.py` | `GET /v1/org/audit/verify` |
| (c)(1) Integrity | The audit log is hash-chained and checkpointed outside the database; the API's database role cannot change it; stored credentials and sealed content are authenticated encryption | `agentcanvas/services/audit_chain.py`, `agentcanvas/services/audit_checkpoint.py`; `tests/test_audit_checkpoint.py::test_a_chain_rewritten_from_an_entry_on_passes_alone_but_not_against_its_checkpoint` | `python -m agentcanvas.audit verify --checkpoints` |
| (d) Person or entity authentication | OIDC or SAML 2.0 sign-in with required multi-factor levels (`AGENTCANVAS_OIDC_REQUIRED_AMR`); hashed API tokens; signed webhooks | `agentcanvas/services/mfa.py`; `tests/test_mfa.py`, `tests/test_saml.py` | `GET /v1/org/settings` |
| (e)(1) Transmission security | TLS at your load balancer and to the database (yours); HSTS behind HTTPS; webhooks and callbacks signed with HMAC-SHA256 | `infra/nginx.conf`, `agentcanvas/services/outbound.py`; `tests/test_callbacks.py` | `python -m agentcanvas.doctor --security` |

## Policies and documentation (§ 164.316)

Yours, kept six years. The audit log can be kept that long (`AGENTCANVAS_AUDIT_RETENTION_DAYS` of 2190, or 0), and
forwarded copies in your SIEM or an S3 bucket under Object Lock (`AGENTCANVAS_AUDIT_S3_BUCKET`) can outlive the
database. Keep the doctor's `--security --json` output with your configuration records.
