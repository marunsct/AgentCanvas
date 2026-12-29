"""COMP-9: the organisation's own connector made from an OpenAPI document. Operations become actions (path, query and
header parameters and a JSON or form body as their inputs), the security scheme the sign-in, the https server the one
host. The document is hostile data: no remote reference is followed, YAML aliases are refused, nothing from it lands
in a template, and its connector starts switched off until an admin reviews it. The API it describes is a fake."""

from __future__ import annotations

import copy
import json
import random

import httpx
import pytest
from connector_kit import ALICE, BOB, as_service, cclient, settings  # noqa: F401 - fixtures
from sqlalchemy import select

from agentcanvas import connectors
from agentcanvas.connectors import executor, openapi
from agentcanvas.connectors.manifest import parse
from agentcanvas.db.models import OAuthConnection, OrgConnector
from agentcanvas.errors import InvalidInput

KEY = {"type": "apiKey", "in": "header", "name": "X-Api-Key", "description": "From Settings"}
PET_REF = {"$ref": "#/components/schemas/Pet"}
PET_ID = {"name": "petId", "in": "path", "required": True, "schema": {"type": "string"}}
PETS = {
    "openapi": "3.0.3",
    "info": {"title": "Petstore", "version": "2.1.0", "description": "Pets and their owners.\n\nMore text."},
    "servers": [{"url": "https://{region}.pets.example.com/v2", "variables": {"region": {"default": "eu"}}}],
    "externalDocs": {"url": "https://docs.pets.example.com"},
    "security": [{"key": []}],
    "components": {
        "securitySchemes": {"key": KEY},
        "parameters": {"limit": {"name": "limit", "in": "query", "schema": {"type": "integer", "maximum": 100}}},
        "schemas": {
            "Pet": {
                "type": "object",
                "required": ["name"],
                "properties": {
                    "name": {"type": "string", "maxLength": 50},
                    "tag": {"type": "string", "nullable": True},
                    "age": {"type": "integer", "minimum": 0, "exclusiveMinimum": True},
                    "owner": {"$ref": "#/components/schemas/Owner"},
                },
            },
            "Owner": {"type": "object", "properties": {"pets": {"type": "array", "items": PET_REF}}},
        },
    },
    "paths": {
        "/pets": {
            "get": {"operationId": "listPets", "summary": "List pets",
                    "parameters": [{"$ref": "#/components/parameters/limit"}]},
            "post": {
                "operationId": "createPet",
                "summary": "Add a pet",
                "requestBody": {"required": True, "content": {"application/json": {"schema": PET_REF}}},
            },
        },
        "/pets/{petId}": {
            "parameters": [{"name": "petId", "in": "path", "required": True, "schema": {"type": "string"}}],
            "get": {"operationId": "showPetById", "description": "One pet.", "parameters": [
                {"name": "X-Trace", "in": "header", "schema": {"type": "string"}},
                {"name": "session", "in": "cookie", "schema": {"type": "string"}}]},
            "delete": {"operationId": "deletePet"},
        },
        "/pets/{petId}/photo": {"parameters": [PET_ID], "put": {
            "operationId": "uploadPhoto", "requestBody": {"required": True, "content": {"image/png": {}}}}},
        "/old": {"get": {"operationId": "oldThing", "deprecated": True}},
        "/remote": {"get": {"operationId": "remote", "parameters": [{"$ref": "https://evil.example.com/p.json#/x"}]}},
        "/{{ evil }}": {"get": {"operationId": "templated"}},
    },
}  # fmt: skip


def made(doc: dict | None = None, **kw) -> openapi.Generated:
    return openapi.generate(copy.deepcopy(doc or PETS), connector_id=kw.pop("connector_id", "pets"), **kw)


def action(g: openapi.Generated, name: str) -> dict:
    return next(a for a in g.manifest["actions"] if a["name"] == name)


