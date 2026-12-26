"""Requests nobody means to send, and somebody does: an address that is none, a day outside the calendar, half an
emoji, a step that is gone. Each is the request's fault, so the answer is a 422 that says what is wrong, never a 500,
and nothing is kept that later answers trip over."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from test_experiments import setup

from agentcanvas.api.v1 import protocols
from agentcanvas.ir.models import Workflow

PROJECT = "/v1/projects/prj_default"
UNREADABLE = ["http://[::1", "http://example.com:99999/x", "https://[example.com]/x"]


@pytest.mark.parametrize("url", UNREADABLE)
async def test_an_address_nobody_can_read_is_refused_wherever_it_is_sent(api_client, url):
    kb = (await api_client.post(f"{PROJECT}/knowledge", json={"sample": "handbook"})).json()["id"]
    sent = [
        await api_client.post(f"/v1/knowledge/{kb}/documents/url", json={"url": url}),
        await api_client.post(f"/v1/knowledge/{kb}/documents/sitemap", json={"url": url}),
        await api_client.put("/v1/org/notifications", json={"webhook_url": url}),
        await api_client.put("/v1/connections/clients", json={"server_url": url, "client_id": "c"}),
    ]
    assert [r.status_code for r in sent] == [422] * 4, [r.text[:200] for r in sent]
    assert "address" in sent[0].json()["detail"]


async def test_another_value_error_is_still_a_bug(app):
    async def boom():
        raise ValueError("not a word about it")

    app.add_api_route("/v1/_test/value", boom)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/v1/_test/value")
    assert r.status_code == 500 and "not a word" not in r.text and r.json()["request_id"]


async def test_half_a_character_is_refused_and_a_whole_one_kept(api_client):
    """What `text.slice(0, n)` leaves of an emoji: SQLite kept it, and no list with the row could be shown again."""
    wf, _ = await setup(api_client)
    url = f"/v1/workflows/{wf}/test-cases"
    for half in (rb"\ud83d", rb"\uDE00", b"\xed\xa0\xbd", rb"\ude00\ud83d"):
        for body in (b'{"name": "n", "input": {"who": "cut %s"}}', b'{"name": "cut %s", "input": {}}'):
            r = await api_client.post(url, content=body % half, headers={"content-type": "application/json"})
            assert r.status_code == 422 and "half a character" in r.json()["detail"], (half, r.text[:200])
    for whole in (rb"\ud83d\ude00", "😀".encode(), rb"\\ud83d"):  # the last: a backslash and five letters
        body = b'{"name": "n", "input": {"who": "%s"}}' % whole
        r = await api_client.post(url, content=body, headers={"content-type": "application/json"})
        assert r.status_code < 300, r.text[:200]
    shown = (await api_client.get(url)).json()
    assert [c["input"]["who"] for c in shown][-3:] in (["😀", "😀", "\\ud83d"], ["\\ud83d", "😀", "😀"])


async def test_a_day_at_the_edge_of_the_calendar_is_refused(api_client):
    edge = "0001-01-01T00:00:00+14:00"  # before year 1 in UTC
    r = await api_client.post("/v1/org/incidents", json={"title": "Wrong refund", "occurred_at": edge})
    assert r.status_code == 422, r.text[:200]
    row = (await api_client.post("/v1/org/incidents", json={"title": "Wrong refund"})).json()["id"]
    r = await api_client.patch(f"/v1/org/incidents/{row}", json={"reported_at": edge})
    assert r.status_code == 422, r.text[:200]


async def test_a_step_that_is_gone_is_refused(app, api_client):
    wf, _ = await setup(api_client)
    for path, body in (("subgraph", {"node_ids": ["n_gone"]}), ("inline", {"node_id": "n_gone"})):
        r = await api_client.post(f"/v1/workflows/{wf}/refactor/{path}", json=body)
        assert r.status_code == 422 and "'n_gone'" in r.json()["detail"], r.text[:200]
    ir = Workflow.model_validate((await api_client.get(f"/v1/workflows/{wf}")).json()["ir"])
    h = await app.state.runner.start(ir, input={"who": "Ada"}, thread_id="th_gone")
    await asyncio.wait_for(h.done.wait(), 15)
    last = (await api_client.get("/v1/threads/th_gone/history")).json()[0]["checkpoint_id"]
    edit = {"values": {"who": "Bo"}, "as_node": "n_gone", "checkpoint_id": last}
    for path in ("state", "fork"):
        r = await api_client.post(f"/v1/threads/th_gone/{path}", json=edit)
        assert r.status_code == 422 and "n_gone" in r.json()["detail"], r.text[:200]


async def test_a_cursor_of_other_digits_is_unknown(api_client):
    """`"²".isdigit()` is true, and `int("²")` fails."""
    r = await api_client.get("/v1/memory/items", params={"namespace": "a", "cursor": "²"})
    assert r.status_code == 422 and "cursor" in r.json()["detail"], r.text[:200]


@pytest.mark.parametrize("sent", ["é", "a", "/w==", "=?base64?"])
def test_a_mirrored_header_that_is_no_base64_says_nothing(sent):
    assert protocols._header_value(f"=?base64?{sent}?=") is None
    assert protocols._header_value("=?base64?w6k=?=") == "é" and protocols._header_value(sent) == sent
