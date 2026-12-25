"""Generate the Python and TypeScript API clients from the OpenAPI document (DEV-6a, docs/user-guide/api.md).

    uv run python scripts/gen_clients.py          # writes packages/client-python and packages/client-ts (make clients)
    uv run python scripts/gen_clients.py --check  # exits 1 and names the files that differ, writing nothing

Reads only packages/ir-schema/openapi.json (which `make schema` writes from the app) and the standard library, so the
same document always gives the same files, on any machine and without the network. The generated files say so in
their first line; the hand-written ones next to them (each package's runtime, client wrapper, README and tests) are
not touched. tests/test_generated_clients.py fails when the document changed and the clients were not regenerated.

What is generated, per package:
- the types of every component schema (Python TypedDicts, TypeScript interfaces). Older models FastAPI names after
  their module (`agentcanvas__api__v1__datasets__PushIn`, tests/test_openapi_errors.py) get a plain name made of
  their module and class (`DatasetsPushIn`); a name that would collide stops the generator;
- one method per operation, named after its route function (`get_workflow`, TypeScript `getWorkflow`), with its
  path parameters as arguments, the body, and the query and header parameters as keywords (options);
- for every list that takes `limit` and `cursor`, an `iter_…` method that walks every page (bare-array lists by
  `X-Next-Cursor`, envelopes by `next_cursor`);
- for the routes that answer server-sent events, a method that answers an event stream.
"""

from __future__ import annotations

import json
import keyword
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
OPENAPI = ROOT / "packages" / "ir-schema" / "openapi.json"
PY_DIR = ROOT / "packages" / "client-python"
TS_DIR = ROOT / "packages" / "client-ts"
MARK = "Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_clients.py (make clients). Do not edit."

