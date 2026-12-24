"""FIX-4: an organisation's own connectors (made from an OpenAPI document) as canvas blocks. A block that names one
validates, runs, exports and is held to policies with the manifest of the organisation it belongs to, read when the
request or run starts: two organisations with a connector of the same id each get their own, and one switched off or
removed stops working at once, with the reason. The apps are fakes behind an in-process transport."""

from __future__ import annotations

import copy
import io
import json
import zipfile
from datetime import timedelta

import httpx
import pytest
from connector_kit import ALICE, cclient, settings  # noqa: F401 - fixtures
from test_app_triggers import T0
from test_catalog import MESSAGES, ch, workflow
from test_connector_openapi import PETS
from test_worker_tier import pg, server

from agentcanvas.connectors import blocks, executor, own
from agentcanvas.db.models import Membership, Organization, OrgConnector, Project, Run, Trigger
from agentcanvas.db.repositories import UserRepo
from agentcanvas.errors import WorkflowHasErrors
from agentcanvas.ir.models import Workflow
from agentcanvas.services import routing
from agentcanvas.services.app_triggers import PollScheduler
from agentcanvas.validation import validate

A = {**ALICE, "X-Org-Id": "org_default"}  # always said: switching organisation is remembered
B = {**ALICE, "X-Org-Id": "org_b"}
STEP = {"connector": "pets", "action": "create_pet", "arguments": {"name": "{{ state.who }}"}, "output": "made",
        "identity": "service"}  # fmt: skip
SHOPS = {  # another organisation's API, which chose the same id for its connector
    "openapi": "3.0.3",
    "info": {"title": "Pet shops", "version": "1"},
    "servers": [{"url": "https://api.shops.example.com"}],
    "security": [{"key": []}],
    "components": {"securitySchemes": {"key": {"type": "apiKey", "in": "header", "name": "X-Api-Key"}}},
    "paths": {
        "/shops": {"get": {"operationId": "listShops"}},
        "/pets": {"post": {"operationId": "createPet", "requestBody": {"required": True, "content": {
            "application/json": {"schema": {"type": "object", "required": ["name"], "properties": {
                "name": {"type": "string"}}}}}}}},
    },
}  # fmt: skip


KEYS = {"eu.pets.example.com": "key-a", "api.shops.example.com": "key-b"}


class Apps:
    """Both organisations' APIs, each with its own key; every request that reached them."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str, str, object]] = []

    def client(self, *_: object) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))

    def handle(self, r: httpx.Request) -> httpx.Response:
        assert r.headers.get("x-api-key") == KEYS[r.url.host], "a request signed with another organisation's key"
        body = json.loads(r.content) if r.content else None
        self.seen.append((r.method, r.url.host, r.url.path, body))
        if r.method == "GET":
            return httpx.Response(200, json=[{"id": 1, "name": "Rex", "at": "2027-01-01T00:00:00Z"}])
        return httpx.Response(201, json={"id": 2, **(body or {}), "from": r.url.host})


@pytest.fixture
def apps(monkeypatch) -> Apps:
    fake = Apps()
    monkeypatch.setattr(executor, "client_factory", fake.client)
    return fake


async def make(c, doc: dict = PETS, key: str = "key-a", headers=A) -> None:
    """The organisation's own connector 'pets', switched on and connected for its service identity."""
    r = await c.post("/v1/org/connectors/from-openapi", headers=headers, json={"id": "pets", "document": doc})
    assert r.status_code == 201, r.text
    await switch(c, True, headers)
    r = await c.put("/v1/connectors/pets/credentials", headers=headers, json={"service": True, "api_key": key})
    assert r.status_code == 200, r.text


async def switch(c, on: bool, headers=A) -> None:
    r = await c.put("/v1/org/connectors/pets", headers=headers, json={"enabled": on})
    assert r.status_code == 200, r.text


@pytest.fixture
async def org_b(app, cclient):  # noqa: F811
    """A second organisation, whose admin is Alice too, with a project."""
    async with app.state.db.sessionmaker() as s:
        alice = await UserRepo(s).by_subject("oidc:alice-sub")
        assert alice is not None
        s.add(Organization(id="org_b", name="Org B"))
        await s.flush()
        s.add_all([Membership(org_id="org_b", user_id=alice.id, role="admin"),
                   Project(id="prj_b", org_id="org_b", name="Theirs")])  # fmt: skip
        await s.commit()
    assert (await cclient.get("/v1/me", headers=B)).json()["org_id"] == "org_b"


