# agentcanvas (command line)

The AgentCanvas command line for CI pipelines and terminals: keep a project as files (`pull`, `push`), check workflows
(`validate`, `test`, `eval`), release them (`publish`, `promote`, `rollback`, `deployments`), run them (`run`,
`runs tail`), start a project from files (`import`), set secrets (`secrets set`) and export workflows (`export`). Every command answers text or, with `--output json`, one JSON document, and its exit code says how it
went: 0 done, 1 a check failed or the server refused, 2 asked wrongly, 3 not signed in or not allowed, 4 the server
could not be reached or failed.

It is built on the generated Python client (`packages/client-python`) and needs Python 3.11+. Not on PyPI:
install both from the commit your server was built from (Settings › You › About shows it), or from a release tag once
that release has one. From a checkout: `pip install ./packages/client-python ./packages/cli`.

```bash
pip install \
  "agentcanvas-client @ git+https://github.com/marunsct/AgentCanvas.git@<commit>#subdirectory=packages/client-python" \
  "agentcanvas-cli @ git+https://github.com/marunsct/AgentCanvas.git@<commit>#subdirectory=packages/cli"
export AGENTCANVAS_URL=https://agentcanvas.example.com/api AGENTCANVAS_TOKEN=act_…
agentcanvas pull support/ -p Support
agentcanvas push support/ --apply
```

The user guide's page, docs/user-guide/cli.md, has every command, sign-in in CI with a service account (no stored
secret) and a pipeline example.

## Working on it

`agentcanvas_cli/main.py` holds the commands and the parser (stdlib argparse), `config.py` where the address and
credentials come from, `files.py` the manifest folder (it never writes outside it). `apps/api/tests/test_cli.py` runs
the command line against the API in process, with golden JSON answers in `apps/api/tests/golden/cli`
(`UPDATE_GOLDEN=1` rewrites them). `make lint` checks it (ruff, pyright strict). The version moves with the release
(`scripts/release.py`).
