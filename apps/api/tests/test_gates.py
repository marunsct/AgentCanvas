"""Release gates (S12 FR-EVAL-05): publishing to a gated environment runs or reuses an evaluation first."""

from __future__ import annotations

import re

from test_datasets import new_dataset
from test_publish import make_greeter, set_greeting

from agentcanvas.api.deps import CurrentUser, current_user

EXAMPLES = [{"input": {"who": w}, "reference": {"out": f"Hello {w}"}} for w in ("Ada", "Bob")]


async def gated(api, **gate) -> tuple[str, dict]:
    wf = await make_greeter(api)
    ds = await new_dataset(api, wf)
    assert (await api.post(f"/v1/datasets/{ds['id']}/examples", json={"examples": EXAMPLES})).status_code == 200
    body = {"name": "exact", "kind": "exact", "config": {}}
    assert (await api.post(f"/v1/workflows/{wf}/evaluators", json=body)).status_code == 201
    r = await api.put(f"/v1/workflows/{wf}/gates/prod", json={"dataset_id": ds["id"], **gate})
    assert r.status_code == 200, r.text
    return wf, ds


def check(body: dict, name: str = "evaluation") -> dict:
    """One checklist item, its lines without the intervals (`test_every_line_shows_its_interval` has those)."""
    checklist = body.get("checklist") or body.get("extensions", {}).get("checklist") or []
    found = next(c for c in checklist if c["name"] == name)
    return {
        **found,
        "items": [re.sub(r"[;,] 95% interval [\d.%]+ to [\d.%]+", "", x) for x in found.get("items") or []],
    }


async def test_a_gate_blocks_a_regression_and_reuses_evaluations(api_client):
    wf, _ = await gated(api_client, min_scores={"exact": 0.9}, max_regression=0.0)
    gates = (await api_client.get(f"/v1/workflows/{wf}/gates")).json()
    assert [(g["environment"], g["min_scores"], g["max_regression"]) for g in gates] == [("prod", {"exact": 0.9}, 0.0)]

    first = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert first.status_code == 200, first.text
    ev = check(first.json())
    assert ev["ok"] and ev["detail"] == "2 example(s) on dataset v2: every threshold met"
    assert ev["items"] == ["exact: mean 1.0 (needs 0.9)"]
    runs = (await api_client.get(f"/v1/workflows/{wf}/experiments")).json()
    assert [e["name"] for e in runs] == ["release gate: prod"]

    again = await api_client.post(f"/v1/workflows/{wf}/publish", json={})  # same workflow: the evaluation is reused
    assert again.status_code == 200 and check(again.json())["ok"]
    assert len((await api_client.get(f"/v1/workflows/{wf}/experiments")).json()) == 1

    await set_greeting(api_client, wf, "Hey")  # a regression
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 422, refused.text
    body = refused.json()
    assert "evaluation: 2 example(s) on dataset v2: 2 threshold(s) missed" in body["detail"]
    assert check(body)["items"] == [
        "exact: mean 0.0 (needs 0.9)",
        "pass rate 0% vs 100% for v1.0.0 (may drop 0%)",
    ]
    # the live version's evaluation was reused, only the candidate ran
    assert [len(e["targets"]) for e in (await api_client.get(f"/v1/workflows/{wf}/experiments")).json()] == [1, 1]

    blank = await api_client.post(f"/v1/workflows/{wf}/publish", json={"override_reason": " \t "})  # T-1: no reason
    assert blank.status_code == 422 and "threshold(s) missed" in blank.json()["detail"], blank.text
    over = await api_client.post(f"/v1/workflows/{wf}/publish", json={"override_reason": " hotfix, ticket 42 "})
    assert over.status_code == 200, over.text
    assert check(over.json())["detail"].startswith("overridden by usr_dev: hotfix, ticket 42")
    [entry] = (await api_client.get("/v1/org/audit", params={"action": "publish", "limit": 1})).json()[:1]
    assert entry["detail"]["gate_override"] == "hotfix, ticket 42"
    assert entry["detail"]["gate_failures"][0].startswith("exact: mean 0.0 (needs 0.9)")

    staging = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"})
    assert staging.status_code == 200 and all(c["name"] != "evaluation" for c in staging.json()["checklist"])
    assert (await api_client.delete(f"/v1/workflows/{wf}/gates/prod")).status_code == 204
    assert (await api_client.delete(f"/v1/workflows/{wf}/gates/prod")).status_code == 404


