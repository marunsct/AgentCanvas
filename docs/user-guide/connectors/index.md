# Business connectors

AgentCanvas's own connectors for common business apps: each page says what the connector can do, which scopes it asks
for, and how to make the app at the provider that people sign in through. How admins switch connectors on and people
connect is in [Business connectors](../agents-and-connectors.md#business-connectors).

| App | Id | What it does |
|---|---|---|
| [Airtable](airtable.md) | `airtable` | Read and add records in Airtable bases. |
| [GitHub](github.md) | `github` | Open, list and comment on issues, and react to new issues in a repository. |
| [Gmail](gmail.md) | `gmail` | Send, search and read e-mail, and react to new e-mail in a mailbox. |
| [Google Drive](google_drive.md) | `google_drive` | Search for files, read their text, upload files, and react to new files in a folder. |
| [Google Sheets](google_sheets.md) | `google_sheets` | Read, add and update rows in a spreadsheet, and react to new rows. |
| [HubSpot](hubspot.md) | `hubspot` | Find, create and update contacts and deals, add notes, and react to new contacts and deals. |
| [Jira Cloud](jira.md) | `jira` | Create, update, search and comment on issues, move them through their workflow, and react to new issues in a project. |
| [Slack](slack.md) | `slack` | Post and read messages, react to them, list channels, look people up, and react to new messages in channels. |

A connector's triggers ("react to new issues…") start workflows: add one under **Publish › Triggers & schedules ›
When something happens in an app** ([Triggers](../publish.md#triggers)). They read the app with the organisation's
service connection, so an admin connects it for the organisation first.

Every connector reaches only the hosts it lists, keeps tokens encrypted with the organisation's key, and renews an
expired token once when the app refuses it. Each is checked against a scripted copy of the app's API in AgentCanvas's
tests; check it with your own account (**Test**) before relying on it.
