# Linear

Create, find, read and update Linear issues, comment on them, and start a workflow when an issue is created in a
team. Each person connects their own Linear account (or an admin connects a shared one as the service account).

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Linear user the connection signs in as. |
| **List teams** (`list_teams`) | no | The teams of the workspace, with their ids (an issue is created in a team). |
| **List a team's workflow states** (`list_states`) | no | A team's workflow states (Todo, In Progress, Done...) with their ids, to move an issue. |
| **Search issues** (`search_issues`) | no | Issues whose title or description contains the words given. |
| **Read an issue** (`get_issue`) | no | One issue, by its id or its identifier (ENG-123). |
| **Create an issue** (`create_issue`) | yes | Create an issue in a team. Priority: 0 none, 1 urgent, 2 high, 3 medium, 4 low. The description is Markdown. |
| **Update an issue** (`update_issue`) | yes | Change an issue's title, description, priority, assignee or workflow state (List a team's workflow states gives the ids). |
| **Comment on an issue** (`add_comment`) | yes | Add a comment (Markdown) to an issue. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New issue in a team** (`new_issue`) | An issue created in a team (its id, from List teams). One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `read`: always, List teams, List a team's workflow states, Search issues, Read an issue, New issue in a team
- `issues:create`: Create an issue
- `write`: Update an issue
- `comments:create`: Comment on an issue

## Set up the app in Linear (an admin, once)

1. In Linear, open **Settings › API › OAuth applications** and create one.
2. Add the **Callback URL** `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`;
   **Settings › Connectors** shows it).
3. Copy the **Client ID** and **Client secret** into **Settings › Connectors › Linear**, switch it on and save.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Linear's API is GraphQL; AgentCanvas sends fixed queries, and an error Linear returns (even with status 200) fails
  the step with Linear's words.
- Teams, workflow states, people and labels are named by their ids: *List teams* and *List a team's workflow states*
  give them. An issue can be named by its identifier (`ENG-123`) too.
- **New issue in a team** reads up to 50 issues created since the last one it saw on each check; if more arrive
  between two checks, the oldest of them are missed.