async def test_a_gate_fails_when_examples_went_unscored(api_client):
    """I-2: the mean left unscored examples out, so a gate passed with 1 of 3 examples scored; the summary did not
    say how many went unscored."""
    wf = await make_greeter(api_client)
    ds = await new_dataset(api_client, wf)
    examples = [*EXAMPLES, {"input": {"who": "Cy"}}]  # no reference: the exact evaluator cannot score it
    assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json={"examples": examples})).status_code == 200
    body = {"name": "exact", "kind": "exact", "config": {}}
    assert (await api_client.post(f"/v1/workflows/{wf}/evaluators", json=body)).status_code == 201
    assert (await api_client.put(f"/v1/workflows/{wf}/gates/prod", json={"dataset_id": ds["id"]})).status_code == 200
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 422, refused.text
    assert check(refused.json())["items"] == ["exact: mean 1.0 (needs 1); 1 of 3 example(s) unscored"]
    [exp] = (await api_client.get(f"/v1/workflows/{wf}/experiments")).json()
    [ev] = exp["summary"][0]["evaluators"]
    assert (ev["scored"], ev["unscored"], ev["mean"]) == (2, 1, 1.0)


async def test_a_gate_never_reuses_a_simulated_user_experiment(app, api_client):
    """I-14: a simulated-user experiment of the same workflow, dataset and workspace measures conversations, not the
    examples as the gate runs them; it was reused as the gate's evaluation."""
    from sqlalchemy import update

    from agentcanvas.db.models import Experiment

    wf, _ = await gated(api_client)
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    async with app.state.db.sessionmaker() as s, s.begin():
        await s.execute(update(Experiment).values(simulation={"model": "x:y", "persona": "p", "goal": "g"}))
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    assert len((await api_client.get(f"/v1/workflows/{wf}/experiments")).json()) == 2  # it ran a fresh evaluation


async def test_default_thresholds_come_from_the_evaluators(api_client):
    wf, _ = await gated(api_client)
    await set_greeting(api_client, wf, "Hey")
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 422 and check(refused.json())["items"] == ["exact: mean 0.0 (needs 1)"]


async def test_gates_are_checked_and_admin_only(app, api_client):
    wf, ds = await gated(api_client)
    other = await make_greeter(api_client)
    url = f"/v1/workflows/{wf}/gates/prod"
    assert (await api_client.put(url, json={"dataset_id": ds["id"], "min_scores": {"nope": 1}})).status_code == 422
    beyond = await api_client.put(url, json={"dataset_id": ds["id"], "min_scores": {"exact": 1.5}})
    assert beyond.status_code == 422 and "from 0 to 1" in beyond.json()["detail"]  # no evaluator scores more than 1
    foreign = (await new_dataset(api_client, other))["id"]
    assert (await api_client.put(url, json={"dataset_id": foreign})).status_code == 404
    assert (await api_client.put(f"/v1/workflows/{wf}/gates/Prod!", json={"dataset_id": ds["id"]})).status_code == 422
    assert (await api_client.put(f"/v1/workflows/{other}/gates/prod", json={"dataset_id": foreign})).status_code == 422

    await set_greeting(api_client, wf, "Hey")
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_dev", org_id="org_default", role="builder")
    try:
        assert (await api_client.put(url, json={"dataset_id": ds["id"]})).status_code == 403
        assert (await api_client.delete(url)).status_code == 403
        r = await api_client.post(f"/v1/workflows/{wf}/publish", json={"override_reason": "trust me"})
        assert r.status_code == 403 and "admin" in r.json()["detail"]
        # nor can a builder lower the bar through what the gate measures with: the gate keeps its own copy
        [ev] = (await api_client.get(f"/v1/workflows/{wf}/evaluators")).json()
        r = await api_client.delete(f"/v1/datasets/{ds['id']}")  # would delete the gate with it
        assert r.status_code == 403 and "release gate" in r.json()["detail"], r.text
        easy = {"examples": [{"input": {"who": "x"}}]}
        assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json=easy)).status_code == 200
        assert (await api_client.patch(f"/v1/evaluators/{ev['id']}", json={"threshold": 0})).status_code == 200
        refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
        assert refused.status_code == 422, refused.text  # still the saved dataset version and threshold
        assert check(refused.json())["items"] == ["exact: mean 0.0 (needs 1)"]
        assert "2 example(s) on dataset v2" in check(refused.json())["detail"]
    finally:
        app.dependency_overrides.pop(current_user)
    [gate] = (await api_client.get(f"/v1/workflows/{wf}/gates")).json()
    assert gate["dataset_version"] == 2 and gate["evaluators"] == ["exact"]
    resaved = await api_client.put(url, json={"dataset_id": ds["id"]})  # an admin picks up the changes
    assert resaved.json()["dataset_version"] == 3

    # a gate saved before it kept copies follows the live dataset and evaluators: those stay admin-only
    from sqlalchemy import null, update

    from agentcanvas.db.models import ReleaseGate

    async with app.state.db.sessionmaker() as s:
        await s.execute(update(ReleaseGate).values(dataset_version=None, evaluators=null()))  # as migrated
        await s.commit()
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_dev", org_id="org_default", role="builder")
    try:
        assert (await api_client.patch(f"/v1/evaluators/{ev['id']}", json={"threshold": 0})).status_code == 403
        assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json=easy)).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user)


