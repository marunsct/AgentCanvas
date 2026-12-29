"""The connector executor on its own: hosts the manifest does not list are refused (an argument, a Link header and a
setting cannot steer a request elsewhere), the pinned client refuses private addresses, pages are followed and
bounded, a refused token is renewed once, 429 is waited out, answers are capped, and hooks run."""

from __future__ import annotations

import contextlib
import json

import httpx
import pytest
from connector_kit import no_waiting, place  # noqa: F401 - fixture

from agentcanvas.connectors import executor, hooks
from agentcanvas.connectors.executor import Calls, ConnectorError, Credential, RateLimited, check_args
from agentcanvas.connectors.manifest import builtin, parse
from agentcanvas.errors import InvalidInput


def manifest(**over):
    base = {
        "id": "acme", "title": "Acme", "description": "t", "category": "T", "auth": {"type": "api_key"},
        "params": [{"name": "sub", "title": "Sub", "pattern": "^[a-z0-9-]{1,63}$", "example": "demo"}],
        "base_url": "https://{{ params.sub }}.acme.test/v1", "allowed_hosts": ["{{ params.sub }}.acme.test"],
        "test": "get",
        "actions": [
            {"name": "get", "title": "Get", "description": "d", "effect": "read",
             "input_schema": {"type": "object", "properties": {"id": {"type": "string"}, "n": {"type": "integer"}}},
             "request": {"method": "GET", "path": "/things/{{ args.id }}"}},
            {"name": "make", "title": "Make", "description": "d", "effect": "write",
             "input_schema": {"type": "object", "properties": {"name": {"type": "string"}, "tags": {"type": "array"},
                                                              "note": {"type": "string"}},
                              "required": ["name"]},
             "request": {"method": "POST", "path": "/things",
                         "body": {"name": "{{ args.name }}", "tags": "{{ args.tags }}", "note": "{{ args.note }}",
                                  "label": "made by {{ args.name | upper }}"}}},
            {"name": "pages", "title": "Pages", "description": "d", "effect": "read",
             "request": {"method": "GET", "path": "/list"}, "items_path": "data",
             "paginate": {"style": "cursor", "cursor_path": "next", "cursor_param": "after", "max_pages": 3}},
            {"name": "linked", "title": "Linked", "description": "d", "effect": "read",
             "request": {"method": "GET", "path": "/linked"}, "paginate": {"style": "link", "max_pages": 5}},
            {"name": "numbered", "title": "Numbered", "description": "d", "effect": "read",
             "request": {"method": "GET", "path": "/numbered"}, "items_path": "rows",
             "paginate": {"style": "page", "page_param": "page"}},
        ],
    }  # fmt: skip
    return parse({**base, **over})


@contextlib.asynccontextmanager
async def calls(handler, m=None, renew=None, params=None):
    m = m or manifest()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        yield Calls(m, params or {"sub": "demo"}, Credential("api_key", "k1", renew), client)


def json_answer(body, status=200, headers=None):
    return httpx.Response(status, json=body, headers=headers or {})


async def test_an_argument_cannot_leave_its_path_segment_and_the_key_is_sent():
    seen = []

    def handler(r):
        seen.append(r)
        return json_answer({"id": "x"})

    async with calls(handler) as c:
        await c.action(manifest().action("get"), {"id": "../../admin?x=1#"})
    assert seen[0].url.raw_path == b"/v1/things/..%2F..%2Fadmin%3Fx%3D1%23"
    assert seen[0].url.host == "demo.acme.test" and seen[0].headers["authorization"] == "Bearer k1"


@pytest.mark.parametrize("sent", ["..", "."])
async def test_an_argument_of_dots_alone_is_refused(sent):
    """Dots need no quoting, so `..` went into the address as it was, and `things/..` is another address: with a
    delete, another thing."""
    async with calls(lambda r: pytest.fail(f"sent to {r.url}")) as c:
        with pytest.raises(InvalidInput, match="cannot be part of its address"):
            await c.action(manifest().action("get"), {"id": sent})


