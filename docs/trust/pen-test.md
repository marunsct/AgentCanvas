# Penetration test readiness

Everything a penetration tester needs to test an AgentCanvas installation, and the template for the summary a
customer may ask for. **No independent penetration test of AgentCanvas has been done or published yet.**
**OWNER:** commission one, then fill in [the summary](#summary-template) and link it from the [trust pack](index.md).

Customers testing their own installation can use the same scope and accounts. Test only an installation you run;
report what you find in AgentCanvas itself privately, as the
[security policy](https://github.com/marunsct/AgentCanvas/security/policy) says.

## Scope

In scope, for a release named by its tag and image digests ([Releases](../user-guide/releases.md)):

| Component | What to look at |
|---|---|
| The API (`apps/api`) | every route of the OpenAPI document (`GET /v1/openapi.json`), SCIM (`/scim/v2/...`), sign-in (`GET /v1/auth/login`, `POST /v1/auth/saml/acs`, `POST /v1/auth/token-exchange`) |
| The web app and its server (`apps/web`, `infra/nginx.conf`) | the app, share-link chat pages and the widget, forms, headers, the access log |
| Public endpoints | deployment calls with a key, share links (`GET /v1/share/{token}`), forms, webhooks, MCP, A2A and AG-UI |
| The sandbox service and the egress proxy | from workspace code: reaching the API, the database, other projects, the network beyond the project's list, cloud metadata |
| Tenancy | everything of organisation A from organisation B, by every kind of credential |
| The Helm chart's deployment | the chart with its defaults plus the [hardening checklist](hardening.md) |

Out of scope: the threat model's stated exclusions (a malicious admin of an organisation or of the server, model
providers' handling of prompts, CPU side channels between sandbox containers on one host); volumetric denial of
service; your identity provider, cloud and the third-party services a workflow calls; social engineering.

## Threat model

The boundaries to try, and what holds each, are in the
[threat model](../developer/spec/19-threat-model.md): workspace code against the server and other tenants, workspace
code against the network, workflows against the network, secrets against outputs, tenants against each other, and
the Copilot against the project. Accepted risks are written down there too, so a finding that restates one is known.

## The test installation

1. Deploy a release with the Helm chart (or `infra/compose.prod.yml`) as production: `AGENTCANVAS_ENV=prod`, the
   sandbox service (`AGENTCANVAS_SCRIPT_EXECUTION=remote`), Postgres with the API as an ordinary role, cookie
   sessions (`AGENTCANVAS_SESSION_MODE=cookie`), run content encrypted, reads in the audit log.
2. Run `python -m agentcanvas.doctor --security` and attach its output to the test plan: it records the configuration
   tested.
3. Sign-in: a test realm at an identity provider you control (Keycloak works), with `AGENTCANVAS_AUTH_MODE=oidc`; a
   second installation or a switch to `AGENTCANVAS_AUTH_MODE=saml` for the SAML tests. Name the first admin with
   `AGENTCANVAS_BOOTSTRAP_ADMIN_EMAILS`.
4. Forward security events to a receiver the testers do not control (`AGENTCANVAS_AUDIT_SYSLOG_ADDRESS` or
   `AGENTCANVAS_AUDIT_S3_BUCKET`), so the test itself leaves evidence that can be compared afterwards with
   `python -m agentcanvas.audit verify --checkpoints`.

### Test accounts and data

Create two organisations, **A** and **B**, each with:

| Account | How |
|---|---|
| One person per built-in role: `user`, `viewer`, `reviewer`, `builder`, `admin` | invite them (**Settings › Organisation › Members**) or provision them by SCIM |
| An auditor and a publisher | the ready-made roles ([Permissions and custom roles](../user-guide/accounts.md#permissions-and-custom-roles)) |
| A custom role with a permission denied | `POST /v1/org/roles` |
| A personal API token per person, one of them scoped to a project | **Settings › You › API tokens** |
| A service account with a scoped token | `POST /v1/org/service-accounts` |
| A project with a secret, workspace code that uses the network, a workflow, a published deployment with a key, a share link, a form and a webhook trigger | the template gallery is the quickest start |

In organisation A, switch on an IP allow-list, multi-factor for members, separation of duties and a legal hold, so
those controls are tested too. Give the testers organisation B's admin, and organisation A's builder at most.

## What the project's own tests already cover

Every change runs sweeps that a test would otherwise repeat: no route serves a stranger
(`tests/test_auth_every_route.py`), every route needs its permission (`tests/test_roles_every_route.py`), another
organisation is refused everything (`tests/test_cross_org_every_route.py`), row-level security narrows every sign-in
mode (`tests/test_rls_modes.py`), SAML signature wrapping (`tests/test_saml.py`), the sandbox and its egress
(`tests/test_sandbox_service.py`, `tests/test_sandbox_egress.py`), outgoing address checks
(`tests/test_private_network.py`) and hostile input (`tests/test_run_hostile_input.py`). Paths are under `apps/api/`.
Testers' time is best spent on what these cannot see: chains of steps, the deployed configuration, and the browser.

## Summary template

The summary a customer receives. It names no exploit details for findings that are not yet fixed.

> **AgentCanvas penetration test: summary**
>
> - **Tester:** **OWNER:** the firm and its accreditation (for example CREST or OSCP-certified staff)
> - **Dates of testing:** **OWNER:** from, to
> - **Version tested:** **OWNER:** release tag, API and web image digests, Helm chart version
> - **Configuration:** the [hardening checklist](hardening.md); doctor output attached: **OWNER:** yes or no
> - **Scope:** as [above](#scope); exclusions: **OWNER:** any beyond the standard ones
> - **Method:** **OWNER:** for example OWASP ASVS 5.0 level 2, OWASP Top 10 for LLM applications; grey box with
>   the accounts above
>
> | Severity | Found | Fixed | Fixed in release | Accepted (with reason) |
> |---|---|---|---|---|
> | Critical | **OWNER** | **OWNER** | **OWNER** | **OWNER** |
> | High | **OWNER** | **OWNER** | **OWNER** | **OWNER** |
> | Medium | **OWNER** | **OWNER** | **OWNER** | **OWNER** |
> | Low and informational | **OWNER** | **OWNER** | **OWNER** | **OWNER** |
>
> - **Retest:** **OWNER:** date, and that every critical and high finding was fixed and retested
> - **Advisories published:** **OWNER:** links to the GitHub security advisories, if any
> - **Statement:** **OWNER:** the tester's signed letter of attestation, on request under NDA
