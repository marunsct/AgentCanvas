"""Validator rules: one failing and one passing case per rule (ticket M1-T8)."""

import time
from itertools import pairwise

import pytest

from agentcanvas.ir.models import (
    Channel,
    Edge,
    Endpoint,
    Node,
    NodePolicies,
    Resource,
    StateSchema,
    Workflow,
    WorkflowSettings,
)
from agentcanvas.validation import validate


def codes(wf, **kw):
    return sorted(d.code for d in validate(wf, **kw))


def flow(eid, src, dst, port=None):
    return Edge(id=eid, kind="flow", source=Endpoint(node=src, port=port), target=Endpoint(node=dst))


def wire(eid, src, dst, port, order=None):
    return Edge(id=eid, kind="wiring", source=Endpoint(node=src), target=Endpoint(node=dst, port=port), order=order)


def test_example_is_valid(triage):
    assert codes(triage) == []


def test_missing_model_wiring(triage):
    triage.edges = [e for e in triage.edges if e.id != "w1"]
    assert "E001" in codes(triage)


def test_router_route_without_edge(triage):
    triage.edges = [e for e in triage.edges if e.id != "e3"]
    assert "E012" in codes(triage)


def test_an_empty_router_path_name_is_reported_once(triage):
    """E-4: a router with `default: ""` gave E004 (the name's pattern) and also E012 for a route named ''."""
    triage.require_node("n_rt").config["default"] = ""
    found = codes(triage)
    assert "E004" in found and "E012" not in found


def test_bad_condition(triage):
    triage.require_node("n_rt").config["cases"][0]["when"] = "state.urgency =="
    assert "E013" in codes(triage)


def test_bad_template(triage):
    triage.require_node("n_cls").config["prompt"] = "{{ state.ticket "
    assert "E014" in codes(triage)


def test_unreachable_and_no_end(triage):
    triage.edges = [e for e in triage.edges if e.id not in {"e6", "e7"}]
    assert {"E010", "E015"} <= set(codes(triage))


def test_duplicate_ids_and_names(triage):
    triage.nodes.append(triage.require_node("n_esc").model_copy())
    assert "E000" in codes(triage)


def test_unknown_edge_endpoint(triage):
    triage.edges.append(flow("ex", "n_cls", "n_missing"))
    assert "E003" in codes(triage)


def test_unknown_node_type(triage):
    triage.nodes.append(Node(id="n_x", type="acme.unknown", name="mystery"))
    assert "E005" in codes(triage)


def test_resource_type_used_as_node(triage):
    triage.nodes.append(Node(id="n_x", type="model.chat", name="not_a_node", config={"model": "fake:scripted"}))
    assert "E005" in codes(triage)


def test_config_schema_violation(triage):
    triage.require_node("n_cls").config.pop("output")
    triage.require_node("n_cls").config["temperature"] = 3  # not a property of core.llm
    diags = [d for d in validate(triage) if d.code == "E004"]
    assert len(diags) == 2 and all(d.node_id == "n_cls" for d in diags)


def test_a_missing_setting_is_named_as_the_inspector_names_it(triage):
    """It said "'prompt' is a required property" with no path, so nothing could be marked in the Inspector."""
    triage.require_node("n_cls").config.pop("output")
    triage.require_node("n_rt").config["cases"].append({"when": "state.urgency == 'mid'", "route": ""})
    triage.require_node("n_rt").config["cases"].append({"when": "state.urgency == 'low'"})
    said = {d.path: d.message for d in validate(triage) if d.code == "E004"}
    assert said == {
        "config.output": "'classify' needs “Save the reply in”",
        "config.cases[1].route": "'route_urgency' needs “Rules 2, Path name”",
        "config.cases[2].route": "'route_urgency' needs “Rules 3, Path name”",
    }


