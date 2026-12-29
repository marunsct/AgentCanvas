"""Every route that needs no sign-in, with the three protections it has once it knows whose data it serves: a limit a
minute, the organisation's allowed networks, and the database narrowed to that organisation (row-level security). A
route without one says why. The routes are found by asking the server, so a new public route fails here until it is
listed, and a listed protection must be one its code really reaches."""

from __future__ import annotations

import ast
import inspect
import re
import textwrap
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi.routing import iter_route_contexts
from test_networks import INSIDE, allow, outsider
from test_publish import make_greeter
from test_run_share import greeted
from test_share import publish, share_on

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db import rls
from agentcanvas.db.models import Deployment
from agentcanvas.errors import Forbidden
from agentcanvas.services import networks
from agentcanvas.services.ratelimit import RateLimiter

LIMIT, NETWORKS, ORG = "a limit a minute", "allowed networks", "one organisation's rows"
PROTECTIONS: dict[str, tuple[Any, ...]] = {
    LIMIT: (RateLimiter.hit,), NETWORKS: (networks.check, networks.check_deployment), ORG: (rls.scope,),
}  # fmt: skip
ALL: dict[str, str] = {}  # has all three
SENDER = "a service without fixed addresses sends it, and its signature proves who (docs: Allowed networks)"
NOTHING = dict.fromkeys(PROTECTIONS, "serves nothing of an organisation")
SIGN_IN = dict.fromkeys(
    PROTECTIONS, "before a sign-in, no organisation is known: the identity provider's answer decides"
)
SCIM = {LIMIT: "a token only the organisation's identity provider has, checked first"}
KEY = ALL  # api/v1/deployments.py `_caller`, for a deployment key or a sign-in to it

# "METHOD path" -> what it lacks, and why
PUBLIC: dict[str, dict[str, str]] = {
    "GET /healthz": NOTHING, "GET /livez": NOTHING, "GET /readyz": NOTHING, "GET /metrics": NOTHING,
    "GET /openapi.json": NOTHING, "GET /docs": NOTHING, "GET /docs/oauth2-redirect": NOTHING, "GET /redoc": NOTHING,
    "GET /v1/status": NOTHING, "GET /v1/oauth/client-metadata.json": NOTHING,
    "GET /v1/deployments/{dep_id}/mcp": NOTHING,
    "GET /v1/auth/config": SIGN_IN, "GET /v1/auth/login": SIGN_IN, "GET /v1/auth/callback": SIGN_IN,
    "POST /v1/auth/logout": SIGN_IN, "POST /v1/auth/backchannel-logout": SIGN_IN,
    "GET /v1/auth/saml/metadata": SIGN_IN, "GET /v1/auth/saml/login": SIGN_IN, "POST /v1/auth/saml/acs": SIGN_IN,
    "GET /v1/auth/saml/slo": SIGN_IN, "POST /v1/auth/saml/slo": SIGN_IN,
    "POST /v1/auth/token-exchange": ALL,
    "POST /v1/matura/events": dict.fromkeys(PROTECTIONS, "Matura's own signed events, about every organisation"),
    "POST /v1/deployments/{dep_id}/runs/wait": KEY, "POST /v1/deployments/{dep_id}/files": KEY,
    "POST /v1/deployments/{dep_id}/runs/stream": KEY, "POST /v1/deployments/{dep_id}/runs": KEY,
    "GET /v1/deployments/{dep_id}/runs/{run_id}": KEY, "POST /v1/deployments/{dep_id}/runs/{run_id}/cancel": KEY,
    "POST /v1/deployments/{dep_id}/runs/{run_id}/feedback": KEY, "POST /v1/deployments/{dep_id}/end-users/erase": KEY,
    "POST /v1/deployments/{dep_id}/end-users/export": KEY,
    "POST /v1/deployments/{dep_id}/threads/{thread_id}/resume": KEY,
    "POST /v1/deployments/{dep_id}/mcp": KEY, "POST /v1/deployments/{dep_id}/a2a": KEY,
    "POST /v1/deployments/{dep_id}/ag-ui": KEY,
    "GET /v1/deployments/{dep_id}/mcp/server-card": ALL,
    "GET /v1/deployments/{dep_id}/a2a/.well-known/agent.json": ALL,
    "GET /v1/deployments/{dep_id}/a2a/.well-known/agent-card.json": ALL,
    "GET /.well-known/oauth-protected-resource/{resource_path:path}": ALL,
    "POST /v1/hooks/{trigger_id}": {NETWORKS: SENDER}, "POST /v1/hooks/{trigger_id}/{token}": {NETWORKS: SENDER},
    "POST /v1/channels/slack/{binding_id}/events": {NETWORKS: SENDER},
    "POST /v1/channels/slack/{binding_id}/interactions": {NETWORKS: SENDER},
    "POST /v1/channels/teams/{binding_id}/messages": {NETWORKS: SENDER},
    "GET /v1/forms/{token}": ALL, "POST /v1/forms/{token}": ALL,
    "POST /v1/form-status": ALL,
    "GET /v1/share/{token}": ALL, "GET /v1/share/{token}/conversation": ALL,
    "DELETE /v1/share/{token}/conversation": ALL, "POST /v1/share/{token}/files": ALL,
    "POST /v1/share/{token}/runs/stream": ALL, "POST /v1/share/{token}/threads/{thread_id}/resume": ALL,
    "POST /v1/share/{token}/runs/{run_id}/feedback": ALL,
    "GET /v1/share/{token}/frame": dict.fromkeys(
        PROTECTIONS, "our web server asks it which sites may frame a page before it serves it; it says nothing else"
    ),
    "GET /v1/run-summaries/{token}": ALL,
    "POST /v1/approval-links/inspect": ALL, "POST /v1/approval-links/decision": ALL,
    "GET /v1/exports/{token}": {LIMIT: "a link that opens once"},
    **{f"{m} /scim/v2/{p}": SCIM for m, p in (
        ("GET", "ServiceProviderConfig"), ("GET", "ResourceTypes"), ("GET", "Schemas"),
        *((m, k) for k in ("Users", "Groups") for m in ("GET", "POST")),
        *((m, k) for k in ("Users/{user_id}", "Groups/{group_id}") for m in ("GET", "PUT", "PATCH", "DELETE")),
    )},
}  # fmt: skip


