"""The connection under the generated operations (hand-written; `_sync.py` and `_async.py` are generated).

The API's conventions (docs/user-guide/api.md), done here once for every operation:

- **Credentials.** `Authorization: Bearer <token>`: a personal API token (`act_…`), a service account's (`acs_…`), a
  deployment key, or the identity provider's access token; or a function that answers one, asked before each try, for
  a token that is renewed. `X-Org-Id` when the client is made for one organisation.
- **Retries.** A request that was not done is sent again: a 429 (after `Retry-After`), a 409 `idempotency-key-in-use`,
  and a connection that never reached the server. A 502, 503 or 504, or a connection lost after sending, is sent again
  only when that is safe: a GET, PUT or DELETE, or a request with an `Idempotency-Key`.
- **Timeouts.** An answer is waited for `timeout` seconds (the client's, 30 by default), longer for an operation the
  server holds while it works (a run waited for, test cases, a publish: the generator's HOLDS), and exactly as long
  as the call's own `timeout=` when it has one.
- **Idempotency keys.** Every request that creates, starts or releases something (a project, a run, a publish…) carries
  an `Idempotency-Key`: the caller's, or a new UUID. Its retries carry the same key, so the server does it once; a retry
  that finds the first request still being done waits for that one's answer.
- **Rate limits.** `client.rate_limit` is the last answer's `RateLimit-Limit`, `-Remaining` and `-Reset`.
- **Errors.** An error answer is an RFC 9457 problem document; it is raised as `ApiError`.
- **Pages.** `iter_…` methods read a list a page at a time, by `X-Next-Cursor` or `next_cursor`.
- **Events.** Streaming routes answer an `EventStream` of server-sent `Event`s.
"""

from __future__ import annotations

import asyncio
import email.utils
import inspect
import json
import os
import random
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Self, cast
from urllib.parse import quote

import httpx

from ._version import __version__

DEFAULT_TIMEOUT = 30.0
IDEMPOTENT = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})
SAFE_TO_REPEAT = frozenset({502, 503, 504})
Token = str | Callable[[], str]
AsyncToken = str | Callable[[], str | Awaitable[str]]
KEY_IN_USE = "idempotency-key-in-use"
IN_USE_WAIT = 660.0  # a request lost with its server frees its key after 10 minutes: a retry then does it
STREAM_QUIET = 30.0  # a stream says something at least every 15 seconds: never cut before this much silence
IN_USE_POLL = 5.0  # between looks at whether the first request is done


@dataclass(frozen=True)
class RateLimit:
    """Where the caller stands against a rate limit, from an answer's `RateLimit-*` headers."""

    limit: int | None
    remaining: int | None
    reset: int | None  # seconds until the window ends

    @classmethod
    def from_headers(cls, headers: Mapping[str, str]) -> RateLimit | None:
        values = [_int(headers.get(f"ratelimit-{k}")) for k in ("limit", "remaining", "reset")]
        return cls(*values) if any(v is not None for v in values) else None


@dataclass(frozen=True)
class Retry:
    """How a request that was not done is sent again."""

    attempts: int = 3  # retries after the first try (0: never)
    backoff: float = 0.5  # the first wait without a Retry-After, in seconds; doubled each time, with jitter
    max_backoff: float = 8.0
    max_wait: float = 60.0  # the longest Retry-After waited for; a longer one raises the error instead
    # how long a retry waits for the first request with its Idempotency-Key, in seconds (None: as long as the operation
    # may take, at least 11 minutes); the 409 is raised after that
    max_in_use: float | None = None


class ApiError(Exception):
    """An error answer: its status and its RFC 9457 problem document (`type`, `title`, `detail`, `errors`)."""

    def __init__(self, status: int, problem: dict[str, Any], headers: Mapping[str, str] | None = None):
        self.status = status
        self.problem = problem
        self.type: str = str(problem.get("type") or "about:blank")
        self.title: str = str(problem.get("title") or "")
        self.detail: str = str(problem.get("detail") or "")
        self.errors: list[Any] = list(problem.get("errors") or [])
        self.request_id: str | None = problem.get("request_id")
        self.headers: Mapping[str, str] = headers or {}
        self.rate_limit = RateLimit.from_headers(self.headers)
        self.retry_after = retry_after(self.headers)
        super().__init__(f"{status} {self.title or 'error'}: {self.detail}".rstrip(": "))

    @property
    def code(self) -> str:
        """The last part of the problem's type: `not-found`, `idempotency-key-reused`, …"""
        return self.type.rstrip("/").rsplit("/", 1)[-1]

    @classmethod
    def from_response(cls, response: httpx.Response) -> ApiError:
        problem: dict[str, Any] | None = None
        try:
            body = response.json()
            problem = cast(dict[str, Any], body) if isinstance(body, dict) else None
        except ValueError:
            pass
        if problem is None:
            problem = {"title": response.reason_phrase, "detail": response.text[:500]}
        return cls(response.status_code, problem, response.headers)


