"""DEV-4: an organisation's event webhooks: signed, filtered by type and project, retried, logged, sent again on
request, and never carrying what a run was asked or answered."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update
from test_protocols import _publish
from test_publish import bearer, make_greeter

from agentcanvas.db.models import EventDelivery, EventSubscription
from agentcanvas.services import outbound

HOOK = "https://events.example.com/agentcanvas"
MARKER = "Zebra-7731"  # a run's input: it must never reach an event webhook


class Receiver:
    """The organisation's endpoint: answers with the statuses it is given, in turn (then 200), and keeps what it got."""

    def __init__(self, *statuses: int):
        self.statuses, self.got = list(statuses), []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.got.append(request)
        return httpx.Response(self.statuses.pop(0) if self.statuses else 200)

    def of(self, type_: str) -> list[dict]:
        return [json.loads(r.content) for r in self.got if r.headers["x-agentcanvas-event"] == type_]


@pytest.fixture
def receiver(monkeypatch) -> Receiver:
    r = Receiver()
    monkeypatch.setattr(
        outbound, "client_factory", lambda public_only: httpx.AsyncClient(transport=httpx.MockTransport(r.handle))
    )
    return r


async def _webhook(api, types: list[str], **extra) -> dict:
    res = await api.post("/v1/org/webhooks", json={"url": HOOK, "types": types, **extra})
    assert res.status_code == 201, res.text
    return res.json()


def _verified(request: httpx.Request, secret: str) -> dict:
    stamp = request.headers["x-agentcanvas-timestamp"]
    expected = "sha256=" + hmac.new(secret.encode(), f"{stamp}.".encode() + request.content, hashlib.sha256).hexdigest()
    assert hmac.compare_digest(request.headers["x-agentcanvas-signature"], expected)
    return json.loads(request.content)


async def _run(api, dep: str, key: str, who: str = MARKER) -> dict:
    res = await api.post(f"/v1/deployments/{dep}/runs/wait", json={"input": {"who": who}}, headers=bearer(key))
    assert res.status_code == 200, res.text
    return res.json()


async def test_a_finished_run_is_sent_signed_with_ids_only(app, api_client, receiver):
    hook = await _webhook(api_client, ["run.completed", "run.failed"])
    assert hook["secret"].startswith("whsec_") and hook["types"] == ["run.completed", "run.failed"]
    async with app.state.db.sessionmaker() as s:  # the secret is kept encrypted, never in clear
        stored = await s.scalar(select(EventSubscription.secret).where(EventSubscription.id == hook["id"]))
        assert stored and hook["secret"].encode() not in stored
    listed = (await api_client.get("/v1/org/webhooks")).json()
    assert [h["id"] for h in listed] == [hook["id"]] and "secret" not in listed[0]
    dep, key = await _publish(api_client, await make_greeter(api_client))
    ran = await _run(api_client, dep, key)
    assert ran["output"]["out"] == f"Hello {MARKER}"
    attempted = await app.state.event_webhooks.tick()
    assert len(attempted) == 1
    [got] = receiver.got
    assert str(got.url) == HOOK and got.headers["x-agentcanvas-event"] == "run.completed"
    body = _verified(got, hook["secret"])
    assert set(body) == {"id", "type", "time", "org_id", "project_id", "data"}
    assert body["type"] == "run.completed" and body["org_id"] == "org_default" and body["project_id"] == "prj_default"
    assert body["data"]["run_id"] == ran["run_id"] and body["data"]["deployment_id"] == dep
    assert body["data"]["status"] == "success"
    assert MARKER not in got.content.decode()  # neither the input nor the answer
    assert got.headers["x-agentcanvas-delivery"] == attempted[0]
    [d] = (await api_client.get(f"/v1/org/webhooks/{hook['id']}/deliveries")).json()
    assert (d["status"], d["attempts"], d["last_status"], d["event_id"]) == ("delivered", 1, 200, body["id"])
    assert await app.state.event_webhooks.tick() == []  # once


async def test_a_webhook_gets_only_the_types_and_project_it_asked_for(app, api_client, receiver):
    await _webhook(api_client, ["run.failed"])
    other = (await api_client.post("/v1/projects", json={"name": "Elsewhere"})).json()
    await _webhook(api_client, ["*"], project_id=other["id"])
    publishes = await _webhook(api_client, ["deployment.published", "version.created"], project_id="prj_default")
    dep, key = await _publish(api_client, await make_greeter(api_client))
    await _run(api_client, dep, key)
    await app.state.event_webhooks.tick()
    assert sorted(json.loads(r.content)["type"] for r in receiver.got) == ["deployment.published", "version.created"]
    published = receiver.of("deployment.published")[0]
    assert published["data"]["deployment_id"] == dep and published["data"]["environment"] == "prod"
    assert published["data"]["semver"] and published["project_id"] == "prj_default"
    async with app.state.db.sessionmaker() as s:
        rows = (await s.scalars(select(EventDelivery))).all()
        assert {r.subscription_id for r in rows} == {publishes["id"]}
    receiver.got.clear()
    unpublishes = await _webhook(api_client, ["deployment.unpublished"])
    assert (await api_client.delete(f"/v1/deployments/{dep}")).status_code in (200, 204)
    await app.state.event_webhooks.tick()
    [gone] = receiver.of("deployment.unpublished")
    assert gone["data"]["deployment_id"] == dep
    assert len(receiver.got) == 1 and receiver.got[0].headers["x-agentcanvas-delivery"]
    assert unpublishes["id"]


