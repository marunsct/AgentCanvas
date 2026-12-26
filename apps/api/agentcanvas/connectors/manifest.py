"""A business connector's manifest: how it signs in, which hosts it may reach, and its actions, triggers and knowledge
source, as data (`registry/connectors/<id>.json`, checked against `registry/connectors/schema.json`).

Templates are Jinja, rendered in the sandbox the rest of AgentCanvas uses (`expr.render_template`), with these names:
`args` (an action's arguments), `params` (the organisation's settings for the connector, e.g. a subdomain), `cursor`
(where a list or poll left off), `item` (a knowledge item being fetched) and `connection` (what a connector's
`after_connect` hook kept, e.g. Salesforce's instance address), `found` (the answer to an action's `lookup`) and
`now` (the time in UTC, ISO 8601 with `Z`). In a request's `path` or `url` every value is percent-encoded first, so an
argument cannot step into another path or host.
"""

from __future__ import annotations

import json
import re
from functools import cache
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from agentcanvas.errors import InvalidInput, NotFound

ID = r"^[a-z][a-z0-9_]{1,40}$"
NAME = r"^[a-z][a-z0-9_]{0,63}$"
PATH = r"^[A-Za-z0-9_\-]+(\.[A-Za-z0-9_\-]+)*$"  # a dotted path into a JSON answer: `response_metadata.next_cursor`
NEXT_PATH = r"^[A-Za-z0-9_\-@]+(\.[A-Za-z0-9_\-]+)*$"  # the same, or a key such as `@odata.nextLink`
HOOKS = ("after_connect", "build_body", "sign", "shape")  # the functions a connector's hooks module may define
HOST = re.compile(r"^(\*\.)?([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
METHODS = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _template(value: str) -> str:
    """`value` if it is a Jinja template the sandbox can parse."""
    from agentcanvas.expr import _jinja

    try:
        _jinja.parse(value)
    except Exception as exc:  # noqa: BLE001 - any parse failure is a bad manifest
        raise ValueError(f"not a valid template: {value[:60]!r}: {exc}") from None
    return value


def _templates(value: Any) -> Any:
    """Check every string inside a body or query structure."""
    if isinstance(value, str):
        _template(value)
    elif isinstance(value, dict):
        for v in value.values():
            _templates(v)
    elif isinstance(value, list):
        for v in value:
            _templates(v)
    return value


class Param(_Strict):
    """A setting an admin gives once for the organisation (a Zendesk subdomain). It may go into a host name, so it
    must match `pattern`, which is anchored."""

    name: str = Field(pattern=NAME)
    title: str
    description: str = ""
    pattern: str = Field(description="the whole value must match this regular expression (anchored with ^ and $)")
    example: str = Field(description="a value that matches; the manifest's hosts are checked with it")
    required: bool = True

    @field_validator("pattern")
    @classmethod
    def _anchored(cls, v: str) -> str:
        if not (v.startswith("^") and v.endswith("$")):
            raise ValueError("a parameter's pattern must be anchored (start with ^ and end with $)")
        re.compile(v)
        return v

    @model_validator(mode="after")
    def _example_matches(self) -> Param:
        if not re.fullmatch(self.pattern, self.example):
            raise ValueError(f"parameter {self.name}: the example does not match the pattern")
        return self


class OAuth2(_Strict):
    """Authorization code with (by default) PKCE against endpoints the manifest names: business providers publish no
    discovery documents an MCP server would. An admin enters the client id and secret made at the provider."""

    type: Literal["oauth2"]
    issuer: str = Field(description="the provider's sign-in server, as admins' client credentials are keyed")
    authorize_url: str
    token_url: str
    old_token_urls: list[str] = Field(
        default_factory=list,
        description="addresses `token_url` had before (without settings in them): connections made then renew at "
        "`token_url` too",
    )
    revoke_url: str | None = None
    scopes: list[str] = Field(default_factory=list, description="asked for always; each action adds its own")
    scope_separator: str = " "
    pkce: bool = True
    send_resource: Literal[False] = False  # RFC 8707 is for MCP servers; no business provider takes it
    authorize_params: dict[str, str] = Field(default_factory=dict, description="e.g. Google's access_type=offline")
    token_auth: Literal["post", "basic"] = "post"  # client_secret_post or client_secret_basic
    token_types: list[str] = Field(default_factory=lambda: ["bearer"], description="token_type values accepted")
    help: str = ""  # where an admin makes the OAuth app

    @field_validator("authorize_url", "token_url", "revoke_url", "issuer")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v is not None:
            _template(v)
        return v


class ApiKey(_Strict):
    """A key (or personal access token) each person, or an admin for the service identity, pastes in. It goes in a
    header (by default `Authorization: Bearer <key>`); a query parameter only where the provider insists."""

    type: Literal["api_key"]
    header: str = "Authorization"
    prefix: str = "Bearer "
    query: str | None = Field(None, description="send the key as this query parameter instead of a header")
    help: str = ""


class Basic(_Strict):
    """A user name and password (or e-mail and API token, as Atlassian and Zendesk take) sent as HTTP Basic."""

    type: Literal["basic"]
    username_label: str = "User name"
    password_label: str = "Password"
    help: str = ""


Auth = Annotated[OAuth2 | ApiKey | Basic, Field(discriminator="type")]


class GraphQL(_Strict):
    query: str
    variables: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _parsed(self) -> GraphQL:
        _templates(self.variables)
        return self


class Request(_Strict):
    """One HTTP request. `path` is added to the manifest's `base_url`; `url` is a whole address instead (it must still
    be on an allowed host). Body and query values are templates; a value that is only `{{ args.x }}` keeps its type
    (a list stays a list) and is left out when `x` was not given."""

    method: METHODS = "GET"
    path: str | None = None
    url: str | None = None
    query: dict[str, Any] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = None
    body_type: Literal["json", "form"] = "json"
    graphql: GraphQL | None = None
    may_refuse: bool = Field(
        False,
        description="the app answers 401 here also to a key that works elsewhere (Twilio's account, to a Standard "
        "API key): the call fails, and the connection stays",
    )

    @model_validator(mode="after")
    def _where(self) -> Request:
        if (self.path is None) == (self.url is None):
            raise ValueError("a request names a path or a url, not both or neither")
        if self.path is not None and not self.path.startswith("/"):
            raise ValueError("a request's path starts with /")
        if self.graphql is not None and self.body is not None:
            raise ValueError("a GraphQL request has no other body")
        for v in (self.path, self.url, *self.headers.values()):
            if v is not None:
                _template(v)
        _templates(self.query)
        _templates(self.body)
        for name in self.headers:
            if name.lower() in ("authorization", "host", "cookie", "proxy-authorization"):
                raise ValueError(f"a request may not set the {name} header itself")
        return self


class Paginate(_Strict):
    """How to get the next page: a cursor from the answer (`cursor`), the whole address of the next page in the answer
    (`next_url`), the `Link: rel="next"` header (`link`), a page number (`page`) or an offset (`offset`). At most
    `max_pages` pages are read in one call; the result says when that stopped it."""

    style: Literal["cursor", "next_url", "link", "page", "offset"]
    cursor_path: str | None = Field(
        None, pattern=NEXT_PATH, description="the answer's cursor (or, with next_url, the next page's address)"
    )
    cursor_param: str | None = None
    cursor_in: Literal["query", "body", "variables"] = Field(
        "query", description="where the cursor is sent: the address, the JSON body, or the GraphQL variables"
    )
    cursor_query: str | None = Field(
        None, description="the value at cursor_path is an address: the cursor is this query parameter of it"
    )
    last_item_path: str | None = Field(
        None, pattern=PATH, description="the cursor is this field of the page's last item (Stripe's starting_after)"
    )
    more_path: str | None = Field(None, pattern=PATH, description="false here means this was the last page")
    page_param: str | None = Field(
        None, description="page and offset: the query parameter; without one, the request's templates use `page`"
    )
    page_size: int | None = Field(None, ge=1, description="page and offset: a page with fewer items is the last")
    start: int = 1
    max_pages: int = Field(5, ge=1, le=50)
    limit_arg: str | None = Field(
        None, pattern=NAME, description="actions: the argument that says how many items to return at most"
    )
    limit_default: int | None = Field(None, ge=1, description="how many when that argument is left out (no limit)")
    keep_body: bool = Field(
        False,
        description="actions: return the last page's whole answer with every page's items in it, instead of "
        "`{items, more}` (an answer whose other fields people read)",
    )

    @model_validator(mode="after")
    def _complete(self) -> Paginate:
        if self.style == "cursor" and not ((self.cursor_path or self.last_item_path) and self.cursor_param):
            raise ValueError("cursor pagination needs cursor_path (or last_item_path) and cursor_param")
        if self.style == "next_url" and not self.cursor_path:
            raise ValueError("next_url pagination needs cursor_path")
        if self.style == "page" and not self.page_param:
            raise ValueError("page pagination needs page_param")
        if self.style == "offset" and not (self.page_param or self.page_size):
            raise ValueError("offset pagination needs page_param (or page_size, with `page` in the request)")
        return self


class Output(_Strict):
    path: str | None = Field(None, pattern=PATH, description="the part of the answer to return")
    fields: list[str] | None = Field(None, description="keep only these keys (of the object, or of each item)")


class Action(_Strict):
    name: str = Field(pattern=NAME)
    title: str
    description: str
    effect: Literal["read", "write"]
    opt_in: bool = Field(
        False,
        description='offered to an agent only when its block lists it, not by a block that lists none ("every '
        'action"): for a write action added to a connector already in use, so an upgrade gives no agent a new power',
    )
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    request: Request
    output: Output = Output(path=None, fields=None)
    items_path: str | None = Field(None, pattern=PATH, description="with paginate: where each page's items are")
    paginate: Paginate | None = None
    scopes: list[str] = Field(default_factory=list)
    lookup: Request | None = Field(
        None,
        description="a GET made first, whose answer the request's templates read as `found` (the e-mail a reply "
        "answers); when it fails, the action's own request is not sent",
    )

    @field_validator("input_schema")
    @classmethod
    def _schema(cls, v: dict[str, Any]) -> dict[str, Any]:
        if v.get("type") != "object":
            raise ValueError("an action's input_schema is an object schema")
        try:
            Draft202012Validator.check_schema(v)
        except SchemaError as exc:
            raise ValueError(f"input_schema is not a valid JSON Schema: {exc.message}") from None
        return v

    @model_validator(mode="after")
    def _items(self) -> Action:
        if self.paginate is not None and self.paginate.keep_body and self.items_path is None:
            raise ValueError(f"action {self.name}: keep_body needs items_path")
        if self.paginate is not None and self.items_path is None and self.paginate.style != "link":
            raise ValueError(f"action {self.name}: paginate needs items_path")
        if self.lookup is not None and (self.lookup.method != "GET" or self.paginate is not None):
            raise ValueError(f"action {self.name}: lookup is one GET, before an action that is not a list")
        return self


class Cursor(_Strict):
    field: str = Field(pattern=PATH, description="the item field that only grows (a timestamp or an increasing id)")
    param: str = Field(description="sent as `cursor` to the request's templates")
    start_now: bool = Field(
        False,
        description="the first poll keeps the time it was made (`now`) as the cursor unless the app answers something "
        "newer: for an app whose list cannot be asked for its newest items, so the first poll asks only for what "
        "changed from now on (Asana's modified_since)",
    )
    exclusive: bool = Field(
        False,
        description="the app answers only what comes after the cursor, never items at it, though several can share "
        "it (Gmail's history): a poll cut among those goes back to the value before",
    )


class Own(_Strict):
    """How to tell what this connection wrote itself, so a workflow that answers where it listens does not start itself
    again and again: `path` of the answer to `request` is who the connection writes as, and an item with that value at
    `field` is not an event. Asked once a poll, only when an item has a value there."""

    request: Request
    path: str = Field(pattern=PATH)
    field: str = Field(pattern=PATH)


class Trigger(_Strict):
    """Polled: each poll asks for what changed after `cursor` (the largest `cursor.field` seen so far). A provider
    that says where to start next time (Gmail's `historyId`) names it with `next_cursor_path`: it is kept when every
    new item was returned, so the cursor moves on even when nothing happened.

    Items may share a cursor value (a timestamp): the ids already seen at it are kept beside it, so the request should
    ask for items at the cursor and after (`>=`), or the ones that appear there later are missed."""

    name: str = Field(pattern=NAME)
    title: str
    description: str
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    request: Request
    items_path: str | None = Field(None, pattern=PATH)
    id_path: str = Field(pattern=PATH)
    cursor: Cursor
    next_cursor_path: str | None = Field(None, pattern=PATH, description="the answer's own cursor for the next poll")
    sample: dict[str, Any] = Field(description="one item as the provider sends it, for mapping fields")
    paginate: Paginate | None = Field(None, description="how to read further pages of one poll")
    order: Literal["newest_first", "oldest_first"] | None = Field(
        None,
        description="how the app sorts its answer to a poll after the first (by the cursor's field): pages are read "
        "only as far as needed; without it, every page up to the cap",
    )
    exclude: dict[str, Any] = Field(
        default_factory=dict,
        description="items whose field (a dotted path) has this value are not events (Google Calendar's cancelled "
        "events, which a 'changed since' list includes)",
    )
    own: Own | None = Field(None, description="how to leave out what this connection wrote itself (Slack's bot_id)")
    scopes: list[str] = Field(default_factory=list)

    @field_validator("exclude")
    @classmethod
    def _paths(cls, v: dict[str, Any]) -> dict[str, Any]:
        for path in v:
            if not re.fullmatch(PATH, path):
                raise ValueError(f"exclude: {path!r} is not a dotted path")
        return v


class KnowledgeList(_Strict):
    """Everything a source holds now (its `args` are the source's settings), a page at a time: the next page is asked
    for with `cursor` (the answer's `next_cursor_path`). An item no longer listed was deleted; so is one whose
    `deleted_path` is true."""

    request: Request
    items_path: str | None = Field(None, pattern=PATH)
    id_path: str = Field(pattern=PATH)
    rev_path: str = Field(pattern=PATH, description="changes whenever the item does (a version or modified time)")
    title_path: str | None = Field(None, pattern=PATH)
    deleted_path: str | None = Field(None, pattern=PATH, description="true when the item was deleted")
    next_cursor_path: str | None = Field(None, pattern=PATH)
    size_path: str | None = Field(None, pattern=PATH, description="its size in bytes (one over the cap is not fetched)")
    mime_path: str | None = Field(None, pattern=PATH, description="its media type")
    url_path: str | None = Field(None, pattern=PATH, description="where people open it (search results cite it)")


class KnowledgeFetch(_Strict):
    """How an item's content is read. `follow_redirect`: the provider answers with a redirect to a short-lived,
    pre-signed download address (Microsoft Graph's `/content`); it is followed once, only to one of the connector's
    hosts, and sent without the connection's credential (the address carries its own)."""

    request: Request
    kind: Literal["bytes", "text", "html"] = "bytes"
    follow_redirect: bool = False
    content_path: str | None = Field(
        None,
        pattern=PATH,
        description="the answer is JSON and the content is the text at this path (Confluence's body.storage.value)",
    )

    @model_validator(mode="after")
    def _path_is_text(self) -> KnowledgeFetch:
        if self.content_path is not None and self.kind == "bytes":
            raise ValueError("a fetch's content_path gives text or html, not bytes")
        return self


class KnowledgeFolders(_Strict):
    """Items that are folders: not fetched, but listed in turn (with the source's settings and `arg` set to the
    folder's id), so a source follows a folder and the folders inside it."""

    path: str = Field(pattern=PATH, description="the item field that tells a folder (Drive's mimeType)")
    equals: str = Field(description="its value for a folder")
    arg: str = Field(pattern=NAME, description="the setting the folder's id is listed with")


class KnowledgePermissions(_Strict):
    """Who may read an item there (permission mirroring, COMP-8): asked once per item at each sync of a source that
    mirrors permissions (`item` is the listed item, `args` the source's settings). The answer, as the connector's
    `shape` hook reshapes it (kind `knowledge`, name `permissions`), lists principals at `principals_path`: `anyone`,
    `user:<address>`, `group:<id or address>` or `domain:<domain>` (`services/knowledge_acl.py`); anything else names
    no one."""

    request: Request
    principals_path: str = Field("principals", pattern=PATH)


class Knowledge(_Strict):
    config_schema: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}},
        description="a knowledge source's settings (the folder it follows), checked before they are saved",
    )
    browse: Request | None = Field(None, description="the folders under `args.path` (None: the top), to pick one")
    browse_items_path: str | None = Field(None, pattern=PATH)
    browse_id_path: str = Field("id", pattern=PATH)
    browse_title_path: str = Field("name", pattern=PATH)
    browse_path_pattern: str = Field(r"^[A-Za-z0-9_-]{1,200}$", description="what a folder id looks like")
    changes: KnowledgeList = Field(description="what the source holds now, a page at a time")
    fetch: KnowledgeFetch
    folders: KnowledgeFolders | None = None
    permissions: KnowledgePermissions | None = Field(None, description="who may read an item (permission mirroring)")
    scopes: list[str] = Field(default_factory=list)

    @field_validator("config_schema")
    @classmethod
    def _schema(cls, v: dict[str, Any]) -> dict[str, Any]:
        if v.get("type") != "object":
            raise ValueError("a knowledge source's config_schema is an object schema")
        try:
            Draft202012Validator.check_schema(v)
        except SchemaError as exc:
            raise ValueError(f"config_schema is not a valid JSON Schema: {exc.message}") from None
        return v

    @field_validator("browse_path_pattern")
    @classmethod
    def _anchored(cls, v: str) -> str:
        if not (v.startswith("^") and v.endswith("$")):
            raise ValueError("browse_path_pattern is anchored (^...$)")
        re.compile(v)
        return v


