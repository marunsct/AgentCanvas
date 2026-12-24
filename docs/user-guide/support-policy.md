# Support policy

What the maintainers of AgentCanvas commit to for each release line. Words in **OWNER:** brackets are decisions the
project owner has not made yet; until they are, the rule beside them is what applies.

## Release lines

- **Minor releases** (`1.4.0`, `1.5.0`) come out about every **OWNER: 4–8 weeks**. Each minor line gets patch
  releases (`1.4.1`) with bug and security fixes.
- **Supported:** the newest minor line and the one before it (N and N-1). Each minor line is supported for
  **12 months** from its first release, or until two newer minor lines are out, whichever is later.
- **Long-term support (LTS):** **OWNER: one minor line a year**, named in its release notes, gets security and
  critical fixes for **OWNER: 24 months**. Until a line is named LTS, there is none.
- **Major releases** may remove or rename settings, APIs and workflow fields, always with upgrade notes and, where
  possible, one minor line that warns first. The API keeps `/v1` working for the whole of a major line.
- Before 1.0, the 0.x lines follow the same N / N-1 rule with 6 months instead of 12.

| Kind of fix | Newest line (N) | N-1 | LTS line | Older |
|---|---|---|---|---|
| Critical or high security fix | yes | yes | yes | no: upgrade |
| Medium or low security fix | yes | yes | if the fix is small | no |
| Bug fix | yes | serious ones | critical ones | no |
| New features | yes | no | no | no |

Security fixes are released within the targets of the [security policy](https://github.com/marunsct/AgentCanvas/blob/main/.github/SECURITY.md#response-targets);
advisories name every supported line that is affected and the release that fixes each.

## Upgrades

- Every release can be upgraded to from any supported older release of the same major line in one step: migrations
  run in order, and the [upgrade notes](upgrade-notes/index.md) of each release in between say what else to do.
- A database migration never needs downtime unless its release's upgrade notes say so; the API of the previous minor
  release keeps working against the new schema while a rolling upgrade is in progress
  ([Deploy and operate](deploy.md)).
- Rolling back to the previous release is supported (`helm rollback`); the database stays at the newer revision,
  which the older API accepts.

## What is supported

The images, Helm chart and compose files of a release ([Releases](releases.md)), on Kubernetes versions still
supported upstream and on Docker Engine 24 or newer, with PostgreSQL 16 or 17 (pgvector) and the identity providers
the [accounts guide](accounts.md) lists. A server built from a commit that is not a release, or with changed code, is
supported on a best-effort basis only.

## Asking for help

Attach a [support bundle](operations.md#support-bundle) to a request: one command makes it, it holds the versions,
settings, state and errors we would ask for, and no content of runs, names, addresses or keys. Look through it before
you send it. Do not send database dumps, logs as they are, or `.env` files; we never ask for a key or a password.

## Continuity

- **Source:** the full source, build files and history are public on GitHub; every release is reproducible from its
  tag with the documented build.
- **OWNER: source escrow** for customers who need it (an escrow agent, deposit on every minor release), and
  **OWNER: commercial support** contacts and hours. Until then, support is through GitHub issues and the security
  policy's private reporting.
- **End of life:** a release line's end of support is announced in the release notes at least **3 months** ahead.
