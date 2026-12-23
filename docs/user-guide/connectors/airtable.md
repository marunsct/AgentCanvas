# Airtable

List and add records in Airtable bases.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Airtable user the token belongs to. |
| **List records** (`list_records`) | no | Records of a table, optionally through a view or a formula filter. |
| **Add a record** (`create_record`) | yes | Add a record to a table; field names as in the table. |

## Set up (each person, or an admin for the service account)

Airtable connects with a personal access token instead of OAuth: there is no app to make.

1. An admin switches the connector on in **Settings › Connectors › Airtable**.
2. Each person creates a token at [airtable.com/create/tokens](https://airtable.com/create/tokens) with the scopes
   `data.records:read`, `data.records:write` and `user.email:read`, and adds the bases it may reach.
3. They paste it on the connector's page (**Connect**). It is stored encrypted and never shown again.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Bases and tables are named by id (`app…`, `tbl…`) or, for tables, by name.
- If Airtable refuses the token (it was deleted or lost access), the connection shows *expired*: paste a new one.