# Two routes with one function name, or a route named like a method of the client itself: the client needs one name
# for each. A new clash stops the generator (rename the route function, or add it here).
RENAMES: dict[tuple[str, str], str] = {
    ("get", "/v1/deployments/{dep_id}/a2a/.well-known/agent.json"): "a2a_card_agent_json",
    ("get", "/v1/workflows/{wf_id}/copilot/models"): "copilot_models",
    ("get", "/v1/workflows/{wf_id}/copilot/threads"): "list_copilot_threads",
    ("delete", "/v1/workflows/{wf_id}/copilot/threads/{conv_id}"): "delete_copilot_thread",
    ("get", "/v1/workflows/{wf_id}/presence/stream"): "presence_stream",  # `stream` is the client's own
}
# The routes that answer server-sent events (`text/event-stream`). FastAPI cannot see a StreamingResponse's media
# type, so the document says `application/json` for them; a run route that is asked for `stream: false` answers JSON,
# which the event stream keeps as its `result`.
STREAMS: frozenset[tuple[str, str]] = frozenset({
    ("post", "/v1/workflows/{wf_id}/runs/stream"),
    ("get", "/v1/runs/{run_id}/events"),
    ("post", "/v1/threads/{thread_id}/resume"),
    ("post", "/v1/threads/{thread_id}/fork"),
    ("post", "/v1/deployments/{dep_id}/runs/stream"),
    ("post", "/v1/deployments/{dep_id}/ag-ui"),
    ("post", "/v1/apps/{app_id}/runs/stream"),
    ("post", "/v1/apps/{app_id}/threads/{app_thread_id}/resume"),
    ("post", "/v1/share/{token}/runs/stream"),
    ("post", "/v1/share/{token}/threads/{thread_id}/resume"),
    ("post", "/v1/projects/{project_id}/playground/chat/stream"),
    ("post", "/v1/workflows/{wf_id}/copilot/messages"),
    ("get", "/v1/workflows/{wf_id}/presence/stream"),
})  # fmt: skip
# The operations the server may hold for longer than a client's ordinary timeout, and how long (seconds): the clients
# wait at least that long for their answer. A route that waits for a run, a model, a build or many documents goes here;
# one the document no longer has stops the generator.
_RUN = 330  # it answers within 5 minutes (deployments.WAIT_TIMEOUT_S)
_CHECKS = 1800  # test cases (2 minutes each, a few at a time), then the release gate's evaluation (10 minutes)
_WORK = 900  # many model calls, documents or files in one request
_MODEL = 330  # one model call (a local server's queue gets 5 minutes)
HOLDS: dict[tuple[str, str], int] = {
    ("post", "/v1/deployments/{dep_id}/runs/wait"): _RUN,
    ("post", "/v1/deployments/{dep_id}/threads/{thread_id}/resume"): _RUN,
    ("post", "/v1/deployments/{dep_id}/mcp"): _RUN,
    ("post", "/v1/deployments/{dep_id}/a2a"): _RUN,
    ("post", "/v1/workflows/{wf_id}/test-cases/run"): _CHECKS,
    ("post", "/v1/workflows/{wf_id}/publish"): _CHECKS,
    ("post", "/v1/workflows/{wf_id}/promote"): _CHECKS,
    ("post", "/v1/deployments/{dep_id}/rollback"): _MODEL,  # the quick checks, and a wait for another release
    ("post", "/v1/release-requests/{req_id}/approve"): _MODEL,
    ("post", "/v1/projects/{project_id}/manifest/plan"): _MODEL,
    ("post", "/v1/projects/import/plan"): _MODEL,
    ("post", "/v1/projects/{project_id}/manifest/apply"): _WORK,
    ("post", "/v1/projects/import"): _WORK,
    ("get", "/v1/projects/{project_id}/manifest"): _MODEL,
    ("post", "/v1/projects/{project_id}/packs/import"): _WORK,
    ("post", "/v1/projects/{project_id}/recipes/{recipe_key}/apply"): _MODEL,
    ("post", "/v1/projects/{project_id}/library/versions"): _MODEL,
    ("post", "/v1/projects/{project_id}/events"): _MODEL,  # each handler gets 30 seconds
    ("post", "/v1/projects/{project_id}/events/dry-run"): _MODEL,
    ("get", "/v1/workflows/{wf_id}/export.zip"): _MODEL,
    ("post", "/v1/workflows/{wf_id}/git/pull"): _MODEL,
    ("post", "/v1/workflows/{wf_id}/git/push"): _MODEL,
    ("post", "/v1/workflows/{wf_id}/github"): _MODEL,
    ("post", "/v1/evaluators/{evaluator_id}/calibrate"): _WORK,
    ("post", "/v1/evaluators/{evaluator_id}/try"): _MODEL,
    ("post", "/v1/datasets/{ds_id}/generate"): _WORK,
    ("post", "/v1/datasets/{ds_id}/import"): _MODEL,
    ("post", "/v1/datasets/{ds_id}/langsmith/pull"): _WORK,
    ("post", "/v1/datasets/{ds_id}/langsmith/push"): _WORK,
    ("post", "/v1/knowledge/{kb_id}/documents"): _WORK,
    ("post", "/v1/knowledge/{kb_id}/documents/sitemap"): _WORK,
    ("post", "/v1/knowledge/{kb_id}/documents/text"): _MODEL,
    ("post", "/v1/knowledge/{kb_id}/documents/url"): _MODEL,
    ("post", "/v1/knowledge/{kb_id}/recrawl"): _WORK,
    ("post", "/v1/knowledge/{kb_id}/reindex"): _WORK,
    ("post", "/v1/knowledge/{kb_id}/sources/{source_id}/sync"): _WORK,
    ("patch", "/v1/knowledge/{kb_id}"): _WORK,  # new chunk settings may index it again
    ("post", "/v1/projects/{project_id}/playground/chat"): _MODEL,
    ("post", "/v1/projects/{project_id}/model-health/test"): _MODEL,
    ("post", "/v1/projects/{project_id}/setup/test"): _MODEL,
    ("post", "/v1/projects/{project_id}/runs/ask"): _WORK,
    ("post", "/v1/projects/{project_id}/runs/search/index"): _WORK,
    ("post", "/v1/workflows/{wf_id}/copilot/code"): _MODEL,
    ("post", "/v1/org/guards/{guard_id}/try"): _MODEL,
    ("post", "/v1/org/members/{user_id}/erase"): _WORK,
    ("post", "/v1/org/end-users/erase"): _WORK,
    ("post", "/v1/org/end-users/export"): _WORK,
    ("post", "/v1/deployments/{dep_id}/end-users/erase"): _WORK,
    ("post", "/v1/deployments/{dep_id}/end-users/export"): _WORK,
}  # fmt: skip
# headers the client sends itself: the credential, and the organisation it was made for
CLIENT_HEADERS = {"authorization", "x-org-id"}
# names the clients use for themselves; an operation with one of them stops the generator
PY_RESERVED = {"close", "aclose", "request", "stream", "paginate", "rate_limit", "base_url", "token", "org_id", "http"}
PY_RESERVED |= {"from_workload_identity", "retry"}
TS_RESERVED = {"constructor", "request", "stream", "paginate", "rateLimit", "baseUrl", "token", "orgId", "retry"}
TS_RESERVED |= {"fromWorkloadIdentity"}
_DROP_MODULE_PARTS = {"agentcanvas", "api", "v1", "models"}


class GenerationError(Exception):
    pass


# ------------------------------------------------------------------------------------------------- names ----
def pascal(text: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[^0-9A-Za-z]+", text) if w)


def camel(snake: str) -> str:
    head, *rest = [w for w in snake.split("_") if w] or [snake]
    return head + "".join(w[:1].upper() + w[1:] for w in rest)


def type_names(schemas: dict[str, Any]) -> dict[str, str]:
    """The client's name for each component schema. A plain identifier keeps its name; a module-qualified one
    (`agentcanvas__api__v1__datasets__PushIn`) becomes its module's last parts and its class (`DatasetsPushIn`); a
    name with other characters (`ToolCall-Output`, FastAPI's `Body_…__…`) becomes PascalCase."""
    out: dict[str, str] = {}
    for raw in sorted(schemas):
        if raw.isidentifier() and "__" not in raw:
            name = raw
        elif "__" in raw and not raw.startswith("Body_"):
            *mods, cls = [p for p in raw.split("__") if p]
            name = "".join(pascal(m) for m in mods if not m.startswith("_") and m not in _DROP_MODULE_PARTS) + cls
        else:
            name = pascal(raw)
        out[raw] = name
    seen: dict[str, str] = {}
    for raw, name in out.items():
        if name in seen or keyword.iskeyword(name):
            raise GenerationError(
                f"schemas {seen.get(name)!r} and {raw!r} would both be called {name!r} in the clients"
            )
        seen[name] = raw
    return out


def py_ident(wire: str) -> str:
    name = re.sub(r"\W", "_", wire).lower()
    if name[:1].isdigit():
        name = "_" + name
    return name + "_" if keyword.iskeyword(name) else name


def ts_key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z_$][\w$]*", name) else json.dumps(name)


