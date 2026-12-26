"""The generated Python client (DEV-6a, packages/client-python) against the API in process, and its conventions
(retries with idempotency keys, Retry-After, rate limits, problem documents, pages, server-sent events) against
scripted answers (httpx.MockTransport). No network."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
from test_publish import greeter
from test_sandbox_mcp import serving

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "client-python"))
from agentcanvas_client import ApiError, AsyncClient, Client, Retry, WebhookError, verify_webhook
from agentcanvas_client._runtime import _SseParser

from agentcanvas.services.triggers import sign

P = "prj_default"


@pytest.fixture
async def api(app):
    async with AsyncClient("http://test", http=httpx.AsyncClient(transport=httpx.ASGITransport(app=app))) as c:
        yield c
        await c.http.aclose()


async def _greeter(api: AsyncClient) -> str:
    wf = await api.create_workflow(P, {"name": "Greeter"})
    await api.replace_workflow(wf["id"], {"ir": greeter(wf["id"], "Hello")}, if_match=str(wf["version"]))
    return wf["id"]


# ------------------------------------------------------------------------------------------ in process ----
async def test_the_client_builds_publishes_and_runs_a_workflow(api):
    wf = await _greeter(api)
    assert (await api.get_workflow(wf))["name"] == "Greeter"

    pub = await api.publish(wf, {}, idempotency_key="release-1")
    again = await api.publish(wf, {}, idempotency_key="release-1")  # a retry: done once, the first answer again
    assert again == pub and pub["api_key"], "the replay is the kept answer, new key and all"
    dep, key = pub["deployment"]["id"], pub["api_key"]

    runner = AsyncClient("http://test", token=key, http=api.http)
    result = await runner.api_run_wait(dep, {"input": {"who": "Ada"}})
    assert result["status"] == "success" and result["output"]["out"] == "Hello Ada"
    assert runner.rate_limit is not None and runner.rate_limit.remaining is not None  # RateLimit-* headers read

    async with await runner.api_run_stream(dep, {"input": {"who": "Bo"}}) as stream:
        assert stream.run_id and stream.thread_id
        events = [ev.json() async for ev in stream]
    assert events[-1]["type"] == "RUN_FINISHED" and any(e.get("type") == "RUN_STARTED" for e in events)


async def test_errors_are_problem_documents(api):
    with pytest.raises(ApiError) as e:
        await api.get_workflow("wf_missing")
    assert e.value.status == 404 and e.value.code == "not-found" and e.value.title
    with pytest.raises(ApiError) as e:
        await api.create_workflow(P, {"name": ""})  # type: ignore[typeddict-item]
    assert e.value.status == 422 and e.value.errors and e.value.errors[0]["loc"].startswith("body")


async def test_the_page_iterators_walk_every_page(api):
    wf = await _greeter(api)
    for message in ("one", "two", "three"):
        cur = await api.get_workflow(wf)
        await api.replace_workflow(wf, {"ir": greeter(wf, f"Hello {message}")}, if_match=str(cur["version"]))
        await api.create_version(wf, {"message": message})
    first = await api.list_versions(wf, limit=2)
    assert [v["message"] for v in first] == ["three", "two"]
    walked = [v["message"] async for v in api.iter_list_versions(wf, limit=2)]  # by X-Next-Cursor
    assert walked == ["three", "two", "one"]

    for name in ("A", "B"):
        await api.create_workflow(P, {"name": name})
    page = await api.list_workflows(P, limit=1)
    assert len(page["items"]) == 1 and page["next_cursor"]
    every = [w["id"] async for w in api.iter_list_workflows(P, limit=1)]  # by the envelope's next_cursor
    whole = (await api.list_workflows(P, limit=100))["items"]
    assert every == [w["id"] for w in whole] and len(every) >= 3


async def test_a_reused_key_with_another_request_is_refused(api):
    wf = await _greeter(api)
    await api.publish(wf, {}, idempotency_key="k")
    with pytest.raises(ApiError) as e:
        await api.publish(wf, {"message": "another"}, idempotency_key="k")
    assert e.value.status == 422 and e.value.code == "idempotency-key-reused"


# ------------------------------------------------------------------------------------------- scripted ----
def scripted(answers: list, seen: list[httpx.Request], **kw) -> Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = Client("https://ac.example/api", token="act_secret", transport=httpx.MockTransport(handler), **kw)
    client._sleep = waits.append  # type: ignore[method-assign]
    return client


waits: list[float] = []


@pytest.fixture(autouse=True)
def _no_waits():
    waits.clear()


def problem(status: int, code: str, **headers: str) -> httpx.Response:
    body = {"type": f"https://agentcanvas.dev/errors/{code}", "title": code, "status": status, "detail": "d"}
    return httpx.Response(status, json=body, headers={"content-type": "application/problem+json", **headers})


def test_a_rate_limited_run_is_sent_again_after_retry_after_with_the_same_key():
    seen: list[httpx.Request] = []
    answers = [
        problem(429, "rate-limited", **{"retry-after": "2", "ratelimit-remaining": "0"}),
        problem(409, "idempotency-key-in-use", **{"retry-after": "1"}),
        httpx.Response(200, json={"status": "success"}, headers={"ratelimit-limit": "60", "ratelimit-remaining": "59"}),
    ]
    api = scripted(answers, seen)
    assert api.api_run_wait("dep_1", {"input": {}}) == {"status": "success"}
    keys = {r.headers["idempotency-key"] for r in seen}
    assert len(seen) == 3 and len(keys) == 1, "every retry carries the first try's key"
    assert waits == [2.0, 1.0]
    assert api.rate_limit is not None and (api.rate_limit.limit, api.rate_limit.remaining) == (60, 59)
    assert seen[0].url == "https://ac.example/api/v1/deployments/dep_1/runs/wait"
    assert seen[0].headers["authorization"] == "Bearer act_secret" and json.loads(seen[0].content) == {"input": {}}


def timeouts(request: httpx.Request) -> tuple[float, float]:
    given = request.extensions["timeout"]
    return given["connect"], given["read"]


def test_an_operation_the_server_holds_is_waited_for_and_a_call_can_say_how_long():
    seen: list[httpx.Request] = []
    api = scripted([httpx.Response(200, json={}) for _ in range(8)], seen)
    api.get_workflow("wf")
    api.api_run_wait("dep", {"input": {}})
    api.run_test_cases("wf", {})
    api.publish("wf", {})
    api.publish("wf", {}, timeout=5)
    api.get_workflow("wf", timeout=90)
    api.request("GET", "/v1/me", timeout=7)
    assert [timeouts(r) for r in seen] == [
        (30, 30), (30, 330), (30, 1800), (30, 1800), (5, 5), (30, 90), (7, 7),
    ]  # fmt: skip

    seen.clear()
    api = scripted([httpx.Response(200, json={}) for _ in range(2)], seen, timeout=600)
    api.api_run_wait("dep", {"input": {}})
    api.get_workflow("wf")
    assert [timeouts(r) for r in seen] == [(600, 600), (600, 600)], "a longer timeout of the client is kept"

    seen.clear()
    api = scripted([httpx.Response(200, headers={"content-type": "text/event-stream"})], seen)
    api.run_events("run_1", timeout=5)
    assert timeouts(seen[0])[1] == 30, "a stream is not cut between its keep-alives"


def test_a_retry_waits_for_the_first_request_still_being_done():
    """The first try's answer was lost (a read timeout): the retry finds its key in use for longer than there are
    retries, and answers the first request's result, never the 409."""
    seen: list[httpx.Request] = []
    busy = [problem(409, "idempotency-key-in-use", **{"retry-after": "1"}) for _ in range(8)]
    api = scripted([httpx.ReadTimeout("slow"), *busy, httpx.Response(200, json={"status": "success"})], seen)
    assert api.api_run_wait("dep_1", {"input": {}}) == {"status": "success"}
    assert len(seen) == 10 and len({r.headers["idempotency-key"] for r in seen}) == 1
    assert waits[1:] == [1.0, 1.0, 2.0, 4.0, 5.0, 5.0, 5.0, 5.0]

    seen.clear()  # not for ever: as long as asked, or not at all
    busy = [problem(409, "idempotency-key-in-use", **{"retry-after": "1"}) for _ in range(9)]
    api = scripted(busy, seen, retry=Retry(max_in_use=3))
    with pytest.raises(ApiError) as e:
        api.publish("wf", {})
    assert e.value.code == "idempotency-key-in-use" and len(seen) == 3
    seen.clear()
    api = scripted([problem(409, "idempotency-key-in-use")], seen, retry=Retry(attempts=0))
    with pytest.raises(ApiError):
        api.publish("wf", {})
    assert len(seen) == 1


