"""Code generators refuse a workflow with errors (2026-12-23 review, A6), as the LangGraph one always has.

The adapters validate (with the project's own blocks) before they generate, and the runner before it runs; a direct
call of a framework's `codegen.generate` did not, so a step without its prompt or model ended in a KeyError or a
ValueError deep inside the generator, or in code that could never run. They call `require_valid` first, unless the
caller has validated (`validated=True`).
"""

from __future__ import annotations

from agentcanvas.errors import WorkflowHasErrors
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import Registry, default_registry


def require_valid(wf: Workflow, registry: Registry | None = None) -> None:
    from agentcanvas.validation import validate

    errors = [d.model_dump() for d in validate(wf, registry or default_registry()) if d.severity == "error"]
    if errors:
        raise WorkflowHasErrors("; ".join(f"{d['code']} {d['message']}" for d in errors), errors=errors)
