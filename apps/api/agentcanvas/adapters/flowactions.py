"""Steps that act (Send email, HTTP request, Post message, Add row) in flows of the other frameworks, on the server.

A flow of CrewAI, Google ADK, the OpenAI Agents SDK, Mastra or the flow engine asks its host to act; the host asks this
module, which runs the very code a LangGraph step runs (adapters/langchain/actions.py) with the project's gateway: the
same preview, once-only claims, cap, kill switch, address checks, organisation guards and audit. The flow says only
which of its steps acts, with the fields as they are and the task it is (the same when a pause's answer is tried
again, see `supersteps`). The step's settings come from the workflow the server holds, never from the worker process.
"""

from __future__ import annotations

from typing import Any

from agentcanvas.adapters.langchain import actions as acts
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime import previews
from agentcanvas.runtime.types import RunSpec


def previewed(spec: RunSpec, resources: Any) -> bool:
    """Whether a run only shows what it would send: a test, a shadow or a dry run (and what continues one, see
    runtime/previews.py), or the key-less demo server."""
    return (
        spec.dry_run
        or spec.labels.get("origin") in previews.ORIGINS
        or getattr(resources, "dry_run", None) is not None
        or bool(getattr(resources, "preview_actions", False))
    )


class FlowActions:
    """The steps that act of one run, and the events they made since they were last asked for."""

    def __init__(self, wf: Workflow, resources: Any, spec: RunSpec):
        self.wf, self.resources, self.spec = wf, resources, spec
        self._events: list[dict[str, Any]] = []

    async def run(self, node_id: str, task: str, state: dict[str, Any]) -> dict[str, Any]:
        node = next((n for n in self.wf.nodes if n.id == node_id), None)
        if node is None or not acts.is_action(node.type):
            raise ValueError(f"'{node_id}' is not a step that acts")
        ctx = acts.context(node.id, node.name, self.resources)
        ctx.mode = "preview" if previewed(self.spec, self.resources) else "live"
        ctx.run_id, ctx.thread_id, ctx.task = self.spec.run_id, self.spec.thread_id, task
        ctx.emit = self._events.append
        return await acts.act(node.type, node.config, acts.flow_state(state), ctx)

    def drain(self) -> list[dict[str, Any]]:
        """The `ac.action` events of the actions made since the last call, as a LangGraph run's stream has them."""
        found, self._events[:] = list(self._events), []
        return [
            {"type": "CUSTOM", "name": "ac.action", "canvas_node_id": v.get("canvas_node_id"), "value": v}
            for v in found
        ]  # fmt: skip
