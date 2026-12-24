"""What a run's public streams may show while it works (AIQ-02b): a deployment's API stream, share links and AG-UI.

Text is written before the safety checks after it have looked at it. So when a check applies to the run's answer
(a safety block anywhere in the workflow, subflows included, or an organisation output guard that covers the
run), nothing written along the way leaves the server: the caller gets the answer once it is checked, in the last
event. Otherwise only the text of the AI steps and agents that finish the run streams (`answer_steps`), never
drafts, classifiers or tool reasoning.

The editor's own streams (a builder's test runs) show everything, as before.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from agentcanvas.ir.models import Workflow

GUARD_PREFIX = "guard."
STREAMED = ("core.llm", "core.agent")  # steps whose written text is the answer when they finish the run
# the notes a guarded run's API stream still carries: how the run goes, never what it writes before the checks
SAFE_CUSTOM = {"ac.policy", "ac.queued", "ac.usage", "ac.route", "ac.guard", "ac.warning", "ac.interrupt"}
STEP_KEYS = ("type", "stepName", "canvas_node_id", "status", "task_id", "seq")


def has_guard_block(wf: Workflow) -> bool:
    """A safety block anywhere in the workflow, subflows included."""
    found = False

    def walk(value: Any) -> None:
        nonlocal found
        if found:
            return
        if isinstance(value, dict):
            if isinstance(value.get("type"), str) and value["type"].startswith(GUARD_PREFIX):
                found = True
                return
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    walk(wf.model_dump(mode="json"))
    return found


def output_guarded(handle: Any) -> bool:
    """An organisation output guard covers the run (services/org_guards.py)."""
    guards = getattr(handle, "guards", None)
    return bool(guards is not None and getattr(guards, "output_guarded", False))


def guarded(wf: Workflow, handle: Any = None) -> bool:
    """The run's answer is checked before it leaves: nothing written along the way may stream."""
    return output_guarded(handle) or has_guard_block(wf)


def answer_steps(wf: Workflow, handle: Any = None) -> set[str]:
    """The steps whose text may reach a caller as it is written: AI steps and agents that finish the run. None when
    the run is `guarded`: the caller gets only the final, checked answer."""
    if guarded(wf, handle):
        return set()
    last = {e.source.node for e in wf.edges if e.kind == "flow" and e.target.node == "END"}
    return {n.id for n in wf.nodes if n.type in STREAMED and n.id in last}


def public_event(ev: dict[str, Any]) -> dict[str, Any] | None:
    """A guarded run's event as its API stream may carry it, or None: steps without their data, and the run's
    outcome (whose answer the guards checked)."""
    kind = ev.get("type")
    if kind in ("RUN_STARTED", "RUN_FINISHED", "RUN_ERROR"):
        return ev
    if kind in ("STEP_STARTED", "STEP_FINISHED"):
        return {k: ev[k] for k in STEP_KEYS if k in ev}
    if kind == "CUSTOM" and ev.get("name") in SAFE_CUSTOM:
        return ev
    return None


async def public_events(events: AsyncIterator[dict[str, Any]], *, guarded: bool) -> AsyncIterator[dict[str, Any]]:
    """A run's events for its API stream: all of them, or for a guarded run only `public_event`s."""
    async for ev in events:
        if not guarded:
            yield ev
        elif (shown := public_event(ev)) is not None:
            yield shown
