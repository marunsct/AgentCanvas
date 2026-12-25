"""The generated API clients (DEV-6a, scripts/gen_clients.py): committed as generated from the committed OpenAPI
document, complete, and named plainly. A change to the API that runs `make schema` but not `make clients` fails here."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
from test_api_conventions import KEYED, creating

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gen_clients.py"
spec = importlib.util.spec_from_file_location("gen_clients", SCRIPT)
assert spec and spec.loader
gen = importlib.util.module_from_spec(spec)
sys.modules["gen_clients"] = gen
spec.loader.exec_module(gen)

FIX = "regenerate with `make clients` (apps/api/scripts/gen_clients.py) and commit packages/client-*"


@pytest.fixture(scope="module")
def doc() -> dict:
    return json.loads(gen.OPENAPI.read_text())


def test_the_committed_clients_are_generated_from_the_committed_document(doc):
    assert not gen.stale(gen.render(doc)), f"{gen.stale(gen.render(doc))}: {FIX}"


def test_a_changed_document_makes_the_clients_stale(doc):
    """The check above is not vacuous: a new route, or a changed model, gives other files."""
    changed = copy.deepcopy(doc)
    changed["paths"]["/v1/brand-new"] = {
        "get": {"operationId": "brand_new_v1_brand_new_get", "summary": "Brand New", "tags": ["x"],
                "responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {}}}}}}
    }  # fmt: skip
    changed["components"]["schemas"]["WorkflowOut"]["properties"]["brand_new"] = {"type": "string"}
    stale = gen.stale(gen.render(changed))
    assert {
        "packages/client-python/agentcanvas_client/_sync.py",
        "packages/client-python/agentcanvas_client/_async.py",
        "packages/client-python/agentcanvas_client/models.py",
        "packages/client-ts/src/client.ts",
        "packages/client-ts/src/schema.ts",
    } <= set(stale)


def test_generating_twice_gives_the_same_files(doc):
    assert gen.render(copy.deepcopy(doc)) == gen.render(doc)
    shuffled = {**doc, "paths": dict(reversed(list(doc["paths"].items())))}
    assert gen.render(shuffled) == gen.render(doc), "the files depend on the document's order"


def test_every_operation_is_a_method_and_every_model_a_type(doc):
    ops = gen.operations(doc)
    count = sum(1 for item in doc["paths"].values() for op in item.values() if isinstance(op, dict))
    assert len(ops) == count
    files = gen.render(doc)
    sync = files[gen.PY_DIR / "agentcanvas_client" / "_sync.py"]
    ts = files[gen.TS_DIR / "src" / "client.ts"]
    for o in ops:
        assert f"    def {o.name}(self" in sync, o.name
        assert f"  {gen.camel(o.name)}(" in ts, o.name
    models = files[gen.PY_DIR / "agentcanvas_client" / "models.py"]
    schema = files[gen.TS_DIR / "src" / "schema.ts"]
    for name in gen.type_names(doc["components"]["schemas"]).values():
        assert f"class {name}(TypedDict)" in models or f"\n{name} = " in models, name
        assert f"export interface {name} " in schema or f"export type {name} = " in schema, name


def test_path_arguments_come_in_the_order_of_the_address(doc):
    """Over the whole document, in both clients: the arguments are strings, so a swap would be a silent 404."""
    files = gen.render(doc)
    texts = {
        "python": files[gen.PY_DIR / "agentcanvas_client" / "_sync.py"],
        "python async": files[gen.PY_DIR / "agentcanvas_client" / "_async.py"],
        "typescript": files[gen.TS_DIR / "src" / "client.ts"],
    }
    checked = 0
    for o in gen.operations(doc):
        wire = re.findall(r"{(\w+)}", o.path)
        assert [p.wire for p in o.where("path")] == wire, f"{o.method} {o.path}"
        if len(wire) < 2:
            continue
        for client, text in texts.items():
            ts = client == "typescript"
            name = gen.camel(o.name) if ts else o.name
            head = re.search(rf"^  {name}\((.*)$" if ts else rf"^    (?:async )?def {name}\(self, (.*)$", text, re.M)
            assert head, (client, name)
            want = [gen.camel(gen.py_ident(w).rstrip("_")) if ts else gen.py_ident(w) for w in wire]
            got = [a.split(":")[0].strip() for a in head[1].split(",")[: len(wire)]]
            assert got == want, f"{client}: {name}({', '.join(got)}) for {o.path}"
            checked += 1
    assert checked > 100


def test_module_qualified_models_get_plain_names(doc):
    names = gen.type_names(doc["components"]["schemas"])
    assert names["agentcanvas__api__v1__datasets__PushIn"] == "DatasetsPushIn"
    assert names["agentcanvas__api__v1__gitsync__PushIn"] == "GitsyncPushIn"
    assert names["agentcanvas__evaluation__ToolCall"] == "EvaluationToolCall"
    assert names["ag_ui___generated__models__ToolCall"] == "AgUiToolCall"
    assert names["ToolCall-Output"] == "ToolCallOutput"
    assert all(n.isidentifier() and "__" not in n for n in names.values())


def test_a_name_clash_stops_the_generator(doc):
    clash = copy.deepcopy(doc)
    clash["components"]["schemas"]["DatasetsPushIn"] = {"type": "object", "properties": {}}
    with pytest.raises(gen.GenerationError, match="DatasetsPushIn"):
        gen.render(clash)
    twin = copy.deepcopy(doc)
    twin["paths"]["/v1/other/{wf_id}"] = {"get": {**doc["paths"]["/v1/workflows/{wf_id}"]["get"]}}
    twin["paths"]["/v1/other/{wf_id}"]["get"]["operationId"] = "get_workflow_v1_other__wf_id__get"
    with pytest.raises(gen.GenerationError, match="get_workflow"):
        gen.render(twin)


def test_the_requests_that_start_or_release_send_an_idempotency_key(doc):
    keyed = {(o.method, o.path) for o in gen.operations(doc) if o.keyed}
    assert keyed == KEYED | creating(doc)


def test_the_streaming_routes_answer_event_streams(doc):
    streams = {(o.method, o.path) for o in gen.operations(doc) if o.stream}
    assert streams == set(gen.STREAMS)
    # FastAPI does not say which routes stream: a new `.../stream` route goes in gen_clients.STREAMS
    named = {(m, p) for p, item in doc["paths"].items() for m in item if p.endswith("/stream")}
    assert named <= streams, f"add to STREAMS in scripts/gen_clients.py: {sorted(named - streams)}"