def step_wf(step: dict | None = None) -> Workflow:
    return workflow(
        channels=[ch("who"), ch("made", "object")], nodes=[("add", "connector.action", {**STEP, **(step or {})})],
        flow=[("START", "add"), ("add", "END")],
    )  # fmt: skip


def agent_wf(app: dict | None = None) -> Workflow:
    return workflow(
        channels=[MESSAGES],
        resources=[("model", "model.chat", {"model": "openai:gpt-5-mini"}),
                   ("zoo", "connector.app", {"connector": "pets", **(app or {})})],
        nodes=[("agent", "core.agent", {})],
        flow=[("START", "agent"), ("agent", "END")],
        wiring=[("model", "agent", "model"), ("zoo", "agent", "tools")],
    )  # fmt: skip


async def saved(c, wf: Workflow, headers=A, project: str = "prj_default") -> tuple[str, dict]:
    """The workflow, as the editor saves it: its id and its problems by code."""
    r = await c.post(f"/v1/projects/{project}/workflows", json={"name": "zoo"}, headers=headers)
    assert r.status_code == 201, r.text
    wf_id = r.json()["id"]
    doc = {**wf.model_dump(mode="json"), "id": wf_id}
    r = await c.put(f"/v1/workflows/{wf_id}", json={"ir": doc}, headers={**headers, "If-Match": "1"})
    assert r.status_code == 200, r.text
    return wf_id, by_code(r.json()["diagnostics"])


def by_code(found: list[dict]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for d in found:
        out.setdefault(d["code"], []).append(d["message"])
    return out


async def problems(c, wf_id: str, headers=A) -> dict[str, list[str]]:
    return by_code((await c.post(f"/v1/workflows/{wf_id}/validate", headers=headers)).json())


async def run(c, wf_id: str, headers=A, who: str = "Bo") -> httpx.Response:
    return await c.post(f"/v1/workflows/{wf_id}/runs/stream", json={"input": {"who": who}}, headers=headers)


def events(r: httpx.Response) -> list[dict]:
    assert r.status_code == 200, r.text
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


async def values(c, r: httpx.Response, headers=A) -> dict:
    evs = events(r)
    assert evs[-1]["type"] == "RUN_FINISHED", evs[-1]
    return (await c.get(f"/v1/threads/{evs[0]['threadId']}", headers=headers)).json()["values"]


def errors(found: dict[str, list[str]]) -> dict[str, list[str]]:
    return {k: v for k, v in found.items() if k.startswith("E")}


# ---------------------------------------------------------------------------------------- place, validate, run ----
async def test_an_own_connector_s_action_is_placed_validated_and_run(app, cclient, apps):  # noqa: F811
    await make(cclient)
    wf_id, found = await saved(cclient, step_wf())
    assert errors(found) == {} and "W062" not in found, found
    assert (await values(cclient, await run(cclient, wf_id)))["made"] == {
        "id": 2, "name": "Bo", "from": "eu.pets.example.com"
    }  # fmt: skip
    assert apps.seen == [("POST", "eu.pets.example.com", "/v2/pets", {"name": "Bo"})]
    # its fields are checked against its own manifest, as a built-in's
    _, bad = await saved(cclient, step_wf({"arguments": {"colour": "red"}}))
    assert sorted(bad["E062"]) == [
        "'add': Add a pet needs the field 'name'",
        "'add': Add a pet takes no field 'colour'",
    ]
    _, bad = await saved(cclient, step_wf({"action": "sell_pet"}))
    assert bad["E061"] == ["'add': Petstore has no action 'sell_pet'"]


async def test_an_agent_gets_its_actions_as_tools_and_its_writes_count_as_writes(app, cclient, apps):  # noqa: F811
    await make(cclient)
    wf_id, found = await saved(cclient, agent_wf({"approval": "none", "identity": "service"}))
    assert errors(found) == {} and len(found["W060"]) == 2, found  # create_pet and delete_pet, unapproved
    radius = (await cclient.get(f"/v1/workflows/{wf_id}/blast-radius", headers=A)).json()
    writes = {c["source"] for n in radius["nodes"] for c in n["capabilities"] if c["effect"] == "external_write"}
    assert writes == {"zoo_create_pet", "zoo_delete_pet"}
    # a policy that wants a person before outside writes sees them at run start too
    policy = {"name": "Ask first", "scope": "node", "description": "ask a person", "require": "size(node.ungated) == 0"}
    r = await cclient.post("/v1/org/policies", json=policy, headers=A)
    assert r.status_code == 201, r.text
    refused = await cclient.post(f"/v1/workflows/{wf_id}/runs/stream", json={"input": {}}, headers=A)
    assert refused.status_code == 422 and refused.json()["policies"] == ["Ask first"], refused.text
    # the gate keeps what it found for this manifest only: once the connector just reads, nothing is ungated
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=A,
                           json={"id": "pets", "document": PETS, "replace": True,
                                 "operations": ["listPets"]})  # fmt: skip
    assert r.status_code == 201, r.text
    await switch(cclient, True)
    r = await cclient.post(f"/v1/workflows/{wf_id}/runs/stream", json={"input": {}}, headers=A)
    assert r.status_code == 200, r.text


