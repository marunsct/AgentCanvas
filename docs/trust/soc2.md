# SOC 2 control mapping

How AgentCanvas's built-in controls support the AICPA Trust Services Criteria (2017, with the 2022 points of
focus), for an installation that you run and have audited. **AgentCanvas has no SOC 2 report of its own**; the
criteria below are met by your organisation's controls, and this page shows which of them the software carries out
or gives evidence for. Criteria are named by their number and a short description in our own words; read the
criteria themselves for their full text.

Each row says what the software does, the setting behind it, the code and tests that show it (paths from the
repository's root; `agentcanvas/` is `apps/api/agentcanvas/`, `tests/` is `apps/api/tests/`) and how to produce
evidence from a running installation. Who does what is in [Shared responsibility](shared-responsibility.md).

## Common criteria

| Criterion | What AgentCanvas does | Evidence in the code | Evidence from your installation |
|---|---|---|---|
| CC1, CC2, CC3: control environment, communication, risk assessment | Yours. The software documents its data flows ([Security, privacy and compliance](../user-guide/security.md)) and its threat model | `docs/developer/spec/19-threat-model.md` | your risk register |
| CC4.1: controls are evaluated | Checks its own security configuration against the [hardening checklist](hardening.md); checks the audit log's hash chain | `agentcanvas/doctor.py`, `agentcanvas/services/audit_chain.py`; `tests/test_doctor.py::test_a_hardened_server_passes_every_security_check` | `python -m agentcanvas.doctor --security`; `python -m agentcanvas.audit verify` |
| CC5.2: technology controls | Refuses unsafe settings at start in staging and production (development sign-in, a weak `AGENTCANVAS_SECRET_KEY`, workspace code in the API's process) | `agentcanvas/security/auth.py`; `tests/test_settings_checks.py` | `python -m agentcanvas.doctor` |
| CC6.1: logical access, authentication, encryption | Sign-in through OpenID Connect or SAML 2.0 (`AGENTCANVAS_AUTH_MODE`); a permission on every route; row-level security per organisation on every request; credentials encrypted under each organisation's key | `agentcanvas/security/permissions.py`, `agentcanvas/db/rls.py`, `agentcanvas/security/kms.py`; `tests/test_auth_every_route.py`, `tests/test_roles_every_route.py`, `tests/test_rls_modes.py::test_every_sign_in_mode_narrows_the_request_to_its_organisation` | `GET /v1/org/permissions`; `GET /v1/org/roles` |
| CC6.2: access is granted before use and recorded | Members are invited or provisioned by SCIM; roles from the identity provider's groups; every grant is in the audit log | `agentcanvas/services/scim.py`, `agentcanvas/services/sso_groups.py`; `tests/test_scim.py::test_scim_changes_are_audited_without_a_person`, `tests/test_sso_groups.py` | `GET /v1/org/members`; `GET /v1/org/audit` |
| CC6.3: least privilege and separation of duties | Five built-in roles, custom roles, auditor and publisher roles; nobody grants more than they hold; builders may be barred from publishing; nobody approves their own run (`AGENTCANVAS_APPROVE_OWN_RUNS`); a release may need another person's approval | `tests/test_custom_roles.py::test_separation_of_duties`, `tests/test_custom_roles.py::test_nobody_hands_out_more_than_they_have`, `tests/test_self_approval.py`, `tests/test_release_approval.py::test_a_release_waits_pinned_and_someone_else_approves_it` | `GET /v1/org/roles`; `GET /v1/org/environment-rules` |
| CC6.4: physical access | Yours | | |
| CC6.5: access ends | Deactivating someone in the directory suspends them and their API tokens at once; an admin signs a member out of every session; erasing a member; deleting an organisation | `tests/test_scim.py::test_a_suspended_person_loses_their_api_tokens_too`, `tests/test_sessions.py::test_sign_out_everywhere_ends_every_session_and_refuses_older_bearer_tokens`, `tests/test_data_subjects.py` | `POST /v1/org/members/{user_id}/sign-out`; `POST /v1/org/members/{user_id}/erase` |
| CC6.6: protection at the boundary | IP allow-lists for every kind of credential; rate limits on public endpoints; outgoing calls only to public addresses unless allowed, never cloud metadata; the sandbox's only way out is the egress proxy | `agentcanvas/services/networks.py`, `agentcanvas/security/addresses.py`, `agentcanvas/sandbox/egress.py`; `tests/test_networks.py::test_signed_in_requests_and_api_tokens_from_elsewhere_are_refused`, `tests/test_private_network.py`, `tests/test_sandbox_egress.py`, `tests/test_ratelimit.py` | `GET /v1/org/settings` |
| CC6.7: data in transit and leaving the system | HSTS and a strict Content-Security-Policy behind HTTPS (`infra/nginx.conf`); steps that send e-mail or requests reach only allowed domains (`AGENTCANVAS_ACTION_EMAIL_DOMAINS`); an organisation's approved models and connectors | `agentcanvas/services/actions.py`, `agentcanvas/services/org_models.py`; `tests/test_actions.py`, `tests/test_org_models.py` | `GET /v1/org/models` |
| CC6.8: unauthorised or malicious software | Workspace code runs in a sandbox with no keys and no database; packages can be required to carry hashes (`AGENTCANVAS_SANDBOX_DEPS_REQUIRE_HASHES`); app connector tools are pinned by fingerprint | `agentcanvas/sandbox/service.py`; `tests/test_sandbox_service.py`, `tests/test_code_isolation.py`, `tests/test_sandbox_deps.py`, `tests/test_mcp_pins.py::test_pinned_runs_drop_new_and_changed_tools` | `python -m agentcanvas.doctor --security` |
| CC7.1: vulnerabilities and configuration drift | The maintainers run CodeQL, Semgrep, gitleaks, dependency audits and image scans on every change; the doctor reports configuration gaps | `.github/workflows/security.yml`, `.github/workflows/ci.yml`; `tests/test_security_scans.py` | `python -m agentcanvas.doctor --security` |
| CC7.2: monitoring for anomalies | Audit log of every change, every sign-in and refused sign-in, optionally reads (`AGENTCANVAS_AUDIT_READS`); forwarding to your SIEM; metrics and alerts with runbooks | `agentcanvas/services/audit_sink.py`, `agentcanvas/services/read_audit.py`, `infra/observability/alerts.yaml`; `tests/test_sign_in_audit.py`, `tests/test_audit_forwarding.py` | `python -m agentcanvas.audit outbox` |
| CC7.3: security events are evaluated | Yours, in your SIEM; the audit log is searchable and exportable | `agentcanvas/api/audit.py`; `tests/test_audit_export.py` | `GET /v1/org/audit` |
| CC7.4: incidents are contained | Stop all runs and hold new ones; revoke tokens; sign everyone out; re-wrap keys; the leaked-secret runbook ([Runbooks](../user-guide/operations.md#runbooks)) | `agentcanvas/services/kill_switch.py`, `agentcanvas/services/run_hold.py`; `tests/test_kill_switch.py::test_stop_with_hold_refuses_new_runs_until_released` | `POST /v1/org/runs/stop`; `DELETE /v1/org/tokens/{token_id}` |
| CC7.5: recovery | Backups that name the keys a restore needs, restores that refuse damaged files | `agentcanvas/ops/backup.py`, `agentcanvas/ops/restore.py`; `tests/test_ops_backup.py::test_a_backup_comes_back_whole_after_a_loss` | `python -m agentcanvas.ops.restore check` |
| CC8.1: change management | Versions of every workflow; release gates on evaluations; environments with promotion of a tested version, release approvals and staged rollouts; every publish in the audit log | `agentcanvas/services/gates.py`, `agentcanvas/services/releases.py`, `agentcanvas/services/rollout.py`; `tests/test_gates.py::test_a_gate_blocks_a_regression_and_reuses_evaluations`, `tests/test_promotion.py`, `tests/test_rollout.py` | `GET /v1/org/audit` |
| CC9.1: business disruption | Backups and recovery ([Backups and disaster recovery](../user-guide/disaster-recovery.md)); spending caps (`AGENTCANVAS_MAX_COST_USD_MONTH`) | `agentcanvas/services/spend_caps.py`; `tests/test_spend_caps.py` | `GET /v1/org/spending` |
| CC9.2: vendors and partners | The services each deployment sends data to are listed in its AI-system record; organisations approve models and connectors | `agentcanvas/services/system_record.py`; `tests/test_system_record.py::test_subprocessors_name_every_service_its_runs_send_data_to` | `GET /v1/deployments/{dep_id}/system-record` |

## Availability

| Criterion | What AgentCanvas does | Evidence in the code | Evidence from your installation |
|---|---|---|---|
| A1.1: capacity | Runs wait in a fair queue past each organisation's limit (`AGENTCANVAS_MAX_CONCURRENT_RUNS`); a separate worker tier; per-server limits | `agentcanvas/services/dispatch.py`; `tests/test_run_queue.py`, `tests/test_admission_fairness.py`, `tests/test_worker_tier.py` | `GET /v1/org/queue` |
| A1.2: protection and backup | Redeploys drain and hand runs over; runs survive a restart; scheduled backups | `agentcanvas/api/shutdown.py`; `tests/test_shutdown.py`, `tests/test_durable_state.py`, `tests/test_ops_backup.py` | `python -m agentcanvas.ops.backup` |
| A1.3: recovery is tested | Every change restores a backup in CI | `tests/test_release_supply_chain.py::test_the_backup_and_restore_round_trip_is_part_of_both_image_jobs` | your rehearsal ([Rehearse it](../user-guide/disaster-recovery.md#rehearse-it)) |

## Confidentiality

| Criterion | What AgentCanvas does | Evidence in the code | Evidence from your installation |
|---|---|---|---|
| C1.1: confidential information is protected | Credentials always encrypted; run content encrypted under each organisation's key (`AGENTCANVAS_ENCRYPT_RUN_CONTENT`); secrets masked in events, traces and errors; synced knowledge can keep its source's permissions | `agentcanvas/security/run_content.py`, `agentcanvas/services/knowledge_acl.py`; `tests/test_run_encryption.py::test_a_deployment_run_is_stored_encrypted_and_reads_back`, `tests/test_masking.py`, `tests/test_knowledge_acl.py` | `python -m agentcanvas.security.run_content seal --dry-run` |
| C1.2: confidential information is disposed of | Retention (`AGENTCANVAS_RETENTION_DAYS`), erasure, organisation deletion after a grace period (`AGENTCANVAS_ORG_DELETION_GRACE_DAYS`); legal holds keep what must stay | `agentcanvas/services/retention.py`, `agentcanvas/services/legal_holds.py`; `tests/test_retention.py`, `tests/test_legal_hold.py::test_retention_keeps_what_a_hold_covers_until_it_is_released` | `GET /v1/org/legal-holds` |

## Processing integrity

| Criterion | What AgentCanvas does | Evidence in the code | Evidence from your installation |
|---|---|---|---|
| PI1: complete, accurate, timely processing | Idempotency keys on run starts and publishing; a step that acts is sent once even when a run continues; release gates measure a workflow before it ships | `agentcanvas/api/idempotency.py`; `tests/test_idempotency.py`, `tests/test_actions.py::test_a_step_that_may_have_sent_is_not_sent_again_when_the_run_continues`, `tests/test_gates.py` | the release gate's experiment |

## Privacy

| Criterion | What AgentCanvas does | Evidence in the code | Evidence from your installation |
|---|---|---|---|
| P4: use, retention and disposal | Retention per organisation; legal holds; long-term memory retention (`AGENTCANVAS_MEMORY_RETENTION_DAYS`) | `tests/test_retention.py::test_organisations_choose_their_retention` | `GET /v1/org/settings` |
| P5: access by data subjects | A person's own export; an admin's export for a member or an end user | `agentcanvas/services/data_subjects.py`; `tests/test_data_subjects.py::test_everyone_exports_their_own_data` | `GET /v1/me/export`; `POST /v1/org/end-users/export` |
| P6: disclosure to third parties | Data goes only to the services a workflow or setting names ([Third parties](../user-guide/security.md#third-parties-your-data-reaches)); end users are told they talk to an AI | `agentcanvas/services/disclosure.py`; `tests/test_ai_disclosure.py` | the AI-system record |
| P1, P2, P3, P7, P8: notice, choice, collection, quality, complaints | Yours | | |
