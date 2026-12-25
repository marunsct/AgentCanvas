"""Workspace catalog (M5-T5, M5-T7, FR-X-22): tools, custom nodes, scripts and event handlers found by reading
the source (AST) — user code is not imported to list it."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentcanvas.registry import NodeManifest, PortSpec
from agentcanvas.workspace.store import LIBRARY_DIR

TYPE_NAME = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
LIBRARY_CATEGORY = "Organisation library"  # the palette section of the library's custom blocks (DEV-9b)
KEY = re.compile(r"^[a-z][a-z0-9_]{0,62}$")  # a workflow folder (store.workflow_key)


@dataclass
class Catalog:
    # {name, import_path, description, workflow}, and `library: True` for the organisation library's (DEV-9b)
    tools: list[dict[str, Any]] = field(default_factory=list)
    nodes: list[NodeManifest] = field(default_factory=list)
    # {name, import_path, workflow, description, language}: language "javascript" for a scripts/*.mjs file
    scripts: list[dict[str, Any]] = field(default_factory=list)
    handlers: list[dict[str, Any]] = field(default_factory=list)  # {type, filter, dedup_key, import_path, targets}
    problems: list[dict[str, str]] = field(default_factory=list)  # {path, message}


def _decorators(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[tuple[str, ast.Call | None]]:
    out = []
    for d in fn.decorator_list:
        call = d if isinstance(d, ast.Call) else None
        target = call.func if call else d
        name = target.attr if isinstance(target, ast.Attribute) else target.id if isinstance(target, ast.Name) else ""
        out.append((name, call))
    return out


def _kwargs(call: ast.Call) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kw in call.keywords:
        if kw.arg is None:
            continue
        try:
            out[kw.arg] = ast.literal_eval(kw.value)
        except ValueError:
            out[kw.arg] = ast.unparse(kw.value)  # e.g. config=Cfg -> "Cfg" (resolved later)
    return out


def _functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]


_JSON_TYPES = {
    "str": "string",
    "int": "integer",
    "float": "number",
    "bool": "boolean",
    "list": "array",
    "dict": "object",
}


def _arg_schema(ann: ast.expr | None) -> dict[str, Any]:
    """A JSON Schema for one annotated argument, read from the source: builtins, `list[X]`, `X | None`."""
    if isinstance(ann, ast.Name) and ann.id in _JSON_TYPES:
        return {"type": _JSON_TYPES[ann.id]}
    if isinstance(ann, ast.Subscript) and isinstance(ann.value, ast.Name) and ann.value.id in ("list", "dict"):
        if ann.value.id == "list":
            return {"type": "array", "items": _arg_schema(ann.slice)}
        return {"type": "object"}
    if isinstance(ann, ast.BinOp) and isinstance(ann.op, ast.BitOr):  # `X | None`
        sides = [s for s in (ann.left, ann.right) if not (isinstance(s, ast.Constant) and s.value is None)]
        return _arg_schema(sides[0]) if len(sides) == 1 else {}
    return {}  # anything else: accepted as given


def tool_spec(root: Path, import_path: str) -> dict[str, Any]:
    """Name, description and argument schema of a workspace `@tool`, read from its source and never imported.

    With a sandbox, the host builds a stand-in tool from this and runs every call in the sandbox (C1 of the
    2026-10-18 review), so a tool module's code never runs in the API process."""
    from agentcanvas.security.imports import is_allowed_import_path

    if not is_allowed_import_path(import_path):
        raise ValueError(f"'{import_path}' is not a workspace tool")
    module, _, attr = import_path.partition(":")
    path = root.joinpath(*module.split(".")).with_suffix(".py")
    if not path.is_file():
        raise LookupError(f"workspace module '{module}' not found")
    tree = ast.parse(path.read_text(), filename=path.name)
    fn = next((f for f in _functions(tree) if f.name == attr), None)
    if fn is None:
        raise LookupError(f"'{attr}' is not a function in {module}")
    call = dict(_decorators(fn)).get("tool")
    named = call.args[0].value if call and call.args and isinstance(call.args[0], ast.Constant) else None
    args = fn.args
    positional = [*args.posonlyargs, *args.args]
    defaults: list[ast.expr | None] = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    props: dict[str, Any] = {}
    required: list[str] = []
    for arg, default in [*zip(positional, defaults, strict=True), *zip(args.kwonlyargs, args.kw_defaults, strict=True)]:
        if arg.arg in ("self", "cls", "runtime", "config"):
            continue
        props[arg.arg] = _arg_schema(arg.annotation)
        if default is None:
            required.append(arg.arg)
    return {
        "name": named if isinstance(named, str) else fn.name,
        "description": (ast.get_docstring(fn) or "").strip() or fn.name,
        "schema": {"type": "object", "properties": props, "required": required},
    }


