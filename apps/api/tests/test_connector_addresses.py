"""Business connectors and private addresses: a self-hosted server lets an organisation's own connector reach them
(as it always did), and its operator may allow public addresses only. Every request made for a connector follows the
setting: its actions, its sign-in's token calls and the OpenAPI document it is made from; other sign-ins do not."""

from __future__ import annotations

import asyncio
import copy
import socket

import httpx
import pytest
from connector_kit import ALICE, cclient  # noqa: F401 - fixture
from test_auth import settings as signed_in  # noqa: F401 - fixture: OpenID Connect sign-in
from test_connector_openapi import PETS

from agentcanvas import connectors
from agentcanvas.connectors import executor
from agentcanvas.services import oauth
from agentcanvas.settings import Settings

OAUTH = {"type": "oauth2", "flows": {"authorizationCode": {
    "authorizationUrl": "https://auth.pets.example.com/authorize", "tokenUrl": "https://auth.pets.example.com/token",
    "scopes": {"pets": "all"}}}}  # fmt: skip


@pytest.fixture(params=[True, False], ids=["private too", "public only"])
def allowed(request) -> bool:
    return request.param


@pytest.fixture
def settings(signed_in, allowed):  # noqa: F811
    return signed_in.model_copy(update={"connector_allow_private": allowed})


@pytest.fixture
def asked(monkeypatch) -> list[tuple[str, bool]]:
    """Every request made: its host, and whether its client reaches public addresses only."""
    seen: list[tuple[str, bool]] = []

    def client(public_only: bool, *_: object) -> httpx.AsyncClient:
        def handle(r: httpx.Request) -> httpx.Response:
            seen.append((r.url.host, public_only))
            if r.url.path.endswith("/openapi.json"):
                return httpx.Response(200, json=PETS)
            return httpx.Response(200, json={"access_token": "t", "token_type": "Bearer", "expires_in": 1,
                                             "refresh_token": "r"})  # fmt: skip

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))

    monkeypatch.setattr(executor, "client_factory", client)
    monkeypatch.setattr(oauth, "client_factory", client)
    return seen


async def own(c, doc: dict, **body: object) -> None:
    r = await c.post("/v1/org/connectors/from-openapi", headers=ALICE, json={"id": "pets", "document": doc, **body})
    assert r.status_code == 201, r.text
    assert (await c.put("/v1/org/connectors/pets", headers=ALICE, json={"enabled": True})).status_code == 200


def test_private_addresses_are_allowed_unless_the_operator_or_the_edition_says_no():
    assert Settings().connector_allow_private is True and connectors.public_only(Settings()) is False
    assert connectors.public_only(Settings(connector_allow_private=False)) is True
    assert connectors.public_only(Settings(edition="hosted")) is True


async def test_a_connector_s_requests_and_its_document_follow_the_setting(cclient, asked, allowed):  # noqa: F811
    r = await cclient.post("/v1/org/connectors/from-openapi", headers=ALICE,
                           json={"id": "pets", "url": "https://docs.pets.example.com/openapi.json"})  # fmt: skip
    assert r.status_code == 201, r.text
    assert (await cclient.put("/v1/org/connectors/pets", headers=ALICE, json={"enabled": True})).status_code == 200
    key = {"service": True, "api_key": "k"}
    assert (await cclient.put("/v1/connectors/pets/credentials", headers=ALICE, json=key)).status_code == 200
    body = {"service": True, "send": True}
    r = await cclient.post("/v1/connectors/pets/actions/list_pets/try", headers=ALICE, json=body)
    assert r.status_code == 200, r.text
    assert set(asked) == {("docs.pets.example.com", not allowed), ("eu.pets.example.com", not allowed)}


async def test_a_connector_s_sign_in_follows_the_setting_and_other_sign_ins_do_not(app, cclient, asked, allowed):  # noqa: F811
    doc = copy.deepcopy(PETS)
    doc["components"]["securitySchemes"] = {"key": OAUTH}
    await own(cclient, doc)
    app_ = {"client_id": "id", "client_secret": "s"}
    r = await cclient.put("/v1/org/connectors/pets", headers=ALICE, json={"enabled": True, **app_})
    assert r.status_code == 200, r.text
    r = await cclient.post("/v1/connectors/pets/authorize", headers=ALICE, json={"service": True})
    assert r.status_code == 200, r.text
    state = httpx.URL(r.json()["authorization_url"]).params["state"]
    done = await cclient.post("/v1/connections/callback", headers=ALICE, json={"code": "c", "state": state})
    assert done.status_code == 200, done.text
    assert asked == [("auth.pets.example.com", not allowed)]
    asked.clear()
    token = await app.state.oauth_tokens.access_token("org_default", oauth.SERVICE, "connector:pets")  # renewed
    assert token == "t" and asked == [("auth.pets.example.com", not allowed)]
    # an MCP server's sign-in is not a business connector's
    for who in (app.state.oauth, app.state.oauth_tokens):
        assert oauth._public(who, "https://mcp.internal/") is False
        assert oauth._public(who, "connector:pets") is (not allowed)


async def test_a_name_that_leads_to_a_private_address_is_refused(cclient, allowed, monkeypatch):  # noqa: F811
    """With the real client: nothing connects when only public addresses are allowed."""
    await own(cclient, PETS)
    key = {"service": True, "api_key": "k"}
    assert (await cclient.put("/v1/connectors/pets/credentials", headers=ALICE, json=key)).status_code == 200
    connected: list[str] = []

    async def getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]

    async def connect(sock, address):
        connected.append(address[0])
        raise ConnectionRefusedError

    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(loop, "sock_connect", connect)
    body = {"service": True, "send": True}
    r = await cclient.post("/v1/connectors/pets/actions/list_pets/try", headers=ALICE, json=body)
    assert (connected == ["10.0.0.5"]) is allowed, (r.text, connected)
    assert allowed or not connected
