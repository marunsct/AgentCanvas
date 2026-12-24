# Trust pack

For whoever assesses AgentCanvas for procurement, a security review or an audit: what it does to protect data, how
that maps to the frameworks you are assessed against, and how to check it on your own installation.

AgentCanvas is software you run yourself. The controls described here are built into the software and work the same
in every installation; whether your installation meets a framework depends on how you run it, and is for your own
audit to decide. [Security, privacy and compliance](../user-guide/security.md) is the plain description of how
AgentCanvas handles data; this pack is the evidence behind it.

## What the project does not have

Said first, so nobody assumes otherwise:

- **No certification or attestation.** AgentCanvas has no SOC 2 report, no ISO/IEC 27001 or ISO/IEC 42001
  certificate, no HIPAA attestation, no FedRAMP or similar authorisation, and is not listed in the CSA STAR registry.
- **No independent penetration test** has been done or published. [Penetration test readiness](pen-test.md) is
  ready for one.
- **No FIPS 140-validated module** in the images ([Cryptography and FIPS 140](crypto.md)).
- **No data processing or business associate agreement** with the maintainers, as no data reaches them. Templates for
  a hosted or supported offering are in this pack.

**OWNER:** decide which of these the project will obtain (an independent penetration test, a SOC 2 Type II report
for a hosted edition, ISO/IEC 27001 for the maintainers' own organisation), and update this list as each arrives.

## The pages

| Page | For |
|---|---|
| [Shared responsibility](shared-responsibility.md) | who does what: the software, you, the maintainers |
| [Hardening checklist](hardening.md) | what to set before real data arrives, and `python -m agentcanvas.doctor --security`, which checks it |
| [SOC 2 mapping](soc2.md) | the Trust Services Criteria, criterion by criterion |
| [ISO/IEC 27001:2022 mapping](iso27001.md) | the Annex A controls the software helps with |
| [ISO/IEC 42001:2023 mapping](iso42001.md) | the AI management system's Annex A controls |
| [HIPAA Security Rule mapping](hipaa.md) | the administrative, physical and technical safeguards |
| [Security questionnaire (CAIQ-lite)](caiq-lite.md) | short answers by Cloud Controls Matrix domain |
| [Cryptography and FIPS 140](crypto.md) | every key and algorithm, and how to run where FIPS 140 is required |
| [Penetration test readiness](pen-test.md) | scope, test accounts, the threat model, and the summary template |
| [Business associate agreement (template)](templates/baa.md) | a starting point for counsel, if ePHI would reach the licensor |
| [Sub-processors (template)](templates/sub-processors.md) | none for self-hosted use; a list to fill in for a hosted offering |

## How to read the evidence

Each control names where it is in the code and the test that shows it working. Paths are from the repository's root;
`agentcanvas/` stands for `apps/api/agentcanvas/` and `tests/` for `apps/api/tests/`. A test is named as
`tests/<file>.py::<test>` where one test shows the control best, or by its file. The project's CI runs every test on
every change, and a test keeps the references in this pack pointing at files, tests, settings, endpoints and
commands that exist (`tests/test_trust_pack.py`).

## Evidence from your own installation

What an auditor of your installation can ask you to run, each read-only:

| Command or call | Shows |
|---|---|
| `python -m agentcanvas.doctor --security --json` | the server's security settings against the [hardening checklist](hardening.md) |
| `python -m agentcanvas.audit verify --checkpoints` | every organisation's audit chain is whole, and matches the signed checkpoints outside the database |
| `GET /v1/org/audit/verify` | the same for one organisation, by its admin |
| `GET /v1/org/audit` | who did what, when and from where (sign-ins and sensitive reads included when switched on) |
| `GET /v1/org/members`, `GET /v1/org/tokens`, `GET /v1/org/service-accounts` | an access review: people, roles, API tokens and service accounts |
| `GET /v1/org/roles`, `GET /v1/org/permissions` | what each role may do |
| `GET /v1/org/settings` | the organisation's security settings (allowed networks, multi-factor, private projects, separation of duties) and its limits |
| `GET /v1/org/legal-holds` | what is held, by whom and why |
| `GET /v1/org/rotation` | secrets, tokens and keys due for rotation |
| `GET /v1/deployments/{dep_id}/system-record/export` | a deployment's AI-system record: purpose, owner, risk, models, providers, tests, incidents |
| `python -m agentcanvas.ops.restore check` | the newest backup is whole and this server holds the keys to read it |
