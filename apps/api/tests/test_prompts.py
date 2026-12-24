"""The prompt registry (AIQ-10): saved prompts with versions and labels; blocks name one, draft runs read what its
label points at, saving a version or publishing copies that text in and pins its version, and the block's own text
is the fallback. No model is called: the demo model answers with the prompt it was sent."""

from __future__ import annotations

import yaml
from test_org_scope import PROJECT_B, act_as_b, org_b  # noqa: F401 - org_b is a fixture
from test_runs_v1 import demo_triage, events, linear, make

from agentcanvas.api.deps import current_user

P = "/v1/projects/prj_default/prompts"


def asking(text: str = "Inline {{ state.who }}", ref: dict | None = None) -> dict:
    """A workflow with one AI step that writes `out`, its prompt linked to a saved prompt when `ref` says so."""
    llm = {"id": "n_llm", "type": "core.llm", "name": "ask", "config": {"prompt": text, "output": "out"}}
    if ref is not None:
        llm["prompts"] = {"prompt": ref}
    ir = linear(llm, channels=("who", "out"))
    ir["resources"] = [{"id": "r_m", "type": "model.chat", "name": "m", "config": {"model": "fake:scripted"}}]
    ir["edges"].append(
        {"id": "w", "kind": "wiring", "source": {"node": "r_m"}, "target": {"node": "n_llm", "port": "model"}}
    )
    return ir


async def run_draft(api, wf: str) -> tuple[str, list[dict]]:
    """(what the AI step wrote, the run's events)."""
    r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
    evs = events(r.text)
    assert any(e["type"] == "RUN_FINISHED" for e in evs), r.text[-2000:]
    thread = next(e["threadId"] for e in evs if e["type"] == "RUN_STARTED")
    values = (await api.get(f"/v1/threads/{thread}")).json()["values"]
    return values["out"], evs


def noted(evs: list[dict]) -> dict:
    return next(e["value"] for e in evs if e.get("name") == "ac.prompts")


