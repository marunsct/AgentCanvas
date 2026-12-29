# Running and debugging

## Run a workflow

Open the **Run** tab (or click **▶ Test** in the toolbar).

Its top line lists the models the run will use and whether each answers now (**Answering**, **No key** with where to
add it, **Not reachable**): a block that follows the project's model shows the project's model. A missing key or a
stopped local server shows here, before the run, rather than as its error.

- **Form** mode: a field for each input of the workflow (its data fields with *in / out* `in` or `inout`), typed by the
  field's type (text, number, yes/no, a list with one item per line, JSON for an object) and with the field's
  description under it. Fields the steps also write are under **More fields** and sent only once filled in. A
  workflow made from a template starts with the template's sample input, so **▶ Run** works at once; fields you add
  later appear in the form. What you type is kept for the workflow while the browser tab is open: closing the Run
  tab, opening the Publish drawer or another panel loses nothing, and a new schedule or test case starts from it.
- **JSON** mode: the same input as JSON, for lists of objects or values the form does not cover; switching between
  Form and JSON keeps what you typed.
- **Chat** mode: offered for workflows that take the `messages` data field. Type a message and **Send**; each message
  continues the same conversation (thread). A template's chat starts with its sample message in the box.
- **File and image inputs**: a workflow input typed *file* or *image* ([File and image fields](canvas.md#file-and-image-fields))
  gets a box under the input: **Attach a file** or drop one on it. Images show a preview; the box refuses a file that is
  too large or the wrong kind before sending it, and the server checks what the file really is. The run input then
  holds a reference to the file, not the file. Remove it with ✕.
- **continue thread**: tick it to run on the previous thread, keeping its state, instead of starting fresh.
- **Dry run (stub risky tools)**: every tool that can write, send, execute or spend is replaced by a recorder, so
  the run has no side effects. The output shows what would have been called.

While a run streams, each card shows its status (running, *done*, waiting, *stopped*, error) and, when finished, its
tokens and time. The Run tab shows streamed output, the run's totals (tokens, latency, cost when the model has
catalog prices; a run you approved or continued counts from its start), and what it gave: each output field as text
with **Copy**, a conversation by its last answer, and all of it under **As JSON**.

After a reload, or when you come back to the workflow in the same browser tab, a run that still goes on or waits is
shown again.

**■ Stop** reads *Stopping…* until the run has ended. In chat, **New conversation** during a run reads **Stop and
start a new conversation**: the run is stopped first. If the connection to the server drops during a run, the Run
tab says so and follows the run again from where it stopped (for about two minutes); a run going on on another
server is followed by asking how it is going, and its result shows when it ends.

## Human decisions

When a run reaches an **Ask for approval** or **Ask a person** step, or an agent tool call that needs approval, it pauses
and the Run tab shows **Approve this to continue** with the value under review.

![A run waiting for approval](img/approval.png)

- **Approve** or **Reject**. What is asked is shown to be read: text as text, an object as its fields by name.
  **Edit** opens the same text or fields to change before approving (or the JSON, under **Edit as JSON**); a number stays
  a number, and what you did not touch goes on exactly as it was.
- Paused runs are durable: you can close the browser or restart the server and resume later. A decision nobody
  gives within 90 days (the operator's `AGENTCANVAS_APPROVAL_EXPIRY_DAYS`) expires: the run is cancelled with
  *the approval expired*, the item leaves the Inbox, and the conversation is then deleted with the others once the
  organisation's retention has passed. A step can escalate instead ([Who may decide](#who-may-decide)).
- The **Inbox** (top bar) lists every pending decision across all workflows you can see, so reviewers don't need
  to open the editor. Reviewers (and above) can answer. An admin can have the people who may decide told by e-mail,
  in a Slack or Teams channel or through a webhook, with a link to the item ([Approval notifications](settings.md#approval-notifications)).
- By default you may approve a run you started yourself. For a four-eyes control (payments, outbound email,
  destructive tools), an admin turns **Approving your own runs** off under **Settings › Organisation › General ›
  Limits and policies** (the operator can turn it off for every organisation with
  `AGENTCANVAS_APPROVE_OWN_RUNS=false`). Then the person who started a run cannot
  approve or answer what it asks, in the Run tab, the Inbox or through the API: another reviewer must. An answer
  continues the request of the person who asked, so the approver of one step may approve the next one too. Runs of
  a published deployment (API keys, share links) are answered by their callers as before, unless the step names who
  decides it (below).

### Several at once

When approvals of the same step wait in the Inbox, tick the ones to decide (or **Choose all like this**), then
**Approve** or **Reject** them together, at most 50 at a time. A summary lists each before anything happens. Each is
approved as it was asked, checked on its own (who may decide it, approving your own runs) and has its own entry in the
audit log. One that cannot be decided stays in the Inbox with the reason, and the others go on. In the API: `POST
/v1/workflows/{id}/inbox/decisions` with `{"interrupt_ids": […], "decision": "approve" | "reject"}`.

### Several pauses at once

Steps on parallel branches can pause together, for example two **Ask for approval** steps side by side. Each one is
its own Inbox item and is answered on its own, in either order. Each branch goes on as soon as its step is answered,
and the run finishes after the last answer. An answer always names the pause it is for (its `interrupt_id`, which is
listed in the run's `interrupts` and on the Inbox item), so it can never reach the other pause:

- The Inbox and the Run tab name the pause for you.
- `POST /v1/threads/{thread}/resume` and the deployment API's `POST /v1/deployments/{id}/threads/{thread}/resume`
  take `interrupt_id`. You may leave it out only while one pause waits. With two or more waiting, a request without
  it is refused (409) with the waiting ids in `pending`, and nothing runs.
- An MCP client's `answer` tool takes `interrupt_id` the same way. A client that shows forms is asked about one pause
  at a time.
- An A2A reply names the pause in a data part, `{"interrupt_id": "..."}`. The task's status message lists the ids.
- The share-link page sends the id of the question the visitor answers. An event handler passes it with
  `act.resume(thread_id, value, interrupt_id=event.data["interrupt_id"])`; the `interrupt.raised` event carries it.
- An answer for a pause that is no longer waiting is refused: 404 for an unknown id, 409 for one already decided
  or withdrawn (below). On LangGraph workflows the engine checks this as well (strict resume). An answer it cannot
  place fails the run with *the answer is for a question this conversation no longer asks*. Nothing is applied, and
  the item is withdrawn.

The other frameworks ask one question at a time even when steps run in parallel, so the same calls work there
unchanged.

### Withdrawn questions

On LangGraph workflows a question can stop being asked while its Inbox item still waits: the conversation's state
was edited (`POST /v1/threads/{id}/state`), it went back to an earlier point (`POST /v1/threads/{id}/fork` with
`"mode": "branch"`), or a new message started it over. No answer can reach such a question any more, so its item is
**withdrawn**:

- It leaves the pending list, its count and the approval notifications, and it no longer keeps the conversation from
  [retention](security.md#retention-and-deletion) (a conversation that waits for nothing else becomes idle). An item that has not
  expired yet does not expire later either.
- The Inbox shows the items withdrawn in the last 7 days under **Withdrawn**, each with the reason, and a
  notification's link to one says it was withdrawn. `GET /v1/inbox?status=withdrawn` lists them.
- An answer for it is refused (409, *this question was withdrawn: the conversation moved on past it…*); so is a
  resume that names no question when the conversation's last run asked only withdrawn ones, so that answer never
  reaches whatever the conversation asks next.
- A state edit withdraws at once (its answer lists them in `withdrawn`, and its audit entry names them). A replay or
  a new message withdraws when its run ends with the questions the conversation asks now. If something else moved the
  conversation on, the first answer finds out: LangGraph refuses it, and the item is withdrawn then.
- **⏵ Continue** in the Run tab (there after a state edit) runs the step again, which asks anew as a new Inbox item. A
  Wait step left behind the same way is cancelled.

### Who may decide

Each **Ask for approval** and **Ask a person** step, and each **AI Agent** and **Planning Agent** with tools that need
approval, has a **Who may decide** section in the Inspector (for agents: *Who may approve its tool calls*). Left
empty, nothing changes: anyone with the reviewer role or above decides it in the Inbox or the Run tab, and on a
published workflow so does its caller. Fill it in to send the decision to particular people:

- **Roles**: members with one of the ticked roles (reviewer, builder, admin; tick each one you mean).
- **Groups**: members of these groups, by name, as your identity provider keeps them over SCIM
  ([Accounts](accounts.md#provisioning-from-your-directory-scim)); the name is matched ignoring case.
- **People**: members by email address; the field suggests your organisation's members. A person needs the
  reviewer role or above to answer in the Inbox; one who only runs apps (the *user* role) answers under
  [Waiting for me](apps.md#waiting-for-me).
- **Whoever calls the published workflow may answer too**: by default a step that names roles, groups or people
  is decided only by them, in AgentCanvas. The deployment's key (`POST /v1/deployments/{id}/threads/{thread}/resume`),
  an MCP client's `answer`, an A2A reply, a share-link visitor and an event handler's `act.resume` are refused with
  *decided by the people its workflow names, in the AgentCanvas Inbox*, and the run keeps waiting there. Tick it to
  let the caller answer as well. This matters for AI clients: without it, an agent calling your workflow over MCP or
  A2A cannot approve its own action.
- **Not the person who started the run**: four eyes for this one step, whatever the organisation's setting. The
  caller of a published workflow started its run, so this also keeps the caller from answering (the two boxes
  together are an error, E037). Who started a run is also known when nobody signed in here did: the person who wrote
  the message in [Slack or Teams](channels.md), who sent the e-mail an e-mail trigger took, or the `user_id` the
  published API was called with, when that is the address of one of your members. A visitor of a form or a share link
  is nobody the server knows, so the rule cannot recognise a member who filled it in: name the people who decide
  instead. When a chat app does not say who wrote, nobody may decide the item: start the run again.
- **If nobody decides in time, escalate to** a role, after **Escalate after (hours)** or, left empty, when the
  approval would expire (the operator's `AGENTCANVAS_APPROVAL_EXPIRY_DAYS`, 90 days). Members with that role may then
  decide it as well, the Inbox lists it with them (*Decided by: admin role; lee@example.com*), they are notified
  ([Approval notifications](settings.md#approval-notifications)), and the audit log records `approval_escalated`.
  The run is not cancelled: the item gets a full expiry period from the escalation, and only then expires. An item
  escalates once. Without an escalation role the run is cancelled at the expiry, as before.

A step's setting is saved with the pause when the run stops there, so editing the workflow later does not change who
decides a pause that already waits. In the Inbox each item says who decides it (*Decided by: admin role; group
Finance*) and, when you cannot, why; its buttons are then off. The editor's Run tab says the same under a test run's
pause. A helper agent's tool approvals follow the setting of its
Planning Agent. Steps inside a subgraph keep their own setting. AgentCanvas checks it; code exported from the workflow
does not (I011).

The people who may decide are told by the organisation's [approval notifications](settings.md#approval-notifications).
When an admin adds **Approve and Deny** links to them, a person can decide an approval from their e-mail: the link
opens a page that asks to confirm, and the decision goes through the same checks as the Inbox and is audited as theirs
(`decide_by_link`). Such a link needs no sign-in, so it works for whoever holds the message; an admin, or the server's
operator, can make every link open the Inbox instead ([Approval notifications](settings.md#approval-notifications)).
Links posted to Slack or a webhook open the item in the Inbox instead, behind sign-in.

## Waiting runs

A run that reaches a [Wait](widgets.md#wait) step pauses until its time comes or its event arrives, then continues on
its own. Nothing runs while it waits: no server, model or connection is held, and the wait survives restarts and
redeploys. Every API server checks every few seconds for waits that are due, and each wait is continued by exactly one
of them; the run goes on with the workflow version it paused on, as the person who started it (while they are still a
member of the organisation).

- **Nobody answers a wait.** Unlike an approval, a Wait step cannot be decided in the Run tab, the Inbox or through the
  API (409): only its time or its event ends it. A new message on the conversation leaves the wait behind: it ends
  and never wakes the run that moved on.
- **Events.** Send the event to the project, `POST /v1/projects/{project}/events` with
  `{"type": "invoice.paid", "data": {"key": "INV-42", ...}}`, or from a run or an event handler (`emit`). The waits in
  that project for that type, with that key (or with none), continue with the event; the response lists the runs it
  continued under `woke`. Events of another project never reach them. A wait whose conversation is running something
  else at that moment keeps waiting for its time limit.
- **Test runs do not wait.** Saved test cases, experiments, Copilot test runs and dry runs pass through Wait steps at
  once (an event wait counts as timed out), with `skipped: true` in what the step saves. To try the event path, pin
  the Wait step's output.
- **Stop.** The Run tab and the Inbox show the step as **Waiting** (not for a person), with what it waits for and
  until when, in your time. A builder's **■ Stop waiting** there (or `POST /v1/runs/{run_id}/cancel`, or a
  deployment's cancel) ends the wait and cancels the run, and the organisation's [kill switch](settings.md) cancels the
  waiting runs in its scope too; nothing wakes them later.
- **Callers.** Nobody is notified about a wait: there is nothing to decide. Through a
  deployment's API, MCP or A2A, a run at a Wait step comes back `interrupted` with an interrupt of kind `timer` (its
  `payload` says `due_at`, and `event` and `key` for an event wait); the caller cannot answer it and reads the result
  later. An MCP or A2A task stays *working* meanwhile, and cancelling it stops the run. A share link's visitor is told
  the conversation continues on its own.
- **Retention.** A waiting conversation is kept until its wait is due, however far away that is (at most a year); the
  approval expiry (90 days) counts from the due time, so a run the server never managed to continue is cancelled then.
- If the run cannot continue when due (the workflow draft has errors, the organisation is at a spending cap), it is
  tried again every few minutes; if its workflow or deployment is gone, the run is cancelled with the reason.
- **Exports** run the same step, but the exported service has no timer job: your scheduler resumes the conversation
  at `due_at` (`POST .../threads/{thread}/resume` with `{"value": {"timed_out": false, "event": null}}`, or the event).

## Breakpoints

Select a step and click **○ Add breakpoint** in the Inspector. A run pauses *before* that step
(*Paused at a breakpoint before …*); inspect the state, then **⏵ Continue**, which goes on to the next breakpoint.
Every breakpoint counts, also after an approval or a fork. A run paused at one can be left and continued later: open it
from **Run history**.

## Run history

The **Run history** tab of the editor's dock lists this workflow's past conversations, newest first, with their
status (one you stopped says *stopped*); click one (or Tab to its name and press Enter) to open it in the **Timeline**. A failed or stopped run shows
its error at the top of the Timeline and in the Run tab, with what it means, how to fix it and **✦ Ask the Copilot
why**; a run waiting for a decision shows its decision cards in the Run tab, and a run still going on is followed
live, with **■ Stop**. The project's conversations of every workflow are on the **Runs** page
([Settings and moving around](settings.md#your-workflows-live-and-the-runs-page)), which reads its list again every few
seconds while a conversation in it is running, and has **↻ Refresh**.

## Timeline: time travel and fork

The **Timeline** tab in the bottom dock lists every checkpoint of the run's thread, numbered by step (the most recent
200; older ones are kept but not listed). Select one to see the state at that moment, including **lineage** (which
step or input last wrote each channel); the state is loaded when you select the checkpoint
(`GET /v1/threads/{id}/checkpoints/{checkpoint_id}`). Edit the state and click
**⑂ Fork from here** to re-run from that point with the change, without touching the original run. This is the
quickest way to try "what if the classifier had said *high*?".

## Trajectory: who did what

The **Timeline** tab has a **Trajectory** view next to **Checkpoints**, and the **Runs** page has a **Trajectory**
button on each conversation. It shows the whole conversation as a tree, one branch per run: the steps that ran,
under a step the model replies and tool calls, the **helper agents** a Planning Agent handed tasks to (with their
own replies and tools), agents of other frameworks that answered, steps inside subflows, and the frames you drew
around steps. Each row shows its time, tokens and a bar placed on the run's timeline; click a row's name to show
that step on the canvas, and the arrow to open arguments, replies and results. Runs are kept with their events,
so the tree works for past runs too; runs from before this version show a note instead. On a framework that saves no
checkpoints, the **Timeline** and **Explain** tabs show this tree.

## Find conversations by meaning

The search box at the top of the **Runs** page finds conversations by what was asked and answered, not by exact
words: *customers asking for a refund* finds a chat that says "I want my money back" when the project's embedding
model understands that. Results are the best run of each conversation, with a snippet; click one to open it in the
Timeline. Narrow it with the workflow filter below.

- Each run is indexed in the background when it finishes, with the project's **embedding** model (Settings >
  Models; the built-in offline embedding when none is chosen, which matches word forms, not synonyms).
- Runs from before this version, and runs indexed with a model you have since replaced, are listed as *not
  searchable yet*; **Index them** (builders) adds them, newest first.
- The index follows your data: deleting a conversation, or the organisation's retention period, removes its search
  entry, and nobody sees another organisation's runs. Secret values are masked before anything is embedded, but with
  a hosted embedding model the masked text of inputs and answers is sent to that provider, as with a knowledge base.

## Weekly digest

**Weekly digest** at the top of the **Runs** page sums up the week before (Monday to Sunday, UTC), with the change on
the week before that when that week had runs too:

- how many runs there were, how many failed and what they spent;
- how long they took: typically (the median) and at the 95th percentile;
- why runs failed, grouped: errors that differ only in numbers or quoted values count as one, with the workflows they
  happened in and a link to the newest such run;
- the runs flagged most: failing evaluator scores, thumbs-down feedback and review queue items;
- the busiest workflows, when there are several.

**This week so far** computes the same for the current week on the spot (not compared: the week is not over). The server makes each week's digest once
it is over, for projects that had runs in it; test and experiment runs are left out, and no model is asked. A digest
holds counts, workflow names and shortened errors (numbers and quoted values taken out, secret values masked), never
what a run was asked or answered. An admin can also have every project's digest sent to the organisation's
notification channels (e-mail, Slack, a webhook): see [Approval notifications](settings.md#approval-notifications).

## Ask about runs

The **Ask** box above the search takes a question in plain words, such as *failed runs about refunds last week over
$0.10* or *which workflow cost the most yesterday?*, and the [Copilot](copilot.md) answers it in a few sentences with
the runs it found listed underneath (click one to open it in the Timeline). It turns the question into filters
(status, when the run started, cost, workflow, a label the API caller set, and a topic ranked like the search above)
and shows them under the answer, so you can tell what it looked for; the runs themselves come from the database, not
from the model. With the workflow filter set, it keeps to that workflow.

- Everyone who can see the Runs page may ask, viewers included. Nothing is saved: no conversation, no change.
- It uses the Copilot's model (the question model when one is set in the Copilot settings), and what it sends the
  model is the question and the runs' status, errors, costs and snippets. Each answer's cost is shown under it and
  counts against the [spending caps](settings.md#spending-caps); one person can ask ten questions a minute.
- Test and experiment runs are left out. When the Copilot is switched off for the project, the box says so.

## Explain

The **Explain** tab narrates the run in plain language: which step ran, what each router chose and why
(*chose route 'normal' → reply_drafter*), where it paused. Useful for sharing what happened with someone who
doesn't read JSON.

## Pins and mocks

- **📌 Pin last output:** after a run, select a step and pin its last output. Debug runs then skip that step and replay
  the pinned output: handy for iterating on a later step without re-running an expensive one. **Unpin** to undo.
- **Mock replies:** select a *AI model* block and enter **Mock replies for debug runs**. Debug runs use those
  replies instead of calling the model. The replies follow the conversation: the first answer of a conversation is
  reply 1, the next one reply 2, and the last reply repeats. An agent's tool loop and a chat's later turns move
  through the list, but every **Ask AI** step starts a conversation of its own, so each one gets reply 1. To script
  two Ask AI steps differently, give each its own AI model block.

Pins and mocks only affect runs started from the editor, never published deployments.

## Cost and budgets

Each step shows tokens and latency; the run panel shows totals, how many answers came from a model's cache
(*cached*) and how many a backup model gave (*by backup model*). Set a [budget](canvas.md#budgets) to stop runs
that exceed tokens, cost or time, or a day or month budget for all runs of the workflow; a cost alert shows as a
warning in the run that crossed it.

## Tracing

With `LANGSMITH_TRACING=true` and a `LANGSMITH_API_KEY` on the server, each run gets an **Open trace in LangSmith**
link. With `OTEL_EXPORTER_OTLP_ENDPOINT` set, the server also exports OpenTelemetry traces. Secret values are
masked as `***`; list fields under **Hide these fields from traces** in the Workflow panel to keep their values out of traces entirely.

## Save a run as a test

After a run, **Save as test case** in the Run tab records the input and the expected status, route and output.
Or, on the **Test cases** tab, **+ New test case from an input**: name it, fill in the same input form as the Run
tab's (or its JSON) and say whether the run must finish, stop to ask a person, or fail.
The **Test cases** tab runs all saved cases (**▶ Run tests**) against the draft or any version. **Record as test**
turns a recorded run (including a production run) into a deterministic regression test that replays the model
and tool answers instead of calling them. See [Publish and integrate](publish.md#tests-before-you-ship).