async def test_a_body_keeps_types_and_leaves_out_what_was_not_given():
    seen = []

    def handler(r):
        seen.append(json.loads(r.content))
        return json_answer({"ok": 1})

    async with calls(handler) as c:
        out = await c.action(manifest().action("make"), {"name": "ana", "tags": ["a", 1]})
    assert seen == [{"name": "ana", "tags": ["a", 1], "label": "made by ANA"}]
    assert out == {"ok": 1}


async def test_hosts_not_in_the_manifest_are_refused():
    async with calls(lambda r: json_answer({})) as c:
        for url in (
            "https://evil.test/x",
            "http://demo.acme.test/x",
            "https://u:p@demo.acme.test/x",
            "https://demo.acme.test:8443/x",
            "https://acme.test/x",
            "https://demo.acme.test.evil.test/",
        ):
            with pytest.raises(InvalidInput):
                c.check_url(url)
        assert c.check_url("https://demo.acme.test/x")


async def test_a_next_page_link_to_another_host_is_refused():
    def handler(r):
        return json_answer([{"n": 1}], headers={"Link": '<https://evil.test/steal>; rel="next"'})

    async with calls(handler) as c:
        with pytest.raises(InvalidInput, match=r"evil\.test"):
            await c.action(manifest().action("linked"), {})


async def test_link_cursor_and_page_pagination_and_the_page_limit():
    def handler(r):
        if r.url.path == "/v1/list":
            after = r.url.params.get("after")
            return json_answer({"data": [after or "first"], "next": (after or "") + "x"})  # never ends
        if r.url.path == "/v1/numbered":
            page = int(r.url.params["page"])
            return json_answer({"rows": [page] if page < 3 else []})
        if r.url.params.get("p") == "2":
            return json_answer([2])
        return json_answer([1], headers={"Link": '<https://demo.acme.test/v1/linked?p=2>; rel="next"'})

    m = manifest()
    async with calls(handler, m) as c:
        assert await c.action(m.action("pages"), {}) == {
            "items": ["first", "x", "xx"], "more": True,
            "note": "stopped after 3 pages (3 items), the most one call reads: there are more",
        }  # fmt: skip
        assert await c.action(m.action("pages"), {}, max_items=2) == {"items": ["first", "x"], "more": True}
        assert await c.action(m.action("linked"), {}) == {"items": [1, 2], "more": False}
        assert await c.action(m.action("numbered"), {}) == {"items": [1, 2], "more": False}


async def test_a_refused_key_is_renewed_once_then_the_error_is_given():
    sent = []

    def handler(r):
        sent.append(r.headers["authorization"])
        return json_answer({"ok": True}) if r.headers["authorization"] == "Bearer k2" else json_answer({}, 401)

    renewals = []

    async def renew(old):
        renewals.append(old)
        return "k2"

    async with calls(handler, renew=renew) as c:
        assert await c.action(manifest().action("get"), {"id": "1"}) == {"ok": True}
    assert sent == ["Bearer k1", "Bearer k2"] and renewals == ["k1"]

    async def renew_bad(old):
        return "k3"

    async with calls(lambda r: json_answer({"message": "bad token"}, 401), renew=renew_bad) as c:
        with pytest.raises(ConnectorError, match="401: bad token"):
            await c.action(manifest().action("get"), {"id": "1"})


async def test_429_is_waited_out_as_retry_after_says(no_waiting):  # noqa: F811
    answers = [json_answer({}, 429, {"Retry-After": "3"}), json_answer({}, 429), json_answer({"ok": 1})]
    async with calls(lambda r: answers.pop(0)) as c:
        assert await c.action(manifest().action("get"), {"id": "1"}) == {"ok": 1}
    assert no_waiting == [3.0, 2.0]  # the header, then backoff
    async with calls(lambda r: json_answer({}, 429, {"Retry-After": "3600"})) as c:
        with pytest.raises(RateLimited) as err:
            await c.action(manifest().action("get"), {"id": "1"})
    assert err.value.retry_after == 3600