@dataclass(frozen=True)
class Event:
    """One server-sent event. A run's events carry JSON: `event.json()`."""

    data: str
    event: str = "message"
    id: str | None = None
    retry: int | None = None

    def json(self) -> Any:
        return json.loads(self.data)


def retry_after(headers: Mapping[str, str]) -> float | None:
    """`Retry-After` in seconds from now (it is either seconds or an HTTP date)."""
    value = (headers.get("retry-after") or "").strip()
    if not value:
        return None
    if value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _query_value(v: Any) -> Any:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        return [_query_value(x) for x in cast(list[Any], v)]
    return v


def decode(response: httpx.Response) -> Any:
    """An answer's body: JSON parsed, text as `str`, anything else as `bytes`; a redirect's `Location`."""
    if 300 <= response.status_code < 400:
        return response.headers.get("location")
    if response.status_code == 204 or not response.content:
        return None
    kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind == "application/json" or kind.endswith("+json"):
        return response.json()
    if kind.startswith("text/"):
        return response.text
    return response.content


def _is_sse(response: httpx.Response) -> bool:
    return response.headers.get("content-type", "").split(";")[0].strip().lower() == "text/event-stream"


class _SseLines:
    """An event stream's text, a piece at a time, as lines: they end at CR LF, LF or CR and nowhere else. (httpx's own
    `iter_lines` also ends one at U+2028, U+0085 and others, which JSON may hold unescaped: such an event was cut.)"""

    def __init__(self) -> None:
        self.rest = ""

    def feed(self, text: str) -> list[str]:
        *lines, self.rest = re.split(r"\r\n|\r(?!\Z)|\n", self.rest + text)  # a CR at the end may be half of a CR LF
        return lines

    def end(self) -> list[str]:
        """The last line, if it was not ended, and the blank line that ends its event."""
        return [self.rest.removesuffix("\r"), ""]


class _SseParser:
    """The event-stream format (WHATWG HTML, server-sent events): fields until a blank line, then an event."""

    def __init__(self) -> None:
        self.data: list[str] = []
        self.event = ""
        self.last_id: str | None = None
        self.retry: int | None = None

    def feed(self, line: str) -> Event | None:
        if line == "":
            if not self.data:
                self.event = ""
                return None
            ev = Event("\n".join(self.data), self.event or "message", self.last_id, self.retry)
            self.data, self.event = [], ""
            return ev
        if line.startswith(":"):
            return None
        name, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if name == "data":
            self.data.append(value)
        elif name == "event":
            self.event = value
        elif name == "id" and "\0" not in value:
            self.last_id = value
        elif name == "retry" and value.isdigit():
            self.retry = int(value)
        return None