def _config_schema(root: Path, module: str, fn_name: str, raw: Any, import_code: bool) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if raw is None:
        return {"type": "object", "properties": {}}
    if not import_code:
        return {"type": "object", "additionalProperties": True}
    from agentcanvas.workspace.loader import load_attr

    cfg: Any = getattr(load_attr(f"{module}:{fn_name}", root), "__canvas_node__", {}).get("config")
    if cfg is not None and hasattr(cfg, "model_json_schema"):
        return cfg.model_json_schema()
    return cfg if isinstance(cfg, dict) else {"type": "object"}


def _targets(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Workflows a handler starts: literal first arguments of `act.start_workflow("...")` (Event Map)."""
    out = []
    for node in ast.walk(fn):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "start_workflow"
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            out.append(str(node.args[0].value))
    return out


def _folders(root: Path) -> list[tuple[str | None, str, Path]]:
    """(workflow key or None for shared code, folder kind, directory): the shared folders, each workflow's, then the
    organisation library's pinned copy under `org/` (DEV-9b, shared too)."""
    out: list[tuple[str | None, str, Path]] = [
        (None, sub, root / sub) for sub in ("tools", "nodes", "scripts", "events")
    ]
    workflows = root / "flows"
    if workflows.is_dir():
        for d in sorted(p for p in workflows.iterdir() if p.is_dir() and KEY.match(p.name)):
            out += [(d.name, sub, d / sub) for sub in ("tools", "nodes", "scripts")]
    out += [(None, sub, root / LIBRARY_DIR / sub) for sub in ("tools", "nodes", "scripts")]
    return out


def _library(root: Path, base: Path) -> bool:
    """A folder of the organisation library's copy (`org/...`)."""
    return base.relative_to(root).parts[:1] == (LIBRARY_DIR,)


# a JavaScript code step's function (`sandbox/child.mjs`): `export [default] [async] function run`, `export const run`
JS_RUN = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:async\s+)?function\s*\*?\s*run\s*\(|^\s*export\s+(?:const|let|var)\s+run\s*=",
    re.MULTILINE,
)
JS_DOC = re.compile(r"^\s*(?://|/?\*+)\s*(\S.*?)\s*(?:\*/)?\s*$")


def _js_scripts(root: Path, owner: str | None, base: Path) -> list[dict[str, Any]]:
    """`scripts/*.mjs` files that export `run`: JavaScript code steps (read as text, never run)."""
    out = []
    for path in sorted(base.glob("*.mjs")):
        if path.name.startswith("_") or not path.is_file() or not KEY.match(path.stem):
            continue
        try:
            text = path.read_text(errors="replace")[:200_000]
        except OSError:
            continue
        if not JS_RUN.search(text):
            continue
        rel = path.relative_to(root).as_posix()
        first = next((m.group(1) for ln in text.splitlines()[:5] if (m := JS_DOC.match(ln))), "")
        out.append({
            "name": path.stem, "import_path": f"{rel.removesuffix('.mjs').replace('/', '.')}:run",
            "description": first, "workflow": owner, "language": "javascript",
            **({"library": True} if _library(root, base) else {}),
        })  # fmt: skip
    return out