def test_a_missing_data_field_is_said_once_and_named(triage):
    """A new Add row or Send email block, whose result field does not exist yet, gave two E021 each."""
    triage.require_node("n_cls").config.update(output="verdict", prompt="{{ state.tickets }}")
    said = [(d.code, d.path, d.field) for d in validate(triage) if d.code in ("E021", "E023") and d.node_id == "n_cls"]
    assert said == [("E021", "config.output", "verdict"), ("E023", None, "tickets")]


def test_flow_edge_on_resource_is_refused(triage):
    triage.edges.append(flow("ex", "r_fast", "n_cls"))
    assert "E006" in codes(triage)


def test_router_edge_needs_route_port(triage):
    triage.edges.append(flow("ex", "n_rt", "n_esc"))
    assert "E006" in codes(triage)


def test_port_type_mismatch(triage):
    triage.edges.append(wire("wx", "r_send", "n_cls", "model"))  # Tool into ChatModel port
    assert "E002" in codes(triage)


def test_single_port_rejects_second_connection(triage):
    triage.edges.append(wire("wx", "r_fast", "n_ag", "model"))
    assert "E002" in codes(triage)


def test_unknown_input_port(triage):
    triage.edges.append(wire("wx", "r_fast", "n_ag", "brain"))
    assert "E002" in codes(triage)


def test_parallel_writers_to_replace_channel(triage):
    # classify fans out to two set nodes writing the same 'replace' channel in one super-step
    triage.nodes += [
        Node(id="n_a", type="core.set", name="set_a", config={"values": {"summary": "a"}}),
        Node(id="n_b", type="core.set", name="set_b", config={"values": {"summary": "b"}}),
    ]
    triage.edges += [
        flow("x1", "START", "n_a"),
        flow("x2", "START", "n_b"),
        flow("x3", "n_a", "END"),
        flow("x4", "n_b", "END"),
    ]
    assert "E020" in codes(triage)
    triage.state.channel("summary").reducer = "append"  # type: ignore[union-attr]
    assert "E020" not in codes(triage)


def test_writes_and_reads_unknown_channel(triage):
    triage.require_node("n_esc").config["values"] = {"nope": "x"}
    triage.require_node("n_cls").config["prompt"] = "Classify {{ state.missing }}"
    assert {"E021", "E023"} <= set(codes(triage))


def test_an_optional_channel_field_cleared_to_empty_is_not_an_unknown_channel(triage):
    """E-4: clearing an optional output such as a guard's `flag_output` gave "refers to unknown state channel ''"."""
    triage.nodes.append(
        Node(id="n_g", type="guard.pii", name="pii", config={"input": "messages", "flag_output": "", "output": ""})
    )
    triage.edges = [e for e in triage.edges if e.id != "e1"] + [flow("g1", "START", "n_g"), flow("g2", "n_g", "n_cls")]
    assert "E021" not in codes(triage)
    triage.require_node("n_cls").config["output"] = ""  # a required one still is
    assert "E021" in codes(triage)


def test_prose_and_method_calls_are_not_channel_reads(triage):
    """E-4: a prompt saying "state.get is not a field" gave "reads unknown state channel 'get'"."""
    triage.require_node("n_ag").config["system_prompt"] = "Remember: state.get is not a field. Use state.nothing."
    triage.require_node("n_cls").config["prompt"] = "Classify {{ state.get('ticket') }} ({{ state.ticket }})"
    assert "E023" not in codes(triage)
    triage.require_node("n_cls").config["prompt"] = "Classify {{ state.ticket }} {% if state.missing %}!{% endif %}"
    triage.require_node("n_rt").config["cases"][0]["when"] = 'state.ghost == "high"'  # an expression: all of it
    unknown = [d.message for d in validate(triage) if d.code == "E023"]
    assert len(unknown) == 2 and "'missing'" in unknown[0] + unknown[1] and "'ghost'" in unknown[0] + unknown[1]