def test_operations_become_actions_with_their_inputs():
    g = made()
    m = g.manifest
    assert m["base_url"] == "https://eu.pets.example.com/v2" and m["allowed_hosts"] == ["eu.pets.example.com"]
    assert m["auth"] == {"type": "api_key", "header": "X-Api-Key", "prefix": "", "help": "From Settings"}
    assert m["title"] == "Petstore" and m["version"] == "2.1.0" and m["docs"] == "https://docs.pets.example.com"
    assert m["test"] == "list_pets"  # the first GET that needs no input
    assert [a["name"] for a in m["actions"]] == ["list_pets", "create_pet", "show_pet_by_id", "delete_pet"]
    lst = action(g, "list_pets")
    assert lst["effect"] == "read" and lst["request"] == {
        "method": "GET",
        "path": "/pets",
        "query": {"limit": "{{ args.limit }}"},
    }
    assert lst["input_schema"]["properties"]["limit"] == {"type": "integer", "maximum": 100}
    create = action(g, "create_pet")
    assert create["effect"] == "write" and create["title"] == "Add a pet"
    assert create["request"]["body"] == {"name": "{{ args.name }}", "tag": "{{ args.tag }}", "age": "{{ args.age }}",
                                         "owner": "{{ args.owner }}"}  # fmt: skip
    props = create["input_schema"]["properties"]
    assert create["input_schema"]["required"] == ["name"]
    assert props["tag"]["type"] == ["string", "null"]  # 3.0's nullable
    assert props["age"] == {"type": "integer", "exclusiveMinimum": 0}  # 3.0's boolean flag, as 3.1 writes it
    assert props["owner"]["properties"]["pets"]["items"] == {}  # a schema that holds itself stops there
    show = action(g, "show_pet_by_id")
    assert show["request"]["path"] == "/pets/{{ args.pet_id }}" and show["input_schema"]["required"] == ["pet_id"]
    assert (
        "headers" not in show["request"] and "session" not in show["input_schema"]["properties"]
    )  # optional: left out
    skipped = "\n".join(g.skipped)
    for why in ("PUT /pets/{petId}/photo: its body is image/png", "GET /old: deprecated",
                "GET /remote: it refers to another document", "GET /{{ evil }}: its path has characters"):  # fmt: skip
        assert why in skipped, skipped
    parse(m)


def test_only_the_operations_named_are_kept_and_the_test_can_be_chosen():
    g = made(operations=["listPets", "deletePet", "nope"])
    assert [a["name"] for a in g.manifest["actions"]] == ["list_pets", "delete_pet"]
    assert any("no operation is named nope" in w for w in g.warnings), g.warnings
    with pytest.raises(InvalidInput, match="needs inputs"):
        made(test="showPetById")
    with pytest.raises(InvalidInput, match="not one of the connector's read actions"):
        made(test="deletePet")
    assert made(test="listPets").manifest["test"] == "list_pets"


def test_a_document_without_a_test_operation_or_with_too_many_operations_is_refused():
    with pytest.raises(InvalidInput, match="GET operation that needs no input"):
        made(operations=["createPet"])
    big = copy.deepcopy(PETS)
    big["paths"] = {f"/p{i}": {"get": {"operationId": f"op{i}"}} for i in range(openapi.MAX_ACTIONS + 1)}
    with pytest.raises(InvalidInput, match="name the ones to keep"):
        made(big)
    assert len(made(big, operations=["op1", "op2"]).manifest["actions"]) == 2


@pytest.mark.parametrize(
    ("scheme", "auth"),
    [
        ({"type": "http", "scheme": "bearer"}, {"type": "api_key", "header": "Authorization", "prefix": "Bearer "}),
        ({"type": "http", "scheme": "basic"}, {"type": "basic"}),
        ({"type": "apiKey", "in": "query", "name": "api_key"}, {"type": "api_key", "query": "api_key"}),
        ({"type": "oauth2", "flows": {"authorizationCode": {"authorizationUrl": "https://auth.pets.example.com/authorize",
          "tokenUrl": "/oauth/token", "scopes": {"pets:read": "", "pets:write": ""}}}},
         {"type": "oauth2", "issuer": "https://auth.pets.example.com", "authorize_url": "https://auth.pets.example.com/authorize",
          "token_url": "https://eu.pets.example.com/oauth/token", "scopes": ["pets:read"]}),
    ],
)  # fmt: skip
def test_each_kind_of_security_scheme_becomes_a_sign_in(scheme, auth):
    doc = copy.deepcopy(PETS)
    doc["components"]["securitySchemes"] = {"s": scheme}
    doc["security"] = [{"s": ["pets:read"]}]
    doc["paths"]["/pets"]["post"]["security"] = [{"s": ["pets:write"]}]
    g = made(doc)
    assert {k: v for k, v in g.manifest["auth"].items() if k != "help"} == auth
    if scheme["type"] == "oauth2":  # each action asks for its operation's scopes, or the document's
        assert action(g, "create_pet")["scopes"] == ["pets:write"] and action(g, "list_pets")["scopes"] == ["pets:read"]


def test_no_supported_sign_in_falls_back_to_a_bearer_key_and_says_so():
    doc = copy.deepcopy(PETS)
    doc["components"]["securitySchemes"] = {"c": {"type": "apiKey", "in": "cookie", "name": "sid"}}
    g = made(doc)
    assert g.manifest["auth"]["type"] == "api_key" and any("not supported" in w for w in g.warnings)