async def save(api, name: str, text: str, **extra) -> dict:
    r = await api.post(P, json={"name": name, "text": text, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def test_versions_labels_diffs_and_their_limits(api_client):
    made = await save(api_client, "triage", "Sort {{ state.who }}", description="sorts tickets", labels=["production"])
    assert (made["latest"], made["labels"], made["text"]) == (1, {"production": 1}, "Sort {{ state.who }}")
    assert (await api_client.post(P, json={"name": "triage", "text": "x"})).status_code == 409
    assert (await api_client.post(P, json={"name": "Triage!", "text": "x"})).status_code == 422
    assert (await api_client.post(P, json={"name": "bad", "text": "{{ state.who "})).status_code == 422  # template

    v2 = await api_client.post(f"{P}/triage/versions", json={"text": "Sort {{ state.who }} kindly", "message": "kind"})
    assert v2.status_code == 201 and v2.json()["number"] == 2 and v2.json()["labels"] == ["latest"]
    same = await api_client.post(f"{P}/triage/versions", json={"text": "Sort {{ state.who }} kindly"})
    assert same.status_code == 409  # nothing changed
    assert (await api_client.put(f"{P}/triage/labels/latest", json={"version": 1})).status_code == 422
    assert (await api_client.put(f"{P}/triage/labels/staging", json={"version": 9})).status_code == 404
    assert (await api_client.put(f"{P}/triage/labels/staging", json={"version": 2})).json()["labels"] == {
        "production": 1, "staging": 2,
    }  # fmt: skip

    page = (await api_client.get(f"{P}/triage/versions", params={"limit": 1})).json()
    assert [v["number"] for v in page["items"]] == [2] and page["next_cursor"] == "2"
    older = (await api_client.get(f"{P}/triage/versions", params={"limit": 1, "cursor": "2"})).json()
    assert [(v["number"], v["labels"]) for v in older["items"]] == [(1, ["production"])] and not older["next_cursor"]
    diff = (await api_client.get(f"{P}/triage/diff", params={"a": 1, "b": 2})).json()
    assert "-Sort {{ state.who }}" in diff["lines"] and "+Sort {{ state.who }} kindly" in diff["lines"]

    await save(api_client, "another", "Hello")
    listed = (await api_client.get(P)).json()
    assert [p["name"] for p in listed["items"]] == ["another", "triage"]
    assert (await api_client.delete(f"{P}/triage/labels/staging")).status_code == 204
    assert (await api_client.get(f"{P}/triage")).json()["labels"] == {"production": 1}
    assert (await api_client.patch(f"{P}/triage", json={"description": "new"})).json()["description"] == "new"
    assert (await api_client.delete(f"{P}/another")).status_code == 204
    assert (await api_client.get(f"{P}/another")).status_code == 404


async def test_a_draft_run_reads_what_the_label_points_at_now(app, api_client):
    demo_triage(app)
    await save(api_client, "greet", "Greet {{ state.who }} warmly", labels=["production"])
    follows_latest = await make(api_client, asking(ref={"name": "greet"}))
    follows_prod = await make(api_client, asking(ref={"name": "greet", "label": "production"}))

    out, evs = await run_draft(api_client, follows_latest)
    assert "Greet Ada warmly" in out and "Inline" not in out
    assert noted(evs) == {"used": [{"block": "ask", "field": "prompt", "prompt": "greet", "label": "latest",
                                    "version": 1}], "missing": []}  # fmt: skip

    await api_client.post(f"{P}/greet/versions", json={"text": "Welcome {{ state.who }}"})
    assert "Welcome Ada" in (await run_draft(api_client, follows_latest))[0]  # no edit of the workflow needed
    assert "Greet Ada warmly" in (await run_draft(api_client, follows_prod))[0]  # production still points at 1
    await api_client.put(f"{P}/greet/labels/production", json={"version": 2})
    assert "Welcome Ada" in (await run_draft(api_client, follows_prod))[0]
    # the drafts themselves are untouched: their own text is still the inline one
    ir = (await api_client.get(f"/v1/workflows/{follows_prod}")).json()["ir"]
    assert ir["nodes"][0]["config"]["prompt"] == "Inline {{ state.who }}"


async def test_a_missing_prompt_falls_back_to_the_block_s_own_text_and_blocks_publishing(app, api_client):
    demo_triage(app)
    wf = await make(api_client, asking(ref={"name": "nowhere"}))
    out, evs = await run_draft(api_client, wf)
    assert "Inline Ada" in out
    assert noted(evs)["missing"][0]["prompt"] == "nowhere" and not noted(evs)["used"]
    diags = (await api_client.post(f"/v1/workflows/{wf}/validate")).json()
    assert [d["code"] for d in diags if d["code"].endswith("133")] == ["W133"]
    r = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert r.status_code == 422 and "E134" in r.text, r.text

    await save(api_client, "nowhere", "Found {{ state.who }}")  # a label it lacks is a problem too
    other = await make(api_client, asking(ref={"name": "nowhere", "label": "production"}))
    diags = (await api_client.post(f"/v1/workflows/{other}/validate")).json()
    assert any(d["code"] == "W133" and "no label 'production'" in d["message"] for d in diags)


async def test_publishing_pins_the_text_and_later_versions_change_only_the_draft(app, api_client):
    demo_triage(app)
    await save(api_client, "greet", "Hello {{ state.who }}")
    wf = await make(api_client, asking(ref={"name": "greet"}))
    pub = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert pub.status_code == 200, pub.text
    dep, key = pub.json()["deployment"]["id"], pub.json()["api_key"]
    version = (await api_client.get(f"/v1/workflows/{wf}/versions/1.0.0")).json()["ir"]["nodes"][0]
    assert version["config"]["prompt"] == "Hello {{ state.who }}"
    assert version["prompts"] == {"prompt": {"name": "greet", "label": "latest", "version": 1}}
    draft = (await api_client.get(f"/v1/workflows/{wf}")).json()["ir"]["nodes"][0]
    assert draft == version  # the draft got the same text first: what was checked is what was pinned

    await api_client.post(f"{P}/greet/versions", json={"text": "Bye {{ state.who }}"})
    call = f"/v1/deployments/{dep}/runs/wait"
    res = await api_client.post(call, json={"input": {"who": "Bo"}}, headers={"Authorization": f"Bearer {key}"})
    assert "Hello Bo" in res.json()["output"]["out"]  # the published version keeps version 1's text
    assert "Bye Ada" in (await run_draft(api_client, wf))[0]

    usage = (await api_client.get(f"{P}/greet/usage")).json()
    assert usage["drafts"] == [{"workflow_id": wf, "workflow_name": "t", "blocks": [
        {"node_id": "n_llm", "block": "ask", "field": "prompt", "label": "latest"}]}]  # fmt: skip
    assert [(d["deployment_id"], d["semver"], d["versions"]) for d in usage["deployments"]] == [(dep, "1.0.0", [1])]
    assert (await api_client.delete(f"{P}/greet")).status_code == 409  # a draft names it

    again = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    assert again["deployment"]["semver"] == "1.1.0"  # the prompt moved: the draft did, so there is something new
    res = await api_client.post(call, json={"input": {"who": "Cy"}}, headers={"Authorization": f"Bearer {key}"})
    assert "Bye Cy" in res.json()["output"]["out"]


async def test_saving_a_version_and_sync_copy_the_text_in(app, api_client):
    await save(api_client, "greet", "Hello {{ state.who }}")
    wf = await make(api_client, asking(ref={"name": "greet"}))
    synced = (await api_client.post(f"/v1/workflows/{wf}/prompts/sync")).json()
    assert synced["changed"] == ["n_llm"]
    node = (await api_client.get(f"/v1/workflows/{wf}")).json()["ir"]["nodes"][0]
    assert node["config"]["prompt"] == "Hello {{ state.who }}" and node["prompts"]["prompt"]["version"] == 1
    assert (await api_client.post(f"/v1/workflows/{wf}/prompts/sync")).json()["changed"] == []  # up to date

    await api_client.post(f"{P}/greet/versions", json={"text": "Hi {{ state.who }}"})
    v = await api_client.post(f"/v1/workflows/{wf}/versions", json={"message": "snap"})
    assert v.status_code == 201, v.text
    snap = (await api_client.get(f"/v1/workflows/{wf}/versions/{v.json()['semver']}")).json()["ir"]["nodes"][0]
    assert snap["config"]["prompt"] == "Hi {{ state.who }}" and snap["prompts"]["prompt"]["version"] == 2


async def test_inside_a_subflow_too(app, api_client):
    demo_triage(app)
    await save(api_client, "greet", "Nested hello {{ state.who }}")
    inner = asking(ref={"name": "greet"})
    inner.update(id="inner", name="inner")
    sub = {"id": "n_sub", "type": "core.subgraph", "name": "sub", "config": {"workflow": inner}}
    wf = await make(api_client, linear(sub, channels=("who", "out")))
    synced = (await api_client.post(f"/v1/workflows/{wf}/prompts/sync")).json()
    assert synced["changed"] == ["n_sub"]
    ir = (await api_client.get(f"/v1/workflows/{wf}")).json()["ir"]
    nested = ir["nodes"][0]["config"]["workflow"]["nodes"][0]
    assert nested["config"]["prompt"] == "Nested hello {{ state.who }}"
    assert nested["prompts"]["prompt"]["version"] == 1
    usage = (await api_client.get(f"{P}/greet/usage")).json()
    assert usage["drafts"][0]["blocks"][0]["block"] == "sub/ask"


async def test_only_prompt_settings_take_a_saved_prompt(api_client):
    wf = await make(api_client, asking())
    ir = asking()
    ir["nodes"][0]["prompts"] = {"output": {"name": "greet"}}
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    headers = {"If-Match": str(cur["version"])}
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": {**ir, "id": wf}}, headers=headers)
    assert r.status_code == 200, r.text
    diags = (await api_client.post(f"/v1/workflows/{wf}/validate")).json()
    e133 = [d for d in diags if d["code"] == "E133"]
    assert e133 and "cannot fill 'output'" in e133[0]["message"] and "prompt" in e133[0]["message"]


async def test_another_organisation_sees_none_of_them(app, api_client, org_b):  # noqa: F811
    await save(api_client, "greet", "Hello")
    act_as_b(app)
    try:
        assert (await api_client.get(P)).status_code == 404
        assert (await api_client.get(f"{P}/greet")).status_code == 404
        assert (await api_client.get(f"/v1/projects/{PROJECT_B}/prompts/greet")).status_code == 404
        assert (await api_client.get(f"/v1/projects/{PROJECT_B}/prompts")).json()["items"] == []
    finally:
        app.dependency_overrides.pop(current_user, None)


# ------------------------------------------------------------------------------------- projects as code ----
async def test_prompts_round_trip_through_the_manifest(api_client):
    from test_manifest import apply, changed, export, ok, plan

    await save(api_client, "greet", "Hello {{ state.who }}", description="says hello", labels=["production"])
    await api_client.post(f"{P}/greet/versions", json={"text": "Hi {{ state.who }}", "message": "shorter"})
    await make(api_client, asking(ref={"name": "greet", "label": "production"}))
    files = await export(api_client, "/v1/projects/prj_default")
    assert "prompts/greet.yaml" in files
    doc = yaml.safe_load(files["prompts/greet.yaml"])
    assert doc == {"description": "says hello", "labels": {"production": 1}, "versions": [
        {"version": 1, "text": "Hello {{ state.who }}"},
        {"version": 2, "message": "shorter", "text": "Hi {{ state.who }}"}]}  # fmt: skip
    assert changed(await plan(api_client, files, project="/v1/projects/prj_default")) == []

    made = await ok(await api_client.post("/v1/projects/import", json={"files": files, "name": "Copy"}), 201)
    copy = f"/v1/projects/{made['project_id']}"
    again = await export(api_client, copy)
    again["agentcanvas.yaml"] = again["agentcanvas.yaml"].replace("name: Copy", "name: Default project")
    assert again == files  # every version, label and the workflow that names it

    # a new version and a moved label apply; a saved version's text never changes
    doc["versions"].append({"version": 3, "text": "Hey {{ state.who }}"})
    doc["labels"] = {"production": 3}
    newer = {**files, "prompts/greet.yaml": yaml.safe_dump(doc)}
    assert changed(await plan(api_client, newer, project=copy)) == [("prompt", "greet", "update")]
    await apply(api_client, newer, project=copy)
    got = (await api_client.get(f"{copy}/prompts/greet")).json()
    assert (got["latest"], got["labels"], got["text"]) == (3, {"production": 3}, "Hey {{ state.who }}")
    doc["versions"][0]["text"] = "Rewritten"
    rewritten = await plan(api_client, {**files, "prompts/greet.yaml": yaml.safe_dump(doc)}, project=copy)
    item = next(i for i in rewritten["items"] if i["kind"] == "prompt")
    assert "a saved version never changes" in item["skipped"]

    # without a prompts/ folder the project's prompts are left alone, prune or not
    bare = {k: v for k, v in files.items() if not k.startswith("prompts/")}
    assert not [c for c in changed(await plan(api_client, bare, prune=True, project=copy)) if c[0] == "prompt"]
    bad = {**files, "prompts/greet.yaml": "versions:\n- version: 2\n  text: x\n"}
    assert (await api_client.post(f"{copy}/manifest/plan", json={"files": bad})).status_code == 422


# ---------------------------------------------------------------------------------------------------- packs ----
async def test_a_pack_brings_the_saved_prompts_its_blocks_name(app, api_client):
    import base64

    from agentcanvas.db.models import Project

    await save(api_client, "greet", "Hello {{ state.who }}", description="hi", labels=["production"])
    wf = await make(api_client, asking(ref={"name": "greet", "label": "production"}))
    r = await api_client.get(f"/v1/workflows/{wf}/pack")
    assert r.status_code == 200, r.text
    async with app.state.db.sessionmaker() as s:
        s.add(Project(id="prj_two", org_id="org_default", name="Two"))
        await s.commit()
    archive = base64.b64encode(r.content).decode()
    preview = (await api_client.post("/v1/projects/prj_two/packs/inspect", json={"archive": archive})).json()
    assert "1 saved prompt" in preview["kit"]
    made = await api_client.post("/v1/projects/prj_two/packs/import", json={"archive": archive})
    assert made.status_code == 201, made.text
    assert made.json()["kit"]["prompts"] == ["greet"]
    got = (await api_client.get("/v1/projects/prj_two/prompts/greet")).json()
    assert (got["text"], got["labels"], got["description"]) == ("Hello {{ state.who }}", {"production": 1}, "hi")
    diags = (await api_client.post(f"/v1/workflows/{made.json()['id']}/validate")).json()
    assert not [d for d in diags if d["code"] in ("W133", "E133")]

    # into a project that has its own: kept as it is
    again = await api_client.post("/v1/projects/prj_default/packs/import", json={"archive": archive})
    assert again.status_code == 201 and again.json()["kit"]["prompts_kept"] == ["greet"]