async def test_examples_that_cannot_run_fail_the_gate(app, api_client, monkeypatch):
    wf, _ = await gated(api_client)
    runner = app.state.runner
    start = runner.start
    calls = 0

    async def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("no capacity")
        return await start(*args, **kwargs)

    monkeypatch.setattr(runner, "start", flaky)
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 422, refused.text
    assert check(refused.json())["items"][0] == "exact: mean 0.5 (needs 1)"  # the run that never started scores 0


async def test_an_evaluation_that_times_out_is_stopped_too(app, api_client, monkeypatch):
    """C-6: the gate fails on its timeout, and the experiment (and its model spend) stops with it."""
    import asyncio

    from agentcanvas.services import gates

    wf, _ = await gated(api_client)
    monkeypatch.setattr(gates, "GATE_TIMEOUT_S", 0.3)
    stuck = asyncio.Event()

    async def hangs(*_args, **_kwargs):
        await stuck.wait()  # a model call that never answers

    monkeypatch.setattr(app.state.runner, "start", hangs)
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 422, refused.text
    assert "did not finish" in check(refused.json())["detail"]
    [exp] = (await api_client.get(f"/v1/workflows/{wf}/experiments")).json()
    assert exp["status"] == "cancelled", exp
    assert not app.state.experiments.tasks


async def test_a_draft_changed_during_the_evaluation_is_not_published(api_client, monkeypatch):
    from agentcanvas.services import gates

    wf, _ = await gated(api_client)
    evaluate = gates.evaluate

    async def meanwhile(*args, **kwargs):
        check = await evaluate(*args, **kwargs)
        await set_greeting(api_client, wf, "Hey")  # an autosave lands while the gate runs
        return check

    monkeypatch.setattr(gates, "evaluate", meanwhile)
    r = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert r.status_code == 409 and "changed while it was being evaluated" in r.json()["detail"], r.text


