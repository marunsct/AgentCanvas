# Gmail

Send, search and read e-mail from a Gmail or Google Workspace mailbox, and start a workflow when an
e-mail arrives. Each person connects their own mailbox (or an admin connects a shared one as the service account).

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The mailbox the connection signs in to. |
| **Send an e-mail** (`send_email`) | yes | Send a plain-text e-mail (with an optional HTML version) from the connected mailbox. To reply in a conversation, give its thread_id and the Message-ID of the message answered as in_reply_to. |
| **Search e-mail** (`search_emails`) | no | Messages matching a Gmail search, newest first, as ids (read each with Read an e-mail). The query is what you would type in Gmail's search box, e.g. from:ana@example.com is:unread newer_than:7d. |
| **Read an e-mail** (`read_email`) | no | One message: who sent it, to whom, its subject, date, text (HTML turned into text when there is no plain version) and its attachments' names. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New e-mail** (`new_email`) | A message arrives with a label (the inbox by default). It gives the message's id: read it with Read an e-mail. |

Scopes it asks for when someone connects:

- `https://www.googleapis.com/auth/gmail.send`: Send an e-mail
- `https://www.googleapis.com/auth/gmail.readonly`: Search e-mail, Read an e-mail, New e-mail

## Set up the app in Google (an admin, once)

1. In the [Google Cloud console](https://console.cloud.google.com/), pick or create a project for AgentCanvas.
2. Under **APIs & Services › Library**, switch on the **Gmail API**.
3. Under **Google Auth Platform** (the OAuth consent screen), set the app's name and support e-mail. Choose
   **Internal** if only people in your Google Workspace organisation will connect; otherwise **External**. Under
   **Data access**, add the scopes listed above.
4. Under **Clients**, create a client of type **Web application**. Add the authorised redirect URI
   `<AgentCanvas address>/oauth/callback`
   (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
5. Copy the client ID and client secret into **Settings › Connectors › Gmail**, switch it on and save.

Use **one** Google client for Gmail, Google Sheets and Google Drive: switch on each API in step 2, add each
connector's scopes in step 3, and enter the same client ID and secret on each connector's page. An organisation keeps
one client per sign-in server, so entering a different client on one Google connector replaces it for the others.
AgentCanvas asks Google for offline access, so a connection keeps working after the first hour; it renews its token
by itself.

`gmail.readonly` is a **restricted** scope. An **Internal** app needs nothing more. An **External** app stays in
*Testing* (only the test users you list can connect, and their connections expire after 7 days) until Google has
verified it, which for restricted scopes includes a security assessment. Send only (`gmail.send`) is a sensitive
scope, with a lighter review.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- **Send an e-mail** sends plain text, with an HTML version if you give one. AgentCanvas builds the message itself:
  addresses must be plain addresses (`ana@example.com`, not `Ana <ana@example.com>`), and the subject one line. To
  answer in a conversation, give the `thread_id` and the original's `Message-ID` (from **Read an e-mail**) as
  `in_reply_to`.
- **Search e-mail** takes what you would type in Gmail's search box (`from:billing@example.com is:unread`) and
  returns message ids; **Read an e-mail** gives one message's sender, recipients, subject, date and text (an
  HTML-only message is turned into text; very long text is cut at 100,000 characters) and its attachments' names.
- **New e-mail** follows the mailbox's history: its first check only notes where the mailbox is, and each later
  check gives the messages added with the label since (the inbox unless you name another label id). It gives each
  message's id; add a **Read an e-mail** step to get its content.
- In an export, *Send an e-mail* is left out (its message is built by AgentCanvas) and *Read an e-mail* returns
  Gmail's raw answer; both are listed in `GAPS.md`.
