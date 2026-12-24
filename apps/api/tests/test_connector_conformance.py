"""Every business connector passes one conformance suite against a fake provider (tests/fake_provider.py): each
action and trigger has scripted exchanges in tests/connectors/<id>.json, run through the real path (an admin switches
it on, the service identity connects through the API, then `connectors.execute` / `connectors.poll` as a run no
person started). The manifests are also checked for what a reviewer would look for: writes are not GETs, templates
use only declared arguments, OAuth actions name their scopes."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from connector_kit import ALICE, as_service, cclient, connect, enable, provider_for, settings  # noqa: F401

from agentcanvas import connectors
from agentcanvas.connectors.manifest import Manifest, builtin

FIXTURES = Path(__file__).parent / "connectors"
IDS = sorted(builtin())
# OAuth providers with no scopes: what a connection reaches is what the person picks when they connect
NO_SCOPES = {"notion": "Notion grants the pages each person shares at sign-in, and has no scopes"}
# a read whose filters go in a POST body: HubSpot's and Notion's searches, a Notion database query, Google's free/busy
READ_POSTS = ("/search", "/query", "/freeBusy")


def fixture(cid: str) -> dict:
    return json.loads((FIXTURES / f"{cid}.json").read_text())


def subset(want, got) -> bool:
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and subset(v, got[k]) for k, v in want.items())
    if isinstance(want, list):
        if not isinstance(got, list) or len(want) != len(got):
            return False
        return all(subset(a, b) for a, b in zip(want, got, strict=True))
    return want == got


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def test_at_least_a_few_connectors_ship():
    assert {"slack", "github", "airtable"} <= set(IDS)


@pytest.mark.parametrize("cid", IDS)
def test_every_action_and_trigger_has_a_scripted_case(cid):
    f = fixture(cid)
    m = builtin()[cid]
    assert f["connector"] == cid
    assert {a.name for a in m.actions} <= {c["action"] for c in f["actions"]}
    assert {t.name for t in m.triggers} <= {c["trigger"] for c in f.get("triggers", [])}


@pytest.mark.parametrize("cid", IDS)
def test_the_manifest_is_what_a_reviewer_expects(cid):
    m: Manifest = builtin()[cid]
    for a in [*m.actions, *m.triggers]:
        declared = set(a.input_schema.get("properties", {}))
        used = {u for s in _strings(a.request.model_dump()) for u in re.findall(r"args\.([A-Za-z0-9_]+)", s)}
        assert used <= declared, f"{cid}.{a.name} uses undeclared arguments {used - declared}"
        if m.auth.type == "oauth2" and a.name != m.test and cid not in NO_SCOPES:
            assert a.scopes, f"{cid}.{a.name} names no OAuth scope"
    for a in m.actions:
        if a.effect == "write":
            assert a.request.method != "GET", f"{cid}.{a.name} writes with GET"
        else:  # a search that takes its filters in a POST body (HubSpot's) is still a read
            search = a.request.method == "POST" and (a.request.path or a.request.url or "").endswith(READ_POSTS)
            reads = a.request.method == "GET" or a.request.graphql is not None or search
            assert reads, f"{cid}.{a.name} reads with a write"
    assert m.action(m.test).effect == "read"
    assert len(m.allowed_hosts) <= 3, "a connector reaches a handful of hosts, not the internet"


def cases():
    for cid in IDS:
        for c in fixture(cid)["actions"]:
            yield pytest.param(cid, "action", c, id=f"{cid}:{c['name']}")
        for c in fixture(cid).get("triggers", []):
            yield pytest.param(cid, "trigger", c, id=f"{cid}:{c['name']}")


@pytest.mark.parametrize(("cid", "kind", "case"), list(cases()))
async def test_conformance(cclient, monkeypatch, cid, kind, case):  # noqa: F811
    f = fixture(cid)
    fake = provider_for(monkeypatch, cid, f.get("params"))
    await enable(cclient, cid, f.get("params"))
    fake.script = list(f.get("connect", []))  # what an after_connect hook asks when the connection is made
    await connect(cclient, fake, cid, service=True)
    assert fake.script == [], "not every request of the after_connect hook was made"
    if kind == "action":
        fake.script = list(case["exchanges"])
        with as_service():
            if "error" in case:
                with pytest.raises(connectors.ConnectorError) as err:
                    await connectors.execute(cid, case["action"], case["args"], "service")
                assert case["error"] in str(err.value), str(err.value)
            else:
                got = await connectors.execute(cid, case["action"], case["args"], "service")
                assert subset(case["expect"], got), got
        assert fake.script == [], "not every scripted request was made"
        return
    cursor = None
    for poll in case["polls"]:
        assert poll["cursor"] == cursor
        fake.script = list(poll["exchanges"])
        with as_service():
            polled = await connectors.poll(cid, case["trigger"], cursor, inputs=case["inputs"])
        assert [i["id"] for i in polled.items] == poll["ids"]
        assert polled.cursor == poll["next_cursor"]
        assert fake.script == []
        cursor = polled.cursor