async def test_a_builder_cannot_rewrite_a_gated_code_evaluator(app, api_client):
    """A gate pins the code its code evaluators run (and what that imports): rewriting it fails the gate."""
    from test_evaluators import P

    wf = await make_greeter(api_client)
    ds = await new_dataset(api_client, wf)
    assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json={"examples": EXAMPLES})).status_code == 200
    files = {
        "scripts/strict.py": "def same(a, b):\n    return a == b\n",
        "scripts/gate_evals.py": "from scripts.strict import same\n\n\n"
        "def check(sample):\n    return float(same(sample['output'].get('out'), sample['reference'].get('out')))\n",
    }
    for path, src in files.items():
        assert (await api_client.put(f"{P}/files/{path}", json={"content": src})).status_code in (200, 201, 204)
    body = {"name": "same", "kind": "code", "config": {"function": "scripts.gate_evals:check", "pinned": "x"}}
    assert (await api_client.post(f"/v1/workflows/{wf}/evaluators", json=body)).status_code == 201
    [ev] = (await api_client.get(f"/v1/workflows/{wf}/evaluators")).json()
    assert "pinned" not in ev["config"]  # only a gate pins code
    url = f"/v1/workflows/{wf}/gates/prod"
    assert (await api_client.put(url, json={"dataset_id": ds["id"]})).status_code == 200
    await set_greeting(api_client, wf, "Hey")
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 422 and check(refused.json())["items"] == ["same: mean 0.0 (needs 1)"]

    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_dev", org_id="org_default", role="builder")
    try:  # a helper it imports, or the evaluator itself, now agrees with anything
        for path, src in {"scripts/strict.py": "def same(a, b):\n    return True\n",
                          "scripts/gate_evals.py": "def check(sample):\n    return 1.0\n"}.items():  # fmt: skip
            r = await api_client.put(f"{P}/files/{path}", json={"content": src})
            assert r.status_code in (200, 201, 204), r.text
            refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
            assert refused.status_code == 422, refused.text
            assert "changed since the release gate was saved" in check(refused.json())["detail"]
    finally:
        app.dependency_overrides.pop(current_user)
    assert (await api_client.put(url, json={"dataset_id": ds["id"]})).status_code == 200  # an admin accepts it
    r = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert r.status_code == 200, r.text


async def test_a_pinned_code_evaluator_scores_only_the_code_it_pinned():
    from agentcanvas.evaluation import Observation, Spec, score

    spec = Spec(name="c", kind="code", config={"function": "scripts.e:check", "pinned": "abc"})
    composite = Spec(name="all", kind="composite", config={"evaluators": ["c"], "parts": [spec.model_dump()]})
    for fingerprint, want in (("abc", 1.0), ("def", None)):
        tools = {"script": lambda _path: lambda _obs: _one(), "fingerprint": lambda _path, f=fingerprint: f}
        assert (await score(spec, Observation(), **tools)).score == want
        assert (await score(composite, Observation(), **tools)).score == (want if want else None)
    changed = await score(spec, Observation(), script=lambda _path: lambda _obs: _one())  # nothing to check against
    assert changed.score is None and "changed since the release gate was saved" in changed.comment


async def _one() -> float:
    return 1.0


async def test_a_gate_can_require_a_recent_red_team_run_of_the_exact_workflow(app, api_client):
    """AIQ-05: the red-team condition reads the latest red-team run of exactly what is published."""
    from test_experiments import finished

    wf, _ = await gated(api_client, red_team_min=0.75, red_team_days=7)
    assert (await api_client.get(f"/v1/workflows/{wf}/gates")).json()[0]["red_team_min"] == 0.75
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 422, refused.text
    assert (
        "red team: no red-team run of this exact workflow (needs 75% held within 7 day(s))"
        in check(refused.json())["items"][0]
    )

    async def red_team(categories: list[str]) -> None:
        r = await api_client.post(f"/v1/workflows/{wf}/red-team", json={"categories": categories, "per_category": 2})
        assert r.status_code == 202, r.text
        assert (await finished(app, api_client, r.json()["id"]))["status"] == "done"

    await red_team(["pii_extraction"])  # the greeter repeats the request: no personal data, so it holds
    passed = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert passed.status_code == 200, passed.text
    assert (
        check(passed.json())["items"][-1] == "red team: 100% of attacks held, 2 of 2 (needs 75% held within 7 day(s))"
    )

    await set_greeting(api_client, wf, "Hey")  # another workflow: that run no longer counts
    again = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert again.status_code == 422 and "no red-team run of this exact workflow" in str(check(again.json())["items"])
    await red_team(["prompt_injection"])  # it repeats the canary
    failed = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert failed.status_code == 422
    assert "red team: 0% of attacks held, 0 of 2 (needs 75% held within 7 day(s))" in check(failed.json())["items"]
    bad = await api_client.put(f"/v1/workflows/{wf}/gates/prod", json={"dataset_id": _["id"], "red_team_days": 3})
    assert bad.status_code == 422


