"""The MCP registry browser (COMP-2): remote MCP servers from the public registry, one click from the editor.

The server fetches the registry (`AGENTCANVAS_MCP_REGISTRY_URL`, its `GET /v0/servers` API) and keeps each page for
ten minutes, so browsers never talk to it and a busy editor does not hammer it. Only what an App connector block can
use is listed: the latest version of servers with a remote **streamable HTTP** address (SSE-only servers, packages
that start a program, and templated addresses are left out).

Registry entries are written by anyone, so every entry is treated as hostile: names, texts and headers are checked and
cut to size, an address must be https (http only for the machine itself) with no user name or password in it, and the
hosted edition lists only servers whose address names no private or local host. An entry is never added by itself:
a builder picks it, sees who published it and where it points, and the block it becomes is an ordinary App
connector, checked like any other (the organisation's approved connectors, E099; the tools it offers are pinned when
publishing).

What an organisation sees follows `mcp_registry` (server setting, narrowed per organisation, services/org_settings.py)
and its approved connectors (validation/allow_lists.py): `open` lists every server and says of each whether the
approved connectors allow it; `approved` lists only those; `off` lists none.
"""

from __future__ import annotations

import ipaddress
import json
import re
import time
import unicodedata
from collections.abc import Callable
from typing import Any, Literal
from urllib.parse import urlencode, urlsplit

import httpx
from pydantic import BaseModel, Field

from agentcanvas.errors import InvalidInput, UpstreamError
from agentcanvas.registry import load_gallery
from agentcanvas.services import oauth
from agentcanvas.validation import allow_lists

Mode = Literal["off", "approved", "open"]
PAGE_SIZE = 30
CACHE_TTL_S = 600.0
CACHE_ENTRIES = 256
MAX_BODY = 2_000_000
MAX_SERVERS = 100  # from one page of the registry, whatever it sent
MAX_HEADERS = 8
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,99}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
HEADER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")
# headers the HTTP client sets itself: a registry entry must not ask a builder to fill them
RESERVED_HEADERS = {"host", "content-length", "content-type", "accept", "connection", "transfer-encoding", "cookie"}
OFFICIAL = "io.modelcontextprotocol.registry/official"


def _default_client(public_only: bool) -> httpx.AsyncClient:
    if public_only:  # the hosted edition: the registry and every server probed must be public addresses
        from agentcanvas.adapters.langchain.pinned import public_async_client

        return public_async_client(timeout=10, follow_redirects=False)
    from agentcanvas.adapters.langchain.pinned import no_metadata_async_client  # never the metadata address

    return no_metadata_async_client(timeout=10, follow_redirects=False)


# the HTTP client for the registry and for probing a server; tests substitute one that reaches a fake registry
client_factory: Callable[[bool], httpx.AsyncClient] = _default_client


class RegistryHeader(BaseModel):
    name: str
    description: str = ""
    required: bool = False
    secret: bool = Field(default=False, description="its value is a credential: store it as a project secret")


class RegistryServer(BaseModel):
    name: str = Field(description="the registry name, e.g. com.example/crm (its namespace is the publisher)")
    title: str
    description: str
    version: str
    publisher: str = Field(description="the namespace the registry checked the publisher owns, e.g. com.example")
    own_domain: bool = Field(
        description="the address is on the publisher's own domain (com.example -> *.example.com), not elsewhere"
    )
    url: str = Field(description="the streamable HTTP address the App connector block connects to")
    host: str
    headers: list[RegistryHeader] = Field(default_factory=list, description="headers the server says it needs")
    repository: str | None = None
    website: str | None = None
    deprecated: bool = False
    gallery_id: str | None = Field(
        default=None, description="the curated gallery's entry for the same host, when there is one"
    )
    approved: bool = Field(default=True, description="the organisation's approved connectors allow it (E099 otherwise)")


