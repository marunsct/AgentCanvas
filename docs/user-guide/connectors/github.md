# GitHub

Open, find, change and comment on issues, open, read and merge pull requests, and start a workflow when an issue is opened in a repository.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The GitHub account the connection signs in as. |
| **Open an issue** (`create_issue`) | yes | Open an issue in a repository. |
| **List issues** (`list_issues`) | no | A repository's issues (and pull requests), newest first. |
| **Comment on an issue** (`comment_on_issue`) | yes | Add a comment to an issue or pull request. |
| **Read an issue** (`get_issue`) | no | One issue or pull request: its title, text, state, labels, assignees and dates. |
| **Change an issue** (`update_issue`) | yes | Change an issue's title, text or state (closed or open again), its labels or who it is assigned to. Labels and assignees given replace all it had; what is left out stays. |
| **Search issues and pull requests** (`search_issues`) | no | Issues or pull requests that match a GitHub search, as typed in GitHub's search box, e.g. repo:acme/app is:issue is:open label:bug. Say is:issue or is:pull-request. |
| **List pull requests** (`list_pull_requests`) | no | A repository's pull requests, newest first. |
| **Read a pull request** (`get_pull_request`) | no | One pull request: its title, text, branches, state, whether it can be merged, and how much it changes. |
| **Open a pull request** (`create_pull_request`) | yes | Ask for a branch to be merged into another. |
| **Merge a pull request** (`merge_pull_request`) | yes | Merge a pull request into its base branch. GitHub refuses when its rules (checks, reviews) are not met. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New issue in a repository** (`new_issue`) | An issue (or pull request) opened in a repository. One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `repo`: Open an issue, List issues, Comment on an issue, Read an issue, Change an issue, Search issues and pull requests, List pull requests, Read a pull request, Open a pull request, Merge a pull request, New issue in a repository

## Set up the app in GitHub (an admin, once)

1. In GitHub, open **Settings › Developer settings › OAuth Apps** (your own, or your organisation's) and choose **New
   OAuth App**.
2. Set the homepage to your AgentCanvas address and the **Authorization callback URL** to `<AgentCanvas address>/oauth/callback`
   (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
3. Generate a client secret, and copy the client ID and secret into **Settings › Connectors › GitHub**, switch it on
   and save.

The `repo` scope gives access to the person's public and private repositories. An organisation that restricts OAuth
apps must approve the app before its repositories can be reached.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- **Change an issue** sends only what you fill in. Labels and assignees replace the ones it had; an empty list (`[]`)
  clears them.
- **Merge a pull request** goes through GitHub's own rules: a missing review or a failing required check refuses it,
  and the step says why. Put an **Ask for approval** step before it when AI decides.
- **List issues** includes pull requests, as GitHub's issues API does.
- **New issue in a repository** fires for issues (and pull requests) opened after its first check.