def _ref(schema: dict[str, Any]) -> str | None:
    ref = schema.get("$ref")
    return ref.rsplit("/", 1)[-1] if isinstance(ref, str) else None


# ------------------------------------------------------------------------------------------------ types ----
def _union(parts: list[str], *, any_: str, null: str) -> str:
    flat: list[str] = []
    for p in parts:
        for q in _split_union(p):
            if q not in flat:
                flat.append(q)
    if any_ in flat:
        return any_
    flat.sort(key=lambda q: q == null)  # None / null last
    return " | ".join(flat) if flat else any_


def _split_union(t: str) -> list[str]:
    """The top-level members of a union written by _union (brackets and quotes respected)."""
    parts, depth, start, quote = [], 0, 0, ""
    for i, ch in enumerate(t):
        if quote:
            if ch == quote and t[i - 1] != "\\":
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch in "[({<":
            depth += 1
        elif ch in "])}>":
            depth -= 1
        elif ch == "|" and depth == 0:
            parts.append(t[start:i].strip())
            start = i + 1
    parts.append(t[start:].strip())
    return [p for p in parts if p]


def _literal_ok(v: Any) -> bool:
    return v is None or (isinstance(v, (str, bool, int)) and not isinstance(v, float))


class PyTypes:
    def __init__(self, names: dict[str, str], prefix: str = ""):
        self.names, self.prefix = names, prefix

    def __call__(self, s: Any) -> str:
        if not isinstance(s, dict) or not s:
            return "Any"
        if (ref := _ref(s)) is not None:
            return self.prefix + self.names[ref]
        if "const" in s and _literal_ok(s["const"]):
            return f"Literal[{_py_lit(s['const'])}]"
        if "enum" in s and all(_literal_ok(v) for v in s["enum"]):
            lits = [v for v in s["enum"] if v is not None]
            out = f"Literal[{', '.join(_py_lit(v) for v in lits)}]" if lits else "None"
            return _union([out, "None"], any_="Any", null="None") if None in s["enum"] and lits else out
        for key in ("anyOf", "oneOf"):
            if key in s:
                return _union([self(x) for x in s[key]], any_="Any", null="None")
        if "allOf" in s:
            return self(s["allOf"][0]) if len(s["allOf"]) == 1 else "dict[str, Any]"
        t = s.get("type")
        if isinstance(t, list):
            return _union([self({**s, "type": x}) for x in t], any_="Any", null="None")
        if t == "string":
            return "bytes" if s.get("format") == "binary" else "str"
        if t in ("integer", "number", "boolean", "null"):
            return {"integer": "int", "number": "float", "boolean": "bool", "null": "None"}[t]
        if t == "array":
            return f"list[{self(s.get('items'))}]"
        if t == "object" or "properties" in s:
            ap = s.get("additionalProperties")
            if not s.get("properties") and isinstance(ap, dict) and ap:
                return f"dict[str, {self(ap)}]"
            return "dict[str, Any]"
        return "Any"


def _py_lit(v: Any) -> str:
    return repr(v) if not isinstance(v, str) else json.dumps(v)


class TsTypes:
    def __init__(self, names: dict[str, str], prefix: str = ""):
        self.names, self.prefix = names, prefix

    def __call__(self, s: Any, indent: str = "") -> str:
        if not isinstance(s, dict) or not s:
            return "unknown"
        if (ref := _ref(s)) is not None:
            return self.prefix + self.names[ref]
        if "const" in s:
            return json.dumps(s["const"])
        if "enum" in s:
            return _union([json.dumps(v) for v in s["enum"]], any_="unknown", null="null")
        for key in ("anyOf", "oneOf"):
            if key in s:
                return _union([self(x, indent) for x in s[key]], any_="unknown", null="null")
        if "allOf" in s:
            return " & ".join(_paren(self(x, indent)) for x in s["allOf"]) or "unknown"
        t = s.get("type")
        if isinstance(t, list):
            return _union([self({**s, "type": x}, indent) for x in t], any_="unknown", null="null")
        if t == "string":
            return "Blob" if s.get("format") == "binary" else "string"
        if t in ("integer", "number", "boolean", "null"):
            return {"integer": "number", "number": "number", "boolean": "boolean", "null": "null"}[t]
        if t == "array":
            return f"{_paren(self(s.get('items'), indent))}[]"
        if t == "object" or "properties" in s:
            return self.object(s, indent)
        return "unknown"

    def object(self, s: dict[str, Any], indent: str) -> str:
        props: dict[str, Any] = s.get("properties") or {}
        ap = s.get("additionalProperties")
        if not props:
            return f"{{ [key: string]: {self(ap, indent) if isinstance(ap, dict) and ap else 'unknown'} }}"
        inner = indent + "  "
        required = set(s.get("required") or [])
        lines = [f"{inner}{ts_key(k)}{'' if k in required else '?'}: {self(v, inner)};" for k, v in props.items()]
        if ap:
            lines.append(f"{inner}[key: string]: unknown;")
        return "{\n" + "\n".join(lines) + f"\n{indent}}}"


