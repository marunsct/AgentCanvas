# Apps for your colleagues

An **app** is a published workflow that the people of your organisation open from **Apps** and run, without being
able to change it. It is a form they fill in (or a chat), and the result they get. Colleagues who should only use
apps get the **user** role: they see Apps and [what waits for them by name](#waiting-for-me), and nothing else (no
workflows, runs or settings). Everyone else finds
Apps in the top bar too.

## Make an app

1. Publish the workflow ([Publish and integrate](publish.md)).
2. Open **Publish › Share & embed** and, under the deployment, **An app for your colleagues**.
3. Tick **Show it as an app**. Its address appears (`/apps/<deployment>`): send it to people, or let them find it
   in Apps.
4. Give it a **Name**, a sentence on **What it does**, a **Category** (Apps groups by it) and an **Icon**.
5. Choose what it is:
    - **a form**: people fill in the workflow's input fields and press the button (call it what you like, for
      example *Draft the reply*). Each press is a run of its own.
    - **a chat**: people write messages, and the conversation goes on. Only for a workflow with a text input.
6. Choose **Who finds it**:

    | Who finds it | Means |
    |---|---|
    | Everyone in the organisation | every member sees it in Apps, whatever project it is in |
    | The members of this project | those who see the project: everyone, unless [projects are private](accounts.md#projects-and-their-members); then the project's members |
    | Only people I send the link to | not listed in Apps; anyone in the organisation who has the address can open it |

7. Choose what **The result shows**: tick the output fields people should see, give each a label, and say how it
   shows (*Pick by the value*, text, formatted text, a table, a file to download, or data as JSON). Ticking none
   shows every output field. Press **Save**.

The **Preview** under the settings shows the form as people will see it. Its fields are the workflow's input
fields: the ones a sample input fills in, the ones only read, and the ones a step reads that no step writes come
first, the others are behind **More fields**. A file input becomes an **Attach a file** box.

Switching the app off, or taking the deployment down, removes it from Apps at once. Publishing again does not bring
it back: switch it on again.

## Use an app

**Apps** lists the apps shared with you, by category, with a search when there are many. Open one, fill in the form
and press its button. You see how far it has got, then the result: each field the app shows, with **Copy** (a table
copies as rows you can paste into a spreadsheet) and **Download** for files. Results are made by AI: check them
before you rely on them.

If the workflow asks you something (an *Ask a person* step), the question appears under the form: answer it and the
run goes on. If it needs an approval, the page says so; the approval waits in the Inbox of the people who decide
it, and the result appears under **Your runs** once it is decided. A *Wait* step finishes on its own later, likewise.

**Your runs** beside the form lists your own last 50 runs of the app, newest first: open one to see its result
again. Nobody else's runs are there, and nobody else sees yours from the app (builders see every run on the Runs
page, where its source shows as *app*).

## Waiting for me

A workflow can ask one of these colleagues to decide something, such as a manager who approves refunds. In the
step's [Who may decide](run-and-debug.md#who-may-decide) section, name them (their e-mail address) or a group they
are in. **Waiting for me** in their top bar then counts and lists it: what is asked, what it is about, and the buttons
or the question to answer. The run goes on as soon as they decide.

They see only what names them and what they may decide now. A step that names only a role, or nobody, is not listed:
that is the reviewers' to decide. The rules of the Inbox hold too (*Not the person who started the run*, and approving
your own runs when the organisation does not allow it), and the audit log records the decision (`decide_mine`).
[Approval notices](settings.md#approval-notifications) by e-mail reach them as they reach reviewers, and the link in one opens
this page. The **viewer** role reads and does not decide, so naming a viewer is not enough.

## Run an app for many rows

A form app's page has **Run for many rows**: upload an Excel file (`.xlsx`) or a CSV file (UTF-8 or
Windows encoding, separated by commas, semicolons or tabs). Its first row names the columns and every row after it is one
run. A column named like one of the form's fields fills it; choose a column for any other field, or
leave it empty. Every row is checked before any starts: a missing required value or a number that is not one names
the row, and nothing runs until the file is right. At most 1000 rows a file (`batch_max_rows`), and at most five
bulk runs of yours running at once.

From an Excel file the first sheet that is not hidden is read; when there are more, choose another under **Sheet**.
Dates become `2026-03-31`, a date with a time `2026-03-31T09:30:00`, and numbers `1234.5`, however the cells are
formatted. A formula counts as its result. A cell that holds an error (`#DIV/0!`), or a formula whose result the file
does not hold, is named and nothing runs: open the file in Excel, correct it and save. Macros and links to other
workbooks are ignored. Old `.xls` files and files with a password are refused: save them as `.xlsx`, without one.

