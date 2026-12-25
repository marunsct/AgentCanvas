"""Business app blocks in exports (COMP-3): an exported project has no AgentCanvas server, so each `connector.app`
action becomes a web API tool and each `connector.action` step a tool step, signed with one project secret per app.
What the export cannot carry (token renewal, the starter's own account, later pages, a differently shaped body) is in
GAPS.md. The lowered workflow generates code for LangGraph and exports for every agent framework a canvas agent can
be designed for; the other flow frameworks say plainly that these blocks run on LangGraph."""

from __future__ import annotations

import io
import json
import zipfile

import httpx
import pytest
from test_catalog import MESSAGES, ch, workflow

from agentcanvas import designs
from agentcanvas.adapters.langchain.codegen import generate
from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.connectors import lower as lowering
from agentcanvas.designs import export as design_export
from agentcanvas.designs import managed
from agentcanvas.errors import WorkflowHasErrors
from agentcanvas.registry import adapters
from agentcanvas.validation import validate


def app_wf(framework: str = "langchain", model: str = "openai:gpt-5-mini"):
    wf = workflow(
        channels=[MESSAGES, ch("summary"), ch("posted", "object")],
        resources=[
            ("model", "model.chat", {"model": model}),
            ("github", "connector.app", {"connector": "github", "actions": ["list_issues", "create_issue"]}),
        ],
        nodes=[
            ("triage", "core.agent", {"system_prompt": "Triage the issues.", "approve_tools": []}),
            (
                "post",
                "connector.action",
                {
                    "connector": "slack",
                    "action": "post_message",
                    "output": "posted",
                    "arguments": {"channel": "C1", "text": "{{ state.summary }}"},
                },
            ),
        ],
        flow=[("START", "triage"), ("triage", "post"), ("post", "END")],
        wiring=[("model", "triage", "model"), ("github", "triage", "tools")],
    )
    return wf.model_copy(update={"framework": framework})


def test_app_blocks_become_web_api_tools_wired_where_the_block_was():
    low = lowering.lower(app_wf())
    tools = {r.name: r for r in low.resources if r.type == "tool.http"}
    assert set(tools) == {"github_list_issues", "github_create_issue", "post_post_message"}
    assert not [x for x in [*low.resources, *low.nodes] if x.type.startswith("connector.")]
    assert {r.name for r in low.wired_into("triage", "tools")} == {"github_list_issues", "github_create_issue"}
    assert low.node("triage").config["approve_tools"] == ["github_create_issue"]  # the write still asks first
    step = low.node("post")
    assert step.type == "agent.mcp" and step.config["tool"] == "post_post_message"
    assert [r.name for r in low.wired_into("post", "tools")] == ["post_post_message"]
    create = tools["github_create_issue"].config
    assert create["headers"]["Authorization"] == {"$secret": "CONNECTOR_GITHUB_AUTHORIZATION"}
    assert create["allowed_domains"] == ["api.github.com"] and create["method"] == "POST"
    assert not [d for d in validate(low) if d.severity == "error"]
    said = "\n".join(lowering.gaps(low))
    assert "CONNECTOR_GITHUB_AUTHORIZATION" in said and "never renews the token" in said
    assert "'List issues' reads only the first page" in said
    assert "never as the person who started the run" in said


async def test_a_lowered_tool_sends_what_the_connector_would_and_signs_with_the_secret():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json={"number": 8})

    low = lowering.lower(app_wf())
    create = next(r for r in low.resources if r.name == "github_create_issue")
    res = Resources(secrets={"CONNECTOR_GITHUB_AUTHORIZATION": "Bearer gho_t"},
                    http_transport=httpx.MockTransport(handler))  # fmt: skip
    tool = res.tool(create.name, create.config, "tool.http")
    out = await tool.ainvoke({"owner": "acme", "repo": "a/../b", "title": "Bug", "labels": ["p1"]})
    assert json.loads(out) == {"number": 8}
    r = seen[0]
    assert r.url.raw_path == b"/repos/acme/a%2F..%2Fb/issues"  # an argument stays inside its path segment
    assert r.headers["authorization"] == "Bearer gho_t" and r.headers["accept"] == "application/vnd.github+json"
    assert json.loads(r.content)["title"] == "Bug"


def test_org_settings_fill_the_address_and_a_missing_one_stays_visible():
    from agentcanvas.connectors.lower import _http_config
    from agentcanvas.connectors.manifest import parse

    m = parse({
        "id": "acme", "title": "Acme", "description": "t", "category": "T", "auth": {"type": "api_key",
                                                                                     "header": "X-Key", "prefix": ""},
        "params": [{"name": "sub", "title": "Sub", "pattern": "^[a-z]{1,20}$", "example": "demo"}],
        "base_url": "https://{{ params.sub }}.acme.test/v1", "allowed_hosts": ["{{ params.sub }}.acme.test"],
        "test": "get", "actions": [{"name": "get", "title": "Get", "description": "d", "effect": "read",
                                    "request": {"method": "GET", "path": "/things"}}],
    })  # fmt: skip
    notes: list[str] = []
    cfg = _http_config(m, m.actions[0], {"sub": "north"}, notes, where="'acme'")
    assert cfg is not None and cfg["url"] == "https://north.acme.test/v1/things"
    assert cfg["headers"] == {"X-Key": {"$secret": "CONNECTOR_ACME_AUTHORIZATION"}}
    assert cfg["allowed_domains"] == ["north.acme.test"]
    missing = _http_config(m, m.actions[0], {}, notes, where="'acme'")
    assert missing is not None and missing["url"] == "https://<sub>.acme.test/v1/things"