async def test_test_runs_preview_an_own_connector_s_write(app, cclient, apps):  # noqa: F811
    await make(cclient)
    wf_id, _ = await saved(cclient, step_wf())
    r = await cclient.post(
        f"/v1/workflows/{wf_id}/runs/stream", json={"input": {"who": "Bo"}, "dry_run": True, "mode": "debug"}, headers=A
    )
    made = (await values(cclient, r))["made"]
    assert made["status"] == "preview" and "Petstore" in made["summary"], made
    assert apps.seen == []


async def test_the_approved_connectors_list_offers_the_organisation_s_own(app, cclient, apps, org_b):  # noqa: F811
    await make(cclient)
    ours = (await cclient.get("/v1/org/run-policy", headers=A)).json()["gallery"]
    assert "pets" in ours and "github" in ours
    assert "pets" not in (await cclient.get("/v1/org/run-policy", headers=B)).json()["gallery"]


async def test_choosing_the_cheapest_model_reads_what_an_own_connector_may_do(app, cclient, apps):  # noqa: F811
    """A policy that keeps one model away from outside writes counts the own connector's writes when a model is
    chosen, as it does at the start check."""
    await make(cclient)
    wf_id, _ = await saved(cclient, agent_wf({"approval": "none", "identity": "service"}))
    policy = {"name": "No small writes", "scope": "node", "description": "not this model",
              "require": "size(node.ungated) == 0 || !('anthropic:claude-haiku-5-5' in node.models)"}  # fmt: skip
    r = await cclient.post("/v1/org/policies", json=policy, headers=A)
    assert r.status_code == 201, r.text
    wf = agent_wf({"approval": "none", "identity": "service"}).model_copy(update={"id": wf_id})
    small = "anthropic:claude-haiku-5-5"
    wf.resources[0].config["cheapest_of"] = [small]
    wf.resources[0].config["model"] = "anthropic:claude-opus-5-5"
    app.state.projects.secrets.setdefault("prj_default", {})["ANTHROPIC_API_KEY"] = "not-used"
    async with app.state.db.sessionmaker() as s:
        _, [note] = await routing.route_run(app, s, wf, "prj_default")
    [seen] = [c for c in note["considered"] if c["model"] == small]
    assert not seen["usable"] and "organisation policy" in seen["reason"], note


@pg
async def test_a_worker_runs_the_block_with_the_run_s_own_organisation_s_manifest(
    app, cclient, apps, org_b, settings  # noqa: F811
):  # fmt: skip
    """An api server checks the run and leaves it; the worker that takes it has never seen the connector."""
    await make(cclient)
    await make(cclient, SHOPS, "key-b", B)
    ours, _ = await saved(cclient, step_wf())
    theirs, _ = await saved(cclient, step_wf(), B, "prj_b")
    async with server(settings, role="api") as (api, c), server(settings, role="worker") as (worker, _):
        api.state.authenticator = app.state.authenticator
        for wf_id, headers in ((ours, A), (theirs, B)):
            body = {"input": {"who": "Bo"}, "stream": False}
            r = await c.post(f"/v1/workflows/{wf_id}/runs/stream", json=body, headers=headers)
            assert r.status_code == 202, r.text
            run_id = r.json()["run_id"]
            assert await worker.state.dispatch.tick() == [run_id]
            assert (await worker.state.runner.wait(run_id)).status == "success"
        assert [host for _, host, _, _ in apps.seen] == ["eu.pets.example.com", "api.shops.example.com"]
        # switched off between the start and the worker taking it: the run ends with the reason, nothing is sent
        r = await c.post(f"/v1/workflows/{ours}/runs/stream", json=body, headers=A)
        await switch(cclient, False)
        await worker.state.dispatch.tick()
        run_id = r.json()["run_id"]
        async with app.state.db.sessionmaker() as s:
            row = await s.get(Run, run_id)
        assert row is not None and row.error
        assert "is switched off" in json.dumps(row.error), row.error
        assert len(apps.seen) == 2


