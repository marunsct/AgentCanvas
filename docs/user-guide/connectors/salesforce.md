# Salesforce

Query, read, create and update Salesforce records — accounts, contacts, leads, opportunities, cases and your own
objects — and start a workflow when a record is created. Each person connects their own Salesforce user (or an
admin connects an integration user as the service account); Salesforce's sharing rules decide what each sees.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Salesforce user and organisation the connection signs in as. |
| **Query records (SOQL)** (`query`) | no | Records a SOQL query finds, e.g. SELECT Id, Name, StageName FROM Opportunity WHERE IsClosed = false LIMIT 20 (at most 2,000 come back). |
| **Read a record** (`get_record`) | no | One record by its id, with all its fields or only the ones named. |
| **List an object's fields** (`describe_object`) | no | An object's fields: their API names, labels, types, whether they can be set, and a picklist's values. |
| **Create a record** (`create_record`) | yes | Create a record of an object with these field values; its id comes back. |
| **Update a record** (`update_record`) | yes | Change some fields of a record (the others stay). |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New record** (`new_record`) | A record of an object is created (a lead, a case, an opportunity…), optionally only one a SOQL condition matches. One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `refresh_token`
- `openid`
- `api`: Query records (SOQL), Read a record, List an object's fields, Create a record, Update a record, New record

## Set up the app in Salesforce (an admin, once)

1. In Salesforce **Setup**, open **External Client App Manager › New External Client App** (or, in older orgs,
   **App Manager › New Connected App**).
2. Switch on **OAuth**, set the callback URL to `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it), and choose the OAuth scopes **Manage user data via
   APIs (api)**, **Perform requests at any time (refresh_token, offline_access)** and **Access unique user
   identifiers (openid)**.
3. Require **PKCE** (Proof Key for Code Exchange) and a secret for the web server flow.
4. Copy the app's **consumer key** and **consumer secret** into **Settings › Connectors › Salesforce**, switch it on
   and save. If people sign in at a sandbox or only at your My Domain, set **Sign-in domain** (`test`, or e.g.
   `acme.my` for `acme.my.salesforce.com`).

When someone connects, AgentCanvas asks Salesforce which instance the account is on and sends every request there
(any `*.salesforce.com` address).

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Objects and fields are named by their API names (`Opportunity`, `StageName`, `Invoice__c`). **List an
  object's fields** gives them, with the values a picklist takes.
- **Query records (SOQL)** takes a SOQL query and gives up to 2,000 records; add `LIMIT` to keep answers short.
  Dates in SOQL have no quotes: `CreatedDate = LAST_N_DAYS:7`.
- **New record** checks for records created since the newest one it saw (100 at a time), optionally only those
  a SOQL condition matches (`LeadSource = 'Web'`). Two records created in the same millisecond as the last one
  seen may be missed.
- Salesforce does not say when a token expires: AgentCanvas renews it when Salesforce refuses it. Your org's
  session and refresh token policies (on the app's **Policies**) decide how long a connection lasts.
- An export leaves Salesforce's actions out (they need the instance found when connecting), as `GAPS.md` says.
