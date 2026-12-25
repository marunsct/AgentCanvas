"""Staged rollouts (AIQ-03): a candidate version on part of a deployment's traffic (canary) or run again on its live
runs as dry runs nobody sees (shadow), compared with the live version and rolled back when a rule breaks."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select, update
from test_approvers import _member
from test_evaluators import new
from test_online import GREETS
from test_promotion import _rule
from test_publish import bearer, make_greeter, set_greeting
from test_roles import act_as

from agentcanvas.api.deps import current_user
from agentcanvas.db.models import AiIncident, AuditLog, Deployment, Run
from agentcanvas.services.rollout import ArmStats, RolloutRules, _breach, _waiting


@pytest.fixture
def as_user(app):
    yield lambda role, user_id="usr_dev": act_as(app, role, user_id)
    app.dependency_overrides.pop(current_user, None)


async def _two_versions(api) -> tuple[str, dict, str, str]:
    """A greeter live in prod saying Hello (v1) and a candidate saying Hey (v2, published to staging)."""
    wf = await make_greeter(api)
    prod = (await api.post(f"/v1/workflows/{wf}/publish", json={})).json()
    await set_greeting(api, wf, "Hey")
    staging = (await api.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"})).json()
    return wf, prod["deployment"], prod["api_key"], staging["deployment"]["version_id"]


async def _ask(api, dep: str, key: str, who: str = "Ada", user_id: str | None = None, thread: str | None = None):
    body: dict = {"input": {"who": who}}
    if user_id:
        body["user_id"] = user_id
    if thread:
        body["thread_id"] = thread
    r = await api.post(f"/v1/deployments/{dep}/runs/wait", json=body, headers=bearer(key))
    assert r.status_code == 200, r.text
    out = r.json()
    return out["output"]["out"].split()[0], out["thread_id"]


async def _start(api, dep: str, status: int = 201, **body) -> dict:
    r = await api.post(f"/v1/deployments/{dep}/rollout", json=body)
    assert r.status_code == status, r.text
    return r.json()


async def test_a_canary_sends_a_share_of_new_conversations_and_they_stay(app, api_client):
    wf, dep, key, v2 = await _two_versions(api_client)
    ro = await _start(api_client, dep["id"], version=v2, steps=[50, 100])
    assert (ro["status"], ro["mode"], ro["percent"], ro["step"]) == ("active", "canary", 50, 0)
    assert ro["live_version_id"] == dep["version_id"] and ro["candidate_semver"] != ro["live_semver"]
    again = await api_client.post(f"/v1/deployments/{dep['id']}/rollout", json={"version": v2})
    assert again.status_code == 409 and "rollout already" in again.json()["detail"]

    said = {u: await _ask(api_client, dep["id"], key, user_id=u) for u in (f"u{i}" for i in range(16))}
    greetings = {g for g, _ in said.values()}
    assert greetings == {"Hello", "Hey"}  # both versions serve new conversations
    for u, (g, _) in said.items():  # an end user keeps getting the same version
        assert (await _ask(api_client, dep["id"], key, user_id=u))[0] == g
    hey = next(t for g, t in said.values() if g == "Hey")
    # a conversation that began on the candidate stays there, although live could resume it
    assert (await _ask(api_client, dep["id"], key, thread=hey))[0] == "Hey"
    async with app.state.db.sessionmaker() as s:
        versions = set((await s.scalars(select(Run.workflow_version_id))).all())
    assert versions == {dep["version_id"], v2}

    got = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()
    cmp = got["comparison"]
    assert cmp["candidate"]["runs"] + cmp["live"]["runs"] == 33 and cmp["breach"] is None  # the same answers

    stopped = await api_client.post(f"/v1/deployments/{dep['id']}/rollout/abort", json={"reason": "not yet"})
    assert stopped.status_code == 200 and stopped.json()["status"] == "aborted"
    assert stopped.json()["reason"] == "not yet" and stopped.json()["ended_by"] == "usr_dev"
    for u in said:  # everyone is back on the live version; the candidate's conversation goes on there too
        assert (await _ask(api_client, dep["id"], key, user_id=u))[0] == "Hello"
    assert (await _ask(api_client, dep["id"], key, thread=hey))[0] == "Hello"
    assert (await api_client.post(f"/v1/deployments/{dep['id']}/rollout/abort", json={})).status_code == 404
    entry = (await api_client.get("/v1/org/audit", params={"action": "abort_rollout", "limit": 1})).json()[0]
    assert entry["detail"]["rollout"] == ro["id"]
    _ = wf


async def test_advancing_moves_through_the_steps_and_completes_as_a_release(app, api_client):
    wf, dep, key, v2 = await _two_versions(api_client)
    ro = await _start(api_client, dep["id"], version=v2, steps=[1, 100], message="try Hey")
    assert ro["percent"] == 1
    step = await api_client.post(f"/v1/deployments/{dep['id']}/rollout/advance", json={})
    assert step.status_code == 200 and (step.json()["step"], step.json()["percent"]) == (1, 100)
    assert {(await _ask(api_client, dep["id"], key, user_id=f"u{i}"))[0] for i in range(4)} == {"Hey"}
    deps = (await api_client.get(f"/v1/workflows/{wf}/deployments")).json()
    assert next(d for d in deps if d["id"] == dep["id"])["version_id"] == dep["version_id"]  # not released yet

    done = await api_client.post(f"/v1/deployments/{dep['id']}/rollout/advance", json={})
    assert done.status_code == 200 and done.json()["status"] == "completed"
    deps = (await api_client.get(f"/v1/workflows/{wf}/deployments")).json()
    assert next(d for d in deps if d["id"] == dep["id"])["version_id"] == v2
    newest = (await api_client.get(f"/v1/deployments/{dep['id']}/releases")).json()[0]
    assert (newest["action"], newest["version_id"], newest["message"]) == ("promote", v2, "try Hey")
    assert (await api_client.post(f"/v1/deployments/{dep['id']}/rollout/advance", json={})).status_code == 404
    history = (await api_client.get(f"/v1/deployments/{dep['id']}/rollouts")).json()
    assert [r["status"] for r in history["items"]] == ["completed"]


async def test_a_rollout_ends_when_the_deployment_changes_under_it(app, api_client):
    wf, dep, key, v2 = await _two_versions(api_client)
    await _start(api_client, dep["id"], version=v2, steps=[100])
    await set_greeting(api_client, wf, "Howdy")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    got = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()
    assert got["status"] == "aborted" and "another version" in got["reason"]
    assert (await _ask(api_client, dep["id"], key))[0] == "Howdy"


async def test_the_controller_rolls_back_a_candidate_that_scores_worse(app, api_client):
    wf, dep, key, v2 = await _two_versions(api_client)
    ev = await new(api_client, wf, "greets", "regex", GREETS)  # Hello passes, Hey fails
    body = {"evaluator_id": ev["id"]}
    assert (await api_client.post(f"/v1/deployments/{dep['id']}/online-evaluators", json=body)).status_code == 201
    async with app.state.db.sessionmaker() as s:  # a high-risk system: a rollback is an AI incident draft
        high = {"risk_class": "high"}
        await s.execute(update(Deployment).where(Deployment.id == dep["id"]).values(system_record=high))
        await s.commit()
    rules = {"min_runs": 3, "min_scores": 3, "max_error_rate_increase": None, "max_guard_block_rate_increase": None}
    ro = await _start(api_client, dep["id"], version=v2, steps=[50], rules=rules)
    assert await app.state.rollouts.tick() == []  # nothing to judge yet
    counts = {"Hello": 0, "Hey": 0}
    i = 0
    while min(counts.values()) < 3:
        g, _ = await _ask(api_client, dep["id"], key, user_id=f"u{i}")
        counts[g] += 1
        i += 1
    await app.state.online.work()
    assert await app.state.rollouts.tick() == [f"{ro['id']}:rolled_back"]
    got = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()
    assert got["status"] == "rolled_back" and "online score 0.00 against live's 1.00" in got["reason"]
    assert got["ended_by"] is None
    assert {(await _ask(api_client, dep["id"], key, user_id=f"u{j}"))[0] for j in range(i)} == {"Hello"}
    async with app.state.db.sessionmaker() as s:
        audit = await s.scalar(select(AuditLog).where(AuditLog.action == "rollout_rolled_back"))
        incident = await s.scalar(select(AiIncident).where(AiIncident.source_ref == f"rollout:{ro['id']}"))
    assert audit is not None and audit.detail["rollout_id"] == ro["id"] and audit.actor_id is None
    assert incident is not None and incident.status == "draft" and incident.source == "rollback"
    assert await app.state.rollouts.tick() == []  # ended: nothing more to check


async def test_a_healthy_canary_moves_on_by_itself_but_never_completes(app, api_client):
    from datetime import UTC, datetime, timedelta

    wf, dep, key, v2 = await _two_versions(api_client)
    rules = {"min_runs": 1, "advance_after_minutes": 5}
    ro = await _start(api_client, dep["id"], version=v2, steps=[50, 100], rules=rules)
    i = 0
    while (await _ask(api_client, dep["id"], key, user_id=f"u{i}"))[0] != "Hey":
        i += 1
    soon = datetime.now(UTC) + timedelta(minutes=1)
    assert await app.state.rollouts.tick(soon) == []  # healthy, but not for long enough
    later = datetime.now(UTC) + timedelta(minutes=6)
    assert await app.state.rollouts.tick(later) == [f"{ro['id']}:step 1"]
    much_later = datetime.now(UTC) + timedelta(minutes=60)
    assert await app.state.rollouts.tick(much_later) == []  # the last step: a person completes it
    got = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()
    assert (got["status"], got["percent"]) == ("active", 100)
    _ = wf


async def test_a_shadow_rollout_reruns_live_runs_as_hidden_dry_runs(app, api_client):
    wf, dep, key, v2 = await _two_versions(api_client)
    ev = await new(api_client, wf, "greets", "regex", GREETS)
    body = {"evaluator_id": ev["id"]}
    assert (await api_client.post(f"/v1/deployments/{dep['id']}/online-evaluators", json=body)).status_code == 201
    bad = await api_client.post(f"/v1/deployments/{dep['id']}/rollout", json={"version": v2, "mode": "shadow",
                                                                              "steps": [5]})  # fmt: skip
    assert bad.status_code == 422
    ro = await _start(api_client, dep["id"], version=v2, mode="shadow")
    assert (ro["mode"], ro["percent"], ro["steps"]) == ("shadow", 100, [100])

    r = await api_client.post(f"/v1/deployments/{dep['id']}/runs/wait", json={"input": {"who": "Ada"}},
                              headers=bearer(key))  # fmt: skip
    live = r.json()
    assert live["output"]["out"] == "Hello Ada"  # the caller gets the live version's answer only
    await app.state.rollouts.drain()
    shadows = [h for h in app.state.runner.handles.values() if h.origin == "shadow"]
    assert len(shadows) == 1
    await asyncio.wait_for(shadows[0].done.wait(), 10)
    await app.state.online.work()
    async with app.state.db.sessionmaker() as s:
        run = await s.scalar(select(Run).where(Run.origin == "shadow"))
    assert run is not None and run.workflow_version_id == v2 and run.status == "success"
    assert run.labels["shadow_of"] == live["run_id"] and run.labels["rollout"] == ro["id"]
    assert run.thread_id != live["thread_id"]
    # its score compares the candidate; the deployment's own scores (and drift alerts) leave it out
    scored = (await api_client.get(f"/v1/deployments/{dep['id']}/scored-runs")).json()
    assert [x["run_id"] for x in scored] == [live["run_id"]]
    cmp = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()["comparison"]
    assert (cmp["candidate"]["runs"], cmp["candidate"]["scored"], cmp["candidate"]["mean_score"]) == (1, 1, 0.0)
    assert (cmp["live"]["runs"], cmp["live"]["mean_score"]) == (1, 1.0)
    done = await api_client.post(f"/v1/deployments/{dep['id']}/rollout/advance", json={})
    assert done.json()["status"] == "completed"  # a shadow rollout completes on its first advance
    assert (await _ask(api_client, dep["id"], key))[0] == "Hey"


async def test_where_the_rule_asks_for_approval_the_rollout_waits_for_it(app, api_client, as_user):
    await _member(app, "usr_ann", "ann@example.com", "admin")
    wf, dep, key, v2 = await _two_versions(api_client)
    await _rule(api_client, "prod", required_approvals=1)
    as_user("builder")
    ro = await _start(api_client, dep["id"], version=v2, steps=[100])
    assert ro["status"] == "pending" and ro["release_request_id"]
    assert (await _ask(api_client, dep["id"], key))[0] == "Hello"  # nothing goes to the candidate yet
    early = await api_client.post(f"/v1/deployments/{dep['id']}/rollout/advance", json={})
    assert early.status_code == 409 and "approved" in early.json()["detail"]
    req = (await api_client.get(f"/v1/release-requests/{ro['release_request_id']}")).json()
    assert req["action"] == "rollout" and req["version_id"] == v2
    # its approvers see what approving starts (FIX-1: the Inbox reads it)
    plan = {k: req["rollout"][k] for k in ("id", "mode", "steps", "percent", "status")}
    assert plan == {"id": ro["id"], "mode": "canary", "steps": [100], "percent": 100, "status": "pending"}
    assert req["rollout"]["rules"]["min_runs"] == ro["rules"]["min_runs"]

    as_user("admin", "usr_ann")
    ok = await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})
    assert ok.status_code == 200, ok.text
    assert ok.json()["request"]["status"] == "approved" and ok.json()["deployment"] is None  # started, not released
    got = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()
    assert got["status"] == "active" and got["started_at"] is not None
    assert (await _ask(api_client, dep["id"], key))[0] == "Hey"

    as_user("builder")
    done = await api_client.post(f"/v1/deployments/{dep['id']}/rollout/advance", json={})
    assert done.json()["status"] == "completed"
    newest = (await api_client.get(f"/v1/deployments/{dep['id']}/releases")).json()[0]
    assert newest["approved_by"] == ["usr_ann"] and newest["request_id"] == req["id"]

    # a rollout whose request is turned down never starts
    await set_greeting(api_client, wf, "Howdy")
    v3 = (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"})).json()
    nxt = await _start(api_client, dep["id"], version=v3["deployment"]["version_id"])
    as_user("admin", "usr_ann")
    no = await api_client.post(f"/v1/release-requests/{nxt['release_request_id']}/reject", json={})
    assert no.status_code == 200
    got = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()
    assert got["status"] == "cancelled" and "rejected" in got["reason"]
    first = (await api_client.get(f"/v1/deployments/{dep['id']}/rollouts", params={"limit": 1})).json()
    params = {"limit": 1, "cursor": first["next_cursor"]}
    rest = (await api_client.get(f"/v1/deployments/{dep['id']}/rollouts", params=params)).json()
    assert [r["status"] for r in first["items"] + rest["items"]] == ["cancelled", "completed"]
    assert rest["next_cursor"] is None


def test_the_rules_compare_the_candidate_with_live():
    def arm(runs: int, errors: int = 0, blocked: int = 0, scored: int = 0, mean: float | None = None) -> ArmStats:
        return ArmStats(runs=runs, errors=errors, error_rate=errors / runs if runs else None, guard_blocked=blocked,
                        guard_block_rate=blocked / runs if runs else None, scored=scored, mean_score=mean)  # fmt: skip

    rules = RolloutRules()
    assert _breach(rules, arm(100, 2), arm(20, 1)) is None  # 5% against 2%: within 5 points
    assert "error rate 25%" in (_breach(rules, arm(100, 2), arm(20, 5)) or "")
    assert "guards stopped 30%" in (_breach(rules, arm(100), arm(20, blocked=6)) or "")
    assert _breach(rules, arm(100, scored=50, mean=0.9), arm(20, scored=5, mean=0.1)) is None  # too few scores
    assert "online score" in (_breach(rules, arm(100, scored=50, mean=0.9), arm(20, scored=10, mean=0.7)) or "")
    off = RolloutRules(max_error_rate_increase=None, max_guard_block_rate_increase=None, max_score_drop=None)
    assert _breach(off, arm(100), arm(20, 20, 20, 20, 0.0)) is None


def test_cost_and_time_rules_compare_a_successful_runs_mean():
    def arm(ok: int, cost: float | None, seconds: float | None) -> ArmStats:
        return ArmStats(runs=ok, errors=0, error_rate=0, guard_blocked=0, guard_block_rate=0, scored=0, mean_score=None,
                        succeeded=ok, costed=ok, mean_cost_usd=cost, mean_seconds=seconds)  # fmt: skip

    assert _breach(RolloutRules(), arm(50, 0.01, 1), arm(50, 9, 900)) is None  # both rules are off unless asked for
    rules = RolloutRules(max_cost_increase=0.5, max_latency_increase=1)
    live = arm(50, 0.01, 2.0)
    assert _breach(rules, live, arm(20, 0.015, 4.0)) is None  # just as much as is allowed
    assert _breach(rules, live, arm(20, 0.02, 2.0)) == "a run costs $0.0200 against live's $0.0100 (allowed 50% more)"
    assert _breach(rules, live, arm(20, 0.01, 4.5)) == "a run takes 4.5 s against live's 2.0 s (allowed 100% more)"
    assert _breach(rules, live, arm(19, 1, 60)) is None and _breach(rules, arm(19, 0.01, 2), arm(20, 1, 60)) is None
    assert _waiting(rules, arm(3, 0.01, 2), arm(20, 0, 1), False) == "3 of 20 successful runs of the live version"
    assert _waiting(RolloutRules(), arm(3, 0.01, 2), arm(20, 0, 1), False) is None


async def test_the_controller_rolls_back_a_candidate_that_costs_more_or_takes_longer(app, api_client):
    from datetime import timedelta
    from decimal import Decimal

    _, dep, key, v2 = await _two_versions(api_client)
    for rule, word in (("max_cost_increase", "a run costs $0.0400"), ("max_latency_increase", "a run takes 40.0 s")):
        ro = await _start(api_client, dep["id"], version=v2, steps=[50], rules={"min_runs": 2, rule: 1})
        counts, i = {"Hello": 0, "Hey": 0}, 0
        while min(counts.values()) < 2:
            counts[(await _ask(api_client, dep["id"], key, user_id=f"{rule}{i}"))[0]] += 1
            i += 1
        async with app.state.db.sessionmaker() as s:
            for run in (await s.scalars(select(Run))).all():
                times = 4 if run.workflow_version_id == v2 else 1
                run.cost_usd, run.ended_at = Decimal("0.01") * times, run.started_at + timedelta(seconds=10 * times)
            await s.commit()
        cmp = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()["comparison"]
        assert (cmp["live"]["mean_cost_usd"], cmp["candidate"]["mean_seconds"]) == (0.01, 40.0)
        assert await app.state.rollouts.tick() == [f"{ro['id']}:rolled_back"]
        got = (await api_client.get(f"/v1/deployments/{dep['id']}/rollout")).json()
        assert word in got["reason"] and "(allowed 100% more)" in got["reason"]


async def test_mcp_and_a2a_callers_get_the_candidate_like_api_callers(app, api_client):
    from test_protocols import rpc

    _, dep, key, v2 = await _two_versions(api_client)
    await _start(api_client, dep["id"], version=v2, steps=[100])
    url, auth = f"/v1/deployments/{dep['id']}", bearer(key)
    tool = (await api_client.post(f"{url}/mcp", json=rpc("tools/list"), headers=auth)).json()["result"]["tools"][0]
    call = rpc("tools/call", {"name": tool["name"], "arguments": {"who": "Ada"}})
    assert "Hey Ada" in (await api_client.post(f"{url}/mcp", json=call, headers=auth)).text
    message = {
        "role": "user",
        "messageId": "m1",
        "kind": "message",
        "parts": [{"kind": "data", "data": {"who": "Ada"}}],
    }
    sent = await api_client.post(f"{url}/a2a", json=rpc("message/send", {"message": message}), headers=auth)
    assert "Hey Ada" in sent.text, sent.text
    async with app.state.db.sessionmaker() as s:
        assert set((await s.scalars(select(Run.workflow_version_id))).all()) == {v2}


def test_online_alert_rules_are_judged_on_the_candidates_own_scores():
    """N6: an alert of the deployment mixes both versions, so one that live caused rolled the candidate back."""
    from agentcanvas.db.models import OnlineEvaluator
    from agentcanvas.services.rollout import _own_alert

    def said(cand, live, **online) -> str:
        return _own_alert(RolloutRules(), [("greets", OnlineEvaluator(**online))], live, cand) or ""

    good, poor = {"greets": (30, 0.9)}, {"greets": (30, 0.4)}
    assert "own mean 0.40 is below 0.7" in said(poor, good, alert_below=0.7)
    assert said(good, poor, alert_below=0.7) == ""  # live is what is bad
    assert said(poor, poor, alert_below=0.7) == ""  # and no worse than live is no reason to go back to live
    assert "against live's 0.90" in said(poor, good, alert_drop=0.2)
    assert said({"greets": (9, 0.0)}, good, alert_below=0.7, alert_drop=0.2) == ""  # too few of its own
    assert said(poor, {"greets": (2, 0.9)}, alert_drop=0.2) == ""  # too few of live's to compare with
    assert "below 0.7" in said(poor, {}, alert_below=0.7)  # a floor needs no comparison


async def test_a_canary_ignores_an_alert_live_caused_and_says_what_it_waits_for(app, api_client):
    from datetime import UTC, datetime, timedelta

    from agentcanvas.db.models import EvalAlert

    wf, dep, key, v2 = await _two_versions(api_client)
    ev = await new(api_client, wf, "says", "regex", {**GREETS, "pattern": "Hey"})  # only the candidate passes
    body = {"evaluator_id": ev["id"], "alert_below": 0.9, "min_samples": 2}
    assert (await api_client.post(f"/v1/deployments/{dep['id']}/online-evaluators", json=body)).status_code == 201
    rules = {"min_runs": 2, "min_scores": 2, "advance_after_minutes": 5}
    ro = await _start(api_client, dep["id"], version=v2, steps=[50, 100], rules=rules)
    url = f"/v1/deployments/{dep['id']}/rollout"
    waits = (await api_client.get(url)).json()["comparison"]
    assert waits["judged"] is False and waits["waiting_for"] == (
        "0 of 2 finished runs of the candidate; 0 of 2 online scores of the candidate; "
        "0 of 2 online scores of the live version")  # fmt: skip
    counts, i = {"Hello": 0, "Hey": 0}, 0
    while min(counts.values()) < 2:
        counts[(await _ask(api_client, dep["id"], key, user_id=f"u{i}"))[0]] += 1
        i += 1
    later = datetime.now(UTC) + timedelta(minutes=6)
    assert await app.state.rollouts.tick(later) == []  # enough runs, but nothing scored yet: it does not move on
    waits = (await api_client.get(url)).json()["comparison"]
    assert waits["judged"] and "online scores of the candidate" in waits["waiting_for"]
    await app.state.online.work()
    async with app.state.db.sessionmaker() as s:  # live's scores opened a drift alert, which used to roll it back
        assert await s.scalar(select(EvalAlert.kind).where(EvalAlert.resolved_at.is_(None))) == "below"
    assert await app.state.rollouts.tick(later) == [f"{ro['id']}:step 1"]
    now = (await api_client.get(url)).json()["comparison"]
    assert (now["breach"], now["waiting_for"]) == (None, None)
    low, high = now["candidate"]["error_interval"]
    assert low == 0.0 and high > 0.1  # no error in a few runs says little


async def _ran(app, wf: str, dep: str, version: str, n: int, ago_s: float, took: float, **run) -> None:
    """`n` successful runs of a version, each in a conversation of its own, started `ago_s` seconds ago."""
    from datetime import UTC, datetime, timedelta

    from agentcanvas.db.models import Thread
    from agentcanvas.ids import new_id

    at = datetime.now(UTC) - timedelta(seconds=ago_s)
    async with app.state.db.sessionmaker() as s:
        for _ in range(n):
            thread = Thread(id=new_id("th"), workflow_id=wf, deployment_id=dep)
            s.add(thread)
            await s.flush()
            s.add(Run(id=new_id("run"), thread_id=thread.id, ir_hash="h", status="success", workflow_version_id=version,
                      started_at=at, ended_at=at + timedelta(seconds=took), **run))  # fmt: skip
        await s.commit()


async def _compared(api, dep: str) -> dict:
    return (await api.get(f"/v1/deployments/{dep}/rollout")).json()["comparison"]


async def test_both_versions_are_compared_over_the_same_hours(app, api_client):
    wf, dep, _, v2 = await _two_versions(api_client)
    v1, dep_id, day = dep["version_id"], dep["id"], 86_400
    await _ran(app, wf, dep_id, v1, 30, day, 4)  # a quiet yesterday
    await _start(api_client, dep_id, version=v2, steps=[50, 100], rules={"min_runs": 3, "max_latency_increase": 1})
    await _ran(app, wf, dep_id, v2, 3, 0, 9)  # the canary starts in the busy hour ...
    cmp = await _compared(api_client, dep_id)
    assert cmp["breach"] is None and cmp["waiting_for"] == "0 of 3 successful runs of the live version"
    assert (cmp["live"]["runs"], cmp["live"]["error_rate"], cmp["live"]["mean_seconds"]) == (30, 0.0, None)
    assert await app.state.rollouts.tick() == []
    await _ran(app, wf, dep_id, v1, 3, 0, 9)  # ... in which live is no quicker
    cmp = await _compared(api_client, dep_id)
    assert (cmp["breach"], cmp["waiting_for"], cmp["live"]["mean_seconds"], cmp["live"]["runs"]) == (None, None, 9.0, 3)
    await _ran(app, wf, dep_id, v2, 9, 0, 27)
    assert "a run takes 22.5 s against live's 9.0 s" in (await _compared(api_client, dep_id))["breach"]


async def test_a_canary_of_everyone_is_compared_with_the_days_before(app, api_client):
    wf, dep, _, v2 = await _two_versions(api_client)
    await _ran(app, wf, dep["id"], dep["version_id"], 3, 86_400, 4)
    await _start(api_client, dep["id"], version=v2, steps=[100], rules={"min_runs": 3, "max_latency_increase": 1})
    await _ran(app, wf, dep["id"], v2, 3, 0, 9)
    assert "a run takes 9.0 s against live's 4.0 s" in (await _compared(api_client, dep["id"]))["breach"]


async def test_a_model_without_a_price_is_unknown_to_the_cost_rule_not_free(app, api_client):
    from datetime import UTC, datetime, timedelta

    wf, dep, _, v2 = await _two_versions(api_client)
    v1, dep_id, tokens = dep["version_id"], dep["id"], {"tokens_in": 100, "tokens_out": 100}
    rules = {"min_runs": 3, "max_cost_increase": 0.5, "advance_after_minutes": 5}
    ro = await _start(api_client, dep_id, version=v2, steps=[50, 60], rules=rules)
    await _ran(app, wf, dep_id, v1, 3, 0, 1, cost_usd=0.01, models=["openai:gpt-5.5"], **tokens)
    await _ran(app, wf, dep_id, v2, 3, 0, 1, models=["openai:acme-tuned"], **tokens)  # counted as $0
    cmp = await _compared(api_client, dep_id)
    assert cmp["candidate"]["mean_cost_usd"] is None and cmp["candidate"]["unpriced"] == ["openai:acme-tuned"]
    assert cmp["live"]["mean_cost_usd"] == 0.01 and cmp["breach"] is None
    assert cmp["waiting_for"] == (
        "a price for openai:acme-tuned (Settings > Models): what a run of the candidate costs is not known"
    )
    later = datetime.now(UTC) + timedelta(minutes=6)
    assert await app.state.rollouts.tick(later) == []  # so it does not move on by itself

    price = {"model_id": "openai:acme-tuned", "price_in_per_mtok": 5, "price_out_per_mtok": 5}
    r = await api_client.put("/v1/org/models", json=price)
    assert r.status_code == 200, r.text
    cmp = await _compared(api_client, dep_id)  # what ran before the price was entered still has no known cost
    assert cmp["waiting_for"] == "0 of 3 successful runs of the candidate with a known cost"
    await _ran(app, wf, dep_id, v2, 3, 0, 1, cost_usd=0.03, models=["openai:acme-tuned"], **tokens)
    assert await app.state.rollouts.tick(later) == [f"{ro['id']}:rolled_back"]
    got = (await api_client.get(f"/v1/deployments/{dep_id}/rollout")).json()
    assert "a run costs $0.0300 against live's $0.0100" in got["reason"]
