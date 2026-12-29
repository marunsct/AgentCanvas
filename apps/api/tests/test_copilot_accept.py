"""Accepting a Copilot proposal in one step (product review 2026-12-23, C4 and C6): the ticked changes, tests, notes
and workspace files are saved together, or nothing is. The editor used to save the changes first and record the
decision after; a refused file write then left the canvas changed and the proposal stuck open."""

from __future__ import annotations

from test_copilot import FIX, GREETER, SETTINGS, ask, call, new_workflow, of, script


async def propose(app, api_client, *, files: bool = True, extra: list | None = None) -> tuple[str, dict, str]:
    """A new workflow and a pending proposal: the greeter (6 changes), one test, a note and (optionally) a file."""
    await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    wf_id = (await new_workflow(api_client))["id"]
    path = f"scripts/greet_{wf_id.lower()}.py"
    test = {"name": "greets Ada", "input": {"who": "Ada"}, "expect": {"status": "success"}}
    replies = [
        call("propose_changes", summary="Add a greeter", commands=[*GREETER, *FIX, *(extra or [])]),
        call("propose_tests", tests=[test]),
        call("save_note", note="Greetings are casual."),
    ]
    if files:
        replies.append(call("propose_file", path=path, content="X = 1\n", summary="a helper"))
    script(app, *replies, "Done.")
    proposal = of(await ask(api_client, wf_id, "make a greeter"), "proposal")[0]["proposal"]
    assert len(proposal["commands"]) == 6 + len(extra or [])
    return wf_id, proposal, path


async def state(api_client, wf_id: str) -> tuple[int, str, int]:
    """The draft's version, the open proposal's status, and how many test cases the workflow has."""
    version = (await api_client.get(f"/v1/workflows/{wf_id}")).json()["version"]
    status = (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()["proposals"][-1]["status"]
    tests = (await api_client.get(f"/v1/workflows/{wf_id}/test-cases")).json()
    return version, status, len(tests)


async def test_accept_saves_the_changes_tests_notes_and_files_in_one_step(app, api_client):
    wf_id, proposal, path = await propose(app, api_client)
    ws = app.state.projects.workspace("prj_default")
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}/accept"
    r = await api_client.post(url, json={}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    out = r.json()["workflow"]
    assert out["version"] == 2 and r.headers["ETag"] == '"2"'
    assert [n["id"] for n in out["ir"]["nodes"]] == ["n_greet"] and out["inverse"]  # one undo step for the editor
    assert not [d for d in out["diagnostics"] if d["severity"] == "error"]
    assert await state(api_client, wf_id) == (2, "accepted", 1)
    assert (ws.root / path).read_text() == "X = 1\n"
    notes = (await api_client.get(SETTINGS)).json()["notes"]
    assert "Greetings are casual." in notes
    # the next version credits the Copilot, as with the older two-step accept
    v1 = (await api_client.post(f"/v1/workflows/{wf_id}/versions", json={"message": "greeter"})).json()
    assert v1["copilot_changes"][0]["summary"].startswith("Add a greeter")


async def test_a_file_that_changed_since_leaves_the_workflow_and_the_proposal_as_they_were(app, api_client):
    wf_id, proposal, path = await propose(app, api_client)
    ws = app.state.projects.workspace("prj_default")
    ws.write(path, "X = 0  # my own\n", "a person's own file")  # the Copilot proposed a new file there
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}/accept"
    r = await api_client.post(url, json={}, headers={"If-Match": "1"})
    assert r.status_code == 409 and path in r.json()["detail"]
    assert await state(api_client, wf_id) == (1, "pending", 0)  # nothing half done: the canvas is unchanged
    assert (ws.root / path).read_text() == "X = 0  # my own\n"
    # unticking the file accepts the rest
    r = await api_client.post(url, json={"files": []}, headers={"If-Match": "1"})
    assert r.status_code == 200 and await state(api_client, wf_id) == (2, "accepted", 1)


async def test_a_draft_that_cannot_be_saved_puts_the_written_files_back(app, api_client, monkeypatch):
    """AIQ-12: the files are written before the draft is saved; a save that failed then (another writer won the
    version, a database error) left them in the workspace while the canvas and the proposal stayed as they were."""
    from agentcanvas.db.repositories import WorkflowRepo
    from agentcanvas.errors import Conflict

    wf_id, proposal, path = await propose(app, api_client)
    ws = app.state.projects.workspace("prj_default")
    ws.write("scripts/keep.py", "K = 1\n", "a person's own file")

    async def lost(*a, **kw):
        raise Conflict("workflow was modified by someone else; reload and retry")

    monkeypatch.setattr(WorkflowRepo, "save_ir", lost)
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}/accept"
    r = await api_client.post(url, json={}, headers={"If-Match": "1"})
    assert r.status_code == 409, r.text
    monkeypatch.undo()
    assert not (ws.root / path).exists()  # the new file is gone again
    assert (ws.root / "scripts/keep.py").read_text() == "K = 1\n"
    assert await state(api_client, wf_id) == (1, "pending", 0)
    r = await api_client.post(url, json={}, headers={"If-Match": "1"})  # and Accept works when tried again
    assert r.status_code == 200 and (ws.root / path).read_text() == "X = 1\n"


