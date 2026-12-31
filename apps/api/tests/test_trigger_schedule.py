"""A schedule says when it runs next and how its last run went (the trigger list), product review 2026-12-23."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from test_publish import make_greeter
from test_run_queue import limited  # noqa: F401 - a fixture

from agentcanvas.api.v1.triggers import next_runs
from agentcanvas.services.triggers import CronConfig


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
    assert next_runs("0 0 * * *", "Z" * 5000, at("2027-03-01T00:00")) == []
    with pytest.raises(ValueError, match="not a time zone"):  # it failed as a file name that is too long: a 500
        CronConfig(schedule="0 0 * * *", timezone="Z" * 5000)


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


# --- a trigger's run handed over (COMP-5) ---------------------------------------------------------------------------
async def _waiting_trigger_run(app, api_client, wf: str) -> tuple[str, str, str]:
    """A schedule's run waiting in the run queue behind a slow run (the organisation runs one at a time), and its server
    restarting: (the slow run, the trigger, the schedule's run)."""
    from test_kill_switch import _start_slow
    from test_redeploy import run_row
    from test_run_queue import _queued

    runner = app.state.runner
    blocker = await _start_slow(app, api_client, wf)
    made = await api_client.post(
        f"/v1/workflows/{wf}/triggers",
        json={"kind": "cron", "config": {"schedule": "0 9 * * *", "input": {"seconds": 0.01}}},
    )
    assert made.status_code == 201, made.text
    [run_id] = await app.state.cron.tick(at("2026-10-06T09:00"))
    assert await _queued(app, run_id)
    await runner.drain(0.05)
    row = await run_row(app, run_id)
    assert row.handover is True and row.queued is True
    assert row.trigger_id == made.json()["id"]  # kept on the run: the next server knows whose run it is
    runner.draining, runner.admission.closed = False, False  # the next server
    return blocker, made.json()["id"], run_id


async def _trigger(app, trigger_id: str):
    from agentcanvas.db.models import Trigger

    async with app.state.db.sessionmaker() as s:
        return await s.get(Trigger, trigger_id)


async def test_a_triggers_waiting_run_handed_over_keeps_its_trigger(app, api_client, limited):  # noqa: F811
    blocker, trigger_id, _ = await _waiting_trigger_run(app, api_client, limited)
    runner = app.state.runner
    resumed = await app.state.handover.tick()
    assert len(resumed) == 2
    [again] = [r for r in resumed if runner.handles[r].trigger_id == trigger_id]  # its result messages still go
    for r in resumed:
        if r != again:
            await runner.cancel(r)
    assert (await asyncio.wait_for(runner.wait(again), 10)).status == "success"
    from test_redeploy import run_row

    assert (await run_row(app, again)).trigger_id == trigger_id
    del blocker


async def test_a_triggers_waiting_run_is_skipped_when_runs_are_held_by_then(app, api_client, limited):  # noqa: F811
    """It never began: handed over, it is a new run of its schedule, which skips under a hold (a run that had begun,
    the slow one, is not new and continues)."""
    from test_redeploy import run_row

    blocker, trigger_id, run_id = await _waiting_trigger_run(app, api_client, limited)
    hold = await api_client.post("/v1/org/runs/holds", json={"reason": "looking into it", "workflow_id": limited})
    assert hold.status_code == 201, hold.text
    runner = app.state.runner
    resumed = await app.state.handover.tick()
    assert [runner.handles[r].thread_id for r in resumed] == [(await run_row(app, blocker)).thread_id]
    await runner.cancel(resumed[0])
    row = await run_row(app, run_id)
    assert row.status == "cancelled" and row.handover is False and row.error.startswith("skipped:")
    trig = await _trigger(app, trigger_id)
    assert trig.last_error.startswith("skipped:") and trig.failures == 0


async def test_a_triggers_waiting_run_is_refused_by_a_policy_made_by_then(app, api_client, limited):  # noqa: F811
    from test_policy_gate import _policy
    from test_redeploy import run_row

    blocker, trigger_id, run_id = await _waiting_trigger_run(app, api_client, limited)
    await _policy(api_client)  # blocks every workflow from now on
    runner = app.state.runner
    resumed = await app.state.handover.tick()
    assert [runner.handles[r].thread_id for r in resumed] == [(await run_row(app, blocker)).thread_id]
    await runner.cancel(resumed[0])
    row = await run_row(app, run_id)
    assert row.status == "error" and "No greeters" in row.error
    trig = await _trigger(app, trigger_id)
    assert "No greeters" in trig.last_error and trig.failures == 1
