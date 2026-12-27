"""Online evaluators (S13 FR-EVAL-06): a sample of a deployment's runs is scored after the response, drift alerts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from test_evaluators import new
from test_org_scope import act_as_b, org_b  # noqa: F401 - fixture
from test_publish import bearer, make_greeter, set_greeting

from agentcanvas import observability
from agentcanvas.api.deps import current_user
from agentcanvas.services.online import judge_cost, matches, sampled

GREETS = {"channel": "out", "pattern": r"^Hello \w+$"}


async def deployed(api) -> tuple[str, str, str, dict]:
    wf = await make_greeter(api)
    ev = await new(api, wf, "greets", "regex", GREETS)
    pub = (await api.post(f"/v1/workflows/{wf}/publish", json={})).json()
    return wf, pub["deployment"]["id"], pub["api_key"], ev


async def call(app, api, dep: str, key: str, who: str = "Ada", **metadata: str) -> dict:
    body = {"input": {"who": who}, "metadata": metadata}
    r = await api.post(f"/v1/deployments/{dep}/runs/wait", json=body, headers=bearer(key))
    assert r.status_code == 200, r.text
    await app.state.online.work()  # the workers' round: score what the run queued
    return r.json()


async def test_runs_are_scored_after_the_response(app, api_client):
    wf, dep, key, ev = await deployed(api_client)
    url = f"/v1/deployments/{dep}/online-evaluators"
    body = {"evaluator_id": ev["id"], "filter": {"status": ["success"], "metadata": {"tier": "gold"}}}
    r = await api_client.post(url, json=body)
    assert r.status_code == 201, r.text
    online = r.json()
    assert online["evaluator"] == "greets" and online["sampling"] == 1.0
    assert (await api_client.post(url, json=body)).status_code == 409

    gold = await call(app, api_client, dep, key, tier="gold")
    await call(app, api_client, dep, key)  # not labelled gold: left alone
    [scored] = (await api_client.get(f"/v1/deployments/{dep}/scored-runs")).json()
    assert scored["run_id"] == gold["run_id"] and scored["status"] == "success"
    [s] = scored["scores"]
    assert (s["evaluator"], s["source"], s["score"], s["passed"]) == ("greets", "online", 1.0, True)
    assert s["judge_cost_usd"] == 0.0  # a regex costs nothing; a judge's cost is kept apart from the run's
    assert (await api_client.get(f"/v1/threads/{gold['thread_id']}/scores")).json() == [s]

    [bucket] = (await api_client.get(f"/v1/deployments/{dep}/scores", params={"bucket": "day"})).json()
    assert (bucket["evaluator"], bucket["runs"], bucket["mean"], bucket["pass_rate"]) == ("greets", 1, 1.0, 1.0)

    patched = await api_client.patch(f"/v1/online-evaluators/{online['id']}", json={"sampling": 0, "filter": None})
    assert patched.status_code == 200 and patched.json()["filter"] == {"status": None, "metadata": {}}
    await call(app, api_client, dep, key, tier="gold")  # sampled out
    assert len((await api_client.get(f"/v1/deployments/{dep}/scored-runs")).json()) == 1

    assert (await api_client.delete(f"/v1/online-evaluators/{online['id']}")).status_code == 204
    assert (await api_client.get(url)).json() == []
    entry = (await api_client.get("/v1/org/audit", params={"limit": 1})).json()[0]
    assert entry["target"] == f"oev_id={online['id']}"
    _ = wf


async def test_drift_opens_and_resolves_an_alert(app, api_client):
    wf, dep, key, ev = await deployed(api_client)
    body = {"evaluator_id": ev["id"], "alert_below": 0.5, "min_samples": 2}
    oev = (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json=body)).json()
    for who in ("Ada", "Bob"):
        await call(app, api_client, dep, key, who)
    assert (await api_client.get(f"/v1/workflows/{wf}/alerts")).json() == []

    await set_greeting(api_client, wf, "Hey")  # a regression goes live
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    for who in ("Cy", "Di", "Ed"):
        await call(app, api_client, dep, key, who)
    [alert] = (await api_client.get(f"/v1/workflows/{wf}/alerts")).json()
    assert alert["kind"] == "below" and alert["deployment_id"] == dep and alert["value"] == 0.4
    assert "greets: mean 0.40" in alert["message"]

    assert await app.state.online.report() == {(dep, "greets", "below")}
    gauge = observability.EVAL_ALERT_OPEN.labels(deployment=dep, evaluator="greets", kind="below")
    assert gauge._value.get() == 1

    await set_greeting(api_client, wf, "Hello")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    for who in ("Fa", "Gu"):
        await call(app, api_client, dep, key, who)  # 4 of 7 pass: 0.57
    assert (await api_client.get(f"/v1/workflows/{wf}/alerts")).json() == []
    [resolved] = (await api_client.get(f"/v1/workflows/{wf}/alerts", params={"state": "all"})).json()
    assert resolved["resolved_at"] is not None
    await app.state.online.report()
    assert gauge._value.get() == 0

    await set_greeting(api_client, wf, "Hey")  # it regresses again, then nobody watches it any more
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    for who in ("Ha", "Io", "Ju", "Ka", "Lu", "Mo"):
        await call(app, api_client, dep, key, who)
    assert len((await api_client.get(f"/v1/workflows/{wf}/alerts")).json()) == 1
    assert (await api_client.delete(f"/v1/online-evaluators/{oev['id']}")).status_code == 204
    assert (await api_client.get(f"/v1/workflows/{wf}/alerts")).json() == []  # resolved with its evaluator
    assert await app.state.online.report() == set()


async def test_a_burst_of_bad_runs_raises_an_alert_without_another_run(app, api_client):
    """T-10: the rules are checked every ten seconds at most, and only by a scored run: a nightly batch that went
    wrong in a few seconds raised no alert, however long one waited."""
    wf, dep, key, ev = await deployed(api_client)
    online = app.state.online
    body = {"evaluator_id": ev["id"], "alert_below": 0.5, "min_samples": 3}
    assert (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json=body)).status_code == 201
    await online.report()  # the first round after the start
    online.drift_every_s = 10.0
    await set_greeting(api_client, wf, "Hey")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    for who in ("Ada", "Bob", "Cy", "Di"):
        await call(app, api_client, dep, key, who)
    assert (await api_client.get(f"/v1/workflows/{wf}/alerts")).json() == []  # too few when it was checked
    assert await online.report() == {(dep, "greets", "below")}  # the minute's round
    [alert] = (await api_client.get(f"/v1/workflows/{wf}/alerts")).json()
    assert alert["value"] == 0.0

    # seen once: the rounds of a quiet server do not check it again and again
    checked: list[str] = []
    real = online.check_drift

    async def check(s, o, name, workflow_id):
        checked.append(name)
        await real(s, o, name, workflow_id)

    online.check_drift = check
    await online.report()
    assert checked == ["greets"]  # as an open alert, once


async def test_a_burst_is_seen_by_the_server_started_after_the_one_that_scored_it(app, api_client):
    from agentcanvas.services.online import OnlineScorer

    wf, dep, key, ev = await deployed(api_client)
    app.state.online.drift_every_s = 10.0
    body = {"evaluator_id": ev["id"], "alert_below": 0.5, "min_samples": 3}
    assert (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json=body)).status_code == 201
    await set_greeting(api_client, wf, "Hey")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    for who in ("Ada", "Bob", "Cy"):
        await call(app, api_client, dep, key, who)
    assert (await api_client.get(f"/v1/workflows/{wf}/alerts")).json() == []
    after = OnlineScorer(app.state.db, app.state.runner)  # the server restarted before its round
    assert await after.report() == {(dep, "greets", "below")}
    [alert] = (await api_client.get(f"/v1/workflows/{wf}/alerts")).json()
    assert alert["kind"] == "below"


async def test_an_alert_resolves_once_traffic_stops(app, api_client):
    """E-11: with too few scores in the window the check returned before resolving, and only a scored run checked,
    so an alert stayed open for good once traffic stopped."""
    from sqlalchemy import update

    from agentcanvas.db.models import RunScore

    wf, dep, key, ev = await deployed(api_client)
    body = {"evaluator_id": ev["id"], "alert_below": 0.5, "min_samples": 2}
    assert (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json=body)).status_code == 201
    await set_greeting(api_client, wf, "Hey")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    for who in ("Ada", "Bob"):
        await call(app, api_client, dep, key, who)
    assert len((await api_client.get(f"/v1/workflows/{wf}/alerts")).json()) == 1
    async with app.state.db.sessionmaker() as s:  # two hours pass without a run
        await s.execute(update(RunScore).values(created_at=datetime.now(UTC) - timedelta(hours=2)))
        await s.commit()
    assert await app.state.online.report() == set()
    assert (await api_client.get(f"/v1/workflows/{wf}/alerts")).json() == []


async def test_an_alert_stays_open_while_runs_go_unscored(app, api_client):
    """I-2: the drift check counted scored runs only, so when the evaluator stopped scoring (a judge failing on
    every run) the window looked empty and the open alert was resolved."""
    from sqlalchemy import select, update

    from agentcanvas.db.models import OnlineEvaluator, RunScore

    wf, dep, key, ev = await deployed(api_client)
    body = {"evaluator_id": ev["id"], "alert_below": 0.5, "min_samples": 2}
    assert (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json=body)).status_code == 201
    await set_greeting(api_client, wf, "Hey")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    for who in ("Ada", "Bob"):
        await call(app, api_client, dep, key, who)
    assert len((await api_client.get(f"/v1/workflows/{wf}/alerts")).json()) == 1
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(RunScore).values(score=None, passed=False))  # the evaluator now fails on every run
        online = await s.scalar(select(OnlineEvaluator).where(OnlineEvaluator.deployment_id == dep))
        assert online is not None
        await app.state.online.check_drift(s, online, "greets", wf)
        await s.commit()
    assert len((await api_client.get(f"/v1/workflows/{wf}/alerts")).json()) == 1


async def test_one_open_alert_per_rule(app, api_client):
    """Several scoring tasks (or pods) seeing the same rule break at once open one alert between them."""
    import asyncio

    from sqlalchemy import select

    from agentcanvas.db.models import OnlineEvaluator

    wf, dep, key, ev = await deployed(api_client)
    url = f"/v1/deployments/{dep}/online-evaluators"
    oev = (await api_client.post(url, json={"evaluator_id": ev["id"], "min_samples": 1})).json()
    await set_greeting(api_client, wf, "Hey")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    await call(app, api_client, dep, key)  # scores 0, no rule yet
    await api_client.patch(f"/v1/online-evaluators/{oev['id']}", json={"alert_below": 0.5})
    db, scorer = app.state.db, app.state.online
    async with db.sessionmaker() as s:
        online = await s.scalar(select(OnlineEvaluator).where(OnlineEvaluator.deployment_id == dep))
    assert online is not None

    async def check() -> None:
        async with db.sessionmaker() as s:
            await scorer.check_drift(s, online, "greets", wf)
            await s.commit()

    await asyncio.gather(*(check() for _ in range(4)))
    assert len((await api_client.get(f"/v1/workflows/{wf}/alerts")).json()) == 1


async def test_online_evaluators_are_org_scoped(app, api_client, org_b):  # noqa: F811
    _, dep, _, ev = await deployed(api_client)
    oev = (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json={"evaluator_id": ev["id"]})).json()
    other = await make_greeter(api_client)
    foreign = await new(api_client, other, "x", "regex", GREETS)  # another workflow's evaluator
    r = await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json={"evaluator_id": foreign["id"]})
    assert r.status_code == 404
    act_as_b(app)
    try:
        assert (await api_client.get(f"/v1/deployments/{dep}/online-evaluators")).status_code == 404
        assert (await api_client.patch(f"/v1/online-evaluators/{oev['id']}", json={"sampling": 0})).status_code == 404
        assert (await api_client.get(f"/v1/deployments/{dep}/scores")).status_code == 404
    finally:
        app.dependency_overrides.pop(current_user)


def test_sampling_filters_and_costs(monkeypatch):
    assert sampled("run_1", "oev_1", 1.0) and not sampled("run_1", "oev_1", 0.0)
    hits = sum(sampled(f"run_{i}", "oev_1", 0.25) for i in range(4000))
    assert 900 < hits < 1100 and sampled("run_7", "oev_1", 0.5) == sampled("run_7", "oev_1", 0.5)
    assert matches({"status": ["error"]}, "error", {}) and not matches({"status": ["error"]}, "success", {})
    assert matches({"metadata": {"tier": "gold"}}, "success", {"tier": "gold", "x": "y"})
    assert not matches({"metadata": {"tier": "gold"}}, "success", {})

    from agentcanvas.services import online

    monkeypatch.setattr(online, "price", lambda m, i, o: None if m.startswith("nobody") else (i + 5 * o) / 1e6)
    tokens, cost = judge_cost({"anthropic:claude-haiku-4-5": {"input_tokens": 1000, "output_tokens": 100}})
    assert (tokens, cost) == (1100, 0.0015)
    assert judge_cost({"nobody:nothing": {"input_tokens": 5}}) == (5, 0.0)
    # E-11: a judge without a price counted as free with nothing saying so
    assert online.unpriced({"nobody:nothing": {"input_tokens": 5}, "anthropic:claude-haiku-4-5": {"input_tokens": 1}})
    assert online.unpriced({"nobody:nothing": {"input_tokens": 5}}) == ["nobody:nothing"]
    assert online.unpriced({"nobody:nothing": {}}) == []  # never called

    # the hourly and daily buckets: test_efficiency.py, through the endpoint (the database groups them)


# ------------------------------------------------------------------------------- the durable queue (AIQ-08a) ----
async def _jobs(app) -> list:
    from sqlalchemy import select

    from agentcanvas.db.models import OnlineJob

    async with app.state.db.sessionmaker() as s:
        return list((await s.scalars(select(OnlineJob).order_by(OnlineJob.created_at, OnlineJob.id))).all())


async def _scores(app, dep: str) -> list:
    from sqlalchemy import select

    from agentcanvas.db.models import RunScore

    async with app.state.db.sessionmaker() as s:
        return list((await s.scalars(select(RunScore).where(RunScore.deployment_id == dep))).all())


async def watch(api, dep: str, ev: dict) -> dict:
    r = await api.post(f"/v1/deployments/{dep}/online-evaluators", json={"evaluator_id": ev["id"]})
    assert r.status_code == 201, r.text
    return r.json()


async def _run(api, dep: str, key: str, who: str) -> dict:
    r = await api.post(f"/v1/deployments/{dep}/runs/wait", json={"input": {"who": who}}, headers=bearer(key))
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_sampled_run_is_queued_before_its_caller_hears_it_ended(app, api_client):
    """Scoring was an in-memory task: a restart between the answer and the judge lost the score."""
    _, dep, key, ev = await deployed(api_client)
    oev = (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json={"evaluator_id": ev["id"]})).json()
    run = await _run(api_client, dep, key, "Ada")
    [job] = await _jobs(app)  # written by the finish hook, before runs/wait answered
    assert (job.run_id, job.status, job.online_ids, job.fresh, job.source) == (
        run["run_id"], "pending", [oev["id"]], True, "run",
    )  # fmt: skip
    assert await _scores(app, dep) == []
    assert await app.state.online.work() == [job.id]
    [score] = await _scores(app, dep)
    assert (score.run_id, score.score, score.source) == (run["run_id"], 1.0, "online")
    [job] = await _jobs(app)
    assert job.status == "delivered" and job.attempts == 1


async def test_a_restart_mid_queue_loses_nothing(app, api_client, monkeypatch):
    """A server stopped while judges were scoring: its jobs go back to the queue at once, another server scores
    every one of them, once."""
    import asyncio

    from agentcanvas.services import online as scoring
    from agentcanvas.services.online import OnlineScorer

    release, judged = asyncio.Event(), scoring.score

    async def slow_judge(*args, **kwargs):
        await release.wait()
        return await judged(*args, **kwargs)

    _, dep, key, ev = await deployed(api_client)
    await watch(api_client, dep, ev)
    runs = [await _run(api_client, dep, key, who) for who in ("Ada", "Bob", "Cy")]
    await app.state.online.drain()
    monkeypatch.setattr(scoring, "score", slow_judge)
    first = OnlineScorer(app.state.db, app.state.runner)
    first.queue.start()
    for _ in range(500):
        if len(first.queue.held) == 3:
            break
        await asyncio.sleep(0.01)
    assert len(first.queue.held) == 3  # all three being judged on the first server
    await first.queue.stop()  # the server stops
    jobs = await _jobs(app)
    assert [(j.status, j.attempts) for j in jobs] == [("pending", 0)] * 3  # handed back, the attempt not spent
    assert await _scores(app, dep) == []

    release.set()
    second = OnlineScorer(app.state.db, app.state.runner)  # another server (or the same one, restarted)
    assert len(await second.work()) == 3
    assert sorted(s.run_id for s in await _scores(app, dep)) == sorted(r["run_id"] for r in runs)
    assert {j.status for j in await _jobs(app)} == {"delivered"}


async def test_a_server_that_dies_leaves_its_jobs_to_another_once_the_lease_ends(app, api_client):
    """No hand-back from a server that crashed: its lease keeps others off the job until it ends, then another
    scores it; the first one's late result is thrown away, so the run is scored once."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from agentcanvas.db.models import OnlineJob
    from agentcanvas.services.online import OnlineScorer

    _, dep, key, ev = await deployed(api_client)
    await watch(api_client, dep, ev)
    await _run(api_client, dep, key, "Ada")
    await app.state.online.drain()
    [job] = await _jobs(app)
    crashed = OnlineScorer(app.state.db, app.state.runner)
    assert await crashed.queue.claim(job.id, 0)  # claimed, then the server died before scoring
    other = OnlineScorer(app.state.db, app.state.runner)
    assert await other.work() == []  # leased
    async with app.state.db.sessionmaker() as s:  # the lease runs out
        await s.execute(update(OnlineJob).values(next_at=datetime.now(UTC) - timedelta(seconds=1)))
        await s.commit()
    assert await other.work() == [job.id]
    await crashed.score_job(job.id, 1)  # the first server's attempt finishes after all
    assert len(await _scores(app, dep)) == 1


