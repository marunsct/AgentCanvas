# Asana

Create, list, read, update and complete Asana tasks, comment on them, list workspaces and projects, and start a
workflow when a task is added to a project.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Asana user the connection signs in as. |
| **List workspaces** (`list_workspaces`) | no | The workspaces (organisations) the account belongs to, with their ids. |
| **List projects** (`list_projects`) | no | The projects of a workspace that are not archived. |
| **List a project's tasks** (`list_tasks`) | no | The tasks of a project; with open_only, only those not completed. |
| **Read a task** (`get_task`) | no | One task with its notes, assignee, due date and projects. |
| **Create a task** (`create_task`) | yes | Create a task in a project. The assignee is a user id or an e-mail address (or me); the due date is YYYY-MM-DD. |
| **Update or complete a task** (`update_task`) | yes | Change a task's name, notes, assignee or due date, or mark it completed (completed: true). |
| **Comment on a task** (`add_comment`) | yes | Add a comment to a task. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New task in a project** (`new_task`) | A task added to a project (its id, from List projects). One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `users:read`: Check the connection
- `workspaces:read`: List workspaces
- `projects:read`: List projects
- `tasks:read`: List a project's tasks, Read a task, New task in a project
- `tasks:write`: Create a task, Update or complete a task
- `stories:write`: Comment on a task

## Set up the app in Asana (an admin, once)

1. In the [Asana developer console](https://app.asana.com/0/my-apps), create a new app.
2. Under **OAuth**, add the redirect URL `<AgentCanvas address>/oauth/callback` (e.g.
   `https://canvas.example.com/oauth/callback`; **Settings › Connectors** shows it), and choose the scopes listed
   above rather than full permissions.
3. Copy the **Client ID** and **Client secret** into **Settings › Connectors › Asana**, switch it on and save.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Workspaces, projects, tasks and people are named by their ids (gid): *List workspaces* and *List projects* give
  them. An assignee can also be an e-mail address, or `me`.
- **New task in a project** asks Asana for the tasks changed since the last check and fires for those created since
  the newest one it saw. Its first check starts from the time it was made, so tasks already there never start a run.
- Asana names a scope for comments (`stories:write`); if your app was made with full permissions, scopes are not
  asked for at all.