async def test_a_failed_delivery_is_tried_again_and_can_be_sent_again(app, api_client, receiver):
    receiver.statuses = [503]
    hook = await _webhook(api_client, ["version.created"])
    wf = await make_greeter(api_client)
    assert (await api_client.post(f"/v1/workflows/{wf}/versions", json={"message": "first"})).status_code == 201
    job = app.state.event_webhooks
    [first] = await job.tick()
    async with app.state.db.sessionmaker() as s:
        row = await s.get(EventDelivery, first)
        assert (row.status, row.attempts, row.last_status, row.last_error) == ("pending", 1, 503, "answered 503")
        assert row.next_at > datetime.now(UTC) + timedelta(seconds=20)
        await s.execute(update(EventDelivery).values(next_at=datetime.now(UTC) - timedelta(seconds=1)))
        await s.commit()
    assert await job.tick() == [first]
    [d] = (await api_client.get(f"/v1/org/webhooks/{hook['id']}/deliveries")).json()
    assert (d["status"], d["attempts"]) == ("delivered", 2)
    assert len({r.headers["x-agentcanvas-delivery"] for r in receiver.got}) == 1
    again = await api_client.post(f"/v1/org/webhooks/{hook['id']}/deliveries/{first}/redeliver")
    assert again.status_code == 201, again.text
    assert again.json()["status"] == "delivered" and again.json()["id"] != first
    assert again.json()["event_id"] == d["event_id"]  # the receiver tells the repeat by the event's id
    bodies = [json.loads(r.content) for r in receiver.got]
    assert len(bodies) == 3 and len({b["id"] for b in bodies}) == 1
    listed = (await api_client.get(f"/v1/org/webhooks/{hook['id']}/deliveries", params={"limit": 1})).json()
    assert [x["id"] for x in listed] == [again.json()["id"]]  # newest first


async def test_the_test_button_and_a_switched_off_webhook(app, api_client, receiver):
    hook = await _webhook(api_client, ["version.created"])
    res = await api_client.post(f"/v1/org/webhooks/{hook['id']}/test")
    assert res.status_code == 200 and res.json()["status"] == "delivered" and res.json()["type"] == "webhook.test"
    _verified(receiver.got[-1], hook["secret"])
    # a new secret signs from now on, and is shown once
    patched = (await api_client.patch(f"/v1/org/webhooks/{hook['id']}", json={"new_secret": True})).json()
    assert patched["secret"] and patched["secret"] != hook["secret"]
    await api_client.post(f"/v1/org/webhooks/{hook['id']}/test")
    _verified(receiver.got[-1], patched["secret"])
    # switched off between the event and its delivery: given up, not sent
    wf = await make_greeter(api_client)
    await api_client.post(f"/v1/workflows/{wf}/versions", json={"message": "first"})
    await api_client.patch(f"/v1/org/webhooks/{hook['id']}", json={"active": False})
    sent = len(receiver.got)
    await app.state.event_webhooks.tick()
    assert len(receiver.got) == sent
    [d] = (await api_client.get(f"/v1/org/webhooks/{hook['id']}/deliveries", params={"status": "failed"})).json()
    assert d["type"] == "version.created" and "switched off" in d["last_error"]
    assert (await api_client.delete(f"/v1/org/webhooks/{hook['id']}")).status_code == 204
    assert (await api_client.get("/v1/org/webhooks")).json() == []


async def test_addresses_types_and_audit(app, api_client):
    for bad, why in [
        ("http://events.example.com/x", "https"),
        ("https://user:pw@events.example.com/x", "password"),
        ("https://169.254.169.254/latest/meta-data", "metadata"),
    ]:
        res = await api_client.post("/v1/org/webhooks", json={"url": bad, "types": ["run.failed"]})
        assert res.status_code == 422 and why in res.text, (bad, res.text)
    res = await api_client.post("/v1/org/webhooks", json={"url": HOOK, "types": ["run.exploded"]})
    assert res.status_code == 422 and "unknown event types" in res.text
    res = await api_client.post("/v1/org/webhooks", json={"url": HOOK, "types": ["run.failed"], "project_id": "prj_x"})
    assert res.status_code == 404
    types = (await api_client.get("/v1/org/webhook-event-types")).json()
    assert {t["type"] for t in types} == set(outbound.EVENT_TYPES) and all(t["description"] for t in types)
    hook = await _webhook(api_client, ["run.failed"])
    [entry] = (await api_client.get("/v1/org/audit", params={"action": "create_webhook"})).json()
    assert entry["target"] == f"webhook_id={hook['id']}" and hook["secret"] not in json.dumps(entry)
    assert HOOK not in json.dumps(entry)  # the host only: a path can hold a token


async def test_only_admins_manage_event_webhooks(app, api_client):
    from agentcanvas.api.deps import CurrentUser, current_user

    app.dependency_overrides[current_user] = lambda: CurrentUser(
        id="usr_dev", org_id="org_default", role="builder", memberships={"org_default": "builder"}
    )
    try:
        assert (await api_client.get("/v1/org/webhooks")).status_code == 403
        assert (await api_client.post("/v1/org/webhooks", json={"url": HOOK, "types": ["*"]})).status_code == 403
        assert (await api_client.get("/v1/org/webhook-event-types")).status_code == 200
    finally:
        app.dependency_overrides.pop(current_user, None)