async def test_a_slow_run_over_a_real_connection_answers_its_result(app, api, monkeypatch):
    """On a socket: the client gives up on the first answer, the server goes on, and the retry gets that answer."""
    from agentcanvas.api.v1 import deployments

    pub = await api.publish(await _greeter(api), {})
    real, started = deployments._result, []

    async def slow(h):
        started.append(h.run_id)
        await asyncio.sleep(2.5)
        return await real(h)

    monkeypatch.setattr(deployments, "_result", slow)
    kw = {"token": pub["api_key"], "retry": Retry(attempts=1)}  # one retry, and more looks than that
    async with serving(app) as port, AsyncClient(f"http://127.0.0.1:{port}", **kw) as runner:
        result = await runner.api_run_wait(pub["deployment"]["id"], {"input": {"who": "Ada"}}, timeout=0.5)
    assert result["status"] == "success" and result["output"]["out"] == "Hello Ada"
    assert started == [result["run_id"]], "one run, answered by the retry"


def test_the_callers_own_key_is_sent():
    seen: list[httpx.Request] = []
    api = scripted([httpx.Response(200, json={})], seen)
    api.publish("wf_1", {}, idempotency_key="mine")
    assert seen[0].headers["idempotency-key"] == "mine"


def test_only_what_is_safe_to_repeat_is_sent_again():
    seen: list[httpx.Request] = []
    api = scripted([problem(503, "unavailable")], seen)
    with pytest.raises(ApiError) as e:
        api.rename_project("prj_1", {"name": "x"})  # a PATCH may have been done
    assert e.value.status == 503 and len(seen) == 1

    seen.clear()
    api = scripted([problem(503, "unavailable"), httpx.ReadError("lost"), httpx.Response(200, json={"id": "wf"})], seen)
    assert api.get_workflow("wf") == {"id": "wf"} and len(seen) == 3  # a GET is

    seen.clear()
    api = scripted([httpx.ReadError("lost")], seen)
    with pytest.raises(httpx.ReadError):
        api.rename_project("prj_1", {"name": "x"})

    seen.clear()
    api = scripted([httpx.ConnectError("refused"), httpx.Response(200, json={"id": "prj_1"})], seen)
    assert api.rename_project("prj_1", {"name": "x"}) == {"id": "prj_1"}  # never reached the server: sent again

    # creating something carries an Idempotency-Key, so it is safe too: sent again with the same one
    seen.clear()
    api = scripted([httpx.ReadError("lost"), httpx.Response(201, json={"id": "wf"})], seen)
    assert api.create_workflow("prj_1", {"name": "x"}) == {"id": "wf"} and len(seen) == 2
    assert seen[0].headers["Idempotency-Key"] == seen[1].headers["Idempotency-Key"]