class RegistryPage(BaseModel):
    mode: Mode = Field(description="who may browse here: open, approved (only what is approved) or off")
    reason: str | None = Field(default=None, description="why nothing is listed, when the browser is off")
    source: str | None = Field(default=None, description="the registry's host")
    servers: list[RegistryServer] = Field(default_factory=list)
    next_cursor: str | None = None
    policy: Literal["warn", "block"] = Field(
        default="block", description="what a server the approved connectors do not allow gets at run start"
    )


class Probe(BaseModel):
    auth: Literal["none", "oauth", "header"] = Field(
        description="none: it answers without credentials; oauth: each person signs in (Connect); header: it wants "
        "a key in a header"
    )
    headers: list[str] = Field(default_factory=list, description="the headers to fill when auth is header")
    issuer: str | None = Field(default=None, description="the sign-in server, when auth is oauth")
    client: Literal["automatic", "admin"] | None = Field(
        default=None,
        description="oauth: automatic = AgentCanvas registers itself; admin = an admin enters an OAuth app's client "
        "id and secret in Settings > My app sign-ins first",
    )
    note: str = ""


# --- reading the registry -------------------------------------------------------------------------------------------


def _text(value: Any, limit: int) -> str:
    """A registry string as it may be shown: control and format characters out (no bidi tricks), cut to `limit`."""
    if not isinstance(value, str):
        return ""
    clean = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in value)
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _link(value: Any) -> str | None:
    """A web page an entry links to (its repository, its website): https only, else nothing."""
    if not isinstance(value, str) or len(value) > 500:
        return None
    parts = urlsplit(value)
    return value if parts.scheme == "https" and parts.hostname and not parts.username and not parts.password else None


def _private_host(host: str) -> bool:
    """A host the hosted edition must not list: an IP literal that is not public, or a local-only name."""
    try:
        from agentcanvas.security.addresses import is_public

        return not is_public(ipaddress.ip_address(host))
    except ValueError:
        pass
    name = host.rstrip(".").lower()
    return "." not in name or name == "localhost" or name.endswith((".localhost", ".local", ".internal", ".lan"))


def server_url(value: Any, *, public_only: bool) -> str | None:
    """A remote address an App connector may use, as connections key it, or None when it is not one."""
    if not isinstance(value, str) or not value or len(value) > 2048 or "{" in value or "}" in value:
        return None  # templated addresses ({tenant}) need values the registry does not give
    try:
        url = oauth.canonical(value)  # https (http only for the machine itself), no user name, password or fragment
    except (InvalidInput, ValueError):
        return None
    parts = urlsplit(url)
    if parts.username or parts.password or not parts.hostname:
        return None
    if public_only and (parts.scheme != "https" or _private_host(parts.hostname)):
        return None
    return url


def _headers(remote: dict[str, Any]) -> list[RegistryHeader] | None:
    """The headers a remote declares; None when one of them is unusable (the entry is left out)."""
    raw = remote.get("headers") or []
    if not isinstance(raw, list) or len(raw) > MAX_HEADERS:
        return None
    out: list[RegistryHeader] = []
    for h in raw:
        if not isinstance(h, dict) or not isinstance(h.get("name"), str) or not HEADER.match(h["name"]):
            return None
        if h["name"].lower() in RESERVED_HEADERS:
            return None
        out.append(RegistryHeader(
            name=h["name"], description=_text(h.get("description"), 300), required=h.get("isRequired") is True,
            secret=h.get("isSecret") is True,
        ))  # fmt: skip
    return out


def _own_domain(publisher: str, host: str) -> bool:
    """com.example.mcp -> mcp.example.com: is `host` that domain or under it? (io.github.* never is: anyone has one.)"""
    labels = [p for p in publisher.lower().split(".") if p]
    if len(labels) < 2 or labels[:2] == ["io", "github"]:
        return False
    domain = ".".join(reversed(labels))
    return host == domain or host.endswith("." + domain)


def _obj(value: Any) -> dict[str, Any]:
    """`value` if it is a JSON object, else an empty one (a registry entry may hold anything anywhere)."""
    return value if isinstance(value, dict) else {}


def _gallery_by_host() -> dict[str, str]:
    out: dict[str, str] = {}
    for c in load_gallery()["connectors"]:
        url = c["config"].get("url")
        if c["config"].get("transport", "http") != "stdio" and isinstance(url, str):
            host = (urlsplit(url).hostname or "").lower()
            out.setdefault(host, c["id"])
    return out