async def test_a_draft_changed_elsewhere_is_refused_without_saving_anything(app, api_client):
    wf_id, proposal, _ = await propose(app, api_client, files=False)
    rename = [{"op": "UpdateMeta", "name": "Renamed in another tab"}]
    r = await api_client.post(f"/v1/workflows/{wf_id}/commands", json={"commands": rename}, headers={"If-Match": "1"})
    assert r.status_code == 200
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}/accept"
    r = await api_client.post(url, json={}, headers={"If-Match": "1"})
    assert r.status_code == 409 and "reload" in r.json()["detail"]
    assert await state(api_client, wf_id) == (2, "pending", 0)
    r = await api_client.post(url, json={}, headers={"If-Match": "2"})  # on the latest draft it still fits
    assert r.status_code == 200 and r.json()["workflow"]["ir"]["name"] == "Renamed in another tab"


async def test_a_proposal_that_no_longer_fits_is_refused(app, api_client):
    wf_id, proposal, _ = await propose(app, api_client, files=False)
    clash = [{"op": "AddNode", "node": {"id": "n_greet", "type": "core.passthrough", "name": "mine"}}]
    r = await api_client.post(f"/v1/workflows/{wf_id}/commands", json={"commands": clash}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}/accept"
    r = await api_client.post(url, json={}, headers={"If-Match": "2"})
    assert r.status_code == 409 and "no longer fits" in r.json()["detail"]
    assert await state(api_client, wf_id) == (2, "pending", 0)


async def test_a_partial_accept_that_would_break_the_workflow_is_refused(app, api_client):
    """C6: leaving out the fields (SetChannels) while keeping the step that writes one used to save a broken draft."""
    wf_id, proposal, _ = await propose(app, api_client, files=False)
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}/accept"
    r = await api_client.post(url, json={"commands": [1, 2, 3, 4, 5]}, headers={"If-Match": "1"})
    assert r.status_code == 422, r.text
    assert "new problem" in r.json()["detail"] and "Tick the changes" in r.json()["detail"]
    assert await state(api_client, wf_id) == (1, "pending", 0)
    # every change ticked (the test left out): accepted
    r = await api_client.post(url, json={"commands": [0, 1, 2, 3, 4, 5], "tests": []}, headers={"If-Match": "1"})
    assert r.status_code == 200 and await state(api_client, wf_id) == (2, "accepted", 0)


async def test_leaving_out_a_change_nothing_needs_is_accepted(app, api_client):
    extra = [{"op": "UpdateMeta", "description": "Greets people"}]
    wf_id, proposal, _ = await propose(app, api_client, files=False, extra=extra)
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}/accept"
    r = await api_client.post(url, json={"commands": [0, 1, 2, 3, 4, 5]}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["workflow"]["ir"].get("description") in (None, "")
    listed = (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()["proposals"][-1]
    assert listed["status"] == "accepted" and listed["accepted_commands"] == [0, 1, 2, 3, 4, 5]


async def test_accepting_needs_the_version_and_a_builder(app, api_client):
    from test_roles import act_as

    wf_id, proposal, _ = await propose(app, api_client, files=False)
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}/accept"
    assert (await api_client.post(url, json={})).status_code == 428  # no If-Match
    act_as(app, "viewer")
    try:
        assert (await api_client.post(url, json={}, headers={"If-Match": "1"})).status_code == 403
    finally:
        app.dependency_overrides.clear()
    bad = await api_client.post(url, json={"commands": [9]}, headers={"If-Match": "1"})
    assert bad.status_code == 422 and "keep indices" in bad.json()["detail"]


async def test_a_proposal_lists_the_problems_it_leaves(app, api_client):
    """C5: the card said "it still has 2 problems" without saying which; Accept now asks first, naming them."""
    await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    wf_id = (await new_workflow(api_client))["id"]
    script(app, call("propose_changes", summary="Half a greeter", commands=GREETER), "Not finished.")
    proposal = of(await ask(api_client, wf_id, "make a greeter"), "proposal")[0]["proposal"]
    assert proposal["errors"] > 0 and len(proposal["problems"]) == min(proposal["errors"], 10)
    assert all(p["code"] and p["message"] for p in proposal["problems"])
    pending = (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()["pending"]
    assert pending["problems"] == proposal["problems"]


async def test_a_file_another_workflow_runs_is_not_changed_by_accident(app, api_client):
    """Both workflows had a scripts/parse_invoice.py: the older one then stored "Unknown" and no amount."""
    await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    path = "scripts/shared_parse.py"
    older, mine = await new_workflow(api_client), await new_workflow(api_client)
    pid = older["project_id"]
    code = "def run(state: dict) -> dict:\n    return {}\n"
    app.state.projects.workspace(pid).write(path, code, "test")
    ir = older["ir"]
    ir["nodes"] = [{"id": "n_s", "type": "core.script", "name": "parse",
                    "config": {"import_path": "scripts.shared_parse:run"}}]  # fmt: skip
    r = await api_client.put(
        f"/v1/workflows/{older['id']}", json={"ir": ir}, headers={"If-Match": str(older["version"])}
    )
    assert r.status_code == 200, r.text
    changed = code + "# more\n"
    script(app, call("propose_file", path=path, content=changed),
           call("propose_file", path=path, content=changed, shared=True), "Done.")  # fmt: skip
    events = await ask(api_client, mine["id"], "parse invoices")
    refused, taken = of(events, "tool")
    assert not refused["ok"] and older["name"] in refused["error"] and "another file name" in refused["error"]
    assert taken["ok"] and of(events, "proposal")[-1]["proposal"]["files"][0]["used_by"] == [older["name"]]
