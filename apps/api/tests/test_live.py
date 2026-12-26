"""What is live in a project: deployments, schedules, webhooks, share links and last runs in one read-only list."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_publish import bearer, make_greeter, set_greeting
from test_roles import act_as
from test_share import publish, share_on

from agentcanvas.api.deps import current_user
from agentcanvas.api.v1.triggers import next_runs
from agentcanvas.services.live import next_fire
from agentcanvas.services.triggers import Cron

P = "/v1/projects/prj_default"


def at(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("timezone", "start"),
    [
        ("Europe/Berlin", "2026-10-24T12:00"), ("Europe/Berlin", "2027-03-27T12:00"),
        ("Australia/Lord_Howe", "2027-04-03T00:00"),  # by half an hour
        ("Australia/Lord_Howe", "2026-10-03T00:00"),
        ("America/Santiago", "2026-04-04T12:00"),  # at midnight: 23:00-24:00 twice, 00:00-01:00 never
        ("America/Santiago", "2026-09-05T12:00"),
        ("Pacific/Apia", "2011-12-29T20:00"),  # no 30 December that year
    ],
)  # fmt: skip
@pytest.mark.parametrize(
    "schedule", ["30 2 * * *", "*/30 * * * *", "0 0 * * *", "15 1-3 * * *", "0 */2 * * *", "45 23 * * 5,6"]
)
def test_the_shown_next_run_is_the_schedulers_through_every_clock_change(timezone, start, schedule):
    """Two pages say when a schedule runs next; the scheduler decides minute by minute. All three agree."""
    cron, tz, begin = Cron(schedule), ZoneInfo(timezone), at(start)
    minutes = [begin + timedelta(minutes=n) for n in range(1, 60 * 24 * 8)]
    fires = [t for t in minutes if cron.fires_at(t, tz)]
    for after in minutes[: 60 * 36 : 25]:
        then = next(t for t in fires if t > after)
        assert next_fire(schedule, timezone, after) == then
        assert next_runs(schedule, timezone, after, n=1) == [then]


def test_next_fire_reads_the_schedule_in_its_time_zone():
    assert next_fire("*/15 * * * *", None, at("2026-09-29T10:07")) == at("2026-09-29T10:15")
    assert next_fire("0 9 * * 1-5", "UTC", at("2026-10-02T09:00")) == at("2026-10-05T09:00")  # Friday -> Monday
    assert next_fire("0 9 * * *", "Europe/Berlin", at("2026-07-01T12:00")) == at("2026-07-02T07:00")  # summer time
    assert next_fire("@daily", "Europe/Berlin", at("2026-12-01T12:00")) == at("2026-12-01T23:00")


def test_next_fire_skips_a_time_the_clock_jumps_over_and_gives_up_on_impossible_dates():
    # 29 March 2026, Berlin: 02:00 becomes 03:00, so 02:30 does not happen that day
    assert next_fire("30 2 * * *", "Europe/Berlin", at("2026-03-28T12:00")) == at("2026-03-30T00:30")
    # 2026-10-25: 02:00-03:00 happens twice in Berlin, and an every-half-hour schedule runs in both
    assert next_fire("*/30 * * * *", "Europe/Berlin", at("2026-10-25T00:30")) == at("2026-10-25T01:00")
    assert next_fire("0 0 30 2 *", None, at("2026-01-01T00:00")) is None  # 30 February
    assert next_fire("not a schedule", None, at("2026-01-01T00:00")) is None


async def test_an_empty_project_has_nothing_live(api_client):
    r = await api_client.get(f"{P}/live")
    assert r.status_code == 200 and r.json() == []


async def test_live_lists_deployments_triggers_share_links_and_the_last_run(api_client):
    wf, dep, key = await publish(api_client)
    other = await make_greeter(api_client, "Hi")  # nothing live: listed with empty lists
    share = await share_on(api_client, dep)
    cron = (await api_client.post(f"/v1/workflows/{wf}/triggers", json={
        "kind": "cron", "deployment_id": dep, "config": {"schedule": "0 9 * * *", "timezone": "Europe/Berlin"},
    })).json()  # fmt: skip
    hook = (await api_client.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook"})).json()
    call = f"/v1/deployments/{dep}/runs/wait"
    done = await api_client.post(call, json={"input": {"who": "Ada"}}, headers=bearer(key))
    assert done.json()["status"] == "success"

    listed = {w["id"]: w for w in (await api_client.get(f"{P}/live")).json()}
    assert set(listed) == {wf, other}
    assert listed[other]["deployments"] == [] and listed[other]["triggers"] == [] and listed[other]["last_run"] is None
    w = listed[wf]
    assert w["name"] == "Greeter" and w["last_run"]["status"] == "success"
    [d] = w["deployments"]
    assert d["id"] == dep and d["semver"] == "1.0.0" and d["active"] is True and d["draft_changed"] is False
    assert d["mcp_url"].endswith(f"/v1/deployments/{dep}/mcp") and d["a2a_url"].endswith(f"/v1/deployments/{dep}/a2a")
    assert d["api_url"].endswith(f"/v1/deployments/{dep}") and d["share_path"] == f"/s/{share['token']}"
    by_kind = {t["kind"]: t for t in w["triggers"]}
    assert by_kind["cron"]["id"] == cron["id"] and by_kind["cron"]["schedule"] == "0 9 * * *"
    assert by_kind["cron"]["timezone"] == "Europe/Berlin" and by_kind["cron"]["next_run"] is not None
    assert by_kind["cron"]["deployment_id"] == dep
    assert by_kind["webhook"]["url"].endswith(f"/v1/hooks/{hook['id']}") and by_kind["webhook"]["next_run"] is None
    assert "secret" not in str(listed)  # the webhook's signing secret never leaves the trigger's creation

    await set_greeting(api_client, wf, "Howdy")  # the draft moves on: the deployment still runs 1.0.0
    await api_client.patch(f"/v1/triggers/{cron['id']}", json={"enabled": False})
    w = {w["id"]: w for w in (await api_client.get(f"{P}/live")).json()}[wf]
    assert w["deployments"][0]["draft_changed"] is True
    assert next(t for t in w["triggers"] if t["kind"] == "cron")["next_run"] is None  # switched off: no next run


async def test_viewers_see_what_is_live_but_not_the_share_link(app, api_client):
    _, dep, _ = await publish(api_client)
    await share_on(api_client, dep)
    act_as(app, "viewer")
    try:
        r = await api_client.get(f"{P}/live")
    finally:
        app.dependency_overrides.pop(current_user, None)
    assert r.status_code == 200
    [d] = r.json()[0]["deployments"]
    assert d["id"] == dep and d["share_path"] is None  # the link is a capability: builders hand it out
