"""Export lowering: business app blocks turned into blocks every export already understands, before any framework
writes code. An exported project has no AgentCanvas server, so no connector framework, no connections and no token
renewal; what it can carry is a plain web request.

* A `connector.app` block becomes one web API tool (`tool.http`) per action, wired where the block was, named as the
  model saw the action (`<block>_<action>`). Actions that ask a person first are added to each agent's list of tools
  that need approval, so the export keeps the pause.
* A `connector.action` step becomes a remote tool step (`agent.mcp`, which calls one wired tool with templated
  arguments) with its own web API tool.

Each tool signs its requests with one project secret per app, `CONNECTOR_<APP>_AUTHORIZATION`, holding the whole
value of the header (`Bearer <token>`, `Basic <base64>` or the key with its prefix): the export's `.env.example`
lists it. What the export cannot carry (renewing tokens, acting as the person who started the run, actions built or
signed by AgentCanvas code, later pages of a list, a body shaped differently from the arguments) is written to
`GAPS.md` (`gaps`), and an action that cannot be sent at all is left out.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlencode

from agentcanvas.connectors import blocks, hooks, own
from agentcanvas.connectors.manifest import Action, Manifest, builtin
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow

GAPS = "connector_gaps"  # the workflow's metadata key holding what the export leaves out
APPROVING = ("core.agent", "agent.deep", "agent.subagent")  # blocks with a list of tools that need approval
_ARG = re.compile(r"\{\{\s*args\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_ONLY_ARG = re.compile(r"^\s*\{\{\s*args\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}\s*$")
HOST = re.compile(r"[A-Za-z0-9.-]+")
_PARAM = re.compile(r"\{\{\s*params\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def secret_name(connector_id: str) -> str:
    return f"CONNECTOR_{connector_id.upper()}_AUTHORIZATION"


def has_blocks(doc: Any) -> bool:
    """Whether a workflow (or its IR as a dict), its subgraphs included, has business app blocks."""
    if isinstance(doc, Workflow):
        doc = doc.model_dump(mode="json")
    if isinstance(doc, dict):
        if doc.get("type") in blocks.TYPES:
            return True
        return any(has_blocks(v) for v in doc.values())
    if isinstance(doc, list):
        return any(has_blocks(v) for v in doc)
    return False


def gaps(wf: Workflow) -> list[str]:
    """What lowering left out of `wf` (lines for `GAPS.md`)."""
    found = wf.metadata.get(GAPS)
    return [str(g) for g in found] if isinstance(found, list) else []


def lower(wf: Workflow, params: dict[str, dict[str, str]] | None = None) -> Workflow:
    """`wf` with its business app blocks (subgraphs included) as web API tools and tool steps. `params`: each app's
    settings in the organisation (a subdomain), by app id; a missing one stays a visible `<name>` in the address."""
    if not has_blocks(wf):
        return wf
    notes: list[str] = []
    doc = _lower_doc(wf.model_dump(mode="json"), params or {}, notes)
    doc.setdefault("metadata", {})[GAPS] = list(dict.fromkeys([*gaps(wf), *notes]))
    return Workflow.model_validate(doc)


# ------------------------------------------------------------------------------------------------ workflow ----
def _lower_doc(doc: dict[str, Any], params: dict[str, dict[str, str]], notes: list[str]) -> dict[str, Any]:
    doc = dict(doc)
    nodes = [dict(n) for n in doc.get("nodes") or []]
    resources = [dict(r) for r in doc.get("resources") or []]
    edges = [dict(e) for e in doc.get("edges") or []]
    taken = {str(x.get("name")) for x in [*nodes, *resources]}
    by_id = {str(x.get("id")): x for x in [*nodes, *resources]}
    for n in nodes:  # inner workflows first: a subgraph's own blocks
        if n.get("type") == "core.subgraph" and isinstance((n.get("config") or {}).get("workflow"), dict):
            inner = n["config"]["workflow"]
            if has_blocks(inner):
                n["config"] = {**n["config"], "workflow": _lower_doc(inner, params, notes)}
    for r in [r for r in resources if r.get("type") == blocks.APP]:
        resources.remove(r)
        out_edges = [e for e in edges if e.get("kind") == "wiring" and (e.get("source") or {}).get("node") == r["id"]]
        edges = [e for e in edges if e not in out_edges]
        cfg = dict(r.get("config") or {})
        m = blocks.manifest_of(cfg.get("connector"))
        if m is None:
            notes.append(f"'{r['name']}' uses the business app '{cfg.get('connector')}', which was left out, so no "
                         f"agent can use it there: {own.why_not(cfg.get('connector'))}.")  # fmt: skip
            continue
        _note_app(m, notes)
        ask = set(blocks.approval_names(r["name"], cfg))
        for spec in blocks.tool_specs(r["name"], cfg, m):
            act = m.action(spec.action)
            assert act is not None
            http = _http_config(m, act, params.get(m.id, {}), notes, where=f"'{r['name']}'")
            if http is None:
                continue
            name = _unique(spec.name, taken)
            rid = f"{r['id']}__{act.name}"
            resources.append({"id": rid, "type": "tool.http", "name": name, "label": f"{m.title}: {act.title}",
                              "config": http})  # fmt: skip
            for e in out_edges:
                edges.append({**e, "id": f"{e['id']}__{act.name}", "source": {**e["source"], "node": rid}})
                target = by_id.get(str((e.get("target") or {}).get("node")))
                if spec.name in ask and target is not None and target.get("type") in APPROVING:
                    tcfg = target["config"] = dict(target.get("config") or {})
                    tcfg["approve_tools"] = [*(tcfg.get("approve_tools") or []), name]
    for i, n in enumerate(nodes):
        if n.get("type") == blocks.STEP:
            nodes[i], extra = _lower_step(n, params, notes, taken)
            if extra is not None:
                resources.append(extra)
                edges.append({"id": f"{n['id']}__wire", "kind": "wiring", "source": {"node": extra["id"]},
                              "target": {"node": n["id"], "port": "tools"}})  # fmt: skip
    doc.update(nodes=nodes, resources=resources, edges=edges)
    return doc


def _lower_step(
    n: dict[str, Any], params: dict[str, dict[str, str]], notes: list[str], taken: set[str]
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    cfg = dict(n.get("config") or {})
    if not isinstance(cfg.get("arguments") or {}, dict):
        raise InvalidInput(f"'{n['name']}' needs its fields as names and values (`arguments`)")
    m = blocks.manifest_of(cfg.get("connector"))
    act = m.action(str(cfg.get("action") or "")) if m else None
    http = None
    if m is not None and act is not None:
        _note_app(m, notes)
        http = _http_config(m, act, params.get(m.id, {}), notes, where=f"'{n['name']}'")
    if http is None or m is None or act is None:
        what = f"{cfg.get('connector')}.{cfg.get('action')}"
        why = f" ({own.why_not(cfg.get('connector'))})" if m is None else ""
        if not cfg.get("output"):
            raise InvalidInput(f"'{n['name']}' does {what}, which an export cannot send{why}: remove the step (or give "
                               "it a field to save the answer in, to export it as a step that says so)")  # fmt: skip
        notes.append(f"'{n['name']}' ({what}) is not exported{why}: the step only writes a note in '{cfg['output']}'.")
        note = f"'{n['name']}' was not exported: see GAPS.md"
        return {**n, "type": "core.set", "config": {"values": {cfg["output"]: note}}}, None
    tool = _unique(f"{n['name']}_{act.name}", taken)
    resource = {"id": f"{n['id']}__tool", "type": "tool.http", "name": tool, "label": f"{m.title}: {act.title}",
                "config": http}  # fmt: skip
    step = {
        "tool": tool, "arguments": dict(cfg.get("arguments") or {}), "output": cfg.get("output") or "messages",
        "approve": bool(cfg.get("approve", False)),
    }  # fmt: skip
    if not cfg.get("output"):
        notes.append(f"'{n['name']}' saves the app's answer nowhere on the canvas; the export adds it to the chat.")
    if any(_types(p) & {"integer", "number", "boolean", "array", "object"}
           for p in ((act.input_schema or {}).get("properties") or {}).values()):  # fmt: skip
        notes.append(f"'{n['name']}' sends its fields as text in the export; {m.title} may want numbers or lists "
                     "where the canvas turned the text into them.")  # fmt: skip
    return {**n, "type": "agent.mcp", "config": step}, resource


def _types(prop: Any) -> set[str]:
    t = prop.get("type") if isinstance(prop, dict) else None
    return set(t) if isinstance(t, list) else {str(t)}


def _unique(name: str, taken: set[str]) -> str:
    out, i = name, 2
    while out in taken:
        out, i = f"{name}_{i}", i + 1
    taken.add(out)
    return out


# --------------------------------------------------------------------------------------------- one action ----
def _note_app(m: Manifest, notes: list[str]) -> None:
    secret = secret_name(m.id)
    how = {"oauth2": "Bearer <token>", "api_key": f"{getattr(m.auth, 'prefix', '')}<key>",
           "basic": "Basic <base64 of user:password>"}[m.auth.type]  # fmt: skip
    line = (f"{m.title}: the export signs every request with the project secret {secret} (its whole value, e.g. "
            f"`{how}`). It acts as that one account, never as the person who started the run")  # fmt: skip
    line += ", and it never renews the token: replace it before it expires." if m.auth.type == "oauth2" else "."
    notes.append(line)
    if m.id not in builtin():
        notes.append(f"{m.title} is your organisation's own connector: the export holds the requests of the actions "
                     "it uses as they were when it was made. Export again after the connector changes.")  # fmt: skip
    if any(a.output.path or a.output.fields for a in m.actions):
        notes.append(f"{m.title}: the exported tools pass the app's whole answer on (cut to its length limit), not "
                     "only the parts the canvas keeps.")  # fmt: skip
    if m.error_ok_path:
        notes.append(f"{m.title} reports some failures inside a successful answer ({m.error_ok_path}: false); the "
                     "exported tools pass that answer on as it is.")  # fmt: skip


def _params(text: str, given: dict[str, str]) -> str:
    return _PARAM.sub(lambda mt: given.get(mt.group(1)) or f"<{mt.group(1)}>", text)


def _quoted_arg(name: str, *, slash: bool) -> str:
    out = f'{{{{ args.get("{name}", "") | urlencode'
    return out + (' | replace("/", "%2F") }}' if slash else " }}")


def _http_config(
    m: Manifest, act: Action, given: dict[str, str], notes: list[str], *, where: str
) -> dict[str, Any] | None:
    """The `tool.http` settings of one action, or None (with a note) when a plain request cannot do it."""
    label = f"{where}: {m.title} '{act.title}'"
    if act.name in hooks.built(m):
        notes.append(f"{label} is built or signed by AgentCanvas code, which an export cannot carry: left out.")
        return None
    if act.lookup is not None:
        notes.append(f"{label} asks {m.title} for something first, which one web request cannot: left out.")
        return None
    if "connection." in str(act.request.model_dump()):
        notes.append(f"{label} needs what AgentCanvas finds when you connect (e.g. which site), which an export "
                     "cannot look up: left out.")  # fmt: skip
        return None
    if act.name in hooks.shaped(m):
        notes.append(f"{label} returns {m.title}'s raw answer in the export, not the tidied one AgentCanvas gives.")
    if m.auth.type == "api_key" and m.auth.query:
        notes.append(f"{label} sends its key in the address, which an export keeps out of its code: left out.")
        return None
    req = act.request
    if req.graphql is not None:
        notes.append(f"{label} is a GraphQL request, which a web API tool cannot send: left out.")
        return None
    props = (act.input_schema or {}).get("properties") or {}
    required = set((act.input_schema or {}).get("required") or [])
    address = (
        _params(req.url, given) if req.url else _params(m.base_url, given).rstrip("/") + _params(req.path or "/", given)
    )
    address = _ARG.sub(lambda mt: _quoted_arg(mt.group(1), slash=True), address)
    query_args = {k: mt.group(1) for k, v in req.query.items() if isinstance(v, str) and (mt := _ONLY_ARG.match(v))}
    constants = {k: v for k, v in req.query.items() if not (isinstance(v, str) and "{{" in v)}
    send = "auto"
    if req.method in ("GET", "DELETE") and all(k == a for k, a in query_args.items()) and \
            len(query_args) == sum(1 for v in req.query.values() if isinstance(v, str) and "{{" in v):  # fmt: skip
        send = "query" if query_args else "none"
    else:
        inline = []
        for k, v in req.query.items():
            if k in query_args:
                inline.append(f"{k}={_quoted_arg(query_args[k], slash=True)}")
                if query_args[k] not in required:
                    notes.append(f"{label}: the export sends '{k}' empty when the model leaves it out.")
            elif isinstance(v, str) and "{{" in v:
                notes.append(f"{label}: the export leaves out the '{k}' value of the address.")
        if inline:
            constants_part = urlencode({k: _text(v) for k, v in constants.items()})
            address += "?" + "&".join([*inline, *([constants_part] if constants_part else [])])
            constants = {}
    if constants:
        address += ("&" if "?" in address else "?") + urlencode({k: _text(v) for k, v in constants.items()})
    if req.method not in ("GET", "DELETE"):
        send = "json" if req.body is not None else "none"
        if req.body is not None and not _plain_body(req.body, props):
            notes.append(f"{label} builds its request body from the arguments differently; the export sends the "
                         f"arguments as JSON as they are, which {m.title} may refuse.")  # fmt: skip
        elif req.body_type == "form":
            notes.append(f"{label} sends a form; the export sends JSON, which {m.title} may refuse.")
    if act.paginate is not None:
        notes.append(f"{label} reads only the first page of results in the export.")
    headers: dict[str, Any] = {k: _params(v, given) for k, v in req.headers.items() if "{{" not in _params(v, given)}
    header = m.auth.header if m.auth.type == "api_key" else "Authorization"
    headers[header] = {"$secret": secret_name(m.id)}
    hosts = sorted({_params(h, given).removeprefix("*.") for h in m.allowed_hosts})
    if "<" in address:  # a setting nobody filled in: the address stays unusable, so no key goes to a guessed host
        blank = ", ".join(dict.fromkeys(re.findall(r"<(\w+)>", address)))
        notes.append(f"{m.title} is not set up in this organisation: put your own {blank} in the export's addresses "
                     "and allowed hosts.")  # fmt: skip
    return {
        "description": f"{m.title}: {act.title}. {act.description}", "method": req.method, "url": address,
        "args_schema": act.input_schema or {"type": "object", "properties": {}}, "send_args": send,
        "headers": headers, "allowed_domains": [h for h in hosts if HOST.fullmatch(h)]
        or [re.sub(r"[<>]", "", h).replace("_", "-") for h in hosts],
    }  # fmt: skip


def _plain_body(body: Any, props: dict[str, Any]) -> bool:
    """A body that is just the arguments by their own names (what sending the arguments as JSON sends)."""
    if not isinstance(body, dict):
        return False
    for key, value in body.items():
        mt = _ONLY_ARG.match(value) if isinstance(value, str) else None
        if mt is None or mt.group(1) != key or key not in props:
            return False
    return True


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
