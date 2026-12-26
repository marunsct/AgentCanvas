"""Code generator: IR -> readable Python module (the code users export and deploy).

Renders the same Execution Plan the interpreter runs (ADR 0004), formatted with ruff so output is
deterministic (TR-COMP-01).
"""

from __future__ import annotations

import pprint
import re
import subprocess
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from agentcanvas import designs, guardrails
from agentcanvas.adapters.langchain.interpreter import wait_settings
from agentcanvas.adapters.langchain.plan import lower
from agentcanvas.connectors import lower as lowering
from agentcanvas.errors import Unavailable, WorkflowHasErrors
from agentcanvas.filecontent import file_fields
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import Registry
from agentcanvas.validation import has_errors, validate
from agentcanvas.workspace.store import ruff_path

_env = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
    trim_blocks=False,
    lstrip_blocks=False,
)
_env.filters["py"] = repr  # emit Python literals (e.g. 'text'), not JSON
_env.filters["pp"] = lambda v: pprint.pformat(v, width=100, sort_dicts=True)
_LINE_BREAKS = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]")


def one_line(value: object) -> str:
    """Text for a comment or docstring of generated code: a line break in a name or label would end the comment
    and turn the rest into code."""
    return _LINE_BREAKS.sub(" ", str(value))


def doc_line(value: object) -> str:
    """Text for a line of a generated Python docstring: also no backslash escapes and no quote that ends it."""
    return one_line(value).replace("\\", "\\\\").replace('"', '\\"')


def ts_doc_line(value: object) -> str:
    """Text for a line of a generated TypeScript `/** */` comment: no `*/` that ends it."""
    return one_line(value).replace("*/", "*\\/")


_env.filters["line"] = one_line

CompileError = WorkflowHasErrors  # backwards-compatible name


def generate(wf: Workflow, *, format_code: bool = True, registry: Registry | None = None) -> str:
    if lowering.has_blocks(wf):  # business app blocks: as the export carries them (web API tools)
        wf = lowering.lower(wf)
    diags = validate(wf, registry)
    if has_errors(diags):
        errors = [d.model_dump() for d in diags if d.severity == "error"]
        raise WorkflowHasErrors("; ".join(f"{d['code']} {d['message']}" for d in errors), errors=errors)
    plan = lower(wf, registry)
    source = _env.get_template("graph.py.j2").render(
        plan=plan,
        options=_options,
        refs=_refs,
        sub_fn=_sub_fn,
        sub_prefix=_sub_prefix,
        agent_frameworks=designs.AGENT_FRAMEWORKS,
        file_fields=file_fields,
        pii_types=list(guardrails.PII_TYPES),
        moderation_categories=list(guardrails.MODERATION_CATEGORIES),
        wait_settings=wait_settings,
    )
    return ruff_format(source) if format_code else source


def _options(options: dict[str, Any]) -> str:
    """`**ac.node_options(...)` call for a node, or '' when it has no policies/error route."""
    args = {k: v for k, v in options.items() if v is not None}
    if not args:
        return ""
    return ", **ac.node_options(" + ", ".join(f"{k}={v!r}" for k, v in sorted(args.items())) + ")"


def _refs(names: list[str], many: set[str]) -> str:
    """Render wired resource names as a Python list body; list-valued resources are spread (`*github`)."""
    return ", ".join(f"*{n}" if n in many else n for n in names)


def _sub_fn(path: list[str] | tuple[str, ...]) -> str:
    """Builder function of a (nested) subgraph: `_build_research__summarize`."""
    return "_build_" + "__".join(path)


def _sub_prefix(path: list[str] | tuple[str, ...]) -> str:
    return "_" + "__".join(path).upper() + "_"


RUFF_TIMEOUT_S = 30.0


def ruff_format(source: str) -> str:
    """Format with ruff so output is deterministic and readable (requires `ruff` installed). A ruff that does not
    answer is stopped: the request fails (503) instead of holding its thread, or the event loop, for good."""
    try:
        proc = subprocess.run(
            [ruff_path(), "format", "-"], input=source, capture_output=True, text=True, check=False,
            timeout=RUFF_TIMEOUT_S,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise Unavailable(f"formatting the generated code took longer than {RUFF_TIMEOUT_S:g} s: try again") from None
    if proc.returncode != 0:
        raise WorkflowHasErrors(f"generated code is not valid Python:\n{proc.stderr}")
    return proc.stdout