def _paren(t: str) -> str:
    return f"({t})" if len(_split_union(t)) > 1 or " & " in t else t


# ------------------------------------------------------------------------------------------- operations ----
@dataclass
class Param:
    wire: str
    loc: str  # path | query | header
    required: bool
    schema: dict[str, Any]
    description: str = ""
    deprecated: bool = False

    @property
    def py(self) -> str:
        return py_ident(self.wire)

    @property
    def ts(self) -> str:
        return camel(py_ident(self.wire).rstrip("_"))


@dataclass
class Operation:
    method: str
    path: str
    name: str
    tag: str
    summary: str
    description: str
    deprecated: bool
    params: list[Param]
    body_kind: str | None = None  # json | multipart | form
    body_schema: dict[str, Any] = field(default_factory=dict)
    body_required: bool = False
    result: list[tuple[str, dict[str, Any]]] = field(default_factory=list)  # (content type, schema) of the 2xx
    redirect: bool = False
    keyed: bool = False
    stream: bool = False
    hold: int | None = None  # HOLDS: how long the server may take to answer, in seconds
    page: str | None = None  # "header" (a bare array, X-Next-Cursor) | "envelope" ({items, next_cursor})
    item_schema: dict[str, Any] = field(default_factory=dict)

    def where(self, loc: str) -> list[Param]:
        return [p for p in self.params if p.loc == loc]


def _base_name(op: dict[str, Any], method: str, path: str) -> str:
    oid: str = op["operationId"]
    suffix = re.sub(r"\W", "_", path) + "_" + method
    return oid[: -len(suffix)] if oid.endswith(suffix) and len(oid) > len(suffix) else oid


def operations(doc: dict[str, Any]) -> list[Operation]:
    ops: list[Operation] = []
    found_streams: set[tuple[str, str]] = set()
    found_renames: set[tuple[str, str]] = set()
    found_holds: set[tuple[str, str]] = set()
    schemas = doc["components"]["schemas"]
    for path, item in doc["paths"].items():
        for method, op in item.items():
            if not isinstance(op, dict) or "responses" not in op:
                continue
            key = (method, path)
            name = RENAMES.get(key) or _base_name(op, method, path)
            found_renames |= {key} & set(RENAMES)
            params = [
                Param(p["name"], p["in"], bool(p.get("required")), p.get("schema", {}), p.get("description", ""),
                      bool(p.get("deprecated")))
                for p in op.get("parameters", [])
                if p["in"] in ("path", "query") or (p["in"] == "header" and p["name"].lower() not in CLIENT_HEADERS)
            ]  # fmt: skip
            # path arguments in the address's order, whatever order the route function declares them in: both are
            # strings, so a swap would be a silent 404
            in_url = re.findall(r"{(\w+)}", path)
            params.sort(key=lambda p: in_url.index(p.wire) if p.loc == "path" else len(in_url))
            o = Operation(
                method, path, name, (op.get("tags") or ["other"])[0], op.get("summary", ""),
                (op.get("description") or "").strip(), bool(op.get("deprecated")), params,
            )  # fmt: skip
            o.keyed = any(p.loc == "header" and p.wire == "Idempotency-Key" for p in params)
            if body := op.get("requestBody"):
                content = body.get("content", {})
                kinds = {"application/json": "json", "multipart/form-data": "multipart",
                         "application/x-www-form-urlencoded": "form"}  # fmt: skip
                ct = next((ct for ct in kinds if ct in content), None)
                if ct is None:
                    raise GenerationError(f"{method} {path}: a request body of {sorted(content)} is not supported")
                o.body_kind, o.body_required = kinds[ct], bool(body.get("required"))
                o.body_schema = content[ct].get("schema", {})
            ok = sorted(c for c in op["responses"] if c.startswith("2"))
            o.redirect = not ok and any(c.startswith("3") for c in op["responses"])
            if ok:
                o.result = sorted(
                    (ct, v.get("schema", {})) for ct, v in op["responses"][ok[0]].get("content", {}).items()
                )
            if key in HOLDS:
                o.hold = HOLDS[key]
                found_holds.add(key)
            if key in STREAMS:
                o.stream = True
                found_streams.add(key)
            query = {p.wire for p in o.where("query")}
            if method == "get" and {"limit", "cursor"} <= query and not o.stream:
                js = dict(o.result).get("application/json", {})
                target = schemas.get(_ref(js) or "", {})
                if js.get("type") == "array":
                    o.page, o.item_schema = "header", js.get("items", {})
                elif {"items", "next_cursor"} <= set(target.get("properties", {})):
                    o.page, o.item_schema = "envelope", target["properties"]["items"].get("items", {})
            ops.append(o)
    if missing := sorted(STREAMS - found_streams):
        raise GenerationError(f"STREAMS names routes the document does not have: {missing}")
    if missing := sorted(set(RENAMES) - found_renames):
        raise GenerationError(f"RENAMES names routes the document does not have: {missing}")
    if missing := sorted(set(HOLDS) - found_holds):
        raise GenerationError(f"HOLDS names routes the document does not have: {missing}")
    _check_names(ops)
    return sorted(ops, key=lambda o: o.name)


