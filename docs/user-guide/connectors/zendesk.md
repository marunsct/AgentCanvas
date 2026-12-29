# Zendesk

Search, read, create and update Zendesk support tickets, add public replies or internal notes, and start a
workflow when a ticket is created. Each agent connects their own Zendesk user (or an admin connects a shared one as
the service account); Zendesk's roles decide what each can see and change.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Zendesk user the connection signs in as. |
| **Search tickets** (`search_tickets`) | no | Tickets matching Zendesk search words, e.g. status:open priority:urgent refund (most recently updated first). |
| **Read a ticket** (`get_ticket`) | no | One ticket by its number. |
| **Read a ticket's conversation** (`list_comments`) | no | A ticket's replies and internal notes, oldest first. |
| **Create a ticket** (`create_ticket`) | yes | Create a ticket; it is from the connected account unless a requester is given. |
| **Update a ticket** (`update_ticket`) | yes | Change a ticket's status, priority, type, tags, assignee or group (what is left out stays). |
| **Reply or add a note** (`add_comment`) | yes | Add a public reply the requester gets by e-mail, or an internal note (public false). |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New ticket** (`new_ticket`) | A ticket is created (by e-mail, the web form, chat or the API). One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `read`: Search tickets, Read a ticket, Read a ticket's conversation, New ticket
- `write`: Create a ticket, Update a ticket, Reply or add a note

## Set up the app in Zendesk (an admin, once)

1. In **Admin Center › Apps and integrations › APIs › OAuth Clients**, click **Add OAuth client**.
2. Name it, choose the client kind **Confidential**, set the **Redirect URLs** to `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it), and save. Copy the
   **Identifier** and the **Secret** (it is shown once).
3. In **Settings › Connectors › Zendesk**, enter both, set **Subdomain** to your Zendesk's name (`acme` for
   `acme.zendesk.com`), switch it on and save.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- **Search tickets** takes Zendesk's search words (`status:open priority:urgent refund`); it searches tickets only.
  New tickets can take a minute to be found by search.
- **Reply or add a note** sends a public reply, which the requester gets by e-mail, unless `public` is false (an
  internal note). It can set the status at the same time (`solved`).
- **Create a ticket** makes it from the connected user unless a `requester` (an e-mail address and a name) is
  given; Zendesk adds a requester it does not know.
- **New ticket** reads the newest 100 tickets on each check and fires for those with a higher number than the
  last one it saw. If more than 100 tickets arrive between two checks, the oldest of them are missed.