def test_settings_reference_unknown_channel(triage):
    triage.settings.output_channels = ["urgency", "ghost"]
    assert "E021" in codes(triage)


def test_model_without_tool_calling(triage):
    triage.resource("r_smart").config["model"] = "fake:no-tools"  # type: ignore[union-attr]
    assert "E030" in codes(triage)


def test_duplicate_tool_wiring(triage):
    triage.edges.append(wire("wx", "r_send", "n_ag", "tools"))
    assert "E031" in codes(triage)


def test_approval_for_unwired_tool(triage):
    triage.require_node("n_ag").config["approve_tools"] = ["delete_everything"]
    assert "E033" in codes(triage)


def test_secret_literal(triage):
    triage.resource("r_fast").config["base_url"] = "https://x.example/?key=sk-proj-abcdefghijklmnopqrstuvwx"  # type: ignore[union-attr]
    assert "E050" in codes(triage)


def test_secret_reference_is_fine(triage):
    triage.resource("r_fast").config["api_key"] = {"$secret": "OPENAI_API_KEY"}  # type: ignore[union-attr]
    assert codes(triage) == []


def test_import_path_outside_workspace(triage):
    triage.resource("r_send").config["import_path"] = "os:system"  # type: ignore[union-attr]
    assert "E080" in codes(triage)


def test_local_mcp_needs_admin(triage):
    from agentcanvas.registry import NodeManifest, default_registry

    reg = default_registry().with_manifests(
        [
            NodeManifest(
                type="mcp.server",
                kind="resource",
                label="MCP",
                category="Tools",
                outputs=[{"name": "tools", "type": "Tool"}],
            )
        ]  # type: ignore[list-item]
    )
    triage.resources.append(
        Resource(
            id="r_mcp", type="mcp.server", name="local_fs", config={"transport": "stdio", "command": "./server.py"}
        )
    )
    assert "E042" in codes(triage, registry=reg)
    assert "E042" not in codes(triage, registry=reg, allow_local_mcp=True)


def test_hosted_edition_forbids_host_execution(triage):
    from agentcanvas.registry import NodeManifest, default_registry

    reg = default_registry().with_manifests(
        [
            NodeManifest(
                type="backend.local_shell",
                kind="resource",
                label="Local shell",
                category="Backends",
                outputs=[{"name": "backend", "type": "Backend"}],
                hosted_forbidden=True,
            )
        ]  # type: ignore[list-item]
    )
    triage.resources.append(Resource(id="r_sh", type="backend.local_shell", name="shell"))
    assert "E041" not in codes(triage, registry=reg)
    assert "E041" in codes(triage, registry=reg, edition="hosted")


def test_interrupting_node_with_external_write(triage):
    from agentcanvas.registry import NodeManifest, default_registry

    reg = default_registry().with_manifests(
        [
            NodeManifest(
                type="acme.approve_and_send",
                kind="runtime",
                label="Approve & send",
                category="Custom",
                interrupts=True,
                side_effects=["message_send"],
            )
        ]
    )
    triage.require_node("n_ok").type = "acme.approve_and_send"
    assert "E070" in codes(triage, registry=reg)


def test_loop_without_router(triage):
    triage.edges.append(flow("loop", "n_ok", "n_esc"))
    assert "W001" in codes(triage)


def test_loop_through_router_is_fine(triage):
    triage.edges = [e for e in triage.edges if e.id != "e6"] + [flow("loop", "n_ok", "n_cls")]
    assert "W001" not in codes(triage)


def test_private_channel_written_never_read(triage):
    triage.state.channel("approved").io = "private"  # type: ignore[union-attr]
    assert "W003" in codes(triage)


def test_model_not_in_catalog(triage):
    triage.resource("r_fast").config["model"] = "someprovider:brand-new"  # type: ignore[union-attr]
    assert "W010" in codes(triage)


