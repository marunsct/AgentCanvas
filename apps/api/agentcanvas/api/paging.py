"""One pagination convention for every list (DEV-3, docs/user-guide/api.md#pages).

A list is read a page at a time with `limit` and `cursor`: the answer says where the next page starts, and a page
without one is the last. New list endpoints answer an envelope, `{"items": [...], "next_cursor": "..."}` (like
`WorkflowPage` and `ThreadPage`). The lists that answered a bare array before this convention keep that body, so
existing clients keep working, and say where the next page starts in two headers instead:

    Link: <https://…/api/v1/workflows/wf_1/versions?limit=50&cursor=ver_9>; rel="next"
    X-Next-Cursor: ver_9

A cursor is opaque: send back the one the server gave, never build one. The older page parameters some lists took
(`before`, `offset`) still work and are marked deprecated in the OpenAPI document; `cursor` wins when both are sent.

`tests/test_api_conventions.py` walks the OpenAPI document: a list without `limit` and `cursor` fails it, unless the
test names why the list is short by nature.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any
from urllib.parse import urlencode

from fastapi import Depends, Query, Request, Response
from sqlalchemy import Select, and_, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.urls import api_base
from agentcanvas.errors import InvalidInput

NEXT_HEADER = "X-Next-Cursor"
# the page parameters a cursor replaces: dropped from the next page's address
# the furthest a cursor that counts goes: every page before it is read again
MAX_START = 100_000
REPLACED = ("cursor", "before", "offset")


def cursor_query() -> Any:
    return Query(None, max_length=200, description="where the page starts: the previous page's next cursor (opaque)")


def page[T](rows: Sequence[T], limit: int | None, key: Callable[[T], str]) -> tuple[list[T], str | None]:
    """The page of `rows`, read with one more than `limit`, and the cursor of the next page (None: this is the last).
    `limit` None: everything was read, there is no next page."""
    if limit is None or len(rows) <= limit:
        return list(rows), None
    kept = list(rows[:limit])
    return kept, key(kept[-1])


def window[T](
    items: Sequence[T], limit: int | None, cursor: str | None, key: Callable[[T], str]
) -> tuple[list[T], str | None]:
    """A page of a list that is read whole (a short one, such as an organisation's members): the `limit` items after
    the one `cursor` names, in the list's own order. 422 for a cursor that names none of them."""
    start = 0
    if cursor:
        keys = [key(item) for item in items]
        if cursor not in keys:
            raise unknown(cursor)
        start = keys.index(cursor) + 1
    rest = items[start:]
    if limit is None or len(rest) <= limit:
        return list(rest), None
    kept = list(rest[:limit])
    return kept, key(kept[-1])


def unknown(cursor: str | None) -> InvalidInput:
    return InvalidInput(f"unknown cursor '{cursor}': start again without one")


async def check_cursor(session: AsyncSession, cursor: str | None, *where: Any) -> None:
    """422 unless `cursor` names a row `where` finds: for a list that compares ids (or names) itself, where a cursor
    the server never gave would start somewhere else unnoticed. `where` leaves out the list's filters: an item may
    leave those between two pages (a hold is released), and its page is found all the same."""
    if cursor and await session.scalar(select(literal(1)).where(*where).limit(1)) is None:
        raise unknown(cursor)


def int_cursor(cursor: str | None) -> int | None:
    """A cursor that carries a number (a version number, an offset): 422 when it does not."""
    if cursor is None:
        return None
    if not cursor.isdecimal() or len(cursor) > 18:  # not isdigit: int() does not read "²"
        raise unknown(cursor)
    return int(cursor)


def next_link(request: Request, response: Response, cursor: str | None) -> None:
    """Say where the next page starts (`Link: <…>; rel="next"` and `X-Next-Cursor`); nothing on the last page."""
    if cursor is None:
        return
    query = [(k, v) for k, v in request.query_params.multi_items() if k not in REPLACED] + [("cursor", cursor)]
    address = api_base(request) + request.url.path + "?" + urlencode(query)
    response.headers["Link"] = f'<{address}>; rel="next"'
    response.headers[NEXT_HEADER] = cursor


class Pager:
    """The page a bare-array list was asked for: a route takes `pages: paging.Pager = paging.pager()` and
    answers what `window`, `offset` or `read` gives it; they set the next page's headers."""

    def __init__(self, request: Request, response: Response, limit: int | None, cursor: str | None):
        self.request, self.response, self.limit, self.cursor = request, response, limit, cursor

    def window[T](self, items: Sequence[T], key: Callable[[T], str]) -> list[T]:
        """The page of a list that is read whole (`window` above)."""
        found, after = window(items, self.limit, self.cursor, key)
        next_link(self.request, self.response, after)
        return found

    def page[T](self, rows: Sequence[T], key: Callable[[T], str]) -> list[T]:
        """The page of `rows` that a source with a cursor of its own read, one more than `limit` of them."""
        found, after = page(rows, self.limit, key)
        next_link(self.request, self.response, after)
        return found

    @property
    def start(self) -> int:
        """How many items come before the page, when the cursor counts them (`offset`)."""
        return int_cursor(self.cursor) or 0

    @property
    def reach(self) -> int:
        """How many items to read for `offset` (a list with a default limit)."""
        if self.start > MAX_START:
            raise unknown(self.cursor)
        return self.start + (self.limit or MAX_START) + 1

    def offset[T](self, rows: Sequence[T]) -> list[T]:
        """The page of a list whose source has no other order to go by than its own: `rows` are its first items,
        read up to one more than `start + limit`."""
        rest = list(rows[self.start :])
        if self.limit is None or len(rest) <= self.limit:
            return rest
        next_link(self.request, self.response, str(self.start + self.limit))
        return rest[: self.limit]

    async def read(
        self, session: AsyncSession, q: Select[*tuple[Any, ...]], key: Any, by: Any, *, newest: bool = False,
        known: Select[*tuple[Any, ...]] | None = None,
    ) -> list[Any]:  # fmt: skip
        """The page of `q`, read from the database and no further: in the order of the column `by`, then of the id
        column `key`, `newest` first or last. The cursor is an id. `known` is the list the id must be in (`q` by
        default): without the filters an item can leave between two pages (an answer that is given now), so that
        the next page is found all the same."""
        if self.cursor:
            anchor = (q if known is None else known).with_only_columns(by).where(key == self.cursor).order_by(None)
            if (await session.execute(anchor.limit(1))).first() is None:
                raise unknown(self.cursor)
            # compared in SQL: SQLite keeps CURRENT_TIMESTAMP as text a bound datetime never equals
            at = select(by).where(key == self.cursor).scalar_subquery()
            q = q.where(
                or_(by < at, and_(by == at, key < self.cursor))
                if newest
                else or_(by > at, and_(by == at, key > self.cursor))
            )
        q = q.add_columns(key.label("page_key")).order_by(*((by.desc(), key.desc()) if newest else (by, key)))
        if self.limit is not None:
            q = q.limit(self.limit + 1)
        rows, after = page((await session.execute(q)).all(), self.limit, lambda r: r.page_key)
        next_link(self.request, self.response, after)
        return rows


def pager(default: int | None = None, most: int = 500) -> Any:
    """The dependency that reads `limit` and `cursor`. Without `limit` a caller gets `default` items, or every item:
    for a list that was there before it was paged, what it always answered."""
    if default is None:

        def whole(
            request: Request,
            response: Response,
            limit: int | None = Query(None, ge=1, le=most, description="at most this many (default: all of them)"),
            cursor: str | None = cursor_query(),
        ) -> Pager:
            return Pager(request, response, limit, cursor)

        return Depends(whole)

    def some(
        request: Request,
        response: Response,
        limit: int = Query(default, ge=1, le=most, description="at most this many"),
        cursor: str | None = cursor_query(),
    ) -> Pager:
        return Pager(request, response, limit, cursor)

    return Depends(some)


# the headers a page of a bare-array list sends, as the OpenAPI document declares them (api/conventions.py)
PAGE_HEADERS: dict[str, Any] = {
    "Link": {
        "description": 'the next page\'s address, `<…>; rel="next"` (RFC 8288); absent on the last page',
        "schema": {"type": "string"},
    },
    NEXT_HEADER: {
        "description": "the next page's cursor, to send as `cursor`; absent on the last page",
        "schema": {"type": "string"},
    },
}
