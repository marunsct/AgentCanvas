# Cookbook

Whole tasks with the AgentCanvas API, the [client libraries](clients.md) and the [command line](cli.md), each one
short enough to copy. What every call has in common is in [API conventions](api.md), every endpoint in the
[API reference](api-reference/index.md).

The examples use `https://agentcanvas.example.com/api` for your server's API (through the web server it ends in
`/api`), `act_…` for a personal API token, `acs_…` for a service account's, and `dep_…`, `wf_…`, `prj_…` for the ids
of a deployment, a workflow and a project (each page of the app shows them, and so does the API).

| Recipe | Uses |
|---|---|
| [Call a published workflow from your application](#call-a-published-workflow-from-your-application) | a deployment key, `runs/wait` |
| [Stream the answer as it is written](#stream-the-answer-as-it-is-written) | `runs/stream`, server-sent events |
| [Long runs: start now, collect the result later](#long-runs-start-now-collect-the-result-later) | `runs`, `runs/{run_id}`, a signed callback |
| [Answer a pause from your application](#answer-a-pause-from-your-application) | `interrupts`, `threads/{thread_id}/resume` |
| [Start workflows from your own system's events](#start-workflows-from-your-own-systems-events) | `projects/{id}/events` |
| [React to what happens: event webhooks](#react-to-what-happens-event-webhooks) | `org/webhooks`, a signed receiver |
| [Keep a project in Git](#keep-a-project-in-git) | `agentcanvas pull`, `push` |
| [Check every pull request](#check-every-pull-request) | `agentcanvas validate`, `test`, `eval`, the GitHub Action |
| [Promote what staging tested, and roll back](#promote-what-staging-tested-and-roll-back) | `agentcanvas promote`, `rollback` |
| [Copy a project to another server](#copy-a-project-to-another-server) | `projects/{id}/manifest`, `projects/import` |
| [Report on every conversation](#report-on-every-conversation) | `threads`, pages |
| [Replace a deployment key without downtime](#replace-a-deployment-key-without-downtime) | `deployments/{id}/keys` |
| [Give each environment its own secrets and settings](#give-each-environment-its-own-secrets-and-settings) | `secrets`, `variables` with `environment` |

## Call a published workflow from your application

Publish the workflow (**Publish**), and keep the deployment's key that publishing shows once
([Deployment keys](publish.md#deployment-keys)). Your application sends its input and waits for the result:

```python
import os
from agentcanvas_client import Client

with Client("https://agentcanvas.example.com/api", token=os.environ["SUPPORT_BOT_KEY"]) as api:
    result = api.api_run_wait("dep_…", {
        "input": {"question": "Where is my order 1042?"},
        "user_id": "customer-381",       # your end user: their memories stay theirs, and you can erase them
    })
    if result["status"] == "success":
        print(result["output"])
    elif result["status"] == "interrupted":
        print("waits for an answer:", result["interrupts"])   # see "Answer a pause"
    elif result["status"] == "running":
        print("still running after 5 minutes: read it later with api_run_get")
    else:
        print("failed:", result["error"])
```

```ts
import { AgentCanvasClient } from "@agentcanvas/client";

const api = new AgentCanvasClient({ baseUrl: "https://agentcanvas.example.com/api", token: process.env.SUPPORT_BOT_KEY });
const result = await api.apiRunWait("dep_…", { input: { question: "Where is my order 1042?" }, user_id: "customer-381" });
```

```bash
curl -sS -X POST https://agentcanvas.example.com/api/v1/deployments/dep_…/runs/wait \
  -H "Authorization: Bearer $SUPPORT_BOT_KEY" -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(uuidgen)" \
  -d '{"input": {"question": "Where is my order 1042?"}, "user_id": "customer-381"}'
```

- **A conversation** continues when you send the `thread_id` of the answer with the next message.
- **Retries are safe.** The clients send an `Idempotency-Key` and retry with the same one, so a run is started once
  even when the network fails ([Retries](api.md#retries)); with `curl`, send your own.
- The answer is marked as AI-generated: the `X-AI-Generated: true` header and `generated_by`
  ([Call a deployment](publish.md#call-a-deployment)).

## Stream the answer as it is written

`runs/stream` answers server-sent events while the run works: steps starting and finishing, text as the model
writes it, and the end of the run.

```python
with api.api_run_stream("dep_…", {"input": {"question": "Summarise ticket 1042"}}) as stream:
    print("run", stream.run_id, "in conversation", stream.thread_id)
    for event in stream:
        ev = event.json()
        if ev["type"] == "TEXT_MESSAGE_CONTENT":
            print(ev["delta"], end="", flush=True)
        elif ev["type"] in ("RUN_FINISHED", "RUN_ERROR"):
            break
result = api.api_run_get("dep_…", stream.run_id)   # the run's result, as runs/wait gives it
```

```ts
const stream = await api.apiRunStream("dep_…", { input: { question: "Summarise ticket 1042" } });
for await (const event of stream) {
  const ev = event.json<{ type: string; delta?: string }>();
  if (ev.type === "TEXT_MESSAGE_CONTENT") process.stdout.write(ev.delta ?? "");
}
const result = await api.apiRunGet("dep_…", stream.runId!);
```

When a safety block or an [organisation guard](accounts.md#organisation-guards) checks the answer, the stream
carries the steps and the checked result only, never text written before the check. A browser must not hold the
deployment key: stream from your server, or use [AG-UI](publish.md#connect-a-copilotkit-style-front-end-ag-ui) or a
[share link](publish.md#share-as-an-app-or-a-chat-widget).

## Long runs: start now, collect the result later

A run that may take more than 5 minutes, or wait in the run queue, is started with `runs`, which answers at once
(`202`, `"status": "running"`). Then either ask for the result now and then:

```python
import time

started = api.api_run_start("dep_…", {"input": {"report": "Q4"}})
while (result := api.api_run_get("dep_…", started["run_id"]))["status"] == "running":
    time.sleep(5)
print(result["status"], result.get("output"))
```

or be told: create the deployment's callback secret once (**Callback secret** under **Publish › Publish & API**, or
`POST /v1/deployments/{id}/callback-secret`), then send `callback_url`:

```python
api.api_run_start("dep_…", {"input": {"report": "Q4"}, "callback_url": "https://app.example.com/agentcanvas/done"})
```

AgentCanvas then `POST`s the run's result to that address when the run ends, signed like
[event webhooks](#react-to-what-happens-event-webhooks): check it with the same `verify` function, keyed with the
callback secret. `X-AgentCanvas-Delivery` is the run's id, the same on every retry
([Be called back when a run ends](publish.md#be-called-back-when-a-run-ends)).

## Answer a pause from your application

A workflow with an approval or a question for a person pauses: its answer has `"status": "interrupted"` and the
pauses in `interrupts`, each with its `id` and `kind`. Answer it with `resume`:

```python
result = api.api_run_wait("dep_…", {"input": {"refund": {"order": "1042", "amount": 80}}})
while result["status"] == "interrupted":
    pause = result["interrupts"][0]
    print("asks:", pause)
    answer = input("approve? [y/n] ") == "y"      # your own screen, chat or ticket
    result = api.api_resume("dep_…", result["thread_id"], {"value": answer, "interrupt_id": pause["id"]})
print(result["status"], result.get("output"))
```

An approval takes `true` or `false`, a question the answer's text. A pause whose step names who decides it is
refused here (`403`) unless the step lets the caller answer too: it waits in those people's Inbox instead
([Who may decide](run-and-debug.md#who-may-decide)). With several pauses waiting, name the one you answer
([Several pauses at once](run-and-debug.md#several-pauses-at-once)).

## Start workflows from your own system's events

Your CRM, shop or ticket system sends AgentCanvas what happened; event handlers in the project's workspace decide
which workflows start ([Events](workspace.md#events)), and Wait steps that wait for the event carry on. Use a
service account's token with the **Run** permission (`run.start`), limited to the project:

```python
with Client("https://agentcanvas.example.com/api", token=os.environ["AGENTCANVAS_TOKEN"]) as api:
    event = {"type": "crm.lead.created", "data": {"lead_id": "L-1042", "amount": 72000}}
    print(api.dry_run("prj_…", event))                                  # what would happen; changes nothing
    done = api.send_event("prj_…", event, idempotency_key="crm-lead-L-1042")
    print(done["status"], [h["runs"] for h in done["handlers"]])        # handled, and the runs it started
```

The `Idempotency-Key` makes a retry of the same delivery count once, for 24 hours; a handler's `dedup_key` keeps a
second delivery of the same lead from starting it again for longer. The project's **Events** page keeps the log.

## React to what happens: event webhooks

Hear about failed runs, releases and approvals as they happen. An admin adds a webhook (**Settings › Organisation ›
Event webhooks**, or the API) and keeps its signing secret, shown once:

```python
with Client("https://agentcanvas.example.com/api", token=os.environ["ADMIN_TOKEN"]) as api:
    hook = api.create_webhook({
        "url": "https://hooks.example.com/agentcanvas",
        "types": ["run.failed", "deployment.published", "release.requested"],   # or ["*"]
    })
    print("store this secret:", hook["secret"])
    print(api.test_webhook(hook["id"]))      # sends webhook.test now
```

The receiver checks the signature and the time before it trusts anything, answers within 10 seconds (do the work
later), and ignores an event `id` it has seen: every event is sent at least once.

```python
import hashlib
import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


def verify(secret: str, timestamp: str, signature: str, body: bytes, now: float | None = None) -> bool:
    """True when AgentCanvas signed this body with the secret less than five minutes ago."""
    if not timestamp.isdigit() or abs((time.time() if now is None else now) - int(timestamp)) > 300:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


SECRET = os.environ["AGENTCANVAS_WEBHOOK_SECRET"]
seen: set[str] = set()  # keep these in your database


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        stamp = self.headers.get("X-AgentCanvas-Timestamp", "")
        if not verify(SECRET, stamp, self.headers.get("X-AgentCanvas-Signature", ""), body):
            self.send_response(401)
            self.end_headers()
            return
        event = json.loads(body)
        if event["id"] not in seen:
            seen.add(event["id"])
            print(event["type"], event["data"])  # queue the real work here
        self.send_response(204)
        self.end_headers()


HTTPServer(("", 8080), Receiver).serve_forever()
```

```js
// Node.js
import { createHmac, timingSafeEqual } from "node:crypto";
import { createServer } from "node:http";

function verify(secret, timestamp, signature, body) {
  if (!/^\d+$/.test(timestamp) || Math.abs(Date.now() / 1000 - Number(timestamp)) > 300) return false;
  const expected = Buffer.from("sha256=" + createHmac("sha256", secret).update(`${timestamp}.`).update(body).digest("hex"));
  const given = Buffer.from(signature);
  return expected.length === given.length && timingSafeEqual(expected, given);
}

createServer((req, res) => {
  const chunks = [];
  req.on("data", (chunk) => chunks.push(chunk));
  req.on("end", () => {
    const body = Buffer.concat(chunks);
    const ok = verify(process.env.AGENTCANVAS_WEBHOOK_SECRET, req.headers["x-agentcanvas-timestamp"] ?? "",
      req.headers["x-agentcanvas-signature"] ?? "", body);
    if (!ok) return res.writeHead(401).end();
    const event = JSON.parse(body);
    console.log(event.type, event.data); // check event.id against the ones you have seen, then queue the work
    res.writeHead(204).end();
  });
}).listen(8080);
```

An event carries ids and statuses only, never what a run was asked or answered: read the rest through the API with
its ids. Every event type, the retries and the delivery log are in [Event webhooks](events.md).

## Keep a project in Git

Keep the project's workflows, tests, triggers, datasets, evaluators, gates and variables as files, review changes
as pull requests, and apply exactly the plan you reviewed ([Projects as code](projects-as-code.md)):

```bash
pip install ./agentcanvas/packages/client-python ./agentcanvas/packages/cli
agentcanvas login --url https://agentcanvas.example.com/api --project Support
agentcanvas pull project/                     # the project as files; commit them
# … change project/workflows/support-bot/workflow.ir.json, or edit in the app and pull again …
agentcanvas push project/                     # the plan, item by item, and its hash on the last line
agentcanvas push project/ --apply --plan-hash 3f9c…   # applies that plan, or refuses if the project changed since
```

Nothing is deleted unless you add `--prune`, secrets' values never leave the server, and applying never publishes:
releases go through [promotion](#promote-what-staging-tested-and-roll-back). `agentcanvas push project/ --check`
in a scheduled job fails when someone changed the project outside the files.

## Check every pull request

Before a change is merged, validate the workflows, run their saved test cases and an experiment with minimum
scores. Each command's exit code tells the pipeline what happened (0 done, 1 a check failed, 3 not signed in or not
allowed, 4 the server could not be reached: [Output and exit codes](cli.md#output-and-exit-codes)):

```bash
agentcanvas validate
agentcanvas test
agentcanvas eval -w support-bot --dataset "Smoke tests" --min-score 0.8 --min-score exact=0.95
```

In GitHub Actions, the AgentCanvas action runs the same commands, signs in with the job's own identity token (no
stored secret) and puts the plan, test results and scores on the pull request:

```yaml
permissions: { id-token: write, contents: read, pull-requests: write }
env:
  AGENTCANVAS_URL: https://agentcanvas.example.com/api
  AGENTCANVAS_PROJECT: Support
  AGENTCANVAS_SERVICE_ACCOUNT: sa_…     # a service account that trusts this repository
steps:
  - uses: actions/checkout@v4
  - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@v1.2.3     # the release your server runs
    with: { command: push project/, comment: true }
  - uses: marunsct/AgentCanvas/.github/actions/agentcanvas@v1.2.3
    with: { command: test, install: false, comment: true }
```

[CI recipes](ci.md) has whole pipelines for GitHub Actions, GitLab CI, Azure Pipelines and Bitbucket Pipelines,
and how a service account comes to trust a CI job.

## Promote what staging tested, and roll back

Publish the draft to the first environment, then promote the very version it tested, unchanged, to the next:

```bash
agentcanvas publish -w support-bot -e staging --idempotency-key "$CI_RUN_ID"
agentcanvas test -w support-bot --version 1.4.0          # what staging serves, tested again if you like
agentcanvas promote -w support-bot --from staging --to prod --idempotency-key "$CI_RUN_ID"
```

When prod's release rule asks for approvals, `promote` answers `"status": "pending"` with the request and exits 0:
the release happens when the approvers approve it in their Inbox, and the `release.requested` and `release.approved`
[events](events.md) tell your systems. Approving needs a person's own sign-in, never an API token
([Release rules and approvals](publish.md#release-rules-and-approvals)).

Something wrong in prod? Point it back at the version it served before, in one call; keys and addresses stay:

```bash
agentcanvas rollback -w support-bot -e prod               # or --version 1.3.2
```

The same through the API: `POST /v1/workflows/{wf_id}/promote` with `{"from_environment": "staging",
"to_environment": "prod"}` (`202` with the request when it waits for approval), and
`POST /v1/deployments/{dep_id}/rollback`. `GET /v1/deployments/{dep_id}/releases` lists every publish, promotion and
rollback with who asked and who approved.

## Copy a project to another server

Move a project from a test server to the production server, or start a new project from a colleague's: download its
manifest from one server and import it on the other.

```python
with Client("https://agentcanvas-test.example.com/api", token=os.environ["TEST_TOKEN"]) as src:
    files = src.get_manifest("prj_…", format="json")["files"]
with Client("https://agentcanvas.example.com/api", token=os.environ["PROD_TOKEN"]) as dst:
    made = dst.import_project({"files": files, "name": "Support"})
    print("new project", made["project_id"])
    for item in made["skipped"]:
        print("to do:", item["kind"], item["name"], item.get("skipped") or item.get("note"))
```

From a terminal, `agentcanvas pull support/` on one server and `agentcanvas import support/ --name Support` on the
other do the same ([Command line](cli.md)).

Secrets' values, tokens and knowledge bases' documents never travel: the import lists the secrets to set (a new
connection's `note` in `applied` says which one it needs), and the versions to publish. Publish
the workflows in the new project, then apply the same files again (`agentcanvas push --apply`) to add the triggers
and online evaluators that wait for a deployment ([A new project from a manifest](projects-as-code.md#a-new-project-from-a-manifest)).

## Report on every conversation

Read every conversation of a workflow in a period, a page at a time, for a report or your data warehouse:

```python
import csv
import sys

writer = csv.writer(sys.stdout)
writer.writerow(["thread", "status", "source", "runs", "tokens", "cost_usd", "started"])
for t in api.iter_list_threads(workflow_id="wf_…", since="2026-12-01T00:00:00Z", until="2027-01-01T00:00:00Z",
                               limit=200):
    writer.writerow([t["id"], t["status"], t.get("source"), t.get("runs"), t.get("tokens"), t.get("cost_usd"),
                     t["created_at"]])
```

`source` says where each conversation came from (the API, a trigger, a share link, MCP…). One conversation's runs
are in `GET /v1/threads/{thread_id}/runs` (`api.thread_runs`), who did what in it in `.../trajectory`; how lists
are paged is in [Pages](api.md#pages).

## Replace a deployment key without downtime

Give each caller its own key, and replace one without a moment when nothing works:

```python
new = api.create_deployment_key("dep_…", {"name": "CRM 2027", "expires_in_days": 365})
print("give the CRM:", new["api_key"])          # shown this once
# … once the CRM uses the new key, the old one's last use stops moving …
for key in api.list_deployment_keys("dep_…"):
    print(key["id"], key["name"], key["prefix"], key["last_used_at"], key["active"])
api.revoke_deployment_key("dep_…", "dky_…")      # the old key's id: refused at once, on every server
```

Or let a timer do it: `POST /v1/deployments/{id}/rotate-key` with `{"overlap_hours": 24}` makes a new key and stops
the others after a day. Making, revoking and rotating keys is in the audit log, with the key's first characters only.

## Give each environment its own secrets and settings

The same workflow calls your CRM's test system from `staging` and the live one from `prod`. A secret or a variable
has a value for every environment and, where needed, an environment's own value:

```python
api.put_secret("prj_…", "CRM_TOKEN", {"value": os.environ["CRM_TEST_TOKEN"]})                    # every environment
api.put_secret("prj_…", "CRM_TOKEN", {"value": os.environ["CRM_LIVE_TOKEN"]}, environment="prod")  # prod's own
api.put_variable("prj_…", "CRM_URL", {"value": "https://test.crm.example.com"})
api.put_variable("prj_…", "CRM_URL", {"value": "https://crm.example.com"}, environment="prod")
```

The workflow names them, never their values: `{"$secret": "CRM_TOKEN"}` and `{"$var": "CRM_URL"}` in a block's
settings. A deployment's runs use its environment's values; publishing checks that the environment has every
secret and variable the workflow uses ([A value per environment](workspace.md#a-value-per-environment),
[Variables](workspace.md#variables)). Variables are shown to everyone in the project, so keys and passwords are
always secrets. In a [manifest](projects-as-code.md), variables travel with their values and secrets by name only.