# ------------------------------------------------------------------------------------------- tenant isolation ----
async def test_two_organisations_with_the_same_connector_id_get_their_own(app, cclient, apps, org_b):  # noqa: F811
    await make(cclient)
    await make(cclient, SHOPS, "key-b", B)
    ours, _ = await saved(cclient, step_wf())
    theirs, found = await saved(cclient, step_wf(), B, "prj_b")
    assert errors(found) == {}, found
    for _ in range(2):  # in turn on one server: what the first run left behind (graphs, manifests) serves only it
        a = (await values(cclient, await run(cclient, ours)))["made"]
        b = (await values(cclient, await run(cclient, theirs, B), B))["made"]
        assert (a["from"], b["from"]) == ("eu.pets.example.com", "api.shops.example.com")
    # an action only the other organisation's connector has is unknown here
    lists = {"action": "list_shops", "arguments": {}}
    assert "E061" in (await saved(cclient, step_wf(lists)))[1]
    assert errors((await saved(cclient, step_wf(lists), B, "prj_b"))[1]) == {}


async def test_another_organisation_s_connector_does_not_resolve(app, cclient, apps, org_b):  # noqa: F811
    await make(cclient)
    theirs, found = await saved(cclient, step_wf(), B, "prj_b")
    assert found["E060"] == ["'add': this server has no business app 'pets', and your organisation has no connector "
                             "of its own by that id"]  # fmt: skip
    assert (await run(cclient, theirs, B)).status_code == 422
    doc = step_wf().model_copy(update={"id": theirs})
    with pytest.raises(WorkflowHasErrors, match="no connector of its own"):  # whatever starts it (a schedule, say)
        await app.state.runner.start(doc, input={"who": "Bo"})
    assert apps.seen == []


async def test_nothing_resolves_outside_the_organisation_s_own_scope(app, cclient, apps, org_b):  # noqa: F811
    await make(cclient)
    await make(cclient, SHOPS, "key-b", B)
    wf = step_wf()
    assert blocks.manifest_of("pets") is None and "E060" in by_code([d.model_dump() for d in validate(wf)])
    async with app.state.db.sessionmaker() as s:
        a, b = await own.load(s, "org_default", wf), await own.load(s, "org_b", wf)
    with own.using(a):
        first, key = blocks.manifest_of("pets"), own.stamp(wf)
        with own.using(b):
            second = blocks.manifest_of("pets")
            assert own.stamp(wf) != key  # what is kept of a workflow is kept per organisation and manifest
        assert blocks.manifest_of("pets") is first
    assert (first and first.title, second and second.title) == ("Petstore", "Pet shops")
    assert blocks.manifest_of("pets") is None
    # the same manifest text in two organisations is still two entries
    async with app.state.db.sessionmaker() as s:
        row = await s.get(OrgConnector, ("org_b", "pets"))
        mine = await s.get(OrgConnector, ("org_default", "pets"))
        assert row is not None and mine is not None
        row.manifest = copy.deepcopy(mine.manifest)
        await s.commit()
        c = await own.load(s, "org_b", wf)
    assert c.manifests["pets"] is not a.manifests["pets"]


