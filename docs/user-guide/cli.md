# Command line

`agentcanvas` is AgentCanvas's command line, for CI pipelines and terminals. It keeps a project as files
([Projects as code](projects-as-code.md)), checks workflows (validation, test cases, experiments) and releases them
(publish, promote, roll back), with an answer a pipeline can read and an exit code for each outcome. It uses the
[Python client](api.md#client-libraries) and needs Python 3.11 or later.

It is not on PyPI yet: install it from a checkout of the release your server runs.

```bash
pip install ./packages/client-python ./packages/cli
agentcanvas --version
```

## Sign in

The command line needs the server's address and a token.

| Setting | Option | Environment | Saved by `login` |
| --- | --- | --- | --- |
| The API's address (through the web server, it ends in `/api`) | `--url` | `AGENTCANVAS_URL` | yes |
| A token: a personal API token (`act_…`) or a service account's (`acs_…`) | none (never on the command line) | `AGENTCANVAS_TOKEN` | yes |
| The project, by id or name | `--project`, `-p` | `AGENTCANVAS_PROJECT` | yes |
| The organisation, by id (when you belong to several) | `--org` | `AGENTCANVAS_ORG` | yes |
| How long to wait for each answer, in seconds (default: 30, and as long as the server may take where it runs tests or a workflow first, up to 30 minutes) | `--timeout` | `AGENTCANVAS_TIMEOUT` | no |

An option comes first, then the environment, then what `login` saved. Without a project, the command line uses your
only project, or asks which.

On your own computer, `login` checks a token and saves it with the address, in a file only you can read
(`~/.config/agentcanvas/config.json`, or `AGENTCANVAS_CONFIG`):

```bash
agentcanvas login --url https://agentcanvas.example.com/api --project Support
API token (act_… or acs_…):
agentcanvas whoami
agentcanvas logout          # removes the saved token
```

`login --token-stdin` reads the token from standard input instead of asking. The command line never prints a token.

### In CI, without a stored secret

A CI job with its own identity token trades it for a one-hour token of a service account that trusts it
([Service accounts](accounts.md#service-accounts)). Set `AGENTCANVAS_SERVICE_ACCOUNT` to the account's id and leave
`AGENTCANVAS_TOKEN` unset; each command then trades the job's token first:

- **GitHub Actions**: give the job `permissions: id-token: write`. The command line asks GitHub for the job's token,
  for the audience `AGENTCANVAS_AUDIENCE` (by default the server's address, e.g. `https://agentcanvas.example.com`).
  Trust that audience on the service account.
- **Kubernetes and other CI**: put the token in `AGENTCANVAS_ID_TOKEN`, or name the file that holds it (a projected
  service account token) in `AGENTCANVAS_ID_TOKEN_FILE`.

A token the server does not trust ends the command with exit code 3.

## Commands

| Command | What it does | Fails (exit 1) when |
| --- | --- | --- |
| `agentcanvas pull [DIR]` | Downloads the project's manifest into a folder (default: here). `--clean` removes manifest files the project no longer has; other files (a README, `.git`) are never touched. | the server sends a path outside the folder |
| `agentcanvas push [DIR]` | Plans what applying the folder would change and shows it, item by item. Changes nothing. | with `--check`: the plan has changes (the project drifted from the files) |
| `agentcanvas push [DIR] --apply` | Plans, then applies exactly that plan. `--prune` also deletes what the files leave out (never secrets). `--plan-hash HASH` applies only if the plan is still the one you reviewed. | the server refuses the plan or a change |
| `agentcanvas validate [-w WORKFLOW]…` | Validates the workflows' drafts on the server (every workflow by default). | a workflow has an error |
| `agentcanvas test [-w WORKFLOW]… [--version V]` | Runs the saved test cases, against the draft or a version. | a test case fails |
| `agentcanvas eval -w WORKFLOW --dataset NAME [--min-score [EVALUATOR=]SCORE]…` | Runs an experiment on a dataset with the workflow's evaluators, waits for it (`--timeout`, here for the whole experiment: default 30 minutes) and checks the mean scores. `--min-score 0.8` applies to every evaluator, `--min-score exact=0.9` to one. | the experiment does not finish, or a score is below its minimum or missing |
| `agentcanvas publish -w WORKFLOW [-e ENVIRONMENT]` | Publishes the draft (to `prod` by default) after the release checklist. `-m` sets the message; admins may give `--override-reason`. | the checklist or the release gate fails |
| `agentcanvas promote -w WORKFLOW --from ENV --to ENV` | Releases what one environment serves, unchanged, to another (or `--version V` instead of `--from`). | the target's checks fail |
| `agentcanvas rollback -w WORKFLOW -e ENVIRONMENT [--version V]` | Points the environment back at the version it served before (or the one named). | the server refuses |
| `agentcanvas runs tail RUN_ID` | Follows a run's events until it ends. | the run ends in error or is cancelled |
| `agentcanvas export -w WORKFLOW [-f FRAMEWORK] [--target T] [PATH]` | Downloads the workflow as a project of its framework, or another one, as a zip. | the export fails |
| `agentcanvas whoami`, `login`, `logout` | Who the credential acts as, and its limits; signing in and out. | |

A workflow is named by its folder in the manifest (`support-bot`), its name, or its id (`wf_…`).

**Releases that wait.** When the environment's rule asks for approvals
([Environments and promotion](publish.md#environments-and-promotion)), `publish` and `promote` answer
`"status": "pending"` with the request and exit 0: the release happens when it is approved.

**Deployment keys.** A first publish makes the deployment's key, shown once. The command line never prints it:
`--key-file FILE` writes it to a file only you can read. Without it, make a key later under the deployment's keys.

**Retried jobs.** `publish`, `promote`, `rollback` and `push --apply` take `--idempotency-key KEY`. A job that is run
again with the same key (for example the CI run's id) is done once and gets the first answer
([API reference](api.md)).

## Output and exit codes

Each command writes text, or with `--json` (the same as `--output json`, or `AGENTCANVAS_OUTPUT=json`) one JSON document on one line:
`{"command": "test", "ok": true, "exit_code": 0, ...}`. An error is
`{"ok": false, "error": {"status": 422, "code": "invalid", "title": "...", "detail": "...", "errors": [...]}}`, with the
release checklist when a release was refused. `runs tail --output json` writes one line per event
(`{"event": {...}}`), then the result.

| Exit code | Means |
| --- | --- |
| 0 | done |
| 1 | a check failed, or the server refused the request |
| 2 | asked wrongly, or something the command needs is missing (an unknown workflow, no address) |
| 3 | not signed in, or not allowed (401, 403) |
| 4 | the server could not be reached, did not answer in time, or failed (after the client's retries) |

## In a pipeline

Plan on every pull request and apply on the main branch, with the same files:

```yaml
# GitHub Actions
permissions:
  id-token: write
  contents: read
env:
  AGENTCANVAS_URL: https://agentcanvas.example.com/api
  AGENTCANVAS_PROJECT: Support
  AGENTCANVAS_SERVICE_ACCOUNT: sa_…
steps:
  - uses: actions/checkout@v4
  - run: pip install ./agentcanvas/packages/client-python ./agentcanvas/packages/cli
  - run: agentcanvas push project/                       # the plan, in the job's log
  - run: agentcanvas push project/ --apply --idempotency-key "$GITHUB_RUN_ID"
    if: github.ref == 'refs/heads/main'
  - run: agentcanvas test && agentcanvas eval -w support-bot --dataset "Smoke tests" --min-score 0.9
  - run: agentcanvas publish -w support-bot -e staging --idempotency-key "$GITHUB_RUN_ID"
```

`agentcanvas push --check` in a scheduled job tells you when someone changed the project outside the files.

[CI recipes](ci.md) has whole pipelines for GitHub Actions (with the AgentCanvas action, which also reports each
command on the job's page and the pull request), GitLab CI, Azure Pipelines and Bitbucket Pipelines.
