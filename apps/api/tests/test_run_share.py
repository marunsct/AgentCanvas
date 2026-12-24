"""A run's summary page (HELP-7): links made by builders or by the member who ran an app, for the organisation or for
anyone; the page shows input, result, steps in words and approvals, never the fields hidden or kept out of traces;
tokens are kept hashed, and revoked or expired links open nothing."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from test_approvers import APPROVE, _member, _waiting
from test_apps import app_on, events, publish, run
from test_org_scope import act_as_b, org_b  # noqa: F401 - fixture
from test_project_access import act
from test_publish import make_greeter
from test_runs_v1 import triage_api  # noqa: F401 - fixture

from agentcanvas.api.deps import current_user
from agentcanvas.db.models import RunSummaryLink


@pytest.fixture
def as_user(app):
    yield lambda user_id, role, **extra: act(app, user_id, role, **extra)
    app.dependency_overrides.pop(current_user, None)


async def greeted(api, who: str = "Ada", **settings) -> tuple[str, str]:
    wf = await make_greeter(api)
    if settings:
        cur = (await api.get(f"/v1/workflows/{wf}")).json()
        ir = {**cur["ir"], "settings": {**cur["ir"].get("settings", {}), **settings}}
        r = await api.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
        assert r.status_code == 200, r.text
    r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": who}})
    done = events(r.text)[-1]
    assert done["type"] == "RUN_FINISHED", r.text
    return wf, done["runId"]


async def test_a_builder_shares_a_runs_summary_with_the_organisation(app, api_client, org_b, as_user):  # noqa: F811
    """HELP-7 AC: an org link opens for signed-in members only (the public read says to sign in), and shows the
    input, the result and the steps in words; the token is shown once and kept as its hash."""
    _, run_id = await greeted(api_client)
    r = await api_client.post(f"/v1/runs/{run_id}/summary-links", json={})
    assert r.status_code == 201, r.text
    made = r.json()
    token = made["token"]
    assert made["audience"] == "org" and made["path"] == f"/r/{token}" and made["active"] is True
    assert datetime.fromisoformat(made["expires_at"]) - datetime.now(UTC) > timedelta(days=29)
    async with app.state.db.sessionmaker() as s:
        row = (await s.scalars(select(RunSummaryLink))).one()
    assert token not in json.dumps({c.name: str(getattr(row, c.name)) for c in row.__table__.columns})

    public = await api_client.get(f"/v1/run-summaries/{token}")
    assert public.status_code == 401 and "sign in" in public.json()["detail"]
    page = (await api_client.get(f"/v1/me/run-summaries/{token}")).json()
    assert page["title"] == "Greeter" and page["status"] == "success" and page["hidden"] == 0
    assert page["input"] == [{"field": "who", "label": "who", "value": "Ada"}]
    assert page["result"] == [
        {"field": "who", "label": "who", "kind": "text", "value": "Ada"},
        {"field": "out", "label": "out", "kind": "text", "value": "Hello Ada"},
    ]  # fmt: skip
    assert [s["text"] for s in page["steps"]] == ["Step 1: greet ran. greet wrote out."]
    assert page["ai_notice"]
    listed = (await api_client.get(f"/v1/runs/{run_id}/summary-links")).json()
    assert [x["id"] for x in listed] == [made["id"]] and "token" not in listed[0]

    act_as_b(app)  # another organisation's member: the same 404 as an unknown link
    assert (await api_client.get(f"/v1/me/run-summaries/{token}")).status_code == 404
    app.dependency_overrides.pop(current_user)
    assert (await api_client.get("/v1/me/run-summaries/rsum_nope")).status_code == 404


async def test_a_link_for_anyone_hides_the_fields_asked_and_those_kept_out_of_traces(app, api_client, as_user):
    _, run_id = await greeted(api_client, trace_redact=["who"])
    r = await api_client.post(f"/v1/runs/{run_id}/summary-links", json={"audience": "anyone", "show_steps": False})
    token = r.json()["token"]
    page = (await api_client.get(f"/v1/run-summaries/{token}")).json()
    assert page["input"] == [] and [i["field"] for i in page["result"]] == ["out"] and page["hidden"] == 1
    assert page["steps"] == []
    _, run_id = await greeted(api_client)
    body = {"audience": "anyone", "hidden": ["out"]}
    token = (await api_client.post(f"/v1/runs/{run_id}/summary-links", json=body)).json()["token"]
    page = (await api_client.get(f"/v1/run-summaries/{token}")).json()
    assert [i["field"] for i in page["result"]] == ["who"] and "Hello" not in json.dumps(page)
    bad = await api_client.post(f"/v1/runs/{run_id}/summary-links", json={"hidden": ["nope"]})
    assert bad.status_code == 422 and "nope" in bad.text

    await _member(app, "usr_r", "r@example.com", "reviewer")  # links need run.start: a reviewer makes none
    as_user("usr_r", "reviewer")
    assert (await api_client.post(f"/v1/runs/{run_id}/summary-links", json={})).status_code == 403


async def test_revoked_and_expired_links_open_nothing(app, api_client):
    _, run_id = await greeted(api_client)
    made = (await api_client.post(f"/v1/runs/{run_id}/summary-links", json={"audience": "anyone"})).json()
    assert (await api_client.get(f"/v1/run-summaries/{made['token']}")).status_code == 200
    assert (await api_client.delete(f"/v1/runs/{run_id}/summary-links/{made['id']}")).status_code == 204
    gone = await api_client.get(f"/v1/run-summaries/{made['token']}")
    assert gone.status_code == 404
    assert (await api_client.get(f"/v1/runs/{run_id}/summary-links")).json()[0]["active"] is False

    later = (await api_client.post(f"/v1/runs/{run_id}/summary-links", json={"audience": "anyone"})).json()
    async with app.state.db.sessionmaker() as s:
        await s.execute(
            update(RunSummaryLink)
            .where(RunSummaryLink.id == later["id"])
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await s.commit()
    expired = await api_client.get(f"/v1/run-summaries/{later['token']}")
    assert expired.status_code == 404 and expired.json()["detail"] == gone.json()["detail"]  # one answer for all
    assert (await api_client.get("/v1/run-summaries/rsum_unknown")).json()["detail"] == gone.json()["detail"]


async def test_a_member_shares_their_own_app_run_with_the_organisation_only(app, api_client, as_user):
    dep = await publish(api_client)
    await app_on(api_client, dep, title="Say hello", output_layout=[{"field": "out", "label": "Greeting"}])
    await _member(app, "usr_u", "u@example.com", "user")
    await _member(app, "usr_v", "v@example.com", "user")
    as_user("usr_u", "user")
    done = events((await run(api_client, dep, input={"who": "Ada"})).text)[-1]
    base = f"/v1/apps/{dep}/runs/{done['runId']}/summary-links"
    assert (await api_client.post(base, json={"audience": "anyone"})).status_code == 403
    made = (await api_client.post(base, json={})).json()
    page = (await api_client.get(f"/v1/me/run-summaries/{made['token']}")).json()
    assert page["title"] == "Say hello"
    assert page["result"] == [{"field": "out", "label": "Greeting", "kind": "text", "value": "Hello Ada"}]
    assert (await api_client.post(f"/v1/runs/{done['runId']}/summary-links", json={})).status_code == 403
    as_user("usr_v", "user")  # another member opens the link, but makes none for someone else's run
    assert (await api_client.get(f"/v1/me/run-summaries/{made['token']}")).status_code == 200
    assert (await api_client.post(base, json={})).status_code == 404
    assert (await api_client.delete(f"{base}/{made['id']}")).status_code == 404
    as_user("usr_u", "user")
    assert (await api_client.delete(f"{base}/{made['id']}")).status_code == 204


async def test_approvals_show_who_decided_only_inside_the_organisation(app, triage_api):  # noqa: F811
    api, wf = triage_api, triage_api.wf_id
    item = await _waiting(api, wf, "th_summary")
    run_id = item["run_id"]
    org_link = (await api.post(f"/v1/runs/{run_id}/summary-links", json={})).json()["token"]
    anyone = (await api.post(f"/v1/runs/{run_id}/summary-links", json={"audience": "anyone"})).json()["token"]
    page = (await api.get(f"/v1/me/run-summaries/{org_link}")).json()
    assert page["status"] == "interrupted" and [a["outcome"] for a in page["approvals"]] == ["waiting"]
    r = await api.post(f"/v1/inbox/{item['id']}/decision", params={"stream": "true"}, json=APPROVE)
    assert events(r.text)[-1]["outcome"] == "success", r.text
    inside = (await api.get(f"/v1/me/run-summaries/{org_link}")).json()
    assert inside["status"] == "success" and inside["result"]  # what continued it is the outcome
    [decided] = inside["approvals"]
    assert decided["outcome"] == "approved" and decided["decided_at"] and decided["decided_by"]
    outside = (await api.get(f"/v1/run-summaries/{anyone}")).json()
    assert outside["approvals"][0]["outcome"] == "approved" and outside["approvals"][0]["decided_by"] is None


async def test_an_organisation_forbids_links_for_anyone_and_those_made_before_stop_opening(app, api_client):
    """Default: allowed. Off: none are made, the ones made before open for nobody, the organisation's own stay; on
    again they open again. The change is in the audit log."""
    _, run_id = await greeted(api_client)
    url = f"/v1/runs/{run_id}/summary-links"
    anyone = (await api_client.post(url, json={"audience": "anyone"})).json()
    org = (await api_client.post(url, json={})).json()
    public, member = f"/v1/run-summaries/{anyone['token']}", f"/v1/me/run-summaries/{anyone['token']}"
    assert (await api_client.get(public)).status_code == (await api_client.get(member)).status_code == 200

    async def allow(value: bool | None) -> None:
        r = await api_client.put("/v1/org/settings", json={"limits": {"public_run_summaries": value}})
        assert r.status_code == 200 and r.json()["limits"]["effective"]["public_run_summaries"] is (value is not False)

    await allow(False)
    unknown = (await api_client.get("/v1/run-summaries/rsum_unknown")).json()["detail"]
    for address in (public, member):
        r = await api_client.get(address)
        assert r.status_code == 404 and r.json()["detail"] == unknown
    refused = await api_client.post(url, json={"audience": "anyone"})
    assert refused.status_code == 403 and "switched off" in refused.json()["detail"]
    assert (await api_client.get(f"/v1/me/run-summaries/{org['token']}")).status_code == 200
    assert (await api_client.get(f"/v1/run-summaries/{org['token']}")).status_code == 401
    listed = {x["id"]: x["active"] for x in (await api_client.get(url)).json()}
    assert listed == {anyone["id"]: False, org["id"]: True}
    log = (await api_client.get("/v1/org/audit")).json()
    assert "public_run_summaries" in json.dumps([e for e in log if e["action"] == "put_org_settings"])
    await allow(None)
    assert (await api_client.get(public)).status_code == 200


async def test_the_server_forbids_links_for_anyone_for_every_organisation(app, api_client):
    _, run_id = await greeted(api_client)
    url = f"/v1/runs/{run_id}/summary-links"
    token = (await api_client.post(url, json={"audience": "anyone"})).json()["token"]
    app.state.settings.public_run_summaries = False
    assert (await api_client.get(f"/v1/run-summaries/{token}")).status_code == 404
    assert (await api_client.post(url, json={"audience": "anyone"})).status_code == 403
    r = await api_client.put("/v1/org/settings", json={"limits": {"public_run_summaries": True}})
    assert r.status_code == 422 and "AGENTCANVAS_PUBLIC_RUN_SUMMARIES" in r.json()["detail"]
