# Getting started

This walk-through builds and runs a small workflow in about ten minutes. It assumes AgentCanvas is running
([Run AgentCanvas on your computer](run-locally.md)). With the demo models (`make dev-fake`) every step works
without API keys; answers are canned.

## Choose your model

On first start, Home shows **Set up your model**. Click **Choose a model**, pick a provider (hosted, or a local
server such as Ollama), enter the key if it needs one, **Test connection** and **Save**. Templates then use that
model. See [Models and API keys](models.md). You can skip this when running with the demo models.

Until a model is set up, the Copilot box, a template and the guided build first say **Set up a model first**, with a
link to it. A model that is set up but cannot answer now (its key is missing, or its local server is not running)
stops them the same way, with **Your model does not answer**, the reason and the fix (**Add the key** or **Fix the
model**). **Continue anyway** (in a template's preview **Use it anyway**) goes ahead, for a server that has keys of its own; the Copilot offers it only when it
has a model to go on with (yours, or one of its own in **Settings › Copilot**), since without one it could not
answer at all. **Cancel** closes the message. The model's status is also shown on Home, beside each model block and
at the top of the Run tab.

## Set up a job in a few questions

The quickest way to something that does real work: on **Home**, under **Set up a job in a few questions** (or
**Set up a job** at `/wizards`), pick one of seven jobs and answer four to seven questions. Each question is a
choice, a picker or a short text; there is nothing to write in a template language.

| Job | What it asks | What it makes |
|---|---|---|
| **Answer a support inbox** | where the messages arrive (Gmail, Outlook or Zendesk; another mailbox; or Mailgun, SendGrid or Postmark), how to sign the replies, whether each must carry an order or case number (and an example of one), who hears when it stops working | a workflow that sorts each message and drafts a reply a person approves before it is sent, a trigger, failure alerts, a sample test |
| **Answer questions from our documents** | which knowledge base, where people ask (a website widget, Slack, Teams or an app), a sample question, who hears when it stops working | a workflow that answers from your documents and says where it found it, failure alerts, a sample test |
| **Send a report every morning** | where your numbers are (a Google Sheet, an Excel workbook or a table in this project, picked from a list; or made-up numbers to try it), the time, the time zone, where to post it (a Slack or Teams channel, or a webhook) | a schedule for Monday to Friday, a workflow that reads the newest rows, writes the report and posts it once a person approved it, failure alerts, a sample test |
| **Approve requests** | the request form's title, the rules a request must meet, who approves, what to answer from (Gmail, Outlook or a mail server) | a form, a workflow that checks each request against the rules and asks an approver, a table of every decision, a sample test |
| **Handle form and lead submissions** | a form of ours or another tool that posts them, who gets each result | a form or a secret web address, a workflow that rates each lead and suggests the next step, result e-mails, a sample test |
| **Sum up a shared folder** | the Google Drive folder, how often and when, the Slack or Teams channel | a schedule, a workflow in which an agent reads the files that changed and writes a digest a person approves before it is posted, a sample test |
| **Draft replies for support tickets** | the documents it may answer from, how to sign and sound | a trigger for each new Zendesk ticket, a workflow that adds the draft as an internal note only your agents see, a sample test |

Gmail, Outlook, Zendesk, Slack, Teams, Google Drive, Google Sheets and Excel are used through your organisation's
[business apps](connectors/index.md): nobody enters a password, and a channel or folder is picked from a list. If the
app is not switched on or connected yet, the wizard says so: an admin gets a link to set it up, everyone else sees
whom to ask. You can set the job up before that; its Go-live checklist keeps the open point in view. Before an app is connected there
is no list to pick from: paste the channel's or folder's link, or type its id.

A connection the job needs (a mailbox, a mail server, Slack) is picked from the ones in **Settings › Mailboxes and webhooks**,
or added in place with **+ Add a new one**. Who hears when it stops working starts with your own address. A job
that takes outside text (an e-mail, a question, a form) first checks it for prompt injection.

What the wizard makes speaks the language you see the wizard in (English or German): the workflow's name, its steps,
the form your customers fill in, the e-mails and posts, and the sample. Reports and summaries for your own team are
written in it too. Names of tables and fields stay English. You can change every text in the editor afterwards.

**Set it up** makes everything at once, or nothing if a part fails. Its trigger is made switched **off**: nothing
runs on its own until you go live. The next page shows what was made, the form's link or the secret address to copy
(shown once), and **Try the sample**, which runs the saved test case with your model and shows in plain words what
came of it: what a person would be asked to approve, and the e-mail, message or table row it would send. Nothing is
sent, not even when somebody approves the sample in the Inbox. **Go live: open the checklist** opens a page with the
[Go-live checklist](publish.md#the-go-live-checklist) and everything about publishing it; you need not open the canvas.

## Option A: the guided build

On **Home**, click **Start the guided build**. It opens a ready-to-run workflow (▶ Start → Ask AI → ■ Finish, with
your model plugged in) and a card with four steps: run it, add a data field and use it in the instructions, add a
**Choose a path** step, and put a human approval before Finish. Each step ticks itself off as the real canvas takes
shape. It is the fastest way to learn the editor. Your progress is kept: leave the editor and come back (or click
**Guided build** again) and it carries on at the step you reached, in the same workflow rather than a new one. Once you
have built all of it and closed the card, **Guided build** starts again with a fresh workflow.

## Option B: describe it to the Copilot

On **Home**, type what you want under **What do you want to build?** (for example *read support emails, sort them by
topic and draft a reply for me to approve*) and press **Build it with the Copilot**. A new workflow opens with the
[Copilot](copilot.md) in Build mode, already working on your description; you review each change it proposes before
it is applied. A project with fewer than three workflows shows this box, the guided build and the templates first.
When the Copilot is switched off (**Settings › Copilot**) the box is not shown.

## Option C: start from a template

On **Home**, the [template gallery](templates.md) creates a ready-to-run workflow from one of 41 templates, beginner to advanced:
customer support bots, content writers, data extraction, research, sales, HR, engineering and operations helpers.
Search it or pick a category, then click a card: a preview shows its steps in order and what it needs (the model,
tools, app connectors, knowledge, approvals, secrets). **Use this template** creates it. The ones to start with:

| Template | What it shows |
|---|---|
| **Chat assistant** | One agent chatting over the `messages` channel. The best starting point for adding tools. |
| **Classify and route** | An LLM classifies the input, a router picks a branch, each branch writes a reply. |
| **Approval workflow** | An LLM drafts, a person approves or edits, and only approved drafts are published. |

**Support triage (demo tools)** is a variant of Support triage wired to a demo `send_reply` tool from the
examples, used in the smoke test.

## Your first run

1. Click **Classify and route**, then **Use this template**. The editor opens:
    - the **palette** of widgets on the left,
    - the **canvas** in the middle,
    - the **Inspector / Copilot / Run / Test cases / Versions / Code** tabs on the right,
    - the **Problems / Timeline / Explain / Run history** dock at the bottom.
2. Click a step on the canvas. The Inspector shows its settings: prompt, output channel, model. (After a run, the Run tab
   keeps the result on screen; a line above it opens the clicked step's settings.)
3. Open the **Run** tab. It has a field for each of the workflow's inputs, filled with the template's sample input.
   Change a value if you like and click **▶ Run**.
4. Steps light up as they run and show a *done* badge with tokens and time. The Run tab streams output, then shows
   the final state.
5. Open the **Explain** tab in the bottom dock for a step-by-step narrative ("chose route 'normal' → …").
6. Open the **Code** tab to see the LangGraph Python program AgentCanvas generated from your canvas. It updates as
   you edit.

## Make a change

1. Drag an **Ask for approval** block from the palette (*People*) onto the canvas.
2. Drag from the output handle of one step to the input of the Approval, and from it onward. Connections
   are checked as you draw; if one is refused, a message says why. Tip: click a block's right-hand dot to see
   what can come next and add it already connected.
3. In the Inspector, choose which data field the reviewer sees (*What the person reviews*) and where the
   decision is written (*Save the decision in*): **+ New yes/no field** there makes the field for it.
4. Watch the **Problems** dock: it lists anything that would stop the workflow from running, and says
   *No problems — the workflow can run.* when it is ready.
5. Run again. The run pauses with **Approve this to continue**; approve or reject in the Run tab, or from the **Inbox**.

Changes save automatically (the header shows *Saved*). Undo and redo with the ↶ ↷ buttons or ⌘Z / ⇧⌘Z.

## Make it do real work

A workflow that only answers in the Run tab is a start. These make it part of how you work; Home lists them under
**After the first run**, and so do the beginner guide (❓) and the end of the guided build.

1. **Make it act.** Add a **Send email**, **Post message** (Slack, Teams or a webhook), **Add row** or **HTTP
   request** step from the palette's **Actions** ([Steps that act](actions.md)). ▶ Run sends for real; tick **Dry
   run**, or save a test case, to see only what it would send.
2. **Connect what it uses.** A mail server, a web API's sign-in, Slack or Teams go in **Settings › Mailboxes and webhooks**
   ([Connections](actions.md#connections)). Gmail, Google Sheets, Google Drive, Jira, HubSpot, Slack, GitHub, Outlook,
   Excel, Teams, SharePoint, Salesforce, ServiceNow and Zendesk are [business connectors](agents-and-connectors.md#business-connectors): an admin switches them on in **Settings › Connectors**, then each
   person connects their own account.
3. **Start it from outside.** **Publish › Triggers & schedules** adds a webhook any app can call (GitHub, Stripe,
   Shopify, a form tool…; click a field of a test delivery to map it to an input) or a schedule
   ([Triggers](publish.md#triggers)).
4. **Hear how it went.** **Publish › Results & alerts** sends each result, or only failures, to e-mail, Slack, Teams
   or a webhook ([Results and alerts](publish.md#results-and-alerts)).
5. **Keep what it collects.** The **Add row** step fills a table on the **Tables** page; download it as CSV.

After **Publish to prod**, the drawer says the version is live and offers the same next steps, plus a share link and
the **Live** page.

## Next steps

- New to AI? Read the [Beginner's guide](beginner-guide.md).
- Learn the vocabulary in [Core concepts](concepts.md).
- Add a tool to the Chat assistant: see [Widgets › Tools](widgets.md#tools).
- Save the run as a test case and freeze a version: see [Publish and integrate](publish.md).
- Check its answers before you publish: **Evaluation** in the top bar lists each workflow with its datasets,
  experiments and red team ([Evaluation Studio](evaluation.md)).
- Let the [Copilot](copilot.md) build or fix a workflow from a plain description, try a model in the
  [Playground](settings.md#the-top-bar), and follow every run on the **Runs** page
  ([Settings and moving around](settings.md#your-workflows-live-and-the-runs-page)).