# --------------------------------------------------------------------------------------- switched off, removed ----
async def test_switching_off_replacing_and_removing_count_without_a_restart(app, cclient, apps):  # noqa: F811
    await make(cclient)
    wf_id, _ = await saved(cclient, step_wf())
    pub = await cclient.post(f"/v1/workflows/{wf_id}/publish", json={}, headers=A)
    assert pub.status_code in (200, 201), pub.text
    call = f"/v1/deployments/{pub.json()['deployment']['id']}/runs/wait"
    key = {"Authorization": f"Bearer {pub.json()['api_key']}"}

    async def live() -> httpx.Response:
        return await cclient.post(call, json={"input": {"who": "Bo"}}, headers=key)

    assert (await live()).status_code == 200 and len(apps.seen) == 1
    # another server's admin switches it off: only the database says so
    async with app.state.db.sessionmaker() as s:
        row = await s.get(OrgConnector, ("org_default", "pets"))
        assert row is not None
        row.enabled = False
        await s.commit()
    said = "'add': your organisation's own connector 'Petstore' is switched off"
    assert (await problems(cclient, wf_id))["E060"][0].startswith(said)
    refused = await live()
    assert refused.status_code == 422 and said in refused.json()["detail"], refused.text
    assert refused.json()["errors"][0]["code"] == "E060"
    await switch(cclient, True)
    assert (await live()).status_code == 200 and len(apps.seen) == 2
    # replaced: the next run uses the new requests, not the graph built with the old ones
    moved = copy.deepcopy(PETS)
    del moved["paths"]["/pets"]["post"]
    moved["paths"]["/animals"] = {"post": PETS["paths"]["/pets"]["post"]}
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=A,
                           json={"id": "pets", "document": moved, "replace": True})  # fmt: skip
    assert r.status_code == 201, r.text
    assert (await live()).status_code == 422  # switched off again until it is reviewed
    await switch(cclient, True)
    assert (await live()).status_code == 200 and apps.seen[-1][2] == "/v2/animals"
    # removed: gone at once
    assert (await cclient.delete("/v1/org/connectors/pets", headers=A)).status_code == 204
    assert "no connector of its own by that id" in (await live()).json()["detail"]
    assert "E060" in await problems(cclient, wf_id)
    assert len(apps.seen) == 3


async def test_a_conversation_whose_agent_used_a_removed_connector_still_opens(
    app, cclient, apps, monkeypatch  # noqa: F811
):  # fmt: skip
    monkeypatch.setenv("OPENAI_API_KEY", "not-used")
    await make(cclient)
    wf = agent_wf({"identity": "service"})
    wf_id, _ = await saved(cclient, wf)
    doc = wf.model_copy(update={"id": wf_id})
    adapter, res = app.state.runner.adapter, app.state.projects.for_workflow(doc)
    async with app.state.db.sessionmaker() as s:
        mine = await own.of_workflow(s, doc)
    with own.using(mine):
        graph = await adapter.graph(doc, res)
        assert await adapter.graph(doc, res) is graph  # kept, for this manifest
    await cclient.delete("/v1/org/connectors/pets", headers=A)
    async with app.state.db.sessionmaker() as s:
        gone = await own.of_workflow(s, doc)
    with own.using(gone):
        with pytest.raises(RuntimeError, match="no connector of its own"):  # never the kept graph
            await adapter.graph(doc, res)
        assert (await adapter.get_state(doc, "th_none", res)).values == {}


async def test_a_step_switched_off_on_the_canvas_does_not_stop_the_run(app, cclient, apps):  # noqa: F811
    doc = step_wf()
    doc.nodes[0].disabled = True
    async with app.state.db.sessionmaker() as s:
        mine = await own.load(s, "org_default", doc)
    own.refuse(mine, doc)
    doc.nodes[0].disabled = False
    with pytest.raises(WorkflowHasErrors):
        own.refuse(mine, doc)


async def test_a_block_inside_a_group_of_steps_resolves_and_is_refused_by_name(app, cclient, apps):  # noqa: F811
    inner = step_wf().model_dump(mode="json")
    wf = workflow(
        channels=[ch("who"), ch("made", "object")],
        nodes=[("group", "core.subgraph", {"workflow": inner, "inputs": ["who"], "outputs": ["made"]})],
        flow=[("START", "group"), ("group", "END")],
    )
    await make(cclient)
    wf_id, found = await saved(cclient, wf)
    assert errors(found) == {}, found
    assert (await values(cclient, await run(cclient, wf_id)))["made"]["name"] == "Bo"
    await switch(cclient, False)
    with pytest.raises(WorkflowHasErrors, match=r"'group/add'.*is switched off"):
        await app.state.runner.start(wf.model_copy(update={"id": wf_id}), input={"who": "Bo"})