def test_a_local_servers_model_is_not_reported_as_missing_from_the_catalog(triage):
    """A local server (llama.cpp, Ollama…) or an OpenAI-compatible API serves whatever model it loaded: W010 told
    every such workflow to "double-check the spelling"."""
    r = triage.resource("r_fast")
    for model in ("llamacpp:Qwen4 35B A3B GSQ-RCO", "ollama:my-finetune", "openai_compatible:some-model"):
        r.config.update(model=model, base_url="http://localhost:2001/v1")  # type: ignore[union-attr]
        assert "W010" not in codes(triage), model


def test_error_route_must_be_node(triage):
    triage.require_node("n_cls").policies = NodePolicies(error_route="n_nowhere")
    assert "E003" in codes(triage)


def test_delta_storage_requires_batch_safe_reducer():
    with pytest.raises(ValueError, match="ADR 0016"):
        Channel(name="notes", reducer="replace", storage="delta")
    assert Channel(name="messages", reducer="add_messages", storage="delta").storage == "delta"


def test_ir_1_0_documents_are_upgraded(triage):
    doc = triage.model_dump(mode="json")
    doc["ir_version"] = "1.0"
    assert Workflow.model_validate(doc).ir_version == "1.3"


def test_a_loop_through_a_map_has_an_exit():
    """E-4: a map leaves the loop by its `empty` output (Finish when it is not connected), like a router's path."""
    wf = Workflow(
        id="wf_map_loop",
        name="map_loop",
        nodes=[
            Node(id="n_plan", type="core.set", name="plan", config={"values": {"note": "{{ state.notes | length }}"}}),
            Node(id="n_map", type="core.map", name="each_topic", config={"items": "topics", "item": "topic"}),
            Node(id="n_work", type="core.set", name="work", config={"values": {"notes": "{{ state.topic }}"}}),
        ],
        edges=[
            flow("e1", "START", "n_plan"),
            flow("e2", "n_plan", "n_map"),
            flow("e3", "n_map", "n_work", port="each"),
            flow("e4", "n_work", "n_plan"),
            flow("e5", "n_map", "END", port="empty"),
        ],
        state={
            "channels": [
                {"name": "topics", "type": {"type": "array"}},
                {"name": "topic"},
                {"name": "notes", "type": {"type": "array"}, "reducer": "append"},
                {"name": "note"},
            ]
        },
    )  # type: ignore[arg-type]
    assert "W001" not in codes(wf) and not [d for d in validate(wf) if d.severity == "error"]


def _chain(n, framework="langchain", limit=50):
    ids = ["START", *(f"n{i}" for i in range(n)), "END"]
    return Workflow(
        id="wf_chain", name="chain", framework=framework, settings=WorkflowSettings(recursion_limit=limit),
        nodes=[Node(id=i, type="core.set", name=i, config={"values": {"note": "x"}}) for i in ids[1:-1]],
        edges=[flow(f"e{i}", a, b) for i, (a, b) in enumerate(pairwise(ids))],
        state=StateSchema(channels=[Channel(name="note")]),
    )  # fmt: skip


@pytest.mark.parametrize(
    ("n", "framework", "warned"),
    # LangGraph's own count includes the round that finds nothing left to run: 50 steps already stop at 50
    [(49, "langchain", False), (50, "langchain", True), (50, "openai_agents", False), (51, "openai_agents", True),
     (60, "crewai", False)],
)  # fmt: skip
def test_a_path_longer_than_the_recursion_limit(n, framework, warned):
    """T2-7: a straight chain of 60 steps always stopped at the default limit of 50, under "No problems"."""
    found = [d for d in validate(_chain(n, framework)) if d.code == "W031"]
    assert bool(found) == warned
    if warned:
        assert f"is {n} steps" in found[0].message and "recursion limit of 50" in found[0].message


