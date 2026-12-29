"""Picking what is inside an app (FIX-10): the channels, folders, sheets or projects a field that takes an id may
have, so nobody looks an id up in the app's address bar. A connector's manifest names the list each field is chosen
from (`options_from`, `pickers`); this asks the app for one page of it.

The list is read as every other call of the connector is: with the connection of whoever asks (or, for admins, the
organisation's), on the connector's own hosts, through the same pinned client. Only what a person needs to choose
comes back: an id, a name, a word more, and what choosing it fills in beside. Where the app cannot search a list, the
first pages of it are read and searched here.

A page's `cursor` is sealed with the organisation's key and says what it continues, so it only continues that: a next
page's address or token cannot be swapped for another."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from cryptography.fernet import InvalidToken

from agentcanvas import connectors, schema_check
from agentcanvas.connectors.executor import Calls, ConnectorError, _next_link, check_args, opened, pick, render
from agentcanvas.connectors.manifest import Action, Manifest, Picker
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.services import oauth

MAX_TEXT = 300  # characters of a name or detail given back
SEARCH_PAGES = 5  # pages read here for typed words, where the app has no search of its own
ENOUGH = 30  # matches after which such a search stops
NEXT = "@odata.nextLink"  # Microsoft Graph gives the next page's whole address in the answer


@dataclass
class Option:
    id: str
    label: str
    detail: str | None = None
    folder: bool = False  # it can be opened: ask again with `folder` set to its id
    pickable: bool = True  # false: a folder shown only to be opened, in a list of files
    sets: dict[str, str] = field(default_factory=dict)


@dataclass
class Found:
    options: list[Option] = field(default_factory=list)
    cursor: str | None = None  # the next page's
    needs: list[dict[str, str]] = field(default_factory=list)  # fields to fill in first: {field, title}


def first(value: Any, path: str | None) -> Any:
    """`value` at a dotted path where `*` is the first key or item that has something further on."""
    if path is None:
        return None
    head, _, rest = path.partition(".")
    if head == "*":
        inside = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
        for v in inside:
            found = first(v, rest) if rest else v
            if found not in (None, ""):
                return found
        return None
    value = pick(value, head)
    return first(value, rest) if rest else value


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value)).strip()
    return text[:MAX_TEXT] or None


def _is(item: Any, path: str, wanted: Any) -> bool:
    found = pick(item, path)
    return found is not None if wanted is True and not isinstance(found, bool) else found == wanted


def _option(p: Picker, item: Any) -> Option | None:
    ident = first(item, p.value)
    if not isinstance(item, dict) or ident is None or isinstance(ident, (dict, list, bool)):
        return None
    if not all(_is(item, path, wanted) for path, wanted in p.only.items()):
        return None
    folder = False
    if p.browse is not None:
        folder = _is(item, p.browse.path, True if p.browse.equals is None else p.browse.equals)
        if p.browse.folders_only and not folder:
            return None
    detail = _text(first(item, p.detail))
    label = _text(first(item, p.label))
    sets = {name: _text(first(item, path)) for name, path in p.sets.items()}
    return Option(
        id=render(p.fill, {"value": str(ident)}) if p.fill else str(ident),
        label=label or detail or str(ident),
        detail=detail if label else None,
        folder=folder,
        pickable=p.browse is None or p.browse.folders_only or not folder,
        sets={k: v for k, v in sets.items() if v},
    )


def picker_for(m: Manifest, owner: str, name: str) -> Picker:
    """The picker of a field of the action or trigger `owner`, or of a field another picker of it needs (the site of
    a document library, which the action itself does not take)."""
    act = m.action(owner) or m.trigger(owner)
    if act is None:
        raise NotFound(f"{m.title} has no action or trigger '{owner[:100]}'")
    p = m.picker_of(owner, name)
    if p is None or (name not in (act.input_schema.get("properties") or {}) and not _needed(m, owner, name)):
        raise InvalidInput(f"{m.title}: '{name[:100]}' has no list to choose from: type it")
    return p


def _needed(m: Manifest, owner: str, name: str) -> bool:
    act = m.action(owner) or m.trigger(owner)
    seen: set[str] = set()
    todo = list((act.input_schema.get("properties") or {}) if act else {})
    while todo:
        p = m.picker_of(owner, todo.pop())
        for need in p.needs if p else []:
            if need not in seen:
                seen.add(need)
                todo.append(need)
    return name in seen


def _given(values: dict[str, Any], name: str) -> Any:
    """A field's value as it can be used now: not one left empty, nor a template only a run fills in."""
    v = values.get(name)
    if isinstance(v, str):
        v = v.strip()
        return None if not v or "{{" in v or "{%" in v else v
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _typed(act: Action, name: str, value: Any) -> Any:
    schema = (act.input_schema.get("properties") or {}).get(name) or {}
    if schema.get("type") == "integer" and isinstance(value, str) and re.fullmatch(r"\d{1,18}", value):
        return int(value)
    return value if isinstance(value, str) or schema.get("type") in ("integer", "number") else str(value)


