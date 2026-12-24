"""Deciding several waiting items at once (N7): each is checked, decided and audited on its own, and a refused one
holds back none of the others; the rows of a bulk run say which file and row they are."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select
from test_actions import CHANNELS, DRAFT, linear, make
from test_approvers import _member
from test_apps import app_on, publish
from test_batch_runs import settle, upload
from test_project_access import act

from agentcanvas.api.deps import current_user
from agentcanvas.db.models import AuditLog, InterruptTask, Run

APPROVE = {"id": "n_ok", "type": "core.approval", "name": "check", "config": {"show": "reply", "output": "decision"}}
AFTER = {"id": "n_after", "type": "core.set", "name": "after", "config": {"values": {"to": "{{ state.decision }}"}}}


@pytest.fixture
def as_user(app):
    yield lambda user_id, role, **extra: act(app, user_id, role, **extra)
    app.dependency_overrides.pop(current_user, None)


def job(**approve) -> dict:
    step = {**APPROVE, "config": {**APPROVE["config"], **approve}}
    return linear(DRAFT, step, AFTER, channels=CHANNELS)


async def waiting(api, wf: str, *who: str) -> list[str]:
    """One conversation a name, each waiting at the approval; their items, in that order."""
    ids = []
    for w in who:
        body = {"input": {"who": w}, "thread_id": f"th_{w}"}
        await api.post(f"/v1/workflows/{wf}/runs/stream", json=body)
        ids += [i["id"] for i in (await api.get("/v1/inbox")).json() if i["thread_id"] == f"th_{w}"]
    assert len(ids) == len(who)
    return ids


async def together(app, api, wf: str, ids: list[str], decision: str = "approve", **more):
    r = await api.post(f"/v1/workflows/{wf}/inbox/decisions", json={"interrupt_ids": ids, "decision": decision, **more})
    for h in list(app.state.runner.handles.values()):
        await asyncio.wait_for(h.done.wait(), 10)
    return r


async def test_several_approvals_are_decided_at_once_each_audited_on_its_own(app, api_client):
    wf = await make(api_client, job())
    a, b, c = await waiting(api_client, wf, "ada", "bo", "cy")
    r = await together(app, api_client, wf, [a, b, a])  # one named twice is decided once
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["decided"] == 2 and out["failed"] == 0 and [x["id"] for x in out["results"]] == [a, b]
    assert [i["id"] for i in (await api_client.get("/v1/inbox")).json()] == [c]
    r = await together(app, api_client, wf, [c], "reject")
    assert r.json()["decided"] == 1
    async with app.state.db.sessionmaker() as s:
        items = {x.id: x for x in await s.scalars(select(InterruptTask))}
        runs = {x.id: x.status for x in await s.scalars(select(Run))}
        log = [x for x in await s.scalars(select(AuditLog).order_by(AuditLog.id)) if "decide" in x.action]
    assert items[a].decision == {"approved": True} and items[c].decision == {"approved": False}
    assert [runs[x["run_id"]] for x in out["results"]] == ["success", "success"]
    assert [(x.action, x.target) for x in log] == [("decide", f"interrupt_id={i}") for i in (a, b, c)]
    assert all(x.actor_id == "usr_dev" and x.detail["payload_sha256"] and x.detail["kind"] == "approval" for x in log)
    assert log[0].detail["together"] == 2


async def test_a_refused_item_is_reported_and_holds_back_none_of_the_others(app, api_client, as_user):
    """Four eyes and who the step names are checked for each item, as for one decision."""
    wf = await make(api_client, job(approvers={"not_initiator": True}))
    await _member(app, "usr_two", "two@example.com", "builder")
    [mine] = await waiting(api_client, wf, "ada")
    as_user("usr_two", "builder")
    theirs, gone = await waiting(api_client, wf, "bo", "cy")
    as_user("usr_dev", "builder")
    assert (await together(app, api_client, wf, [gone])).json()["decided"] == 1
    r = await together(app, api_client, wf, [mine, gone, "int_nope", theirs])
    assert r.status_code == 200 and r.json()["decided"] == 1 and r.json()["failed"] == 3, r.text
    by = {x["id"]: x for x in r.json()["results"]}
    assert "started the run" in by[mine]["error"] and "already" in by[gone]["error"]
    assert "not found" in by["int_nope"]["error"] and by[theirs]["ok"] and by[theirs]["run_id"]
    assert [i["id"] for i in (await api_client.get("/v1/inbox")).json()] == [mine]
    async with app.state.db.sessionmaker() as s:
        targets = list(await s.scalars(select(AuditLog.target).where(AuditLog.action == "decide")))
    assert sorted(targets) == sorted([f"interrupt_id={gone}", f"interrupt_id={theirs}"])  # what was decided, only


async def test_own_runs_off_and_roles_hold_for_many_as_for_one(app, api_client, as_user):
    wf = await make(api_client, job())
    ids = await waiting(api_client, wf, "ada", "bo")
    r = await api_client.put("/v1/org/settings", json={"limits": {"approve_own_runs": False}})
    assert r.status_code == 200, r.text
    r = await together(app, api_client, wf, ids)
    assert r.json()["failed"] == 2 and all("you started" in x["error"] for x in r.json()["results"])
    await _member(app, "usr_v", "v@example.com", "viewer")
    as_user("usr_v", "viewer")
    assert (await together(app, api_client, wf, ids)).status_code == 403
    await _member(app, "usr_r", "r@example.com", "reviewer")
    as_user("usr_r", "reviewer")
    assert (await together(app, api_client, wf, ids)).json()["decided"] == 2


async def test_only_one_steps_approvals_of_one_workflow_go_together(app, api_client):
    wf = await make(api_client, job())
    ask = {"id": "n_ask", "type": "core.human_input", "name": "ask", "config": {"prompt": "Which?", "output": "to"}}
    other = await make(api_client, linear(DRAFT, ask, channels=CHANNELS))
    [a] = await waiting(api_client, wf, "ada")
    [q] = await waiting(api_client, other, "bo")
    r = await together(app, api_client, other, [q])
    assert r.status_code == 422 and "needs its own answer" in r.text
    r = await together(app, api_client, wf, [q])  # another workflow's item is not found through this one
    assert r.status_code == 200 and "not found" in r.json()["results"][0]["error"]
    assert (await together(app, api_client, wf, [f"i{n}" for n in range(51)])).status_code == 422
    assert (await together(app, api_client, wf, [])).status_code == 422
    async with app.state.db.sessionmaker() as s:  # the same workflow, another step
        s.add(InterruptTask(id="int_2", thread_id="th_ada", run_id=(await s.get(InterruptTask, a)).run_id,
                            canvas_node_id="n_other", kind="approval", payload={}, status="pending"))  # fmt: skip
        await s.commit()
    r = await together(app, api_client, wf, [a, "int_2"])
    assert r.status_code == 422 and "different steps" in r.text
    assert len((await api_client.get("/v1/inbox")).json()) == 3  # nothing was decided


async def test_a_bulk_runs_waiting_rows_are_found_and_say_which_row(app, api_client):
    wf = await make(api_client, job())
    dep = await publish(api_client, wf)
    await app_on(api_client, dep)
    batch = (await upload(api_client, dep, "who\nAda\nBo\n", "people.csv")).json()
    await settle(app, batch["id"])
    [other] = await waiting(api_client, wf, "cy")
    rows = (await api_client.get("/v1/inbox", params={"batch_id": batch["id"]})).json()
    assert sorted((i["batch_row"], i["batch_name"], i["batch_id"]) for i in rows) == [
        (1, "people.csv", batch["id"]), (2, "people.csv", batch["id"]),
    ]  # fmt: skip
    [alone] = [i for i in (await api_client.get("/v1/inbox")).json() if i["id"] == other]
    assert alone["batch_id"] is None and alone["batch_row"] is None
    r = await together(app, api_client, wf, [i["id"] for i in rows])
    assert r.json()["decided"] == 2, r.text
    done = (await api_client.get(f"/v1/apps/{dep}/batches/{batch['id']}")).json()
    assert done["counts"]["success"] == 2 and done["counts"].get("waiting", 0) == 0


async def test_who_decides_and_why_you_may_not_are_said_in_the_readers_language(app, api_client):
    """The Inbox shows both sentences as the server wrote them, so they follow the reader's language (HELP-12)."""
    wf = await make(api_client, job(approvers={"people": ["lee@example.com"]}))
    await waiting(api_client, wf, "ada")
    [item] = (await api_client.get("/v1/inbox")).json()
    assert (item["deciders"], item["why_not"]) == (
        "lee@example.com", "this step may be decided only by: lee@example.com",
    )  # fmt: skip
    german = await api_client.put("/v1/org/settings", json={"limits": {"default_locale": "de"}})
    assert german.status_code == 200, german.text
    [item] = (await api_client.get("/v1/inbox")).json()
    assert item["why_not"] == "über diesen Schritt entscheiden nur: lee@example.com"