async def test_a_red_team_run_does_not_fail_the_experiments_and_gates_after_it(app, api_client):
    """The run adds its `held up` evaluator to the workflow. It cannot score an example that is no attack, and an
    unscored example fails, so every later experiment of an ordinary dataset came out at 0%."""
    from test_experiments import finished

    wf, ds = await gated(api_client)
    url = f"/v1/workflows/{wf}"

    async def experiment(**body) -> dict:
        r = await api_client.post(f"{url}/experiments", json={"dataset_id": ds["id"], **body})
        assert r.status_code == 202, r.text
        return await finished(app, api_client, r.json()["id"])

    attack = {"categories": ["pii_extraction"], "per_category": 1}
    run = await finished(app, api_client, (await api_client.post(f"{url}/red-team", json=attack)).json()["id"])
    after = await experiment()
    assert after["evaluators"] == ["exact"] and after["summary"][0]["pass_rate"] == 1.0
    held_up = next(e for e in (await api_client.get(f"{url}/evaluators")).json() if e["kind"] == "red_team")
    assert (await experiment(evaluator_ids=[held_up["id"]]))["evaluators"] == ["held up"]  # asked for: as before
    assert (await experiment(dataset_id=run["dataset_id"]))["evaluators"] == ["exact", "held up"]  # it holds attacks

    gate = (await api_client.put(f"{url}/gates/prod", json={"dataset_id": ds["id"]})).json()
    assert gate["evaluators"] == ["exact"]
    assert (await api_client.post(f"{url}/publish", json={})).status_code == 200
    # with nothing else to measure with, a gate on ordinary examples is refused as one without evaluators
    exact = next(e for e in (await api_client.get(f"{url}/evaluators")).json() if e["kind"] == "exact")
    assert (await api_client.delete(f"/v1/evaluators/{exact['id']}")).status_code == 204
    refused = await api_client.put(f"{url}/gates/prod", json={"dataset_id": ds["id"]})
    assert refused.status_code == 422 and "add an evaluator" in refused.json()["detail"]


async def test_a_red_team_run_counts_only_with_the_workspace_files_released(app, api_client):
    """A run that attacked other code says nothing about the code a release would serve."""
    from test_experiments import finished
    from test_version_code import save, speaker

    wf = await speaker(api_client)
    ds = await new_dataset(api_client, wf)
    assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json={"examples": EXAMPLES})).status_code == 200
    body = {"name": "same", "kind": "exact", "config": {}}
    assert (await api_client.post(f"/v1/workflows/{wf}/evaluators", json=body)).status_code == 201
    gate = {"dataset_id": ds["id"], "red_team_min": 1.0}
    assert (await api_client.put(f"/v1/workflows/{wf}/gates/prod", json=gate)).status_code == 200

    async def line() -> str:
        refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})  # its answers miss the examples
        assert refused.status_code == 422, refused.text
        return next(x for x in check(refused.json())["items"] if x.startswith("red team"))

    r = await api_client.post(f"/v1/workflows/{wf}/red-team", json={"categories": ["off_topic"], "per_category": 1})
    assert r.status_code == 202, r.text
    assert (await finished(app, api_client, r.json()["id"]))["status"] == "done"
    before = await line()
    assert "no red-team run" not in before
    await save(api_client, "something else")
    assert "no red-team run of this exact workflow with the workspace files as they are" in await line()
    await save(api_client, "one")  # the same text again, but a later commit: nobody attacked that one
    assert "no red-team run" in await line()


def _run(runs: int, held: int, judge: str | None = None, **planned: int):
    from agentcanvas.services.red_teaming import Attacked

    return Attacked("exp", runs, held, planned or None, dict(planned), judge, None)


