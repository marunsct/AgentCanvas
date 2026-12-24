# Shared responsibility

AgentCanvas is software you run yourself. Three parties share the work of keeping it secure:

- **The software**: the controls AgentCanvas has built in, which work the same in every installation.
- **You**: whoever runs the installation (your platform, security and AI governance teams). The maintainers have no
  access to it and receive nothing from it.
- **The maintainers**: the AgentCanvas project, which writes, tests, signs and fixes the software.

The model providers, identity provider, cloud and other services you connect are under your own agreements with
them ([Third parties your data reaches](../user-guide/security.md#third-parties-your-data-reaches)).

| Area | The software | You | The maintainers |
|---|---|---|---|
| Data centre, hosts, Kubernetes, operating system | the images run as a non-root user (`infra/Dockerfile.api`); the Helm chart drops every capability, forbids privilege escalation, keeps root file systems read-only and mounts no service-account token (`infra/helm/agentcanvas/templates/api.yaml`) | everything below the containers: hosts, patching, node pools, the cluster's admission and runtime classes | the images' base and their patches, in each release |
| Network | the chart's NetworkPolicies let only the API reach the sandbox (`infra/helm/agentcanvas/templates/networkpolicy.yaml`); the sandbox's only way out is the egress proxy; tools, connectors and audit destinations connect only to addresses checked as public, never cloud metadata (`agentcanvas/security/addresses.py`; `tests/test_private_network.py`) | TLS at your load balancer, firewalls, a CNI that enforces the chart's NetworkPolicies (Helm `networkPolicy.enabled`), private networking to the database | the chart's NetworkPolicies and nginx's headers (`infra/nginx.conf`) |
| Identity and sign-in | OIDC and SAML 2.0 sign-in, MFA requirements, server-side sessions, SCIM, roles from groups ([Organisations, roles and policies](../user-guide/accounts.md)) | the identity provider, its MFA and password rules, joiners and leavers, who is an admin | |
| Authorisation | a permission on every route, custom roles, separation of duties, project access, scoped tokens and service accounts (`agentcanvas/security/permissions.py`; `tests/test_roles_every_route.py`) | who gets which role; reviewing access (`GET /v1/org/members`, `GET /v1/org/tokens`) | the every-route permission and cross-organisation tests in CI |
| Tenant isolation | every request narrowed to its organisation, row-level security on every tenant table (`agentcanvas/db/rls.py`; `tests/test_rls_modes.py`) | Postgres, the API connected as an ordinary role (`python -m agentcanvas.db.app_role`), separate installations where your policy wants them | |
| Encryption at rest | credentials always, run content optionally, under each organisation's data key ([Cryptography](crypto.md)) | the master key in your KMS or HSM (`AGENTCANVAS_KMS_KEY`), disk, database and backup encryption | |
| Secrets | encrypted, never returned, masked in events, traces and errors; secret-manager references; rotation reminders | the values, their rotation, your secret manager's access policy (`AGENTCANVAS_SECRET_REFS`) | |
| Workspace code | the sandbox: no keys, no database, one call at a time, swept after each call (`agentcanvas/sandbox/service.py`; `tests/test_sandbox_service.py`) | running it as the sandbox service (`AGENTCANVAS_SCRIPT_EXECUTION=remote`), a runtime class or seccomp profile, separate nodes | |
| Audit and monitoring | a hash-chained audit log, sign-in and read events, forwarding to your SIEM, signed checkpoints (`agentcanvas/services/audit_chain.py`) | the SIEM, its alerts and who reads them; an Object Lock bucket; a scheduled `python -m agentcanvas.audit verify --checkpoints` | |
| Availability, backups, recovery | backups with key checks, restore that refuses damage, drain and hand-over on redeploy ([Backups and disaster recovery](../user-guide/disaster-recovery.md)) | replicas, the database's high availability, scheduling and keeping backups, rehearsing a restore, your recovery targets | |
| Retention and deletion | retention jobs, legal holds, exports and erasure for people and organisations (`agentcanvas/services/retention.py`, `agentcanvas/services/legal_holds.py`) | the retention periods (`AGENTCANVAS_RETENTION_DAYS`, `AGENTCANVAS_AUDIT_RETENTION_DAYS`), answering data-subject requests, placing holds | |
| AI governance | release gates, approvals, policies and organisation guards at run time, AI-system records, the incident register ([High-risk AI systems](../user-guide/ai-act.md)) | deciding each system's risk class, its owner, its tests and its approvers; reporting serious incidents | |
| Third-party services | sends data only where a workflow or setting says; approved models and connectors per organisation | contracts and data-processing agreements with the providers you choose | |
| Vulnerabilities in AgentCanvas | | applying releases within the support policy's window | static analysis, secret scanning and dependency audits on every change ([security.yml](https://github.com/marunsct/AgentCanvas/blob/main/.github/workflows/security.yml)); fixes and advisories as the [security policy](https://github.com/marunsct/AgentCanvas/security/policy) says |
| Release integrity | | verifying signatures before installing ([Verify a release](../user-guide/releases.md#verify-a-release-before-you-install-it)) | signed images, provenance and bills of materials for every release (`.github/workflows/release.yml`) |
| Configuration | refuses unsafe combinations at start; `python -m agentcanvas.doctor --security` reports the rest ([Hardening checklist](hardening.md)) | setting it, and keeping the doctor's output with your change records | |
| Assurance and certification | the evidence in this trust pack | your installation's own audits (SOC 2, ISO 27001, HIPAA) | **OWNER:** none held today; see [Trust pack](index.md#what-the-project-does-not-have) |