def test_the_recursion_limit_counts_the_longest_way_and_no_loop():
    wf = _chain(1200, limit=1201)  # deeper than Python's own recursion limit
    assert "W031" not in codes(wf)
    wf = _chain(10, limit=8)
    wf.edges += [flow("skip", "n0", "n9"), flow("back", "n5", "n2")]
    (found,) = [d for d in validate(wf) if d.code == "W031"]
    assert found.hint and found.hint.startswith("set the recursion limit to 11 or more")


def test_the_servers_step_limit_counts_too():
    """The server stops a run at the lower of the two limits; "No problems" was said of one that could not end."""
    wf = _chain(20)  # its own limit: 50
    (found,) = [d for d in validate(wf, max_steps=10) if d.code == "W031"]
    assert "this server lets no run take more than 10 steps" in found.message
    assert "21 or more (AGENTCANVAS_RECURSION_LIMIT)" in (found.hint or "")  # raising the workflow's own is no help
    assert not [d for d in validate(wf, max_steps=21) if d.code == "W031"]
    (own,) = [d for d in validate(_chain(20, limit=15), max_steps=30) if d.code == "W031"]
    assert "recursion limit of 15" in own.message
    outer = _chain(1)
    outer.nodes = [Node(id="n0", type="core.subgraph", name="n0",
                        config={"workflow": wf.model_dump(mode="json", by_alias=True)})]  # fmt: skip
    assert [d.code for d in validate(outer, max_steps=10) if "W031" in d.message] == ["W018"]


async def test_the_editor_knows_the_servers_step_limit(app, api_client):
    app.state.settings.recursion_limit = 1
    made = await api_client.post("/v1/projects/prj_default/workflows", json={"name": "B", "template": "blog_writer"})
    assert "W031" in {d["code"] for d in made.json()["diagnostics"]}


def test_steps_inside_a_subgraph_count_against_the_outer_limit():
    outer = _chain(1, limit=100)
    outer.nodes = [Node(id="n0", type="core.subgraph", name="n0",
                        config={"workflow": _chain(60).model_dump(mode="json", by_alias=True)})]  # fmt: skip
    assert not [d for d in validate(outer) if "W031" in d.message]
    outer.settings.recursion_limit = 50
    assert [d.code for d in validate(outer) if "W031" in d.message] == ["W018"]


def test_validation_of_200_nodes_is_fast():
    """NFR-01: validation < 150 ms for 200 nodes."""
    nodes, edges, resources = (
        [],
        [],
        [Resource(id="r_m", type="model.chat", name="m", config={"model": "fake:scripted"})],
    )
    prev = "START"
    for i in range(200):
        nid = f"n_{i}"
        if i % 2:
            nodes.append(
                Node(id=nid, type="core.llm", name=f"llm_{i}", config={"prompt": "{{ state.a }}", "output": "b"})
            )
            edges.append(wire(f"w_{i}", "r_m", nid, "model"))
        else:
            nodes.append(Node(id=nid, type="core.set", name=f"set_{i}", config={"values": {"a": "{{ state.b }}"}}))
        edges.append(flow(f"e_{i}", prev, nid))
        prev = nid
    edges.append(flow("e_end", prev, "END"))
    wf = Workflow(
        id="wf_big",
        name="big",
        nodes=nodes,
        edges=edges,
        resources=resources,
        state={"channels": [{"name": "a"}, {"name": "b"}]},
    )  # type: ignore[arg-type]
    validate(wf)  # warm caches (compiled schemas, CEL)
    start = time.perf_counter()
    diags = validate(wf)
    elapsed = time.perf_counter() - start
    assert [d for d in diags if d.severity == "error"] == []
    assert elapsed < 0.15, f"validation took {elapsed * 1000:.0f} ms"


