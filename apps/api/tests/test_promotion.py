"""Promotion, rollback, release history and environment rules (DEV-1)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from test_gates import check, gated
from test_publish import bearer, make_greeter, set_greeting
from test_roles import act_as

from agentcanvas.api.deps import current_user
from agentcanvas.db.models import AuditLog, DeploymentRelease


@pytest.fixture
def as_user(app):
    yield lambda role, user_id="usr_dev": act_as(app, role, user_id)
    app.dependency_overrides.pop(current_user, None)


async def _publish(api, wf: str, env: str) -> dict:
    r = await api.post(f"/v1/workflows/{wf}/publish", json={"environment": env})
    assert r.status_code == 200, r.text
    return r.json()


async def _say(api, dep: dict, key: str, who: str = "Ada") -> str:
    r = await api.post(f"/v1/deployments/{dep['id']}/runs/wait", json={"input": {"who": who}}, headers=bearer(key))
    assert r.status_code == 200, r.text
    return r.json()["output"]["out"]


async def _rule(api, env: str, **rule) -> dict:
    r = await api.put(f"/v1/org/environments/{env}/rule", json=rule)
    assert r.status_code == 200, r.text
    return r.json()


async def test_promote_releases_the_staging_version_unchanged_and_draft_edits_do_not_leak(api_client):
    wf = await make_greeter(api_client)
    staging = await _publish(api_client, wf, "staging")
    await set_greeting(api_client, wf, "Howdy")  # the draft moves on after staging tested it

    r = await api_client.post(f"/v1/workflows/{wf}/promote", json={"from_environment": "staging",
                                                                    "to_environment": "prod"})  # fmt: skip
    assert r.status_code == 200, r.text
    prod = r.json()
    assert prod["deployment"]["version_id"] == staging["deployment"]["version_id"]  # the very same version
    assert prod["deployment"]["semver"] == "1.0.0" and prod["api_key"]
    assert [c["name"] for c in prod["checklist"]][:5] == ["validation", "policies", "secrets", "model keys", "tests"]
    assert await _say(api_client, prod["deployment"], prod["api_key"]) == "Hello Ada"  # not the draft's Howdy
    assert len((await api_client.get(f"/v1/workflows/{wf}/versions")).json()) == 1  # nothing new was pinned

    again = await api_client.post(f"/v1/workflows/{wf}/promote", json={"from_environment": "staging",
                                                                        "to_environment": "prod"})  # fmt: skip
    assert again.status_code == 409 and "serves v1.0.0 already" in again.json()["detail"]
    nothing = await api_client.post(f"/v1/workflows/{wf}/promote", json={"from_environment": "dev",
                                                                          "to_environment": "prod"})  # fmt: skip
    assert nothing.status_code == 409 and "dev serves no version" in nothing.json()["detail"]
    both = await api_client.post(f"/v1/workflows/{wf}/promote", json={"to_environment": "prod"})
    assert both.status_code == 422

    [history] = [(await api_client.get(f"/v1/deployments/{prod['deployment']['id']}/releases")).json()]
    assert [(h["action"], h["from_environment"], h["semver"], h["current"]) for h in history] == [
        ("promote", "staging", "1.0.0", True)
    ]
    entry = (await api_client.get("/v1/org/audit", params={"action": "promote", "limit": 1})).json()[0]
    assert entry["detail"]["environment"] == "prod" and entry["detail"]["from_environment"] == "staging"

    assert (await api_client.delete(f"/v1/deployments/{staging['deployment']['id']}")).status_code == 204
    withdrawn = await api_client.post(f"/v1/workflows/{wf}/promote", json={"from_environment": "staging",
                                                                            "to_environment": "qa"})  # fmt: skip
    assert withdrawn.status_code == 409 and "staging serves no version" in withdrawn.json()["detail"]


async def test_a_promotion_runs_the_checklist_against_the_version_for_the_target(api_client):
    wf = await make_greeter(api_client)
    await _publish(api_client, wf, "staging")
    case = {"name": "polite", "input": {"who": "Ada"}, "expect": {"channels": {"out": "Good day Ada"}}}
    assert (await api_client.post(f"/v1/workflows/{wf}/test-cases", json=case)).status_code == 201
    await set_greeting(api_client, wf, "Good day")  # the draft would pass; the staging version does not
    r = await api_client.post(f"/v1/workflows/{wf}/promote", json={"from_environment": "staging",
                                                                    "to_environment": "prod"})  # fmt: skip
    assert r.status_code == 422 and r.json()["detail"].startswith("promote refused: tests: 0/1")
    assert (await api_client.get(f"/v1/workflows/{wf}/deployments")).json()[0]["environment"] == "staging"


async def test_the_gate_is_checked_against_the_targets_live_version_and_an_override_is_audited(api_client, as_user):
    wf, _ = await gated(api_client, min_scores={"exact": 0.9})  # a gate on prod
    await set_greeting(api_client, wf, "Hey")  # fails the gate
    await _publish(api_client, wf, "staging")  # staging has no gate
    body = {"from_environment": "staging", "to_environment": "prod"}
    refused = await api_client.post(f"/v1/workflows/{wf}/promote", json=body)
    assert refused.status_code == 422 and "evaluation:" in refused.json()["detail"]
    as_user("builder")
    builder = await api_client.post(f"/v1/workflows/{wf}/promote", json={**body, "override_reason": "trust me"})
    assert builder.status_code == 403
    as_user("admin")
    over = await api_client.post(f"/v1/workflows/{wf}/promote", json={**body, "override_reason": "ticket 7"})
    assert over.status_code == 200, over.text
    assert check(over.json())["detail"].startswith("overridden by usr_dev: ticket 7")
    entry = (await api_client.get("/v1/org/audit", params={"action": "promote", "limit": 1})).json()[0]
    assert entry["detail"]["gate_override"] == "ticket 7"


async def test_rollback_repoints_in_one_call_and_keeps_the_key(app, api_client):
    wf = await make_greeter(api_client)
    first = await _publish(api_client, wf, "prod")
    dep, key = first["deployment"], first["api_key"]
    await set_greeting(api_client, wf, "Howdy")
    assert (await _publish(api_client, wf, "prod"))["deployment"]["semver"] == "1.1.0"
    assert await _say(api_client, dep, key) == "Howdy Ada"

    r = await api_client.post(f"/v1/deployments/{dep['id']}/rollback", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["deployment"]["semver"] == "1.0.0" and out["release"]["action"] == "rollback"
    assert out["release"]["previous_semver"] == "1.1.0" and out["release"]["current"]
    assert await _say(api_client, dep, key) == "Hello Ada"  # the same key, the old version
    checks = (await api_client.post(f"/v1/deployments/{dep['id']}/rollback", json={})).json()
    assert "no earlier release" in checks["detail"]  # 1.1.0 was rolled back from: it is skipped
    history = (await api_client.get(f"/v1/deployments/{dep['id']}/releases")).json()
    assert [(h["action"], h["semver"]) for h in history] == [("rollback", "1.0.0"), ("publish", "1.1.0"),
                                                              ("publish", "1.0.0")]  # fmt: skip
    assert [h["current"] for h in history] == [True, False, False]

    forward = await api_client.post(f"/v1/deployments/{dep['id']}/rollback", json={"version": "1.1.0"})
    assert forward.status_code == 200 and forward.json()["deployment"]["semver"] == "1.1.0"
    await set_greeting(api_client, wf, "Hi")
    other = await api_client.post(f"/v1/workflows/{wf}/versions", json={"message": "never live"})
    assert other.status_code == 201, other.text
    never = await api_client.post(f"/v1/deployments/{dep['id']}/rollback", json={"version": "1.2.0"})
    assert never.status_code == 409 and "never served v1.2.0" in never.json()["detail"]
    entry = (await api_client.get("/v1/org/audit", params={"action": "rollback", "limit": 1})).json()[0]
    assert entry["detail"]["version"] == "1.1.0"
    async with app.state.db.sessionmaker() as s:
        assert len((await s.scalars(select(DeploymentRelease))).all()) == 4


async def test_without_a_rule_publish_is_unchanged_but_writes_history(app, api_client):
    wf = await make_greeter(api_client)
    pub = await _publish(api_client, wf, "prod")
    rule = (await api_client.get("/v1/org/environments/prod/rule")).json()
    assert rule["configured"] is False and rule["required_approvals"] == 0 and rule["direct_publish"] is True
    [release] = (await api_client.get(f"/v1/deployments/{pub['deployment']['id']}/releases")).json()
    assert release["action"] == "publish" and release["released_by"] == "usr_dev" and release["approved_by"] == []
    async with app.state.db.sessionmaker() as s:
        actions = (await s.scalars(select(AuditLog.action).where(AuditLog.action == "publish"))).all()
    assert actions == ["publish"]


async def test_an_environment_that_takes_versions_from_staging_refuses_the_draft(api_client, as_user):
    wf = await make_greeter(api_client)
    rule = await _rule(api_client, "prod", must_come_from="staging", direct_publish=True)
    assert rule["direct_publish"] is False and rule["configured"] is True  # coming from staging: never the draft
    r = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert r.status_code == 403 and "publish to staging, then promote" in r.json()["detail"]
    assert (await api_client.get(f"/v1/workflows/{wf}/versions")).json() == []  # nothing pinned

    dev = await _publish(api_client, wf, "dev")
    skip = await api_client.post(f"/v1/workflows/{wf}/promote", json={"from_environment": "dev",
                                                                       "to_environment": "prod"})  # fmt: skip
    assert skip.status_code == 403 and "has not been released to staging" in skip.json()["detail"]
    by_version = await api_client.post(f"/v1/workflows/{wf}/promote", json={"version": dev["deployment"]["version_id"],
                                                                             "to_environment": "staging"})  # fmt: skip
    assert by_version.status_code == 200, by_version.text
    ok = await api_client.post(f"/v1/workflows/{wf}/promote", json={"from_environment": "staging",
                                                                     "to_environment": "prod"})  # fmt: skip
    assert ok.status_code == 200 and ok.json()["deployment"]["version_id"] == dev["deployment"]["version_id"]

    loop = await api_client.put("/v1/org/environments/staging/rule", json={"must_come_from": "prod"})
    assert loop.status_code == 422 and "'staging' and 'prod' would each wait for the other" in loop.json()["detail"]
    self_loop = await api_client.put("/v1/org/environments/qa/rule", json={"must_come_from": "qa"})
    assert self_loop.status_code == 422
    assert [r["environment"] for r in (await api_client.get("/v1/org/environment-rules")).json()] == ["prod"]
    as_user("builder")
    assert (await api_client.put("/v1/org/environments/prod/rule", json={})).status_code == 403
    assert (await api_client.delete("/v1/org/environments/prod/rule")).status_code == 403
    assert (await api_client.get("/v1/org/environments/prod/rule")).status_code == 200
    as_user("admin")
    assert (await api_client.delete("/v1/org/environments/prod/rule")).status_code == 204
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})).status_code == 200


async def test_only_what_staging_served_itself_goes_on_to_prod(api_client):
    """That staging serves some version says nothing about the others: one it never had is refused, one it served
    before the present one is not."""
    wf = await make_greeter(api_client)
    await _rule(api_client, "prod", must_come_from="staging")

    async def promote(version: str) -> int:
        body = {"version": version, "to_environment": "prod"}
        return (await api_client.post(f"/v1/workflows/{wf}/promote", json=body)).status_code

    served = []
    for greeting in ("One", "Two"):
        await set_greeting(api_client, wf, greeting)
        served.append((await _publish(api_client, wf, "staging"))["deployment"]["version_id"])
    await set_greeting(api_client, wf, "Three")
    never = (await _publish(api_client, wf, "dev"))["deployment"]["version_id"]
    assert await promote(never) == 403
    assert await promote(served[0]) == 200 and await promote(served[1]) == 200


async def test_a_rule_names_only_the_organisations_environments(api_client):
    assert (await api_client.put("/v1/org/settings", json={"environments": ["dev", "prod"]})).status_code == 200
    r = await api_client.put("/v1/org/environments/staging/rule", json={"required_approvals": 1})
    assert r.status_code == 422
    r = await api_client.put("/v1/org/environments/prod/rule", json={"must_come_from": "staging"})
    assert r.status_code == 422
    assert (await api_client.put("/v1/org/environments/prod/rule", json={"must_come_from": "dev"})).status_code == 200


async def _served(app, dep_id: str, versions: list[str], days_apart: int) -> None:
    """A history as if each version was released `days_apart` days after the one before, the last one today."""
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    async with app.state.db.sessionmaker() as s:
        rows = (await s.scalars(select(DeploymentRelease).where(DeploymentRelease.deployment_id == dep_id))).all()
        for r in rows:
            r.created_at = now - timedelta(days=days_apart * (len(versions) - 1 - versions.index(r.version_id)))
        await s.commit()


async def test_an_environment_others_take_versions_from_is_not_removed(api_client):
    """Without it, nothing could be released to the environment that waits for its versions."""
    await _rule(api_client, "prod", must_come_from="dev")
    refused = await api_client.put("/v1/org/settings", json={"environments": ["staging", "prod"]})
    assert refused.status_code == 409 and "'dev' cannot be removed: prod takes its versions" in refused.json()["detail"]
    assert (await api_client.get("/v1/org/settings")).json()["environments"] is None
    # both at once, or after the rule is gone
    assert (await api_client.put("/v1/org/settings", json={"environments": ["staging"]})).status_code == 200
    assert (await api_client.put("/v1/org/settings", json={"environments": []})).status_code == 200
    assert (await api_client.delete("/v1/org/environments/prod/rule")).status_code == 204
    assert (await api_client.put("/v1/org/settings", json={"environments": ["prod"]})).status_code == 200


async def test_a_rollback_reaches_only_versions_served_lately_where_a_rule_protects_the_environment(app, api_client):
    """N8: a rollback needs no approval and skips the gate, so a year-old version was one call away."""
    wf = await make_greeter(api_client)
    versions = []
    for greeting in ("One", "Two", "Three", "Four", "Five", "Six", "Seven"):
        await set_greeting(api_client, wf, greeting)
        dep = (await _publish(api_client, wf, "prod"))["deployment"]
        versions.append(dep["version_id"])
    url = f"/v1/deployments/{dep['id']}/rollback"
    await _served(app, dep["id"], versions, days_apart=100)
    first = {"version": versions[0]}
    free = await api_client.post(url, json=first)
    assert free.status_code == 200, free.text  # no rule, no gate: as before
    assert (await api_client.post(url, json={"version": versions[-1]})).status_code == 200
    async with app.state.db.sessionmaker() as s:  # forget those two
        for r in (await s.scalars(select(DeploymentRelease).where(DeploymentRelease.action == "rollback"))).all():
            await s.delete(r)
        await s.commit()
    await _rule(api_client, "prod", required_approvals=1)
    old = await api_client.post(url, json=first)
    assert old.status_code == 409 and "promote it instead" in old.json()["detail"], old.text
    await _served(app, dep["id"], versions, days_apart=4)  # served 24 days ago: a rollback again
    assert (await api_client.post(url, json=first)).status_code == 200


async def test_the_fifth_last_version_is_still_a_rollback_away(app, api_client):
    wf = await make_greeter(api_client)
    versions = []
    for greeting in ("One", "Two", "Three", "Four", "Five", "Six"):
        await set_greeting(api_client, wf, greeting)
        dep = (await _publish(api_client, wf, "prod"))["deployment"]
        versions.append(dep["version_id"])
    await _rule(api_client, "prod", required_approvals=1)
    await _served(app, dep["id"], versions, days_apart=100)
    url = f"/v1/deployments/{dep['id']}/rollback"
    assert (await api_client.post(url, json={"version": versions[0]})).status_code == 409
    assert (await api_client.post(url, json={"version": versions[1]})).status_code == 200


async def test_where_the_draft_is_not_taken_neither_is_a_version_nobody_released(app, api_client):
    """N8: with "promoted versions only" and no source environment, saving a version and promoting it by number put the
    draft live."""
    wf = await make_greeter(api_client)
    await _rule(api_client, "prod", direct_publish=False)
    saved = await api_client.post(f"/v1/workflows/{wf}/versions", json={"message": "mine"})
    assert saved.status_code == 201, saved.text
    body = {"version": saved.json()["id"], "to_environment": "prod"}
    r = await api_client.post(f"/v1/workflows/{wf}/promote", json=body)
    assert r.status_code == 403 and "has not been released to any environment" in r.json()["detail"], r.text
    staging = await _publish(api_client, wf, "staging")
    body["version"] = staging["deployment"]["version_id"]
    assert (await api_client.post(f"/v1/workflows/{wf}/promote", json=body)).status_code == 200
    # an organisation with this one environment has nowhere else to release first: a saved version may still go there
    assert (await api_client.put("/v1/org/settings", json={"environments": ["prod"]})).status_code == 200
    await set_greeting(api_client, wf, "Howdy")
    mine = (await api_client.post(f"/v1/workflows/{wf}/versions", json={"message": "mine"})).json()["id"]
    only = await api_client.post(f"/v1/workflows/{wf}/promote", json={"version": mine, "to_environment": "prod"})
    assert only.status_code == 200, only.text
