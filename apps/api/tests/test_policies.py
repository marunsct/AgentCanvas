"""Policy-as-code lint profiles (FR-X-19): organisation rules as CEL over the IR, in the editor and at publish."""

from __future__ import annotations

from itertools import pairwise

import pytest
from test_blast import agent_wf
from test_publish import make_greeter

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.ir.models import Workflow
from agentcanvas.validation import validate
from agentcanvas.validation.policies import Policy, check_policies

WRITES_NEED_APPROVAL = Policy(
    name="writes need approval",
    description="a person approves every external write",
    require='node.effects.all(e, e.effect != "external_write" || e.gated)',
)
PROD_MODELS = Policy(
    name="approved models",
    scope="resource",
    match='resource.type == "model.chat"',
    require='resource.config.model in ["anthropic:claude-sonnet-5-5"]',
    environments=["prod"],
)


def test_every_external_write_requires_approval():
    """FR-X-19 AC: "every external_write requires approval" as a policy."""
    [d] = check_policies(Workflow.model_validate(agent_wf()), [WRITES_NEED_APPROVAL])
    assert (d.code, d.severity, d.node_id) == ("E095", "error", "n_ag")
    assert "'assistant' breaks policy 'writes need approval': a person approves" in d.message
    assert not check_policies(Workflow.model_validate(agent_wf(approve=["update_crm"])), [WRITES_NEED_APPROVAL])
    assert not check_policies(Workflow.model_validate(agent_wf(gate=True)), [WRITES_NEED_APPROVAL])


def test_environment_policies_warn_in_the_editor_and_block_their_environment():
    """FR-X-19 AC: "no model outside the allow-list in prod"."""
    wf = Workflow.model_validate(agent_wf())
    [editor] = check_policies(wf, [PROD_MODELS])
    assert (editor.code, editor.severity, editor.node_id) == ("W095", "warning", "r_m")
    assert "enforced when publishing to prod" in editor.message
    [prod] = check_policies(wf, [PROD_MODELS], environment="prod")
    assert (prod.code, prod.severity) == ("E095", "error")
    assert check_policies(wf, [PROD_MODELS], environment="staging") == []
    assert check_policies(wf, [PROD_MODELS.model_copy(update={"enabled": False})], environment="prod") == []


def test_a_policy_that_cannot_be_evaluated_fails_closed():
    broken = Policy(
        name="needs a timeout", scope="resource", match='resource.id == "r_m"', require="resource.config.timeout > 0"
    )
    [d] = check_policies(Workflow.model_validate(agent_wf()), [broken])  # the model has no timeout: missing field
    assert (d.code, d.severity) == ("E096", "error")
    not_bool = Policy(name="counts", scope="workflow", require="size(workflow.nodes)")
    assert check_policies(Workflow.model_validate(agent_wf()), [not_bool])[0].code == "E096"


def test_policies_run_with_the_validator():
    diags = validate(Workflow.model_validate(agent_wf()), policies=[WRITES_NEED_APPROVAL])
    assert any(d.code == "E095" for d in diags)


NEEDS_A_PERSON = {
    "name": "a person in the loop",
    "scope": "workflow",
    "require": 'workflow.node_types.exists(t, t == "core.approval")',
    "environments": ["prod"],
}


async def test_publish_enforces_the_organisations_policies(api_client):
    wf = await make_greeter(api_client)
    r = await api_client.post("/v1/org/policies", json=NEEDS_A_PERSON)
    assert r.status_code == 201, r.text
    # the editor shows it early, as a warning
    diags = (await api_client.get(f"/v1/workflows/{wf}")).json()["diagnostics"]
    assert [d["code"] for d in diags if d["code"].endswith("095")] == ["W095"]
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert refused.status_code == 422
    checks = {c["name"]: c for c in refused.json()["checklist"]}
    assert checks["policies"]["ok"] is False and checks["validation"]["ok"] is True
    assert "a person in the loop" in checks["policies"]["items"][0]
    staging = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"})
    assert staging.status_code == 200, staging.text
    # switching the policy off lifts it
    pid = r.json()["id"]
    off = await api_client.put(f"/v1/org/policies/{pid}", json={**NEEDS_A_PERSON, "enabled": False})
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})).status_code == 200


async def test_policy_crud_checks_expressions_and_is_audited(api_client):
    bad = await api_client.post("/v1/org/policies", json={"name": "bad", "require": "node.type =="})
    assert bad.status_code == 422 and "invalid condition" in bad.json()["detail"]
    r = await api_client.post("/v1/org/policies", json=NEEDS_A_PERSON)
    assert (await api_client.post("/v1/org/policies", json=NEEDS_A_PERSON)).status_code == 409
    listed = (await api_client.get("/v1/org/policies")).json()
    assert [p["name"] for p in listed] == ["a person in the loop"]
    pid = r.json()["id"]
    assert (await api_client.delete(f"/v1/org/policies/{pid}")).status_code == 204
    assert (await api_client.delete(f"/v1/org/policies/{pid}")).status_code == 404
    log = (await api_client.get("/v1/org/audit")).json()
    assert [e["action"] for e in log[:2]] == ["delete_policy", "create_policy"]
    assert log[1]["target"] == f"policy_id={pid}"