def routes(app: Any) -> Iterator[tuple[str, Any]]:
    for r in iter_route_contexts(app.routes):
        for method in sorted((getattr(r, "methods", None) or set()) - {"HEAD", "OPTIONS"}):
            yield f"{method} {r.path}", r


async def test_every_route_without_a_sign_in_is_listed(app):
    """The routes that answer before they ask who is calling: with `current_user` refusing everyone, any other answer
    is a public route's."""

    async def nobody() -> CurrentUser:
        raise Forbidden("this route asked who is calling")

    app.dependency_overrides[current_user] = nobody
    found = set()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
        ) as c:
            for name, _ in routes(app):
                method, path = name.split(" ", 1)
                r = await c.request(method, re.sub(r"\{[\w:]+\}", "does_not_exist", path))
                if "asked who is calling" not in r.text:
                    found.add(name)
    finally:
        app.dependency_overrides.pop(current_user, None)
    assert not found - set(PUBLIC), "public routes nobody listed: give them the protections of api/public.py `admit`"
    assert not set(PUBLIC) - found, "listed as public, and not (any more)"


def _reaches(start: list[Callable[..., Any]]) -> set[str]:
    """The protections the code of `start` calls, directly or through our own functions."""
    seen: set[Any] = set()
    todo, found = list(start), set()
    while todo:
        fn = inspect.unwrap(todo.pop())
        fn = getattr(fn, "__func__", fn)
        if fn in seen or not str(getattr(fn, "__module__", "")).startswith("agentcanvas."):
            continue
        seen.add(fn)
        found |= {name for name, targets in PROTECTIONS.items() if fn in targets}
        if inspect.isclass(fn) or fn in {t for ts in PROTECTIONS.values() for t in ts}:
            continue
        names = dict(vars(inspect.getmodule(fn)))
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("agentcanvas"):
                module = __import__(node.module or "", fromlist=["x"])
                names |= {a.asname or a.name: getattr(module, a.name, None) for a in node.names}
        ours = [v for v in names.values() if inspect.ismodule(v) and v.__name__.startswith("agentcanvas.")]
        known = [*names.values(), *(v for m in ours for v in vars(m).values())]
        classes = {v for v in known if inspect.isclass(v) and v.__module__.startswith("agentcanvas.")}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            called = node.func
            if isinstance(called, ast.Name) and callable(names.get(called.id)):
                todo.append(names[called.id])
            elif isinstance(called, ast.Attribute):
                base = names.get(called.value.id) if isinstance(called.value, ast.Name) else None
                if inspect.ismodule(base):
                    if callable(target := getattr(base, called.attr, None)):
                        todo.append(target)
                elif ast.unparse(called.value).endswith("ratelimit") or ast.unparse(called.value) == "limiter":
                    todo.append(getattr(RateLimiter, called.attr))
                else:  # a method of something: of a class this module knows
                    methods = (inspect.getattr_static(c, called.attr, None) for c in classes)
                    todo += [m for m in methods if inspect.isfunction(m)]
    return found


