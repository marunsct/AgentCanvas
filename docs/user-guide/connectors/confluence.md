# Confluence

Search Confluence Cloud with CQL, read, create and update pages, comment on them, start a workflow when a page is
created in a space, and keep a knowledge base in step with a space. (Confluence Data Center and Server are not
covered.)

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **List spaces** (`list_spaces`) | no | The Confluence spaces the account can see. |
| **Search** (`search`) | no | Find pages and blog posts with CQL, Confluence's query language (for example: type = page and space = ENG and text ~ "onboarding"). |
| **List a space's pages** (`list_pages`) | no | The pages of a space (its id, from List spaces), newest first. |
| **Read a page** (`get_page`) | no | A page with its body (HTML, in Confluence's storage format) and its version number, which an update needs. |
| **Create a page** (`create_page`) | yes | Create a page in a space, optionally under another page. The body is HTML (Confluence's storage format), e.g. `<p>Hello</p>`. |
| **Update a page** (`update_page`) | yes | Replace a page's title and body. Confluence asks for the new version number: the page's current one (Read a page) plus one. |
| **Comment on a page** (`add_comment`) | yes | Add a comment at the foot of a page. The comment is HTML (storage format), e.g. `<p>Looks good</p>`. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New page in a space** (`new_page`) | A page created in a space (its id, from List spaces). One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `offline_access`: always
- `read:space:confluence`: List spaces, knowledge sources
- `search:confluence`: Search
- `read:page:confluence`: List a space's pages, Read a page, New page in a space, knowledge sources
- `write:page:confluence`: Create a page, Update a page
- `write:comment:confluence`: Comment on a page

## Set up the app in Atlassian (an admin, once)

1. At [developer.atlassian.com/console/myapps](https://developer.atlassian.com/console/myapps), create an **OAuth 2.0
   integration** (or reuse the one made for [Jira Cloud](jira.md): one integration can serve both).
2. Under **Permissions**, add the **Confluence API** and its scopes listed above: the granular ones
   (`read:space:confluence`, `read:page:confluence`, `write:page:confluence`, `write:comment:confluence`) and, among
   the classic ones, `search:confluence`.
3. Under **Authorization**, set the **Callback URL** to `<AgentCanvas address>/oauth/callback` (e.g.
   `https://canvas.example.com/oauth/callback`; **Settings › Connectors** shows it).
4. Copy the **Client ID** and **Secret** from **Settings** into **Settings › Connectors › Confluence**, switch it on and
   save. If people reach several Atlassian sites, set **Site** (`acme` for `acme.atlassian.net`).

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *List spaces*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Keep a knowledge base in step with a space

In **Knowledge › Sources**, an admin clicks **Add a Confluence space…** and picks one of the spaces the service
connection sees (through the API, `POST /v1/knowledge/{kb_id}/sources` with `{"connector": "confluence", "config":
{"space_id": "98306"}}`). Each sync reads the space's current pages with the organisation's service connection, adds
new ones, reads again those whose version changed and removes those no longer there. Search results link to the page
on your site. Pages are read as HTML; attachments are not read.

## Good to know

- **Update a page** replaces its title and body, and Confluence asks for the next version number: read the page
  first and add one to `version.number`. A wrong number is refused (409).
- Page bodies are Confluence's storage format, which is HTML with Confluence's own tags for macros.
- **New page in a space** reads the newest 100 pages on each check. If more than 100 pages are made between two
  checks, the oldest of them are missed.