class EventStream:
    """A streaming route's answer: iterate it for its `Event`s; use it in a `with` so the connection is closed.

    A run route asked not to stream (`stream: false`) answers JSON instead: it is in `result`, and there are no
    events."""

    def __init__(self, response: httpx.Response):
        self.response = response
        self.headers = response.headers
        self.result: Any = None
        self.is_events = _is_sse(response)
        if not self.is_events:
            response.read()
            self.result = decode(response)
            response.close()

    @property
    def run_id(self) -> str | None:
        return self.headers.get("x-run-id")

    @property
    def thread_id(self) -> str | None:
        return self.headers.get("x-thread-id")

    def __iter__(self) -> Iterator[Event]:
        if not self.is_events:
            return
        lines, parser = _SseLines(), _SseParser()
        try:
            for text in self.response.iter_text():
                for line in lines.feed(text):
                    if (ev := parser.feed(line)) is not None:
                        yield ev
            for line in lines.end():
                if (ev := parser.feed(line)) is not None:
                    yield ev
        finally:
            self.response.close()

    def close(self) -> None:
        self.response.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class AsyncEventStream:
    """`EventStream` for `AsyncClient`: `async for event in stream`, in an `async with`."""

    def __init__(self, response: httpx.Response, result: Any = None, *, is_events: bool = True):
        self.response = response
        self.headers = response.headers
        self.result = result
        self.is_events = is_events

    @classmethod
    async def open(cls, response: httpx.Response) -> AsyncEventStream:
        if _is_sse(response):
            return cls(response)
        await response.aread()
        await response.aclose()
        return cls(response, decode(response), is_events=False)

    @property
    def run_id(self) -> str | None:
        return self.headers.get("x-run-id")

    @property
    def thread_id(self) -> str | None:
        return self.headers.get("x-thread-id")

    async def __aiter__(self) -> AsyncIterator[Event]:
        if not self.is_events:
            return
        lines, parser = _SseLines(), _SseParser()
        try:
            async for text in self.response.aiter_text():
                for line in lines.feed(text):
                    if (ev := parser.feed(line)) is not None:
                        yield ev
            for line in lines.end():
                if (ev := parser.feed(line)) is not None:
                    yield ev
        finally:
            await self.response.aclose()

    async def aclose(self) -> None:
        await self.response.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()


def _in_use(error: ApiError) -> bool:
    return error.status == 409 and error.code == KEY_IN_USE


def _timeout(base: httpx.Timeout, hold: float | None, timeout: float | None) -> httpx.Timeout:
    """A call's own timeouts: `timeout` as given, else the connection's own with an answer waited for as long as the
    server may hold it. Reaching the server is never waited for longer than the connection's own timeout."""
    read = timeout
    if read is None:
        read = None if base.read is None or hold is None else max(base.read, hold)
    connect = base.connect if timeout is None or base.connect is None else min(base.connect, timeout)
    write = base.write if timeout is None or base.write is None else max(base.write, timeout)
    return httpx.Timeout(connect=connect, read=read, write=write, pool=base.pool)


class _Core:
    """What the sync and async clients share: the address, the credential, the requests' headers, retry waits."""

    def __init__(
        self,
        base_url: str | None = None,
        token: AsyncToken | None = None,
        *,
        org_id: str | None = None,
        retry: Retry | None = None,
        headers: Mapping[str, str] | None = None,
    ):
        base_url = base_url or os.environ.get("AGENTCANVAS_URL")
        if not base_url:
            raise ValueError(
                "the API's address: pass base_url, or set AGENTCANVAS_URL (e.g. https://agentcanvas.example.com/api)"
            )
        self.base_url = base_url.rstrip("/")
        self.token: AsyncToken | None = token if token is not None else (os.environ.get("AGENTCANVAS_TOKEN") or None)
        self.org_id = org_id
        self.retry = retry or Retry()
        self.rate_limit: RateLimit | None = None
        self._headers = {"User-Agent": f"agentcanvas-client-python/{__version__}", "Accept": "application/json"}
        self._headers.update(headers or {})

    def __repr__(self) -> str:  # never the token
        return f"{type(self).__name__}({self.base_url!r})"

    def _prepare(
        self,
        method: str,
        template: str,
        *,
        path: Mapping[str, Any] | None = None,
        query: Mapping[str, Any] | None = None,
        headers: Mapping[str, Any] | None = None,
        json: Any = None,
        files: Mapping[str, Any] | None = None,
        data: Mapping[str, Any] | None = None,
        keyed: bool = False,
        idempotency_key: str | None = None,
        hold: float | None = None,
        timeout: float | None = None,
        stream: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        url = template
        for name, value in (path or {}).items():
            url = url.replace("{" + name + "}", quote(str(value), safe=""))
        h = dict(self._headers)
        if self.org_id:
            h["X-Org-Id"] = self.org_id
        h.update({k: str(v) for k, v in (headers or {}).items() if v is not None})
        if keyed:
            h["Idempotency-Key"] = idempotency_key or str(uuid.uuid4())
        request: dict[str, Any] = {"method": method, "url": self.base_url + url, "headers": h}
        if q := {k: _query_value(v) for k, v in (query or {}).items() if v is not None}:
            request["params"] = q
        if json is not None:
            request["json"] = json
        if files is not None:
            request["files"] = files
        if data is not None:
            request["data"] = {k: v for k, v in data.items() if v is not None}
        if timeout is not None and stream:
            timeout = max(timeout, STREAM_QUIET)
        if hold is not None or timeout is not None:
            request["timeout"] = _timeout(self._timeouts(), hold, timeout)
        return request, method in IDEMPOTENT or keyed

    def _timeouts(self) -> httpx.Timeout:
        raise NotImplementedError

    def _in_use_wait(self, waited: float, polls: int, error: ApiError, hold: float | None) -> float | None:
        """Seconds until the next look at whether the first request with this key is done; None to give up."""
        if self.retry.attempts <= 0:
            return None
        longest = self.retry.max_in_use
        if longest is None:
            longest = max(IN_USE_WAIT, hold or 0)
        wait = max(error.retry_after or 0, min(IN_USE_POLL, self.retry.backoff * 2 ** min(polls, 10)))
        return wait if waited + wait <= longest else None

    def _note(self, response: httpx.Response) -> None:
        self.rate_limit = RateLimit.from_headers(response.headers) or self.rate_limit

    def _wait(self, attempt: int, error: ApiError | Exception, repeatable: bool) -> float | None:
        """Seconds to wait before sending again, or None to give up."""
        if attempt >= self.retry.attempts:
            return None
        if isinstance(error, ApiError):
            again = error.status == 429 or (error.status in SAFE_TO_REPEAT and repeatable)
            if not again:
                return None
            if error.retry_after is not None:
                return error.retry_after if error.retry_after <= self.retry.max_wait else None
        elif not (repeatable or isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout))):
            return None  # it may have been done: only a request that is safe to repeat is sent again
        backoff = min(self.retry.max_backoff, self.retry.backoff * 2**attempt)
        return backoff * (0.5 + random.random() / 2)


