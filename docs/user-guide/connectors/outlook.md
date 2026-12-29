# Outlook mail

Send, search and read e-mail in a Microsoft 365 (Exchange Online) mailbox, reply, mark messages read, and
start a workflow when an e-mail arrives. Each person connects their own mailbox (or an admin connects a shared
one as the service account). It uses Microsoft Graph; on-premises Exchange is not covered.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Microsoft 365 account the connection signs in as. |
| **List e-mails** (`list_emails`) | no | The newest e-mails in a folder (the inbox by default), optionally only unread ones. |
| **Search e-mail** (`search_emails`) | no | E-mails matching words, as Outlook's search box takes them (e.g. invoice from:ana@example.com). |
| **Read an e-mail** (`read_email`) | no | One e-mail with its text and recipients. |
| **Send an e-mail** (`send_email`) | yes | Send an e-mail from the mailbox (it is kept in Sent Items). The body is plain text unless html is true. |
| **Reply to an e-mail** (`reply`) | yes | Reply to the sender of an e-mail, in its conversation (the text comes above the quoted e-mail). |
| **Mark an e-mail read** (`mark_as_read`) | yes | Mark an e-mail as read, e.g. once a workflow has handled it. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New e-mail in a folder** (`new_email`) | An e-mail arrives in a folder of the mailbox (the inbox by default). One a workflow sends to this mailbox itself counts too. |

Scopes it asks for when someone connects:

- `offline_access`
- `User.Read`
- `Mail.Read`: List e-mails, Search e-mail, Read an e-mail, New e-mail in a folder
- `Mail.Send`: Send an e-mail, Reply to an e-mail
- `Mail.ReadWrite`: Mark an e-mail read

## Set up the app in Microsoft Entra (an admin, once)

1. In the [Microsoft Entra admin centre](https://entra.microsoft.com/), open **App registrations › New
   registration**. Name it (e.g. *AgentCanvas*), choose **Accounts in this organizational directory only**, and add
   a **Web** redirect URI: `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
2. Under **API permissions › Add a permission › Microsoft Graph › Delegated permissions**, add the permissions
   listed above (`offline_access` and `User.Read` too), then **Grant admin consent** for your organisation.
3. Under **Certificates & secrets**, create a **client secret** and copy its *value* (it is shown once). Note when it
   expires: connections stop working then, until you enter a new one.
4. In **Settings › Connectors › Outlook mail**, enter the app's **Application (client) ID** and the secret, set
   **Tenant** to your tenant's id or domain (e.g. `contoso.onmicrosoft.com`; **Overview** shows both), switch it on
   and save.

One app registration can serve Outlook mail, Excel, Microsoft Teams and SharePoint and OneDrive: add the permissions
of each connector you use to it, and enter the same client ID, secret and tenant for each.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- **Send an e-mail** sends plain text, or HTML when `html` is true, to up to 50 addresses each in To, Cc and
  Bcc; it is kept in Sent Items. **Reply to an e-mail** answers the sender in the same conversation.
- **Search e-mail** takes what you would type in Outlook's search box (`invoice from:ana@example.com`); double
  quotes in it are dropped. **List e-mails** gives the newest 25 of a folder (`inbox`, `sentitems`, `archive` or a
  folder's id), optionally only unread ones.
- **New e-mail in a folder** checks for e-mails received since the newest one it saw. E-mails moved in from
  another folder keep the time they were received, so an old one moved in does not fire.
- Microsoft renews the connection's token as needed; a refresh token unused for 90 days expires and the
  connection asks to connect again.
