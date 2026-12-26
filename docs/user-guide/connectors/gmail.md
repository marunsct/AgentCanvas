# Gmail

Send, answer, draft, search, read and label e-mail in a Gmail or Google Workspace mailbox, and start a workflow when an
e-mail arrives. Each person connects their own mailbox (or an admin connects a shared one as the service account).

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The mailbox the connection signs in to. |
| **Send an e-mail** (`send_email`) | yes | Send a plain-text e-mail (with an optional HTML version) from the connected mailbox. To reply in a conversation, give its thread_id and the Message-ID of the message answered as in_reply_to. |
| **Search e-mail** (`search_emails`) | no | Messages matching a Gmail search, newest first, as ids (read each with Read an e-mail). The query is what you would type in Gmail's search box, e.g. from:ana@example.com is:unread newer_than:7d. |
| **Read an e-mail** (`read_email`) | no | One message: who sent it, to whom, its subject, date, text (HTML turned into text when there is no plain version) and its attachments' names. |
| **Reply to an e-mail** (`reply`) | yes | Answer an e-mail by its id: the reply goes to whoever sent it, in the same conversation, with its subject. The e-mail is read first. |
| **Write a draft** (`create_draft`) | yes | Put an e-mail in the mailbox's drafts without sending it, for a person to check and send in Gmail. To draft an answer in a conversation, give its thread_id and the Message-ID of the message answered as in_reply_to. |
| **Read a conversation** (`read_thread`) | no | Every message of a conversation, oldest first: who sent each one, its subject, date, text and attachments' names (long texts are cut). |
| **Add a label** (`add_label`) | yes | Put a label on an e-mail (STARRED and IMPORTANT are labels too). |
| **Remove a label** (`remove_label`) | yes | Take a label off an e-mail. Taking INBOX off archives it. |
| **Mark as read** (`mark_as_read`) | yes | Mark an e-mail as read. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New e-mail** (`new_email`) | A message arrives with a label (the inbox by default). It gives the message's id: read it with Read an e-mail. One a workflow sends to this mailbox itself counts too. |

Scopes it asks for when someone connects:

- `https://www.googleapis.com/auth/gmail.send`: Send an e-mail, Reply to an e-mail
- `https://www.googleapis.com/auth/gmail.readonly`: Search e-mail, Read an e-mail, Reply to an e-mail, Read a conversation, New e-mail
- `https://www.googleapis.com/auth/gmail.modify`: Write a draft, Add a label, Remove a label, Mark as read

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

`gmail.readonly` and `gmail.modify` are **restricted** scopes. An **Internal** app needs nothing more. An **External** app stays in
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
- **Reply to an e-mail** needs only the e-mail's id and the text: it reads the e-mail first, answers whoever sent it
  (or the address they asked for answers at) with its subject, and keeps the conversation together. It answers one
  side only: to write to everyone, use **Send an e-mail** with the `thread_id`.
- **Write a draft** never sends: the draft waits in Gmail for a person. Drafts, labels and **Mark as read** need the
  `gmail.modify` scope. If Gmail was set up before these actions came, add the scope in step 3, then connect again
  (yourself, or the service account); until then they answer *insufficient authentication scopes* and everything else
  goes on working.
- **Search e-mail** takes what you would type in Gmail's search box (`from:billing@example.com is:unread`) and
  returns message ids; **Read an e-mail** gives one message's sender, recipients, subject, date and text (an
  HTML-only message is turned into text; very long text is cut at 100,000 characters) and its attachments' names.
- **New e-mail** follows the mailbox's history: its first check only notes where the mailbox is, and each later
  check gives the messages added with the label since (the inbox unless you name another label id). It gives each
  message's id; add a **Read an e-mail** step to get its content.
- In an export, *Send an e-mail*, *Reply to an e-mail* and *Write a draft* are left out (their messages are built by
  AgentCanvas), and *Read an e-mail* and *Read a conversation* return Gmail's raw answer; all are listed in `GAPS.md`.
