"""N1-N8, the routes the review did not trace: Git import, pack import, manifest apply, the Copilot and restoring a
version change drafts. None of them may change what an environment serves, or what it takes to release there; only a
publish, a promotion, a rollback, a rollout and an approved request do, and they pass the environment's rules."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import select
from test_copilot import SETTINGS, ask, call, of, script
from test_gitsync import edit_on_github, gh, greeting, pushed  # noqa: F401 - gh is a fixture
from test_manifest import P, apply, export, ok, plan
from test_packs import b64, greeter_pack
from test_publish import bearer, make_greeter, set_greeting

import agentcanvas
from agentcanvas.db.models import Deployment, DeploymentRelease, EnvironmentRule, ReleaseGate, ReleaseRequest

RULE = {"required_approvals": 1}


class Live:
    """What prod serves and what guards it, read before and after a route."""

    def __init__(self, app, api, deployment: dict, key: str):
        self.app, self.api, self.deployment, self.key = app, api, deployment, key

    async def state(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        async with self.app.state.db.sessionmaker() as s:
            for table in (Deployment, DeploymentRelease, EnvironmentRule, ReleaseGate, ReleaseRequest):
                rows = (await s.scalars(select(table))).all()
                out[table.__name__] = sorted(
                    str({c.name: getattr(r, c.key) for c in table.__table__.columns}) for r in rows
                )
        r = await self.api.post(
            f"/v1/deployments/{self.deployment['id']}/runs/wait", json={"input": {"who": "Ada"}},
            headers=bearer(self.key),
        )  # fmt: skip
        assert r.status_code == 200, r.text
        return {**out, "answers": r.json()["output"]["out"]}


async def live(app, api, wf: str) -> Live:
    """`wf` in prod, which from then on takes only approved releases."""
    pub = await ok(await api.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"}))
    await ok(await api.put("/v1/org/environments/prod/rule", json=RULE))
    return Live(app, api, pub["deployment"], pub["api_key"])


async def test_a_git_import_changes_the_draft_only(app, api_client, gh):  # noqa: F811
    wf = await pushed(api_client, gh)
    prod = await live(app, api_client, wf)
    before = await prod.state()
    edit_on_github(gh, wf, "Hi")
    r = await ok(await api_client.post(f"/v1/workflows/{wf}/git/pull", json={"overwrite": True}))
    assert r["outcome"] == "applied" and await greeting(api_client, wf) == "Hi {{ state.who }}"
    assert await prod.state() == before


async def test_a_pack_import_publishes_nothing(app, api_client):
    prod = await live(app, api_client, await make_greeter(api_client))
    before = await prod.state()
    made = await ok(await api_client.post(f"{P}/packs/import", json={"archive": b64(greeter_pack())}), 201)
    assert await prod.state() == before
    assert (await ok(await api_client.get(f"/v1/workflows/{made['id']}/deployments"))) == []


async def test_restoring_a_version_changes_the_draft_only(app, api_client):
    wf = await make_greeter(api_client)
    old = await ok(await api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    await set_greeting(api_client, wf, "Howdy")
    prod = await live(app, api_client, wf)
    before = await prod.state()
    assert before["answers"] == "Howdy Ada"
    draft = (await ok(await api_client.get(f"/v1/workflows/{wf}")))["version"]
    url = f"/v1/workflows/{wf}/versions/{old['id']}/restore"
    await ok(await api_client.post(url, headers={"If-Match": str(draft)}))
    assert await greeting(api_client, wf) == "Hello {{ state.who }}"
    assert await prod.state() == before


async def test_applying_a_manifest_changes_the_draft_and_says_how_to_release(app, api_client):
    wf = await make_greeter(api_client)
    prod = await live(app, api_client, wf)
    await set_greeting(api_client, wf, "Howdy")
    await ok(await api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)  # 1.1.0, never released
    files = await export(api_client)
    root = yaml.safe_load(files["agentcanvas.yaml"])
    [name] = root["deployments"]
    assert root["deployments"][name] == {"prod": "1.0.0"}
    before = await prod.state()
    for pins in ({"prod": "1.1.0"}, {"prod": "1.0.0", "staging": "1.1.0"}, {}):  # repoint, add, take down
        root["deployments"] = {name: pins} if pins else {}
        asked = {**files, "agentcanvas.yaml": yaml.safe_dump(root, sort_keys=False)}
        items = [i for i in (await plan(api_client, asked, prune=True))["items"] if i["kind"] == "deployment"]
        assert [i for i in items if i["action"] != "none"], pins
        done = await apply(api_client, asked, prune=True)
        assert not [i for i in done["applied"] if i["kind"] == "deployment"], done
        assert await prod.state() == before, pins
    assert "release flow" in str(done["skipped"]) or "take it down in Publish" in str(done["skipped"])


async def test_the_copilot_proposes_changes_to_the_draft_and_has_no_tool_that_releases(app, api_client):
    from agentcanvas.copilot.tools import TOOLS

    # every tool that can change something, each checked to act on the draft or a proposal only: a new one is added
    # here once someone has looked at what it can reach
    assert {n for n, t in TOOLS.items() if t.writes} <= {
        "propose_changes", "propose_tests", "propose_file", "save_note", "set_brief", "run_test", "reproduce_run",
        "propose_triggers",  # made switched off when accepted; switching one on asks for its environment (N1)
    }  # fmt: skip
    assert not [n for n in TOOLS if re.search(r"publish|promote|deploy|release|rollback|approve|gate", n)]

    wf = await make_greeter(api_client)
    prod = await live(app, api_client, wf)
    before = await prod.state()
    await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    values = {"out": "Copilot {{ state.who }}"}
    node = (await ok(await api_client.get(f"/v1/workflows/{wf}")))["ir"]["nodes"][0]["id"]
    change = {"op": "UpdateNode", "id": node, "patch": {"config": {"values": values}}}
    script(app, call("propose_changes", summary="Greet", commands=[change]), "Done.")
    proposal = of(await ask(api_client, wf, "greet as the Copilot"), "proposal")[0]["proposal"]
    draft = (await ok(await api_client.get(f"/v1/workflows/{wf}")))["version"]
    url = f"/v1/workflows/{wf}/copilot/proposals/{proposal['id']}/accept"
    await ok(await api_client.post(url, json={}, headers={"If-Match": str(draft)}))
    assert await greeting(api_client, wf) == values["out"]
    assert await prod.state() == before


def test_only_the_release_service_points_a_deployment_at_a_version():
    """Every path goes through `ReleaseService.release`; a new caller belongs on this list with the rule it checks."""
    root = Path(agentcanvas.__file__).parent
    source = {str(p.relative_to(root)): p.read_text() for p in root.rglob("*.py") if ".venv" not in p.parts}

    def using(pattern: str) -> set[str]:
        return {name for name, text in source.items() if re.search(pattern, text)}

    assert using(r"(?<![\w.])Deployment\(\s*id=") == {"services/deployments.py"}
    assert using(r"\bdep\w*\.version_id = ") <= {"services/deployments.py"}
    assert using(r"\bdeployments\.publish\(") == {"services/releases.py"}
    assert using(r'\.release\([^)]*action="|\.release\(\s*view|ReleaseService\([^)]*\)\.release\(') == {
        "api/v1/deployments.py",  # publish: `require`, the checklist, then the request or the release
        "api/v1/releases.py",  # promote: the same; approve and rollback go through the service
        "api/v1/rollouts.py",  # completing a rollout: `require` and the gate at its start, the quick checks at its end
        "services/releases.py",  # rollback (`rollback_target` bounds it) and an approved request
    }


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="known gap: a deployment runs the project's workspace code as it is now"
)
async def test_editing_workspace_code_does_not_change_a_deployment(app, api_client):
    """A version records the workspace commit it was made with, but runs load the code from the workspace as it is.
    So saving a file, accepting a Copilot file or pinning another library version changes prod at once, past its rules
    and gates. This test passes once a deployment's runs load the code of its version's commit."""

    def code(answer: str) -> dict:
        return {"content": f"def run(state):\n    return {{'out': '{answer}'}}\n"}

    await ok(await api_client.put(f"{P}/files/scripts/say.py", json=code("old")))
    wf = await make_greeter(api_client)
    doc = await ok(await api_client.get(f"/v1/workflows/{wf}"))
    node = doc["ir"]["nodes"][0]["id"]
    step = {"id": node, "type": "core.script", "name": "say", "config": {"import_path": "scripts.say:run"}}
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": {**doc["ir"], "nodes": [step]}},
                             headers={"If-Match": str(doc["version"])})  # fmt: skip
    await ok(r)
    prod = await live(app, api_client, wf)
    before = await prod.state()
    if before["answers"] != "old":
        pytest.fail("the set-up is wrong")
    await ok(await api_client.put(f"{P}/files/scripts/say.py", json=code("new")))
    assert await prod.state() == before
