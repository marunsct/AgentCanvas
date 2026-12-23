# Steps that act: Send email and HTTP request

Most steps think: they read the run's data and write to it. Two steps **act**: they do something outside AgentCanvas
as part of the flow.

- **Send email** (`action.email`) sends an e-mail, for example a reply to a customer or a summary to a team.
- **HTTP request** (`action.http`) calls a web service (an HTTP API), for example to create a ticket, update a record
  in a CRM or post to a system that has an API.

Both are in the palette under **Actions** (in Simple mode too). They work on the LangGraph framework; other
frameworks list them as not supported.

These are steps of the flow, not tools an AI agent may decide to call. If you want an agent to choose when to call a
web service, give it the **Web API** tool instead ([Block reference](widgets.md)).

## Test runs never send

A step that acts only says what it **would** do in:

- test cases and experiments ([Evaluation Studio](evaluation.md)),
- runs the Copilot makes to try a workflow,
- **dry runs** (the **Dry run** box in the run panel's debug mode),
- the key-less demo server.

The step writes what it would have sent to its output field, with `"status": "preview"` and a sentence such as
*Would send an e-mail to ada@example.com: "About your order"*, and the timeline shows it the same way. Nothing leaves
the server, so you can try a flow that e-mails customers safely. Runs from the editor's **Run** button, the API,
schedules, webhooks and the chat page are live: they send.

## Sent once, even when a run is retried

A run that stops part-way (a model that failed, a server restart, a step that was retried) and is continued later
does not send the same e-mail or request twice. Each send is recorded before it goes out, under the conversation, the
step and the point in the run it was made from:

- If the send **may have reached** the other side (the mail server took the message, or the web service never
  answered after the request was sent), running the step again does not send it again. Its output then says
  `"status": "duplicate"` and *Not sent again*.
- If the send **certainly did not leave** (the server could not be reached, or it refused the request outright with
  401, 403, 404, 422 or 429), the record is removed, so continuing the run tries again.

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

Connections are kept per project under **Settings › Project › Connections**. Builders and admins add, test, change and
delete them; everyone in the project can see which exist.

- **E-mail (SMTP server):** the mail server's host and port, encryption (STARTTLS on port 587 or TLS on 465), the
  user name and password, and the address to send as.
- **Web API sign-in:** a bearer token, an API key in a header you name, or a user name and password, and **only for
  these hosts**: the key is sent to those hosts (and their subdomains) only, never to another address a step names.
  Adding a host later asks for the key again. An optional test address is called by **Test**.

Keys and passwords are stored encrypted with your organisation's key and are never shown again; to change one, type
the new one. **Test** signs in to the mail server, or calls the test address, without sending anything, and the list
shows how the last test went.

A step names its connection by name. Renaming or deleting a connection makes the steps that name it fail the check
**E131** until they are changed.

## Check before you send AI-written text

When a step that acts sends a field an AI step wrote, with no **Ask for approval** step between them, the workflow
shows the warning **W130**. Whatever the AI writes then goes out unread. Add an approval step that shows the text
(for example **Show: reply**) so a person reads, edits or rejects it before it is sent; or keep the warning if
sending without a check is what you want.

## Exported apps

An exported LangGraph app sends with its own settings, read from the environment:

- a connection named *Support mailbox* is read from `AGENTCANVAS_CONNECTION_SUPPORT_MAILBOX`, a JSON object such as
  `{"kind": "smtp", "config": {"host": "smtp.example.com", "port": 587, "username": "support", "from":
  "support@example.com"}, "secret": {"password": "…"}}`;
- a Send email step without a connection uses `AGENTCANVAS_SMTP_HOST`, `AGENTCANVAS_SMTP_PORT`,
  `AGENTCANVAS_SMTP_SECURITY`, `AGENTCANVAS_SMTP_USERNAME`, `AGENTCANVAS_SMTP_PASSWORD` and `AGENTCANVAS_SMTP_FROM`;
- `AGENTCANVAS_MAX_ACTIONS_PER_RUN` and `AGENTCANVAS_ACTION_EMAIL_DOMAINS` set the same limits.

The exported app keeps its record of what it sent in memory, so a retry within one process does not send twice; it
has no audit log.