def _check_names(ops: list[Operation]) -> None:
    by_name: dict[str, list[str]] = {}
    for o in ops:
        by_name.setdefault(o.name, []).append(f"{o.method.upper()} {o.path}")
        if o.page:
            by_name.setdefault("iter_" + o.name, []).append(f"pages of {o.method.upper()} {o.path}")
    clashes = {n: where for n, where in by_name.items() if len(where) > 1}
    if clashes:
        raise GenerationError(f"operations with one name (rename the route function, or add to RENAMES): {clashes}")
    for n in by_name:
        if not n.isidentifier() or keyword.iskeyword(n) or n in PY_RESERVED or camel(n) in TS_RESERVED:
            raise GenerationError(f"operation name {n!r} cannot be a client method: rename it in RENAMES")
    for o in ops:
        seen = {"self", "body", "files", "data", "form", "idempotency_key", "timeout"}
        for p in o.params:
            if p.wire == "Idempotency-Key":
                continue
            if p.py in seen:
                raise GenerationError(f"{o.method.upper()} {o.path}: parameter {p.wire!r} clashes with another")
            seen.add(p.py)


# ------------------------------------------------------------------------------------------------ text ----
def _doc_lines(o: Operation) -> list[str]:
    lines = [f"{o.summary or o.name} (`{o.method.upper()} {o.path}`)."]
    if o.description:
        lines += ["", *o.description.splitlines()]
    if o.hold:
        lines += ["", f"The server may take up to {o.hold // 60} minutes to answer; the client waits as long."]
    if o.deprecated:
        lines += ["", "Deprecated: see the API's deprecation policy (docs/user-guide/api.md)."]
    return lines


def _py_doc(lines: Sequence[str], indent: str) -> str:
    safe = [ln.rstrip().replace('"""', '\\"\\"\\"') for ln in lines]
    if len(safe) == 1:
        return f'{indent}r"""{safe[0].rstrip(chr(92))}"""'
    body = "\n".join(f"{indent}{ln}" if ln else "" for ln in safe[1:])
    return f'{indent}r"""{safe[0]}\n{body}\n{indent}"""'


def _ts_doc(lines: Sequence[str], indent: str) -> str:
    safe = [ln.replace("*/", "*\\/") for ln in lines]
    if len(safe) == 1:
        return f"{indent}/** {safe[0]} */"
    return "\n".join([f"{indent}/**", *[f"{indent} *{' ' + ln if ln else ''}" for ln in safe], f"{indent} */"])


# -------------------------------------------------------------------------------------------- python ----
def py_models(doc: dict[str, Any], names: dict[str, str]) -> str:
    t = PyTypes(names)
    out = [
        f'"""The API\'s request and response bodies, as TypedDicts. {MARK}"""',
        "",
        "# ruff: noqa: E501",
        "from typing import Any, Literal, NotRequired, TypedDict",
    ]
    exported: list[str] = []
    for raw in sorted(doc["components"]["schemas"], key=lambda r: names[r]):
        s = doc["components"]["schemas"][raw]
        name = names[raw]
        exported.append(name)
        props: dict[str, Any] = s.get("properties") or {}
        desc = (s.get("description") or "").strip()
        out.append("")
        if not props:
            out.append(f"{name} = {t({**s, 'type': 'object'})}")
            if desc:
                out.append(f"# {desc.splitlines()[0]}")
            continue
        required = set(s.get("required") or [])
        fields = []
        for k, v in props.items():
            ann = _py_ann(t(v))
            ann = ann if k in required else f"NotRequired[{ann}]"
            fields.append((k, ann, (v.get("description") or "").strip()))
        if all(k.isidentifier() and not keyword.iskeyword(k) for k, _, _ in fields):
            out.append("")
            out.append(f"class {name}(TypedDict):")
            if desc:
                out.append(_py_doc(desc.splitlines(), "    "))
                out.append("")
            for k, ann, d in fields:
                if d:
                    out.extend(f"    #: {ln}" if ln else "    #:" for ln in d.splitlines())
                out.append(f"    {k}: {ann}")
        else:
            entries = "".join(f"\n    {json.dumps(k)}: {ann}," for k, ann, _ in fields)
            out.append(f"{name} = TypedDict({json.dumps(name)}, {{{entries}\n}})")
    out += ["", "", "__all__ = [", *[f'    "{n}",' for n in exported], "]", ""]
    return "\n".join(out)


_BUILTIN = {"str", "int", "float", "bool", "None", "bytes", "list", "dict", "Any", "Literal"}