def scan(root: Path, *, import_code: bool = False) -> Catalog:
    """Read tools/, nodes/, scripts/ and events/, and each workflow's own tools/, nodes/ and scripts/ under
    flows/<workflow>/ (S17). `import_code` (trusted/dev) allows importing a custom node's module to turn a
    Pydantic config model into a JSON Schema. Tools and scripts carry `workflow`: None when shared."""
    cat = Catalog()
    for owner, sub, base in _folders(root):
        if not base.is_dir():
            continue
        lib = {"library": True} if _library(root, base) else {}
        if sub == "scripts":
            cat.scripts += _js_scripts(root, owner, base)
        for path in sorted(base.glob("*.py")):
            if path.name.startswith("_"):
                continue
            rel = path.relative_to(root).as_posix()
            module = rel.removesuffix(".py").replace("/", ".")
            try:
                tree = ast.parse(path.read_text(), filename=rel)
            except SyntaxError as exc:
                cat.problems.append({"path": rel, "message": f"syntax error line {exc.lineno}: {exc.msg}"})
                continue
            for fn in _functions(tree):
                decos = dict(_decorators(fn))
                doc = (ast.get_docstring(fn) or "").strip().split("\n")[0]
                if sub == "tools" and "tool" in decos:
                    call = decos["tool"]
                    named = (
                        call.args[0].value if call and call.args and isinstance(call.args[0], ast.Constant) else None
                    )
                    cat.tools.append({
                        "name": named or fn.name, "import_path": f"{module}:{fn.name}", "description": doc,
                        "workflow": owner, **lib,
                    })  # fmt: skip
                elif sub == "nodes" and "canvas_node" in decos and decos["canvas_node"] is not None:
                    meta = _kwargs(decos["canvas_node"])
                    try:
                        cat.nodes.append(_manifest(root, module, fn, meta, doc, import_code, library=bool(lib)))
                    except Exception as exc:  # noqa: BLE001 - one bad node must not hide the others
                        cat.problems.append({"path": rel, "message": f"{fn.name}: {exc}"})
                elif sub == "scripts" and fn.name == "run":
                    cat.scripts.append({
                        "name": path.stem, "import_path": f"{module}:run", "description": doc, "workflow": owner,
                        **lib,
                    })  # fmt: skip
                elif sub == "events" and "on" in decos and decos["on"] is not None:
                    call = decos["on"]
                    etype = call.args[0].value if call.args and isinstance(call.args[0], ast.Constant) else None
                    if not isinstance(etype, str):
                        cat.problems.append({"path": rel, "message": f"{fn.name}: @on needs a literal event type"})
                        continue
                    kw = _kwargs(call)
                    cat.handlers.append({
                        "name": fn.name, "type": etype, "filter": kw.get("filter"), "dedup_key": kw.get("dedup_key"),
                        "import_path": f"{module}:{fn.name}", "targets": _targets(fn),
                    })  # fmt: skip
    _check_filters(root, cat)
    return cat


DATA_REF = re.compile(r"\bevent\.data\.([A-Za-z_][A-Za-z0-9_]*)")


def _check_filters(root: Path, cat: Catalog) -> None:
    """E081: a handler filter (or dedup key) reads a field its event's schema does not declare."""
    import json

    for h in cat.handlers:
        path = root / "events" / "schemas" / f"{h['type']}.json"
        if not path.is_file():
            continue
        try:
            props = set((json.loads(path.read_text()).get("properties") or {}).keys())
        except ValueError:
            cat.problems.append({"path": path.relative_to(root).as_posix(), "message": "schema is not valid JSON"})
            continue
        for expr in (h.get("filter"), h.get("dedup_key")):
            for name in DATA_REF.findall(expr or ""):
                if name not in props:
                    cat.problems.append({
                        "path": f"events/{h['import_path'].split(':')[0].split('.')[-1]}.py", "code": "E081",
                        "message": f"{h['name']}: event '{h['type']}' has no field '{name}' (schema {path.name})",
                    })  # fmt: skip


def _manifest(
    root: Path, module: str, fn: Any, meta: dict[str, Any], doc: str, import_code: bool, *, library: bool = False
) -> NodeManifest:
    """A custom node's manifest. The organisation library's are typed `org.<name>` (a project's own `acme.x` and the
    library's never collide) and listed under Organisation library."""
    name = str(meta.get("name", ""))
    if not TYPE_NAME.match(name):
        raise ValueError(f"custom node name '{name}' must look like 'acme.my_node'")
    if library and not name.startswith(f"{LIBRARY_DIR}."):
        name = f"{LIBRARY_DIR}.{name}"
    return NodeManifest(
        type=name,
        kind="runtime",
        label=meta.get("label") or fn.name.replace("_", " ").capitalize(),
        category=LIBRARY_CATEGORY if library else meta.get("category") or "Workspace",
        icon=meta.get("icon") or "box",
        color=meta.get("color"),
        description=meta.get("description") or doc,
        outputs=[PortSpec(name="next", type="Flow")],
        config_schema=_config_schema(root, module, fn.name, meta.get("config"), import_code),
        reads=list(meta.get("reads") or []),
        writes=list(meta.get("writes") or []),
        side_effects=list(meta.get("side_effects") or []),
        impl=f"{module}:{fn.name}",
        provenance="workspace",
    )