class SyncBase(_Core):
    """The blocking connection (httpx.Client)."""

    def __init__(
        self,
        base_url: str | None = None,
        token: Token | None = None,
        *,
        org_id: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        retry: Retry | None = None,
        headers: Mapping[str, str] | None = None,
        http: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        super().__init__(base_url, token, org_id=org_id, retry=retry, headers=headers)
        self._owns_http = http is None
        self.http = http or httpx.Client(timeout=timeout, transport=transport, follow_redirects=False)

    def close(self) -> None:
        if self._owns_http:
            self.http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _timeouts(self) -> httpx.Timeout:
        return self.http.timeout

    def _bearer(self) -> str | None:
        return cast(str | None, self.token() if callable(self.token) else self.token)

    def _sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def _send(
        self, method: str, template: str, *, stream: bool = False, anonymous: bool = False, **kw: Any
    ) -> httpx.Response:
        request, repeatable = self._prepare(method, template, stream=stream, **kw)
        own = anonymous or "authorization" in {k.lower() for k in request["headers"]}
        attempt, polls, in_use = 0, 0, 0.0
        while True:
            if not own and (token := self._bearer()):
                request["headers"]["Authorization"] = f"Bearer {token}"
            try:
                response = self.http.send(self.http.build_request(**request), stream=stream)
            except httpx.TransportError as e:
                if (wait := self._wait(attempt, e, repeatable)) is None:
                    raise
            else:
                self._note(response)
                if response.status_code < 400:
                    return response
                if stream:
                    response.read()
                    response.close()
                error = ApiError.from_response(response)
                if _in_use(error):  # the first request with this key still works: wait for its answer
                    if (wait := self._in_use_wait(in_use, polls, error, kw.get("hold"))) is None:
                        raise error
                    in_use, polls = in_use + wait, polls + 1
                    self._sleep(wait)
                    continue
                if (wait := self._wait(attempt, error, repeatable)) is None:
                    raise error
            self._sleep(wait)
            attempt += 1

    def _request(self, method: str, template: str, **kw: Any) -> Any:
        return decode(self._send(method, template, **kw))

    def _stream(self, method: str, template: str, **kw: Any) -> EventStream:
        return EventStream(self._send(method, template, stream=True, **kw))

    def _paginate(
        self, method: str, template: str, *, envelope: bool, query: Mapping[str, Any] | None = None, **kw: Any
    ) -> Iterator[Any]:
        cursor: str | None = None
        while True:
            q = {**(query or {}), **({"cursor": cursor} if cursor else {})}
            response = self._send(method, template, query=q, **kw)
            body = response.json()
            if envelope:
                items, cursor = body["items"], body.get("next_cursor")
            else:
                items, cursor = body, response.headers.get("x-next-cursor")
            yield from items
            if not cursor:
                return

    def request(self, method: str, path: str, **kw: Any) -> Any:
        """Any route, by its path (`/v1/…`), with the client's credentials, retries and errors."""
        return self._request(method.upper(), path, **kw)

    def stream(self, method: str, path: str, **kw: Any) -> EventStream:
        """Any streaming route, by its path."""
        return self._stream(method.upper(), path, **kw)


class AsyncBase(_Core):
    """The asyncio connection (httpx.AsyncClient)."""

    def __init__(
        self,
        base_url: str | None = None,
        token: AsyncToken | None = None,
        *,
        org_id: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        retry: Retry | None = None,
        headers: Mapping[str, str] | None = None,
        http: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        super().__init__(base_url, token, org_id=org_id, retry=retry, headers=headers)
        self._owns_http = http is None
        self.http = http or httpx.AsyncClient(timeout=timeout, transport=transport, follow_redirects=False)

    async def aclose(self) -> None:
        if self._owns_http:
            await self.http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    def _timeouts(self) -> httpx.Timeout:
        return self.http.timeout

    async def _bearer(self) -> str | None:
        token = self.token() if callable(self.token) else self.token
        return await token if inspect.isawaitable(token) else token

    async def _sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    async def _send(
        self, method: str, template: str, *, stream: bool = False, anonymous: bool = False, **kw: Any
    ) -> httpx.Response:
        request, repeatable = self._prepare(method, template, stream=stream, **kw)
        own = anonymous or "authorization" in {k.lower() for k in request["headers"]}
        attempt, polls, in_use = 0, 0, 0.0
        while True:
            if not own and (token := await self._bearer()):
                request["headers"]["Authorization"] = f"Bearer {token}"
            try:
                response = await self.http.send(self.http.build_request(**request), stream=stream)
            except httpx.TransportError as e:
                if (wait := self._wait(attempt, e, repeatable)) is None:
                    raise
            else:
                self._note(response)
                if response.status_code < 400:
                    return response
                if stream:
                    await response.aread()
                    await response.aclose()
                error = ApiError.from_response(response)
                if _in_use(error):  # the first request with this key still works: wait for its answer
                    if (wait := self._in_use_wait(in_use, polls, error, kw.get("hold"))) is None:
                        raise error
                    in_use, polls = in_use + wait, polls + 1
                    await self._sleep(wait)
                    continue
                if (wait := self._wait(attempt, error, repeatable)) is None:
                    raise error
            await self._sleep(wait)
            attempt += 1

    async def _request(self, method: str, template: str, **kw: Any) -> Any:
        return decode(await self._send(method, template, **kw))

    async def _stream(self, method: str, template: str, **kw: Any) -> AsyncEventStream:
        return await AsyncEventStream.open(await self._send(method, template, stream=True, **kw))

    async def _paginate(
        self, method: str, template: str, *, envelope: bool, query: Mapping[str, Any] | None = None, **kw: Any
    ) -> AsyncIterator[Any]:
        cursor: str | None = None
        while True:
            q = {**(query or {}), **({"cursor": cursor} if cursor else {})}
            response = await self._send(method, template, query=q, **kw)
            body = response.json()
            if envelope:
                items, cursor = body["items"], body.get("next_cursor")
            else:
                items, cursor = body, response.headers.get("x-next-cursor")
            for item in items:
                yield item
            if not cursor:
                return

    async def request(self, method: str, path: str, **kw: Any) -> Any:
        """Any route, by its path (`/v1/…`), with the client's credentials, retries and errors."""
        return await self._request(method.upper(), path, **kw)

    async def stream(self, method: str, path: str, **kw: Any) -> AsyncEventStream:
        """Any streaming route, by its path."""
        return await self._stream(method.upper(), path, **kw)