def _calls(dependant: Any) -> Iterator[Callable[..., Any]]:
    if dependant is not None:
        if dependant.call is not None:
            yield dependant.call
        for d in dependant.dependencies:
            yield from _calls(d)


async def test_every_public_route_has_the_protections_it_is_listed_with(app):
    wrong = []
    for name, route in routes(app):
        lacks = PUBLIC.get(name)
        if lacks is None or lacks is NOTHING or lacks is SIGN_IN:
            continue
        assert all(len(why) > 10 for why in lacks.values()), name
        has = _reaches(list(_calls(route.dependant)))
        if missing := set(PROTECTIONS) - set(lacks) - has:
            wrong.append(f"{name}: no {', '.join(sorted(missing))}")
    assert not wrong, "\n".join(wrong)
    assert _reaches([test_every_public_route_has_the_protections_it_is_listed_with]) == set()  # it can say no


# --------------------------------------------------------------------- the pages that only show something ---
@pytest.fixture
async def pages(app, api_client) -> dict[str, str]:
    """An address of each public page that shows something of the organisation."""
    _, dep, _ = await publish(api_client)
    share = await share_on(api_client, dep)
    _, run_id = await greeted(api_client)
    link = (await api_client.post(f"/v1/runs/{run_id}/summary-links", json={"audience": "anyone"})).json()
    async with app.state.db.sessionmaker() as s:  # as saved: saving one asks the identity provider for its keys
        row = await s.get(Deployment, dep)
        row.oauth = {"issuer": "https://idp.example"}
        await s.commit()
    form = await make_greeter(api_client)
    made = await api_client.post(f"/v1/workflows/{form}/triggers", json={"kind": "form", "config": {"fields": ["who"]}})
    assert made.status_code == 201, made.text
    return {
        "summary": f"/v1/run-summaries/{link['token']}",
        "share": f"/v1/share/{share['token']}",
        "form": f"/v1/forms/{made.json()['secret']}",
        "mcp card": f"/v1/deployments/{dep}/mcp/server-card",
        "agent card": f"/v1/deployments/{dep}/a2a/.well-known/agent-card.json",
        "sign-in metadata": f"/.well-known/oauth-protected-resource/v1/deployments/{dep}/mcp",
    }


async def test_public_pages_follow_the_networks_the_limit_and_one_organisation(app, api_client, pages, monkeypatch):
    narrowed: list[str] = []
    scope = rls.scope

    async def spy(session: Any, org_id: str) -> None:
        narrowed.append(org_id)
        await scope(session, org_id)

    monkeypatch.setattr(rls, "scope", spy)
    async with outsider(app) as far:
        for name, url in pages.items():
            narrowed.clear()
            r = await far.get(url)
            assert r.status_code == 200 and narrowed == ["org_default"], (name, r.text, narrowed)
        assert (await allow(api_client, INSIDE)).status_code == 200
        for name, url in pages.items():
            r = await far.get(url)
            assert r.status_code == 403 and r.json()["code"] == "network_not_allowed", (name, r.text)
        assert (await allow(api_client)).status_code == 200

        app.state.ratelimit.window_s = 10**10  # no new window (a full minute) begins between two requests
        limits = {"limits": {"rate_limit_per_share_client": 1}}
        assert (await api_client.put("/v1/org/settings", json=limits)).status_code == 200
        for name, url in pages.items():
            codes = [(await far.get(url)).status_code for _ in range(12)]
            assert codes[-1] == 429, (name, codes)
            assert (await api_client.get(url)).status_code == 200, name  # another client's own limit


async def test_a_limit_counts_a_client_whatever_it_reads(app, api_client, pages):
    """The limit is the organisation's own; the answer says when to come back."""
    limits = {"limits": {"rate_limit_per_share_client": 2}}
    assert (await api_client.put("/v1/org/settings", json=limits)).status_code == 200
    answers = [await api_client.get(pages["summary"]) for _ in range(3)]
    assert [r.status_code for r in answers] == [200, 200, 429] and int(answers[-1].headers["retry-after"]) > 0