def test_retries_stop_at_their_limit_and_at_a_long_retry_after():
    seen: list[httpx.Request] = []
    api = scripted([problem(429, "rate-limited", **{"retry-after": "1"})] * 3, seen, retry=Retry(attempts=2))
    with pytest.raises(ApiError) as e:
        api.get_workflow("wf")
    assert len(seen) == 3 and e.value.retry_after == 1.0

    seen.clear()
    api = scripted([problem(429, "rate-limited", **{"retry-after": "3600"})], seen)
    with pytest.raises(ApiError):
        api.get_workflow("wf")
    assert len(seen) == 1 and waits == [1.0, 1.0]  # (the first client's two waits) an hour is not waited for


def test_an_error_that_is_not_a_problem_document_is_still_an_api_error():
    api = scripted([httpx.Response(502, text="<html>bad gateway</html>")] * 4, [])
    with pytest.raises(ApiError) as e:
        api.get_workflow("wf")
    assert e.value.status == 502 and "bad gateway" in e.value.detail


def test_query_headers_and_path_are_sent_as_the_api_reads_them():
    seen: list[httpx.Request] = []
    api = scripted([httpx.Response(200, json=[]), httpx.Response(200, json={})], seen, org_id="org_2")
    api.list_versions("wf/1", limit=5, cursor=None)
    assert seen[0].url.raw_path.startswith(b"/api/v1/workflows/wf%2F1/versions?") and seen[0].url.params["limit"] == "5"
    assert "cursor" not in seen[0].url.params and seen[0].headers["x-org-id"] == "org_2"
    api.replace_workflow("wf", {"ir": {}}, if_match="3")
    assert seen[1].headers["if-match"] == "3" and seen[1].method == "PUT"


