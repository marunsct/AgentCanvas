# Jira Cloud

Create, update, search and comment on Jira Cloud issues, move them through their workflow, and start a workflow
when an issue is created in a project. (Jira Data Center and Server are not covered.)

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Jira user the connection signs in as. |
| **Search issues** (`search_issues`) | no | Issues matching a JQL query, e.g. project = PROJ AND status != Done ORDER BY created DESC. |
| **Read an issue** (`get_issue`) | no | One issue with its description and comments. |
| **Create an issue** (`create_issue`) | yes | Create an issue in a project. The description is plain text (Jira wiki markup works). |
| **Update an issue** (`update_issue`) | yes | Change an issue's summary, description or labels (what is left out stays). |
| **Comment on an issue** (`add_comment`) | yes | Add a comment (plain text or Jira wiki markup). |
| **List an issue's next steps** (`list_transitions`) | no | The workflow transitions an issue can take now (e.g. Start progress, Done), with their ids. |
| **Move an issue on** (`transition_issue`) | yes | Take one of the transitions List an issue's next steps gives (by its id), e.g. to Done. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New issue in a project** (`new_issue`) | An issue is created in a project. One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `offline_access`
- `read:jira-user`: Check the connection
- `read:jira-work`: Search issues, Read an issue, List an issue's next steps, New issue in a project
- `write:jira-work`: Create an issue, Update an issue, Comment on an issue, Move an issue on

## Set up the app in Atlassian (an admin, once)

1. Open the [Atlassian developer console](https://developer.atlassian.com/console/myapps/) and create an
   **OAuth 2.0 integration**.
2. Under **Permissions**, add the **Jira API** and, in its scopes, the classic scopes `read:jira-work`,
   `write:jira-work` and `read:jira-user`. (`offline_access`, which keeps a connection working, is asked for when
   people connect: it is not set in the console.)
3. Under **Authorization**, choose **OAuth 2.0 (3LO)** and set the callback URL to `<AgentCanvas address>/oauth/callback`
   (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
4. Under **Distribution**, allow sharing if people other than the app's owner will connect (Atlassian asks for a
   few details about the app first).
5. Under **Settings**, copy the client ID and secret into **Settings › Connectors › Jira Cloud**, switch it on and
   save.

When someone connects, Atlassian asks which site to allow. AgentCanvas then looks up the site and sends every request
to it. If people can reach several Jira sites, set **Site** on the connector's page to the one to use (`acme` for
`acme.atlassian.net`); connecting fails, saying so, when the account reaches several and none is set.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Issues are named by key (`PROJ-123`) or id. Descriptions and comments are plain text, and Jira wiki markup works
  (`*bold*`, `h2. Heading`): AgentCanvas uses Jira's REST API version 2, which takes text rather than Atlassian
  Document Format.
- **Search issues** takes JQL, as in Jira's advanced search: `project = PROJ AND status != Done ORDER BY created DESC`.
- To close an issue, list its next steps (**List an issue's next steps**) and take the one you want by its id with
  **Move an issue on**: transition names and ids differ between workflows.
- **New issue in a project** checks for issues with a higher id than the last one it saw. An issue moved in from
  another project keeps its old id and may not fire.
- Refresh tokens rotate and expire after 90 days without use; a connection unused that long shows *expired* and
  asks to connect again.
- An export leaves Jira's actions out (they need the site found when connecting), as `GAPS.md` says.