async def test_a_503_is_retried_for_a_read_but_not_for_a_write(no_waiting):  # noqa: F811
    hits = []

    def handler(r):
        hits.append(r.method)
        return json_answer({}, 503)

    async with calls(handler) as c:
        with pytest.raises(ConnectorError, match="503"):
            await c.action(manifest().action("make"), {"name": "a"})
        assert hits == ["POST"]  # a write is not sent twice
        with pytest.raises(ConnectorError, match="503"):
            await c.action(manifest().action("get"), {"id": "1"})
    assert hits.count("GET") == 1 + executor.RETRIES


async def test_redirects_are_not_followed_and_huge_answers_are_refused(monkeypatch):
    async with calls(lambda r: httpx.Response(302, headers={"Location": "http://169.254.169.254/"})) as c:
        with pytest.raises(ConnectorError, match="redirect"):
            await c.action(manifest().action("get"), {"id": "1"})
    monkeypatch.setattr(executor, "MAX_BYTES", 100)
    async with calls(lambda r: httpx.Response(200, content=b"x" * 500)) as c:
        with pytest.raises(ConnectorError, match="more than"):
            await c.action(manifest().action("get"), {"id": "1"})


async def test_the_default_client_refuses_private_and_metadata_addresses():
    for public_only, url in ((True, "https://127.0.0.1/x"), (False, "https://169.254.169.254/latest")):
        m = manifest(base_url="https://demo.acme.test", allowed_hosts=["demo.acme.test"])
        async with executor._default_client(public_only, 2) as client:
            c = Calls(m, {}, Credential("api_key", "k"), client)
            spec = executor.Spec("GET", url, {}, {}, None, "json")  # past the host check: the client still refuses
            with pytest.raises(ConnectorError, match="cannot reach"):
                await c.send(spec)


async def test_arguments_are_checked_against_the_schema():
    act = manifest().action("make")
    with pytest.raises(InvalidInput, match="name"):
        check_args(act, {})
    with pytest.raises(InvalidInput, match="tags"):
        check_args(act, {"name": "a", "tags": "nope"})


async def test_the_preview_leaves_the_credential_out():
    c = Calls(manifest(), {"sub": "demo"}, None)
    shown = c.preview(c.build(manifest().action("get").request, c.names(args={"id": "7"})))
    assert shown["url"] == "https://demo.acme.test/v1/things/7"
    assert shown["headers"]["Authorization"] == "Bearer <your key>"


async def test_hooks_build_the_body_and_sign_the_request(monkeypatch):
    class Hooks:
        @staticmethod
        def build_body(action, args, body):
            return {"raw": f"{action}:{args['name']}"}

        @staticmethod
        def sign(request, credential):
            request.headers["X-Signature"] = f"sig({credential})"

    monkeypatch.setitem(hooks.registered, "acme", Hooks)
    m = manifest(hooks=["build_body", "sign"])
    seen = []

    def handler(r):
        seen.append((json.loads(r.content), r.headers["x-signature"]))
        return json_answer({})

    async with calls(handler, m) as c:
        await c.action(m.action("make"), {"name": "z"})
    assert seen == [({"raw": "make:z"}, "sig(k1)")]
    # a manifest that does not list a hook does not get it, even when the module has it
    assert hooks.get(manifest(), "sign") is None


async def test_a_poll_returns_new_items_oldest_first_and_carries_the_rest():
    m = manifest(triggers=[{
        "name": "new", "title": "New", "description": "d", "request": {"method": "GET", "path": "/events"},
        "items_path": "events", "id_path": "id", "cursor": {"field": "seq", "param": "after"}, "sample": {},
    }])  # fmt: skip
    events = {"events": [{"id": i, "seq": i} for i in (9, 10, 3, 11)] + [{"id": None, "seq": 12}]}
    async with calls(lambda r: json_answer(events), m) as c:
        items, cursor = place(await c.poll(m.trigger("new"), {}, 9, max_items=1))
        assert [i["id"] for i in items] == ["10"] and cursor == 10  # numbers compared as numbers; 11 comes next
        items, cursor = place(await c.poll(m.trigger("new"), {}, cursor, max_items=10))
        assert [i["id"] for i in items] == ["11"] and cursor == 11
        items, cursor = place(await c.poll(m.trigger("new"), {}, 11, max_items=10))
        assert items == [] and cursor == 11