def test_page_iterators_follow_the_cursor():
    seen: list[httpx.Request] = []
    answers = [
        httpx.Response(200, json=[{"id": 1}, {"id": 2}], headers={"x-next-cursor": "c2"}),
        httpx.Response(200, json=[{"id": 3}]),
        httpx.Response(200, json={"items": [{"id": "a"}], "next_cursor": "n"}),
        httpx.Response(200, json={"items": [{"id": "b"}], "next_cursor": None}),
    ]
    api = scripted(answers, seen)
    assert [v["id"] for v in api.iter_list_versions("wf", limit=2)] == [1, 2, 3]
    assert [w["id"] for w in api.iter_list_workflows("prj", limit=1)] == ["a", "b"]
    assert [r.url.params.get("cursor") for r in seen] == [None, "c2", None, "n"]


def test_an_event_stream_is_read_event_by_event():
    body = (
        b': hello\n\nid: 1\ndata: {"type": "RUN_STARTED"}\n\n'
        b'event: note\ndata: one\ndata: two\n\ndata: {"type": "RUN_FINISHED"}'
    )
    seen: list[httpx.Request] = []
    answer = httpx.Response(200, content=body, headers={"content-type": "text/event-stream", "x-run-id": "run_1"})
    api = scripted([answer], seen)
    with api.api_run_stream("dep", {"input": {}}) as stream:
        events = list(stream)
    assert stream.run_id == "run_1" and stream.result is None
    assert [(e.event, e.id) for e in events] == [("message", "1"), ("note", "1"), ("message", "1")]
    assert events[0].json() == {"type": "RUN_STARTED"} and events[1].data == "one\ntwo"
    assert events[2].json()["type"] == "RUN_FINISHED"  # the last event needs no blank line after it

    api = scripted([httpx.Response(202, json={"run_id": "run_2", "thread_id": "t"})], [])
    stream = api.start_run("wf", {"input": {}, "stream": False})
    assert stream.result == {"run_id": "run_2", "thread_id": "t"} and list(stream) == []


def test_the_parser_follows_the_event_stream_format():
    p = _SseParser()
    lines = ["retry: 1500", "data:no-space", "", "", "id: bad\0id", "data: x", ""]
    events = [e for e in map(p.feed, lines) if e]
    assert [(e.data, e.retry, e.id) for e in events] == [("no-space", 1500, None), ("x", 1500, None)]


@pytest.mark.parametrize("size", [1, 2, 7, 1000])
def test_an_event_is_the_same_whatever_pieces_it_comes_in(size):
    """The AG-UI route writes JSON unescaped: U+2028 and U+0085 (text from PDFs) ended a line, and the event was cut."""
    text = (
        'event: note\r\ndata: {"t": "Zoë\u2028x\x85y"}\r\n\r\ndata: one\r\ndata: two\r\n\r\nevent: last\rdata: end\r\r'
    )
    raw = text.encode()
    pieces = [raw[i : i + size] for i in range(0, len(raw), size)]
    expected = [("note", '{"t": "Zoë\u2028x\x85y"}'), ("message", "one\ntwo"), ("last", "end")]
    kind = {"content-type": "text/event-stream"}

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers=kind, content=iter(pieces))

    with Client("https://ac.example/api", transport=httpx.MockTransport(answer)) as api:
        assert [(e.event, e.data) for e in api.api_ag_ui("dep", {})] == expected

    async def read() -> list[tuple[str, str]]:
        async def body():
            for piece in pieces:
                yield piece

        transport = httpx.MockTransport(lambda _: httpx.Response(200, headers=kind, content=body()))
        async with AsyncClient("https://ac.example/api", transport=transport) as api:
            return [(e.event, e.data) async for e in await api.api_ag_ui("dep", {})]

    assert asyncio.run(read()) == expected