async def test_a_full_backlog_drops_runs_and_says_so(app, api_client, monkeypatch):
    from agentcanvas.services import online as scoring

    monkeypatch.setattr(scoring, "MAX_PENDING", 1)
    _, dep, key, ev = await deployed(api_client)
    await watch(api_client, dep, ev)
    dropped = observability.ONLINE_SCORING_DROPPED._value.get()
    for who in ("Ada", "Bob"):
        await _run(api_client, dep, key, who)
    assert len(await _jobs(app)) == 1
    assert observability.ONLINE_SCORING_DROPPED._value.get() - dropped == 1
    await app.state.online.report()
    assert observability.ONLINE_SCORING_BACKLOG._value.get() == 1
    assert observability.ONLINE_SCORING_OLDEST._value.get() >= 0
    await app.state.online.work()
    await app.state.online.report()
    assert observability.ONLINE_SCORING_BACKLOG._value.get() == 0
    assert observability.ONLINE_SCORING_OLDEST._value.get() == 0


async def test_backfill_scores_past_runs_once(app, api_client):
    _, dep, key, ev = await deployed(api_client)
    runs = [await _run(api_client, dep, key, who) for who in ("Ada", "Bob")]
    assert await _jobs(app) == []  # nothing scored them when they ran
    oev = (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json={"evaluator_id": ev["id"]})).json()
    url = f"/v1/deployments/{dep}/scores/backfill"
    keyed = {"Idempotency-Key": "backfill-1"}
    r = await api_client.post(url, json={"days": 1}, headers=keyed)
    assert r.status_code == 202, r.text
    assert r.json() == {"queued": 2, "already": 0, "unmatched": 0, "dropped": 0, "backlog": 2}
    retry = await api_client.post(url, json={"days": 1}, headers=keyed)  # a lost answer, asked again: the first one
    assert retry.json() == r.json() and retry.headers.get("Idempotency-Replayed") == "true", retry.text
    assert (await api_client.post(url, json={})).json()["queued"] == 0  # waiting already: not queued twice
    assert {j.source for j in await _jobs(app)} == {"backfill"}
    assert len(await app.state.online.work()) == 2
    assert sorted(s.run_id for s in await _scores(app, dep)) == sorted(r["run_id"] for r in runs)
    again = (await api_client.post(url, json={"online_evaluator_ids": [oev["id"]]})).json()
    assert (again["queued"], again["already"]) == (0, 2)  # scored already
    assert (await api_client.post(url, json={"online_evaluator_ids": ["oev_nope"]})).status_code == 404
    unmatched = await api_client.patch(f"/v1/online-evaluators/{oev['id']}", json={"filter": {"status": ["error"]}})
    assert unmatched.status_code == 200
    assert (await api_client.post(url, json={})).json()["unmatched"] == 2