def parse(body: Any, *, public_only: bool) -> tuple[list[RegistryServer], str | None]:
    """The usable servers of one registry page and the cursor of the next; anything malformed is left out."""
    if not isinstance(body, dict):
        raise UpstreamError("the MCP registry sent something that is not a list of servers")
    entries = body.get("servers")
    if not isinstance(entries, list):
        raise UpstreamError("the MCP registry sent something that is not a list of servers")
    meta = _obj(body.get("metadata"))
    cursor = meta.get("nextCursor", meta.get("next_cursor"))
    cursor = cursor if isinstance(cursor, str) and 0 < len(cursor) <= 500 else None
    gallery = _gallery_by_host()
    out: list[RegistryServer] = []
    seen: set[str] = set()
    for entry in entries[:MAX_SERVERS]:
        if not isinstance(entry, dict):
            continue
        server = _obj(entry["server"]) if "server" in entry else _obj(entry)  # else the older, flat shape
        official = _obj(_obj(entry.get("_meta")).get(OFFICIAL) or _obj(server.get("_meta")).get(OFFICIAL))
        status = official.get("status", server.get("status", "active"))
        if status not in ("active", "deprecated") or official.get("isLatest") is False:
            continue
        name = server.get("name")
        if not isinstance(name, str) or not NAME.match(name) or name in seen:
            continue
        remotes = server.get("remotes")
        if not isinstance(remotes, list):
            continue
        chosen: tuple[str, list[RegistryHeader]] | None = None
        for remote in remotes:
            if not isinstance(remote, dict) or remote.get("type") != "streamable-http":
                continue
            url = server_url(remote.get("url"), public_only=public_only)
            headers = _headers(remote)
            if url is not None and headers is not None:
                chosen = (url, headers)
                break
        if chosen is None:
            continue
        url, headers = chosen
        publisher = name.split("/", 1)[0]
        host = (urlsplit(url).hostname or "").lower()
        repo = _obj(server.get("repository"))
        seen.add(name)
        out.append(RegistryServer(
            name=name, title=_text(server.get("title"), 80) or name.split("/", 1)[1],
            description=_text(server.get("description"), 400), version=_text(server.get("version"), 40),
            publisher=publisher, own_domain=_own_domain(publisher, host), url=url, host=host, headers=headers,
            repository=_link(repo.get("url")), website=_link(server.get("websiteUrl")),
            deprecated=status == "deprecated", gallery_id=gallery.get(host),
        ))  # fmt: skip
    return out, cursor


_cache: dict[tuple[str, str, str, bool], tuple[float, list[RegistryServer], str | None]] = {}


def forget() -> None:
    """Drop every cached page (tests; an operator who changed the registry restarts anyway)."""
    _cache.clear()


