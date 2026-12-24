# Business connectors

AgentCanvas's own connectors for common business apps: each page says what the connector can do, which scopes it asks
for, and how to make the app at the provider that people sign in through. How admins switch connectors on and people
connect is in [Business connectors](../agents-and-connectors.md#business-connectors). For an app that is not here, an
admin can make [your organisation's own connector](../agents-and-connectors.md#your-own-connector-from-an-openapi-document)
from its OpenAPI document; it works on the canvas in the same way.

| App | Id | What it does |
|---|---|---|
| [Airtable](airtable.md) | `airtable` | Find, read, add, change and delete records in Airtable bases. |
| [Asana](asana.md) | `asana` | Create, list, read, update and complete tasks, comment on them, list workspaces and projects, and react to new tasks in a project. |
| [Confluence](confluence.md) | `confluence` | Search, read, create and update pages, comment on them, react to new pages in a space, and keep a knowledge base in step with a space. |
| [Excel (Microsoft 365)](excel.md) | `excel` | Read worksheets, ranges and tables of Excel workbooks in OneDrive or SharePoint, add table rows and update ranges. |
| [GitHub](github.md) | `github` | Work with issues and pull requests, and react to new issues in a repository. |
| [Gmail](gmail.md) | `gmail` | Send, answer, draft, search, read and label e-mail, and react to new e-mail in a mailbox. |
| [Google Calendar](google_calendar.md) | `google_calendar` | List calendars and events, create, update and delete events, find free and busy times, and react to new events in a calendar. |
| [Google Drive](google_drive.md) | `google_drive` | Search for files, read their text, upload files, and react to new files in a folder. |
| [Google Sheets](google_sheets.md) | `google_sheets` | Read, add and update rows in a spreadsheet, and react to new rows. |
| [HubSpot](hubspot.md) | `hubspot` | Find, create and update contacts and deals, add notes, and react to new contacts and deals. |
| [Jira Cloud](jira.md) | `jira` | Create, update, search and comment on issues, move them through their workflow, and react to new issues in a project. |
| [Linear](linear.md) | `linear` | Create, find, read and update issues, comment on them, list teams and workflow states, and react to new issues in a team. |
| [Microsoft Teams](microsoft_teams.md) | `microsoft_teams` | Post messages and replies to Teams channels, read a channel's messages, and list teams and channels. |
| [Notion](notion.md) | `notion` | Search pages and databases, read a page and its content, query a database, create pages and database items, and add text to a page. |
| [Outlook mail](outlook.md) | `outlook` | Send, search and read e-mail in a Microsoft 365 mailbox, reply, mark messages read, and react to new e-mail in a folder. |
| [Salesforce](salesforce.md) | `salesforce` | Query, read, create and update Salesforce records (accounts, contacts, leads, opportunities, cases, your own objects), and react to new records. |
| [ServiceNow](servicenow.md) | `servicenow` | Find, read, open and update incidents, comment on them, search the knowledge base, and react to new incidents. |
| [SharePoint and OneDrive](sharepoint.md) | `sharepoint` | Find sites, document libraries and files, upload files and make folders, and keep a knowledge base in step with a library or folder. |
| [Slack](slack.md) | `slack` | Post and read messages, react to them, list channels, look people up, and react to new messages in channels. |
| [Stripe](stripe.md) | `stripe` | Find, read, create and update customers, list payments and invoices, and react to new customers and successful payments. |
| [Twilio](twilio.md) | `twilio` | Send SMS and WhatsApp messages, and read the messages an account sent and received. |
| [Zendesk](zendesk.md) | `zendesk` | Search, read, create and update support tickets, add public replies or internal notes, and react to new tickets. |

Microsoft 365's four connectors (Outlook mail, Excel, Microsoft Teams, SharePoint and OneDrive) sign in through one
Microsoft Entra app registration, which an admin enters for each; so do Google's four (Gmail, Google Sheets, Google
Drive, Google Calendar) with one Google OAuth client, and Jira and Confluence with one Atlassian integration.
Salesforce, ServiceNow, Zendesk, Slack, GitHub, HubSpot, Notion, Linear and Asana each need an app made in them;
Airtable and Stripe take a key, and Twilio an API key's SID and secret. Each page says what to register.

An admin can also make the organisation's own connector from an API's OpenAPI document
([Your own connector from an OpenAPI document](../agents-and-connectors.md#your-own-connector-from-an-openapi-document)).

A connector's triggers ("react to new issues…") start workflows: add one under **Publish › Triggers & schedules ›
When something happens in an app** ([Triggers](../publish.md#triggers)). They read the app with the organisation's
service connection, so an admin connects it for the organisation first. The organisation can have
[several](../agents-and-connectors.md#several-connections-to-one-app), each with a name. GitHub, Slack, Stripe and
Zendesk can also call AgentCanvas at once ([Instant app triggers](../publish.md#instant-app-triggers)).

An action that lists things reads further pages of the app's answer, up to five in one call (for most apps, a few
hundred items), or as many items as its own limit field asks for. When the app has more, the result says `more: true`,
and a `note` when it stopped at the cap: narrow the search, or ask for the rest with the action's own fields.

Every connector reaches only the hosts it lists, keeps tokens encrypted with the organisation's key, and renews an
expired token once when the app refuses it. Each is checked against a scripted copy of the app's API in AgentCanvas's
tests; check it with your own account (**Test**) before relying on it.