async def test_the_first_poll_starts_after_everything_there_is_not_after_the_first_page():
    m = manifest(triggers=[{
        "name": "new", "title": "New", "description": "d", "request": {"method": "GET", "path": "/events"},
        "items_path": "events", "id_path": "id", "cursor": {"field": "seq", "param": "after"}, "sample": {},
    }])  # fmt: skip
    events = {"events": [{"id": i, "seq": i} for i in range(1, 8)]}
    async with calls(lambda r: json_answer(events), m) as c:
        items, cursor = place(await c.poll(m.trigger("new"), {}, None, max_items=3))
    # the caller fires nothing on the first poll: the old events 4..7 must not come back next time as new
    assert len(items) == 3 and cursor == 7


async def test_a_trigger_keeps_the_provider_s_own_next_cursor_when_it_got_everything():
    m = manifest(triggers=[{
        "name": "new", "title": "New", "description": "d",
        "request": {"method": "GET", "path": "/history", "query": {"start": "{{ cursor }}"}},
        "items_path": "events", "id_path": "id", "cursor": {"field": "seq", "param": "start"},
        "next_cursor_path": "latest", "sample": {},
    }])  # fmt: skip
    answers = iter([
        {"events": [], "latest": 50},  # first poll: nothing listed, but the provider says where to start
        {"events": [], "latest": 61},  # nothing new: the cursor still moves (a provider's history expires)
        {"events": [{"id": "a", "seq": 62}, {"id": "b", "seq": 63}], "latest": 70},
        {"events": [{"id": "c", "seq": 71}, {"id": "d", "seq": 72}], "latest": 80},  # cut by max_items below
    ])  # fmt: skip
    seen = []

    def handler(r):
        seen.append(r.url.params.get("start"))
        return json_answer(next(answers))

    async with calls(handler, m) as c:
        t = m.trigger("new")
        assert place(await c.poll(t, {}, None, 10)) == ([], 50)
        assert place(await c.poll(t, {}, 50, 10)) == ([], 61)
        items, cursor = place(await c.poll(t, {}, 61, 10))
        assert [i["id"] for i in items] == ["a", "b"] and cursor == 70
        items, cursor = place(await c.poll(t, {}, 70, 1))
        assert [i["id"] for i in items] == ["c"] and cursor == 71  # not 80: "d" is still to come
    assert seen == [None, "50", "61", "70"]


async def test_a_shape_hook_reshapes_answers_and_a_raw_body_is_sent_as_bytes(monkeypatch):
    class Hooks:
        SHAPED = frozenset({"get"})

        @staticmethod
        def shape(kind, name, body):
            return {"wrapped": body, "kind": kind} if name == "get" else body

        @staticmethod
        def build_body(action, args, body):
            return executor.Raw(b"--b\r\nhello\r\n--b--", "multipart/related; boundary=b") if action == "make" else body

    monkeypatch.setitem(hooks.registered, "acme", Hooks)
    m = manifest(hooks=["shape", "build_body"])
    seen = []

    def handler(r):
        seen.append((r.headers.get("content-type"), r.content))
        return json_answer({"id": 1})

    async with calls(handler, m) as c:
        assert await c.action(m.action("get"), {"id": "1"}) == {"wrapped": {"id": 1}, "kind": "action"}
        assert await c.action(m.action("make"), {"name": "z"}) == {"id": 1}
        preview = c.preview(c.build(m.action("make").request, c.names(args={"name": "z"}), action="make"))
    assert seen[1] == ("multipart/related; boundary=b", b"--b\r\nhello\r\n--b--")
    assert preview["body"] == "<17 bytes of multipart/related; boundary=b>"
    assert hooks.shaped(m) == {"get"} and hooks.shaped(manifest()) == set()


