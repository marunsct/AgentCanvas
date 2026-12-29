# Steps that act: Send email, Post message, Add row and HTTP request

Most steps think: they read the run's data and write to it. Some steps **act**: they do something outside the run
as part of the flow.

- **Send email** (`action.email`) sends an e-mail, for example a reply to a customer or a summary to a team.
- **Post message** (`action.message`) posts to a Slack channel, a Microsoft Teams channel or any webhook, for example
  a new ticket's summary for the support team.
- **Add row** (`action.add_row`) adds a row to a table, for example each lead a form brought in. The table is kept in
  the project ([Tables](#tables)), or the row goes to a webhook that adds it to a spreadsheet.
- **HTTP request** (`action.http`) calls a web service (an HTTP API), for example to create a ticket, update a record
  in a CRM or post to a system that has an API.

All four are in the palette under **Actions** (in Simple mode too), and they work on every framework a workflow can run
on: LangGraph, the OpenAI Agents SDK, CrewAI, Google ADK, Pydantic AI, Agno, the Microsoft Agent Framework, Strands,
LlamaIndex and Mastra. Everything on this page holds on each of them. (Only the Echo demo engine sends nothing and
lists them as not supported.) A **Do something in an app** step (a business app such as Slack, GitHub or
Airtable: [Business apps on the canvas](agents-and-connectors.md#business-apps-on-the-canvas)) that changes something
follows the same rules below: dry runs and saved tests preview it, a retried run does not repeat it, it counts
towards the run's limit and it is in the audit log. One that only reads (for example *List issues*) runs as before. App steps run on
LangGraph only.

These are steps of the flow, not tools an AI agent may decide to call. If you want an agent to choose when to call a
web service, give it the **Web API** tool instead ([Block reference](widgets.md)).

## What only previews, and what sends

A step that acts only says what it **would** do in:

- test cases and experiments ([Evaluation Studio](evaluation.md)),
- runs the Copilot makes to try a workflow,
- **dry runs** (the **Dry run** box in the Run tab),
- the key-less demo server.

The step writes what it would have sent to its output field, with `"status": "preview"` and a sentence such as
*Would send an e-mail to ada@example.com: "About your order"*, and the timeline shows it the same way. Nothing leaves
the server, so you can try a flow that e-mails customers or posts to Slack safely. **Every other run is live and
sends:** runs from the editor's **Run** button (unless **Dry run** is ticked), the API, schedules, webhooks and the chat page.
The Run tab says so and names the steps that act, next to its **Dry run** box.

## Sent once, even when a run is retried

A run that stops part-way (a model that failed, a server restart, a step that was retried) and is continued later
does not send the same e-mail, message, row or request twice. Each send is recorded before it goes out, under the
conversation, the step and the point in the run it was made from:

- If the send **may have reached** the other side (the mail server took the message, or the web service never
  answered after the request was sent, or failed with a 5xx error), running the step again does not send it again. Its output then says
  `"status": "duplicate"` and *Not sent again*.
- If the send **certainly did not leave** (the server could not be reached, or it refused the request outright: with
  401, 403, 404, 422 or 429, or with an error inside its answer, as Slack and Linear do), the record is removed, so
  continuing the run tries again.

A step's **Retries (max attempts)** follow the same rule. A **Do something in an app** step is tried again when the app
could not be reached, was limiting requests, or, for an action that only reads, failed or did not answer. An action that
changes something and may have been done is not tried again: the run stops there and says so.

A new run, even with the same input, is a new send.

## Limits and the kill switch

- A run makes at most **50 actions** (`AGENTCANVAS_MAX_ACTIONS_PER_RUN`; an organisation may set a lower number under
  **Settings › Organisation › General**). A loop that would e-mail every row of a large list stops at the limit
  with an error instead of sending thousands.
- **Stop all runs** (Settings › Organisation › General) stops a run's actions too: a step that acts after the stop was
  asked for sends nothing.
- Each live action is written to the audit log (`flow_action`: what was sent, to whom, whether it went out) and,
  when audit forwarding is set up, forwarded as a security event. Previews are not.

## Send email

| Setting | What it means |
|---|---|
| **Send from** | A connection: the mail server to send through. Leave it empty to use the server's own mail server (`AGENTCANVAS_SMTP_HOST`), if it has one. |
| **To**, **Cc**, **Bcc** | Addresses, separated by commas. Each may come from a data field, e.g. `{{ state.customer_email }}`. At most 50 in all. |
| **Subject**, **Message** | Text, with data fields where you want them. |
| **Replies go to**, **Sender name** | Optional. |
| **In reply to (message id)** | The Message-ID of an e-mail this answers: the reply then shows in the same conversation in the recipient's mail program, and the subject starts with *Re:*. |
| **Attach the files in** | File fields of the run (for example a report a step wrote). At most 10 MB in all. |
| **Save the result in** | The data field the result goes to: `status` (sent, preview, duplicate or failed), `message_id` and the number of recipients. |
| **If it fails** | `stop` (the default) ends the run with the error; `continue` writes the error to the result field (`ok: false`) and the flow goes on. |

An organisation's admin can keep e-mail to some domains only under **Settings › Organisation › General**
(**Send email only to**); the server's operator sets the widest list with `AGENTCANVAS_ACTION_EMAIL_DOMAINS`. An
address outside the list stops the step before anything is sent.

## Post message

| Setting | What it means |
|---|---|
| **Post to** | A connection: a Slack incoming webhook, a Slack bot, a Teams workflow webhook or any webhook ([Connections](#connections)). |
| **Slack channel** | For a Slack bot only: the channel to post in, e.g. `#support`, or its ID (`C0…`). Empty: the connection's channel. A webhook posts where it was made for. |
| **Title** | Optional: a bold first line, e.g. *New ticket from {{ state.customer }}*. |
| **Message** | The text, with data fields where you want them. Slack shows `*bold*` and `_italic_`; Teams shows Markdown. |
| **Details** | Optional rows of a name and a value (text or a data field), shown as short facts under the text, e.g. *Priority: high*. |
| **Button link**, **Button text** | Optional: a button under the message that opens an address, e.g. the ticket. |
| **Reply in thread (Slack bot)** | Optional: the `ts` of an earlier message (a Post message step's result has it), to answer in its thread. |
| **Save the result in** | `status` (sent, preview, duplicate or failed); for a Slack bot also `channel` and `ts`. |
| **If it fails** | `stop` or `continue`, as for Send email. |

Slack gets the message as blocks (a header, the text, the details as fields, the button); Teams gets an Adaptive
Card; any other webhook gets JSON: `{"title", "text", "fields", "link", "step", "run_id"}`. Text that comes from the
run's data cannot mention `@channel` or `@here` or hide a link in Slack: its `<`, `>` and `&` are shown as typed. A
mention you write yourself in the step's text (`<!here>`, `<@U012AB3CD>`) still works.

When a Slack bot cannot post, the step says why in plain words: the bot is not in the channel (invite it with
`/invite @your-bot`), the channel does not exist, the token was revoked, or the app lacks the `chat:write`
permission.

## Add row

| Setting | What it means |
|---|---|
| **Table** | A table of this project. Pick one, or type a new name: the first row a live run adds makes it. |
| **Or send the row to** | Instead of a table here: a webhook connection, for example a Zapier, Make or Power Automate address that adds the row to Google Sheets, Excel or Airtable. It gets the row as one JSON object, `{"Name": "Ada", "Email": "ada@example.com"}`. |
| **Columns** | One row per column: its name and its value, text or a data field. A column the table does not have yet is added at its end. At most 50 columns. |
| **Save the result in** | `status`, and for a table `table` and `row_id`. |
| **If it fails** | `stop` or `continue`, as for Send email. |

A step names a table or a connection, not both (the check **E132**). A business app's own *Add a row* action (for
example Airtable's) is a **Do something in an app** step, with the same preview and send-once rules.

## Tables

### Read rows

**Read rows** (`action.read_rows`) is the way back: it gives the newest rows of one of the project's tables to the steps
after it, for example yesterday's numbers for a report. Pick the table and how many rows (50 unless you say otherwise, at
most 500); they come oldest first, each with when it was added. It changes nothing, so a dry run reads the table too,
and it does not count as an action. A table that does not exist stops the run and says so.

**Tables** (in the top bar) lists the project's tables: what Add row steps wrote, newest rows first, with when each
row was added and by which run. **Download CSV** gives the whole table for Excel or Google Sheets; a cell that a
spreadsheet would run as a formula (one starting with `=`, `+`, `-` or `@`) is written with a `'` before it, so a
value from a run cannot become a formula on your computer.

Everyone in the project sees the tables. Builders and admins make a table (a name and its columns), rename it,
empty it and delete it, and remove single rows (each asks first: none can be undone). Renaming a table makes steps that name its old name start a new
one. A table keeps at most 100,000 rows (a cell keeps up to 10,000 characters); past that, Add row fails until the
table is emptied, so download it first. Tables go with the project, and with the organisation's export.

## HTTP request

| Setting | What it means |
|---|---|
| **Method** | POST creates something, PUT or PATCH changes it, GET reads, DELETE removes. |
| **Address (URL)** | The web service's address. It may use a data field: `https://api.example.com/orders/{{ state.order_id }}`. |
| **Sign in with** | A connection that holds the service's key or password. Leave it empty for a service that needs no sign-in. |
| **Fields to send** | One row per field: its name and its value, either text (which may name data fields) or a whole data field picked from the list. A whole field is sent as it is, so a list stays a list and a number stays a number. Sent as JSON unless you choose **form** or **text**. |
| **Address parameters**, **Headers** | Rows like the fields; parameters are added to the address as `?name=value`. Put keys in a connection, not in a header. |
| **Allowed domains** | The hosts the step may call. Empty means the host written in the address. When the host itself comes from the run's data, you must list them (the check **E130**). |
| **Save the answer in** | The data field the answer goes to: `status_code` and `body` (parsed when the service answers JSON). |
| **May reach the company network** | Lets a self-hosted server call private addresses (an intranet service). Never on a hosted server. |
| **Give up after (seconds)** | 20 by default, at most 120. |
| **If it fails** | `stop` or `continue`, as for Send email. An answer of 400 or more counts as a failure. |

Like the Web API tool, the step refuses private and internal addresses (`localhost`, `10.x`, cloud metadata) unless
**May reach the company network** is on, and cloud metadata always; it does not follow redirects and keeps the
first 20,000 characters of an answer ([Security](security.md#steps-that-act)).

## Connections

Connections are kept per project under **Settings › Project › Mailboxes and webhooks**. Builders and admins add, test, change and
delete them; everyone in the project can see which exist. The form says where to find what each kind needs.

- **E-mail (SMTP server):** the mail server's host and port, encryption (STARTTLS on port 587 or TLS on 465), the
  user name and password, and the address to send as.
- **Mailbox (IMAP, for e-mail triggers):** the mail server (for Gmail `imap.gmail.com` with an app password; for
  Outlook / Microsoft 365 `outlook.office365.com`, if your admin allows IMAP), encryption (TLS on port 993 or
  STARTTLS on 143; never without), the user name and password, and the mailbox's address (shown on the triggers
  that read it). It is not offered to steps: [e-mail triggers](publish.md#triggers) read it, leaving mail unread.
  **Test** signs in and opens the inbox.
- **Web API sign-in:** a bearer token, an API key in a header you name, or a user name and password, and **only for
  these hosts**: the key is sent to those hosts (and their subdomains) only, never to another address a step names.
  Adding a host later asks for the key again. An optional test address is called by **Test**.
- **Slack (incoming webhook):** the webhook's address (`https://hooks.slack.com/services/…`), made in your Slack
  app under **Incoming Webhooks** for one channel. The channel you type is only shown in the list.
- **Slack (bot token):** a Slack app's bot token (`xoxb-…`, under **OAuth & Permissions**, with the `chat:write`
  permission) and the channel to post in when a step names none. Invite the bot to each channel it posts in.
- **Microsoft Teams (workflow webhook):** the address of a Teams workflow, made in the channel with
  **Workflows › Post to a channel when a webhook request is received** (`https://….logic.azure.com/…` or
  `https://….api.powerplatform.com/…`).
- **Webhook:** any https address that takes JSON by POST (Zapier, Make, Power Automate, your own service), with an
  optional token sent as `Authorization: Bearer …`. **May reach the company network** allows a private address on a
  self-hosted server.

A webhook's address works like a password (whoever has it can post), so it is kept as a secret: the list shows only
its host.

Keys, passwords and webhook addresses are stored encrypted with your organisation's key and are never shown again; to
change one, type the new one. **Test** never sends anything: it signs in to the mail server, calls the test address,
asks Slack who a bot token belongs to, sends a Slack webhook an empty message (which Slack refuses without posting
when the address is right), or checks that a Teams or other webhook's address can be reached. The list shows how the
last test went.

A step names its connection by name. A step that names a connection the project does not have yet shows the warning
**W132**: dry runs and saved tests still preview it (and say the connection is missing), a live run would fail, and publishing is
refused (**E131**) until you add a connection with that name. Templates use this: one that posts to Slack names the
connection it needs, and its card says so. A connection of the wrong kind (an e-mail connection on a Post message
step) is always **E131**.

A connection is for **every environment**, or for **one environment only** (**Environment** in the form, chosen when
you add it). A deployment's runs use their environment's own connection of a name where there is one, and the one for
every environment otherwise: add *Alerts* for every environment pointing at a test channel, and *Alerts* only for
prod pointing at the real one, and the same Post message step posts to the right place in each. The draft uses the
connections for every environment. Publishing checks the connections of the environment it goes to.

## Check before you send AI-written text

When a step that acts sends a field an AI step wrote, with no **Ask for approval** step between them, the workflow
shows the warning **W130**. Whatever the AI writes then goes out unread. Add an approval step that shows the text
(for example **Show: reply**) so a person reads, edits or rejects it before it is sent; or keep the warning if
sending without a check is what you want. An **Add row** step that keeps its row in a table of this project is
left out: the row stays in the project, where you can read it on the **Tables** page.

## Exported apps

An exported app sends with its own settings, read from the environment. The export's `.env.example` lists the ones
your workflow needs, with an example of each, and `make doctor` says which are missing:

- a connection named *Support mailbox* is read from `AGENTCANVAS_CONNECTION_SUPPORT_MAILBOX`, a JSON object such as
  `{"kind": "smtp", "config": {"host": "smtp.example.com", "port": 587, "username": "support", "from":
  "support@example.com"}, "secret": {"password": "…"}}`;
- a Slack, Teams or webhook connection the same way, e.g. `AGENTCANVAS_CONNECTION_SUPPORT_CHANNEL` set to
  `{"kind": "slack_webhook", "secret": {"url": "https://hooks.slack.com/services/…"}}`;
- an Add row step keeps its table as a CSV file in `AGENTCANVAS_TABLES_DIR` (`data/tables` in
  `.env.example`), one file a table;
- a Send email step without a connection uses `AGENTCANVAS_SMTP_HOST`, `AGENTCANVAS_SMTP_PORT`,
  `AGENTCANVAS_SMTP_SECURITY`, `AGENTCANVAS_SMTP_USERNAME`, `AGENTCANVAS_SMTP_PASSWORD` and `AGENTCANVAS_SMTP_FROM`;
- `AGENTCANVAS_MAX_ACTIONS_PER_RUN` and `AGENTCANVAS_ACTION_EMAIL_DOMAINS` set the same limits.

The project's tests, and a service started with `DEMO_MODE=true`, only show what they would send. `make smoke` is a
real run: it sends.

What is different from running here (the export's `GAPS.md` says it too):

- **Read rows** has no project table to read: it reads the CSV file of that name in the same folder. Download the table
  and put it there, or let the app's own Add row steps write it.
- **Add row** has no project table to write to. It writes a CSV file on the machine the app runs on, because that
  needs no other service and opens in any spreadsheet. Keep the folder on a disk that outlives the container, and run
  one copy of the app or give each copy the same folder. To write to a real spreadsheet or database, send the row to a
  webhook connection.
- **Sent once** holds for a paused run that is continued, and tried again when that failed. A LangGraph app keeps what
  it sent with the process; an app of another framework keeps it where its paused runs are: in Postgres
  (`DATABASE_URL`, shared by every copy) or as files in `RUNS_DIR`.
- There is no audit log, no organisation safety rules and no **Stop all runs**: each send is a line in the app's log.
- A **Mastra** project runs these steps in its small Python helper, so it needs Python 3.12 or later next to
  Node.js (its Dockerfile installs it).
