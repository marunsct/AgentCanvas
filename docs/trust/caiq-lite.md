# Security questionnaire (CAIQ-lite)

Short answers to the questions a security questionnaire asks, grouped by the domains of the Cloud Security
Alliance's Cloud Controls Matrix (CCM v4). The questions are our own wording, written for software you run yourself;
this is **not** the CSA's Consensus Assessments Initiative Questionnaire and has not been submitted to the CSA STAR
registry. **OWNER:** decide whether to fill in and publish the official CAIQ.

**Answers:** **Yes**, the software does it; **Yours**, your installation does it (the software may help, as the
detail says); **No**, nobody does it today. "The maintainers" are the AgentCanvas project. Paths are from the
repository's root; `agentcanvas/` is `apps/api/agentcanvas/` and `tests/` is `apps/api/tests/`.

## A&A: audit and assurance

| # | Question | Answer | Detail |
|---|---|---|---|
| AA-1 | Is there an independent audit report or certification (SOC 2, ISO/IEC 27001, ISO/IEC 42001)? | No | **OWNER:** none held. Mappings for your own audits: [SOC 2](soc2.md), [ISO/IEC 27001](iso27001.md), [ISO/IEC 42001](iso42001.md), [HIPAA](hipaa.md) |
| AA-2 | Has an independent penetration test been done? | No | **OWNER:** none yet. Scope and rules for one: [Penetration test readiness](pen-test.md) |
| AA-3 | Can the customer check the security configuration themselves? | Yes | `python -m agentcanvas.doctor --security` ([Hardening checklist](hardening.md)) |

## AIS: application and interface security

| # | Question | Answer | Detail |
|---|---|---|---|
| AIS-1 | Does every API route require authentication and authorisation? | Yes | a permission per route, checked by a test that walks every route (`tests/test_auth_every_route.py`, `tests/test_roles_every_route.py`) |
| AIS-2 | Is input from callers treated as hostile? | Yes | fuzz and hostile-input tests (`tests/test_workflow_fuzz.py`, `tests/test_run_hostile_input.py`, `tests/test_importers_fuzz.py`) |
| AIS-3 | Is code analysed for security flaws before it is merged? | Yes | CodeQL, Semgrep, gitleaks and flake8-bandit on every pull request (`.github/workflows/security.yml`; `tests/test_security_scans.py`) |
| AIS-4 | Are server-side request forgery and DNS rebinding prevented? | Yes | public-address checks on every outgoing connection, connecting to the address checked (`agentcanvas/security/addresses.py`; `tests/test_private_network.py`, `tests/test_pinned.py`) |
| AIS-5 | Is the web app protected against framing and script injection? | Yes | a strict Content-Security-Policy and HSTS behind HTTPS (`infra/nginx.conf`) |

## BCR: business continuity and resilience

| # | Question | Answer | Detail |
|---|---|---|---|
| BCR-1 | Can the data be backed up and restored? | Yes | `python -m agentcanvas.ops.backup`, `python -m agentcanvas.ops.restore` ([Backups and disaster recovery](../user-guide/disaster-recovery.md); `tests/test_ops_backup.py`) |
| BCR-2 | Are recovery targets defined and tested? | Yours | the guide gives the recovery point and time of each arrangement; CI restores a backup on every change |
| BCR-3 | Do redeploys lose work in progress? | No | servers drain and hand runs over (`tests/test_shutdown.py`, `tests/test_durable_state.py`) |

## CCC: change control and configuration

