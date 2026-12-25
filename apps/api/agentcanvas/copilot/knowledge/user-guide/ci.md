# CI recipes

A pipeline can keep a project in step with its files, check every change and release it, with the
[command line](cli.md) (`agentcanvas`). This page has ready recipes for GitHub Actions (with the AgentCanvas action),
GitLab CI, Azure Pipelines and Bitbucket Pipelines. Each one does the same four things:

1. On a pull request: **plan** what the files would change in the project, **validate** the workflows and run their
   **test cases**, and fail when something breaks.
2. On the main branch: **apply** the plan, run an **experiment** with a minimum score, and **publish** to staging.
3. When someone approves: **promote** what staging serves to prod, unchanged.
4. On a schedule: tell you when the project **drifted** from the files (someone changed it in the web app).

The project's files come from `agentcanvas pull` ([Projects as code](projects-as-code.md)); here they are in a folder
called `project/` of your repository.

The [Git round trip](export.md#git-round-trip-a-pull-request-for-every-change) is a different thing: it commits a
workflow's **export** (a framework project) to a branch with a CI file that runs the export's own tests. Both can live in
one repository.

## Signing in from CI

Use a **service account** ([Service accounts](accounts.md#service-accounts)), never a person's token. Best, the job
trades its own identity token for a one-hour token of the account, so no secret is stored in CI. Set
`AGENTCANVAS_SERVICE_ACCOUNT` to the account's id, trust the CI's issuer on the account, and give the job its token:

| CI | The job's identity token | Trust on the service account |
| --- | --- | --- |
| GitHub Actions | `permissions: id-token: write`; the command line asks for it itself | issuer `https://token.actions.githubusercontent.com`, subject `repo:acme/agents:ref:refs/heads/main` (or `…:environment:production`) |
| GitLab CI | `id_tokens:` named `AGENTCANVAS_ID_TOKEN`, with `aud` your AgentCanvas address | issuer `https://gitlab.com` (or your GitLab's address), subject `project_path:acme/agents:ref_type:branch:ref:main` |
| Bitbucket Pipelines | `oidc: true` on the step, then `AGENTCANVAS_ID_TOKEN=$BITBUCKET_STEP_OIDC_TOKEN` | the issuer and audience shown under Repository settings › OpenID Connect; subject: the repository's UUID, then `:*` |
| Kubernetes jobs | a projected service account token, named in `AGENTCANVAS_ID_TOKEN_FILE` | your cluster's issuer, subject `system:serviceaccount:<namespace>:<name>` |
| Azure Pipelines, others | none the server can check: use a token instead | |

Without an identity token, make a token on the service account (`acs_…`, Create token) and keep it in the CI's
secret store as `AGENTCANVAS_TOKEN`. Limit the account to the project, the permissions and the environments the
pipeline needs: for these recipes `workspace.read`, `workflow.edit` and what the files change (applying each kind
needs its own permission, [Projects as code](projects-as-code.md)), `eval.manage` (test cases and experiments) and
`deployment.publish`, for the environments it publishes and promotes to. An account limited to some environments
cannot apply a file that sets a value for every environment, or another one's
([Tokens for some environments](accounts.md#tokens-for-some-environments)).

A token the server does not trust ends the command with exit code 3.

## Which version to pin

The recipes below say `<commit>` where the version goes. Put the full id of the commit your server was built from there
(**Settings › You › About** shows it, or take the commit you deployed). That works today, and a commit never changes
under you.

A release tag (`v1.2.3`) works in the same places, but only once your server's release has a tag. The command line is
not on PyPI, so no recipe installs it from there.

## GitHub Actions

The action `.github/actions/agentcanvas` in the AgentCanvas repository runs one `agentcanvas` command and reports it:
a summary on the job's page (the plan item by item, test results, scores against their minimums, what was released),
the step's outputs, and, with `comment: true`, a comment on the pull request that the next run updates. It installs
the command line from its own copy of the repository, so pin it to the version your server runs ([below](#which-version-to-pin)). It is not on the GitHub Marketplace.

| Input | What it is |
| --- | --- |
| `command` | the command and its arguments, e.g. `push project/ --check` (split as a shell would, never run by one) |
| `url`, `project`, `org` | the server's API address, the project (id or name), the organisation; by default the job's `AGENTCANVAS_*` environment |
| `service-account`, `audience` | sign in with the job's identity token (needs `id-token: write`) |
| `token` | or an API token, from a secret |
| `comment`, `comment-key` | `true`: also comment on the pull request (needs `pull-requests: write`); a key tells apart two steps with the same command |
| `fail-on-error` | `false`: the step passes whatever the exit code, and the outputs say what happened |
| `working-directory`, `install`, `python`, `summary`, `github-token` | where it runs; `false` when the job installed `agentcanvas` itself; the Python to install it with (3.11 or later); the job summary on or off; the token for the comment |

Outputs: `exit-code` and `ok`, `result` (the command's JSON answer, see [Output and exit codes](cli.md#output-and-exit-codes)),
`result-file` and `summary-file`.

```yaml
# .github/workflows/agentcanvas.yml
name: agentcanvas
on:
  pull_request:
    paths: ["project/**"]
  push:
    branches: [main]
    paths: ["project/**"]
  schedule:
    - cron: "0 6 * * 1-5"   # the drift check

permissions:
  id-token: write          # the job's identity token, traded for the service account's
  contents: read
  pull-requests: write     # the plan as a comment

env:
  AGENTCANVAS_URL: https://agentcanvas.example.com/api
  AGENTCANVAS_PROJECT: Support
  AGENTCANVAS_SERVICE_ACCOUNT: sa_…

jobs:
  check:
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with: { command: push project/, comment: true }      # the plan, on the pull request
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with: { command: validate, install: false }
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with: { command: test, install: false, comment: true }

  release:
    if: github.event_name == 'push'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with: { command: "push project/ --apply --idempotency-key ${{ github.run_id }}" }
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with: { command: 'eval -w support-bot --dataset "Smoke tests" --min-score 0.9', install: false }
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with: { command: "publish -w support-bot -e staging --idempotency-key ${{ github.run_id }}", install: false }

  promote:
    if: github.event_name == 'push'
    needs: release
    runs-on: ubuntu-latest
    environment: production    # GitHub asks the environment's reviewers first
    steps:
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with:
          command: "promote -w support-bot --from staging --to prod --idempotency-key ${{ github.run_id }}"
          service-account: sa_…    # the account that may promote to prod

  drift:
    if: github.event_name == 'schedule'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with: { command: push project/ --check }   # fails, with the differences, when the project drifted
```

A job that names an environment gets an identity token whose subject is `repo:acme/agents:environment:production`.
Trust that subject only on a second service account, the one that may promote to prod, and name it in the `promote`
job: then only that job, after the environment's reviewers approved, can release to prod. A prod environment whose rule asks for
approvals in AgentCanvas ([Environments and promotion](publish.md#environments-and-promotion)) answers
`"status": "pending"` instead, and the summary says which request waits.

To act on a result in a later step, give the step an `id` and read its outputs:

```yaml
      - id: drift
        uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        with: { command: push project/ --check, fail-on-error: false }
      - if: steps.drift.outputs.exit-code == '1'
        run: jq '.plan.items[] | select(.action != "none")' "${{ steps.drift.outputs.result-file }}"
```

What the server answers (workflow names, messages) is shown in the summary and the comment as text only: it cannot
add links, pictures or @-mentions, and in the job's log it cannot act as a workflow command. The token is never
printed.

Two more commands help in a pipeline. Set a project's secrets from the CI's secret store (the value goes through the
step's environment, never through the command), and try what was just released:

```yaml
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        env: { STAGING_OPENAI_KEY: "${{ secrets.STAGING_OPENAI_KEY }}" }
        with: { command: secrets set OPENAI_API_KEY --from-env STAGING_OPENAI_KEY -e staging }
      - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@<commit>
        env: { AGENTCANVAS_DEPLOYMENT_KEY: "${{ secrets.STAGING_BOT_KEY }}" }
        with: { command: "run -w support-bot -e staging --input-file smoke.json --wait 300", install: false }
```

The summary shows how the run ended, not its answer; the answer is in the job's log and the step's `result-file`.
Setting secrets needs the permission `secrets.manage` on the service account.

## GitLab CI

```yaml
# .gitlab-ci.yml
variables:
  AGENTCANVAS_URL: https://agentcanvas.example.com/api
  AGENTCANVAS_PROJECT: Support
  AGENTCANVAS_SERVICE_ACCOUNT: sa_…
  AGENTCANVAS_GIT: git+https://github.com/marunsct/AgentCanvas.git@<commit>     # the commit your server runs

default:
  image: python:3.12-slim
  id_tokens:
    AGENTCANVAS_ID_TOKEN:          # traded for the service account's token
      aud: https://agentcanvas.example.com
  before_script:
    - apt-get update -qq && apt-get install -y -qq git > /dev/null
    - >-
      pip install -q "agentcanvas-client @ $AGENTCANVAS_GIT#subdirectory=packages/client-python"
      "agentcanvas-cli @ $AGENTCANVAS_GIT#subdirectory=packages/cli"

check:
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
      changes: ["project/**/*"]
  script:
    - agentcanvas push project/
    - agentcanvas validate
    - agentcanvas test

release:
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
      changes: ["project/**/*"]
  script:
    - agentcanvas push project/ --apply --idempotency-key "$CI_PIPELINE_ID"
    - agentcanvas eval -w support-bot --dataset "Smoke tests" --min-score 0.9
    - agentcanvas publish -w support-bot -e staging --idempotency-key "$CI_PIPELINE_ID"

promote:
  needs: [release]
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
      when: manual                 # someone presses play
  environment: production
  script:
    - agentcanvas promote -w support-bot --from staging --to prod --idempotency-key "$CI_PIPELINE_ID"

drift:
  rules:
    - if: $CI_PIPELINE_SOURCE == "schedule"
  script:
    - agentcanvas push project/ --check
```

To keep a plan with the merge request, write the JSON answer to a report:
`agentcanvas --output json push project/ > plan.json` and add `artifacts: {paths: [plan.json]}` to the job.

## Azure Pipelines

Azure Pipelines gives a job no identity token the server can check, so keep a service account's token (`acs_…`) as a
secret variable `AGENTCANVAS_TOKEN` (in a variable group, or the pipeline's variables, marked secret).

```yaml
# azure-pipelines.yml
trigger:
  branches: { include: [main] }
  paths: { include: [project] }
pr:
  branches: { include: [main] }
  paths: { include: [project] }

pool: { vmImage: ubuntu-latest }

variables:
  - group: agentcanvas            # holds AGENTCANVAS_TOKEN, secret
  - name: AGENTCANVAS_URL
    value: https://agentcanvas.example.com/api
  - name: AGENTCANVAS_PROJECT
    value: Support
  - name: AGENTCANVAS_GIT          # the commit your server runs
    value: git+https://github.com/marunsct/AgentCanvas.git@<commit>
  - name: isMain
    value: ${{ eq(variables['Build.SourceBranch'], 'refs/heads/main') }}

steps:
  - task: UsePythonVersion@0
    inputs: { versionSpec: "3.12" }
  - script: |
      pip install -q "agentcanvas-client @ $AGENTCANVAS_GIT#subdirectory=packages/client-python" \
        "agentcanvas-cli @ $AGENTCANVAS_GIT#subdirectory=packages/cli"
    displayName: Install agentcanvas
  - script: agentcanvas push project/ && agentcanvas validate && agentcanvas test
    displayName: Plan and check
    env: { AGENTCANVAS_TOKEN: $(AGENTCANVAS_TOKEN) }   # a secret reaches a script only when named
  - script: |
      agentcanvas push project/ --apply --idempotency-key "$(Build.BuildId)"
      agentcanvas eval -w support-bot --dataset "Smoke tests" --min-score 0.9
      agentcanvas publish -w support-bot -e staging --idempotency-key "$(Build.BuildId)"
    displayName: Apply and publish to staging
    condition: and(succeeded(), eq(variables.isMain, true))
    env: { AGENTCANVAS_TOKEN: $(AGENTCANVAS_TOKEN) }
```

Promote from a second stage with a deployment job on an Azure DevOps environment that has an approval check:
its step runs `agentcanvas promote -w support-bot --from staging --to prod`. On Azure Repos, a pull request's checks
come from a branch policy: add this pipeline to the main branch's build validation.

## Bitbucket Pipelines

```yaml
# bitbucket-pipelines.yml
image: python:3.12-slim

pipelines:
  pull-requests:
    "**":
      - step:
          name: Plan and check
          oidc: true
          script:
            - &setup >-
              apt-get update -qq && apt-get install -y -qq git > /dev/null &&
              export AGENTCANVAS_GIT=git+https://github.com/marunsct/AgentCanvas.git@<commit> &&
              pip install -q "agentcanvas-client @ $AGENTCANVAS_GIT#subdirectory=packages/client-python"
              "agentcanvas-cli @ $AGENTCANVAS_GIT#subdirectory=packages/cli"
            - export AGENTCANVAS_ID_TOKEN=$BITBUCKET_STEP_OIDC_TOKEN
            - agentcanvas push project/
            - agentcanvas validate
            - agentcanvas test
  branches:
    main:
      - step:
          name: Apply and publish to staging
          oidc: true
          script:
            - *setup
            - export AGENTCANVAS_ID_TOKEN=$BITBUCKET_STEP_OIDC_TOKEN
            - agentcanvas push project/ --apply --idempotency-key "$BITBUCKET_BUILD_NUMBER"
            - agentcanvas eval -w support-bot --dataset "Smoke tests" --min-score 0.9
            - agentcanvas publish -w support-bot -e staging --idempotency-key "$BITBUCKET_BUILD_NUMBER"
      - step:
          name: Promote to prod
          trigger: manual
          deployment: production
          oidc: true
          script:
            - *setup
            - export AGENTCANVAS_ID_TOKEN=$BITBUCKET_STEP_OIDC_TOKEN
            - agentcanvas promote -w support-bot --from staging --to prod --idempotency-key "$BITBUCKET_BUILD_NUMBER"
  custom:
    drift:                          # run it from a schedule (Pipelines › Schedules)
      - step:
          oidc: true
          script:
            - *setup
            - export AGENTCANVAS_ID_TOKEN=$BITBUCKET_STEP_OIDC_TOKEN
            - agentcanvas push project/ --check
```

Set `AGENTCANVAS_URL`, `AGENTCANVAS_PROJECT` and `AGENTCANVAS_SERVICE_ACCOUNT` as repository variables.

## Exit codes in a pipeline

Every command ends with the same codes ([Output and exit codes](cli.md#output-and-exit-codes)), so a pipeline can
tell a failed check from a broken pipeline:

| Exit code | In a pipeline |
| --- | --- |
| 0 | carry on |
| 1 | a check failed (a test, a score, drift, a release gate): the change needs work |
| 2 | the pipeline asks wrongly (an unknown workflow or dataset, no address): fix the pipeline |
| 3 | the credential is refused or lacks a permission: fix the service account or its trust |
| 4 | the server could not be reached or failed after the client's retries: run the job again |

A retried job with the same `--idempotency-key` (the CI run's id) applies, publishes or promotes once.