def _py_ann(t: str) -> str:
    """A TypedDict field's annotation: quoted when it names a model (which may be defined further down)."""
    names = set(re.findall(r"[A-Za-z_]\w*", re.sub(r'"(?:[^"\\]|\\.)*"', "", t)))
    return t if names <= _BUILTIN else repr(t)


def _py_signature(o: Operation, t: PyTypes, *, pager: bool = False) -> tuple[list[str], dict[str, str]]:
    """The method's parameters and the call's keyword arguments."""
    args = ["self"]
    for p in o.where("path"):
        args.append(f"{p.py}: {t(p.schema)}")
    body_t = {"json": t(o.body_schema), "multipart": "Mapping[str, Any]", "form": "Mapping[str, str]"}.get(
        o.body_kind or ""
    )
    body_arg = {"json": "body", "multipart": "files", "form": "form"}.get(o.body_kind or "")
    if body_arg and o.body_required:
        args.append(f"{body_arg}: {body_t}")
    kw: list[str] = []
    for p in [*o.where("query"), *o.where("header")]:
        if (pager and (p.wire == "cursor" or p.deprecated)) or p.wire == "Idempotency-Key":
            continue
        pt = t(p.schema)
        kw.append(f"{p.py}: {pt}" if p.required else f"{p.py}: {_union([pt, 'None'], any_='Any', null='None')} = None")
    kw.sort(key=lambda a: a.endswith("= None"))
    if body_arg and not o.body_required:
        kw.append(f"{body_arg}: {body_t} | None = None")
    if o.body_kind == "multipart":
        kw.append("data: Mapping[str, Any] | None = None")
    if o.keyed:
        kw.append("idempotency_key: str | None = None")
    args += ["*", *kw, "timeout: float | None = None"]
    call: dict[str, str] = {}
    if o.where("path"):
        call["path"] = "{" + ", ".join(f'"{p.wire}": {p.py}' for p in o.where("path")) + "}"
    q = [p for p in o.where("query") if not (pager and (p.wire == "cursor" or p.deprecated))]
    if q:
        call["query"] = "{" + ", ".join(f'"{p.wire}": {p.py}' for p in q) + "}"
    h = [p for p in o.where("header") if p.wire != "Idempotency-Key"]
    if h:
        call["headers"] = "{" + ", ".join(f'"{p.wire}": {p.py}' for p in h) + "}"
    if o.body_kind == "json":
        call["json"] = "body"
    elif o.body_kind == "multipart":
        call["files"], call["data"] = "files", "data"
    elif o.body_kind == "form":
        call["data"] = "form"
    if o.keyed:
        call["keyed"], call["idempotency_key"] = "True", "idempotency_key"
    if o.hold:
        call["hold"] = str(o.hold)
    call["timeout"] = "timeout"
    return args, call


def _py_result(o: Operation, t: PyTypes) -> str:
    if o.redirect:
        return "str | None"
    if not o.result:
        return "None"
    js = dict(o.result).get("application/json")
    others = ["str" if ct.startswith("text/") else "bytes" for ct, _ in o.result if ct != "application/json"]
    if others and (js is None or not js):
        return _union(others, any_="Any", null="None")
    return _union([t(js), *others], any_="Any", null="None")


def py_operations(ops: list[Operation], names: dict[str, str], *, asynchronous: bool) -> str:
    t = PyTypes(names, prefix="m.")
    cls = "AsyncOperations" if asynchronous else "SyncOperations"
    stream_t = "AsyncEventStream" if asynchronous else "EventStream"
    iter_t = "AsyncIterator" if asynchronous else "Iterator"
    a, aw = ("async ", "await ") if asynchronous else ("", "")
    out = [
        f'"""Every API operation as a method of {"AsyncClient" if asynchronous else "Client"}. {MARK}"""',
        "",
        "# ruff: noqa: E501",
        "from __future__ import annotations",
        "",
        f"from collections.abc import {iter_t}, Mapping",
        "from typing import Any, Literal",
        "",
        "from . import models as m",
        "from ._runtime import AsyncBase, AsyncEventStream"
        if asynchronous
        else "from ._runtime import EventStream, SyncBase",
        "",
        '__all__ = ["' + cls + '"]',
        "",
        "",
        f"class {cls}({'Async' if asynchronous else 'Sync'}Base):",
        f'    """The operations; `{"AsyncClient" if asynchronous else "Client"}` adds the connection to them."""',
    ]
    for o in ops:
        args, call = _py_signature(o, t)
        kwargs = "".join(f", {k}={v}" for k, v in call.items())
        out.append("")
        if o.stream:
            out.append(f"    {a}def {o.name}({', '.join(args)}) -> {stream_t}:")
            out.append(
                _py_doc(
                    [*_doc_lines(o), "", "Answers its server-sent events as they come (use it in a `with`)."],
                    "        ",
                )
            )
            out.append(f'        return {aw}self._stream("{o.method.upper()}", "{o.path}"{kwargs})')
        else:
            out.append(f"    {a}def {o.name}({', '.join(args)}) -> {_py_result(o, t)}:")
            out.append(_py_doc(_doc_lines(o), "        "))
            out.append(f'        return {aw}self._request("{o.method.upper()}", "{o.path}"{kwargs})')
        if o.page:
            args, call = _py_signature(o, t, pager=True)
            kwargs = "".join(f", {k}={v}" for k, v in call.items())
            out.append("")
            out.append(f"    def iter_{o.name}({', '.join(args)}) -> {iter_t}[{t(o.item_schema)}]:")
            out.append(_py_doc([f"Every item of `{o.name}`, a page (`limit` items) at a time."], "        "))
            envelope = o.page == "envelope"
            out.append(f'        return self._paginate("{o.method.upper()}", "{o.path}"{kwargs}, envelope={envelope})')
    text = "\n".join(out) + "\n"
    return text if "Literal[" in text else text.replace("from typing import Any, Literal\n", "from typing import Any\n")


