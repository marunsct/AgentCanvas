"""AIQ-09: a deployment's limits per end user (requests a minute, runs and USD a day), for API callers by their
`user_id` (or OAuth sign-in) and for share link visitors by their visitor secret."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import update
from test_publish import bearer, make_greeter
from test_ratelimit import limits  # noqa: F401 - fixture
from test_share import ADA, BO, say, share_on

from agentcanvas.db.models import Run


async def _published(api) -> tuple[str, str, dict]:
    wf = await make_greeter(api)
    pub = (await api.post(f"/v1/workflows/{wf}/publish", json={})).json()
    dep = pub["deployment"]["id"]
    return dep, f"/v1/deployments/{dep}/runs/wait", bearer(pub["api_key"])


async def _limit(api, dep: str, **values) -> dict:
    r = await api.put(f"/v1/deployments/{dep}/limits", json=values)
    assert r.status_code == 200, r.text
    return r.json()


async def test_requests_a_minute_are_counted_for_each_end_user(api_client, limits):  # noqa: F811
    dep, call, key = await _published(api_client)
    assert (await api_client.get(f"/v1/deployments/{dep}/limits")).json() == {
        "requests_per_minute": None, "runs_per_day": None, "usd_per_day": None,
    }  # fmt: skip
    await _limit(api_client, dep, requests_per_minute=2)
    for _ in range(2):
        ok = await api_client.post(call, json={"input": {"who": "Ada"}, "user_id": "ada"}, headers=key)
        assert ok.status_code == 200, ok.text
    refused = await api_client.post(call, json={"input": {"who": "Ada"}, "user_id": "ada"}, headers=key)
    assert refused.status_code == 429 and refused.json()["limit"].startswith("enduser:")
    assert 1 <= int(refused.headers["retry-after"]) <= 61
    # another end user, and calls that name none, are not held back by Ada's use
    assert (await api_client.post(call, json={"input": {"who": "Bo"}, "user_id": "bo"}, headers=key)).status_code == 200
    assert (await api_client.post(call, json={"input": {"who": "X"}}, headers=key)).status_code == 200


async def test_runs_and_spending_a_day_are_limited_for_each_end_user(app, api_client):
    dep, call, key = await _published(api_client)
    await _limit(api_client, dep, runs_per_day=2, usd_per_day=0.5)
    first = await api_client.post(call, json={"input": {"who": "Ada"}, "user_id": "ada"}, headers=key)
    assert first.status_code == 200
    async with app.state.db.sessionmaker() as s:  # what Ada's first run cost
        await s.execute(update(Run).where(Run.id == first.json()["run_id"]).values(cost_usd=Decimal("0.6")))
        await s.commit()
    spent = await api_client.post(call, json={"input": {"who": "Ada"}, "user_id": "ada"}, headers=key)
    assert spent.status_code == 429 and spent.json()["limit"] == "enduser:usd_per_day"
    assert int(spent.headers["retry-after"]) <= 86_401 and "0.5 USD a day" in spent.json()["detail"]
    # continuing her conversation without naming her still counts against her (the conversation is hers)
    thread = {"input": {"who": "Ada"}, "thread_id": first.json()["thread_id"]}
    assert (await api_client.post(call, json=thread, headers=key)).status_code == 429
    await _limit(api_client, dep, runs_per_day=1)  # every field: the spending limit is gone now
    runs = await api_client.post(call, json={"input": {"who": "Ada"}, "user_id": "ada"}, headers=key)
    assert runs.status_code == 429 and runs.json()["limit"] == "enduser:runs_per_day"
    assert (await api_client.post(call, json={"input": {"who": "Bo"}, "user_id": "bo"}, headers=key)).status_code == 200
    await _limit(api_client, dep)  # no limits
    assert (
        await api_client.post(call, json={"input": {"who": "Ada"}, "user_id": "ada"}, headers=key)
    ).status_code == 200


async def test_share_link_visitors_are_limited_one_by_one(api_client):
    dep, _, _ = await _published(api_client)
    token = (await share_on(api_client, dep))["token"]
    await _limit(api_client, dep, runs_per_day=1)
    assert (await say(api_client, token, "Ada")).status_code == 200
    refused = await say(api_client, token, "Ada again")
    assert refused.status_code == 429 and refused.json()["limit"] == "enduser:runs_per_day"
    assert (await say(api_client, token, "Bo", visitor=BO)).status_code == 200
    assert ADA != BO


async def test_limits_are_checked_and_need_a_builder(app, api_client):
    from agentcanvas.api.deps import CurrentUser, current_user

    dep, _, _ = await _published(api_client)
    bad = await api_client.put(f"/v1/deployments/{dep}/limits", json={"runs_per_day": 0})
    assert bad.status_code == 422
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="u_v", org_id="org_default", role="viewer")
    try:
        assert (await api_client.put(f"/v1/deployments/{dep}/limits", json={})).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user, None)