# ---------------------------------------------------------------------------------------------------- triggers ----
async def test_an_own_connector_s_trigger_starts_runs_until_it_is_switched_off(app, cclient, apps):  # noqa: F811
    await make(cclient)
    async with app.state.db.sessionmaker() as s:  # OpenAPI imports make no triggers: a manifest that declares one
        row = await s.get(OrgConnector, ("org_default", "pets"))
        assert row is not None and row.manifest is not None
        row.manifest = {**row.manifest, "triggers": [{
            "name": "new_pet", "title": "New pet", "description": "A pet was added.",
            "request": {"method": "GET", "path": "/pets"}, "id_path": "id",
            "cursor": {"field": "at", "param": "since"}, "sample": {"id": 1, "name": "Rex", "at": "2027-01-01"},
        }]}  # fmt: skip
        await s.commit()
    listed = (await cclient.get("/v1/connectors", headers=A)).json()["connectors"]
    assert next(c for c in listed if c["id"] == "pets")["triggers"] == [{"name": "new_pet", "title": "New pet"}]
    wf_id, _ = await saved(cclient, step_wf())
    config = {"connector": "pets", "trigger": "new_pet", "input_mapping": {"who": "{{ body.name }}"}}
    r = await cclient.post(f"/v1/workflows/{wf_id}/triggers", json={"kind": "app", "config": config}, headers=A)
    assert r.status_code == 201, r.text
    async with app.state.db.sessionmaker() as s:  # it read the app before, up to an older pet
        trig = await s.get(Trigger, r.json()["id"])
        assert trig is not None
        trig.state = {"primed": True, "cursor": "2026-01-01T00:00:00Z"}
        await s.commit()
    poller = PollScheduler(app.state.db, app.state.runner, app.state.keyring)
    [run_id] = await poller.tick(T0)
    assert (await app.state.runner.wait(run_id)).status == "success"
    assert apps.seen[-1] == ("POST", "eu.pets.example.com", "/v2/pets", {"name": "Rex"})
    await switch(cclient, False)
    assert await poller.tick(T0 + timedelta(minutes=5)) == []
    [shown] = (await cclient.get(f"/v1/workflows/{wf_id}/triggers", headers=A)).json()
    assert "not switched on" in shown["last_error"]


# ----------------------------------------------------------------------------------------------------- exports ----
async def test_an_export_carries_the_connector_s_requests_and_says_so(app, cclient, apps, org_b):  # noqa: F811
    await make(cclient)
    await make(cclient, SHOPS, "key-b", B)
    ours, _ = await saved(cclient, step_wf())
    theirs, _ = await saved(cclient, step_wf(), B, "prj_b")
    code = (await cclient.get(f"/v1/workflows/{ours}/code", headers=A)).text
    assert "https://eu.pets.example.com/v2/pets" in code and "shops.example.com" not in code
    assert "https://api.shops.example.com/pets" in (await cclient.get(f"/v1/workflows/{theirs}/code", headers=B)).text
    z = await cclient.get(f"/v1/workflows/{ours}/export.zip", headers=A)
    assert z.status_code == 200, z.text
    files = zipfile.ZipFile(io.BytesIO(z.content))
    text = {n.split("/", 1)[1]: files.read(n).decode(errors="replace") for n in files.namelist()}
    assert "Petstore is your organisation's own connector" in text["GAPS.md"]
    assert "CONNECTOR_PETS_AUTHORIZATION" in text[".env.example"]
    assert "key-a" not in "".join(text.values())  # never the key itself
    # switched off: the step cannot be sent, and GAPS.md says why
    await switch(cclient, False)
    z = await cclient.get(f"/v1/workflows/{ours}/export.zip", headers=A)
    assert z.status_code == 200, z.text
    files = zipfile.ZipFile(io.BytesIO(z.content))
    gaps = next(files.read(n).decode() for n in files.namelist() if n.endswith("/GAPS.md"))
    assert "'add' (pets.create_pet) is not exported (your organisation's own connector 'Petstore' is switched" in gaps


async def test_a_pack_names_the_own_connector_it_needs(app, cclient, apps, org_b):  # noqa: F811
    await make(cclient)
    wf_id, _ = await saved(cclient, step_wf())
    pack = await cclient.get(f"/v1/workflows/{wf_id}/pack", headers=A)
    assert pack.status_code == 200, pack.text
    info = json.loads(zipfile.ZipFile(io.BytesIO(pack.content)).read("pack.json"))
    assert info["needs"]["apps"] == ["Petstore"]
    assert any("the connector 'Petstore' (pets)" in x for x in info["left_out"])
