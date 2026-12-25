"""Every business connector passes one conformance suite against a fake provider (tests/fake_provider.py): each
action and trigger has scripted exchanges in tests/connectors/<id>.json, run through the real path (an admin switches
it on, the service identity connects through the API, then `connectors.execute` / `connectors.poll` as a run no
person started). The manifests are also checked for what a reviewer would look for (`connectors/check.py`, which
`make connector-check` runs): writes are not GETs, templates use only declared arguments, OAuth actions name their
scopes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from connector_kit import ALICE, as_service, cclient, connect, enable, provider_for, settings  # noqa: F401

from agentcanvas import connectors
from agentcanvas.connectors import check
from agentcanvas.connectors.check import review
from agentcanvas.connectors.manifest import builtin, parse

FIXTURES = Path(__file__).parent / "connectors"
IDS = sorted(builtin())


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
    """`connectors/check.py`'s review (what `make connector-check` runs): writes are not GETs, templates use only
    declared arguments, OAuth actions name their scopes, a handful of hosts."""
    assert review(builtin()[cid]) == []


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (lambda m: m["actions"][1].update(effect="write", request={"method": "GET", "path": "/x"}), "with GET"),
        (lambda m: m["actions"][1]["request"].update(path="/repos/{{ args.nobody }}"), "does not declare: nobody"),
        (lambda m: m["actions"][1].pop("scopes"), "names no OAuth scope"),
        (lambda m: m["actions"][2].update(request={"method": "POST", "path": "/x"}), "reads with POST"),
        (lambda m: m.update(allowed_hosts=["api.github.com", "a.github.com", "b.github.com", "c.github.com"]), "hosts"),
    ],
)
def test_the_review_finds_what_it_looks_for(change, says):
    m = builtin()["github"].model_dump(mode="json", exclude_none=True)
    change(m)
    assert any(says in p for p in review(parse(m))), review(parse(m))


def test_the_check_command_reports_problems_in_files(tmp_path, capsys):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(builtin()["github"].model_dump(mode="json", exclude_none=True)))
    assert check.main([str(good)]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    assert check.main([str(good), str(bad)]) == 1
    assert "bad.json: connector manifest:" in capsys.readouterr().out
    assert check.main([]) == 0  # every built-in one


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
    cursor, place = None, {}
    for poll in case["polls"]:
        assert poll["cursor"] == cursor
        fake.script = list(poll["exchanges"])
        with as_service():
            polled = await connectors.poll(cid, case["trigger"], cursor, inputs=case["inputs"], **place)
        assert [i["id"] for i in polled.items] == poll["ids"]
        assert polled.cursor == poll["next_cursor"]
        assert fake.script == []
        cursor, place = polled.cursor, {"seen": polled.seen, "primed": True}