async def _past_run(app, api_client, dep: str, key: str, who: str, ago: timedelta) -> str:
    """A run nothing scored when it ran, finished `ago`."""
    from sqlalchemy import update

    from agentcanvas.db.models import Run

    run = await _run(api_client, dep, key, who)
    then = datetime.now(UTC) - ago
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Run).where(Run.id == run["run_id"]).values(started_at=then, ended_at=then))
        await s.commit()
    return run["run_id"]


async def test_a_backfill_neither_opens_nor_resolves_an_alert(app, api_client):
    """N5: last week's runs, scored now, landed in the current window: a good week resolved an open alert, a bad one
    opened one."""
    wf, dep, key, ev = await deployed(api_client)
    good = [await _past_run(app, api_client, dep, key, who, timedelta(days=3)) for who in ("A", "B", "C", "D")]
    await set_greeting(api_client, wf, "Hey")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    body = {"evaluator_id": ev["id"], "alert_below": 0.5, "min_samples": 2}
    oev = (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json=body)).json()
    for who in ("Cy", "Di"):
        await call(app, api_client, dep, key, who)
    assert len((await api_client.get(f"/v1/workflows/{wf}/alerts")).json()) == 1
    url = f"/v1/deployments/{dep}/scores/backfill"
    assert (await api_client.post(url, json={"days": 7})).json()["queued"] == len(good)
    await app.state.online.work()
    await app.state.online.report()  # looks at every open alert again
    assert len((await api_client.get(f"/v1/workflows/{wf}/alerts")).json()) == 1  # 4 of 6 pass, but not this hour

    # and the other way round: a healthy hour, then a bad week scored now
    await api_client.delete(f"/v1/online-evaluators/{oev['id']}")
    for who in ("Ed", "Fi", "Gu"):
        await _past_run(app, api_client, dep, key, who, timedelta(days=2))
    await set_greeting(api_client, wf, "Hello")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    async with app.state.db.sessionmaker() as s:
        from sqlalchemy import delete

        from agentcanvas.db.models import RunScore

        await s.execute(delete(RunScore))
        await s.commit()
    await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json={**body, "min_samples": 1})
    await api_client.post(url, json={"days": 7})
    await app.state.online.work()
    await call(app, api_client, dep, key, "Ha")  # a live score: the rules are checked
    assert (await api_client.get(f"/v1/workflows/{wf}/alerts")).json() == []


