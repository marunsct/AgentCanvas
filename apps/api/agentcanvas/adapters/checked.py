"""Code generators refuse a workflow with errors (2026-12-23 review, A6), as the LangGraph one always has.

The adapters validate (with the project's own blocks) before they generate, and the runner before it runs; a direct
call of a framework's `codegen.generate` did not, so a step without its prompt or model ended in a KeyError or a
ValueError deep inside the generator, or in code that could never run. They call `require_valid` first, unless the
caller has validated (`validated=True`).
"""

from __future__ import annotations

from agentcanvas.errors import InvalidInput, WorkflowHasErrors
from agentcanvas.ir.models import Node, Workflow
from agentcanvas.registry import Registry, default_registry


def python_only(node: Node, framework: str) -> None:
    """A JavaScript code step carries over to LangGraph (Node.js per call) and Mastra (natively) only: the other
    frameworks' flows call Python, so generating code for one is refused rather than left to fail as it runs."""
    if node.type == "core.script" and node.config.get("language") == "javascript":
        raise InvalidInput(
            f"'{node.name}' is a JavaScript code step, which does not carry over to {framework}: run the workflow on "
            "LangGraph or Mastra, or write the step in Python"
        )


def require_valid(wf: Workflow, registry: Registry | None = None) -> None:
    from agentcanvas.validation import build_errors, validate

    errors = [d.model_dump() for d in build_errors(validate(wf, registry or default_registry()))]
    if errors:
        raise WorkflowHasErrors("; ".join(f"{d['code']} {d['message']}" for d in errors), errors=errors)
