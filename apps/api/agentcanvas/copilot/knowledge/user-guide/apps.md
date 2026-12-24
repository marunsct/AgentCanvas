# Apps for your colleagues

An **app** is a published workflow that the people of your organisation open from **Apps** and run, without being
able to change it. It is a form they fill in (or a chat), and the result they get. Colleagues who should only use
apps get the **user** role: they see Apps and nothing else (no workflows, runs or settings). Everyone else finds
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
