"""List actions read further pages up to a cap and say when it stopped them; polls miss no item that shares its
timestamp with the last one read, run none twice, and read further pages too (FIX-12)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from agentcanvas.connectors.executor import Calls, Credential
from agentcanvas.connectors.manifest import Manifest, builtin, parse
from agentcanvas.errors import InvalidInput


def manifest(**over: Any) -> Manifest:
    data: dict[str, Any] = {
        "id": "acme", "title": "Acme", "description": "d", "category": "Other", "auth": {"type": "api_key"},
        "base_url": "https://api.acme.test", "allowed_hosts": ["api.acme.test"], "test": "who",
        "actions": [{"name": "who", "title": "Who", "description": "d", "effect": "read",
                     "request": {"method": "GET", "path": "/me"}}],
    }  # fmt: skip
    return parse(data | over)


def listing(paginate: dict, **over: Any) -> dict:
    return {"name": "list", "title": "List", "description": "d", "effect": "read", "items_path": "items",
            "input_schema": {"type": "object", "properties": {"limit": {"type": "integer"}}},
            "request": {"method": "GET", "path": "/list"}, "paginate": paginate} | over  # fmt: skip


def calls(m: Manifest, handler: Any, values: dict | None = None) -> Calls:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return Calls(m, {}, Credential(m.auth.type, "k", values=values or {}), client)


def acting(paginate: dict, handler: Any, **over: Any) -> tuple[Calls, Any]:
    m = manifest(actions=[*manifest().model_dump(mode="json", exclude_none=True)["actions"], listing(paginate, **over)])
    return calls(m, handler), m.action("list")


# --- list actions -----------------------------------------------------------------------------------------------------


async def test_a_list_says_when_the_page_cap_stopped_it():
    def handler(r: httpx.Request) -> httpx.Response:
        n = int(r.url.params.get("c", 0))
        return httpx.Response(200, json={"items": [{"id": n * 2}, {"id": n * 2 + 1}], "next": str(n + 1)})

    c, act = acting({"style": "cursor", "cursor_path": "next", "cursor_param": "c", "max_pages": 3}, handler)
    got = await c.action(act, {})
    assert [i["id"] for i in got["items"]] == [0, 1, 2, 3, 4, 5] and got["more"] is True
    assert got["note"] == "stopped after 3 pages (6 items), the most one call reads: there are more"


async def test_a_list_read_to_its_end_says_so():
    def handler(r: httpx.Request) -> httpx.Response:
        last = r.url.params.get("c") == "1"
        return httpx.Response(200, json={"items": [{"id": 1}], "next": None if last else "1"})

    c, act = acting({"style": "cursor", "cursor_path": "next", "cursor_param": "c", "max_pages": 2}, handler)
    assert await c.action(act, {}) == {"items": [{"id": 1}, {"id": 1}], "more": False}


async def test_a_limit_is_a_total_across_pages_and_more_says_what_was_left():
    asked = []

    def handler(r: httpx.Request) -> httpx.Response:
        asked.append(str(r.url))
        return httpx.Response(200, json={"items": [{"id": 1}, {"id": 2}], "next": "x" + str(len(asked))})

    pg = {"style": "cursor", "cursor_path": "next", "cursor_param": "c", "limit_arg": "limit", "limit_default": 2}
    c, act = acting(pg, handler)
    got = await c.action(act, {"limit": 3})
    assert len(got["items"]) == 3 and got["more"] is True and "note" not in got and len(asked) == 2
    asked.clear()
    got = await c.action(act, {})  # the default, as the action's description says
    assert len(got["items"]) == 2 and got["more"] is True and len(asked) == 1


async def test_the_next_page_s_address_is_followed_on_the_connector_s_hosts_only():
    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path == "/list":
            return httpx.Response(200, json={"items": [{"id": 1}], "@odata.nextLink": "/two?$skip=1"})
        return httpx.Response(200, json={"items": [{"id": 2}], "@odata.nextLink": "https://evil.test/three"})

    c, act = acting({"style": "next_url", "cursor_path": "@odata.nextLink", "max_pages": 2}, handler)
    assert [i["id"] for i in (await c.action(act, {}))["items"]] == [1, 2]  # a relative address too
    c, act = acting({"style": "next_url", "cursor_path": "@odata.nextLink"}, handler)
    with pytest.raises(InvalidInput, match=r"may not call evil\.test"):
        await c.action(act, {})


async def test_a_cursor_from_the_last_item_an_address_a_body_or_graphql_variables():
    sent: list[Any] = []

    def stripe(r: httpx.Request) -> httpx.Response:
        sent.append(r.url.params.get("starting_after"))
        rows = [{"id": "cus_3"}] if sent[-1] else [{"id": "cus_1"}, {"id": "cus_2"}]
        return httpx.Response(200, json={"data": rows, "has_more": not sent[-1]})

    m = builtin()["stripe"]
    got = await calls(m, stripe).action(m.action("list_customers"), {})  # type: ignore[arg-type]
    assert [i["id"] for i in got["items"]] == ["cus_1", "cus_2", "cus_3"] and sent == [None, "cus_2"]

    sent.clear()

    def confluence(r: httpx.Request) -> httpx.Response:
        sent.append(r.url.params.get("cursor"))
        nxt = {} if sent[-1] else {"next": "/wiki/api/v2/spaces?limit=250&cursor=abc%3D"}
        return httpx.Response(200, json={"results": [{"id": str(len(sent))}], "_links": nxt})

    m = builtin()["confluence"]
    got = await calls(m, confluence, {"cloud_id": "c1"}).action(m.action("list_spaces"), {})  # type: ignore[arg-type]
    assert len(got["items"]) == 2 and sent == [None, "abc="]

    sent.clear()

    def notion(r: httpx.Request) -> httpx.Response:
        import json

        sent.append(json.loads(r.content).get("start_cursor"))
        more = sent[-1] is None
        return httpx.Response(200, json={"results": [{"id": len(sent)}], "has_more": more, "next_cursor": "n2"})

    m = builtin()["notion"]
    got = await calls(m, notion).action(m.action("search"), {})  # type: ignore[arg-type]
    # the answer keeps its own shape, with every page's items in it
    assert got == {"results": [{"id": 1}, {"id": 2}], "has_more": False, "next_cursor": "n2"} and sent == [None, "n2"]

    sent.clear()

    def linear(r: httpx.Request) -> httpx.Response:
        import json

        sent.append(json.loads(r.content)["variables"].get("after"))
        info = {"hasNextPage": sent[-1] is None, "endCursor": "e1"}
        return httpx.Response(200, json={"data": {"teams": {"nodes": [{"id": len(sent)}], "pageInfo": info}}})

    m = builtin()["linear"]
    got = await calls(m, linear).action(m.action("list_teams"), {})  # type: ignore[arg-type]
    assert got == {"items": [{"id": 1}, {"id": 2}], "more": False} and sent == [None, "e1"]


# --- polls ------------------------------------------------------------------------------------------------------------


def polling(handler: Any, **over: Any) -> tuple[Calls, Any]:
    trig = {"name": "new", "title": "New", "description": "d", "items_path": "items", "id_path": "id",
            "request": {"method": "GET", "path": "/events", "query": {"since": "{{ cursor }}"}},
            "cursor": {"field": "at", "param": "since"}, "sample": {}} | over  # fmt: skip
    m = manifest(triggers=[trig])
    return calls(m, handler), m.trigger("new")


def at(second: int, *ids: str) -> list[dict]:
    return [{"id": i, "at": f"2027-01-04T09:00:{second:02d}Z"} for i in ids]


async def test_items_sharing_the_cursor_s_time_are_neither_missed_nor_run_twice():
    app = {"items": at(1, "a", "b", "c") + at(2, "d")}
    c, t = polling(lambda r: httpx.Response(200, json=app))
    got: list[str] = []
    cursor, seen = "2027-01-04T09:00:00Z", []
    for _ in range(4):
        p = await c.poll(t, {}, cursor, 2, seen=seen, primed=True)
        got += [i["id"] for i in p.items]
        cursor, seen = p.cursor, p.seen
    assert got == ["a", "b", "c", "d"]
    app["items"] += at(2, "late")  # one more in the second already read
    p = await c.poll(t, {}, cursor, 2, seen=seen, primed=True)
    assert [i["id"] for i in p.items] == ["late"] and p.seen == ["d", "late"]


async def test_what_the_first_poll_saw_is_not_an_event_but_what_joins_its_second_is():
    app = {"items": at(5, "old")}
    c, t = polling(lambda r: httpx.Response(200, json=app))
    first = await c.poll(t, {}, None, 25)
    app["items"] += at(5, "new")
    p = await c.poll(t, {}, first.cursor, 25, seen=first.seen, primed=True)
    assert [i["id"] for i in p.items] == ["new"]


async def test_a_place_kept_before_ids_were_does_not_run_what_was_there_again():
    app = {"items": at(5, "old")}
    c, t = polling(lambda r: httpx.Response(200, json=app))
    p = await c.poll(t, {}, at(5, "old")[0]["at"], 25, seen=None, primed=True)
    assert p.items == [] and p.seen == ["old"]  # from here on ids are known


async def test_an_app_that_never_answers_the_cursor_s_own_items_again_is_asked_from_before_them():
    """Gmail: several messages in one history record, and `startHistoryId` answers only later records."""

    def gmail(r: httpx.Request) -> httpx.Response:
        start = int(r.url.params["startHistoryId"])
        records = [(101, ["m1"]), (105, ["m2", "m3", "m4"])]
        history = [{"id": str(h), "messagesAdded": [{"message": {"id": m}} for m in ms]}
                   for h, ms in records if h > start]  # fmt: skip
        return httpx.Response(200, json={"history": history, "historyId": "110"})

    m = builtin()["gmail"]
    c, t = calls(m, gmail), m.trigger("new_email")
    got: list[str] = []
    cursor, seen = 100, []
    for _ in range(3):
        p = await c.poll(t, {}, cursor, 2, seen=seen, primed=True)  # type: ignore[arg-type]
        got += [i["id"] for i in p.items]
        cursor, seen = p.cursor, p.seen
    assert got == ["m1", "m2", "m3", "m4"] and cursor == 110


async def test_a_poll_reads_the_pages_an_app_has_and_a_newest_first_one_stops_at_the_cursor():
    pages = [at(9, "i") + at(8, "h"), at(7, "g") + at(6, "f"), at(5, "e") + at(4, "d"), at(3, "c")]
    read = []

    def handler(r: httpx.Request) -> httpx.Response:
        n = int(r.url.params.get("p", 0))
        read.append(n)
        return httpx.Response(200, json={"items": pages[n], "next": str(n + 1) if n + 1 < len(pages) else None})

    pg = {"style": "cursor", "cursor_path": "next", "cursor_param": "p", "max_pages": 10}
    c, t = polling(handler, paginate=pg, order="newest_first")
    p = await c.poll(t, {}, at(6, "f")[0]["at"], 25, seen=["f"], primed=True)
    assert [i["id"] for i in p.items] == ["g", "h", "i"] and read == [0, 1, 2] and p.note is None
    # more new items than the cap reads: the oldest are not reached by any later poll, so it says so
    c, t = polling(handler, paginate=pg | {"max_pages": 2}, order="newest_first")
    p = await c.poll(t, {}, at(3, "c")[0]["at"], 25, seen=["c"], primed=True)
    assert [i["id"] for i in p.items] == ["f", "g", "h", "i"]
    assert p.note == "Acme had more new items than one check reads (2 pages): the oldest of them were not read"


async def test_an_oldest_first_poll_reads_no_further_than_it_needs_and_goes_on_from_there():
    rows = at(1, "a", "b", "c", "d") + at(2, "e")
    read = []

    def handler(r: httpx.Request) -> httpx.Response:
        n = int(r.url.params.get("p", 0))
        read.append(n)
        since = r.url.params["since"]
        left = [i for i in rows if i["at"] >= since]
        return httpx.Response(200, json={"items": left[n : n + 2], "next": str(n + 2) if n + 2 < len(left) else None})

    c, t = polling(handler, order="oldest_first",
                   paginate={"style": "cursor", "cursor_path": "next", "cursor_param": "p"})  # fmt: skip
    p = await c.poll(t, {}, at(1, "a")[0]["at"], 1, seen=["a"], primed=True)
    assert [i["id"] for i in p.items] == ["b"] and read == [0, 2]
    # a whole first page already taken at the cursor's own time: the page after it is read, so nothing stalls
    p = await c.poll(t, {}, p.cursor, 5, seen=p.seen, primed=True)
    assert [i["id"] for i in p.items] == ["c", "d", "e"]


@pytest.mark.parametrize("cid", sorted(builtin()))
def test_every_shipped_trigger_that_can_have_more_pages_reads_them(cid):
    for t in builtin()[cid].triggers:
        if cid != "google_sheets":  # the whole sheet comes in one answer
            assert t.paginate is not None and t.paginate.max_pages == 10, t.name


async def test_what_the_connection_wrote_itself_is_no_event_and_is_not_read_again():
    """A workflow that answers in the channel it listens to started itself again and again."""
    messages = [{"ts": "10.0", "user": "U1", "text": "old", "bot_id": "B_OTHER"}]
    asked = []

    def slack(r: httpx.Request) -> httpx.Response:
        asked.append(r.url.path.rsplit("/", 1)[-1])
        if r.url.path.endswith("auth.test"):
            return httpx.Response(200, json={"ok": True, "user_id": "UBOT", "bot_id": "B_ME"})
        since = float(r.url.params.get("oldest") or 0)
        new = [m for m in messages if float(m["ts"]) >= since]
        return httpx.Response(200, json={"ok": True, "messages": sorted(new, key=lambda m: m["ts"], reverse=True)})

    m = builtin()["slack"]
    c, t = calls(m, slack), m.trigger("new_message")
    first = await c.poll(t, {"channel": "C1"}, None, 25)
    cursor, seen = first.cursor, first.seen
    asked.clear()
    messages += [{"ts": "11.0", "user": "U1", "text": "a question"}]
    p = await c.poll(t, {"channel": "C1"}, cursor, 25, seen=seen, primed=True)
    assert [i["data"]["text"] for i in p.items] == ["a question"] and "auth.test" not in asked  # only when needed
    messages += [{"ts": "12.0", "user": "UBOT", "bot_id": "B_ME", "text": "the answer"}]
    p = await c.poll(t, {"channel": "C1"}, p.cursor, 25, seen=p.seen, primed=True)
    assert (p.items, p.cursor, p.seen) == ([], "12.0", ["12.0"])
    messages += [{"ts": "13.0", "user": "UBOT", "bot_id": "B_ME", "text": "one more"},
                 {"ts": "14.0", "user": "U9", "bot_id": "B_OTHER", "text": "another app"}]  # fmt: skip
    p = await c.poll(t, {"channel": "C1"}, p.cursor, 25, seen=p.seen, primed=True)
    assert [i["data"]["text"] for i in p.items] == ["another app"] and p.cursor == "14.0"


async def test_a_channel_with_only_the_app_s_own_messages_starts_after_them():
    m = builtin()["slack"]
    mine = [{"ts": "12.0", "bot_id": "B_ME", "text": "hello"}]
    c = calls(m, lambda r: httpx.Response(200, json={"ok": True, "bot_id": "B_ME", "messages": mine}))
    p = await c.poll(m.trigger("new_message"), {"channel": "C1"}, None, 25)
    assert (p.items, p.cursor, p.seen) == ([], "12.0", ["12.0"])


async def test_a_calendar_that_has_not_changed_for_days_starts_from_the_first_poll_not_from_its_last_change():
    """Google's answer says when the calendar last changed: going on from there started runs for old events."""
    old = {"id": "ev1", "status": "confirmed", "updated": "2026-12-20T10:00:00.000Z"}

    def calendar(r: httpx.Request) -> httpx.Response:
        items = [old] if r.url.params["updatedMin"] <= old["updated"] else []
        return httpx.Response(200, json={"updated": old["updated"], "items": items})

    m = builtin()["google_calendar"]
    c, t = calls(m, calendar), m.trigger("new_event")
    first = await c.poll(t, {"calendar": "primary"}, None, 25)
    assert first.items == [] and first.cursor > old["updated"]
    p = await c.poll(t, {"calendar": "primary"}, first.cursor, 25, seen=first.seen, primed=True)
    assert p.items == [] and p.cursor == first.cursor
