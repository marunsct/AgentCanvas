"""The connector test kit: an API client signed in as an admin (Alice) and a builder (Bob), a fake provider for one
connector, and helpers that switch a connector on and connect it the way people do (through the API).

    from connector_kit import ALICE, BOB, ORG, cclient, settings  # noqa: F401 - fixtures
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qsl

import httpx
import pytest
from fake_provider import CLIENT_ID, CLIENT_SECRET, FakeProvider
from test_auth import SIGNING_JWK, bearer, settings, token  # noqa: F401 - `settings` turns OIDC sign-in on

from agentcanvas import connectors
from agentcanvas.connectors import executor
from agentcanvas.connectors.manifest import Manifest, builtin
from agentcanvas.security.auth import Authenticator
from agentcanvas.services import oauth

LONG = int(time.time()) + 86400
ALICE = bearer(token(exp=LONG))  # bootstrap admin of org_default
BOB = bearer(token(sub="bob-sub", email="bob@example.com", name="Bob", exp=LONG))
ORG = "org_default"


def place(polled: executor.Polled) -> tuple[list[dict], Any]:
    """What a poll found and the cursor it goes on from."""
    return polled.items, polled.cursor


@pytest.fixture
async def cclient(app):
    app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    app.state.settings = app.state.settings.model_copy(update={"public_url": "https://canvas.test"})
    app.state.oauth.public_url = "https://canvas.test"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/v1/me", headers=ALICE)).status_code == 200
        r = await c.put("/v1/org/members", json={"email": "bob@example.com", "role": "builder"}, headers=ALICE)
        assert r.status_code == 200
        assert (await c.get("/v1/me", headers=BOB)).status_code == 200
        yield c


@pytest.fixture
def no_waiting(monkeypatch):
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(executor, "sleep", fake_sleep)
    return waits


def provider_for(monkeypatch, manifest: Manifest | str, params: dict[str, str] | None = None) -> FakeProvider:
    """A fake provider for `manifest`, reached by every OAuth and connector request from now on."""
    m = builtin()[manifest] if isinstance(manifest, str) else manifest
    fake = FakeProvider(m, params)
    monkeypatch.setattr(oauth, "client_factory", fake.client)
    monkeypatch.setattr(executor, "client_factory", fake.client)
    return fake


async def enable(c: httpx.AsyncClient, connector_id: str, params: dict[str, str] | None = None, **extra: Any) -> dict:
    body: dict[str, Any] = {"enabled": True, "params": params or {}, **extra}
    if builtin().get(connector_id) is not None and builtin()[connector_id].auth.type == "oauth2":
        body.setdefault("client_id", CLIENT_ID)
        body.setdefault("client_secret", CLIENT_SECRET)
    r = await c.put(f"/v1/org/connectors/{connector_id}", json=body, headers=ALICE)
    assert r.status_code == 200, r.text
    return r.json()


async def connect(
    c: httpx.AsyncClient, fake: FakeProvider, connector_id: str, *, service: bool = False, headers=ALICE
) -> None:
    """Connect as people do: OAuth through the browser and the callback, or a key."""
    if fake.m.auth.type == "oauth2":
        r = await c.post(f"/v1/connectors/{connector_id}/authorize", json={"service": service}, headers=headers)
        assert r.status_code == 200, r.text
        back = fake.authorize(r.json()["authorization_url"])
        done = await c.post("/v1/connections/callback", json=back, headers=headers)
        assert done.status_code == 200, done.text
        return
    body: dict[str, Any] = {"service": service}
    if fake.m.auth.type == "basic":
        user, password = fake.key.split(":", 1)  # a Basic provider's keys are user:password
        body |= {"username": user, "password": password}
    else:
        body["api_key"] = fake.key
    r = await c.put(f"/v1/connectors/{connector_id}/credentials", json=body, headers=headers)
    assert r.status_code == 200, r.text


@contextlib.contextmanager
def as_service() -> Iterator[None]:
    """A run no person started (a schedule, a webhook): it uses the service connection."""
    with connectors.acting_as(ORG, None):
        yield


class Providers:
    """Several fake providers at once, for a workflow that uses more than one app: a request goes to the provider
    that issued its token (Outlook and Teams share one address) or its code."""

    def __init__(self, *fakes: FakeProvider):
        self.fakes = {f.m.id: f for f in fakes}

    def __getitem__(self, connector_id: str) -> FakeProvider:
        return self.fakes[connector_id]

    def client(self, *_: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle), timeout=5)

    def handle(self, request: httpx.Request) -> httpx.Response:
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        form = dict(parse_qsl(request.content.decode(errors="replace"))) if request.method == "POST" else {}
        for fake in self.fakes.values():
            if token in fake.access or token in fake.keys or form.get("code") in fake.codes:
                return fake.handle(request)
            if form.get("refresh_token") in fake.refresh:
                return fake.handle(request)
        raise AssertionError(f"no provider expects {request.method} {request.url}")


def providers_for(monkeypatch, **wanted: dict[str, str]) -> Providers:
    """`providers_for(monkeypatch, outlook={"tenant": "contoso.com"}, slack={})`: every one of them at once."""
    many = Providers(*(FakeProvider(builtin()[cid], params) for cid, params in wanted.items()))
    monkeypatch.setattr(oauth, "client_factory", many.client)
    monkeypatch.setattr(executor, "client_factory", many.client)
    return many