def test_answers_that_are_not_json():
    api = scripted([httpx.Response(200, content=b"PK\x03\x04", headers={"content-type": "application/zip"}),
                    httpx.Response(204), httpx.Response(307, headers={"location": "https://trace"})], [])  # fmt: skip
    assert api.get_manifest("prj") == b"PK\x03\x04"
    assert api.delete_workflow("wf") is None
    assert api.open_trace("run") == "https://trace"


def test_credentials_come_from_the_environment_and_never_show(monkeypatch):
    monkeypatch.setenv("AGENTCANVAS_URL", "https://env.example/api/")
    monkeypatch.setenv("AGENTCANVAS_TOKEN", "acs_from_env")
    api = Client()
    assert api.base_url == "https://env.example/api" and api.token == "acs_from_env"
    assert "acs_" not in repr(api) and "acs_" not in str(vars(api).get("_headers"))
    monkeypatch.delenv("AGENTCANVAS_URL")
    with pytest.raises(ValueError, match="AGENTCANVAS_URL"):
        Client()


def test_a_workload_trades_its_identity_token_for_a_service_account_token(monkeypatch):
    monkeypatch.setenv("AGENTCANVAS_TOKEN", "act_must_not_be_sent")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/v1/auth/token-exchange"):
            return httpx.Response(200, json={"access_token": "acs_1h", "expires_in": 3600, "expires_at": "x",
                                             "token_id": "t", "org_id": "o", "token_type": "Bearer"})  # fmt: skip
        return httpx.Response(200, json={"id": "wf"})

    api = Client.from_workload_identity(
        "https://ac.example", service_account_id="sa_1", subject_token="jwt", transport=httpx.MockTransport(handler)
    )
    api.get_workflow("wf")
    assert "authorization" not in seen[0].headers
    assert json.loads(seen[0].content) == {"service_account_id": "sa_1", "subject_token": "jwt"}
    assert seen[1].headers["authorization"] == "Bearer acs_1h"


def test_a_token_can_be_a_function_asked_before_each_try():
    seen: list[httpx.Request] = []
    n = iter(range(1, 9))
    api = scripted([problem(429, "rate-limited"), httpx.Response(200, json={}), httpx.Response(200, json={})], seen)
    api.token = lambda: f"acs_{next(n)}"
    api.get_workflow("wf")
    api.get_workflow("wf")
    assert [r.headers["authorization"] for r in seen] == ["Bearer acs_1", "Bearer acs_2", "Bearer acs_3"]


class Exchange:
    """A server that trades identity tokens for one-hour tokens, on a clock the test moves."""

    def __init__(self, monkeypatch):
        self.now, self.subjects, self.sent, self.down = 1000.0, [], [], False
        monkeypatch.setattr("agentcanvas_client.client.time.monotonic", lambda: self.now)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if not request.url.path.endswith("/v1/auth/token-exchange"):
            self.sent.append(request.headers["authorization"].removeprefix("Bearer "))
            return httpx.Response(200, json={"id": "wf"})
        assert "authorization" not in request.headers, "an ended token never goes with the trade"
        if self.down:
            return problem(400, "invalid")
        self.subjects.append(json.loads(request.content)["subject_token"])
        return httpx.Response(200, json={"access_token": f"acs_{len(self.subjects)}", "expires_in": 3600})


