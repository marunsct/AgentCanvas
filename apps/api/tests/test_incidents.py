"""AIQ-11: the AI incident register, drafts for high-risk systems, the 183-day retention floor, FRIA and DPIA."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from test_evaluators import new
from test_online import GREETS, call
from test_org_scope import act_as_b, org_b  # noqa: F401 - fixture
from test_publish import make_greeter, set_greeting
from test_retention import age, converse

from agentcanvas.api.deps import current_user
from agentcanvas.db.models import AiIncident, GuardEvent, Thread
from agentcanvas.ids import new_id
from agentcanvas.services.incidents import GUARD_SPIKE_MIN, IncidentJob

HIGH = {"risk_class": "high", "risk_rationale": "screens job applicants", "purpose": "Sort applications"}


async def published(api) -> tuple[str, str, str]:
    wf = await make_greeter(api)
    pub = (await api.post(f"/v1/workflows/{wf}/publish", json={})).json()
    return wf, pub["deployment"]["id"], pub["api_key"]


async def high_risk(api, dep: str, **more) -> None:
    r = await api.put(f"/v1/deployments/{dep}/system-record", json={**HIGH, **more})
    assert r.status_code == 200, r.text


async def register(api, **params) -> list[dict]:
    r = await api.get("/v1/org/incidents", params=params)
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def test_admins_write_incidents_down_and_close_a_serious_one_once_it_was_reported(app, api_client):
    _, dep, _ = await published(api_client)
    body = {"title": "Wrong refusals", "description": "It refused 40 valid claims", "severity": "high",
            "serious": True, "deployment_id": dep}  # fmt: skip
    r = await api_client.post("/v1/org/incidents", json=body)
    assert r.status_code == 201, r.text
    inc = r.json()
    assert (inc["status"], inc["source"], inc["environment"]) == ("open", "manual", "prod")
    assert inc["created_by"] == "usr_dev"
    due = datetime.fromisoformat(inc["report_due"]) - datetime.fromisoformat(inc["created_at"])
    assert due == timedelta(days=15)  # a serious incident is reported within 15 days
    assert [i["id"] for i in await register(api_client)] == [inc["id"]]
    assert await register(api_client, status="draft") == []

    url = f"/v1/org/incidents/{inc['id']}"
    closing = await api_client.patch(url, json={"status": "closed", "root_cause": "a prompt change"})
    assert closing.status_code == 422 and "reported" in closing.json()["detail"]
    dismissing = await api_client.patch(url, json={"status": "dismissed"})
    assert dismissing.status_code == 422  # opened: closed, not dismissed
    future = await api_client.patch(url, json={"reported_at": "2099-01-01T12:00:00Z"})
    assert future.status_code == 422 and "in the future" in future.json()["detail"]
    reported = datetime.now(UTC).isoformat()
    r = await api_client.patch(url, json={"status": "closed", "reported_at": reported, "authority_ref": "MSA-7"})
    assert r.status_code == 200, r.text
    closed = r.json()
    assert closed["closed_at"] and closed["report_due"] is None and closed["authority_ref"] == "MSA-7"
    assert closed["root_cause"] == ""  # the refused change kept nothing
    reopened = (await api_client.patch(url, json={"status": "open"})).json()
    assert reopened["closed_at"] is None
    assert (await api_client.patch(url, json={"status": "draft"})).status_code == 422

    actions = [e["action"] for e in (await api_client.get("/v1/org/audit", params={"limit": 5})).json()]
    assert actions[:2] == ["update_incident", "update_incident"] and "create_incident" in actions
    elsewhere = await api_client.post("/v1/org/incidents", json={"title": "x", "deployment_id": "dep_nope"})
    assert elsewhere.status_code == 404


async def test_the_register_is_the_organisations_own(app, api_client, org_b):  # noqa: F811
    inc = (await api_client.post("/v1/org/incidents", json={"title": "Ours"})).json()
    act_as_b(app)
    try:
        assert await register(api_client) == []
        assert (await api_client.get(f"/v1/org/incidents/{inc['id']}")).status_code == 404
        assert (await api_client.patch(f"/v1/org/incidents/{inc['id']}", json={"title": "x"})).status_code == 404
    finally:
        app.dependency_overrides.pop(current_user)


async def test_the_register_pages_by_cursor(api_client):
    for n in range(3):
        assert (await api_client.post("/v1/org/incidents", json={"title": f"n{n}"})).status_code == 201
    first = (await api_client.get("/v1/org/incidents", params={"limit": 2})).json()
    assert [i["title"] for i in first["items"]] == ["n2", "n1"] and first["next_cursor"]
    rest = (await api_client.get("/v1/org/incidents", params={"limit": 2, "cursor": first["next_cursor"]})).json()
    assert [i["title"] for i in rest["items"]] == ["n0"] and rest["next_cursor"] is None


async def test_a_high_risk_systems_rollback_drafts_an_incident_and_others_do_not(app, api_client):
    wf, dep, _ = await published(api_client)
    await set_greeting(api_client, wf, "Hey")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    assert (await api_client.post(f"/v1/deployments/{dep}/rollback", json={})).status_code == 200
    assert await register(api_client) == []  # not high risk: the release history says it already

    await high_risk(api_client, dep)
    assert (await api_client.post(f"/v1/deployments/{dep}/rollback", json={"version": "1.1.0"})).status_code == 200
    [draft] = await register(api_client)
    assert (draft["status"], draft["source"], draft["deployment_id"]) == ("draft", "rollback", dep)
    assert draft["title"] == "prod rolled back from v1.0.0" and draft["created_by"] is None
    r = await api_client.patch(f"/v1/org/incidents/{draft['id']}", json={"status": "dismissed"})
    assert r.status_code == 200 and r.json()["closed_at"]
    rec = (await api_client.get(f"/v1/deployments/{dep}/system-record")).json()
    assert [(i["source"], i["status"]) for i in rec["incidents"]] == [("rollback", "dismissed")]


async def test_a_high_risk_systems_eval_alert_drafts_one_incident(app, api_client):
    wf = await make_greeter(api_client)
    ev = await new(api_client, wf, "greets", "regex", GREETS)
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    dep, key = pub["deployment"]["id"], pub["api_key"]
    await high_risk(api_client, dep)
    body = {"evaluator_id": ev["id"], "alert_below": 0.5, "min_samples": 2}
    assert (await api_client.post(f"/v1/deployments/{dep}/online-evaluators", json=body)).status_code == 201
    await set_greeting(api_client, wf, "Hey")  # a regression
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    for who in ("Ada", "Bob", "Cy"):
        await call(app, api_client, dep, key, who)
    await app.state.online.report()  # open alerts are checked again: still one draft
    [draft] = await register(api_client)
    assert (draft["source"], draft["status"]) == ("eval_alert", "draft")
    assert draft["title"].startswith("greets: mean 0.00")
    [alert] = (await api_client.get(f"/v1/workflows/{wf}/alerts")).json()
    assert draft["source_ref"] == f"eval_alert:{alert['id']}"


async def _blocked(app, dep: str, wf: str, n: int, ago: timedelta) -> None:
    at = datetime.now(UTC) - ago
    async with app.state.db.sessionmaker() as s:
        s.add_all([
            GuardEvent(id=new_id("gev"), org_id="org_default", workflow_id=wf, deployment_id=dep, guard="PII",
                       source="org", stage="input", provider="builtin", outcome="blocked", created_at=at)
            for _ in range(n)
        ])  # fmt: skip
        await s.commit()


async def test_a_spike_of_guard_blocks_on_a_high_risk_system_drafts_an_incident(app, api_client):
    wf, dep, _ = await published(api_client)
    job = IncidentJob(app.state.db)
    await _blocked(app, dep, wf, GUARD_SPIKE_MIN, timedelta(minutes=10))
    assert await job.tick() == []  # not high risk
    await high_risk(api_client, dep)
    [inc_id] = await job.tick()
    assert await job.tick() == []  # one draft while it waits
    [draft] = await register(api_client)
    assert (draft["id"], draft["source"], draft["severity"]) == (inc_id, "guard_spike", "high")
    assert draft["title"] == f"Guards blocked {GUARD_SPIKE_MIN} times in an hour on prod"

    # a system whose guards always block this much has no spike
    wf2, dep2, _ = await published(api_client)
    await high_risk(api_client, dep2)
    await _blocked(app, dep2, wf2, GUARD_SPIKE_MIN, timedelta(minutes=5))
    await _blocked(app, dep2, wf2, 7 * 24 * 10, timedelta(days=2))  # 10 an hour, every hour of the week before
    assert await job.tick() == []


async def test_a_high_risk_systems_conversations_are_kept_183_days(app, api_client):
    wf, dep, _ = await published(api_client)
    await api_client.put("/v1/org/settings", json={"retention_days": 30})
    for t in ("th_draft", "th_young", "th_old"):
        await converse(api_client, wf, t)
    async with app.state.db.sessionmaker() as s:  # two of them are the deployment's conversations
        await s.execute(update(Thread).where(Thread.id.in_(["th_young", "th_old"])).values(deployment_id=dep))
        await s.commit()
    await age(app, "th_draft", 40)
    await age(app, "th_young", 40)
    await age(app, "th_old", 190)
    await _blocked(app, dep, wf, 2, timedelta(days=40))
    await high_risk(api_client, dep)

    assert sorted(await app.state.retention.tick(datetime.now(UTC))) == ["th_draft", "th_old"]
    assert (await api_client.get("/v1/threads/th_young")).status_code == 200  # 40 days: within the floor
    async with app.state.db.sessionmaker() as s:
        kept = (await s.scalars(select(GuardEvent).where(GuardEvent.deployment_id == dep))).all()
    assert len(kept) == 2  # its guard decisions too
    rec = (await api_client.get(f"/v1/deployments/{dep}/system-record")).json()
    assert (rec["data_handling"]["conversation_days"], rec["data_handling"]["minimum_days"]) == (30, 183)

    await api_client.put(f"/v1/deployments/{dep}/system-record", json={**HIGH, "risk_class": "limited"})
    assert await app.state.retention.tick(datetime.now(UTC)) == ["th_young"]  # no longer high risk: no floor


async def test_fria_and_dpia_are_drafted_from_the_record(app, api_client):
    _, dep, _ = await published(api_client)
    url = f"/v1/deployments/{dep}/system-record"
    await high_risk(api_client, dep, data_categories=["personal data", "health data"])
    notes = (await api_client.get(url)).json()["notes"]
    assert any("fundamental rights impact assessment" in n for n in notes)

    r = await api_client.get(f"{url}/export", params={"document": "fria"})
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == 'attachment; filename="Greeter-prod-v1.0.0-fria.md"'
    text = r.text
    assert text.startswith("# Fundamental rights impact assessment: Greeter (prod)")
    for point in ("(a) The process it is used in", "(b) When and how often", "(c) The people and groups",
                  "(d) Risks of harm", "(e) Human oversight", "(f) If the risks materialise"):  # fmt: skip
        assert f"## {point}" in text, point
    assert "| **Purpose** | Sort applications |" in text
    assert "To complete: the categories of people and groups likely to be affected" in text

    await high_risk(api_client, dep, affected_persons="job applicants", complaints="hr@example.com <b>",
                    use_period="weekdays", legal_basis="contract",
                    data_categories=["personal data", "health data"])  # fmt: skip
    notes = (await api_client.get(url)).json()["notes"]
    assert not any("fundamental rights impact assessment" in n for n in notes)
    text = (await api_client.get(f"{url}/export", params={"document": "fria"})).text
    assert "| **Affected** | job applicants |" in text and "| **Complaints** | hr@example.com \\<b\\> |" in text

    r = await api_client.get(f"{url}/export", params={"document": "dpia", "format": "html"})
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('-dpia.html"')
    assert "<h1>Data protection impact assessment: Greeter (prod)</h1>" in r.text
    assert "<h2>(b) Necessity and proportionality</h2>" in r.text and "<td>contract</td>" in r.text
    assert "<td>health data</td>" in r.text and "<b>" not in r.text  # sensitive data named, user text escaped
    assert "at least 183 days for a high-risk system" in r.text
    assert (await api_client.get(f"{url}/export", params={"document": "memo"})).status_code == 422


async def test_drafts_are_written_once_whatever_the_number_of_servers(app, api_client):
    """The unique source_ref: two servers drafting the same rollback at once write one incident."""
    import asyncio

    from agentcanvas.services import incidents

    _, dep, _ = await published(api_client)
    await high_risk(api_client, dep)

    async def one() -> object:
        async with app.state.db.sessionmaker() as s:
            got = await incidents.draft(s, dep, "rollback", "rollback:rel_1", "t", "d")
            await s.commit()
            return got

    await asyncio.gather(one(), one())
    async with app.state.db.sessionmaker() as s:
        assert len((await s.scalars(select(AiIncident))).all()) == 1