def test_names_and_secrets_that_exports_could_not_use(triage):
    """Milestone review: resources become Python variables and secret names shell variables in exports."""
    triage.resource("r_fast").name = "class"  # type: ignore[union-attr]
    assert "E007" in codes(triage)
    triage.resource("r_fast").name = "builder"  # type: ignore[union-attr]
    assert "E007" in codes(triage)
    triage.resource("r_fast").name = "fast"  # type: ignore[union-attr]
    assert "E007" not in codes(triage)
    triage.resource("r_fast").config["api_key"] = {"$secret": "K$(touch /tmp/p)"}  # type: ignore[union-attr]
    assert "E051" in codes(triage)
    triage.resource("r_fast").config["api_key"] = {"$secret": "OPENAI_API_KEY"}  # type: ignore[union-attr]
    assert "E051" not in codes(triage)


def test_hosted_edition_keeps_tools_off_private_networks(triage):
    triage.resources.append(
        Resource(
            id="r_web",
            type="tool.http",
            name="web",
            config={"url": "https://x.example", "allowed_domains": ["x.example"], "allow_private_network": True},
        )
    )
    assert "E043" in codes(triage, edition="hosted")
    assert "E043" not in codes(triage)


def test_a_prompt_that_passes_no_data_is_warned_about(triage):
    """ "Write a polite complaint reply" sent every customer the same letter: the AI never saw the message."""

    def warned() -> list[str]:
        return [d.node_id or "" for d in validate(triage) if d.code == "W035"]

    assert not warned()
    step = next(n for n in triage.nodes if n.type == "core.llm")
    step.config["prompt"] = "Write a polite complaint reply"
    assert warned() == [step.id]
    step.config["prompt"] = "Reply politely to {{ state.message }}"
    assert not warned()
    step.config["prompt"] = "Tell me a joke"
    for c in triage.state.channels:
        c.io = "out"
    assert not warned()  # the run is started with nothing: there is no data to pass on


def test_reading_a_field_of_an_ask_ai_answer_is_warned_about(triage):
    """A Copilot built "score the lead as JSON", then a path on `state.score.tier`: its run failed there."""

    def warned() -> list[str]:
        return [d.node_id or "" for d in validate(triage) if d.code == "W036"]

    step = next(n for n in triage.nodes if n.type == "core.llm")
    later = next(n for n in triage.nodes if n.type == "core.router")
    name = step.config["output"]
    for whole in (f"state.{name}", f'state.{name}.contains("hot")', f"state.{name}2.tier"):
        later.config["cases"][0]["when"] = whole
        assert not warned(), whole
    for part in (f'state.{name}.tier == "hot"', f"state.{name}[0]"):
        later.config["cases"][0]["when"] = part
        assert warned() == [step.id], part


MAIL = {"to": "a@example.com", "subject": "s", "body": "b", "output": "email_result"}


def test_a_send_step_whose_failure_nobody_sees_is_warned_about(triage):
    """A reply with no address was "sent": the step went on, and the run succeeded."""
    from agentcanvas.ir.models import Channel, Node

    triage.state.channels.append(Channel(name="email_result"))
    mail = Node(id="n_mail", type="action.email", name="send", config=dict(MAIL))
    triage.nodes.append(mail)

    def warned() -> list[str]:
        return [d.node_id or "" for d in validate(triage) if d.code == "W037"]

    assert not warned()  # it stops the run
    mail.config["on_error"] = "continue"
    assert warned() == ["n_mail"]
    router = next(n for n in triage.nodes if n.type == "core.router")
    router.config["cases"][0]["when"] = "state.email_result.ok == true"
    assert not warned()


