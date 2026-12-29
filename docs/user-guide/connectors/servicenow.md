# ServiceNow

Find, read, open and update ServiceNow incidents, add comments the caller sees or work notes only the team sees,
search the knowledge base, and start a workflow when an incident is opened. It uses ServiceNow's Table API on your
instance (`<instance>.service-now.com`); ServiceNow's access controls decide what each account sees.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`check_connection`) | no | Whether the connection can read incidents. |
| **Search incidents** (`search_incidents`) | no | Incidents an encoded query matches (as the list filter's Copy query gives it), e.g. active=true^priority=1, newest first. |
| **Read an incident** (`get_incident`) | no | One incident by its number, with its comments and work notes. |
| **Open an incident** (`create_incident`) | yes | Open an incident; its number comes back. |
| **Update an incident** (`update_incident`) | yes | Change an incident's state, urgency, impact, assignment or resolution (what is left out stays). |
| **Comment on an incident** (`add_comment`) | yes | Add a comment the caller sees. |
| **Add a work note** (`add_work_note`) | yes | Add a work note, which only the support team sees. |
| **Search knowledge articles** (`search_knowledge`) | no | Published knowledge base articles that match words. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New incident** (`new_incident`) | An incident is opened, optionally only one an encoded query matches (e.g. assignment_group.name=Service Desk). One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `useraccount`: Search incidents, Read an incident, Open an incident, Update an incident, Comment on an incident, Add a work note, Search knowledge articles, New incident

## Set up the app in ServiceNow (an admin, once)

1. In your instance, open **System OAuth › Application Registry › New › Create an OAuth API endpoint for
   external clients**.
2. Name it, set the **Redirect URL** to `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it), and save. ServiceNow makes the client secret; copy it and the
   **Client ID**.
3. In **Settings › Connectors › ServiceNow**, enter both, set **Instance** to your instance's name (`acme` for
   `acme.service-now.com`), switch it on and save.

People sign in with their ServiceNow user; an integration user with the `itil` role is a good service account. The
token lasts 30 minutes by default and the refresh token 100 days (the registry entry's **Access Token Lifespan** and
**Refresh Token Lifespan**).

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- **Search incidents** and **New incident** take an encoded query, as the list view's filter gives it (right-click
  the breadcrumb › **Copy query**), e.g. `active=true^priority=1` or `assignment_group.name=Service Desk`.
- Incidents are named by number (`INC0010042`) when read, and by their `sys_id` when changed: reading an incident
  gives both. Answers give display values (`In Progress`, the assignee's name); when updating, `state` takes the
  number (1 New, 2 In Progress, 3 On Hold, 6 Resolved, 7 Closed) and references take a `sys_id` or a name.
- **New incident** checks for incidents numbered after the newest one it saw. Incidents opened in another
  instance and moved in with an older number do not fire.
- Other tables (requests, changes, problems) are not covered yet; an MCP server or an HTTP tool reaches them.