async def test_a_text_answer_comes_back_as_its_text_and_now_is_a_template_name():
    m = manifest(actions=[
        {"name": "get", "title": "Get", "description": "d", "effect": "read",
         "request": {"method": "GET", "path": "/doc", "query": {"at": "{{ now }}"}}},
    ])  # fmt: skip
    seen = []

    def handler(r):
        seen.append(r.url.params["at"])
        return httpx.Response(200, text="Hello\nworld", headers={"content-type": "text/plain; charset=utf-8"})

    async with calls(handler, m) as c:
        assert await c.action(m.action("get"), {}) == {"value": "Hello\nworld"}
    assert seen[0].endswith("Z") and seen[0][:2] == "20" and "T" in seen[0]


def _fetching(follow: bool):
    knowledge = {
        "changes": {"request": {"method": "GET", "path": "/files"}, "items_path": "files", "id_path": "id",
                    "rev_path": "rev"},
        "fetch": {"request": {"method": "GET", "path": "/files/{{ item.id }}/content"}, "follow_redirect": follow},
    }  # fmt: skip
    return manifest(knowledge=knowledge, allowed_hosts=["{{ params.sub }}.acme.test", "*.files.acme.test"])


async def test_a_knowledge_fetch_follows_one_redirect_to_its_own_hosts_without_the_credential():
    seen = []

    def handler(r):
        seen.append(r)
        if r.url.host == "demo.acme.test":
            return httpx.Response(302, headers={"Location": "https://dl.files.acme.test/x?sig=abc"})
        return httpx.Response(200, content=b"the text", headers={"content-type": "text/plain"})

    m = _fetching(True)
    async with calls(handler, m) as c:
        ans = await c.fetch(m.knowledge.fetch, {}, {"id": "f1"})
    assert ans.content == b"the text"
    assert seen[0].headers["authorization"] == "Bearer k1"
    assert str(seen[1].url) == "https://dl.files.acme.test/x?sig=abc" and "authorization" not in seen[1].headers


@pytest.mark.parametrize(
    "location",
    ["https://evil.example.com/x", "http://dl.files.acme.test/x", "https://169.254.169.254/latest/meta-data"],
)
async def test_a_knowledge_fetch_redirect_elsewhere_is_refused(location):
    async with calls(lambda r: httpx.Response(302, headers={"Location": location}), _fetching(True)) as c:
        with pytest.raises(InvalidInput, match=r"may (not )?call"):
            await c.fetch(c.manifest.knowledge.fetch, {}, {"id": "f1"})


async def test_a_knowledge_fetch_follows_no_redirect_unless_its_manifest_says_so_and_only_one():
    hops = iter([
        httpx.Response(302, headers={"Location": "https://a.files.acme.test/1"}),
        httpx.Response(302, headers={"Location": "https://b.files.acme.test/2"}),
    ])  # fmt: skip
    async with calls(lambda r: next(hops), _fetching(True)) as c:
        with pytest.raises(ConnectorError, match="redirect"):
            await c.fetch(c.manifest.knowledge.fetch, {}, {"id": "f1"})
    async with calls(lambda r: httpx.Response(302, headers={"Location": "https://a.files.acme.test/1"}),
                     _fetching(False)) as c:  # fmt: skip
        with pytest.raises(ConnectorError, match="redirect"):
            await c.fetch(c.manifest.knowledge.fetch, {}, {"id": "f1"})


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (
            [{"message": "Required fields are missing: [LastName]", "errorCode": "REQUIRED_FIELD_MISSING"}],
            "Required fields are missing",
        ),  # Salesforce
        ({"error": "RecordInvalid", "description": "Record validation errors"}, "Record validation errors"),  # Zendesk
        ({"error": {"code": "ErrorItemNotFound", "message": "The item was not found"}}, "item was not found"),  # Graph
        (
            {
                "message": "Validation Failed",
                "errors": [
                    {"resource": "Issue", "code": "missing_field", "field": "title"},
                    {"resource": "Issue", "code": "custom", "message": "labels are not allowed"},
                ],
            },
            r"Validation Failed \(title: missing_field; labels are not allowed\)$",
        ),  # GitHub
        (
            {
                "error": "RecordInvalid",
                "description": "Record validation errors",
                "details": {
                    "subject": [{"description": "Subject: cannot be blank", "error": "BlankValue"}],
                    "group_id": [{"description": "is not valid"}],
                },
            },
            r"Record validation errors \(Subject: cannot be blank; group_id: is not valid\)$",
        ),  # Zendesk
        (
            {"error": {"message": "Operation Failed", "detail": "ACL restricts the record"}, "status": "failure"},
            r"Operation Failed \(ACL restricts the record\)$",
        ),  # ServiceNow
        (
            {
                "errors": [
                    {
                        "message": "Argument Validation Error",
                        "extensions": {"userPresentableMessage": "teamId must be a UUID."},
                    }
                ]
            },
            r"Argument Validation Error \(teamId must be a UUID\.\)$",
        ),  # Linear
        ({"error": {"message": "Not found", "errors": [{"message": "Not found"}]}}, "Not found$"),  # Google: once
    ],
)
async def test_providers_own_words_about_an_error_are_given(body, said):
    async with calls(lambda r: json_answer(body, 400)) as c:
        with pytest.raises(ConnectorError, match=said):
            await c.action(manifest().action("get"), {"id": "1"})


