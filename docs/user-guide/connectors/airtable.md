# Airtable

Find, read, add, change and delete records in Airtable bases.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Airtable user the token belongs to. |
| **List records** (`list_records`) | no | Records of a table, optionally through a view or a formula filter. |
| **Add a record** (`create_record`) | yes | Add a record to a table; field names as in the table. |
| **Read a record** (`get_record`) | no | One record by its id. |
| **Find records** (`find_records`) | no | Records whose field has exactly this value, e.g. Email is ana@example.com. |
| **Change a record** (`update_record`) | yes | Change some fields of a record; the fields left out stay as they are. |
| **Add or change a record** (`upsert_record`) | yes | Change the record that has the same value in the field to match on, or add one when there is none. Airtable refuses when several match. |
| **Delete a record** (`delete_record`) | yes | Delete a record. |

## Set up (each person, or an admin for the service account)

Airtable connects with a personal access token instead of OAuth: there is no app to make.

1. An admin switches the connector on in **Settings › Connectors › Airtable**.
2. Each person creates a token at [airtable.com/create/tokens](https://airtable.com/create/tokens) with the scopes
   `data.records:read`, `data.records:write`, `schema.bases:read` (without it no base or table can be chosen from a
   list) and `user.email:read`, and adds the bases it may reach.
3. They paste it on the connector's page (**Connect**). It is stored encrypted and never shown again.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Bases and tables are named by id (`app…`, `tbl…`) or, for tables, by name.
- **Find records** looks for one exact value in one field (a number is compared as its text). For anything else, give
  **List records** a formula.
- **Change a record** and **Add or change a record** leave the fields you do not name as they are. Airtable matches on
  text, number, date and select fields, and refuses when several records match.
- If Airtable refuses the token (it was deleted or lost access), the connection shows *expired*: paste a new one.