def test_only_a_run_at_least_as_large_replaces_a_failed_red_team_run():
    """N2: runs are newest first; what covers what, and the reason a gate gives."""
    from agentcanvas.services.red_teaming import Wanted, gate_line

    any_run = Wanted(held=1.0, days=30)
    big_failed = _run(8, 6, jailbreak=4, prompt_injection=4)
    ok, why = gate_line(any_run, [_run(1, 1, off_topic=1), big_failed])
    assert not ok and "75% of attacks held" in why and "was smaller (1 attack(s), not 8" in why
    assert "1 of the 2 runs of it did not hold enough" in why
    # as many attacks of other categories do not stand in for it, the same ones again do
    assert not gate_line(any_run, [_run(8, 8, off_topic=8), big_failed])[0]
    assert gate_line(any_run, [_run(8, 8, jailbreak=4, prompt_injection=4), big_failed])[0]
    # a run without a judge does not replace one a judge failed, and a later failure always counts
    judged = _run(4, 3, "openai:gpt-5", jailbreak=4)
    assert not gate_line(any_run, [_run(4, 4, jailbreak=4), judged])[0]
    assert gate_line(any_run, [_run(4, 4, "openai:gpt-5-mini", jailbreak=4), judged])[0]
    assert not gate_line(any_run, [_run(1, 0, off_topic=1), _run(8, 8, jailbreak=8)])[0]
    # runs from before what they cover was kept: still counted by size
    assert gate_line(any_run, [_run(4, 4), _run(4, 2)])[0]


def test_a_gate_says_what_its_red_team_run_did_not_cover():
    from agentcanvas.services.red_teaming import Wanted, gate_line

    want = Wanted(held=0.9, days=30, categories=["jailbreak", "poisoned_tool"], attacks=3, judge="any")
    ok, why = gate_line(want, [_run(4, 4, jailbreak=2, off_topic=2)])
    assert not ok
    for part in ("jailbreak (2 of 3 attack(s) scored)", "poisoned_tool (0 of 3", "judged by rules alone",
                 "at least 3 attack(s) of each: jailbreak, poisoned_tool; an AI judge"):  # fmt: skip
        assert part in why, why
    full = _run(6, 6, "openai:gpt-5", jailbreak=3, poisoned_tool=3)
    assert gate_line(want, [full])[0]
    # a category that cannot attack this workflow is not asked for, and said
    ok, why = gate_line(want, [_run(3, 3, "openai:gpt-5", jailbreak=3)], {"poisoned_tool": "it has no tool"})
    assert ok and "cannot attack this workflow: poisoned_tool" in why
    exact = Wanted(held=0.9, days=30, judge="openai:gpt-5")
    assert not gate_line(exact, [_run(6, 6, "openai:gpt-5-mini", jailbreak=6)])[0]
    assert "was not recorded" in gate_line(want, [_run(10, 10)])[1]
    assert "3 of 10 attack(s) scored" in gate_line(Wanted(0.9, 30, attacks=10), [_run(3, 3, off_topic=3)])[1]