async def test_an_error_page_gives_its_title_not_its_html():
    page = "<html>\n<head><title>502 Bad Gateway</title></head><body><center>nginx</center></body></html>"
    async with calls(lambda r: httpx.Response(502, text=page)) as c:
        with pytest.raises(ConnectorError, match=r"Acme answered 502: 502 Bad Gateway$"):
            await c.action(manifest().action("get"), {"id": "1"})


@pytest.mark.parametrize(("exc", "said"), [
    (httpx.ReadTimeout(""), "demo.acme.test gave no answer in time (ReadTimeout)"),
    (httpx.RemoteProtocolError("x"), "demo.acme.test broke off before it answered (RemoteProtocolError)"),
])  # fmt: skip
async def test_a_write_nobody_answered_says_it_may_have_been_done(exc, said):
    """It said "cannot reach", as if nothing had been sent: people sent it again."""

    def handler(r):
        raise exc

    async with calls(handler) as c:
        with pytest.raises(ConnectorError) as err:
            await c.action(manifest().action("make"), {"name": "a"})
        assert str(err.value) == f"{said}: it may have been done, so look in Acme before you try again"
        with pytest.raises(ConnectorError) as err:
            await c.action(manifest().action("get"), {"id": "1"})
        assert str(err.value) == said


async def test_an_app_that_was_never_reached_says_so():
    def handler(r):
        raise httpx.ConnectTimeout("too slow")

    async with calls(handler) as c:
        with pytest.raises(ConnectorError, match=r"^cannot reach demo\.acme\.test: ConnectTimeout: too slow$"):
            await c.action(manifest().action("make"), {"name": "a"})


@pytest.mark.parametrize(("cid", "action", "args", "status", "body", "sent"), [
    ("slack", "post_message", {"channel": "C1", "text": "x"}, 200, {"ok": False, "error": "channel_not_found"}, False),
    ("slack", "post_message", {"channel": "C1", "text": "x"}, 200, {"ok": False, "error": "fatal_error"}, None),
    ("linear", "add_comment", {"issue": "ENG-1", "body": "x"}, 200,
     {"data": None, "errors": [{"message": "no", "extensions": {"type": "invalid input"}}]}, False),
    ("linear", "add_comment", {"issue": "ENG-1", "body": "x"}, 200,
     {"data": None, "errors": [{"message": "no", "extensions": {"type": "internal error"}}]}, None),
    ("linear", "add_comment", {"issue": "ENG-1", "body": "x"}, 200,
     {"data": {"commentCreate": {"success": True}}, "errors": [{"message": "no"}]}, None),
    ("github", "create_issue", {"owner": "a", "repo": "b", "title": "x"}, 422, {"message": "no"}, False),
    ("github", "create_issue", {"owner": "a", "repo": "b", "title": "x"}, 502, {"message": "no"}, None),
])  # fmt: skip
async def test_a_refused_write_says_that_nothing_was_done(cid, action, args, status, body, sent):
    m = builtin()[cid]
    async with calls(lambda r: json_answer(body, status), m) as c:
        with pytest.raises(ConnectorError) as err:
            await c.action(m.action(action), args)
    assert err.value.sent is sent
