# Notion

Search the pages and databases people share with AgentCanvas, read a page and its content, query a database,
create pages and database items, and add text to a page. Each person connects their own Notion account and picks,
when they connect, which pages the connection may reach (Notion has no scopes: those pages are what it can do).

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Notion bot user the connection acts as, and the workspace it belongs to. |
| **Search** (`search`) | no | Pages and databases shared with the connection whose title contains the words given (all of them, newest edit first, without words). For the next page, give start_cursor the answer's next_cursor. |
| **Read a page's properties** (`get_page`) | no | A page's properties (its title, and a database item's fields) and address. |
| **Read a page's content** (`read_page_content`) | no | The blocks (paragraphs, headings, lists...) of a page, in order. A block with has_children holds more blocks, read the same way with its id. |
| **Query a database** (`query_database`) | no | A database's items, optionally filtered and sorted as Notion's API takes them (filter: {"property": "Status", "status": {"equals": "Done"}}). For the next page, give start_cursor the answer's next_cursor. |
| **Create a page** (`create_page`) | yes | Create a page with a title and a first paragraph of text under another page. |
| **Add a database item** (`add_database_item`) | yes | Add an item to a database, its properties as Notion's API takes them, e.g. {"Name": {"title": [{"text": {"content": "Ana"}}]}, "Status": {"status": {"name": "New"}}}. |
| **Update a database item** (`update_database_item`) | yes | Change some properties of a database item (a page), as Notion's API takes them. |
| **Add text to a page** (`append_text`) | yes | Add a paragraph of text at the end of a page. |

## Set up the app in Notion (an admin, once)

1. At [notion.so/profile/integrations](https://www.notion.so/profile/integrations), make a **New integration** of type
   **Public**, in the workspace it is for.
2. Under **OAuth domains & URIs**, add the **Redirect URI** `<AgentCanvas address>/oauth/callback` (e.g.
   `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors**
   shows it). Give it the capabilities the actions need: *Read content*, *Update content* and *Insert content*.
3. Copy the **OAuth client ID** and **OAuth client secret** into **Settings › Connectors › Notion**, switch it on and
   save.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Notion shows each person, when they connect, the pages to share with the connection. A page not shared cannot be
  read or changed, and pages inside a shared page are shared with it. To share more later, connect again or use the
  page's **Connections** menu in Notion.
- Database items' properties go in and come out as Notion's API writes them (`{"Name": {"title": [{"text":
  {"content": "Ana"}}]}}`); *Query a database* takes Notion's filter and sort objects as they are.
- **Search** and **Query a database** return one page of results with `has_more` and `next_cursor`: give
  `start_cursor` the `next_cursor` for the next page. **Read a page's content** reads up to 500 blocks.
- There is no Notion trigger: Notion rounds its times to the minute, so polling would miss pages. Use Notion's
  webhooks with a [webhook trigger](../publish.md#triggers) instead.