@pytest.mark.parametrize(
    ("servers", "server", "says"),
    [
        ([{"url": "http://pets.example.com"}], None, "names no https server"),
        ([], None, "names no https server"),
        ([{"url": "https://10.0.0.1/api"}], None, "not an IP address"),
        ([{"url": "https://pets.example.com:8443/api"}], None, "usual port"),
        ([{"url": "https://pets.example.com/{{ x }}"}], None, "plain https address"),
        ([{"url": "https://pets.example.com"}], "https://user:pw@pets.example.com", "usual port"),
    ],
)
def test_the_api_s_address_must_be_one_https_host(servers, server, says):
    doc = copy.deepcopy(PETS)
    doc["servers"] = servers
    with pytest.raises(InvalidInput, match=says):
        made(doc, server=server)


def test_a_relative_server_is_read_against_where_the_document_came_from():
    doc = copy.deepcopy(PETS)
    doc["servers"] = [{"url": "/api/v3"}]
    g = made(doc, source_url="https://petstore3.example.com/api/v3/openapi.json")
    assert g.manifest["base_url"] == "https://petstore3.example.com/api/v3"


def test_yaml_is_read_without_aliases_and_swagger_2_is_named():
    text = "openapi: 3.1.0\ninfo: {title: T, version: '1'}\nservers: [{url: 'https://t.example.com'}]\n" \
           "paths:\n  /x:\n    get: {operationId: getX}\n"  # fmt: skip
    assert openapi.generate(openapi.load(text), connector_id="tee").manifest["actions"][0]["name"] == "get_x"
    bomb = "openapi: 3.1.0\na: &a [x, x, x]\nb: &b [*a, *a, *a]\npaths: {}\n"
    with pytest.raises(InvalidInput, match="aliases"):
        openapi.load(bomb)
    with pytest.raises(InvalidInput, match=r"Swagger 2\.0"):
        openapi.load(json.dumps({"swagger": "2.0", "paths": {}}))
    with pytest.raises(InvalidInput, match="larger than"):
        openapi.load("x" * (openapi.MAX_DOCUMENT_BYTES + 1))


JUNK = [None, True, -1, 1.5, "", "#/a", [], {}, [None], [1], {"a": 1}, {None: 3}, {"$ref": "#/paths"}, {"$ref": 5},
        "https://x.example.com:99999/", "https://[::1", float("nan"), 10**400]  # fmt: skip


def _places(node, here=()):
    if here:
        yield here
    for k, v in node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ():
        yield from _places(v, (*here, k))


def test_a_damaged_document_is_read_or_refused_plainly():
    """The document is someone else's: a list where an object belongs, a port that is none. Each was a 500."""
    rng = random.Random(7)
    for _ in range(600):
        doc = copy.deepcopy(PETS)
        for _ in range(rng.randint(1, 3)):
            *way, last = rng.choice(list(_places(doc)))
            parent = doc
            for key in way:
                parent = parent[key]
            parent[last] = copy.deepcopy(rng.choice(JUNK))
        try:
            openapi.generate(doc, connector_id="pets")
        except InvalidInput as exc:
            assert str(exc)
    for text in ('{"a":' * 100_000, "[" * 100_000, "- " * 3_000, "\x00", "{"):
        with pytest.raises(InvalidInput):
            openapi.load(text)


def test_deep_and_wide_schemas_are_cut_short_and_said():
    deep: dict = {"type": "string"}
    for _ in range(30):
        deep = {"type": "object", "properties": {"x": deep}}
    doc = copy.deepcopy(PETS)
    doc["components"]["schemas"]["Pet"] = deep
    g = made(doc, operations=["listPets", "createPet"])
    assert any("simplified" in w for w in g.warnings)
    json.dumps(g.manifest)  # and it is still a manifest
    parse(g.manifest)


# --- the API ----------------------------------------------------------------------------------------------------------


