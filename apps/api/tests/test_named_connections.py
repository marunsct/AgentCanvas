"""FIX-12: an organisation's named service connections to one business app. Several per app, each for every project or
for named ones, and for every environment or one; a step, an app trigger and an admin's test choose one by name, the
default one when they name none; a project never uses one it may not, at publish, at a run's start or in a call. The
app is a fake that says which key signed each request."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from connector_kit import ALICE, BOB, ORG, cclient, connect, enable, provider_for, settings  # noqa: F401 - fixtures
from sqlalchemy import select
from test_catalog import MESSAGES, ch, workflow

from agentcanvas import connectors
from agentcanvas.connectors import executor, named
from agentcanvas.db.models import AuditLog, OAuthConnection, OAuthConnectionProject, Trigger
from agentcanvas.services import oauth

BASE = "/v1/org/connectors/airtable/connections"
P1 = "prj_default"


class Airtable:
    """Airtable: every request it got, by the key that signed it."""

    def __init__(self) -> None:
        self.keys: list[str] = []

    def client(self, *_: object) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))

    def handle(self, r: httpx.Request) -> httpx.Response:
        self.keys.append(r.headers["authorization"].removeprefix("Bearer "))
        if r.method == "GET":
            return httpx.Response(200, json={"id": "usr1", "records": [], "bases": [], "scopes": []})
        return httpx.Response(200, json={"id": "rec1", "fields": json.loads(r.content).get("fields", {})})


@pytest.fixture
async def at(cclient, monkeypatch) -> Airtable:  # noqa: F811
    fake = Airtable()
    monkeypatch.setattr(executor, "client_factory", fake.client)
    await enable(cclient, "airtable")
    cclient.headers.update(ALICE)
    return fake


async def add(c, key: str, **about) -> dict:
    """Connect a service connection with this key; the row as Settings lists it."""
    r = await c.put("/v1/connectors/airtable/credentials", json={"service": True, "api_key": key, **about})
    assert r.status_code == 200, r.text
    name = about.get("name", "Default").strip()
    return next(x for x in await listed(c) if x["name"] == name and x["environment"] == about.get("environment"))


async def listed(c) -> list[dict]:
    r = await c.get(BASE)
    assert r.status_code == 200, r.text
    return r.json()


async def project(c, name: str = "Second") -> str:
    r = await c.post("/v1/projects", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def step(connection: str | None = None, **over) -> dict:
    cfg = {"connector": "airtable", "action": "who_am_i", "identity": "service", "output": "made"}
    return cfg | ({"connection": connection} if connection else {}) | over


async def make(c, cfg: dict, project_id: str = P1, name: str = "Uses Airtable") -> str:
    doc = workflow(
        channels=[MESSAGES, ch("made", "dict")], nodes=[("who", "connector.action", cfg)],
        flow=[("START", "who"), ("who", "END")],
    ).model_dump(mode="json")  # fmt: skip
    wf_id = (await c.post(f"/v1/projects/{project_id}/workflows", json={"name": name})).json()["id"]
    r = await c.put(f"/v1/workflows/{wf_id}", json={"ir": {**doc, "id": wf_id, "name": name}},
                    headers={"If-Match": "1"})  # fmt: skip
    assert r.status_code == 200, r.text
    return wf_id


async def diagnostics(c, wf_id: str) -> dict[str, str]:
    r = await c.post(f"/v1/workflows/{wf_id}/validate")
    assert r.status_code == 200, r.text
    return {d["code"]: d["message"] for d in r.json() if d["code"] in ("W062", "W063", "E063")}


async def publish(c, wf_id: str, environment: str = "prod") -> tuple[str, dict]:
    r = await c.post(f"/v1/workflows/{wf_id}/publish", json={"environment": environment})
    assert r.status_code == 200, r.text
    return r.json()["deployment"]["id"], {"Authorization": f"Bearer {r.json()['api_key']}"}


async def call(c, dep: tuple[str, dict]) -> httpx.Response:
    return await c.post(f"/v1/deployments/{dep[0]}/runs/wait", json={"input": {}}, headers=dep[1])


# ------------------------------------------------------------------------------------------------ which one ----
def conn(id_: str, name: str, *, env: str | None = None, projects: set[str] | None = None, default=False):
    return named.Found(id_, "airtable", name, env, default, "active", None if projects is None else frozenset(projects))


def pick(every, name=None, project: str | None = "p1", env: str | None = "prod", **kw) -> str:
    got = named.choose(every, "Airtable", name, project_id=project, environment=env, **kw)
    return got.id if isinstance(got, named.Found) else got.kind


def test_which_connection_a_step_gets():
    one = conn("a", "Default", default=True)
    assert pick([]) == "missing" and pick([one]) == "a" and pick([one], "Default") == "a"
    assert pick([one], "Sales") == "unknown"
    # its own environment, else every one's
    live = conn("b", "Default", env="prod", default=True)
    assert pick([one, live]) == "b" and pick([one, live], env="dev") == "a" and pick([one, live], env=None) == "a"
    assert pick([live], env="dev") == "environment" and pick([live], env=None) == "environment"
    assert pick([live], env=None, any_environment=True) == "b"
    # its projects, and none without a project
    sales = conn("c", "Sales", projects={"p2"})
    assert pick([one, sales], "Sales") == "project" and pick([one, sales], "Sales", project="p2") == "c"
    assert pick([sales], "Sales", project=None) == "project" and pick([sales]) == "project"
    # with no name: the default one, else the only one the project may use
    assert pick([one, sales], project="p2") == "a"
    assert pick([sales], project="p2") == "c"
    other = conn("d", "Support")
    assert pick([sales, other], project="p2") == "choose" and pick([sales, other]) == "d"
    # one no project is left on is nobody's, not everybody's
    assert pick([conn("e", "Old", projects=set())], "Old") == "project"


# ------------------------------------------------------------------------------------------------- settings ----
async def test_the_connection_there_was_goes_on_as_the_default_for_every_project(app, cclient, at):  # noqa: F811
    first = await add(cclient, "key-1")
    assert (first["name"], first["is_default"], first["all_projects"], first["environment"]) == (
        "Default", True, True, None)  # fmt: skip
    again = await add(cclient, "key-2")  # connecting without a name connects that one again
    assert again["id"] == first["id"] and len(await listed(cclient)) == 1
    dep = await publish(cclient, await make(cclient, step()))
    r = await call(cclient, dep)
    assert r.status_code == 200 and r.json()["status"] == "success", r.text
    assert at.keys == ["key-2"]


async def test_adding_scoping_renaming_and_removing_connections(app, cclient, at):  # noqa: F811
    await add(cclient, "key-1")
    second = await project(cclient)
    sales = await add(cclient, "key-s", name=" Sales ", project_ids=[second])
    assert sales["name"] == "Sales" and not sales["is_default"] and [p["id"] for p in sales["projects"]] == [second]
    live = await add(cclient, "key-p", name="Sales", environment="prod")
    assert live["environment"] == "prod" and live["all_projects"]
    url = "/v1/connectors/airtable/credentials"
    for body, status, said in (
        ({"name": "Sales"}, 409, "already"),
        ({"name": "Sales", "environment": "prod"}, 409, "already"),
        ({"name": "{{ x }}"}, 422, "name"),
        ({"name": "Other", "project_ids": []}, 422, "project"),
        ({"name": "Other", "project_ids": ["prj_of_somebody_else"]}, 422, "no project"),
        ({"environment": "prod"}, 422, "name"),
        ({"name": "Other", "service": False}, 422, "service connections"),
        ({"connection_id": "oac_nope"}, 404, "not found"),
    ):
        r = await cclient.put(url, json={"service": True, "api_key": "k", **body})
        assert r.status_code == status and said in r.json()["detail"], r.text
    assert len(await listed(cclient)) == 3  # nothing was kept of the refused ones
    # a new key keeps the name and the projects
    r = await cclient.put(url, json={"service": True, "api_key": "key-s2", "connection_id": sales["id"]})
    assert r.status_code == 200, r.text
    kept = next(x for x in await listed(cclient) if x["id"] == sales["id"])
    assert kept["name"] == "Sales" and [p["id"] for p in kept["projects"]] == [second]
    # rename, widen, make it the default
    r = await cclient.patch(f"{BASE}/{live['id']}", json={"name": "Live", "is_default": True})
    assert r.status_code == 200 and r.json()["name"] == "Live" and r.json()["is_default"], r.text
    assert [c["name"] for c in await listed(cclient) if c["is_default"]] == ["Live"]
    r = await cclient.patch(f"{BASE}/{sales['id']}", json={"all_projects": True, "environment": "dev"})
    assert r.json()["all_projects"] and r.json()["projects"] == [] and r.json()["environment"] == "dev"
    r = await cclient.patch(f"{BASE}/{sales['id']}", json={"name": "Default"})
    assert r.status_code == 200, r.text  # another environment's own: the same name is fine
    r = await cclient.patch(f"{BASE}/{sales['id']}", json={"environment": None})
    assert r.status_code == 409 and "already" in r.json()["detail"]
    r = await cclient.patch(f"{BASE}/{live['id']}", json={"project_ids": [P1], "all_projects": True})
    assert r.status_code == 422
    r = await cclient.delete(f"{BASE}/{live['id']}")
    assert r.status_code == 204 and live["id"] not in {c["id"] for c in await listed(cclient)}
    async with app.state.db.sessionmaker() as s:
        said = (await s.scalars(select(AuditLog).where(AuditLog.action.in_(
            ["put_credentials", "update_service_connection", "delete_service_connection"])))).all()  # fmt: skip
        assert {"update_service_connection", "delete_service_connection"} <= {a.action for a in said}
        assert "key-s" not in json.dumps([a.detail for a in said])
        assert (await s.scalars(select(OAuthConnectionProject))).all() == []


async def test_only_admins_manage_them_and_builders_see_the_names_their_project_may_use(app, cclient, at):  # noqa: F811
    await add(cclient, "key-1")
    second = await project(cclient)
    sales = await add(cclient, "key-s", name="Sales", project_ids=[second])
    for r in (
        await cclient.get(BASE, headers=BOB),
        await cclient.patch(f"{BASE}/{sales['id']}", json={"all_projects": True}, headers=BOB),
        await cclient.delete(f"{BASE}/{sales['id']}", headers=BOB),
        await cclient.put("/v1/connectors/airtable/credentials", headers=BOB,
                          json={"service": True, "api_key": "k", "name": "Mine"}),
    ):  # fmt: skip
        assert r.status_code == 403, r.text
    r = await cclient.get(f"/v1/projects/{P1}/connector-connections", headers=BOB)
    assert r.json() == [{"connector": "airtable", "name": "Default", "environments": None, "is_default": True,
                         "status": "active"}]  # fmt: skip
    r = await cclient.get(f"/v1/projects/{second}/connector-connections", headers=ALICE)
    assert [c["name"] for c in r.json()] == ["Default", "Sales"]


async def test_an_admin_tests_and_tries_the_one_they_pick(cclient, at):  # noqa: F811
    await add(cclient, "key-1")
    sales = await add(cclient, "key-s", name="Sales", project_ids=[P1])
    r = await cclient.post("/v1/connectors/airtable/test", json={"service": True, "connection_id": sales["id"]})
    assert r.json()["ok"] and at.keys == ["key-s"]
    r = await cclient.post("/v1/connectors/airtable/test", json={"service": True})
    assert r.json()["ok"] and at.keys == ["key-s", "key-1"]


async def test_signing_in_makes_a_named_connection_and_reconnects_it(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "github")
    await enable(cclient, "github")
    cclient.headers.update(ALICE)
    second = await project(cclient)

    async def sign_in(**about) -> httpx.Response:
        r = await cclient.post("/v1/connectors/github/authorize", json={"service": True, **about})
        if r.status_code != 200:
            return r
        return await cclient.post("/v1/connections/callback", json=fake.authorize(r.json()["authorization_url"]))

    assert (await sign_in()).json()["connection"]["name"] == "Default"
    made = await sign_in(name="Bot", project_ids=[second], environment="prod")
    assert made.status_code == 200, made.text
    assert made.json()["connection"]["name"] == "Bot" and made.json()["connection"]["environment"] == "prod"
    assert (await sign_in(name="Bot", environment="prod")).status_code == 409  # before anyone is sent away
    again = await sign_in(connection_id=made.json()["connection"]["id"])
    assert again.json()["connection"]["id"] == made.json()["connection"]["id"]
    async with app.state.db.sessionmaker() as s:
        rows = {r.name: r for r in (await s.scalars(select(OAuthConnection))).all()}
        assert set(rows) == {"Default", "Bot"} and rows["Bot"].is_default is False
        assert "connection" not in rows["Bot"].meta
        assert (await s.scalars(select(OAuthConnectionProject.project_id))).all() == [second]
    # each renews its own token
    with connectors.acting_as(ORG, None, project_id=second, environment="prod"):
        got = await connectors.credential(connectors.manifest_for("github", None), "service", "Bot")
        plain = await connectors.credential(connectors.manifest_for("github", None), "service")
        assert got.secret != plain.secret
        assert got.renew is not None
        assert await got.renew(got.secret) not in (got.secret, plain.secret)
    async with app.state.db.sessionmaker() as s:
        assert {r.status for r in (await s.scalars(select(OAuthConnection))).all()} == {"active"}


# -------------------------------------------------------------------------------------- workflows that use them ----
async def test_a_step_uses_the_connection_it_names_in_its_environment(app, cclient, at):  # noqa: F811
    await add(cclient, "key-1")
    await add(cclient, "key-box", name="Sales")
    await add(cclient, "key-live", name="Sales", environment="prod")
    wf = await make(cclient, step("Sales"))
    assert await diagnostics(cclient, wf) == {}
    for environment, key in (("dev", "key-box"), ("prod", "key-live")):
        at.keys.clear()
        r = await call(cclient, await publish(cclient, wf, environment))
        assert r.status_code == 200 and r.json()["status"] == "success", r.text
        assert at.keys == [key]


async def test_a_project_may_not_use_another_projects_connection(app, cclient, at):  # noqa: F811
    await add(cclient, "key-1")
    second = await project(cclient)
    sales = await add(cclient, "key-s", name="Sales", project_ids=[second])
    wf = await make(cclient, step("Sales"))
    assert "may not use the Airtable connection 'Sales'" in (await diagnostics(cclient, wf))["W063"]
    refused = await cclient.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert refused.status_code == 422 and "may not use the Airtable connection 'Sales'" in refused.text
    # allowed: it is published and runs
    await cclient.patch(f"{BASE}/{sales['id']}", json={"project_ids": [second, P1]})
    dep = await publish(cclient, wf)
    assert (await call(cclient, dep)).json()["status"] == "success" and at.keys == ["key-s"]
    used = next(c for c in await listed(cclient) if c["id"] == sales["id"])["used_by"]
    assert {(u["kind"], u["workflow"], u["environment"], u["named"]) for u in used} == {
        ("draft", "Uses Airtable", None, True), ("deployment", "Uses Airtable", "prod", True)}  # fmt: skip
    # it is named: no new name for it
    r = await cclient.patch(f"{BASE}/{sales['id']}", json={"name": "Shop"})
    assert r.status_code == 409 and "Uses Airtable" in r.json()["detail"]
    # taken back after publishing: the run is refused before it does anything, and says why
    await cclient.patch(f"{BASE}/{sales['id']}", json={"project_ids": [second]})
    r = await call(cclient, dep)
    assert r.status_code == 409 and "may not use the Airtable connection 'Sales'" in r.json()["detail"], r.text
    assert at.keys == ["key-s"]
    # and removed: the same
    assert (await cclient.delete(f"{BASE}/{sales['id']}")).status_code == 204
    r = await call(cclient, dep)
    assert r.status_code == 409 and "no Airtable connection named 'Sales'" in r.json()["detail"]


async def test_a_call_looks_again_whatever_the_start_check_said(cclient, at):  # noqa: F811
    second = await project(cclient)
    await add(cclient, "key-s", name="Sales", project_ids=[second])
    for project_id in (P1, None):
        with connectors.acting_as(ORG, None, project_id=project_id):
            with pytest.raises(oauth.ConnectionRequired, match="may not use"):
                await connectors.execute("airtable", "who_am_i", {}, "service", connection="Sales")
            with pytest.raises(oauth.ConnectionRequired, match="may not use"):
                await connectors.execute("airtable", "who_am_i", {}, "service")
    assert at.keys == []


async def test_without_a_default_a_step_must_choose(cclient, at):  # noqa: F811
    first = await add(cclient, "key-1", name="Support")
    assert first["is_default"]  # the first one is
    await add(cclient, "key-2", name="Sales")
    await add(cclient, "key-3", name="Shop")
    wf = await make(cclient, step())
    assert await diagnostics(cclient, wf) == {}
    dep = await publish(cclient, wf)
    assert (await cclient.delete(f"{BASE}/{first['id']}")).status_code == 204
    said = (await diagnostics(cclient, wf))["W063"]
    assert "'Sales'" in said and "'Shop'" in said and "choose one" in said
    assert (await call(cclient, dep)).status_code == 409
    assert at.keys == []


async def test_a_person_uses_their_own_connection_whatever_the_block_names(cclient, at):  # noqa: F811
    r = await cclient.put("/v1/connectors/airtable/credentials", json={"api_key": "key-alice"})
    assert r.status_code == 200, r.text
    with connectors.acting_as(ORG, (await cclient.get("/v1/me")).json()["id"]):
        await connectors.execute("airtable", "who_am_i", {}, "starter", connection="Sales")
    assert at.keys == ["key-alice"]


async def test_a_step_that_chooses_its_account_uses_the_connection_it_names(app, cclient, at):  # noqa: F811
    """`identity: auto` with a named connection: the organisation's named one when nobody starts the run and for an
    admin's try, the person's own in a builder's draft, and the same rules of who may use it."""
    await add(cclient, "key-1")
    second = await project(cclient)
    sales = await add(cclient, "key-s", name="Sales")
    wf = await make(cclient, step("Sales", identity="auto"))
    assert await diagnostics(cclient, wf) == {}
    dep = await publish(cclient, wf)
    assert (await call(cclient, dep)).json()["status"] == "success" and at.keys == ["key-s"]
    alice = (await cclient.get("/v1/me")).json()["id"]
    r = await cclient.put("/v1/connectors/airtable/credentials", json={"api_key": "key-alice"})
    assert r.status_code == 200, r.text
    at.keys.clear()
    for may in (True, False):
        with connectors.acting_as(ORG, alice, service_ok=may, project_id=P1):
            await connectors.execute("airtable", "who_am_i", {}, "auto", connection="Sales")
    assert at.keys == ["key-s", "key-alice"]
    used = next(c for c in await listed(cclient) if c["id"] == sales["id"])["used_by"]
    assert {u["kind"] for u in used} == {"draft", "deployment"}
    # taken from the project: the editor says so, going live asks for it, and the published run is refused
    await cclient.patch(f"{BASE}/{sales['id']}", json={"project_ids": [second]})
    assert "may not use" in (await diagnostics(cclient, wf))["W063"]
    checks = (await cclient.get(f"/v1/workflows/{wf}/go-live")).json()["checks"]
    apps = next(c for c in checks if c["id"] == "apps")
    assert apps["status"] == "todo" and "may not use the Airtable connection 'Sales'" in apps["why"]
    at.keys.clear()
    assert (await call(cclient, dep)).status_code == 409 and at.keys == []