def test_a_step_that_acts_whatever_the_person_decides_is_an_error(triage):
    """The Copilot built write -> approve -> send: Reject was pressed twice, and both e-mails arrived."""
    from agentcanvas.validation import build_errors

    names = ("draft", "approved", "email_result")
    ask = Node(id="n_ok", type="core.approval", name="ask", config={"show": "draft", "output": "approved"})
    mail = Node(id="n_mail", type="action.email", name="send", config=dict(MAIL))
    path = Node(id="n_path", type="core.router", name="path", config={
        "cases": [{"name": "yes", "when": "state.approved == true"}], "default": "no"})  # fmt: skip
    wf = triage.model_copy(update={
        "state": StateSchema(channels=[Channel(name=n) for n in names]), "resources": [], "nodes": [ask, mail],
        "edges": [flow("e1", "START", "n_ok"), flow("e2", "n_ok", "n_mail"), flow("e3", "n_mail", "END")],
    })  # fmt: skip

    def found() -> list:
        return [d for d in validate(wf) if d.code == "E135"]

    assert [d.node_id for d in found()] == ["n_mail"] and "'send' runs even when the person rejects" in found()[
        0
    ].message
    assert "E135" not in {d.code for d in build_errors(validate(wf))}  # a published version keeps running
    mail.config["body"] = "{{ state.approved }}"  # it tells somebody what was decided
    assert not found()
    mail.config["body"] = "b"
    app = {"connector": "slack", "action": "post_message", "arguments": {"channel": "C1", "text": "b"}}
    for asks_itself in (False, True):
        config = {**app, "approve": asks_itself}
        wf.nodes = [ask, Node(id="n_mail", type="connector.action", name="send", config=config)]
        assert bool(found()) is not asks_itself
    wf.nodes = [ask, path, mail]
    wf.edges = [flow("e1", "START", "n_ok"), flow("e2", "n_ok", "n_path"), flow("e3", "n_path", "n_mail", "yes"),
                flow("e4", "n_path", "END", "no"), flow("e5", "n_mail", "END")]  # fmt: skip
    assert not found()
    path.config["cases"][0]["when"] = 'state.draft == ""'  # a path that looks at something else
    assert [d.node_id for d in found()] == ["n_mail"]
    code = Node(id="n_path", type="core.script", name="path", config={"import_path": "scripts.x:run"})
    wf.nodes = [ask, code, mail]  # its code gets the whole state: it may look
    wf.edges = [flow("e1", "START", "n_ok"), flow("e2", "n_ok", "n_path"), flow("e3", "n_path", "n_mail")]
    assert not found()


@pytest.mark.parametrize("when", ['state.priority.toLowerCase() == "high"', "len(state.message) > 3", "today() > 1"])
def test_a_condition_with_a_function_there_is_not_is_an_error(triage, when):
    """It said "No problems", and every run failed there."""
    router = next(n for n in triage.nodes if n.type == "core.router")
    router.config["cases"][0]["when"] = when
    assert [d.message for d in validate(triage) if d.code == "E013" and "conditions have no" in d.message]
    for fine in ('state.message.matches("(?i)high")', "size(state.message) > 3", "[1, 2].exists(x, x > 1)",
                 "has(state.message)", 'state.message.startsWith("a")', 'duration("1h") > duration("1m")'):  # fmt: skip
        router.config["cases"][0]["when"] = fine
        assert "E013" not in codes(triage), fine


@pytest.mark.parametrize("text", ["{{ state.message|date('%d') }}", "{{ now() }}", "{{ state.message.toUpperCase() }}",
                                  "{% if state.message is empty %}x{% endif %}"])  # fmt: skip
def test_a_template_with_a_filter_or_function_there_is_not_is_an_error(triage, text):
    step = next(n for n in triage.nodes if n.type == "core.llm")
    step.config["prompt"] = "{{ state.message }}" + text
    assert [d.message for d in validate(triage) if d.code == "E014" and "templates have no" in d.message]
    for fine in ("{{ state.message.upper()|title }}", "{% for x in range(3) %}{{ loop.index }}{{ x }}{% endfor %}",
                 "{% macro m(x) %}{{ x }}{% endmacro %}{{ m(1) }}", "{{ state.message is defined }}",
                 "{% for x in state.message %}{{ loop.cycle('a', 'b') }}{% endfor %}"):  # fmt: skip
        step.config["prompt"] = "{{ state.message }}" + fine
        assert "E014" not in codes(triage), fine