async def test_a_policy_names_only_environments_there_are(api_client):
    """A policy for "devprod" or "moon" looked on and protected nothing."""
    create = {**NEEDS_A_PERSON, "environments": ["dev", "moon"]}
    refused = await api_client.post("/v1/org/policies", json=create)
    assert refused.status_code == 422
    assert "'moon': not one of this organisation's environments (dev, staging, prod, draft)" in refused.json()["detail"]
    named = {**NEEDS_A_PERSON, "environments": ["qa", "draft", "qa"]}
    assert (await api_client.put("/v1/org/settings", json={"environments": ["qa", "prod"]})).status_code == 200
    made = (await api_client.post("/v1/org/policies", json=named)).json()
    assert made["environments"] == ["qa", "draft"] and made["missing_environments"] == []
    # the environment goes: the list says the policy checks nothing there, and it can still be switched off
    assert (await api_client.put("/v1/org/settings", json={"environments": ["prod"]})).status_code == 200
    [listed] = (await api_client.get("/v1/org/policies")).json()
    assert listed["missing_environments"] == ["qa"]
    off = await api_client.put(f"/v1/org/policies/{made['id']}", json={**listed, "enabled": False})
    assert off.status_code == 200 and off.json()["enabled"] is False
    more = await api_client.put(f"/v1/org/policies/{made['id']}", json={**listed, "environments": ["qa", "moon"]})
    assert more.status_code == 422 and "'moon'" in more.json()["detail"]


async def test_an_environment_with_deployments_counts_when_off_the_list(api_client):
    wf = await make_greeter(api_client)
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "qa"})).status_code == 200
    r = await api_client.post("/v1/org/policies", json={**NEEDS_A_PERSON, "environments": ["qa"]})
    assert r.status_code == 201 and r.json()["missing_environments"] == []


@pytest.mark.parametrize("role", ["builder", "viewer"])
async def test_only_admins_change_policies(app, api_client, role):
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_dev", org_id="org_default", role=role)
    try:
        assert (await api_client.get("/v1/org/policies")).status_code == 200
        assert (await api_client.post("/v1/org/policies", json=NEEDS_A_PERSON)).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user)


async def test_policies_belong_to_one_organisation(app, api_client):
    pid = (await api_client.post("/v1/org/policies", json=NEEDS_A_PERSON)).json()["id"]
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_b", org_id="org_b", role="admin")
    try:
        assert (await api_client.get("/v1/org/policies")).json() == []
        assert (await api_client.delete(f"/v1/org/policies/{pid}")).status_code == 404
        assert (await api_client.put(f"/v1/org/policies/{pid}", json=NEEDS_A_PERSON)).status_code == 404
    finally:
        app.dependency_overrides.pop(current_user)


