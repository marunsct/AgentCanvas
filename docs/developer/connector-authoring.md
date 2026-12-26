# Writing a business connector

A business connector (Slack, Jira, Stripe…) is a **manifest**: a JSON file that says how to sign in, which hosts may
be called, and what each action, trigger and knowledge source sends. One executor makes every request
(`apps/api/agentcanvas/connectors/executor.py`); agent tools, flow steps, app triggers and knowledge sync all go
through it. Most connectors are only a manifest, a scripted test file and a user-guide page. People's own use of them
is described in [Business connectors](../user-guide/agents-and-connectors.md#business-connectors).

| What | Where |
|---|---|
| The manifest | `apps/api/agentcanvas/registry/connectors/<id>.json` (checked against `schema.json` next to it) |
| Code, only when a manifest cannot say it | `apps/api/agentcanvas/connectors/hooks/<id>.py` |
| Scripted exchanges for the conformance suite | `apps/api/tests/connectors/<id>.json` |
| The user-guide page | `docs/user-guide/connectors/<id>.md`, a row in `connectors/index.md` and in the table of `agents-and-connectors.md` |

`make connector-check` reviews every manifest and runs the conformance suite; `make connector-check ID=<id>` runs
one connector's cases, and `make connector-check FILE=my_app.json` reviews a file of your own.

## Start from an OpenAPI document

If the app publishes an OpenAPI document, let AgentCanvas write a first manifest:

```bash
cd apps/api
uv run python -m agentcanvas.connectors.check --openapi ~/Downloads/api.yaml --id my_app \
  --operations listThings,createThing,getThing > agentcanvas/registry/connectors/my_app.json
```

It prints what it carried over differently and which operations it left out on standard error. The result is a
starting point: give actions plain titles and descriptions (models read them to pick a tool), tighten input schemas
(patterns for ids, `maxLength`, `additionalProperties: false`), pick `output.fields`, and add triggers by hand.
Organisations can do the same without a release (`POST /v1/org/connectors/from-openapi`); their connector is kept in
`org_connector.manifest` and cannot use hooks.

## The manifest

```json
{
  "id": "acme", "title": "Acme", "description": "Create and find tickets in Acme.", "category": "Customer support",
  "icon": "life-buoy", "docs": "https://developer.acme.example/api",
  "auth": {"type": "oauth2", "issuer": "https://acme.example", "authorize_url": "https://acme.example/oauth/authorize",
           "token_url": "https://acme.example/oauth/token", "scopes": ["offline_access"], "help": "Where to make the app."},
  "base_url": "https://api.acme.example/v1",
  "allowed_hosts": ["api.acme.example"],
  "test": "who_am_i",
  "actions": [...], "triggers": [...]
}
```

- **`auth`** is one of `oauth2` (authorization code; PKCE on unless `"pkce": false`; `token_auth: "basic"` for
  providers that want the client in a Basic header; `authorize_params` such as Google's `access_type=offline`;
  `scope_separator` for Linear's commas), `api_key` (a header, `Authorization: Bearer <key>` by default, or a query
  parameter only where the provider insists) or `basic` (user name and password, as Twilio's API key SID and secret).
  Admins enter OAuth client credentials per connector; several connectors may share one OAuth app (Google's four,
  Microsoft's four, Jira and Confluence).
- **`auth.old_token_urls`**: when the app moves its token address, put the new one in `token_url` and the old one here.
  A connection keeps the address it was made with, so without this it would go on renewing at the old one.
- **`params`** are an organisation's settings (a subdomain, a tenant, Twilio's Account SID). Each has an anchored
  `pattern` and an `example`, because a parameter may go into a host name: `{{ params.subdomain }}.zendesk.com`.
- **`allowed_hosts`** is the whole list of hosts requests may go to (`*.example.com` for any subdomain). Keep it to a
  handful; the review refuses more than three. Every request, a next-page link included, is checked against it, and
  goes through the pinned HTTP client (no private or metadata addresses).
- **`test`** names a read action that needs no input: **Test** runs it. Choose one that every key the help
  recommends may call: a key the app refuses there (401) is marked as expired. `"may_refuse": true` on a request says
  that a 401 there does not mean so.
- **`error_ok_path`** (Slack's `ok: false`) and **`error_path`** (GraphQL's `errors` in a 200 answer) say when an
  answer is a failure though its status is not. For such an app give also `error_code_path` (where the error's code
  is), `error_signin` (the codes that refuse the token, as a 401 does elsewhere: the token is renewed, or the
  connection asks to be made again and its triggers stop) and `error_unsure` (the codes after which the work may have
  been done all the same: a write refused with any other code is tried again when the run goes on).

### Actions

```json
{
  "name": "create_ticket", "title": "Create a ticket", "description": "Open a ticket for a customer.",
  "effect": "write", "scopes": ["tickets:write"],
  "input_schema": {"type": "object", "properties": {"subject": {"type": "string", "maxLength": 200},
                   "priority": {"enum": ["low", "high"]}}, "required": ["subject"], "additionalProperties": false},
  "request": {"method": "POST", "path": "/tickets", "body": {"subject": "{{ args.subject }}", "priority": "{{ args.priority }}"}},
  "output": {"path": "ticket", "fields": ["id", "url"]}
}
```

- Templates are Jinja in AgentCanvas's sandbox, with `args`, `params`, `connection` (what an `after_connect` hook
  kept), `cursor`, `item` and `now`. In a `path` or `url` every value is percent-encoded first, so `../admin` stays one
  segment. A body or query value that is only `{{ args.x }}` keeps its type (a list stays a list) and is left out,
  with its key, when `x` was not given; a value with other text around it is rendered as text, so its arguments must
  be required.
- `effect` is `read` or `write`. A write is never sent twice and, on an agent, asks a person first by default. A read
  is a GET, a GraphQL query, or a POST whose path ends with `/search`, `/query` or `/freeBusy`.
- `body_type: "form"` sends a form (Stripe, Twilio); `graphql` sends `{"query", "variables"}` (Linear).
- `paginate` reads further pages, up to `max_pages` in one call: `cursor` (from the answer's `cursor_path`, or the last
  item's `last_item_path`; sent as a query parameter, or with `cursor_in` in the body or a GraphQL query's variables),
  `next_url` (the answer holds the next page's address), `link` (`Link: rel="next"`), `page` or `offset`;
  `items_path` says where each page's items are, `more_path` the provider's own yes or no. `limit_arg` names the
  field that says how many items are wanted in all. When pages are left, the answer has `more: true`, and a `note`
  when it stopped at the cap. `keep_body` keeps the provider's own answer around the items.
- `output.path` and `output.fields` trim the answer to what a model needs. A list comes back as `items`.
- OAuth actions name their `scopes`; sign-in asks for the union. (Notion, whose OAuth has no scopes, is the one
  exception the review knows.)

### Triggers

A trigger is polled (every `AGENTCANVAS_APP_TRIGGER_INTERVAL_S`): each poll asks for what changed since `cursor`, the
largest value of `cursor.field` seen so far. The first poll only finds where to start, so nothing already there is an
event, and each item id starts at most one run.

- Ask for the cursor's own value again (`>=`, not `>`): two items can share a second. The ids already taken at it are
  kept with the cursor, so none runs twice. Say `cursor.exclusive: true` when the provider can only answer what is
  after the cursor (Gmail's history).
- `paginate` works as for actions. Give `order` when the provider sorts its answer: with `newest_first` a poll stops at
  the first page that reaches the cursor, with `oldest_first` it stops once it has enough and goes on next time.
- Ask for the newest items first when the provider can (`direction: desc` when there is no cursor yet), or the first
  poll may start from an old item.
- `next_cursor_path` is the provider's own "start here next time" (Gmail's `historyId`, Google Calendar's `updated`).
- `cursor.start_now: true` keeps the time of the first poll as the cursor when it found nothing, for providers that can
  only be asked "what changed since" (Asana's `modified_since: {{ cursor or now }}`).
- `exclude` leaves out items whose field has a value (`{"status": "cancelled"}`).
- `own` leaves out what the connection wrote itself, where the app marks it (Slack's `bot_id`): the `request` that
  tells who the connection writes as, the `path` of that in its answer, and the item's `field` to compare. Without it a
  workflow that answers where it listens starts itself again and again. Where the app cannot tell the connection from
  the person behind it, say in the description that its own items count too.
- `sample` is one item as the provider sends it: people map its fields to the workflow's input before any real one
  arrived.
- Do not ship a trigger whose cursor is coarser than the provider's events (Notion rounds times to the minute): it
  would miss items. Point people at the provider's webhooks instead.

### Pickers: no field asks for an id by heart

A field that takes the id of something in the app (a channel, a folder, a project) says what it is chosen from, and the
step, app trigger and wizard forms show a list beside it. Typing the id stays possible.

```json
"lists": [{"name": "list_tables", "title": "The tables of a base", "effect": "read", "request": {}, "items_path": "tables"}],
"pickers": {"table": {"title": "a table", "action": "list_tables", "value": "id", "label": "name", "needs": ["base_id"],
                      "address": "/(tbl[A-Za-z0-9]{14})"}},
"options_from": {"base_id": "base", "table": "table"},
"typed": {"record_id": "It comes from an earlier step or the trigger"}
```

- A picker's `action` is one of the read actions, or one of `lists`: read calls only pickers use, never offered to
  agents or steps. A list asks for as few scopes as it can: one the actions do not have yet makes people sign in again.
- `value` and `label` (and `detail`, a word more) are paths in an item; `*` stands for whichever key has something.
- `fill` is what is written in the field, a template over `value`, when the value alone would mean something else
  there: a sheet's name in quotes for a field that takes a range (`Q4` is a cell).
- `search` names the list's argument for typed words; without one, the first pages are read and searched here.
- `needs` are fields to fill in first (each has a picker of its own); `uses` are sent when they are filled in. `sets`
  fills in other fields from the chosen item (a repository's owner). `only` keeps the items with these values.
- `browse` opens folders: `arg` is the list's argument for the folder, `path` (and `equals`) tells a folder.
- `address` is a pattern whose one group is the id in the thing's web address, so a pasted address works.
- `options_from` keys are field names, or `<action>.<field>` for one action. `typed` says why a field has no picker.

The review (`python -m agentcanvas.connectors.check`) asks for one or the other for every field that takes an id, and
`tests/connectors/pickers.json` scripts one case for each picker.

### Knowledge sources

`knowledge` lets a knowledge base follow a folder, library or space: `config_schema` (the source's settings),
`browse` (folders to pick from), `changes` (what the source holds now, a page at a time, with `id_path`, `rev_path`,
`title_path`, `mime_path`, `url_path` and `next_cursor_path`), `fetch` (an item's content: `bytes`, `text` or `html`;
`content_path` when the content is text inside a JSON answer, as Confluence's page body; `follow_redirect` for a
pre-signed download address) and `folders` (items listed in turn). An item no longer listed is removed at the next
sync.

## Hooks: when a manifest cannot say it

`hooks/<id>.py` may define `after_connect` (keep a value for later requests: Salesforce's instance address, Atlassian's
cloud id), `build_body` (a body built in code: Gmail's MIME message), `sign` (S3's SigV4) and `shape` (reshape an
answer before items and cursors are picked: Confluence's next-page cursor). The manifest lists the ones it uses.
Hooks are reviewed like the rest of AgentCanvas's code; keep them small, and prefer a manifest field when more than
one connector would need the same thing (that is how `error_path`, `start_now`, `exclude` and `content_path` came to
be). An export cannot carry a hook: it lists the affected actions in `GAPS.md`.

## An organisation's own connectors on the canvas

A manifest an admin made from an OpenAPI document is in `org_connector.manifest`, not in the registry, so code that
reads a block's manifest must know the organisation. `blocks.manifest_of` returns a built-in connector, else one of
the organisation set by `connectors/own.py`:

```python
mine = await own.load(session, org_id, wf)  # its own rows, switched on; no query if the workflow names none
with own.using(mine):
    diagnostics = validate(wf)
```

Outside `own.using` no organisation's own connector resolves. New code that validates, lowers or builds a workflow
needs this scope (`own.of_project` and `own.of_workflow` find the organisation), and anything it keeps that was built
from a manifest needs `own.stamp(wf)` in its key. The rows are read each time, so a change counts on every server at
once; only the parsing is kept, by organisation, connector and content hash.

## Tests

`tests/connectors/<id>.json` scripts each action's and trigger's exchanges with a fake provider
(`tests/fake_provider.py`), which also plays the OAuth server (it checks PKCE, the client and that no `resource` is
sent). Every action and trigger needs at least one case; add a refused call that shows the provider's own message.

```json
{
  "connector": "acme", "params": {},
  "connect": [],
  "actions": [
    {"name": "create a ticket", "action": "create_ticket", "args": {"subject": "Broken"},
     "exchanges": [{"request": {"method": "POST", "url": "https://api.acme.example/v1/tickets", "json": {"subject": "Broken"}},
                    "response": {"status": 201, "json": {"ticket": {"id": 7, "url": "https://acme.example/t/7"}}}}],
     "expect": {"id": 7}},
    {"name": "a refused call says why", "action": "create_ticket", "args": {"subject": "x"},
     "exchanges": [{"request": {"method": "POST", "url": "https://api.acme.example/v1/tickets", "json": {"subject": "x"}},
                    "response": {"status": 422, "json": {"message": "Subject too short"}}}],
     "error": "422: Subject too short"}
  ],
  "triggers": [
    {"name": "new tickets after the cursor", "trigger": "new_ticket", "inputs": {},
     "polls": [{"cursor": null, "exchanges": [...], "ids": ["1", "2"], "next_cursor": "2026-12-02T00:00:00Z"},
               {"cursor": "2026-12-02T00:00:00Z", "exchanges": [...], "ids": ["3"], "next_cursor": "2026-12-03T00:00:00Z"}]}
  ]
}
```

A scripted request gives `method`, `url`, `query` (exactly) and the body as `json` (exactly), `form`, `json_subset`
(these keys at least) or `content_has`; `headers` it must carry. `connect` scripts what an `after_connect` hook asks.
Behaviour beyond one exchange (a hook's logic, a knowledge sync, a setting that must not steer the host elsewhere)
goes in a test file of its own, as `tests/test_connector_pack_c.py` does. Tests never call a real provider.

## Before you open the pull request

- `make connector-check` passes, and `uv run python -m agentcanvas.connectors.manifest` left `schema.json` unchanged
  (or you commit it, when you added a manifest field).
- The user-guide page lists every action's and trigger's title and every scope (a test checks), says how an admin
  makes the app at the provider, and what to know (limits, what a trigger can miss).
- `docs/user-guide/compare.md` counts the connectors (`tests/test_editions_docs.py` checks the number).
- Write actions cannot do more than the page says. A connector that could move money, delete data in bulk or send
  messages to many people says so plainly, and leaves out what an agent should not do (Stripe's has no refunds or
  payouts).
- Live checks with a real account are listed for the owner: the scripted suite cannot prove a provider's sign-in.
