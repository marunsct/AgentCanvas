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

from fastapi import Query, Request, Response

from agentcanvas.api.urls import api_base
from agentcanvas.errors import InvalidInput

NEXT_HEADER = "X-Next-Cursor"
# the page parameters a cursor replaces: dropped from the next page's address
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
            raise InvalidInput(f"unknown cursor '{cursor}': start again without one")
        start = keys.index(cursor) + 1
    rest = items[start:]
    if limit is None or len(rest) <= limit:
        return list(rest), None
    kept = list(rest[:limit])
    return kept, key(kept[-1])


def int_cursor(cursor: str | None) -> int | None:
    """A cursor that carries a number (a version number, an offset): 422 when it does not."""
    if cursor is None:
        return None
    if not cursor.isdigit() or len(cursor) > 18:
        raise InvalidInput(f"unknown cursor '{cursor}': start again without one")
    return int(cursor)


def next_link(request: Request, response: Response, cursor: str | None) -> None:
    """Say where the next page starts (`Link: <…>; rel="next"` and `X-Next-Cursor`); nothing on the last page."""
    if cursor is None:
        return
    query = [(k, v) for k, v in request.query_params.multi_items() if k not in REPLACED] + [("cursor", cursor)]
    address = api_base(request) + request.url.path + "?" + urlencode(query)
    response.headers["Link"] = f'<{address}>; rel="next"'
    response.headers[NEXT_HEADER] = cursor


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
