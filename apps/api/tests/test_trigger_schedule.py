"""A schedule says when it runs next and how its last run went (the trigger list), product review 2026-12-23."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from test_publish import make_greeter

from agentcanvas.api.v1.triggers import next_runs


def at(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def test_next_runs_follow_the_schedule_in_its_time_zone():
    # weekdays at 09:00 in Berlin, asked on a Friday afternoon: Monday, Tuesday, Wednesday (CET is UTC+1 in January)
    assert next_runs("0 9 * * 1-5", "Europe/Berlin", at("2027-01-15T14:00")) == [
        at("2027-01-18T08:00"), at("2027-01-19T08:00"), at("2027-01-20T08:00"),
    ]  # fmt: skip
    assert next_runs("*/15 * * * *", "UTC", at("2027-01-15T14:07")) == [
        at("2027-01-15T14:15"), at("2027-01-15T14:30"), at("2027-01-15T14:45"),
    ]  # fmt: skip
    assert next_runs("@daily", None, at("2027-01-15T00:00"), n=1) == [at("2027-01-16T00:00")]  # strictly after


def test_next_runs_agree_with_the_scheduler_through_daylight_saving():
    # 2026-10-25: 02:00-03:00 happens twice in Berlin. A set time fires on its first pass only; an hourly one on both
    assert next_runs("30 2 * * *", "Europe/Berlin", at("2026-10-24T12:00"), n=2) == [
        at("2026-10-25T00:30"), at("2026-10-26T01:30"),
    ]  # fmt: skip
    assert next_runs("30 * * * *", "Europe/Berlin", at("2026-10-25T00:00"), n=2) == [
        at("2026-10-25T00:30"), at("2026-10-25T01:30"),
    ]  # fmt: skip
    # 2027-03-28: 02:30 does not happen in Berlin, so that day has no run
    assert next_runs("30 2 * * *", "Europe/Berlin", at("2027-03-27T12:00"), n=1) == [at("2027-03-29T00:30")]


def test_next_runs_find_rare_and_impossible_schedules():
    assert next_runs("0 0 29 2 *", "UTC", at("2027-03-01T00:00"), n=1) == [at("2028-02-29T00:00")]
    assert next_runs("0 0 31 2 *", "UTC", at("2027-03-01T00:00")) == []  # 31 February never comes
    assert next_runs("not a schedule", "UTC", at("2027-03-01T00:00")) == []


async def test_the_trigger_list_says_when_a_schedule_runs_next_and_how_its_last_run_went(app, api_client):
    wf = await make_greeter(api_client)
    made = await api_client.post(
        f"/v1/workflows/{wf}/triggers",
        json={"kind": "cron", "config": {"schedule": "0 9 * * *", "timezone": "UTC", "input": {"who": "Ada"}}},
    )
    assert made.status_code == 201, made.text
    out = made.json()
    assert len(out["next_runs"]) == 3 and out["last_fired"] is None and out["last_run_status"] is None
    assert all(datetime.fromisoformat(t).strftime("%H:%M") == "09:00" for t in out["next_runs"])
    fired = await app.state.cron.tick(at("2026-10-06T09:00"))
    for rid in fired:
        await asyncio.wait_for(app.state.runner.handles[rid].done.wait(), 10)
    [trig] = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()
    assert datetime.fromisoformat(trig["last_fired"]) == at("2026-10-06T09:00")
    assert trig["last_run_id"] == fired[0] and trig["last_run_status"] == "success"

    hook = (await api_client.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook"})).json()
    assert hook["next_runs"] == [] and hook["last_fired"] is None