async def test_a_picker_lists_with_the_connection_the_step_names(cclient, at):  # noqa: F811
    await add(cclient, "key-1")
    second = await project(cclient)
    await add(cclient, "key-s", name="Sales", project_ids=[P1])
    url = "/v1/connectors/airtable/options/list_records"

    async def ask(**body) -> dict:
        r = await cclient.post(url, json={"field": "base_id", "identity": "auto", **body})
        assert r.status_code == 200, r.text
        return r.json()

    assert (await ask(connection="Sales", project_id=P1))["account"] == "service"
    await ask(project_id=P1)
    assert at.keys == ["key-s", "key-1"]
    # another project may not use it, so nothing is listed with it (`service`: the step would fail the same way)
    out = await ask(connection="Sales", project_id=second, identity="service")
    assert out["problem"]["kind"] == "connect" and "may not use" in out["problem"]["detail"]
    assert at.keys == ["key-s", "key-1"]
    r = await cclient.post(url, json={"field": "base_id", "identity": "auto", "project_id": "prj_nope"})
    assert r.status_code == 422


# -------------------------------------------------------------------------------------------------- triggers ----
async def test_an_app_trigger_reads_with_the_connection_it_names(app, cclient, monkeypatch):  # noqa: F811
    keys: list[str] = []

    def handle(r: httpx.Request) -> httpx.Response:
        keys.append(r.headers["authorization"].removeprefix("Bearer "))
        return httpx.Response(200, json={"data": [{"id": "cus_1", "created": 1766566800}], "has_more": False})

    monkeypatch.setattr(executor, "client_factory",
                        lambda *_: httpx.AsyncClient(transport=httpx.MockTransport(handle)))  # fmt: skip
    await enable(cclient, "stripe")
    cclient.headers.update(ALICE)
    second = await project(cclient)
    url = "/v1/connectors/stripe/credentials"
    for body in ({"api_key": "sk-1"}, {"api_key": "sk-2", "name": "Shop"},
                 {"api_key": "sk-3", "name": "Other", "project_ids": [second]}):  # fmt: skip
        assert (await cclient.put(url, json={"service": True, **body})).status_code == 200
    wf = await make(cclient, step())
    config = {"connector": "stripe", "trigger": "new_customer"}
    hooks = f"/v1/workflows/{wf}/triggers"
    r = await cclient.post(hooks, json={"kind": "app", "config": {**config, "connection": "Other"}})
    assert r.status_code == 422 and "may not use" in r.json()["detail"]
    trig = (await cclient.post(hooks, json={"kind": "app", "config": {**config, "connection": "Shop"}})).json()
    assert trig["config"]["connection"] == "Shop" and trig["warnings"] == []
    now = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)
    await app.state.app_triggers.tick(now)
    assert keys == ["sk-2"]
    # another account's customers: it starts afresh
    r = await cclient.patch(f"/v1/triggers/{trig['id']}", json={"config": {"connection": None}})
    assert r.status_code == 200 and r.json()["primed"] is False and "connection" not in r.json()["config"], r.text
    await app.state.app_triggers.tick(now + timedelta(minutes=2))
    assert keys == ["sk-2", "sk-1"]
    # its connection is taken from the project: it is switched off and says why
    r = await cclient.patch(f"/v1/triggers/{trig['id']}", json={"config": {"connection": "Shop"}})
    assert r.status_code == 200
    rows = (await cclient.get("/v1/org/connectors/stripe/connections")).json()
    shop = next(c for c in rows if c["name"] == "Shop")
    assert [(u["kind"], u["named"]) for u in shop["used_by"]] == [("trigger", True)]
    await cclient.patch(f"/v1/org/connectors/stripe/connections/{shop['id']}", json={"project_ids": [second]})
    assert "may not use" in (await cclient.get(hooks)).json()[0]["warnings"][0]
    await app.state.app_triggers.tick(now + timedelta(minutes=4))
    async with app.state.db.sessionmaker() as s:
        t = await s.get(Trigger, trig["id"])
        assert t is not None and not t.enabled and "may not use" in (t.last_error or "")
    assert keys == ["sk-2", "sk-1"]


def test_projects_as_code_change_a_triggers_connection_in_place():
    from agentcanvas.services.manifest import _replaced, _trigger_normal

    def spec(**config):
        return {"kind": "app", "environment": None, "enabled": True,
                "config": {"connector": "gmail", "trigger": "new_email", **config}}  # fmt: skip

    assert _trigger_normal(spec()) == _trigger_normal(spec(connection=None))
    assert _trigger_normal(spec()) != _trigger_normal(spec(connection="Sales"))
    assert not _replaced(spec(), spec(connection="Sales"))
