"""The API's own imports are its declared dependencies (FIX-2): a package the code imports at the top of a module is
in pyproject.toml's `dependencies`, not only there because something else happens to need it today (pyyaml came
in by cel-python, uvicorn[standard] and fastmcp until it was listed). A few packages are part of a declared
package's own interface and come with it; the framework runtimes import their framework in its own environment."""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

API = Path(__file__).resolve().parents[1]
CODE = API / "agentcanvas"

# module -> why it need not be listed: it is part of the interface of a package that is
PART_OF = {
    "starlette": "FastAPI is built on it (its Request, responses and middleware)",
    "anyio": "httpx and Starlette run on it",
    "typing_extensions": "pydantic's own typing backports",
    "lark": "cel-python's parser: its errors are lark's",
    "lxml": "signxml works on lxml trees",
    "mcp": "langchain[mcp]'s MCP client",
    "mcp_types": "langchain[mcp]'s MCP client",
    "fastmcp": "langchain[mcp]'s MCP client",
    "httpx2": "the MCP client's HTTP library (langchain[mcp])",
}
# framework adapters whose runtime runs in the framework's own environment (make <framework>), not the API's
OWN_ENVIRONMENT = {"agno", "crewai", "google_adk", "llamaindex", "microsoft_agent_framework", "pydantic_ai", "strands"}


def _name(requirement: str) -> str:
    return re.split(r"[\[<>=!~ ;]", requirement, maxsplit=1)[0].lower().replace("_", "-")


def _top_level_imports(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split(".")[0])
    return out


def test_every_third_party_import_at_module_level_is_a_declared_dependency():
    declared = {_name(r) for r in tomllib.loads((API / "pyproject.toml").read_text())["project"]["dependencies"]}
    dists = metadata.packages_distributions()
    undeclared: list[str] = []
    for path in sorted(CODE.rglob("*.py")):
        rel = path.relative_to(CODE)
        if rel.parts[0] == "adapters" and len(rel.parts) > 2 and rel.parts[1] in OWN_ENVIRONMENT:
            continue
        for module in sorted(_top_level_imports(path)):
            if module in sys.stdlib_module_names or module in {"agentcanvas", "__future__"} or module in PART_OF:
                continue
            provided_by = {_name(d) for d in dists.get(module, [])}
            if not provided_by & declared:
                undeclared.append(f"{rel}: {module} ({', '.join(sorted(provided_by)) or 'not installed'})")
    assert not undeclared, "list these in apps/api/pyproject.toml dependencies:\n" + "\n".join(undeclared)


def test_the_packages_that_come_with_another_are_still_used():
    """An entry of PART_OF no module imports any more is dropped, so the list stays short."""
    used = set().union(*(_top_level_imports(p) for p in CODE.rglob("*.py")))
    assert set(PART_OF) <= used, set(PART_OF) - used
