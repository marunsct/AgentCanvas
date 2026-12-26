"""Making a business connector's requests: render the manifest's templates, refuse any host the manifest does not
list, sign the request with the connection of whoever the call acts for, and read the answer.

Every request goes through the pinned HTTP client (`adapters/langchain/pinned.py`): the address checked is the address
connected to, so DNS cannot swap in a private or cloud metadata address (public addresses only on the hosted edition
and where the operator says so, `connectors.public_only`; never a metadata address on the others). Redirects are not
followed, but for a knowledge fetch that asks (`KnowledgeFetch.follow_redirect`): one, to the connector's own hosts,
without the credential. An answer is read up to `MAX_BYTES`. A 401 renews the OAuth token once (across replicas, under
the connection's row lock); 429 (and 503 for reads) waits as `Retry-After` says, up to `MAX_WAIT_S`, at most `RETRIES`
times.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, quote, urljoin, urlsplit

import httpx
from jsonschema import Draft202012Validator

from agentcanvas.connectors import hooks
from agentcanvas.connectors.manifest import (
    Action,
    KnowledgeFetch,
    Manifest,
    Output,
    Paginate,
    Request,
    Trigger,
    host_allowed,
)
from agentcanvas.errors import InvalidInput, TooManyRequests, UpstreamError
from agentcanvas.expr import ExpressionError, render_template
from agentcanvas.log import get_logger

log = get_logger(__name__)

MAX_BYTES = 5_000_000  # an answer larger than this is refused
MAX_WAIT_S = 30.0  # a Retry-After longer than this is not waited for: the call fails and says when to try again
RETRIES = 2  # waits after 429 (or 503 for a read) before giving up
_REF = re.compile(r"^\{\{\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*)\s*\}\}$")
_MISSING = object()
# failures that come once the request is on its way: the app may have carried it out
AFTER_SENDING = (httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.WriteError, httpx.CloseError,
                 httpx.RemoteProtocolError)  # fmt: skip


class ConnectorError(UpstreamError):
    """The provider refused or failed a call (its status is kept for the caller), or answered something unusable.
    `sent`: False when the provider did nothing (it refused the call, or never got it), None when it is not known.
    `passing`: whether the same call may work a moment later (the provider was down), so a step's retries try it."""

    def __init__(
        self, detail: str, provider_status: int | None = None, *, sent: bool | None = None, passing: bool | None = None
    ):  # fmt: skip
        super().__init__(detail)
        self.provider_status = provider_status
        self.sent = sent
        self.passing = passing if passing is not None else (provider_status or 0) >= 500 or provider_status == 408


class RateLimited(TooManyRequests):
    def __init__(self, detail: str, retry_after: float | None):
        super().__init__(detail)
        self.retry_after = retry_after
        self.passing = retry_after is None or retry_after <= MAX_WAIT_S


def _default_client(public_only: bool, timeout: float) -> httpx.AsyncClient:
    from agentcanvas.adapters.langchain.pinned import no_metadata_async_client, public_async_client

    make = public_async_client if public_only else no_metadata_async_client
    return make(timeout=timeout, follow_redirects=False)


# the HTTP client for connectors' requests; tests substitute one that reaches a fake provider
client_factory: Callable[[bool, float], httpx.AsyncClient] = _default_client
sleep: Callable[[float], Awaitable[None]] = asyncio.sleep  # tests substitute one that does not wait


# --- templates and answers ------------------------------------------------------------------------------------------


def pick(value: Any, path: str | None) -> Any:
    """`value` at a dotted path (`a.b.0.c`); None where it is missing."""
    if not path:
        return value
    if isinstance(value, dict) and path in value:  # a key with a dot in it: `@odata.nextLink`
        return value[path]
    for part in path.split("."):
        if isinstance(value, dict):
            value = value.get(part)
        elif isinstance(value, list) and part.isdecimal() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def _lookup(names: dict[str, Any], path: str) -> Any:
    value: Any = names
    for part in path.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return _MISSING
    return value


def render(source: str, names: dict[str, Any]) -> str:
    try:
        return render_template(source, {}, **names)
    except ExpressionError as exc:
        raise InvalidInput(f"connector request: {exc}") from None