class FakePets:
    """The API the document describes, and the address it is published at."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def client(self, *_: object) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/openapi.json":
            return httpx.Response(200, json=PETS)
        if request.url.path == "/big.json":
            return httpx.Response(200, content=b" " * (openapi.MAX_DOCUMENT_BYTES + 10))
        if request.headers.get("x-api-key") != "pet-key":
            return httpx.Response(401, json={"message": "no key"})
        if request.method == "GET" and request.url.path == "/v2/pets":
            return httpx.Response(200, json=[{"id": 1, "name": "Rex"}])
        if request.method == "POST" and request.url.path == "/v2/pets":
            return httpx.Response(201, json={"id": 2, **json.loads(request.content)})
        return httpx.Response(404, json={"message": "not found"})


@pytest.fixture
def pets(monkeypatch) -> FakePets:
    fake = FakePets()
    monkeypatch.setattr(executor, "client_factory", fake.client)
    return fake


async def test_an_admin_imports_a_document_reviews_it_and_switches_it_on(app, cclient, pets):  # noqa: F811
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json={"id": "pets", "document": PETS})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["connector"]["custom"] is True and out["connector"]["org"]["enabled"] is False  # never on by itself
    assert [a["name"] for a in out["connector"]["action_details"]] == [
        "list_pets",
        "create_pet",
        "show_pet_by_id",
        "delete_pet",
    ]
    assert out["connector"]["allowed_hosts"] == ["eu.pets.example.com"] and out["skipped"]
    listed = (await cclient.get("/v1/connectors", headers=ALICE)).json()["connectors"]
    assert [c["id"] for c in listed if c["custom"]] == ["pets"]

    # off: nobody can use it yet
    with as_service(), pytest.raises(connectors.ConnectorOff):
        await connectors.execute("pets", "list_pets", {}, "service")
    r = await cclient.put("/v1/org/connectors/pets", headers=ALICE, json={"enabled": True})
    assert r.status_code == 200, r.text
    r = await cclient.put(
        "/v1/connectors/pets/credentials", headers=ALICE, json={"service": True, "api_key": "pet-key"}
    )
    assert r.status_code == 200, r.text
    with as_service():
        assert await connectors.execute("pets", "list_pets", {"limit": 5}, "service") == {
            "items": [{"id": 1, "name": "Rex"}]
        }
        made_pet = await connectors.execute("pets", "create_pet", {"name": "Bo", "age": 2}, "service")
    assert made_pet == {"id": 2, "name": "Bo", "age": 2}
    sent = pets.requests[-2]
    assert sent.url.host == "eu.pets.example.com" and sent.url.params["limit"] == "5"
    r = await cclient.post("/v1/connectors/pets/test", headers=ALICE, json={"service": True})
    assert r.json()["ok"] is True, r.text


async def test_importing_again_needs_replace_and_switches_it_off_for_review(app, cclient, pets):  # noqa: F811
    body = {"id": "pets", "document": PETS}
    assert (await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json=body)).status_code == 201
    assert (await cclient.put("/v1/org/connectors/pets", headers=ALICE, json={"enabled": True})).status_code == 200
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json=body)
    assert r.status_code == 409, r.text
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE,
                           json={**body, "replace": True, "operations": ["listPets"]})  # fmt: skip
    assert r.status_code == 201 and r.json()["connector"]["org"]["enabled"] is False, r.text
    assert [a["name"] for a in r.json()["connector"]["action_details"]] == ["list_pets"]


async def test_a_document_is_read_from_its_address_through_the_pinned_client(app, cclient, pets):  # noqa: F811
    url = "https://docs.pets.example.com/openapi.json"
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json={"id": "pets", "url": url})
    assert r.status_code == 201, r.text
    assert str(pets.requests[0].url) == url
    for bad, says in (("http://docs.pets.example.com/openapi.json", "https"),
                      ("https://docs.pets.example.com/big.json", "larger than"),
                      ("https://docs.pets.example.com/missing.json", "answered 401")):  # fmt: skip
        r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json={"id": "pets2", "url": bad})
        assert r.status_code == 422 and says in r.text, r.text


async def test_only_admins_import_and_never_over_a_built_in_connector(app, cclient, pets):  # noqa: F811
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=BOB, json={"id": "pets", "document": PETS})
    assert r.status_code == 403, r.text
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json={"id": "slack", "document": PETS})
    assert r.status_code == 422 and "AgentCanvas ships" in r.text
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE,
                           json={"id": "pets", "document": PETS, "url": "https://x.example.com/o.json"})  # fmt: skip
    assert r.status_code == 422
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json={"id": "Bad Id", "document": PETS})
    assert r.status_code == 422
    huge = {**PETS, "x-padding": "a" * (openapi.MAX_DOCUMENT_BYTES + 1)}  # sent as JSON: the same limit as text
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json={"id": "pets", "document": huge})
    assert r.status_code == 422 and "larger than" in r.text


async def test_removing_an_own_connector_removes_its_connections(app, cclient, pets):  # noqa: F811
    await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE, json={"id": "pets", "document": PETS})
    await cclient.put("/v1/org/connectors/pets", headers=ALICE, json={"enabled": True})
    await cclient.put("/v1/connectors/pets/credentials", headers=ALICE, json={"api_key": "pet-key"})
    assert (await cclient.delete("/v1/org/connectors/pets", headers=BOB)).status_code == 403
    assert (await cclient.delete("/v1/org/connectors/slack", headers=ALICE)).status_code == 422
    assert (await cclient.delete("/v1/org/connectors/pets", headers=ALICE)).status_code == 204
    async with app.state.db.sessionmaker() as s:
        assert await s.get(OrgConnector, ("org_default", "pets")) is None
        left = await s.scalars(select(OAuthConnection).where(OAuthConnection.resource == "connector:pets"))
        assert left.all() == []
    assert (await cclient.delete("/v1/org/connectors/pets", headers=ALICE)).status_code == 404
