# Security policy

## Reporting a vulnerability

Please report security problems privately, not in a public issue, pull request or discussion.

Use GitHub's private vulnerability reporting: open the repository's **Security** tab and choose **Report a
vulnerability**, or go straight to <https://github.com/marunsct/AgentCanvas/security/advisories/new>. Only the
maintainers see the report.

If that form is not available, open an issue that asks for a private contact, with no details of the problem.

A useful report says:

- which release or commit you tested, and how it was deployed (Docker app, production compose file, Helm chart,
  from source);
- what an attacker can do, with the steps or a proof of concept to reproduce it;
- any settings it depends on (sign-in mode, where workspace code runs, the database).

Please test only against an installation you run yourself, never against someone else's server or data.

## Supported versions

Releases are tagged `v<major>.<minor>.<patch>` and published signed, with provenance and a bill of materials
([releases](../docs/user-guide/releases.md), [CHANGELOG.md](../CHANGELOG.md)). Which release lines get security fixes,
and for how long, is the [support policy](../docs/user-guide/support-policy.md): in short, the newest minor line and
the one before it, each for 12 months, and a long-term support line if one is named.

| Version | Security fixes |
|---|---|
| the newest minor line (N) and `main` | yes |
| the minor line before it (N-1), for 12 months from its first release | yes |
| a line named long-term support | critical and high, for its support period |
| any other release | no: upgrade |

## Response targets

These are targets, not contractual commitments:

| Step | Target |
|---|---|
| Acknowledge the report | within 3 business days |
| First assessment (do we reproduce it, how severe is it) | within 10 business days |
| Fix released, critical or high severity | within 30 days of the assessment |
| Fix released, medium or low severity | within 90 days of the assessment |

We keep you informed while we work on it, agree a disclosure date with you, publish a GitHub security advisory with
the fix, and credit you there unless you prefer not to be named.

## How the code is checked

Every pull request and every push to `main` runs, besides the tests:

- **Static analysis:** CodeQL (Python, JavaScript/TypeScript, the `security-extended` queries) and Semgrep (Python,
  TypeScript, React, Dockerfile and GitHub Actions rules); a pull request fails on a Semgrep finding its own commits
  add. flake8-bandit (ruff's `S` rules) checks the API package against a reviewed baseline
  (`apps/api/ruff-security-baseline.json`): a new finding fails until it is fixed or reviewed
  ([security.yml](workflows/security.yml)).
- **Secrets:** gitleaks scans each pull request's commits and the whole history of `main` (`.gitleaks.toml`;
  `.gitleaksignore` lists reviewed past findings, all test fixtures).
- **Dependencies and images:** pip-audit, npm and pnpm audit over every locked dependency tree, and Trivy over both
  images (high and critical with a fix), with a CycloneDX bill of materials per image ([ci.yml](workflows/ci.yml)).
- **Releases** are signed, with build provenance ([releases](../docs/user-guide/releases.md)).

The results of CodeQL and of `main`'s Semgrep scans are in the repository's **Security › Code scanning** (code
scanning, secret scanning and push protection are switched on in the repository's settings by its owner).

## What is in scope

The code in this repository: the API (`apps/api`), the web app (`apps/web`), the images, compose files and Helm
chart (`infra/`), and the code AgentCanvas generates into exported projects. Vulnerabilities in a dependency belong
to that project, but tell us when AgentCanvas is exposed through it.

How AgentCanvas handles your data, and what it relies on you to provide, is described in the user guide's
[Security, privacy and compliance](../docs/user-guide/security.md) page.
