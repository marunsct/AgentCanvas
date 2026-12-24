"""Whose connection a business app block uses when it is set to choose by itself (`identity: auto`, FIX-10): the
organisation's service connection in a run nobody starts and in a published version's runs, whoever approves in them;
the person's own when they try a draft (an admin's draft uses the service connection when there is one). A run a
trigger started stays nobody's when a person answers its approval, so what comes after acts as before it."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from connector_kit import (  # noqa: F401 - fixtures
    ALICE,
    BOB,
    ORG,
    as_service,
    cclient,
    connect,
    enable,
    provider_for,
    settings,
)
from test_catalog import ch, workflow

from agentcanvas import connectors
from agentcanvas.connectors import blocks
from agentcanvas.connectors.manifest import builtin
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime.identity import CURRENT, RunIdentity
from agentcanvas.services import oauth
from agentcanvas.services.triggers import person_connectors

SENT = {"request": {"method": "POST", "url": "https://slack.com/api/chat.postMessage",
                    "json": {"channel": "C1", "text": "Hello"}},
        "response": {"json": {"ok": True, "channel": "C1", "ts": "1.2"}}}  # fmt: skip


def step(**config: Any) -> dict[str, Any]:
    return {"connector": "slack", "action": "post_message", "identity": "auto", "output": "posted",
            "arguments": {"channel": "C1", "text": "{{ state.summary }}"}, **config}  # fmt: skip


def wf_with(config: dict[str, Any]) -> Workflow:
    return workflow(
        channels=[ch("summary"), ch("posted", "object")],
        nodes=[("post", "connector.action", config)],
        flow=[("START", "post"), ("post", "END")],
    )


async def as_(ident: RunIdentity, identity: str = "auto") -> str:
    token = CURRENT.set(ident)
    try:
        return (await connectors.whose(identity, builtin()["slack"]))[1]
    finally:
        CURRENT.reset(token)


async def test_auto_is_the_service_connection_when_nobody_started_the_run(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    me = (await cclient.get("/v1/me", headers=BOB)).json()["id"]
    assert await as_(RunIdentity(ORG, None)) == oauth.SERVICE
    # a published version's run a person started or approved in: never the person's own account by surprise
    assert await as_(RunIdentity(ORG, me, service_ok=True, unattended=True)) == oauth.SERVICE
    assert await as_(RunIdentity(ORG, me)) == me  # a builder tries the draft: as themself
    assert await as_(RunIdentity(ORG, me, service_ok=True)) == me  # an admin, with no service connection yet
    await connect(cclient, fake, "slack", service=True)
    assert await as_(RunIdentity(ORG, me, service_ok=True)) == oauth.SERVICE  # tried as it will run
    assert await as_(RunIdentity(ORG, me)) == me  # still not a builder's to use
    with pytest.raises(oauth.ConnectionRequired):
        await as_(RunIdentity(ORG, None), "starter")  # the old settings mean what they did
    with pytest.raises(oauth.ConnectionRequired):
        await as_(RunIdentity(ORG, me), "service")


async def saved(c, wf: Workflow) -> Workflow:
    r = await c.post("/v1/projects/prj_default/workflows", json={"name": "Post"}, headers=ALICE)
    wf_id = r.json()["id"]
    wf = wf.model_copy(update={"id": wf_id})
    r = await c.put(f"/v1/workflows/{wf_id}", json={"ir": wf.model_dump(mode="json")},
                    headers={**ALICE, "If-Match": str(r.json()["version"])})  # fmt: skip
    assert r.status_code == 200, r.text
    return Workflow.model_validate(r.json()["ir"])


@pytest.mark.parametrize("identity", ["auto", "service"])
async def test_an_approved_trigger_run_goes_on_as_the_organisation(app, cclient, monkeypatch, identity):  # noqa: F811
    """A builder approves in a run a trigger started from the draft: the step after it still uses the service
    connection (it failed: "used by schedules, webhooks and published deployments, not by a draft run")."""
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack", service=True)
    wf = await saved(cclient, wf_with(step(approve=True, identity=identity)))
    h = await app.state.runner.start(wf, input={"summary": "Hello"}, thread_id="th_auto", origin="trigger")
    await asyncio.wait_for(app.state.runner.wait(h.run_id), 10)
    assert h.status == "interrupted", h.events[-1]
    fake.script = [SENT]
    r = await cclient.post("/v1/threads/th_auto/resume", json={"value": {"approved": True}}, headers=BOB)
    assert r.status_code == 200, r.text
    assert fake.script == [], r.text[-600:]
    # a new message there is the builder's own request: approving it does not lend them the service connection
    await cclient.post(f"/v1/workflows/{wf.id}/runs/stream", headers=BOB,
                       json={"input": {"summary": "Mine"}, "thread_id": "th_auto"})  # fmt: skip
    r = await cclient.post("/v1/threads/th_auto/resume", json={"value": {"approved": True}}, headers=BOB)
    assert r.status_code == 200 and "RUN_ERROR" in r.text, r.text[-600:]
    assert len([q for q in fake.requests if q.url.path.endswith("chat.postMessage")]) == 1


async def test_the_editor_says_what_auto_needs(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    wf = await saved(cclient, wf_with(step()))

    async def said() -> list[str]:
        r = await cclient.post(f"/v1/workflows/{wf.id}/validate", headers=ALICE)
        return [d["message"] for d in r.json() if d["code"] == "W062"]

    (message,) = await said()
    assert "on a schedule, a trigger and once published" in message and "not connected yet" in message
    await connect(cclient, fake, "slack", service=True)
    assert await said() == []


def test_what_stops_a_block_in_a_run_nobody_starts():
    assert blocks.identity_of(step()) == "auto" and blocks.identity_of({}) == "starter"  # what exists is unchanged
    assert blocks.unattended_problem({}, "active") == "starter"
    assert blocks.unattended_problem(step(), "active") is None
    assert blocks.unattended_problem(step(), None) == "missing"
    assert blocks.unattended_problem(step(identity="service"), "reconnect") == "reconnect"
    doc = wf_with(step()).model_dump(mode="json")
    assert person_connectors(doc) == []
    doc["nodes"][0]["config"].pop("identity")
    assert person_connectors(doc) == ["post"]


async def test_auto_runs_as_a_scheduled_run_would(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack", service=True)
    fake.script = [SENT]
    with as_service():
        out = await connectors.execute("slack", "post_message", {"channel": "C1", "text": "Hello"}, "auto")
    assert out == {"channel": "C1", "ts": "1.2"} and fake.script == []