def py_files(doc: dict[str, Any]) -> dict[str, str]:
    names = type_names(doc["components"]["schemas"])
    ops = operations(doc)
    version = doc["info"]["version"]
    pyproject = f"""# {MARK}
[project]
name = "agentcanvas-client"
version = "{version}"
description = "Python client for the AgentCanvas API, generated from its OpenAPI document"
readme = "README.md"
requires-python = ">=3.11"
dependencies = ["httpx>=0.27"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["agentcanvas_client"]
"""
    version_py = f'"""The client\'s version: the API document\'s it was generated from."""\n\n# {MARK}\n'
    version_py += f'__version__ = "{version}"\nOPERATIONS = {len(ops)}\nSCHEMAS = {len(names)}\n'
    return {
        "pyproject.toml": pyproject,
        "agentcanvas_client/_version.py": version_py,
        "agentcanvas_client/models.py": py_models(doc, names),
        "agentcanvas_client/_sync.py": py_operations(ops, names, asynchronous=False),
        "agentcanvas_client/_async.py": py_operations(ops, names, asynchronous=True),
    }


# ---------------------------------------------------------------------------------------- typescript ----
def ts_schema(doc: dict[str, Any], names: dict[str, str]) -> str:
    t = TsTypes(names)
    out = [f"/* The API's request and response bodies. {MARK} */", ""]
    for raw in sorted(doc["components"]["schemas"], key=lambda r: names[r]):
        s = doc["components"]["schemas"][raw]
        desc = (s.get("description") or "").strip()
        if desc:
            out.append(_ts_doc(desc.splitlines(), ""))
        props: dict[str, Any] = s.get("properties") or {}
        if not props:
            out.append(f"export type {names[raw]} = {t({**s, 'type': 'object'})};")
            out.append("")
            continue
        required = set(s.get("required") or [])
        out.append(f"export interface {names[raw]} {{")
        for k, v in props.items():
            if d := (v.get("description") or "").strip():
                out.append(_ts_doc(d.splitlines(), "  "))
            out.append(f"  {ts_key(k)}{'' if k in required else '?'}: {t(v, '  ')};")
        if s.get("additionalProperties"):
            out.append("  [key: string]: unknown;")
        out.append("}")
        out.append("")
    return "\n".join(out)


def _ts_result(o: Operation, t: TsTypes) -> str:
    if o.redirect:
        return "string | null"
    if not o.result:
        return "null"
    js = dict(o.result).get("application/json")
    others = ["string" if ct.startswith("text/") else "Blob" for ct, _ in o.result if ct != "application/json"]
    if others and (js is None or not js):
        return _union(others, any_="unknown", null="null")
    return _union([t(js, "    "), *others], any_="unknown", null="null")


def _ts_signature(o: Operation, t: TsTypes, *, pager: bool = False) -> tuple[list[str], str]:
    args = [f"{p.ts}: {t(p.schema)}" for p in o.where("path")]
    body_t = {
        "json": t(o.body_schema, "    "),
        "multipart": "FormData",
        "form": "URLSearchParams | Record<string, string>",
    }
    if o.body_kind:
        args.append(f"body{'' if o.body_required else '?'}: {body_t[o.body_kind]}")
    q = [p for p in o.where("query") if not (pager and (p.wire == "cursor" or p.deprecated))]
    h = [p for p in o.where("header") if p.wire != "Idempotency-Key"]
    opt_fields: list[str] = []
    if q:
        qf = "; ".join(f"{ts_key(p.wire)}{'' if p.required else '?'}: {t(p.schema)}" for p in q)
        opt_fields.append(f"query{'' if any(p.required for p in q) else '?'}: {{ {qf} }}")
    for p in h:
        opt_fields.append(f"{p.ts}{'' if p.required else '?'}: {t(p.schema)}")
    required = any(p.required for p in [*q, *h])
    kind = "KeyedOptions" if o.keyed else "CallOptions"
    opts_t = f"{kind} & {{ {'; '.join(opt_fields)} }}" if opt_fields else kind
    args.append(f"options: {opts_t}" if required else f"options: {opts_t} = {{}}")
    spec = [f'"{o.method.upper()}"', f'"{o.path}"']
    parts = ["...options"]
    if o.where("path"):
        parts.append("path: { " + ", ".join(f"{ts_key(p.wire)}: {p.ts}" for p in o.where("path")) + " }")
    if h:
        parts.append(
            "headers: { ...options.headers, " + ", ".join(f"{json.dumps(p.wire)}: options.{p.ts}" for p in h) + " }"
        )
    if o.body_kind:
        parts.append(f'body, bodyKind: "{o.body_kind}"')
    if o.keyed:
        parts.append("keyed: true")
    if o.hold:
        parts.append(f"holdMs: {o.hold * 1000}")
    spec.append("{ " + ", ".join(parts) + " }")
    return args, ", ".join(spec)


