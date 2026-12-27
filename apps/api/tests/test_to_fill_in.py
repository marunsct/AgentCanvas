"""What a template leaves to fill in is said in Problems, not by a run that stops (E9)."""

import json

import httpx
import pytest
from mcp.shared.exceptions import MCPError

from agentcanvas.adapters.langchain.interpreter import abuild_graph
from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.ir.models import Resource, Workflow
from agentcanvas.services.workflows import TEMPLATES
from agentcanvas.validation.rules.to_fill_in import placeholder_addresses

P = "/v1/projects/prj_default"


async def problems(api_client, wf_id: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for d in (await api_client.get(f"/v1/workflows/{wf_id}")).json()["diagnostics"]:
        found.setdefault(d["code"], []).append(d["message"])
    return found


async def test_a_knowledge_base_the_project_lacks_is_a_warning_until_it_is_there(api_client):
    wf = (await api_client.post(f"{P}/workflows", json={"name": "Docs", "template": "knowledge_qa"})).json()
    name = next(n["config"]["knowledge_base"] for n in wf["ir"]["nodes"] if n["type"] == "knowledge.search")
    [message] = (await problems(api_client, wf["id"]))["W136"]
    assert f"'{name}'" in message
    r = await api_client.post(f"{P}/knowledge", json={"name": name})
    assert r.status_code == 201, r.text
    assert "W136" not in await problems(api_client, wf["id"])


async def test_the_example_addresses_of_the_agent_network_are_named(api_client):
    wf = (await api_client.post(f"{P}/workflows", json={"name": "Net", "template": "agent_network"})).json()
    found = (await problems(api_client, wf["id"]))["W137"]
    assert len(found) == 3 and any("agents.example.com" in m for m in found), found


@pytest.mark.parametrize(
    ("url", "warned"),
    [("https://api.example.com/x", True), ("https://EXAMPLE.org.", True), ("https://myexample.com/x", False),
     ("https://example.com.acme.test/x", False), ("http://127.0.0.1:9/x", False), ("{{ state.url }}", False)],
)  # fmt: skip
def test_only_addresses_kept_for_examples_count(url, warned):
    tool = Resource(id="r1", type="tool.http", name="look_up", config={"url": url})
    assert bool(placeholder_addresses(Workflow(id="wf_x", name="x", resources=[tool]))) is warned


@pytest.mark.parametrize("failure", [MCPError(-32000, "Not Found"), httpx.ConnectError("refused")], ids=["mcp", "http"])
async def test_a_tool_server_that_does_not_answer_is_named(api_client, monkeypatch, failure):
    from agentcanvas.validation.help import run_error_help  # the help under the failed run speaks of the tool server

    async def refuse(self, name, config, **_):
        raise failure

    monkeypatch.setattr(Resources, "load_mcp", refuse)
    wf = (await api_client.post(f"{P}/workflows", json={"name": "Net", "template": "agent_network"})).json()
    with pytest.raises(RuntimeError, match=r"the MCP server '[a-z_]+' did not list its tools") as caught:
        await abuild_graph(Workflow.model_validate(wf["ir"]), Resources())
    assert "MCP" in run_error_help(f"{type(caught.value).__name__}: {caught.value}")["what"]


async def test_the_older_mcp_library_beside_another_framework_works_too(monkeypatch):
    """CrewAI installs mcp 1.x, where the error is called McpError: no run there may fail for the import."""
    from mcp.shared import exceptions

    class McpError(Exception):
        pass

    async def refuse(self, name, config, **_):
        raise McpError("Not Found")

    monkeypatch.delattr(exceptions, "MCPError")
    monkeypatch.setattr(exceptions, "McpError", McpError, raising=False)
    monkeypatch.setattr(Resources, "load_mcp", refuse)
    template = json.loads((TEMPLATES / "agent_network.ir.json").read_text())
    with pytest.raises(RuntimeError, match="did not list its tools"):
        await abuild_graph(Workflow.model_validate(template), Resources())