def nested(gate: bool = False) -> Workflow:
    """agent_wf() embedded as a subgraph step, optionally behind an approval."""
    inner = {k: v for k, v in agent_wf().items() if k != "id"}
    nodes = [{"id": "n_sub", "type": "core.subgraph", "name": "support", "config": {"workflow": inner}}]
    flow = [("START", "n_sub"), ("n_sub", "END")]
    if gate:
        nodes.insert(0, {"id": "n_ok", "type": "core.approval", "name": "ok",
                         "config": {"show": "messages", "output": "approved"}})  # fmt: skip
        flow = [("START", "n_ok"), ("n_ok", "n_sub"), ("n_sub", "END")]
    return Workflow.model_validate({
        "id": "wf_outer", "name": "Outer",
        "state": {"channels": [{"name": "messages", "type": {"type": "array"}, "reducer": "add_messages"},
                               {"name": "approved", "type": {"type": "boolean"}}]},
        "nodes": nodes,
        "edges": [{"id": f"e{i}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
                  for i, (a, b) in enumerate(flow)],
    })  # fmt: skip


def test_steps_and_resources_inside_subgraphs_are_checked():
    [d] = check_policies(nested(), [WRITES_NEED_APPROVAL])  # the subgraph step itself is not flagged a second time
    assert (d.code, d.node_id) == ("E095", "n_sub")
    assert "'support/assistant' breaks policy" in d.message
    [m] = check_policies(nested(), [PROD_MODELS], environment="prod")
    assert m.node_id == "n_sub" and "'support/model'" in m.message


def test_an_approval_before_the_subgraph_gates_the_steps_inside():
    assert check_policies(nested(gate=True), [WRITES_NEED_APPROVAL]) == []


def test_workflow_policies_see_the_steps_inside_subgraphs():
    no_agents = Policy(name="no agents", scope="workflow", require='!("core.agent" in workflow.node_types)')
    assert [d.code for d in check_policies(nested(), [no_agents])] == ["E095"]
    models = Policy(name="models", scope="workflow", require='workflow.models == ["fake:scripted"]')
    assert check_policies(nested(), [models]) == []


def test_an_invalid_subgraph_is_left_to_the_subgraph_rule():
    wf = nested().model_dump(mode="json")
    wf["nodes"][0]["config"]["workflow"] = {"name": "broken", "nodes": "not a list"}
    diags = validate(Workflow.model_validate(wf), policies=[Policy(name="p", require="true")])
    assert "E018" in {d.code for d in diags}


def wide(steps: int) -> Workflow:
    """agent_wf() with `steps` agents in a row, each wired to the model and the CRM tool."""
    wf = agent_wf()
    wf["nodes"] = [{**wf["nodes"][0], "id": f"n_{i}", "name": f"a{i}"} for i in range(steps)]
    chain = ["START", *(f"n_{i}" for i in range(steps)), "END"]
    wf["edges"] = [{"id": f"e{i}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
                   for i, (a, b) in enumerate(pairwise(chain))]  # fmt: skip
    wf["edges"] += [{"id": f"w{i}{r}", "kind": "wiring", "source": {"node": r},
                     "target": {"node": f"n_{i}", "port": "model" if r == "r_m" else "tools"}}
                    for i in range(steps) for r in ("r_m", "r_crm")]  # fmt: skip
    return Workflow.model_validate(wf)


def test_policies_stay_fast_on_large_workflows():
    """Each view is converted for CEL once, not once per evaluation (was policies x steps x workflow size)."""
    import time

    policies = [WRITES_NEED_APPROVAL.model_copy(update={"name": f"p{i}"}) for i in range(5)]
    start = time.perf_counter()
    diags = check_policies(wide(120), policies)
    assert len(diags) == 5 * 120
    assert time.perf_counter() - start < 1.5


async def test_policies_off_at_run_start_do_not_stop_draft_runs(api_client):
    """A policy whose `runtime` is off is reported in the editor and enforced at publish only; builders can still try
    the draft (blocking and warning policies at run start: tests/test_policy_gate.py)."""
    wf = await make_greeter(api_client)
    body = {"name": "never", "scope": "workflow", "require": "false", "runtime": "off"}
    r = await api_client.post("/v1/org/policies", json=body)
    assert r.status_code == 201, r.text
    diags = (await api_client.get(f"/v1/workflows/{wf}")).json()["diagnostics"]
    assert "E095" in {d["code"] for d in diags}
    run = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
    assert run.status_code == 200, run.text
    tests = await api_client.post(f"/v1/workflows/{wf}/test-cases/run", json={})
    assert tests.status_code == 200, tests.text
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert refused.status_code == 422


def test_the_guides_private_network_policy_works():
    """S-11: the rule docs/user-guide/accounts.md suggests, so builders cannot open the private network themselves."""
    from test_frameworks import GREETER

    from agentcanvas.ir.models import Workflow
    from agentcanvas.validation.policies import Policy, check_policies

    require = "!has(resource.config.allow_private_network) || !resource.config.allow_private_network"
    match = 'resource.type in ["tool.http", "agent.a2a"]'
    policy = Policy(name="no private network", scope="resource", match=match, require=require)
    tool = {"id": "r_t", "type": "tool.http", "name": "crm",
            "config": {"url": "https://crm.example.com", "allowed_domains": ["crm.example.com"]}}  # fmt: skip
    for private, broken in ((None, False), (False, False), (True, True)):
        config = {**tool["config"], **({} if private is None else {"allow_private_network": private})}
        wf = Workflow.model_validate({"id": "wf_p", "name": "p", **GREETER, "resources": [{**tool, "config": config}]})
        assert bool(check_policies(wf, [policy])) is broken, private


def test_a_bypassed_path_step_is_still_checked():
    """A bypassed Decide with AI step still runs and calls its model, so the policies check it; a bypassed plain
    step does not run and is not checked."""
    from test_decide import decide_wf

    doc = decide_wf()
    for n in doc["nodes"]:
        n["disabled"] = True
    no_spending = Policy(name="no spending", require='!node.effects.exists(e, e.effect == "spend")')
    assert [d.node_id for d in check_policies(Workflow.model_validate(doc), [no_spending])] == ["n_d"]
    named = Policy(name="named", require='node.name != "tech"')
    assert check_policies(Workflow.model_validate(doc), [named]) == []