def _words(act: Action, name: str, search: str) -> str:
    """Typed words as the list takes them: what its pattern does not allow (a quote, say) becomes a space."""
    pattern = ((act.input_schema.get("properties") or {}).get(name) or {}).get("pattern")
    if pattern and not schema_check.fits(pattern, search):
        search = re.sub(r"[^\w\s.@#-]+", " ", search).strip()
    return search


async def options(
    connector_id: str, owner: str, name: str, *, values: dict[str, Any] | None = None, search: str | None = None,
    folder: str | None = None, cursor: str | None = None, identity: str = "starter", connection: str | None = None,
) -> Found:  # fmt: skip
    """One page of what the field `name` of the action or trigger `owner` may be, for whoever the caller acts as."""
    org_id, _ = oauth.whom()
    m, params = await connectors.setup(org_id, connector_id)
    p = picker_for(m, owner, name)
    act = m.listing(p.action)
    assert act is not None  # the manifest was checked
    values = values or {}
    missing = [n for n in p.needs if _given(values, n) is None]
    if missing:
        return Found(needs=[{"field": n, "title": q.title if (q := m.picker_of(owner, n)) else n} for n in missing])
    calls = Calls(m, params, None)
    names = calls.names()
    args = {k: render(v, names) if isinstance(v, str) else v for k, v in p.args.items()}
    args |= {n: _typed(act, n, v) for n in [*p.needs, *p.uses] if (v := _given(values, n)) is not None}
    search = " ".join((search or "").split())[:200]
    here = search if search and p.search is None else ""  # words looked for on this server
    if search and p.search is not None and (words := _words(act, p.search, search)):
        args[p.search] = words
    elif p.browse is not None and (inside := folder or p.browse.start):
        args[p.browse.arg] = inside
    check_args(act, args)
    who = "|".join([*await connectors.whose(identity, m, connection), connection or ""])
    fixed = {k: v for k, v in args.items() if k not in p.args or v == p.args[k]}  # not the time of this request
    same = hashlib.sha256(json.dumps([m.id, owner, name, who, fixed, here], sort_keys=True).encode()).hexdigest()
    rt = connectors._runtime()
    async with rt.db.sessionmaker() as s:
        seal = await rt.keyring.cipher(s, org_id)
    at: dict[str, Any] = {}
    if cursor:
        try:
            at = json.loads(seal.decrypt(cursor))
        except (InvalidToken, ValueError):
            at = {}
        if at.get("same") != same:
            raise InvalidInput("this list has changed: open it again")
    cred = await connectors.credential(m, identity, connection)
    out: list[Option] = []
    seen: set[str] = set()
    async with opened(m, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        for _ in range(SEARCH_PAGES if here else 1):
            items, at = await _page(calls, act, args, at)
            for item in items:
                o = _option(p, item)
                if o is None or o.id in seen or (here and here.lower() not in f"{o.label} {o.detail or ''}".lower()):
                    continue
                seen.add(o.id)
                out.append(o)
            if not at or len(out) >= ENOUGH:
                break
    nxt = seal.encrypt(json.dumps({**at, "same": same}).encode()).decode() if at else None
    return Found(out, nxt)


async def _page(
    calls: Calls, act: Action, args: dict[str, Any], at: dict[str, Any]
) -> tuple[list[Any], dict[str, Any]]:
    """One page of a list, and where the next one is ({}: this was the last)."""
    pg = act.paginate
    names = calls.names(args=args, cursor=at.get("cursor"))
    if names["cursor"] is None:
        names.pop("cursor")  # a body that names it leaves it out of the first page's request
    extra: dict[str, Any] = {}
    if pg is not None and pg.style == "cursor" and at.get("cursor") and act.request.method != "POST":
        extra[pg.cursor_param or ""] = at["cursor"]
    elif pg is not None and pg.style in ("page", "offset"):
        extra[pg.page_param or ""] = at.get("page", pg.start)
    spec = calls.build(act.request, names, url=at.get("url"), query=extra, action=act.name)
    ans = await calls.send(spec, retry_503=True)
    body = calls.shaped("action", act.name, calls.parse(ans))
    items = pick(body, act.items_path or act.output.path)
    if not isinstance(items, list):
        raise ConnectorError(f"{calls.manifest.title}'s answer has no list of items where expected")
    if isinstance(body, dict) and isinstance(body.get(NEXT), str):
        return items, {"url": body[NEXT]}  # `build` checks its host, as it does every address
    if pg is None or not items:
        return items, {}
    if pg.style == "cursor":
        nxt = pick(body, pg.cursor_path)
        return items, {"cursor": nxt} if nxt else {}
    if pg.style == "link":
        link = _next_link(ans.headers.get("link"))
        return items, {"url": link} if link else {}
    if pg.style == "page":
        return items, {"page": at.get("page", pg.start) + 1}
    return items, {"page": at.get("page", pg.start) + len(items)}
