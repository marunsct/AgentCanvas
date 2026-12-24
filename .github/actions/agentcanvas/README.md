# AgentCanvas GitHub Action

Runs one `agentcanvas` command (plan, apply, validate, test, eval, publish, promote, rollback) in a GitHub Actions
job, and reports what it did on the job's page, in the step's outputs and, if asked, in a pull request comment.

```yaml
permissions:
  id-token: write        # sign in with the job's own identity token: no stored secret
  contents: read
steps:
  - uses: actions/checkout@v4
  - uses: <owner>/<repository>/.github/actions/agentcanvas@<commit>
    with:
      url: https://agentcanvas.example.com/api
      project: Support
      service-account: sa_…
      command: push project/ --check
```

Inputs, outputs and recipes for GitHub Actions, GitLab CI, Azure Pipelines and Bitbucket Pipelines:
[docs/user-guide/ci.md](../../../docs/user-guide/ci.md). The command line itself: [docs/user-guide/cli.md](../../../docs/user-guide/cli.md).

The action installs the command line from its own copy of this repository, so the two always match: pin the action
to the full id of the commit your server was built from (Settings › You › About shows it). A release tag works too, once
that release has one. It is not on the GitHub Marketplace.
