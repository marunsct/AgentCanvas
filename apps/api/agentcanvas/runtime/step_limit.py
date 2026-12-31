"""The most steps a run may take: the lower of the workflow's own limit (its settings) and this server's
(AGENTCANVAS_RECURSION_LIMIT). Applied to the workflow as a run starts, so every framework stops at it in its own way;
the saved workflow, its versions and its exports keep the limit the workflow asks for."""

from __future__ import annotations

from typing import Any

from agentcanvas.ir.models import Workflow, WorkflowSettings

OWN = WorkflowSettings().recursion_limit  # a workflow that names none


def capped(wf: Workflow, most: int | None) -> Workflow:
    """`wf` with no step limit above `most`, its groups of steps (subgraphs) included; `wf` itself when none is."""
    if most is None or not _over(wf.settings.recursion_limit, wf.nodes, most):
        return wf
    doc = wf.model_dump(mode="json")
    _lower(doc, most)
    return Workflow.model_validate(doc)


def _over(own: int, nodes: Any, most: int) -> bool:
    if own > most:
        return True
    return any(_over(_limit(inner), inner.get("nodes") or [], most) for n in nodes if (inner := _inner(n)))


def _limit(doc: dict[str, Any]) -> int:
    return int((doc.get("settings") or {}).get("recursion_limit") or OWN)


def _inner(node: Any) -> dict[str, Any] | None:
    config = node.get("config") if isinstance(node, dict) else node.config
    inner = (config or {}).get("workflow")
    return inner if isinstance(inner, dict) else None


def _lower(doc: dict[str, Any], most: int) -> None:
    doc["settings"] = {**(doc.get("settings") or {}), "recursion_limit": min(_limit(doc), most)}
    for node in doc.get("nodes") or []:
        if inner := _inner(node):
            _lower(inner, most)


def explained(message: Any, asked: int, most: int) -> str:
    """The error of a run the server's limit stopped, saying whose limit it was."""
    return (
        f"{message} This server lets no run take more than {most} steps (AGENTCANVAS_RECURSION_LIMIT); the workflow "
        f"allows {asked}."
    )