def ts_client(ops: list[Operation], names: dict[str, str], version: str) -> str:
    t = TsTypes(names, prefix="S.")
    out = [
        f"/* Every API operation as a method of AgentCanvasClient. {MARK} */",
        'import { BaseClient, type CallOptions, type EventStream, type KeyedOptions } from "./runtime.ts";',
        'import type * as S from "./schema.ts";',
        "",
        f'export const VERSION = "{version}";',
        "",
        "/** The AgentCanvas API: one method per operation (see the README for the options and conventions). */",
        "export class AgentCanvasClient extends BaseClient {",
    ]
    for i, o in enumerate(ops):
        args, spec = _ts_signature(o, t)
        name = camel(o.name)
        if i:
            out.append("")
        if o.stream:
            out.append(_ts_doc([*_doc_lines(o), "", "Answers its server-sent events as they come."], "  "))
            out.append(f"  {name}({', '.join(args)}): Promise<EventStream> {{")
            out.append(f"    return this.stream({spec});")
        else:
            out.append(_ts_doc(_doc_lines(o), "  "))
            out.append(f"  {name}({', '.join(args)}): Promise<{_ts_result(o, t)}> {{")
            out.append(f"    return this.request({spec});")
        out.append("  }")
        if o.page:
            args, spec = _ts_signature(o, t, pager=True)
            out.append("")
            out.append(_ts_doc([f"Every item of `{name}`, a page (`limit` items) at a time."], "  "))
            out.append(
                f"  iter{name[:1].upper()}{name[1:]}({', '.join(args)}): AsyncGenerator<{t(o.item_schema, '    ')}> {{"
            )
            out.append(f"    return this.paginate({spec}, {'true' if o.page == 'envelope' else 'false'});")
            out.append("  }")
    out.append("}")
    return "\n".join(out) + "\n"


def ts_files(doc: dict[str, Any]) -> dict[str, str]:
    names = type_names(doc["components"]["schemas"])
    ops = operations(doc)
    version = doc["info"]["version"]
    package = {
        "//": MARK,
        "name": "@agentcanvas/client",
        "version": version,
        "description": "TypeScript client for the AgentCanvas API, generated from its OpenAPI document",
        "private": True,  # not published until the owner decides (packages/client-ts/README.md, "Publishing")
        "type": "module",
        "exports": {".": {"types": "./dist/index.d.ts", "default": "./dist/index.js"}},
        "types": "./dist/index.d.ts",
        "sideEffects": False,
        "files": ["dist", "README.md"],
        "engines": {"node": ">=22"},
        "scripts": {"build": "tsc -p tsconfig.build.json", "prepack": "npm run build"},
        "devDependencies": {"typescript": ">=5.7"},  # the build only: the client has no dependencies
    }
    return {
        "package.json": json.dumps(package, indent=2) + "\n",
        "src/schema.ts": ts_schema(doc, names),
        "src/client.ts": ts_client(ops, names, version),
    }


# ---------------------------------------------------------------------------------------------- main ----
def render(doc: dict[str, Any] | None = None) -> dict[Path, str]:
    """Every generated file and its text, from the document (the committed one by default)."""
    source: dict[str, Any] = doc if doc is not None else json.loads(OPENAPI.read_text())
    files = {PY_DIR / k: v for k, v in py_files(source).items()}
    files |= {TS_DIR / k: v for k, v in ts_files(source).items()}
    return files


def generated_on_disk() -> set[Path]:
    """The files in the client packages that say they are generated (one left over from an older layout too)."""
    found = set()
    for base in (PY_DIR, TS_DIR):
        for p in base.rglob("*"):
            if p.is_file() and "node_modules" not in p.parts and p.suffix in (".py", ".ts", ".json", ".toml"):
                with p.open(encoding="utf-8", errors="replace") as fh:
                    if MARK in fh.read(600):
                        found.add(p)
    return found


def stale(files: dict[Path, str]) -> list[str]:
    out = [str(p.relative_to(ROOT)) for p, text in files.items() if not p.exists() or p.read_text() != text]
    out += [f"{p.relative_to(ROOT)} (no longer generated)" for p in generated_on_disk() - set(files)]
    return sorted(out)


def main(argv: list[str]) -> int:
    try:
        files = render()
    except GenerationError as e:
        print(f"gen_clients: {e}", file=sys.stderr)
        return 2
    if "--check" in argv:
        if bad := stale(files):
            print("the clients differ from packages/ir-schema/openapi.json; run `make clients`:", *bad, sep="\n  ")
            return 1
        return 0
    for p in generated_on_disk() - set(files):
        p.unlink()
    for p, text in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() or p.read_text() != text:
            p.write_text(text)
    print(f"wrote {len(files)} files in packages/client-python and packages/client-ts")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