async def test_a_late_score_counts_when_its_run_finished(app, api_client):
    """N5: the judges were behind: a run of two hours ago scored now is not one of this hour, and the Production tab
    shows it at its own time."""
    from sqlalchemy import select, update

    from agentcanvas.db.models import OnlineEvaluator, Run, RunScore

    wf, dep, key, ev = await deployed(api_client)
    body = {"evaluator_id": ev["id"], "alert_below": 0.5, "min_samples": 1}
    await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json=body)
    await set_greeting(api_client, wf, "Hey")
    await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    run = await _run(api_client, dep, key, "Ada")
    then = datetime.now(UTC) - timedelta(hours=2)
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Run).where(Run.id == run["run_id"]).values(started_at=then, ended_at=then))
        await s.commit()
    await app.state.online.work()
    [scored] = await _scores(app, dep)
    assert abs(scored.run_at - then) < timedelta(seconds=2) and not scored.backfilled
    assert (await api_client.get(f"/v1/workflows/{wf}/alerts")).json() == []
    hours = (await api_client.get(f"/v1/deployments/{dep}/scores", params={"bucket": "hour"})).json()
    assert [datetime.fromisoformat(b["start"]).hour for b in hours] == [then.hour]
    async with app.state.db.sessionmaker() as s:  # a score from before the run's time was kept counts as it did
        await s.execute(update(RunScore).values(run_at=None))
        online = await s.scalar(select(OnlineEvaluator).where(OnlineEvaluator.deployment_id == dep))
        await app.state.online.check_drift(s, online, "greets", wf)
        await s.commit()
    assert len((await api_client.get(f"/v1/workflows/{wf}/alerts")).json()) == 1


def test_the_guide_says_what_happens_to_scores_that_wait():
    """T-11: it said that waiting scores are lost at a restart, and gave another limit than the server has."""
    from pathlib import Path

    from agentcanvas.services import online

    guide = " ".join((Path(__file__).parents[3] / "docs/user-guide/evaluation.md").read_text().split())
    assert f"fall behind by {online.MAX_PENDING:,} runs" in guide and "is not resumed" not in guide
    assert online.CONCURRENCY == 4 and "scores four runs at a time" in guide
    assert online.LEASE_S == 600 and "after up to ten minutes when it was killed" in guide
