# HubSpot

Find, create and update HubSpot contacts and deals, link them, add notes to their timelines, and start a
workflow when a contact or deal is created.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`check_connection`) | no | Reads one contact to check the connection works. |
| **Find a contact by e-mail** (`find_contact_by_email`) | no | The contact with this e-mail address. |
| **Search contacts** (`search_contacts`) | no | Contacts whose name, e-mail, phone or company matches, 100 at a time. |
| **Create a contact** (`create_contact`) | yes | Create a contact (the e-mail address must not be taken). |
| **Update a contact** (`update_contact`) | yes | Set some of a contact's properties (by their internal names, e.g. phone, lifecyclestage). |
| **Search deals** (`search_deals`) | no | Deals whose name matches, 100 at a time. |
| **Read a deal** (`get_deal`) | no | One deal's name, amount, stage, pipeline and dates. |
| **Create a deal** (`create_deal`) | yes | Create a deal. Without pipeline and stage it goes to the default pipeline's first stage. |
| **Update a deal** (`update_deal`) | yes | Set some of a deal's properties (e.g. dealstage, amount, closedate). |
| **Link a deal to a contact** (`associate_deal_with_contact`) | yes | Link a deal and a contact (HubSpot's default link). |
| **Add a note to a contact** (`add_note_to_contact`) | yes | Add a note to a contact's timeline, dated now. |
| **Add a note to a deal** (`add_note_to_deal`) | yes | Add a note to a deal's timeline, dated now. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New contact** (`new_contact`) | A contact is created in HubSpot. One a workflow creates counts too: a workflow this starts must not create another in the same place. |
| **New deal** (`new_deal`) | A deal is created in HubSpot. One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `oauth`
- `crm.objects.contacts.read`: Check the connection, Find a contact by e-mail, Search contacts, New contact
- `crm.objects.contacts.write`: Create a contact, Update a contact, Add a note to a contact
- `crm.objects.deals.read`: Search deals, Read a deal, New deal
- `crm.objects.deals.write`: Create a deal, Update a deal, Link a deal to a contact, Add a note to a deal

## Set up the app in HubSpot (an admin, once)

1. In a [HubSpot developer account](https://developers.hubspot.com/), create an app (a public app, or a project app
   that uses OAuth).
2. On the app's **Auth** page, add the redirect URL `<AgentCanvas address>/oauth/callback`
   (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
3. Add the scopes listed above (`oauth` is always there).
4. Copy the client ID and client secret into **Settings › Connectors › HubSpot**, switch it on and save.

When someone connects, HubSpot asks which HubSpot account (portal) to install the app in; the connection works in that
account only. Its token lasts 30 minutes and AgentCanvas renews it by itself.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Properties are named by their internal names (`firstname`, `lifecyclestage`, `dealstage`), as in HubSpot's
  property settings. **Update a contact** and **Update a deal** take any of them; stage and pipeline values are ids
  (e.g. `appointmentscheduled`, `closedwon`).
- **Search contacts** and **Search deals** give 100 results at a time: pass the answer's `paging.next.after` as
  `after` for the next 100.
- Notes are dated when they are added and shown on the contact's or deal's timeline.
- **New contact** and **New deal** check for records with a higher id than the last one seen. HubSpot's search
  can take a few seconds to show a new record, so it fires on the next check.
