"""AGENTCANVAS_RECURSION_LIMIT is a limit: a run takes at most as many steps as the lower of the server's and its
workflow's own, in every framework, and its error says when it was the server's."""

from __future__ import annotations

import pytest
from test_publish import make_greeter
from test_runs_v1 import events

from agentcanvas.adapters import installed_adapters
from agentcanvas.api.main import create_app
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime.step_limit import capped
from agentcanvas.settings import Settings


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"recursion_limit": 6})


def _flow(source: str, target: str, port: str | None = None) -> dict:
    start = {"node": source} | ({"port": port} if port else {})
    return {"id": f"e_{source}_{target}", "kind": "flow", "source": start, "target": {"node": target}}


LOOP = {"cases": [{"when": "state.n == 'never'", "route": "done"}], "default": "loop"}


def spin(framework: str, limit: int) -> dict:
    return {
        "id": "wf_spin", "name": "Spin", "framework": framework, "settings": {"recursion_limit": limit},
        "state": {"channels": [{"name": "n", "default": "0"}]},
        "nodes": [{"id": "n_a", "type": "core.set", "name": "a", "config": {"values": {"n": "1"}}},
                  {"id": "n_r", "type": "core.router", "name": "again", "config": LOOP}],
        "edges": [_flow("START", "n_a"), _flow("n_a", "n_r"), _flow("n_r", "n_a", "route:loop"),
                  _flow("n_r", "END", "route:done")],
    }  # fmt: skip


@pytest.mark.parametrize("framework", sorted(installed_adapters()))
async def test_the_lower_limit_stops_the_run_in_every_framework(app, api_client, framework):
    for own, said in ((40, True), (4, False)):  # the workflow asks for more than the server allows, then for less
        wf = await make_greeter(api_client)
        cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
        ir = {**cur["ir"], **spin(framework, own), "id": wf}
        r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
        assert r.status_code == 200, r.text
        out = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {}})
        assert out.status_code == 200, out.text
        last = events(out.text)[-1]
        assert last["type"] == "RUN_ERROR" and last["code"] == "recursion_limit", last
        assert str(min(own, 6)) in last["message"]
        assert ("AGENTCANVAS_RECURSION_LIMIT" in last["message"]) is said, last["message"]
        assert not said or "allows 40" in last["message"]
        # the workflow keeps what it asks for
        assert (await api_client.get(f"/v1/workflows/{wf}")).json()["ir"]["settings"]["recursion_limit"] == own


def test_groups_of_steps_get_the_limit_too():
    inner = {"name": "i", "nodes": [], "edges": [], "resources": [], "settings": {"recursion_limit": 500}}
    node = {"id": "n_sub", "type": "core.subgraph", "name": "sub", "config": {"workflow": inner}}
    wf = Workflow.model_validate({"id": "w", "name": "w", "nodes": [node], "edges": [], "resources": []})
    cut = capped(wf, 100)
    assert cut.nodes[0].config["workflow"]["settings"]["recursion_limit"] == 100
    assert wf.nodes[0].config["workflow"]["settings"]["recursion_limit"] == 500  # the saved one is left alone
    assert capped(wf, 10_000) is wf is capped(wf, None)
    assert capped(wf, 20).settings.recursion_limit == 20


def test_a_server_that_names_no_limit_leaves_each_workflow_its_own():
    assert Settings(env="test").recursion_limit == 10_000
    assert create_app(Settings(env="test")).state.settings.recursion_limit == 10_000
