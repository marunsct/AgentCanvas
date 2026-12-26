"""Apps (HELP-6): a published deployment as a form or a chat for the organisation's own people, the run-only `user`
role included; the gallery shows each person the apps shared with them, and each person sees only their own runs."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from test_approvers import _member
from test_project_access import act, bind, other_project, private
from test_publish import make_greeter

from agentcanvas import i18n
from agentcanvas.api.deps import current_user
from agentcanvas.db.models import Run, Thread
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import load_manifests
from agentcanvas.services.apps import form_shape, read_from_input, result_of


def events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


@pytest.fixture
def as_user(app):
    yield lambda user_id, role, **extra: act(app, user_id, role, **extra)
    app.dependency_overrides.pop(current_user, None)


async def publish(api, wf: str | None = None) -> str:
    wf = wf or await make_greeter(api)
    r = await api.post(f"/v1/workflows/{wf}/publish", json={})
    assert r.status_code == 200, r.text
    return r.json()["deployment"]["id"]


async def app_on(api, dep: str, **settings) -> dict:
    r = await api.put(f"/v1/deployments/{dep}/app", json={"enabled": True, **settings})
    assert r.status_code == 200, r.text
    return r.json()


async def run(api, app_id: str, **body):
    return await api.post(f"/v1/apps/{app_id}/runs/stream", json=body)


async def test_a_builder_makes_an_app_and_a_run_only_user_runs_it(app, api_client, as_user):
    """HELP-6 AC: switched on in the Publish drawer, the app is in a run-only user's gallery; they fill in its form and
    see the result, and the run is the deployment's, with origin app and them as its end user."""
    dep = await publish(api_client)
    off = (await api_client.get(f"/v1/deployments/{dep}/app")).json()
    assert off["enabled"] is False and off["title"] == "Greeter" and off["mode"] == "form" and off["audience"] == "org"
    assert off["outputs"] == ["who", "out"] and off["path"] == f"/apps/{dep}"
    assert [(f["name"], f["primary"]) for f in off["form"]["fields"]] == [("who", True), ("out", False)]
    assert (await api_client.get(f"/v1/deployments/{dep}/app")).json() == off  # reading makes nothing
    saved = await app_on(
        api_client, dep, title="Say hello", description="Greets anyone.", icon="sparkles", category="Fun",
        output_layout=[{"field": "out", "label": "Greeting"}], submit_label="Greet",
    )  # fmt: skip
    assert saved["enabled"] is True
    assert saved["output_layout"] == [{"field": "out", "label": "Greeting", "kind": "auto"}]

    await _member(app, "usr_u", "u@example.com", "user")
    as_user("usr_u", "user")
    assert (await api_client.get(f"/v1/deployments/{dep}/app")).status_code == 403  # the settings are the builders'
    gallery = (await api_client.get("/v1/apps")).json()
    assert gallery == [{
        "id": dep, "title": "Say hello", "description": "Greets anyone.", "icon": "sparkles", "category": "Fun",
        "mode": "form", "environment": "prod",
    }]  # fmt: skip
    info = (await api_client.get(f"/v1/apps/{dep}")).json()
    assert info["submit_label"] == "Greet" and info["form"]["fields"][0]["name"] == "who" and info["chat"] is None
    assert all(s not in json.dumps(info) for s in ("n_g", "core.set", "ver_", "wf_"))  # nothing of the workflow

    r = await run(api_client, dep, input={"who": "Ada"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream"), r.text
    evs = events(r.text)
    assert evs[0]["type"] == "RUN_STARTED" and evs[-1]["type"] == "RUN_FINISHED"
    assert {e["type"] for e in evs} <= {"RUN_STARTED", "PROGRESS", "TEXT_MESSAGE_CONTENT", "RUN_FINISHED"}
    done = evs[-1]
    assert done["status"] == "success" and done["questions"] == [] and done["waiting"] is None
    assert done["result"] == [{"field": "out", "label": "Greeting", "kind": "text", "value": "Hello Ada"}]
    assert "output" not in done  # only what the builder chose

    async with app.state.db.sessionmaker() as s:
        row = await s.get(Run, done["runId"])
        thread = await s.get(Thread, done["threadId"])
    assert row is not None and row.origin == "app" and (row.labels or {}).get("channel") == "app"
    assert thread is not None and thread.deployment_id == dep and thread.end_user == f"app:{dep}:usr_u"
    assert thread.created_by == "usr_u"

    mine = (await api_client.get(f"/v1/apps/{dep}/runs")).json()
    assert [(m["run_id"], m["status"]) for m in mine] == [(done["runId"], "success")]
    result = (await api_client.get(f"/v1/apps/{dep}/runs/{done['runId']}")).json()
    assert result["status"] == "success" and result["result"][0]["value"] == "Hello Ada"
    # nothing else is theirs: not the workflow, its runs or the Runs page
    assert (await api_client.get(f"/v1/runs/{done['runId']}")).status_code in (403, 404)
    assert (await api_client.get("/v1/threads")).status_code == 403


async def test_each_person_sees_only_their_own_runs(app, api_client, as_user):
    dep = await publish(api_client)
    await app_on(api_client, dep)
    await _member(app, "usr_a", "a@example.com", "user")
    await _member(app, "usr_b", "b@example.com", "viewer")
    as_user("usr_a", "user")
    first = events((await run(api_client, dep, input={"who": "Ada"})).text)[-1]
    as_user("usr_b", "viewer")
    assert (await api_client.get(f"/v1/apps/{dep}/runs")).json() == []
    assert (await api_client.get(f"/v1/apps/{dep}/runs/{first['runId']}")).status_code == 404
    other = await api_client.post(
        f"/v1/apps/{dep}/threads/{first['threadId']}/resume", json={"text": "hi"}
    )  # fmt: skip
    assert other.status_code == 404
    mine = events((await run(api_client, dep, input={"who": "Bo"})).text)[-1]
    assert [m["run_id"] for m in (await api_client.get(f"/v1/apps/{dep}/runs")).json()] == [mine["runId"]]


async def test_who_finds_an_app(app, api_client, as_user):
    """org: everyone; project: who sees the project (with private projects, who is bound to it); link: nobody's
    gallery, but anyone of the organisation with the address. Off, taken down or another project's for a project-
    confined token: the same 404 as a missing app."""
    team = await other_project(api_client)
    wf_team = (await api_client.post(f"/v1/projects/{team}/workflows", json={"name": "T"})).json()["id"]
    from test_publish import greeter

    r = await api_client.put(f"/v1/workflows/{wf_team}", json={"ir": greeter(wf_team, "Hi")}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    org_wide, for_team, by_link = await publish(api_client), await publish(api_client, wf_team), None
    by_link = await publish(api_client, await make_greeter(api_client, "Hey"))
    await app_on(api_client, org_wide, title="A everyone", audience="org")
    await app_on(api_client, for_team, title="B team", audience="project")
    await app_on(api_client, by_link, title="C link", audience="link")
    await _member(app, "usr_u", "u@example.com", "user")

    as_user("usr_u", "user")  # shared projects: they see every project, so the team's app too
    assert [a["title"] for a in (await api_client.get("/v1/apps")).json()] == ["A everyone", "B team"]
    assert (await api_client.get(f"/v1/apps/{by_link}")).status_code == 200  # not listed, but opens

    app.dependency_overrides.pop(current_user)
    await private(api_client)
    as_user("usr_u", "user")
    assert [a["title"] for a in (await api_client.get("/v1/apps")).json()] == ["A everyone"]
    assert (await api_client.get(f"/v1/apps/{for_team}")).status_code == 404
    # an app for everyone works whatever project it is in (no project check on the app's runs either)
    assert events((await run(api_client, org_wide, input={"who": "Ada"})).text)[-1]["status"] == "success"
    app.dependency_overrides.pop(current_user)
    await bind(api_client, team, "user", email="u@example.com")
    as_user("usr_u", "user")
    assert [a["title"] for a in (await api_client.get("/v1/apps")).json()] == ["A everyone", "B team"]
    # a token confined to the team's project uses that project's apps only
    as_user("usr_u", "user", token_projects=frozenset({team}))
    assert [a["title"] for a in (await api_client.get("/v1/apps")).json()] == ["B team"]
    assert (await api_client.get(f"/v1/apps/{org_wide}")).status_code == 404

    app.dependency_overrides.pop(current_user)
    await api_client.put(f"/v1/deployments/{org_wide}/app", json={"enabled": False})
    assert (await api_client.delete(f"/v1/deployments/{by_link}")).status_code == 204
    for gone in (org_wide, by_link, "dep_missing"):
        assert (await api_client.get(f"/v1/apps/{gone}")).status_code == 404, gone
    # taken down: publishing again does not bring the app back on its own
    assert (await api_client.get(f"/v1/deployments/{by_link}/app")).json()["enabled"] is False


async def test_a_form_takes_only_its_input_fields(app, api_client):
    dep = await publish(api_client)
    await app_on(api_client, dep)
    bad = await run(api_client, dep, input={"who": "Ada", "secret_flag": True})
    assert bad.status_code == 422 and "secret_flag" in bad.text
    big = await run(api_client, dep, input={"who": "x" * 300_000})
    assert big.status_code == 422 and "KB" in big.text
    assert (await run(api_client, dep, input={"who": "A"}, thread_id="th_x")).status_code == 422


async def test_app_runs_keep_the_deployment_limits_and_holds(app, api_client):
    """Runs go through Runner.start like any deployment run: a hold refuses them, and each person's end-user limit
    of the deployment counts their own runs."""
    dep = await publish(api_client)
    await app_on(api_client, dep)
    r = await api_client.put(f"/v1/deployments/{dep}/limits", json={"runs_per_day": 1})
    assert r.status_code == 200, r.text
    assert events((await run(api_client, dep, input={"who": "Ada"})).text)[-1]["status"] == "success"
    refused = await run(api_client, dep, input={"who": "Ada"})
    assert refused.status_code == 429 and "runs a day" in refused.text
    await api_client.put(f"/v1/deployments/{dep}/limits", json={})
    hold = await api_client.post("/v1/org/runs/stop", json={"reason": "checking", "hold": True})
    assert hold.status_code == 200, hold.text
    held = await run(api_client, dep, input={"who": "Ada"})
    assert held.status_code == 409 and held.json()["type"].endswith("/runs-held")


async def asking_greeter(api_client) -> str:
    """A greeter that first asks what to call the person (an 'Ask a person' step)."""
    wf = await make_greeter(api_client)
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    ir = cur["ir"]
    ir["state"]["channels"].append({"name": "nick", "type": {"type": "string"}, "io": "out"})
    ir["nodes"].append({"id": "n_ask", "type": "core.human_input", "name": "ask",
                        "config": {"prompt": "What should I call you?", "output": "nick"}})  # fmt: skip
    first = ""
    for e in ir["edges"]:
        if e["kind"] == "flow" and e["source"]["node"] == "START":
            first, e["target"]["node"] = e["target"]["node"], "n_ask"
    ir["edges"].append({"id": "e_ask", "kind": "flow", "source": {"node": "n_ask"}, "target": {"node": first}})
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    assert r.status_code == 200, r.text
    return wf


async def test_a_person_answers_their_runs_question(app, api_client, as_user):
    dep = await publish(api_client, await asking_greeter(api_client))
    await app_on(api_client, dep, output_layout=[{"field": "nick"}, {"field": "out", "kind": "markdown"}])
    await _member(app, "usr_u", "u@example.com", "user")
    as_user("usr_u", "user")
    paused = events((await run(api_client, dep, input={"who": "Ada"})).text)[-1]
    assert paused["status"] == "interrupted" and paused["result"] == []
    assert [q["question"] for q in paused["questions"]] == ["What should I call you?"]
    waiting = (await api_client.get(f"/v1/apps/{dep}/runs/{paused['runId']}")).json()
    assert waiting["status"] == "interrupted" and waiting["questions"][0]["id"] == paused["questions"][0]["id"]
    resume = f"/v1/apps/{dep}/threads/{paused['threadId']}/resume"
    after = events((await api_client.post(resume, json={"text": "Ace"})).text)[-1]
    assert after["status"] == "success"
    assert [(i["field"], i["kind"], i["value"]) for i in after["result"]] == [
        ("nick", "text", "Ace"), ("out", "markdown", "Hello Ada"),
    ]  # fmt: skip
    assert (await api_client.post(resume, json={"text": "Ace"})).status_code == 422  # nothing waits any more


async def test_settings_are_checked_against_the_published_version(api_client):
    dep = await publish(api_client)
    bad = await api_client.put(f"/v1/deployments/{dep}/app", json={"output_layout": [{"field": "nope"}]})
    assert bad.status_code == 422 and "nope" in bad.text
    twice = await api_client.put(f"/v1/deployments/{dep}/app", json={"output_layout": [{"field": "out"}] * 2})
    assert twice.status_code == 422
    assert (await api_client.put(f"/v1/deployments/{dep}/app", json={"icon": "skull"})).status_code == 422
    assert (await api_client.put(f"/v1/deployments/{dep}/app", json={"audience": "public"})).status_code == 422
    chat = await api_client.put(f"/v1/deployments/{dep}/app", json={"mode": "chat", "enabled": True})
    assert chat.status_code == 200 and chat.json()["can_chat"] is True
    evs = events((await run(api_client, dep, message="Ada")).text)
    assert evs[-1]["status"] == "success" and evs[-1]["answer"]
    thread = evs[0]["threadId"]
    again = events((await run(api_client, dep, message="Bo", thread_id=thread)).text)
    assert again[0]["threadId"] == thread and again[-1]["status"] == "success"
    assert (await run(api_client, dep, message=" ")).status_code == 422


async def test_audited_as_security_and_routine(app, api_client):
    dep = await publish(api_client)
    await app_on(api_client, dep, audience="link")
    await run(api_client, dep, input={"who": "Ada"})
    rows = (await api_client.get("/v1/org/audit")).json()
    put = next(e for e in rows if e["action"] == "put_app")
    assert put["detail"]["audience"] == "link" and put["detail"]["enabled"] is True
    assert any(e["action"] == "app_run_stream" for e in rows)


def test_the_form_and_the_result():
    wf = Workflow.model_validate({
        "id": "wf_x", "name": "X",
        "state": {"channels": [
            {"name": "topic"}, {"name": "tone", "io": "in"}, {"name": "notes"}, {"name": "rows", "io": "out"},
            {"name": "doc", "io": "in", "type": {"type": "object", "format": "file"}},
            {"name": "report", "io": "out"}, {"name": "hidden", "io": "private"},
        ]},
        "nodes": [{"id": "n_s", "type": "core.set", "name": "s",
                   "config": {"values": {"report": "# {{ state.topic }}", "rows": "[]"}}}],
        "edges": [],
        "metadata": {"sample_input": {"notes": "n", "hidden": "x", "huge": "y"}},
    })  # fmt: skip
    assert read_from_input(wf) == {"topic"}
    shape = form_shape(wf)
    assert [(f.name, f.primary) for f in shape.fields] == [("topic", True), ("tone", True), ("notes", True)]
    assert shape.sample == {"notes": "n"} and shape.attachments is not None and shape.attachments.field == "doc"
    items = result_of(wf, [], {"report": "# Hi\n- a", "rows": [{"a": 1}], "topic": "t", "hidden": "s"})
    assert {i.field: i.kind for i in items} == {"topic": "text", "rows": "table", "report": "markdown"}
    assert "hidden" not in {i.field for i in items}
    chosen = result_of(wf, [{"field": "report", "kind": "text"}, {"field": "gone"}], {"report": "# Hi"})
    assert [(i.field, i.kind) for i in chosen] == [("report", "text")]


async def test_a_share_link_of_a_form_app_shows_the_form(app, api_client):
    """The deployment's app settings shape its public share link too: a form app's link is a form page whose result
    is the output fields the app shows (HELP-6), each submission its own run."""
    dep = await publish(api_client)
    await app_on(api_client, dep, output_layout=[{"field": "out", "label": "Greeting"}], submit_label="Greet")
    token = (await api_client.put(f"/v1/deployments/{dep}/share", json={"enabled": True})).json()["token"]
    info = (await api_client.get(f"/v1/share/{token}")).json()
    assert info["mode"] == "form" and info["submit_label"] == "Greet"
    assert [f["name"] for f in info["form"]["fields"]] == ["who", "out"]
    visitor = "visitor-ada-0123456789"
    r = await api_client.post(f"/v1/share/{token}/runs/stream", json={"visitor": visitor, "input": {"who": "Ada"}})
    done = events(r.text)[-1]
    assert done["status"] == "success" and "output" not in done
    assert done["result"] == [{"field": "out", "label": "Greeting", "kind": "text", "value": "Hello Ada"}]
    bad = await api_client.post(f"/v1/share/{token}/runs/stream", json={"visitor": visitor, "input": {"x": 1}})
    assert bad.status_code == 422
    saved = (await api_client.get(f"/v1/share/{token}/conversation", headers={"x-visitor": visitor})).json()
    assert saved["messages"][0] == {**saved["messages"][0], "role": "user", "text": "who: Ada"}
    # a chat app (or none) keeps the chat page
    await api_client.put(f"/v1/deployments/{dep}/app", json={"mode": "chat"})
    assert (await api_client.get(f"/v1/share/{token}")).json()["mode"] == "chat"


def test_the_apps_prefix_holds_only_running_apps(app):
    """Everything under /v1/apps needs only `apps.use`, which the run-only `user` role has (SEC-4): only running an
    app and reading one's own runs of it may live there. A new route under it must be one of those."""
    from agentcanvas.security import permissions

    found = {
        (method.upper(), path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if path == "/v1/apps" or path.startswith("/v1/apps/")
    }
    assert found == {
        ("GET", "/v1/apps"),
        ("GET", "/v1/apps/{app_id}"),
        ("POST", "/v1/apps/{app_id}/runs/stream"),
        ("GET", "/v1/apps/{app_id}/runs"),
        ("GET", "/v1/apps/{app_id}/runs/{app_run_id}"),
        ("GET", "/v1/apps/{app_id}/runs/{app_run_id}/files/{file_id}"),
        ("POST", "/v1/apps/{app_id}/threads/{app_thread_id}/resume"),
        ("POST", "/v1/apps/{app_id}/files"),
        # bulk runs from a CSV file, each row one of the caller's own runs (HELP-7)
        ("POST", "/v1/apps/{app_id}/batches/preview"),
        ("POST", "/v1/apps/{app_id}/batches"),
        ("GET", "/v1/apps/{app_id}/batches"),
        ("GET", "/v1/apps/{app_id}/batches/{app_batch_id}"),
        ("GET", "/v1/apps/{app_id}/batches/{app_batch_id}/rows"),
        ("POST", "/v1/apps/{app_id}/batches/{app_batch_id}/cancel"),
        ("POST", "/v1/apps/{app_id}/batches/{app_batch_id}/retry"),
        ("GET", "/v1/apps/{app_id}/batches/{app_batch_id}/results"),
        # links to the summary of one of the caller's own runs, for the organisation only (HELP-7)
        ("POST", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links"),
        ("GET", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links"),
        ("DELETE", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links/{link_id}"),
    }
    assert {permissions.required(m, p) for m, p in found} == {"apps.use"}
    # the builders' settings are elsewhere, behind the deployment permissions
    assert permissions.required("PUT", "/v1/deployments/{dep_id}/app") == "deployment.manage"
    assert permissions.required("GET", "/v1/deployments/{dep_id}/app") == "workspace.read"


async def test_files_go_in_and_the_result_files_come_out(app, api_client, as_user):
    """A person attaches a file (only their own runs of the app may use it) and downloads the files the result of
    their run shows; no other file."""
    from test_publish import greeter

    wf = (await api_client.post("/v1/projects/prj_default/workflows", json={"name": "Files"})).json()["id"]
    ir = greeter(wf, "Hello")
    ir["state"]["channels"].append({"name": "doc", "type": {"type": "object", "format": "file"}})
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    dep = await publish(api_client, wf)
    await app_on(api_client, dep)
    other = await api_client.post(
        "/v1/projects/prj_default/uploads", files={"file": ("x.txt", b"theirs", "text/plain")}
    )
    assert other.status_code == 201, other.text
    await _member(app, "usr_u", "u@example.com", "user")
    await _member(app, "usr_v", "v@example.com", "user")
    as_user("usr_u", "user")
    info = (await api_client.get(f"/v1/apps/{dep}")).json()
    assert info["form"]["attachments"]["field"] == "doc" and "doc" not in [f["name"] for f in info["form"]["fields"]]
    up = await api_client.post(f"/v1/apps/{dep}/files", files={"file": ("note.txt", b"hello there", "text/plain")})
    assert up.status_code == 201, up.text
    fid = up.json()["id"]
    as_user("usr_v", "user")  # someone else's upload is not theirs to use
    assert (await run(api_client, dep, input={"who": "V"}, files=[fid])).status_code in (404, 422)
    as_user("usr_u", "user")
    done = events((await run(api_client, dep, input={"who": "Ada"}, files=[fid])).text)[-1]
    assert done["status"] == "success", done
    [doc] = [i for i in done["result"] if i["field"] == "doc"]
    assert doc["kind"] == "file" and doc["value"]["id"] == fid
    got = await api_client.get(f"/v1/apps/{dep}/runs/{done['runId']}/files/{fid}")
    assert got.status_code == 200 and got.content == b"hello there"
    assert "attachment" in got.headers["content-disposition"]
    missing = await api_client.get(f"/v1/apps/{dep}/runs/{done['runId']}/files/{other.json()['id']}")
    assert missing.status_code == 404
    as_user("usr_v", "user")
    assert (await api_client.get(f"/v1/apps/{dep}/runs/{done['runId']}/files/{fid}")).status_code == 404


async def test_a_form_share_link_answers_a_question_and_shows_the_result(app, api_client):
    dep = await publish(api_client, await asking_greeter(api_client))
    await app_on(api_client, dep, output_layout=[{"field": "nick", "label": "Nickname"}])
    token = (await api_client.put(f"/v1/deployments/{dep}/share", json={"enabled": True})).json()["token"]
    visitor = "visitor-ada-0123456789"
    r = await api_client.post(f"/v1/share/{token}/runs/stream", json={"visitor": visitor, "input": {"who": "Ada"}})
    paused = events(r.text)
    assert paused[-1]["status"] == "interrupted" and paused[-1]["result"] == []
    resume = f"/v1/share/{token}/threads/{paused[0]['threadId']}/resume"
    after = events((await api_client.post(resume, json={"visitor": visitor, "text": "Ace"})).text)[-1]
    assert after["status"] == "success"
    assert after["result"] == [{"field": "nick", "label": "Nickname", "kind": "text", "value": "Ace"}]


def test_a_flag_a_block_writes_is_not_asked_of_people():
    """The approvals app showed its own "suspicious" flag, written by the injection check, as a tick box."""
    wf = Workflow.model_validate({
        "id": "wf_x", "name": "X",
        "state": {"channels": [{"name": "request", "io": "in"}, {"name": "suspicious", "type": {"type": "boolean"}}]},
        "nodes": [
            {"id": "n_g", "type": "guard.injection", "name": "g",
             "config": {"input": "request", "on_fail": "flag", "flag_output": "suspicious"}},
            {"id": "n_r", "type": "core.router", "name": "r",
             "config": {"cases": [{"when": "state.suspicious == true", "route": "held"}], "default": "ok"}},
        ],
        "edges": [],
    })  # fmt: skip
    assert read_from_input(wf) == set()
    assert [f.name for f in form_shape(wf).fields if f.primary] == ["request"]


def test_the_form_knows_every_setting_that_names_a_field_a_block_writes():
    for m in load_manifests():
        named = [f for f in m.channel_fields if f != "input"]  # `input`: read and written back, so still an input
        assert all(f.endswith("output") for f in named), m.type
        assert set(m.list_write_fields) <= {"writes", "outputs"} and set(m.channel_map_fields) <= {"values"}, m.type


async def test_an_apps_refusals_speak_the_readers_language(app, api_client):
    """The app page stood in German around English refusals (P6)."""
    dep = await publish(api_client, await asking_greeter(api_client))
    await app_on(api_client, dep)

    async def both(path: str, **body) -> tuple[str, str]:
        asked = [await api_client.post(f"/v1/apps/{path}", json=body, headers=h) for h in ({}, {i18n.READER: "de"})]
        assert asked[0].status_code == asked[1].status_code >= 400, asked[0].text
        return asked[0].json()["detail"], asked[1].json()["detail"]

    stream = f"{dep}/runs/stream"
    assert await both(stream, input={"who": "A"}, files=["fil_1"]) == (
        "this app does not take files", "diese App nimmt keine Dateien an")  # fmt: skip
    en, de = await both(stream, input={"nope": 1})
    assert en == "this app has no input field 'nope'" and de == "diese App hat kein Eingabefeld 'nope'"
    en, de = await both(stream, input={"who": "A"}, thread_id="th_x")
    assert en.startswith("a form app starts afresh") and de.startswith("eine Formular-App beginnt jedes Mal neu")
    assert await both("dep_gone/runs/stream", input={}) == ("app 'dep_gone' not found", "App „dep_gone“ nicht gefunden")
    await app_on(api_client, dep, mode="chat")
    assert (await both(stream, message=" "))[1] == "schreiben Sie eine Nachricht oder hängen Sie eine Datei an"


SPOKEN = ("api/v1/apps.py", "api/v1/batches.py", "services/apps.py", "services/batch_runs.py", "services/workbooks.py",
          "services/enduser_limits.py")  # fmt: skip


@pytest.mark.parametrize("path", SPOKEN)
def test_no_refusal_of_the_app_pages_is_english_only(path):
    """Whoever adds a refusal here writes it in the catalogue (`i18n.said`), not as text: business people read it."""
    tree = ast.parse((Path(i18n.__file__).parents[1] / path).read_text(encoding="utf-8"))
    refusals = ("InvalidInput", "NotFound", "Conflict", "Forbidden", "TooManyRequests")
    plain = [
        n.lineno for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in refusals and n.args
        and isinstance(n.args[0], ast.Constant | ast.JoinedStr)
    ]  # fmt: skip
    assert plain == [], f"{path}: English only"