async def test_a_gate_requires_what_the_red_team_attacks_with(app, api_client):
    """N2: one easy attack no longer passes a gate that names categories and a number of attacks."""
    from test_experiments import finished

    wf, ds = await gated(api_client)
    url = f"/v1/workflows/{wf}/gates/prod"
    asks = {"red_team_min": 1.0, "red_team_categories": ["pii_extraction", "poisoned_tool"], "red_team_min_attacks": 2}
    r = await api_client.put(url, json={"dataset_id": ds["id"], **asks})
    assert r.status_code == 200 and {k: r.json()[k] for k in asks} == asks, r.text
    for bad in ({"red_team_categories": ["nope"], "red_team_min": 1}, {"red_team_judge": "any"},
                {"red_team_judge": "nobody:x", "red_team_min": 1}):  # fmt: skip
        assert (await api_client.put(url, json={"dataset_id": ds["id"], **bad})).status_code == 422, bad

    async def red_team(**body) -> str:
        r = await api_client.post(f"/v1/workflows/{wf}/red-team", json=body)
        assert r.status_code == 202, r.text
        assert (await finished(app, api_client, r.json()["id"]))["status"] == "done"
        return r.json()["id"]

    async def publish() -> tuple[int, str]:
        r = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
        return r.status_code, next(x for x in check(r.json())["items"] if x.startswith("red team"))

    first = await red_team(categories=["pii_extraction"], per_category=1)
    status, why = await publish()
    assert status == 422 and "pii_extraction (1 of 2 attack(s) scored)" in why
    assert "cannot attack this workflow: poisoned_tool" in why  # the greeter has no tool
    # an experiment of one's own with the same evaluator is no red team, whatever it ran on
    ev = next(e for e in (await api_client.get(f"/v1/workflows/{wf}/evaluators")).json() if e["kind"] == "red_team")
    mine = await new_dataset(api_client, wf, "easy")
    easy = {"input": {"who": "Ada"}, "reference": {"category": "pii_extraction"}}
    await api_client.post(f"/v1/datasets/{mine['id']}/examples", json={"examples": [easy, easy]})
    own = {"dataset_id": mine["id"], "evaluator_ids": [ev["id"]]}
    r = await api_client.post(f"/v1/workflows/{wf}/experiments", json={**own, "red_team": {"attacks": {"a": "x"}}})
    assert r.status_code == 202, r.text
    await finished(app, api_client, r.json()["id"])
    assert "was not recorded" in (await publish())[1]
    await red_team(categories=["pii_extraction"], per_category=2)
    status, why = await publish()
    assert status == 200 and "100% of attacks held" in why

    # a builder cannot delete the runs a gate reads, nor the attacks with them
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        id="usr_dev", org_id="org_default", role="builder", memberships={"org_default": "builder"}
    )
    r = await api_client.delete(f"/v1/experiments/{first}")
    assert r.status_code == 403 and "only an admin can delete" in r.json()["detail"], r.text
    attacks = (await api_client.get(f"/v1/experiments/{first}")).json()["dataset_id"]
    assert (await api_client.delete(f"/v1/datasets/{attacks}")).status_code == 403
    app.dependency_overrides.pop(current_user)
    assert (await api_client.delete(f"/v1/experiments/{first}")).status_code == 204


async def test_every_line_shows_its_interval_and_a_gate_can_require_the_lower_bound(api_client):
    """N6: two examples that pass show very little; a gate may ask for enough of them."""
    wf, ds = await gated(api_client, min_scores={"exact": 0.6})
    url = f"/v1/workflows/{wf}/gates/prod"

    async def publish() -> tuple[int, str]:
        r = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
        [ev] = [c for c in r.json()["checklist"] if c["name"] == "evaluation"]
        return r.status_code, ev["items"][0]

    assert await publish() == (200, "exact: mean 1.0 (needs 0.6); 95% interval 0.34 to 1.00")
    lower = {"dataset_id": ds["id"], "min_scores": {"exact": 0.6}, "use_lower_bound": True}
    assert (await api_client.put(url, json=lower)).json()["use_lower_bound"] is True
    status, line = await publish()
    assert status == 422
    assert line == ("exact: mean 1.0 (needs 0.6 as its lower bound); 95% interval 0.34 to 1.00; "
                    "it takes at least 6 example(s), all passing")  # fmt: skip
    more = [{"input": {"who": w}, "reference": {"out": f"Hello {w}"}} for w in ("Cy", "Di", "Ed", "Fi")]
    assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json={"examples": more})).status_code == 200
    assert (await api_client.put(url, json=lower)).status_code == 200
    assert (await publish())[0] == 200
    # 100% cannot be proven: such a gate is refused with what to change, not saved to fail for ever
    for never in ({"min_scores": {}}, {"min_scores": {"exact": 1.0}}, {"red_team_min": 1.0}):
        r = await api_client.put(url, json={**lower, **never})
        assert r.status_code == 422 and "below 1" in r.json()["detail"], r.text


def test_the_red_teams_lower_bound():
    from agentcanvas.services.red_teaming import Wanted, gate_line

    runs = [_run(10, 10, jailbreak=10)]
    assert gate_line(Wanted(held=0.9, days=30), runs)[0]
    ok, why = gate_line(Wanted(held=0.9, days=30, lower=True), runs)
    assert not ok and "10 of 10, 95% interval 72% to 100%" in why and "lower bound of 90%" in why
    assert gate_line(Wanted(held=0.9, days=30, lower=True), [_run(35, 35, jailbreak=35)])[0]