def test_an_app_nobody_set_up_still_exports_and_says_what_to_fill_in():
    """Its address holds `<subdomain>`: the export failed (E004, not a host name) instead of saying what is missing."""
    ticket = {"connector": "zendesk", "action": "add_comment", "output": "posted",
              "arguments": {"ticket_id": "1", "text": "Hi"}}  # fmt: skip
    wf = workflow(channels=[ch("posted", "object")], nodes=[("note", "connector.action", ticket)],
                  flow=[("START", "note"), ("note", "END")])  # fmt: skip
    low = lowering.lower(wf)
    (tool,) = [r for r in low.resources if r.type == "tool.http"]
    assert tool.config["url"].startswith("https://<subdomain>.zendesk.com/")  # goes nowhere until it is filled in
    assert not [d for d in validate(low) if d.severity == "error"]
    assert "put your own subdomain in the export's addresses" in "\n".join(lowering.gaps(low))


def test_actions_built_by_code_are_left_out_and_listed():
    from agentcanvas.connectors.manifest import builtin

    signed = builtin()["slack"].model_copy(update={"hooks": ["sign"]})
    notes: list[str] = []
    assert lowering._http_config(signed, signed.actions[0], {}, notes, where="'x'") is None
    assert "signed by AgentCanvas code" in notes[0]


def test_the_langgraph_export_runs_the_lowered_workflow_and_lists_the_gaps():
    source = generate(app_wf())  # the code view lowers on its own as well
    assert '"github_create_issue"' in source and "(tool.http)" in source and "connector." not in source
    from agentcanvas.adapters.langchain.adapter import LangChainAdapter

    _, data = LangChainAdapter().package(app_wf())
    files = {n.split("/", 1)[1]: n for n in zipfile.ZipFile(io.BytesIO(data)).namelist()}
    z = zipfile.ZipFile(io.BytesIO(data))
    gaps = z.read(files["GAPS.md"]).decode()
    assert "CONNECTOR_SLACK_AUTHORIZATION" in gaps and "Slack reports some failures" in gaps
    server = next(n for n in files if n.endswith("/server.py"))
    assert "CONNECTOR_GITHUB_AUTHORIZATION" in z.read(files[server]).decode()


@pytest.mark.parametrize("framework", sorted(designs.AGENT_FRAMEWORKS))
def test_an_agent_designed_for_any_framework_exports_with_the_app_s_actions(framework):
    anthropic = designs.AGENT_FRAMEWORKS[framework].api == "anthropic"
    wf = lowering.lower(app_wf(model="anthropic:claude-haiku-5-5" if anthropic else "openai:gpt-5-mini"))
    design = designs.design_for(wf, wf.node("triage"))
    assert [t.type for t in design.tools] == ["tool.http", "tool.http"]
    if design_export.all_export_problems(framework, design):
        pytest.skip(f"{framework}: {design_export.all_export_problems(framework, design)}")
    files = design_export.export_files(wf, design, framework)
    root = next(iter(files)).split("/")[0]
    assert 'http_tool("github_create_issue"' in str(files[f"{root}/agent_tools.py"])
    assert "CONNECTOR_GITHUB_AUTHORIZATION" in str(files[f"{root}/.env.example"])
    assert "never renews the token" in str(files[f"{root}/GAPS.md"])


def test_a_managed_agents_export_lists_the_gaps():
    wf = lowering.lower(app_wf(model="anthropic:claude-haiku-5-5"))
    design = designs.design_for(wf, wf.node("triage"))
    if managed.export_problems(design):
        pytest.skip(str(managed.export_problems(design)))
    files = managed.export_files(wf, design)
    gaps = next(v for k, v in files.items() if k.endswith("GAPS.md"))
    assert "CONNECTOR_GITHUB_AUTHORIZATION" in str(gaps)


@pytest.mark.parametrize("framework", [m.id for m in adapters.installed() if m.id not in ("langchain", "echo")])
def test_other_flow_frameworks_say_the_blocks_run_on_langgraph(framework):
    from agentcanvas.adapters import framework_adapter

    wf = app_wf(framework)
    p001 = [d for d in validate(wf) if d.code == "P001" and d.node_id in ("github", "post")]
    assert p001 and all("LangGraph" in (d.hint or "") for d in p001)
    with pytest.raises(WorkflowHasErrors):  # a clear refusal, not a crash
        framework_adapter(framework).generate(wf)


async def test_the_export_endpoint_lowers_with_the_organisation_s_settings(app, api_client):
    wf = app_wf().model_dump(mode="json")
    created = (await api_client.post("/v1/projects/prj_default/workflows", json={"name": "apps"})).json()
    r = await api_client.put(f"/v1/workflows/{created['id']}", json={"ir": {**wf, "id": created["id"]}},
                             headers={"If-Match": str(created["version"])})  # fmt: skip
    assert r.status_code == 200, r.text
    code = (await api_client.get(f"/v1/workflows/{created['id']}/code")).text
    assert "github_create_issue" in code
    z = await api_client.get(f"/v1/workflows/{created['id']}/export.zip")
    assert z.status_code == 200, z.text
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert any(n.endswith("/GAPS.md") for n in names)
    agent = await api_client.get(f"/v1/workflows/{created['id']}/agents/triage/export.zip",
                                 params={"framework": "openai_agents"})  # fmt: skip
    assert agent.status_code in (200, 422), agent.text  # 422: the design itself cannot be exported here