def fill(value: Any, names: dict[str, Any]) -> Any:
    """A body or query with its templates rendered. A string that is only `{{ a.b }}` becomes that value with its
    type, and is left out (with its key) when it is not there: an optional argument nobody gave."""
    if isinstance(value, str):
        m = _REF.match(value)
        return _lookup(names, m.group(1)) if m else render(value, names)
    if isinstance(value, dict):
        out = {k: fill(v, names) for k, v in value.items()}
        return {k: v for k, v in out.items() if v is not _MISSING}
    if isinstance(value, list):
        return [v for v in (fill(x, names) for x in value) if v is not _MISSING]
    return value


def _quoted(value: Any) -> Any:
    """Every scalar percent-encoded, for a path: `a/../b` cannot climb out of its segment."""
    if isinstance(value, dict):
        return {k: _quoted(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_quoted(v) for v in value]
    if value is None:
        return None
    return quote(str(value), safe="")


def _reasons(body: dict[str, Any]) -> list[str]:
    """What an error's answer says beside its message: the fields that are wrong and why (GitHub's `errors`, Zendesk's
    `details`, ServiceNow's `error.detail`, Linear's text for people)."""
    inner = body.get("error")
    out: list[str] = []
    if isinstance(inner, dict) and isinstance(inner.get("detail"), str):
        out.append(inner["detail"])
    listed = body.get("errors")
    for e in listed[:3] if isinstance(listed, list) else []:
        if isinstance(e, str):
            out.append(e)
        elif isinstance(e, dict):
            shown = pick(e, "extensions.userPresentableMessage")
            why = next((str(v) for v in (shown, e.get("message"), e.get("code")) if v), "")
            where = e.get("field")
            out.append(f"{where}: {why}" if isinstance(where, str) and where not in why else why)
    details = body.get("details")
    for name, found in list(details.items())[:3] if isinstance(details, dict) else []:
        first = found[0] if isinstance(found, list) and found else found
        why = (first.get("description") or first.get("error")) if isinstance(first, dict) else first
        if isinstance(why, str):
            out.append(why if str(name).lower() in why.lower() else f"{name}: {why}")
    return [r for r in out if r]


def _page_title(text: str) -> str:
    """An error page's title: its HTML says nothing to a person (a proxy's 502)."""
    if not re.match(r"\s*<(!doctype|html)", text, re.I):
        return text
    m = re.search(r"<title[^>]*>([^<]*)", text, re.I)
    return m.group(1).strip() if m else ""


def _detail(body: Any, text: str) -> str:
    """A provider's own words about an error, short; never anything we sent."""
    found: Any = None
    if isinstance(body, list) and body and isinstance(body[0], dict):  # Salesforce: [{"message", "errorCode"}]
        body = body[0]
    if isinstance(body, dict):
        for key in ("message", "error_description", "description", "error", "errorMessage", "detail", "title"):
            if isinstance(body.get(key), (str, dict)):
                found = body[key]
                break
        if found is None and isinstance(body.get("errors"), list) and body["errors"]:
            first = body["errors"][0]
            found = first.get("message", first) if isinstance(first, dict) else first
        if found is None and isinstance(body.get("errorMessages"), list) and body["errorMessages"]:
            found = body["errorMessages"][0]  # Jira
        if found is None and isinstance(body.get("errors"), dict) and body["errors"]:
            found = "; ".join(f"{k}: {v}" for k, v in list(body["errors"].items())[:3])  # Jira's field errors
        if isinstance(found, dict):
            found = found.get("message") or found.get("code")
        said = str(found or "")
        more = [r for r in dict.fromkeys(_reasons(body)) if r not in said]
        found = f"{said} ({'; '.join(more)})" if said and more else said or "; ".join(more)
    elif text:
        found = _page_title(text)
    return f": {str(found)[:300]}" if found else ""


def _shape(value: Any, output: Output) -> Any:
    value = pick(value, output.path)
    if output.fields is not None:
        keep = output.fields
        if isinstance(value, list):
            value = [{k: i[k] for k in keep if k in i} if isinstance(i, dict) else i for i in value]
        elif isinstance(value, dict):
            value = {k: value[k] for k in keep if k in value}
    return value


def _with(body: Any, path: str, items: list[Any]) -> Any:
    """`body` with the list at `path` replaced by `items`."""
    if not path or not isinstance(body, dict):
        return items
    head, _, rest = path.partition(".")
    return {**body, head: _with(body.get(head) or {}, rest, items) if rest else items}


def as_result(value: Any) -> dict[str, Any]:
    """An action's result is always an object: a list comes back as `items`, anything else as `value`."""
    if isinstance(value, dict):
        return value
    if isinstance(value, list):
        return {"items": value}
    return {"value": value}


def _next_link(header: str | None) -> str | None:
    """The `rel="next"` address of a Link header (RFC 8288), as GitHub sends it."""
    for part in (header or "").split(","):
        m = re.match(r"\s*<([^>]+)>\s*;(.*)", part)
        if m and re.search(r'rel="?([^"]*\s)?next(\s[^"]*)?"?', m.group(2)):
            return m.group(1)
    return None


def _order(value: Any) -> tuple[int, float, str]:
    """A cursor value's place: numbers as numbers (Slack's `ts`), anything else as text (ISO times)."""
    try:
        return (0, float(value), "")
    except (TypeError, ValueError):
        return (1, 0.0, str(value))


def check_args(action: Action | Trigger, args: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(args, dict):
        raise InvalidInput(f"{action.name}: the arguments are an object")
    error = next(iter(Draft202012Validator(action.input_schema).iter_errors(args)), None)
    if error is not None:
        where = ".".join(str(p) for p in error.absolute_path)
        raise InvalidInput(f"{action.name}: {where + ': ' if where else ''}{error.message[:300]}")
    return args


# --- one connector's requests ---------------------------------------------------------------------------------------


@dataclass
class Credential:
    """What signs a connector's requests: an OAuth access token, an API key, or `user:password` for Basic."""

    kind: str  # oauth2 | api_key | basic
    secret: str
    renew: Callable[[str], Awaitable[str]] | None = None  # async (the refused secret) -> a fresh one
    values: dict[str, Any] = field(default_factory=dict)  # what after_connect kept: templates' `connection`


@dataclass
class Raw:
    """A body sent as these bytes with this content type, as a `build_body` hook makes it (a multipart upload)."""

    content: bytes
    content_type: str


@dataclass
class Spec:
    method: str
    url: str
    query: dict[str, Any]
    headers: dict[str, str]
    body: Any
    body_type: str
    may_refuse: bool = False  # a 401 here says nothing about the key (Request.may_refuse)


@dataclass
class Answer:
    status: int
    headers: httpx.Headers
    content: bytes
    json: Any


@dataclass
class Page:
    """One page of a list: its items, the whole answer (as the `shape` hook gives it), whether it was the last."""

    items: list[Any]
    body: Any
    last: bool


@dataclass
class Polled:
    """What a poll found: `items` ({"id", "cursor", "data"} each, oldest first), and the place to go on from next time
    (`cursor`, and the ids already taken at it, `seen`)."""

    items: list[dict[str, Any]] = field(default_factory=list)
    cursor: Any = None
    seen: list[str] = field(default_factory=list)
    note: str | None = None  # items that could not be read, in words (more pages than one poll reads)
    start: Any = None  # where the poll started from, and the ids taken there before it
    before: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list, repr=False)  # every new item, those left for later too
    exclusive: bool = False

    def place(self, n: int) -> tuple[Any, list[str]]:
        """(cursor, seen) to go on from when only the first `n` items were dealt with."""
        done = self.rows[:n]
        if not done:
            return self.start, self.before
        at = done[-1]["cursor"]
        if self.exclusive and n < len(self.rows) and _order(self.rows[n]["cursor"]) == _order(at):
            # the app never answers items at the cursor again: go on from the value before, remembering what was taken
            earlier = [r["cursor"] for r in done if _order(r["cursor"]) < _order(at)]
            at = earlier[-1] if earlier else self.start
        if at is None:
            return None, [*self.before, *(r["id"] for r in done)]
        kept = self.before if self.start is not None and _order(self.start) == _order(at) else []
        return at, [*kept, *(r["id"] for r in done if _order(r["cursor"]) >= _order(at))]


@dataclass
class Calls:
    """Requests for one connector and one connection, through one HTTP client."""

    manifest: Manifest
    params: dict[str, Any]
    credential: Credential | None
    client: httpx.AsyncClient | None = None

    def names(self, **extra: Any) -> dict[str, Any]:
        values = self.credential.values if self.credential else {}
        now = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        names = {"params": self.params, "connection": values, "args": {}, "cursor": None, "item": {}, "now": now,
                 "page": 0, "found": None}  # fmt: skip
        return {**names, **extra}

    def check_url(self, url: str) -> str:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or parts.username or parts.password or parts.port not in (None, 443):
            raise InvalidInput(f"connector {self.manifest.id} may call https addresses only (not {url[:100]})")
        if not host_allowed(host, self.manifest.allowed_hosts, self.params):
            raise InvalidInput(f"connector {self.manifest.id} may not call {host or url[:100]}: not one of its hosts")
        return url

    def build(
        self, req: Request, names: dict[str, Any], *, url: str | None = None, query: dict[str, Any] | None = None,
        action: str | None = None,
    ) -> Spec:  # fmt: skip
        if url is None:
            quoted = {k: (v if k == "params" else _quoted(v)) for k, v in names.items()}
            if req.url is not None:
                url = render(req.url, quoted)
            else:
                url = render(self.manifest.base_url, names).rstrip("/") + render(req.path or "/", quoted)
            if any(part in (".", "..") for part in url.partition("?")[0].split("/")):  # quoting leaves dots as they are
                raise InvalidInput("connector request: '.' and '..' cannot be part of its address")
            q = {k: v for k, v in fill(req.query, names).items() if v is not None and v != ""}
        else:
            q = {}  # a next-page address carries its own query
        self.check_url(url)
        q.update(query or {})
        headers = {k: render(v, names) for k, v in req.headers.items()}
        if req.graphql is not None:
            body: Any = {"query": req.graphql.query, "variables": fill(req.graphql.variables, names)}
        else:
            body = fill(req.body, names) if req.body is not None else None
        if action is not None and (build_body := hooks.get(self.manifest, "build_body")) is not None:
            body = build_body(action, names.get("args") or {}, body)
        return Spec(req.method, url, q, headers, body, req.body_type, req.may_refuse)

    def preview(self, spec: Spec) -> dict[str, Any]:
        """What would be sent, with the credential left out."""
        headers = dict(spec.headers)
        auth = self.manifest.auth
        query = dict(spec.query)
        if auth.type == "api_key" and auth.query:
            query[auth.query] = "<your key>"
        elif auth.type == "api_key":
            headers[auth.header] = f"{auth.prefix}<your key>"
        else:
            headers["Authorization"] = "Bearer <your token>" if auth.type == "oauth2" else "Basic <your password>"
        body = spec.body
        if isinstance(body, Raw):
            body = f"<{len(body.content)} bytes of {body.content_type}>"
        return {"method": spec.method, "url": spec.url, "query": query, "headers": headers, "body": body}

    def _sign(self, headers: dict[str, str], query: dict[str, Any], secret: str) -> None:
        auth = self.manifest.auth
        if auth.type == "oauth2":
            headers["Authorization"] = f"Bearer {secret}"
        elif auth.type == "basic":
            headers["Authorization"] = "Basic " + base64.b64encode(secret.encode()).decode()
        elif auth.query:
            query[auth.query] = secret
        else:
            headers[auth.header] = f"{auth.prefix}{secret}"

    async def send(
        self, spec: Spec, *, retry_503: bool = False, max_bytes: int | None = None, signed: bool = True
    ) -> Answer:
        """Send `spec` signed with the connection's credential (`signed=False`: a pre-signed address, sent bare)."""
        assert self.client is not None and self.credential is not None
        limit = MAX_BYTES if max_bytes is None else max_bytes
        cred = self.credential
        secret, renewed, waited = cred.secret, False, 0
        host = urlsplit(spec.url).hostname
        sign = hooks.get(self.manifest, "sign") if signed else None
        while True:
            headers = {"Accept": "application/json", "User-Agent": "AgentCanvas", **spec.headers}
            query = dict(spec.query)
            if signed:
                self._sign(headers, query, secret)
            kw: dict[str, Any] = {}
            if isinstance(spec.body, Raw):
                kw["content"] = spec.body.content
                headers["Content-Type"] = spec.body.content_type
            elif spec.body is not None:
                kw["json" if spec.body_type == "json" else "data"] = spec.body
            request = self.client.build_request(spec.method, spec.url, params=query or None, headers=headers, **kw)
            if sign is not None:
                sign(request, secret)
            try:
                r = await self.client.send(request, stream=True)
                try:
                    content = bytearray()
                    async for chunk in r.aiter_bytes():
                        content += chunk
                        if len(content) > limit:
                            raise ConnectorError(f"{host} sent more than {limit / 1_000_000:g} MB; refused")
                finally:
                    await r.aclose()
            except (httpx.HTTPError, OSError) as exc:
                raise self._no_answer(host or "", exc, write=not retry_503) from None
            signed_out = r.status_code == 401 or self._signed_out(r.status_code, bytes(content))
            if signed_out and signed and cred.renew is not None and not renewed and not spec.may_refuse:
                secret, renewed = await cred.renew(secret), True
                cred.secret = secret
                continue
            wait = _retry_after(r.headers.get("retry-after"))
            again = waited < RETRIES and (wait is None or wait <= MAX_WAIT_S)
            # a 503 that stays (or comes for a write, which may have been done) is the provider's error, given below
            if r.status_code == 429 or (r.status_code == 503 and retry_503 and again):
                if not again:
                    raise RateLimited(
                        f"{self.manifest.title} is limiting requests ({r.status_code}); try again"
                        + (f" in {int(wait)} seconds" if wait else " later"),
                        wait,
                    )
                await sleep(wait if wait is not None else 2.0**waited)
                waited += 1
                continue
            body: Any = None
            try:
                body = httpx.Response(200, content=bytes(content)).json() if content else None
            except ValueError:
                body = None
            return Answer(r.status_code, r.headers, bytes(content), body)

    def _signed_out(self, status: int, content: bytes) -> bool:
        """Whether an answer without a 401 refuses the token all the same (Slack: 200 with `token_revoked`)."""
        if not self.manifest.error_signin or not self.manifest.error_code_path or status not in (200, 400):
            return False
        try:
            body = httpx.Response(200, content=content).json()
        except ValueError:
            return False
        return pick(body, self.manifest.error_code_path) in self.manifest.error_signin

    def _refused(self, ans: Answer) -> bool | None:
        """`ConnectorError.sent` of an error in an answer that says 200: refused, so nothing was done, unless its code
        says otherwise or part of the work came back beside it (GraphQL's `data`)."""
        done = pick(ans.json, "data")
        part = any(v is not None for v in done.values()) if isinstance(done, dict) else False
        return (
            None
            if part or pick(ans.json, self.manifest.error_code_path or "-") in self.manifest.error_unsure
            else False
        )

    def _no_answer(self, host: str, exc: Exception, *, write: bool) -> ConnectorError:
        """The failure of a call nothing came back for: never reached the app, or sent and not answered."""
        if not isinstance(exc, AFTER_SENDING):
            return ConnectorError(
                f"cannot reach {host}: {type(exc).__name__}: {str(exc)[:200]}", sent=False, passing=True
            )
        said = "gave no answer in time" if isinstance(exc, httpx.TimeoutException) else "broke off before it answered"
        doubt = f": it may have been done, so look in {self.manifest.title} before you try again" if write else ""
        return ConnectorError(f"{host} {said} ({type(exc).__name__}){doubt}", passing=True)

    def parse(self, ans: Answer) -> Any:
        title = self.manifest.title
        if 300 <= ans.status < 400:
            raise ConnectorError(f"{title} answered {ans.status} (a redirect, which is not followed)", ans.status)
        if ans.status >= 400:
            text = ans.content[:300].decode("utf-8", errors="replace") if ans.json is None else ""
            nothing = ans.status < 500 and ans.status != 408  # refused: it did nothing
            raise ConnectorError(f"{title} answered {ans.status}{_detail(ans.json, text)}", ans.status,
                                 sent=False if nothing else None)  # fmt: skip
        if self.manifest.error_path and pick(ans.json, self.manifest.error_path):  # GraphQL: 200 with `errors`
            found = pick(ans.json, self.manifest.error_path)
            raise ConnectorError(f"{title} refused the call{_detail({'errors': found}, '')}", ans.status,
                                 sent=self._refused(ans))  # fmt: skip
        if self.manifest.error_ok_path and pick(ans.json, self.manifest.error_ok_path) is False:
            why = pick(ans.json, self.manifest.error_message_path) if self.manifest.error_message_path else None
            raise ConnectorError(f"{title} refused the call{': ' + str(why)[:300] if why else ''}", ans.status,
                                 sent=self._refused(ans))  # fmt: skip
        if ans.json is None and ans.content and _is_text(ans.headers.get("content-type", "")):
            return ans.content.decode("utf-8", errors="replace")  # an exported document, a CSV: its text
        return ans.json

    def shaped(self, kind: str, name: str, body: Any) -> Any:
        """The answer as the connector's `shape` hook reshapes it, if it has one."""
        hook = hooks.get(self.manifest, "shape")
        return body if hook is None else hook(kind, name, body)

    # --- what callers do -------------------------------------------------------------------------------------------

    async def action(self, act: Action, args: dict[str, Any], max_items: int | None = None) -> dict[str, Any]:
        names = self.names(args=args)
        if act.lookup is not None:
            try:
                found = self.parse(await self.send(self.build(act.lookup, names), retry_503=True))
            except ConnectorError as exc:
                exc.sent = False  # it only read what the action needs to know: the action itself was not asked for
                raise
            if not isinstance(found, dict):
                raise ConnectorError(f"{self.manifest.title} did not say what '{act.title}' needs to know first",
                                     sent=False)  # fmt: skip
            names["found"] = found
        if act.paginate is None:  # a 503 may have done a write: only a read is sent again
            spec = self.build(act.request, names, action=act.name)
            body = self.parse(await self.send(spec, retry_503=act.effect == "read"))
            return as_result(_shape(self.shaped("action", act.name, body), act.output))
        return await self._list(act, act.paginate, names, max_items)

    async def _list(
        self, act: Action, pg: Paginate, names: dict[str, Any], max_items: int | None
    ) -> dict[str, Any]:  # fmt: skip
        """A list action's items, page after page: up to the number asked for, and at most `max_pages` pages. `more`
        says that items were left, and `note` that the page cap is why."""
        asked = names["args"].get(pg.limit_arg) if pg.limit_arg else None
        if not isinstance(asked, int):
            asked = pg.limit_default
        limits = [n for n in (asked, max_items) if n is not None]
        limit = min(limits) if limits else None
        names = {**names, "args": dict(names["args"])}
        items: list[Any] = []
        page: Page | None = None
        pages = 0
        async for page in self._pages(act.request, pg, names, act.items_path, action=act.name):
            items += page.items
            pages += 1
            if limit is not None and len(items) >= limit:
                break
            if pg.style == "cursor" and pg.limit_arg and isinstance(names["args"].get(pg.limit_arg), int) and limit:
                # the next page only brings what is missing: a cursor handed back then goes on after the last item
                names["args"][pg.limit_arg] = limit - len(items)
        assert page is not None
        cut = limit is not None and len(items) > limit
        more = cut or not page.last
        capped = more and not cut and (limit is None or len(items) < limit)
        found = _shape(
            items[:limit] if cut else items, Output(path=None, fields=None if pg.keep_body else act.output.fields)
        )
        if pg.keep_body:
            result = as_result(_shape(_with(page.body, act.items_path or "", found), act.output))
            if more:
                result.setdefault("more", True)
        else:
            result = {"items": found, "more": more}
        if capped:
            result["note"] = (
                f"stopped after {pages} pages ({len(items)} items), the most one call reads: there are more"
            )
        return result

    async def _pages(
        self, request: Request, pg: Paginate, names: dict[str, Any], items_path: str | None, *, kind: str = "action",
        action: str | None = None, name: str | None = None,
    ) -> AsyncIterator[Page]:  # fmt: skip
        """Each page of a list, at most `max_pages`; the caller stops when it has enough. The page after the first is
        asked for with what the answer gave (its cursor, an address, a count), on the connector's hosts only."""
        cursor: Any = None
        url: str | None = None
        count = pg.start
        for n in range(pg.max_pages):
            query: dict[str, Any] = {}
            if pg.style in ("page", "offset") and pg.page_param:
                query[pg.page_param] = count
            elif pg.style == "cursor" and cursor and pg.cursor_in == "query":
                query[pg.cursor_param or ""] = cursor
            page_names = {**names, "page": count if pg.style in ("page", "offset") else n}
            spec = self.build(request, page_names, url=url, query=query, action=action)
            if pg.style == "cursor" and cursor and pg.cursor_in != "query":
                body = dict(spec.body or {})
                if pg.cursor_in == "variables":
                    body["variables"] = {**(body.get("variables") or {}), pg.cursor_param or "": cursor}
                else:
                    body[pg.cursor_param or ""] = cursor
                spec.body = body
            ans = await self.send(spec, retry_503=True)
            raw = self.parse(ans)
            following = pick(raw, pg.cursor_path) if pg.cursor_path else None  # before a shape hook drops it
            body = self.shaped(kind, action or name or "", raw)
            got = pick(body, items_path)
            if not isinstance(got, list):
                raise ConnectorError(f"{self.manifest.title}'s answer has no list of items where expected")
            if pg.style == "link":
                url = _next_link(ans.headers.get("link"))
                last = url is None
            elif pg.style == "next_url":
                url = urljoin(spec.url, str(following)) if following else None
                last = url is None
            elif pg.style == "cursor":
                if pg.last_item_path:
                    following = pick(got[-1], pg.last_item_path) if got else None
                elif pg.cursor_query and following:
                    following = (parse_qs(urlsplit(str(following)).query).get(pg.cursor_query) or [None])[0]
                last = not following or following == cursor
                cursor = following
            else:
                count = count + 1 if pg.style == "page" else count + len(got)
                last = not got or (pg.page_size is not None and len(got) < pg.page_size)
            if pg.more_path and not pick(raw, pg.more_path):
                last = True
            yield Page(got, body, last)
            if last:
                return

    async def poll(
        self, trigger: Trigger, inputs: dict[str, Any], cursor: Any, max_items: int, *,
        seen: list[str] | None = None, primed: bool = False,
    ) -> Polled:  # fmt: skip
        """New items since `cursor`, oldest first, at most `max_items` (the rest come next time), and the place to go
        on from. The first poll (no cursor, not `primed`) returns what is there now, and the cursor past all of it
        (not only past the first `max_items`): the caller notes the place and fires nothing, so what was there is
        never an event. `primed` without a cursor: the app had nothing before, so everything there is new.

        Several items can have the cursor's own value (a timestamp): `seen` holds the ids already taken there, so one
        that appears at it later is new and none comes twice. None (a place kept before ids were): whatever is at the
        cursor now counts as seen, once."""
        names = self.names(args=inputs, cursor=cursor)
        first = cursor is None and not primed
        rows: dict[str, dict[str, Any]] = {}
        known = set(seen or [])
        at_cursor: list[str] = []  # what is at the cursor now, for a place kept without ids
        given: Any = None
        last, pages = True, 0
        left_out: list[tuple[Any, str]] = []  # (cursor, id) of what this connection wrote itself: read, not an event
        mine: list[Any] = []

        async def take(page: Page) -> bool:
            """Keep a page's new items; whether an item from before the cursor was among them."""
            older = False
            own = trigger.own
            for item in page.items:
                key, ident = pick(item, trigger.cursor.field), pick(item, trigger.id_path)
                if ident is None or key is None:
                    continue
                ident = str(ident)
                if cursor is not None and _order(key) < _order(cursor):
                    older = True
                    continue
                if cursor is not None and seen is None and _order(key) == _order(cursor):
                    at_cursor.append(ident)
                    continue
                if ident in known or ident in rows:
                    continue
                if any(pick(item, path) == value for path, value in trigger.exclude.items()):
                    continue
                if own is not None and (by := pick(item, own.field)) is not None:
                    if not mine:
                        answer = self.parse(await self.send(self.build(own.request, names), retry_503=True))
                        mine.append(pick(answer, own.path))
                    if by in mine:
                        left_out.append((key, ident))
                        continue
                rows[ident] = {"id": ident, "cursor": key, "data": item}
            return older

        if trigger.paginate is None or first:  # the first poll only looks for the newest: one page
            spec = self.build(trigger.request, names)
            body = self.shaped("trigger", trigger.name, self.parse(await self.send(spec, retry_503=True)))
            found = pick(body, trigger.items_path)
            if not isinstance(found, list):
                raise ConnectorError(f"{self.manifest.title}'s answer has no list of items where expected")
            await take(Page(found, body, True))
            given = pick(body, trigger.next_cursor_path) if trigger.next_cursor_path else None
        else:
            order = trigger.order if cursor is not None else None
            async for page in self._pages(trigger.request, trigger.paginate, names, trigger.items_path,
                                          kind="trigger", name=trigger.name):  # fmt: skip
                older = await take(page)
                last, pages = page.last, pages + 1
                given = pick(page.body, trigger.next_cursor_path) if trigger.next_cursor_path else None
                if order == "newest_first" and older:
                    last = True  # the rest was there before
                    break
                if order == "oldest_first" and len(rows) > max_items:
                    break  # enough for this poll: the next one goes on from here
        new = sorted(rows.values(), key=lambda r: _order(r["cursor"]))
        newest = max((c for c, _ in left_out), key=_order, default=None)
        if first:  # start after everything there is now
            ends = [r["cursor"] for r in new] + [c for c in (given, newest) if c not in (None, "")]
            if trigger.cursor.start_now:  # never from before this first poll: the app's own "start here next time"
                ends.append(names["now"])  # may be older (Google Calendar: when the calendar last changed)
            end = max(ends, key=_order) if ends else None
            read = [(r["cursor"], r["id"]) for r in new] + left_out
            there = [ident for at, ident in read if _order(at) == _order(end)]
            return Polled(new[:max_items], end, there)
        out = Polled(new[:max_items], cursor, list(dict.fromkeys([*(seen or []), *at_cursor])), start=cursor,
                     before=list(dict.fromkeys([*(seen or []), *at_cursor])), rows=new,
                     exclusive=trigger.cursor.exclusive)  # fmt: skip
        out.cursor, out.seen = out.place(len(out.items))
        complete = last and len(new) <= max_items
        if complete and given not in (None, "") and (out.cursor is None or _order(given) >= _order(out.cursor)):
            if out.cursor is None or _order(given) > _order(out.cursor):  # the app's own "start here next time"
                out.seen = [r["id"] for r in new if _order(r["cursor"]) == _order(given)]
            out.cursor = given
        if complete and newest is not None and (out.cursor is None or _order(newest) >= _order(out.cursor)):
            if out.cursor is None or _order(newest) > _order(out.cursor):  # its own writes are not read again
                out.cursor, out.seen = newest, []
            out.seen = [*out.seen, *(ident for at, ident in left_out if _order(at) == _order(newest))]
        if not last and not (trigger.order == "oldest_first" and cursor is not None and new):
            out.note = f"{self.manifest.title} had more new items than one check reads ({pages} pages): " + (
                "nothing new was found in them" if not new else "the oldest of them were not read"
            )
        return out

    async def fetch(
        self, fetch: KnowledgeFetch, config: dict[str, Any], item: dict[str, Any], max_bytes: int | None = None
    ) -> Answer:
        spec = self.build(fetch.request, self.names(args=config, item=item))
        ans = await self.send(spec, retry_503=True, max_bytes=max_bytes)
        if fetch.follow_redirect and ans.status in (301, 302, 303, 307, 308) and ans.headers.get("location"):
            where = self.check_url(str(httpx.URL(spec.url).join(ans.headers["location"])))
            ans = await self.send(Spec("GET", where, {}, {}, None, "json"), retry_503=True, max_bytes=max_bytes,
                                  signed=False)  # fmt: skip
        if ans.status >= 300:
            self.parse(ans)
        return ans


def _is_text(content_type: str) -> bool:
    kind = content_type.split(";")[0].strip().lower()
    return kind.startswith("text/") or kind in ("application/csv", "application/xml", "application/x-yaml")


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        from email.utils import parsedate_to_datetime

        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        return max(0.0, (when - datetime.now(UTC)).total_seconds())


@contextlib.asynccontextmanager
async def opened(
    manifest: Manifest, params: dict[str, Any], credential: Credential, *, public_only: bool, timeout: float
) -> AsyncIterator[Calls]:
    async with client_factory(public_only, timeout) as client:
        yield Calls(manifest, params, credential, client)