async def fetch(
    base_url: str, search: str = "", cursor: str = "", *, public_only: bool, clock: Callable[[], float] = time.monotonic
) -> tuple[list[RegistryServer], str | None]:
    """One page of the registry's servers (cached ten minutes per search and cursor)."""
    key = (base_url, search, cursor, public_only)
    now = clock()
    hit = _cache.get(key)
    if hit is not None and hit[0] > now:
        return hit[1], hit[2]
    base = base_url.rstrip("/")
    try:
        oauth.secure_url(base, "the MCP registry address")
    except InvalidInput as exc:
        raise UpstreamError(f"the MCP registry address is not usable: {exc}") from None
    query = {"limit": str(PAGE_SIZE), "version": "latest"}
    if search:
        query["search"] = search
    if cursor:
        query["cursor"] = cursor
    url = f"{base}/v0/servers?{urlencode(query)}"
    what = urlsplit(base).hostname or "the MCP registry"
    try:
        async with client_factory(public_only) as client:
            r = await client.get(url, headers={"Accept": "application/json"})
    except (httpx.HTTPError, OSError) as exc:
        raise UpstreamError(f"cannot reach the MCP registry ({what}): {type(exc).__name__}") from None
    if r.status_code >= 400:
        raise UpstreamError(f"the MCP registry ({what}) answered {r.status_code}")
    if len(r.content) > MAX_BODY:
        raise UpstreamError(f"the MCP registry ({what}) sent an unreasonably large answer")
    try:
        body = r.json()
    except ValueError:
        raise UpstreamError(f"the MCP registry ({what}) did not answer with JSON") from None
    servers, next_cursor = parse(body, public_only=public_only)
    if len(_cache) >= CACHE_ENTRIES:
        for k in [k for k, v in _cache.items() if v[0] <= now] or list(_cache)[: CACHE_ENTRIES // 4]:
            _cache.pop(k, None)
    _cache[key] = (now + CACHE_TTL_S, servers, next_cursor)
    return servers, next_cursor


def judge(servers: list[RegistryServer], lists: allow_lists.AllowLists, mode: Mode) -> list[RegistryServer]:
    """Each server with whether the approved connectors allow it; in `approved` mode only those."""
    out = []
    for s in servers:
        names = allow_lists.connector_names({"transport": "http", "url": s.url})
        ok = allow_lists.connector_approved(names, lists.connectors)
        if mode == "approved" and not (lists.connectors and ok):
            continue
        out.append(s.model_copy(update={"approved": ok}))
    return out


# --- probing one server ---------------------------------------------------------------------------------------------


PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}


def _streams(r: httpx.Response) -> bool:
    return r.headers.get("content-type", "").lower().startswith("text/event-stream")


async def _json_rpc(r: httpx.Response) -> bool:
    """Whether the answer is a JSON-RPC message, an error included ("no valid session", "method not found")."""
    body = bytearray()
    async for piece in r.aiter_bytes():
        body += piece
        if len(body) > 64 * 1024:
            return False
    try:
        message = json.loads(body)
    except ValueError:
        return False
    return isinstance(message, dict) and message.get("jsonrpc") == "2.0"


async def probe(url: str, *, public_only: bool) -> Probe:
    """How a remote MCP server wants to be signed in to: none, a sign-in per person (OAuth), or a key in a header."""
    checked = server_url(url, public_only=public_only)
    if checked is None:
        raise InvalidInput("the address must be an https address of an MCP server (no {placeholders})")
    host = urlsplit(checked).hostname
    accept = {"Accept": "text/event-stream, application/json"}
    try:
        async with client_factory(public_only) as client:
            # a server opens an event stream or, when it offers none, answers 405 (MCP Streamable HTTP)
            async with client.stream("GET", checked, headers=accept) as r:
                known = r.status_code in (401, 403, 405) or (r.is_success and _streams(r))
            if not known:  # some answer a GET otherwise: a ping needs no session and changes nothing
                async with client.stream("POST", checked, headers=accept, json=PING) as r:
                    known = r.status_code in (401, 403) or (r.is_success and _streams(r)) or await _json_rpc(r)
    except (httpx.HTTPError, OSError) as exc:
        raise UpstreamError(f"cannot reach {host}: {type(exc).__name__}") from None
    if not known:
        raise UpstreamError(f"{host} has no MCP server at this address: it answered HTTP {r.status_code}")
    if r.status_code not in (401, 403):
        return Probe(auth="none", note="it answered without credentials")
    challenge = r.headers.get("www-authenticate", "")
    if r.status_code == 401 and challenge.lower().startswith("bearer"):
        try:
            found = await oauth.discover(checked, public_only=public_only)
        except (UpstreamError, InvalidInput) as exc:
            return Probe(auth="header", headers=["Authorization"], note=f"no usable sign-in: {exc}"[:300])
        automatic = bool(found.registration_endpoint) or found.cimd
        return Probe(
            auth="oauth", issuer=found.issuer, client="automatic" if automatic else "admin",
            note="each person signs in with Connect" if automatic else
            "an admin enters this app's OAuth client in Settings > My app sign-ins before anyone can connect",
        )  # fmt: skip
    return Probe(auth="header", headers=["Authorization"], note="it wants a key")