The rows run a few at a time (`batch_concurrency`, 4 by default), the next as soon as one ends, each exactly as if you had filled in the form
yourself: everything under [What applies to app runs](#what-applies-to-app-runs) holds for every row. When a row
reaches a limit (your runs per day, the deployment's rate limit) or a run hold, the bulk run waits and says why, and
goes on by itself; a row a policy refuses is marked *not started* and the others go on. A row that needs an approval
waits in the approvers' Inbox while the others carry on; if you may decide too, the bulk run links to its waiting
rows there, where [several can be approved at once](run-and-debug.md#several-at-once).

The bulk run shows how many rows are done, running, waiting or failed, and each row's result (open one to see it in
full). **Download results** gives a file of the kind you uploaded (or **as Excel**, **as CSV**) with a row for each
row of yours: its status, the result's fields and the error of a row that failed (a value starting with `=`, `+`, `-`
or `@` is written as text, so a spreadsheet does not run it). Rows decided later show their result in a later download. **Stop** starts no more rows and stops the
ones running; a row waiting for an approval stays in the Inbox. Builders see every bulk run of the project's apps on
the **Live** page, where they can stop one or download its results too. Ended bulk runs are deleted with the
organisation's conversation retention.

**Retry failed rows.** Once a bulk run has ended, **Retry … failed rows** runs them again in the same bulk run, with the
app as it is now, so correct the cause first; the other rows keep their results and the results file has every row
once. A row that never started (a policy refused it, say) did nothing before, so it is simply repeated. A row that failed
on the way may have sent a message or written a record before the error, and would do so again: the page says how many
those are and asks first, and you can repeat only the ones that never started.

## Share a run's summary

Under a result, **Share a summary** makes a link to a page with what the run was given, its result, the steps it
took in plain words and its approvals: something to send a colleague, or to print (the page prints without its
buttons). An app's summary link is for signed-in members of your organisation and works for 30 days. Builders make
links for any run of the project with `POST /v1/runs/{run_id}/summary-links`: `{"audience": "org" | "anyone",
"hidden": ["field", …], "show_steps": true, "expires_in_days": 30}`. A link for anyone (no account needed) needs
the *Manage deployments* permission. Fields the link hides, and every field the workflow keeps out of traces, are
left out; secret values are masked; who decided an approval is shown only to the organisation's members. The link is
shown once (only its hash is kept), and revoking it (`DELETE …/summary-links/{link_id}`) or its end date makes it
stop working. Making and revoking a link are security events in the audit log.

An admin can switch links for anyone off (**Settings › Organisation › General**, **Limits and policies**, *Run summary links for
anyone*; the operator for every organisation with `AGENTCANVAS_PUBLIC_RUN_SUMMARIES=false`). None can be made then, and
those made before stop opening until it is switched on again. Links for the organisation keep working. The page of a
link for anyone also follows the organisation's [allowed networks](accounts.md#allowed-networks), and each visitor's
address may open it 30 times a minute (`AGENTCANVAS_RATE_LIMIT_PER_SHARE_CLIENT`).

## What applies to app runs

An app run is an ordinary run of the deployment, started by you:

- the organisation's [policies](accounts.md#policies-when-a-run-starts), run holds and
  [guards](accounts.md#organisation-guards) apply, as they do to every run;
- the deployment's rate limits count it, and its [limits for each end user](publish.md#limits-for-each-end-user)
  count you as one end user (`app:<deployment>:<your user id>`);
- the workflow's per-user memory and *user* context field are yours;
- files you attach can be used only by your own runs of that app;
- the audit log records who ran which app (`app_run_stream`), and who switched an app on or changed who finds it
  (`put_app`, a security event).

## A form on a share link

When a deployment's app is a form, its [share link](publish.md#share-as-an-app-or-a-chat-widget) shows the same form
and result instead of a chat, to anyone with the link and no account. A question the run asks is answered on the
page; approvals wait for you, as on a chat link. Files in the result show their name only: visitors cannot download
them.

## For developers

The API for apps is under `/v1/apps` (it needs only the *Use apps* permission, which every role has):
`GET /v1/apps`, `GET /v1/apps/{app_id}`, `POST /v1/apps/{app_id}/runs/stream` (`{"input": {…}}` for a form,
`{"message": "…", "thread_id": …}` for a chat), `POST /v1/apps/{app_id}/threads/{thread_id}/resume`,
`POST /v1/apps/{app_id}/files`, `GET /v1/apps/{app_id}/runs` and `GET /v1/apps/{app_id}/runs/{run_id}` (and
`…/files/{file_id}` for a file its result shows). Builders set an app with `GET`/`PUT /v1/deployments/{dep_id}/app`.
An app's id is its deployment's id.

What waits for the caller by name: `GET /v1/waiting` and `POST /v1/waiting/{waiting_id}/decision` (`{"value": …}` as
for the Inbox). An item that is not the caller's is a 404. They need a sign-in: an
API token lists nothing here, and one that may decide uses the Inbox's routes.

Bulk runs: `POST /v1/apps/{app_id}/batches/preview` (multipart `file`, and `sheet` for an Excel file) shows the columns and the suggested mapping;
`POST /v1/apps/{app_id}/batches` (multipart `file`, `mapping` as JSON `{"field": "column"}`, optional `concurrency` and `sheet`;
send `Idempotency-Key` to retry safely) starts one; `GET /v1/apps/{app_id}/batches`, `…/batches/{batch_id}`,
`…/batches/{batch_id}/rows`, `…/batches/{batch_id}/results` (CSV, or Excel with `?format=xlsx`), `POST …/batches/{batch_id}/retry` (`{"repeat_started": true}` also repeats the
rows that failed on the way) and `POST …/batches/{batch_id}/cancel` follow and
stop it. Builders: `GET /v1/projects/{project_id}/batches`, `GET /v1/batches/{batch_id}`,
`POST /v1/batches/{batch_id}/cancel` and `GET /v1/batches/{batch_id}/results`. Lists are read with `limit` and
`cursor`. Summary links: `POST`/`GET /v1/apps/{app_id}/runs/{run_id}/summary-links` and
`DELETE …/summary-links/{link_id}`; the page reads `GET /v1/run-summaries/{token}` (401 for an organisation's link)
or, signed in, `GET /v1/me/run-summaries/{token}`.