def test_a_workloads_token_is_renewed_before_it_ends(monkeypatch):
    server = Exchange(monkeypatch)
    api = Client.from_workload_identity(
        "https://ac.example", service_account_id="sa_1", transport=httpx.MockTransport(server),
        subject_token=lambda: f"jwt-{len(server.subjects) + 1}",
    )  # fmt: skip
    api.get_workflow("wf")
    server.now += 3000  # 50 minutes: still good
    api.get_workflow("wf")
    server.now += 400
    api.get_workflow("wf")
    assert server.sent == ["acs_1", "acs_1", "acs_2"] and server.subjects == ["jwt-1", "jwt-2"]
    server.now, server.down = server.now + 3400, True  # a trade that fails while the token still works
    api.get_workflow("wf")
    assert server.sent[-1] == "acs_2"
    server.now += 300  # it ended
    with pytest.raises(ApiError):
        api.get_workflow("wf")


async def test_an_async_workloads_token_is_renewed_too(monkeypatch):
    server = Exchange(monkeypatch)

    async def subject() -> str:
        return f"jwt-{len(server.subjects) + 1}"

    async with await AsyncClient.from_workload_identity(
        "https://ac.example", service_account_id="sa_1", subject_token=subject, transport=httpx.MockTransport(server)
    ) as api:
        await asyncio.gather(*(api.get_workflow("wf") for _ in range(3)))
        server.now += 3600
        await asyncio.gather(*(api.get_workflow("wf") for _ in range(3)))
    assert server.sent == ["acs_1"] * 3 + ["acs_2"] * 3 and server.subjects == ["jwt-1", "jwt-2"]


# ----------------------------------------------------------------------------------- webhooks and callbacks ----
AT = 1_800_000_000
EVENT = '{"id": "evt_1", "type": "run.failed", "data": {"name": "Zoë"}}'.encode()


def _signed(secret: str = "whsec_a", at: int | str = AT, body: bytes = EVENT) -> dict[str, str]:
    """As every delivery, callback and release notice is signed (services/triggers.py)."""
    return {"X-AgentCanvas-Timestamp": str(at), "X-AgentCanvas-Signature": sign(secret, body, at)}


def test_verify_webhook_answers_what_agentcanvas_signed():
    event = json.loads(EVENT)
    assert verify_webhook("whsec_a", EVENT, _signed(), now=AT) == event
    assert verify_webhook("whsec_a", EVENT.decode(), httpx.Headers(_signed()), now=AT) == event
    assert verify_webhook(["whsec_new", "whsec_a"], EVENT, _signed(), now=AT) == event  # while the secret changes
    for off in (-300, 300):
        assert verify_webhook("whsec_a", EVENT, _signed(at=AT + off), now=AT) == event
    assert verify_webhook("whsec_a", EVENT, _signed(at=AT - 500), now=AT, tolerance=600) == event
    # packages/client-ts/test/client.test.ts checks the same value: both clients agree with the server
    assert sign("whsec_test", b"{}", AT) == "sha256=482e6337ac5272392d375c6fdc4d52a7e615dc2facedab0ffe155ddfd6a56e66"


@pytest.mark.parametrize(
    ("secret", "body", "headers"),
    [
        ("whsec_a", EVENT + b" ", _signed()),
        ("whsec_b", EVENT, _signed()),
        ("whsec_a", EVENT, {**_signed(), "X-AgentCanvas-Timestamp": str(AT + 1)}),
        ("whsec_a", EVENT, _signed(at=AT - 301)),
        ("whsec_a", EVENT, _signed(at=AT + 301)),
        ("whsec_a", EVENT, {}),
        ("whsec_a", EVENT, {**_signed(), "x-agentcanvas-signature": "sha256=00"}),  # sent twice
        ("whsec_a", EVENT, {**_signed(), "X-AgentCanvas-Signature": "sha256=é"}),
        *(("whsec_a", EVENT, _signed(at=at)) for at in ("", "-1", "1e9", "٣", "nan", "9" * 5000)),
    ],
)
def test_verify_webhook_refuses_everything_else(secret, body, headers):
    with pytest.raises(WebhookError):
        verify_webhook(secret, body, headers, now=AT)


def test_a_receivers_own_mistake_is_not_a_refusal():
    for secret in ("", [], ["whsec_a", ""]):
        with pytest.raises(TypeError):
            verify_webhook(secret, EVENT, _signed(""), now=AT)
    with pytest.raises(TypeError):
        verify_webhook("whsec_a", json.loads(EVENT), _signed(), now=AT)