# an item field in a picker: a dotted path in which `*` stands for whichever key has something (a Notion page's title is
# the text of the one property of type title, under a name each database chooses)
ITEM_PATH = r"^([A-Za-z0-9_\-]+|\*)(\.([A-Za-z0-9_\-]+|\*))*$"
FIELD = r"^[A-Za-z_][A-Za-z0-9_]{0,63}$"


class PickerBrowse(_Strict):
    """Options that are folders: opened, they list what is inside them (`arg` of the list set to the folder's id)."""

    arg: str = Field(pattern=FIELD, description="the list's argument for the folder to look in")
    start: str | None = Field(None, description="its value for the top level (Google Drive's root); left out: none")
    path: str = Field(pattern=PATH, description="the item field that tells a folder")
    equals: str | None = Field(None, description="its value for a folder; left out: any value tells one")
    folders_only: bool = Field(False, description="the field takes a folder: other items are left out")


class Picker(_Strict):
    """How a field that takes the id of something in the app (a channel, a folder, a project) is chosen from a list
    instead: a list action, and which parts of its items are the value to fill in and the words to show."""

    title: str = Field(description="what is picked, as people say it: a channel")
    action: str = Field(pattern=NAME, description="what lists them: a read action, or one of the connector's `lists`")
    value: str = Field(pattern=ITEM_PATH)
    fill: str | None = Field(
        None,
        description="what is written in the field, a template over `value` (a sheet's name quoted, for a field that "
        "also takes a range); left out: the value itself",
    )
    label: str = Field(pattern=ITEM_PATH)
    detail: str | None = Field(None, pattern=ITEM_PATH, description="more words, to tell two of the same name apart")
    args: dict[str, Any] = Field(default_factory=dict, description="arguments the list is always asked with")
    search: str | None = Field(
        None, pattern=FIELD, description="the list's argument for typed words; left out: AgentCanvas looks for them in "
        "the first pages of the list")  # fmt: skip
    needs: list[str] = Field(
        default_factory=list,
        description="fields the list needs first (a channel's team), given to its arguments of the same name. One the "
        "action does not have is asked for with that field's own picker",
    )
    uses: list[str] = Field(default_factory=list, description="fields the list takes when they are filled in")
    only: dict[str, Any] = Field(
        default_factory=dict, description="items whose field (a dotted path) has this value; true: has any value"
    )
    browse: PickerBrowse | None = None
    sets: dict[str, str] = Field(
        default_factory=dict, description="other fields a choice fills in: name -> item path (a repository's owner)"
    )
    address: str | None = Field(
        None, max_length=300, description="a regular expression whose first group is the id in a pasted web address"
    )

    @field_validator("address")
    @classmethod
    def _one_group(cls, v: str | None) -> str | None:
        if v is not None and re.compile(v).groups < 1:
            raise ValueError("address has a group: the id")
        return v

    @field_validator("fill")
    @classmethod
    def _fill(cls, v: str | None) -> str | None:
        return v if v is None else _template(v)

    @field_validator("args")
    @classmethod
    def _args(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _templates(v)


class Manifest(_Strict):
    id: str = Field(pattern=ID)
    title: str
    description: str
    category: str
    icon: str = "plug"
    docs: str | None = None
    version: str = "1.0.0"
    auth: Auth
    params: list[Param] = Field(default_factory=list)
    base_url: str
    allowed_hosts: list[str] = Field(min_length=1)
    error_ok_path: str | None = Field(None, pattern=PATH, description="false here means the call failed (Slack's ok)")
    error_message_path: str | None = Field(None, pattern=PATH)
    error_path: str | None = Field(
        None,
        pattern=PATH,
        description="a non-empty value here means the call failed, whatever the status (GraphQL's errors)",
    )
    error_code_path: str | None = Field(
        None, pattern=PATH, description="where such an answer says which error it is, as a code (Slack's error)"
    )
    error_signin: list[str] = Field(
        default_factory=list,
        description="codes that refuse the token itself (Slack's token_revoked), as a 401 does elsewhere: it is "
        "renewed, or the connection asks to be made again",
    )
    error_unsure: list[str] = Field(
        default_factory=list,
        description="codes of failures that may come after the work was done, in part or whole (Slack's fatal_error); "
        "a write refused with any other code did nothing, so it may be tried again",
    )
    actions: list[Action] = Field(min_length=1)
    triggers: list[Trigger] = Field(default_factory=list)
    lists: list[Action] = Field(
        default_factory=list,
        description="read actions that only fill pickers: not offered to agents or as steps, so what those may do does "
        "not grow with them",
    )
    pickers: dict[str, Picker] = Field(default_factory=dict)
    options_from: dict[str, str] = Field(
        default_factory=dict,
        description="field -> the picker it is chosen with, for every action and trigger that has the field, or "
        "`<action>.<field>` for one of them",
    )
    typed: dict[str, str] = Field(
        default_factory=dict,
        description="fields that look like an id but have no picker, with why, in words for the person filling them in "
        "(field, or `<action>.<field>`)",
    )
    knowledge: Knowledge | None = None
    hooks: list[Literal["after_connect", "build_body", "sign", "shape"]] = Field(default_factory=list)
    test: str = Field(description="a read action that checks a connection works")

    @model_validator(mode="after")
    def _consistent(self) -> Manifest:
        names = [a.name for a in self.actions]
        if len(set(names)) != len(names):
            raise ValueError("action names repeat")
        if len({t.name for t in self.triggers}) != len(self.triggers):
            raise ValueError("trigger names repeat")
        test = self.action(self.test)
        if test is None or test.effect != "read":
            raise ValueError(f"test names '{self.test}', which is not a read action of this connector")
        if len({p.name for p in self.params}) != len(self.params):
            raise ValueError("parameter names repeat")
        self._pickers()
        _template(self.base_url)
        example = {p.name: p.example for p in self.params}
        for pattern in self.allowed_hosts:
            host = render_plain(pattern, params=example)
            if not HOST.match(host):
                raise ValueError(f"allowed host {pattern!r} is not a host name (or *.domain)")
        base = urlsplit(render_plain(self.base_url, params=example))
        if base.scheme != "https" or not host_allowed(base.hostname or "", self.allowed_hosts, example):
            raise ValueError("base_url must be an https address on an allowed host")
        if isinstance(self.auth, OAuth2):
            for u in (self.auth.authorize_url, self.auth.token_url, self.auth.revoke_url, self.auth.issuer):
                if u is not None and urlsplit(render_plain(u, params=example)).scheme != "https":
                    raise ValueError("the sign-in addresses must be https")
        return self

    def _pickers(self) -> None:
        names = [a.name for a in [*self.actions, *self.lists]]
        if len(set(names)) != len(names):
            raise ValueError("a list has the name of an action or another list")
        for act in self.lists:
            if act.effect != "read":
                raise ValueError(f"list '{act.name}' is not a read")
        for name, p in self.pickers.items():
            act = self.listing(p.action)
            if act is None or act.effect != "read":
                raise ValueError(f"picker '{name}' names '{p.action}', which is not a read action or list here")
            takes = set(act.input_schema.get("properties") or {})
            given = {*p.args, *p.needs, *p.uses, *([p.search] if p.search else []),
                     *([p.browse.arg] if p.browse else [])}  # fmt: skip
            if given - takes:
                raise ValueError(f"picker '{name}': '{p.action}' takes no {', '.join(sorted(given - takes))}")
        fields: dict[str, set[str]] = {
            a.name: set(a.input_schema.get("properties") or {}) for a in [*self.actions, *self.triggers]
        }
        every = set().union(*fields.values()) | {n for p in self.pickers.values() for n in p.needs}
        for where, picker in [*self.options_from.items(), *((w, "") for w in self.typed)]:
            owner, _, field = where.rpartition(".")
            if field not in (fields.get(owner, set()) if owner else every):
                raise ValueError(f"'{where}' is not a field of this connector")
            if picker and picker not in self.pickers:
                raise ValueError(f"'{where}' names the picker '{picker}', which is not there")
        for name, p in self.pickers.items():
            for need in p.needs:
                if need not in self.options_from:
                    raise ValueError(f"picker '{name}' needs '{need}', which has no picker of its own")

    def listing(self, name: str) -> Action | None:
        """The read action or list a picker names."""
        return next((a for a in [*self.actions, *self.lists] if a.name == name), None)

    def picker_of(self, owner: str, field: str) -> Picker | None:
        """The picker of a field of the action or trigger `owner`."""
        name = self.options_from.get(f"{owner}.{field}") or self.options_from.get(field)
        return self.pickers.get(name) if name else None

    def picking(self, act: Action | Trigger) -> dict[str, dict[str, Any]]:
        """How each field of an action or trigger that takes the id of something is filled in, for its form: with a
        picker (`title`, whether it can search or open folders, what it needs first and fills in), or typed, and why."""
        out: dict[str, dict[str, Any]] = {}
        for field in act.input_schema.get("properties") or {}:
            p = self.picker_of(act.name, field)
            if p is not None:
                out[field] = {
                    "title": p.title, "needs": list(p.needs), "sets": sorted(p.sets), "folders": p.browse is not None,
                    "address": p.address,
                }  # fmt: skip
            elif why := self.typed.get(f"{act.name}.{field}") or self.typed.get(field):
                out[field] = {"typed": why}
        return out

    def action(self, name: str) -> Action | None:
        return next((a for a in self.actions if a.name == name), None)

    def trigger(self, name: str) -> Trigger | None:
        return next((t for t in self.triggers if t.name == name), None)

    def scopes(self) -> list[str]:
        """Every scope the connector asks for at sign-in: its own, and each action's, trigger's and knowledge's."""
        if not isinstance(self.auth, OAuth2):
            return []
        found = [*self.auth.scopes, *(s for a in self.actions for s in a.scopes)]
        found += [s for t in self.triggers for s in t.scopes]
        found += [s for a in self.lists for s in a.scopes]
        found += self.knowledge.scopes if self.knowledge else []
        return list(dict.fromkeys(found))

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "description": self.description, "category": self.category,
            "icon": self.icon, "docs": self.docs, "auth": self.auth.type,
            "actions": [{"name": a.name, "title": a.title, "effect": a.effect} for a in self.actions],
            "triggers": [{"name": t.name, "title": t.title} for t in self.triggers],
            "knowledge": self.knowledge is not None,
        }  # fmt: skip