| # | Question | Answer | Detail |
|---|---|---|---|
| CCC-1 | Are changes to AI workflows versioned, reviewed and approved before production? | Yes | versions, release gates, release approvals, promotion and staged rollouts ([Environments and promotion](../user-guide/publish.md#environments-and-promotion); `tests/test_release_approval.py`, `tests/test_promotion.py`) |
| CCC-2 | Are unsafe configurations prevented? | Yes | refused at start in staging and production (`agentcanvas/security/auth.py`); the rest reported by the doctor |
| CCC-3 | Are releases of the software signed and verifiable? | Yes | signed images, provenance and bills of materials (`.github/workflows/release.yml`; [Releases](../user-guide/releases.md)) |

## CEK: cryptography, encryption and key management

| # | Question | Answer | Detail |
|---|---|---|---|
| CEK-1 | Is customer data encrypted at rest? | Yes, partly | credentials always; run content when `AGENTCANVAS_ENCRYPT_RUN_CONTENT` is on; the rest by your database's and disks' encryption ([Encryption](../user-guide/security.md#encryption)) |
| CEK-2 | Can the customer hold the keys (BYOK)? | Yes | the master key in your KMS (`AGENTCANVAS_KMS_KEY`), and each organisation its own key (`PUT /v1/org/encryption-key`; `tests/test_kms_providers.py`) |
| CEK-3 | Can keys be rotated without downtime? | Yes | `python -m agentcanvas.security.kms rewrap` (`tests/test_kms.py::test_rotating_the_master_key_rewraps_without_downtime`) |
| CEK-4 | Is the cryptography FIPS 140 validated? | No | approved algorithms, but no validated module in the images ([Cryptography and FIPS 140](crypto.md)) |

## DCS: data centre security

| # | Question | Answer | Detail |
|---|---|---|---|
| DCS-1 | Who secures the data centre? | Yours | AgentCanvas runs where you deploy it; the maintainers host nothing |

## DSP: data security and privacy

| # | Question | Answer | Detail |
|---|---|---|---|
| DSP-1 | Is it documented where each kind of data is stored and where it goes? | Yes | [Where your data is stored](../user-guide/security.md#where-your-data-is-stored), [Third parties](../user-guide/security.md#third-parties-your-data-reaches) |
| DSP-2 | Can personal data be exported and erased on request? | Yes | members and end users (`GET /v1/me/export`, `POST /v1/org/members/{user_id}/erase`, `POST /v1/org/end-users/erase`; `tests/test_data_subjects.py`) |
| DSP-3 | Is data deleted after a retention period? | Yes | conversations, audit log and memory, per organisation (`AGENTCANVAS_RETENTION_DAYS`; `tests/test_retention.py`) |
| DSP-4 | Can data be preserved for litigation? | Yes | legal holds (`GET /v1/org/legal-holds`; `tests/test_legal_hold.py`) |
| DSP-5 | Is data returned and deleted at the end of a contract? | Yes | `POST /v1/org/export`, `DELETE /v1/org` after a grace period (`tests/test_org_export.py`, `tests/test_offboarding.py`) |
| DSP-6 | Does the vendor receive customer data or usage data? | No | the software sends nothing to the maintainers and switches off the frameworks' own telemetry |

## GRC: governance, risk and compliance

| # | Question | Answer | Detail |
|---|---|---|---|
| GRC-1 | Is there a documented threat model? | Yes | `docs/developer/spec/19-threat-model.md` |
| GRC-2 | Is there an information security programme and policy? | Yours | for your installation. **OWNER:** the maintainers' own security policy beyond the [vulnerability policy](https://github.com/marunsct/AgentCanvas/security/policy) |
| GRC-3 | Does it support AI governance (inventory, risk class, impact assessment)? | Yes | AI-system records, FRIA and DPIA drafts, the incident register ([ISO/IEC 42001 mapping](iso42001.md)) |

## HRS: human resources

| # | Question | Answer | Detail |
|---|---|---|---|
| HRS-1 | Are people with access to customer data screened and trained? | Yours | the maintainers have no access to your installation. **OWNER:** the maintainers' own practices, if a customer asks about the people who write the code |

## IAM: identity and access management

| # | Question | Answer | Detail |
|---|---|---|---|
| IAM-1 | Is single sign-on supported? | Yes | OpenID Connect and SAML 2.0 (`AGENTCANVAS_AUTH_MODE`; `tests/test_saml.py`) |
| IAM-2 | Is multi-factor authentication enforced? | Yes | required levels for every sign-in or per organisation (`AGENTCANVAS_OIDC_REQUIRED_AMR`; `tests/test_mfa.py`); the second factor itself is your identity provider's |
| IAM-3 | Is provisioning and deprovisioning automated? | Yes | SCIM 2.0 and roles from groups (`tests/test_scim.py`, `tests/test_sso_groups.py`) |
| IAM-4 | Are roles fine-grained, with separation of duties? | Yes | permissions, custom roles, auditor and publisher roles, builders barred from publishing (`tests/test_custom_roles.py`) |
| IAM-5 | Are machine identities separate from people's? | Yes | service accounts with scoped tokens and workload identity federation (`tests/test_service_accounts.py`) |
| IAM-6 | Are sessions revocable and time-limited? | Yes | sign out everywhere, admin sign-out, idle and absolute timeouts (`AGENTCANVAS_SESSION_MODE=cookie`; `tests/test_sessions.py`) |
| IAM-7 | Are credentials stored safely? | Yes | tokens as SHA-256 hashes; no passwords kept (`agentcanvas/security/token_hash.py`) |
| IAM-8 | Can access be limited by network? | Yes | IP allow-lists per organisation (`tests/test_networks.py`) |

## IPY: interoperability and portability

| # | Question | Answer | Detail |
|---|---|---|---|
| IPY-1 | Can customers take their data and workflows elsewhere? | Yes | the organisation export; workflows export as code for ten agent frameworks ([Export](../user-guide/export.md)) |

## IVS: infrastructure and virtualisation security

| # | Question | Answer | Detail |
|---|---|---|---|
| IVS-1 | Are tenants isolated from each other? | Yes | row-level security on every tenant table in every sign-in mode (`tests/test_rls_modes.py`, `tests/test_cross_org_every_route.py`) |
| IVS-2 | Is customer-written code isolated? | Yes | a sandbox with no keys or database, swept after each call; optional gVisor or Kata (`agentcanvas/sandbox/service.py`; `tests/test_sandbox_service.py`) |
| IVS-3 | Are hosts and networks hardened? | Yours | the Helm chart's NetworkPolicies and container settings help (`infra/helm/agentcanvas/templates/networkpolicy.yaml`) |

## LOG: logging and monitoring

| # | Question | Answer | Detail |
|---|---|---|---|
| LOG-1 | Are security events logged and kept? | Yes | changes, sign-ins, refused sign-ins, optionally reads; 400 days by default (`tests/test_audit.py`, `tests/test_sign_in_audit.py`) |
| LOG-2 | Are logs protected against tampering? | Yes | hash chain, append-only for the API's role, signed checkpoints under Object Lock (`tests/test_audit_chain.py`, `tests/test_audit_checkpoint.py`) |
| LOG-3 | Can logs go to the customer's SIEM? | Yes | syslog, Sentinel, Datadog, Splunk, S3, webhook (`tests/test_audit_forwarding.py`) |
| LOG-4 | Are secrets kept out of logs and traces? | Yes | masked in events, traces and errors; token-bearing paths masked in access logs (`tests/test_masking.py`, `tests/test_share_tokens.py::test_logs_audit_rows_and_traces_hide_share_and_export_links`) |

## SEF: security incidents and forensics

| # | Question | Answer | Detail |
|---|---|---|---|
| SEF-1 | Can an incident be contained quickly? | Yes | stop all runs and hold new ones; revoke tokens; sign everyone out (`tests/test_kill_switch.py`) |
| SEF-2 | Is there a vulnerability disclosure process with response targets? | Yes | private reporting and targets in the [security policy](https://github.com/marunsct/AgentCanvas/security/policy) |
| SEF-3 | Will the vendor notify customers of a breach of their data? | Yours | the maintainers hold none of your data; they publish advisories for vulnerabilities |

## STA: supply chain, transparency and accountability

| # | Question | Answer | Detail |
|---|---|---|---|
| STA-1 | Are sub-processors listed? | Yes | none of the maintainers for self-hosted use; the services you choose are listed per deployment ([Sub-processors](templates/sub-processors.md)) |
| STA-2 | Are third-party components inventoried and scanned? | Yes | bills of materials per image; pip-audit, npm and pnpm audit, Trivy (`.github/workflows/ci.yml`) |
| STA-3 | Are responsibilities between vendor and customer written down? | Yes | [Shared responsibility](shared-responsibility.md) |

## TVM: threat and vulnerability management

| # | Question | Answer | Detail |
|---|---|---|---|
| TVM-1 | Are dependencies kept up to date? | Yes | Dependabot with a cooling-off period; locked dependencies (`.github/dependabot.yml`; `tests/test_release_supply_chain.py`) |
| TVM-2 | Are releases supported with security fixes for a stated period? | Yes | the newest minor line and the one before, 12 months each ([Support policy](../user-guide/support-policy.md)) |

## UEM: endpoint management

| # | Question | Answer | Detail |
|---|---|---|---|
| UEM-1 | Who manages the devices people use? | Yours | the browser holds no identity-provider token with cookie sessions |
