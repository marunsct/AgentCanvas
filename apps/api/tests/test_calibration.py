"""Judge calibration (AIQ-08b): an evaluator's verdicts compared with people's on the same runs; a release gate can
require calibrated AI judges. No real model answers: judges here are fakes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import update
from test_annotation import RUBRIC, act_as, queue, reviewers  # noqa: F401 - fixture
from test_evaluators import HAIKU, new
from test_gates import check, gated
from test_online import call, deployed
from test_org_scope import act_as_b, org_b  # noqa: F401 - fixture
from test_publish import bearer, set_greeting

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db.models import Evaluator, Run
from agentcanvas.runtime.runner import add_call
from agentcanvas.services import calibration
from agentcanvas.services.calibration import Pair, fingerprint, level, measure, stale

SONNET = "anthropic:claude-sonnet-4-5"


def pairs(both: int, judge_only: int, people_only: int, neither: int) -> list[Pair]:
    out = []
    for n, j, p in ((both, True, True), (judge_only, True, False), (people_only, False, True), (neither, False, False)):
        out += [Pair(f"run{len(out) + i}", "t", j, 1.0 if j else 0.0, p, 1.0 if p else 0.0) for i in range(n)]
    return out


def test_agreement_kappa_and_confusion():
    m = measure(pairs(8, 2, 2, 8))  # p_o 0.8, both pass half the time: p_e 0.5
    assert (m["runs"], m["agreement"], m["kappa"], m["mean_error"]) == (20, 0.8, 0.6, 0.2)
    assert m["confusion"] == {"both_pass": 8, "judge_only": 2, "people_only": 2, "both_fail": 8}
    assert measure(pairs(10, 0, 0, 10))["kappa"] == 1.0
    assert measure(pairs(0, 10, 10, 0))["kappa"] == -1.0
    # a judge that always passes while people pass 3 in 4: 75 % agreement, but no better than chance
    assert measure(pairs(15, 5, 0, 0))["agreement"] == 0.75 and measure(pairs(15, 5, 0, 0))["kappa"] == 0.0
    one_sided = measure(pairs(20, 0, 0, 0))  # both always pass: chance explains everything, kappa is undefined
    assert one_sided["agreement"] == 1.0 and one_sided["kappa"] is None
    assert measure([])["kappa"] is None and measure([])["runs"] == 0


def test_the_badge_and_what_makes_a_calibration_stale():
    assert level(None) is None
    assert level({"runs": 19, "kappa": 0.9}) == "too_few"
    assert level({"runs": 20, "kappa": None}) == "one_sided"
    assert [level({"runs": 50, "kappa": k}) for k in (0.6, 0.45, 0.1)] == ["good", "fair", "poor"]

    judge = {"name": "polite", "kind": "llm_judge", "config": {"model": HAIKU, "rubric": "Polite?"}, "threshold": None}
    cal = {"fingerprint": fingerprint(judge), "model": HAIKU}
    assert stale(cal, judge) is None
    assert stale(cal, {**judge, "name": "courteous"}) is None  # a rename keeps it
    assert stale(cal, {**judge, "threshold": 0.7}) is None  # 0.7 is the judge's default pass mark anyway
    assert stale(cal, {**judge, "config": {**judge["config"], "model": SONNET}}) == (
        "the judge's model changed since it was calibrated"
    )
    assert stale(cal, {**judge, "config": {**judge["config"], "rubric": "Kind?"}}) == (
        "its settings changed since it was calibrated"
    )
    assert stale(cal, {**judge, "threshold": 0.9}) == "its settings changed since it was calibrated"


def fake_judge(app, monkeypatch, calls: list[str] | None = None) -> None:
    """A judge that passes greetings starting with Hello: every call 100 tokens in, 10 out."""

    async def complete(resources: Any, model: str, system: str, prompt: str, usage: Any, config: Any) -> str:
        add_call(usage, model, {"input_tokens": 100, "output_tokens": 10})
        if calls is not None:
            calls.append(model)
        return '{"score": 1, "reasoning": "greets"}' if "Hello" in prompt else '{"score": 0, "reasoning": "curt"}'

    monkeypatch.setattr(app.state.runner.models, "complete", complete)


async def review(app, api, item: dict, points: int, reviewer: str = "usr_dev") -> None:
    act_as(app, reviewer, "reviewer" if reviewer != "usr_dev" else "admin")
    try:
        body = {"scores": {"helpful": points, "on topic": 2}}
        r = await api.post(f"/v1/annotation-items/{item['id']}/annotations", json=body)
        assert r.status_code == 200, r.text
    finally:
        app.dependency_overrides.pop(current_user, None)


async def labelled(app, api) -> tuple[str, str, str, dict, list[dict]]:
    """A deployed greeter with two "Hello" runs and two "Hey" runs in a queue: the workflow, deployment, its key,
    the queue and the runs."""
    wf, dep, key, _ = await deployed(api)
    runs = [await call(app, api, dep, key, who) for who in ("Ada", "Bob")]
    await set_greeting(api, wf, "Hey")
    assert (await api.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    runs += [await call(app, api, dep, key, who) for who in ("Cy", "Di")]
    aq = await queue(api, wf)
    r = await api.post(f"/v1/annotation-queues/{aq['id']}/items", json={"run_ids": [x["run_id"] for x in runs]})
    assert r.status_code == 200, r.text
    return wf, dep, key, aq, runs


async def calibrate(api, evaluator: dict, **body) -> Any:
    return await api.post(f"/v1/evaluators/{evaluator['id']}/calibrate", json=body)


async def test_an_evaluator_is_calibrated_against_a_queue_criterion(app, api_client, reviewers, monkeypatch):  # noqa: F811
    wf, _, _, aq, runs = await labelled(app, api_client)
    items = {i["run_id"]: i for i in (await api_client.get(f"/v1/annotation-queues/{aq['id']}/items")).json()}
    # people pass Ada's, Bob's and Di's answers and fail Cy's; the regex passes the two "Hello" answers only
    for run, points in zip(runs, (5, 4, 1, 5), strict=True):
        await review(app, api_client, items[run["run_id"]], points)
    regex = (await api_client.get(f"/v1/workflows/{wf}/evaluators")).json()[0]
    assert regex["calibration"] is None

    r = await calibrate(api_client, regex, queue_id=aq["id"], criterion="helpful")
    assert r.status_code == 200, r.text
    cal = r.json()["calibration"]
    assert (cal["runs"], cal["agreement"], cal["kappa"], cal["level"], cal["stale"]) == (4, 0.75, 0.5, "too_few", None)
    assert cal["confusion"] == {"both_pass": 2, "judge_only": 0, "people_only": 1, "both_fail": 1}
    assert (cal["labels"], cal["queue"], cal["criterion"], cal["by"], cal["split"]) == (
        "annotation", "Triage", "helpful", "usr_dev", 0
    )  # fmt: skip
    assert [d["run_id"] for d in cal["disagreements"]] == [runs[3]["run_id"]]  # Di: "Hey Di", which people liked
    assert (await api_client.get(f"/v1/workflows/{wf}/evaluators")).json()[0]["calibration"] == cal

    # a second reviewer disagrees on Ada's answer: the reviewers split on it and it is left out
    await review(app, api_client, items[runs[0]["run_id"]], 1, "usr_rev1")
    again = (await calibrate(api_client, regex, queue_id=aq["id"], criterion="helpful")).json()["calibration"]
    assert (again["runs"], again["split"]) == (3, 1)
    # only the newest labelled runs count, as many as asked
    assert (await calibrate(api_client, regex, queue_id=aq["id"], criterion="helpful", runs=2)).json()["calibration"][
        "runs"
    ] == 2

    patched = await api_client.patch(
        f"/v1/evaluators/{regex['id']}", json={"config": {**regex["config"], "pattern": "^H"}}
    )
    assert patched.json()["calibration"]["stale"] == "its settings changed since it was calibrated"

    for bad, status in (
        ({"queue_id": aq["id"], "criterion": "nope"}, 422),
        ({"queue_id": "aq_nope", "criterion": "helpful"}, 404),
        ({"criterion": "helpful"}, 422),
        ({"queue_id": aq["id"], "criterion": "helpful", "runs": 0}, 422),
        ({"labels": "feedback"}, 422),  # nobody sent feedback: nothing to compare with
    ):
        assert (await calibrate(api_client, regex, **bad)).status_code == status, bad


async def test_an_ai_judge_is_calibrated_against_end_user_feedback_and_its_cost_kept(app, api_client, monkeypatch):
    calls: list[str] = []
    fake_judge(app, monkeypatch, calls)
    wf, dep, key, _ = await deployed(api_client)
    judge = await new(api_client, wf, "polite", "llm_judge", {"model": HAIKU, "rubric": "Is it polite?"})
    hello = await call(app, api_client, dep, key, "Ada")
    await set_greeting(api_client, wf, "Hey")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    hey = [await call(app, api_client, dep, key, w) for w in ("Bob", "Cy")]
    for run, rating in ((hello, "up"), (hey[0], "down"), (hey[1], "up")):
        url = f"/v1/deployments/{dep}/runs/{run['run_id']}/feedback"
        assert (await api_client.post(url, json={"rating": rating}, headers=bearer(key))).status_code == 204
    # a shadow run of a rollout (AIQ-03) is never shown to anyone: its feedback (if any) does not count
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Run).where(Run.id == hey[1]["run_id"]).values(origin="shadow"))
        await s.commit()

    r = await calibrate(api_client, judge, labels="feedback")
    assert r.status_code == 200, r.text
    cal = r.json()["calibration"]
    assert (cal["labels"], cal["runs"], cal["agreement"], cal["model"]) == ("feedback", 2, 1.0, HAIKU)
    assert cal["confusion"] == {"both_pass": 1, "judge_only": 0, "people_only": 0, "both_fail": 1}
    assert calls == [HAIKU, HAIKU] and cal["judge_tokens"] == 220

    # the judge's model changes: the calibration is kept, stale, and no longer counts
    patched = await api_client.patch(
        f"/v1/evaluators/{judge['id']}", json={"config": {"model": SONNET, "rubric": "Is it polite?"}}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["calibration"]["stale"] == "the judge's model changed since it was calibrated"

    pairwise = await new(api_client, wf, "better", "pairwise", {"model": HAIKU, "rubric": "Which is better?"})
    assert (await calibrate(api_client, pairwise, labels="feedback")).status_code == 422


async def test_a_release_gate_can_require_calibrated_judges(app, api_client, monkeypatch):
    fake_judge(app, monkeypatch)
    wf, ds = await gated(api_client)
    judge = await new(api_client, wf, "polite", "llm_judge", {"model": HAIKU, "rubric": "Is it polite?"})
    url = f"/v1/workflows/{wf}/gates/prod"
    body = {"dataset_id": ds["id"], "min_scores": {"exact": 0.9, "polite": 0.5}, "judge_min_kappa": 0.6,
            "judge_min_labels": 20, "judge_max_age_days": None}  # fmt: skip
    r = await api_client.put(url, json=body)
    assert r.status_code == 200 and r.json()["judge_min_kappa"] == 0.6
    assert (await api_client.put(url, json={**body, "judge_min_kappa": 1.5})).status_code == 422

    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 422, refused.text
    assert "judge polite: not calibrated against people's labels (needs κ ≥ 0.6)" in check(refused.json())["items"]

    def plain(r) -> list[str]:
        return [x.split(" (95%")[0] + x.split(")", 1)[1] if " (95%" in x else x for x in check(r.json())["items"]]

    async def calibrated(found: list[Pair], spec: dict) -> None:
        cal = calibration.result(spec, found, unscored=0, split=0, source={"labels": "feedback"}, by="usr_dev",
                                 judge_tokens=0, judge_cost_usd=0.0)  # fmt: skip
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(Evaluator).where(Evaluator.id == judge["id"]).values(calibration=cal))
            await s.commit()

    spec = {"name": "polite", "kind": "llm_judge", "config": judge["config"], "threshold": None}
    await calibrated(pairs(5, 0, 0, 5), spec)  # perfect, but on too few runs
    few = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert few.status_code == 422
    assert "judge polite: κ 1.00 on 10 run(s) (needs κ ≥ 0.6 on ≥ 20)" in plain(few)
    await calibrated(pairs(6, 4, 4, 6), spec)  # κ 0.2
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 422
    await calibrated(pairs(9, 1, 1, 9), spec)  # κ 0.8 on 20 runs
    passed = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert passed.status_code == 200, passed.text
    assert "judge polite: κ 0.80 on 20 run(s) (needs κ ≥ 0.6 on ≥ 20)" in plain(passed)

    # calibrated with other settings than the gate's copy: it does not count
    await calibrated(pairs(9, 1, 1, 9), {**spec, "config": {**spec["config"], "rubric": "Kind?"}})
    other = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert other.status_code == 422
    assert any("calibrated with other settings than the gate" in x for x in check(other.json())["items"])

    # what the gate's condition measures with is the admins': a builder cannot calibrate that judge again
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_dev", org_id="org_default", role="builder")
    try:
        r = await calibrate(api_client, judge, labels="feedback")
        assert r.status_code == 403 and "only an admin can calibrate it" in r.json()["detail"]
    finally:
        app.dependency_overrides.pop(current_user, None)


async def test_calibration_is_org_scoped(app, api_client, org_b):  # noqa: F811
    wf, *_ = await deployed(api_client)
    [ev] = (await api_client.get(f"/v1/workflows/{wf}/evaluators")).json()
    act_as_b(app)
    try:
        assert (await calibrate(api_client, ev, labels="feedback")).status_code == 404
    finally:
        app.dependency_overrides.pop(current_user)


@pytest.mark.parametrize("kind", calibration.CALIBRATED_KINDS)
def test_the_judges_a_gate_requires_calibrated(kind: str):
    judge = {"name": "j", "kind": kind, "config": {}, "threshold": None}
    composite = {"name": "c", "kind": "composite", "config": {"parts": [judge, {"name": "r", "kind": "regex"}]}}
    pair = {"name": "p", "kind": "pairwise", "config": {}}
    assert calibration.judges_of([composite, judge, pair, {"name": "x", "kind": "exact"}]) == [judge]


async def test_a_new_judge_condition_asks_for_enough_labels_and_a_recent_calibration(app, api_client):
    """N6: κ on 20 runs is uncertain by about 0.35, never expired, and could be tried until it passed. A new condition
    asks for more; one saved before keeps what it asked for."""
    from agentcanvas.db.models import ReleaseGate

    wf, ds = await gated(api_client)
    url = f"/v1/workflows/{wf}/gates/prod"
    body = {"dataset_id": ds["id"], "judge_min_kappa": 0.6}
    new_one = (await api_client.put(url, json=body)).json()
    assert (new_one["judge_min_labels"], new_one["judge_max_age_days"]) == (40, 180)
    async with app.state.db.sessionmaker() as s:  # as an upgrade leaves it
        await s.execute(update(ReleaseGate).values(judge_min_labels=None, judge_max_age_days=None))
        await s.commit()
    again = (await api_client.put(url, json={**body, "judge_min_kappa": 0.7})).json()  # a caller that is older
    assert (again["judge_min_kappa"], again["judge_min_labels"], again["judge_max_age_days"]) == (0.7, None, None)
    assert (await api_client.put(url, json={"dataset_id": ds["id"], "judge_min_labels": 50})).status_code == 422


SPEC = {"name": "polite", "kind": "llm_judge", "config": {"model": HAIKU, "rubric": "Is it polite?"}, "threshold": None}


def _calibrated(found: list[Pair]) -> dict:
    return calibration.result(SPEC, found, unscored=0, split=0, source={"labels": "feedback"}, by=None,
                              judge_tokens=0, judge_cost_usd=0.0)  # fmt: skip


class _One:
    """A session that finds one evaluator."""

    def __init__(self, cal: dict):
        self.found = Evaluator(id="e", workflow_id="w", name="polite", kind="llm_judge", config={}, calibration=cal)

    async def scalars(self, _):
        return self

    def all(self):
        return [self.found]

    def __iter__(self):
        return iter([self.found])


async def _line(cal: dict, **asks) -> tuple[bool, str]:
    [found] = await calibration.gate_condition(_One(cal), "w", [SPEC], 0.6, **asks)
    return found


async def test_a_gate_reads_the_interval_the_age_and_the_tries_of_a_calibration():
    cal = _calibrated(pairs(18, 2, 2, 18))  # κ 0.8 on 40 runs
    low, high = cal["kappa_interval"]
    assert 0.5 < low < 0.6 and 0.9 < high < 1
    ok, said = await _line(cal, labels=40, days=180)
    assert ok and f"κ 0.80 (95% interval {low:.2f} to {high:.2f}) on 40 run(s)" in said and "within 180 days" in said
    ok, said = await _line(cal, labels=40, lower=True)
    assert not ok and "needs the lower end of κ ≥ 0.6" in said
    assert not (await _line(cal, labels=60))[0]
    old = {**cal, "at": (datetime.now(UTC) - timedelta(days=200)).isoformat()}
    ok, said = await _line(old, days=180)
    assert not ok and "calibrated 200 days ago" in said
    assert (await _line(old))[0]  # a gate that sets no age takes it, as before
    first = calibration.with_earlier(_calibrated(pairs(12, 8, 8, 12)), _calibrated(pairs(15, 5, 5, 15)))
    tried = calibration.with_earlier(cal, first)
    assert "calibrated 2 time(s) before with these settings, lowest κ 0.20" in (await _line(tried))[1]
    assert "earlier" not in calibration.with_earlier(cal, {**first, "fingerprint": "another"})


async def test_a_calibration_is_stale_when_the_judges_instructions_change(monkeypatch):
    from agentcanvas import evaluation

    cal = _calibrated(pairs(18, 2, 2, 18))
    assert calibration.stale(cal, SPEC) is None
    before = {k: v for k, v in cal.items() if k != "instructions"}  # from before they were kept
    monkeypatch.setattr(evaluation, "JUDGE_SYSTEM", "Grade it.")
    assert "what AgentCanvas tells the judge changed" in (calibration.stale(cal, SPEC) or "")
    assert calibration.stale(before, SPEC) is None
    ok, said = await _line(cal)
    assert not ok and "calibrate it again" in said
    assert calibration.instructions_hash("regex") is None and calibration.instructions_hash("classifier")