def render_plain(source: str, **names: Any) -> str:
    from agentcanvas.expr import render_template

    return render_template(source, {}, **names)


def host_allowed(host: str, patterns: list[str], params: dict[str, Any]) -> bool:
    """Whether `host` is one of the manifest's hosts (`*.example.com`: any subdomain, not the domain itself)."""
    host = host.rstrip(".").lower()
    for pattern in patterns:
        p = render_plain(pattern, params=params).lower()
        if p.startswith("*."):
            if host.endswith(p[1:]) and host != p[2:]:
                return True
        elif host == p:
            return True
    return False


def parse(data: dict[str, Any]) -> Manifest:
    """A manifest from JSON, or 422 saying what is wrong with it."""
    try:
        return Manifest.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise InvalidInput(f"connector manifest: {where}: {first['msg']}") from None


def json_schema() -> dict[str, Any]:
    """What `registry/connectors/schema.json` holds (tests keep the file in step)."""
    schema = Manifest.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "AgentCanvas business connector manifest"
    return schema


@cache
def builtin() -> dict[str, Manifest]:
    """The connectors shipped in `registry/connectors/`, by id."""
    from agentcanvas.registry import load_connector_manifests

    out: dict[str, Manifest] = {}
    for name, data in load_connector_manifests().items():
        m = parse(data)
        if m.id != name:
            raise ValueError(f"registry/connectors/{name}.json declares id {m.id!r}")
        out[m.id] = m
    return out


def get(connector_id: str, custom: dict[str, Any] | None = None) -> Manifest:
    """A built-in connector, or an organisation's own manifest (`org_connector.manifest`) for an id no built-in has."""
    found = builtin().get(connector_id)
    if found is not None:
        return found
    if custom is not None:
        return parse(custom)
    raise NotFound(f"no connector '{connector_id}'")


if __name__ == "__main__":  # pragma: no cover - `python -m agentcanvas.connectors.manifest` rewrites schema.json
    from agentcanvas.registry import HERE

    (HERE / "connectors" / "schema.json").write_text(json.dumps(json_schema(), indent=2) + "\n")
