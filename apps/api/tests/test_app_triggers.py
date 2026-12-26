"""COMP-5: app-event triggers. A new item in a connected app (here a GitHub issue, from a fake GitHub: no network)
starts a run: the first poll only notes where the app is, each new item starts one run across replicas, a run that
could not start keeps the cursor, and a connection that needs a person switches the trigger off and says so."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from connector_kit import ALICE, cclient, connect, enable, provider_for, settings  # noqa: F401 - fixtures
from sqlalchemy import select
from test_publish import greeter

from agentcanvas.db.models import EventDedup, Trigger
from agentcanvas.errors import InvalidInput, Unavailable
from agentcanvas.services import app_triggers, outbound
from agentcanvas.services.app_triggers import PollScheduler

ISSUES = "https://api.github.com/repos/acme/app/issues"
PARAMS = {"owner": "acme", "repo": "app"}
T0 = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)


def issue(n: int, title: str | None = None) -> dict:
    return {"id": n, "number": n, "title": title or f"Issue {n}", "created_at": f"2027-01-0{n % 9 + 1}T00:00:00Z"}


def page(cursor: str | None, items: list[dict]) -> dict:
    """One poll's exchange: GitHub's issues, newest first."""
    query = {"state": "all", "sort": "created", "direction": "desc", "per_page": 100}
    if cursor:
        query["since"] = cursor
    return {"request": {"method": "GET", "url": ISSUES, "query": query}, "response": {"json": items}}


@pytest.fixture
async def gh(app, cclient, monkeypatch):  # noqa: F811
    """GitHub switched on and connected for the organisation's service identity, and a workflow to start."""
    fake = provider_for(monkeypatch, "github")
    await enable(cclient, "github")
    await connect(cclient, fake, "github", service=True)
    cclient.headers.update(ALICE)
    wf = (await cclient.post("/v1/projects/prj_default/workflows", json={"name": "Greeter"})).json()["id"]
    r = await cclient.put(f"/v1/workflows/{wf}", json={"ir": greeter(wf, "Hello")}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    return fake, wf


async def make(cclient, wf: str, **config) -> dict:  # noqa: F811
    body = {"connector": "github", "trigger": "new_issue", "params": PARAMS,
            "input_mapping": {"who": "{{ body.title }}"}} | config  # fmt: skip
    r = await cclient.post(f"/v1/workflows/{wf}/triggers", json={"kind": "app", "config": body})
    assert r.status_code == 201, r.text
    return r.json()


async def row(app, trigger_id: str) -> Trigger:
    async with app.state.db.sessionmaker() as s:
        found = await s.get(Trigger, trigger_id)
        assert found is not None
        return found


async def finished(app, *, run_ids: list[str], api) -> list[str]:
    """What each run said (the greeter's output), once they ended."""
    out = []
    for rid in run_ids:
        h = await asyncio.wait_for(app.state.runner.wait(rid), 10)
        assert h.status == "success", h.events[-1]
        out.append((await api.get(f"/v1/threads/{h.thread_id}")).json()["values"]["out"])
    return out


async def test_the_first_poll_starts_nothing_and_keeps_the_newest_item_to_map_from(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    assert (
        trig["kind"] == "app"
        and trig["enabled"]
        and trig["primed"] is False
        and trig["config"]["identity"] == "service"
    )
    fake.script = [page(None, [issue(2, "Newest"), issue(1)])]
    assert await app.state.app_triggers.tick(T0) == []  # the app's old issues are not events
    assert fake.script == []
    t = await row(app, trig["id"])
    assert t.state == {"cursor": issue(2)["created_at"], "seen": ["2"], "primed": True} and t.polled_at is not None
    sample = (await cclient.get(f"/v1/triggers/{trig['id']}/sample")).json()
    assert sample["body"]["title"] == "Newest" and sample["content_type"] == "application/json"
    listed = (await cclient.get(f"/v1/workflows/{wf}/triggers")).json()[0]
    assert listed["primed"] is True and listed["polled_at"] is not None
    live = (await cclient.get("/v1/projects/prj_default/live")).json()  # the Live page lists it with the others
    assert [t["kind"] for w in live if w["id"] == wf for t in w["triggers"]] == ["app"]
    # polled at most once an interval
    assert await app.state.app_triggers.tick(T0 + timedelta(seconds=30)) == []


async def test_each_new_item_starts_one_run_oldest_first_mapped_into_the_input(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    fake.script = [page(None, [issue(2)])]
    await app.state.app_triggers.tick(T0)
    cursor = issue(2)["created_at"]
    fake.script = [page(cursor, [issue(2), issue(4, "Second"), issue(3, "First")])]  # "since" is inclusive at GitHub
    started = await app.state.app_triggers.tick(T0 + timedelta(minutes=2))
    assert await finished(app, api=cclient, run_ids=started) == ["Hello First", "Hello Second"]
    t = await row(app, trig["id"])
    assert t.state == {"cursor": issue(4)["created_at"], "seen": ["4"], "primed": True}
    assert t.last_run_id == started[-1] and t.last_error is None and t.failures == 0
    for rid in started:
        assert (
            app.state.runner.handles[rid].trigger_id == trig["id"] and app.state.runner.handles[rid].origin == "trigger"
        )
    # nothing new: nothing runs, the cursor stays
    fake.script = [page(issue(4)["created_at"], [issue(4)])]
    assert await app.state.app_triggers.tick(T0 + timedelta(minutes=4)) == []


async def test_items_made_in_the_same_second_run_once_each_and_none_is_missed(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)

    def at_two(n: int) -> dict:
        return issue(n) | {"created_at": issue(2)["created_at"]}

    cursor = issue(2)["created_at"]
    fake.script = [page(None, [issue(2)])]
    await app.state.app_triggers.tick(T0)
    # another issue of the same second shows up after the first check read that second
    fake.script = [page(cursor, [at_two(3), issue(2)])]
    started = await app.state.app_triggers.tick(T0 + timedelta(minutes=2))
    assert await finished(app, api=cclient, run_ids=started) == ["Hello Issue 3"]
    assert (await row(app, trig["id"])).state == {"cursor": cursor, "seen": ["2", "3"], "primed": True}
    fake.script = [page(cursor, [at_two(4), at_two(3), issue(2)])]
    started = await app.state.app_triggers.tick(T0 + timedelta(minutes=4))
    assert await finished(app, api=cclient, run_ids=started) == ["Hello Issue 4"]


async def test_a_place_kept_before_ids_were_runs_nothing_twice_and_misses_nothing_after(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    cursor = issue(2)["created_at"]
    async with app.state.db.sessionmaker() as s:
        t = await s.get(Trigger, trig["id"])
        t.state = {"cursor": cursor, "primed": True}  # as an older version kept it
        await s.commit()
    fake.script = [page(cursor, [issue(3), issue(2)])]
    started = await app.state.app_triggers.tick(T0)
    assert await finished(app, api=cclient, run_ids=started) == ["Hello Issue 3"]
    assert (await row(app, trig["id"])).state == {"cursor": issue(3)["created_at"], "seen": ["3"], "primed": True}


async def test_an_app_that_had_nothing_yet_starts_from_its_first_items(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    fake.script = [page(None, [])]
    await app.state.app_triggers.tick(T0)
    assert (await row(app, trig["id"])).state == {"cursor": None, "seen": [], "primed": True}
    fake.script = [page(None, [issue(2), issue(1)])]  # no cursor yet: GitHub is asked for the newest
    started = await app.state.app_triggers.tick(T0 + timedelta(minutes=2))
    assert await finished(app, api=cclient, run_ids=started) == ["Hello Issue 1", "Hello Issue 2"]


async def test_at_most_max_items_a_poll_and_the_rest_in_the_next(app, cclient, gh, monkeypatch):  # noqa: F811
    fake, wf = gh
    monkeypatch.setattr(app.state.app_triggers, "max_items", 2)
    trig = await make(cclient, wf)
    fake.script = [page(None, [])]
    await app.state.app_triggers.tick(T0)
    fake.script = [page(None, [issue(3), issue(2), issue(1)])]
    first = await app.state.app_triggers.tick(T0 + timedelta(minutes=2))
    assert await finished(app, api=cclient, run_ids=first) == ["Hello Issue 1", "Hello Issue 2"]
    assert (await row(app, trig["id"])).state["cursor"] == issue(2)["created_at"]  # issue 3 is read next time
    fake.script = [page(issue(2)["created_at"], [issue(2), issue(3)])]
    second = await app.state.app_triggers.tick(T0 + timedelta(minutes=4))
    assert await finished(app, api=cclient, run_ids=second) == ["Hello Issue 3"]


async def test_replicas_poll_a_trigger_once_and_an_item_never_runs_twice(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    fake.script = [page(None, [issue(1)])]
    await app.state.app_triggers.tick(T0)
    other = PollScheduler(app.state.db, app.state.runner, app.state.keyring)  # another replica
    cursor = issue(1)["created_at"]
    fake.script = [page(cursor, [issue(2)])]
    now = T0 + timedelta(minutes=2)
    mine, theirs = await asyncio.gather(app.state.app_triggers.tick(now), other.tick(now))
    assert len(mine) + len(theirs) == 1 and fake.script == []  # one of them claimed the poll
    await finished(app, api=cclient, run_ids=mine + theirs)
    # the cursor was not kept (say the database went away after the run started): the item comes back, and is not run
    async with app.state.db.sessionmaker() as s:
        t = await s.get(Trigger, trig["id"])
        t.state = {"cursor": cursor, "primed": True}
        await s.commit()
    fake.script = [page(cursor, [issue(2)])]
    assert await other.tick(now + timedelta(minutes=2)) == []
    assert (await row(app, trig["id"])).state["cursor"] == issue(2)["created_at"]


async def test_a_run_that_could_not_start_keeps_the_cursor_for_the_next_poll(app, cclient, gh, monkeypatch):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    fake.script = [page(None, [issue(1)])]
    await app.state.app_triggers.tick(T0)
    cursor = issue(1)["created_at"]
    real = app.state.runner.start
    calls = []

    async def restarting(*a, **kw):
        calls.append(kw["input"])
        if len(calls) == 2:  # the second item's start fails for a passing reason
            raise Unavailable("this server is restarting; retry the request")
        return await real(*a, **kw)

    monkeypatch.setattr(app.state.runner, "start", restarting)
    fake.script = [page(cursor, [issue(2), issue(3)])]
    started = await app.state.app_triggers.tick(T0 + timedelta(minutes=2))
    assert len(started) == 1 and await finished(app, api=cclient, run_ids=started) == ["Hello Issue 2"]
    t = await row(app, trig["id"])
    assert t.state["cursor"] == issue(2)["created_at"]  # issue 3 is read again
    assert "restarting" in t.last_error and t.failures == 1
    async with app.state.db.sessionmaker() as s:  # its claim was given back
        values = set((await s.scalars(select(EventDedup.value).where(EventDedup.handler == f"app:{trig['id']}"))).all())
    assert values == {"2"}
    fake.script = [page(issue(2)["created_at"], [issue(3)])]
    again = await app.state.app_triggers.tick(T0 + timedelta(minutes=4))
    assert await finished(app, api=cclient, run_ids=again) == ["Hello Issue 3"]
    t = await row(app, trig["id"])
    assert t.last_error is None and t.failures == 0


async def test_a_refused_start_is_tried_again_then_skipped_so_others_run(app, cclient, gh, monkeypatch):  # noqa: F811
    fake, wf = gh
    monkeypatch.setattr(app_triggers, "MAX_TRIES", 2)
    trig = await make(cclient, wf)
    alerts: list[tuple[str, str]] = []

    async def alert(trigger_id: str, why: str) -> None:
        alerts.append((trigger_id, why))

    app.state.app_triggers.start_failed_hooks = [alert]
    fake.script = [page(None, [issue(1)])]
    await app.state.app_triggers.tick(T0)
    cursor = issue(1)["created_at"]
    real = app.state.runner.start

    async def refusing(*a, **kw):
        if kw["input"] == {"who": "Issue 2"}:
            raise InvalidInput("the trigger's deployment is unpublished")
        return await real(*a, **kw)

    monkeypatch.setattr(app.state.runner, "start", refusing)
    fake.script = [page(cursor, [issue(2), issue(3)])]
    assert await app.state.app_triggers.tick(T0 + timedelta(minutes=2)) == []
    t = await row(app, trig["id"])
    assert t.state["cursor"] == cursor and "unpublished" in t.last_error and t.failures == 1
    assert alerts == [(trig["id"], "the trigger's deployment is unpublished")]
    fake.script = [page(cursor, [issue(2), issue(3)])]  # the second refusal of the same item: it is skipped
    started = await app.state.app_triggers.tick(T0 + timedelta(minutes=4))
    assert await finished(app, api=cclient, run_ids=started) == ["Hello Issue 3"]
    assert (await row(app, trig["id"])).state == {"cursor": issue(3)["created_at"], "seen": ["3"], "primed": True}


async def test_an_item_the_mapping_cannot_read_is_skipped_and_said(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf, input_mapping=None)  # the item is the input: fine for a dict
    patched = await cclient.patch(f"/v1/triggers/{trig['id']}", json={"input_mapping": {"who": "{{ body.title.x( }}"}})
    assert patched.status_code == 200, patched.text
    fake.script = [page(None, [])]
    await app.state.app_triggers.tick(T0)
    fake.script = [page(None, [issue(1)])]
    assert await app.state.app_triggers.tick(T0 + timedelta(minutes=2)) == []
    t = await row(app, trig["id"])
    assert "could not fill the workflow input" in t.last_error and t.state["cursor"] == issue(1)["created_at"]


async def test_held_runs_skip_the_items_without_failing(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    fake.script = [page(None, [issue(1)])]
    await app.state.app_triggers.tick(T0)
    hold = await cclient.post("/v1/org/runs/holds", json={"reason": "incident", "workflow_id": wf})
    assert hold.status_code == 201, hold.text
    fake.script = [page(issue(1)["created_at"], [issue(2)])]
    assert await app.state.app_triggers.tick(T0 + timedelta(minutes=2)) == []
    t = await row(app, trig["id"])
    assert t.last_error.startswith("skipped:") and t.failures == 0 and t.state["cursor"] == issue(2)["created_at"]


async def test_a_reconnect_switches_the_trigger_off_and_says_so(app, cclient, gh, monkeypatch):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    fake.script = [page(None, [issue(1)])]
    await app.state.app_triggers.tick(T0)
    alerts: list[tuple[str, str]] = []

    async def alert(trigger_id: str, why: str) -> None:
        alerts.append((trigger_id, why))

    app.state.app_triggers.start_failed_hooks = [alert]
    events: list[tuple[str, dict]] = []

    async def emitted(db, org_id, project_id, type_, data):
        events.append((type_, data))

    monkeypatch.setattr(outbound, "emit_detached", emitted)
    fake.expire()  # GitHub forgets the token, and refuses to renew it
    fake.refresh_error = "invalid_grant"
    assert await app.state.app_triggers.tick(T0 + timedelta(minutes=2)) == []
    t = await row(app, trig["id"])
    assert t.enabled is False and t.last_error.startswith("switched off:")
    assert t.last_error.endswith(": connect it again. Then switch this trigger on again."), t.last_error
    assert alerts and alerts[0][0] == trig["id"]
    assert events == [("trigger.disabled", {"trigger_id": trig["id"], "workflow_id": wf, "kind": "app",
                                            "connector": "github"})]  # fmt: skip
    listed = (await cclient.get(f"/v1/workflows/{wf}/triggers")).json()[0]
    assert any("Reconnect" in w for w in listed["warnings"])
    # switched off, it is not polled
    assert await app.state.app_triggers.tick(T0 + timedelta(minutes=10)) == []
    # reconnected and switched on: it starts afresh (what arrived meanwhile is not run)
    fake.refresh_error = None
    await connect(cclient, fake, "github", service=True)
    on = await cclient.patch(f"/v1/triggers/{trig['id']}", json={"enabled": True})
    assert on.status_code == 200 and on.json()["primed"] is False and on.json()["warnings"] == []
    fake.script = [page(None, [issue(5)])]
    assert await app.state.app_triggers.tick(T0 + timedelta(minutes=12)) == []
    assert (await row(app, trig["id"])).state == {"cursor": issue(5)["created_at"], "seen": ["5"], "primed": True}


async def test_making_an_app_trigger_checks_the_connector_its_trigger_and_settings(app, cclient, gh):  # noqa: F811
    _, wf = gh
    url = f"/v1/workflows/{wf}/triggers"
    base = {"connector": "github", "trigger": "new_issue", "params": PARAMS}
    for config, said in (
        ({**base, "connector": "nope"}, "no connector 'nope'"),
        ({**base, "trigger": "new_star"}, "has no trigger 'new_star' (it has: new_issue)"),
        ({**base, "params": {"owner": "acme"}}, "'repo' is a required property"),
        ({**base, "params": {**PARAMS, "repo": "a/b"}}, "repo"),
        ({**base, "identity": "starter"}, "identity"),
    ):
        r = await cclient.post(url, json={"kind": "app", "config": config})
        assert r.status_code == 422 and said in r.json()["detail"], r.text
    r = await cclient.post(url, json={"kind": "app", "config": base, "secret": "x" * 10})
    assert r.status_code == 422
    made = await make(cclient, wf)
    assert made["warnings"] == []
    # its event stays; its settings may change, and then it starts afresh
    r = await cclient.patch(f"/v1/triggers/{made['id']}", json={"config": {"trigger": "other"}})
    assert r.status_code == 422 and "make another one" in r.json()["detail"]
    async with app.state.db.sessionmaker() as s:
        t = await s.get(Trigger, made["id"])
        t.state = {"cursor": "2027-01-01T00:00:00Z", "primed": True}
        await s.commit()
    r = await cclient.patch(f"/v1/triggers/{made['id']}", json={"config": {"params": {"owner": "acme", "repo": "web"}}})
    assert r.status_code == 200, r.text
    assert r.json()["config"]["params"] == {"owner": "acme", "repo": "web"} and r.json()["primed"] is False
    assert (await row(app, made["id"])).state is None


async def test_a_connector_that_is_off_is_said_on_the_trigger(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    r = await cclient.put("/v1/org/connectors/github", json={"enabled": False})
    assert r.status_code == 200, r.text
    listed = (await cclient.get(f"/v1/workflows/{wf}/triggers")).json()[0]
    assert listed["warnings"] == ["GitHub is not switched on: an admin switches it on in Settings > Connectors"]
    assert await app.state.app_triggers.tick(T0) == []
    t = await row(app, trig["id"])
    assert "not switched on" in t.last_error and t.failures == 1 and t.enabled  # not a person's connection: stays on
    assert fake.script == []


async def test_poll_now_polls_at_once_or_fetches_a_sample_when_off(app, cclient, gh):  # noqa: F811
    fake, wf = gh
    trig = await make(cclient, wf)
    fake.script = [page(None, [issue(1, "First one")])]
    r = await cclient.post(f"/v1/triggers/{trig['id']}/poll-now")
    assert r.status_code == 200, r.text
    assert r.json() | {} == {"polled": True, "started": [], "found": 0, "primed": True, "sample": True, "skipped": [],
                             "error": None, "disabled": False}  # fmt: skip
    again = await cclient.post(f"/v1/triggers/{trig['id']}/poll-now")  # a double click
    assert again.status_code == 409, again.text
    await cclient.patch(f"/v1/triggers/{trig['id']}", json={"enabled": False})
    fake.script = [page(None, [issue(3, "Latest"), issue(2)])]
    off = await cclient.post(f"/v1/triggers/{trig['id']}/poll-now")
    assert off.status_code == 200 and off.json()["polled"] is False and off.json()["found"] == 2
    assert (await cclient.get(f"/v1/triggers/{trig['id']}/sample")).json()["body"]["title"] == "Latest"
    assert (await row(app, trig["id"])).state == {
        "cursor": issue(1)["created_at"],
        "seen": ["1"],
        "primed": True,
    }  # untouched
    hook = (await cclient.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook"})).json()
    assert (await cclient.post(f"/v1/triggers/{hook['id']}/poll-now")).status_code == 422


async def test_a_connector_triggers_sample_and_settings(cclient, gh):  # noqa: F811
    r = await cclient.get("/v1/connectors/github/triggers/new_issue/sample")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["title"] == "New issue in a repository" and out["sample"]["title"] == "Something is broken"
    assert out["input_schema"]["required"] == ["owner", "repo"]
    assert (await cclient.get("/v1/connectors/github/triggers/nope/sample")).status_code == 404


async def test_projects_as_code_carries_app_triggers(app, cclient, gh):  # noqa: F811
    """A project's manifest (DEV-5) holds its app triggers: exported, planned to nothing when unchanged, their
    settings and mapping changed in place (the same trigger, starting afresh), a new one made from the files, and one
    the files leave out deleted only with prune."""
    import yaml

    fake, wf = gh
    trig = await make(cclient, wf)
    m = "/v1/projects/prj_default/manifest"

    async def files() -> dict[str, str]:
        r = await cclient.get(f"{m}?format=json")
        assert r.status_code == 200, r.text
        return r.json()["files"]

    async def plan(given: dict[str, str], prune: bool = False) -> dict:
        r = await cclient.post(f"{m}/plan", json={"files": given, "prune": prune})
        assert r.status_code == 200, r.text
        return r.json()

    async def apply(given: dict[str, str], prune: bool = False) -> dict:
        p = await plan(given, prune)
        r = await cclient.post(f"{m}/apply", json={"files": given, "prune": prune, "plan_hash": p["plan_hash"]})
        assert r.status_code == 200, r.text
        return r.json()

    def changed(p: dict) -> list[tuple[str, str, str]]:
        return [(i["kind"], i["name"], i["action"]) for i in p["items"] if i["action"] != "none"]

    exported = await files()
    [spec] = yaml.safe_load(exported["workflows/greeter/triggers.yaml"])
    assert spec == {"name": "app", "kind": "app", "enabled": True, "config": {
        "connector": "github", "trigger": "new_issue", "params": PARAMS, "identity": "service",
        "input_mapping": {"who": "{{ body.title }}"}}}  # fmt: skip
    assert changed(await plan(exported)) == []

    async with app.state.db.sessionmaker() as s:  # it has polled: a change of settings starts it afresh
        t = await s.get(Trigger, trig["id"])
        assert t is not None
        t.state, t.polled_at = {"cursor": "2027-01-01T00:00:00Z", "primed": True}, T0
        await s.commit()
    spec["config"]["params"] = {"owner": "acme", "repo": "other"}
    spec["config"]["input_mapping"] = {"who": "{{ body.number }}"}
    new = {
        "name": "web-issues",
        "kind": "app",
        "enabled": False,
        "config": {"connector": "github", "trigger": "new_issue", "params": {"owner": "acme", "repo": "web"}},
    }
    exported["workflows/greeter/triggers.yaml"] = yaml.safe_dump([spec, new])
    done = await apply(exported)
    assert [(i["name"], i["action"]) for i in done["applied"]] == [
        ("greeter/app", "update"),
        ("greeter/web-issues", "create"),
    ]
    listed = {t["id"]: t for t in (await cclient.get(f"/v1/workflows/{wf}/triggers")).json()}
    assert len(listed) == 2 and listed[trig["id"]]["config"]["params"] == {"owner": "acme", "repo": "other"}
    assert listed[trig["id"]]["config"]["input_mapping"] == {"who": "{{ body.number }}"}
    assert (await row(app, trig["id"])).state is None  # changed in place, and it reads the other repository afresh
    [made] = [t for i, t in listed.items() if i != trig["id"]]
    assert made["kind"] == "app" and made["enabled"] is False and made["config"]["params"]["repo"] == "web"
    assert changed(await plan(await files())) == []

    left = await files()
    left["workflows/greeter/triggers.yaml"] = yaml.safe_dump([spec])
    [kept] = [i for i in (await plan(left))["items"] if i["action"] != "none"]
    assert kept["name"] == "greeter/web-issues" and kept["skipped"] == "kept: apply with prune to delete it"
    assert (await apply(left))["applied"] == []
    await apply(left, prune=True)
    assert [t["id"] for t in (await cclient.get(f"/v1/workflows/{wf}/triggers")).json()] == [trig["id"]]
    assert fake.script == []  # nothing polled the app meanwhile
