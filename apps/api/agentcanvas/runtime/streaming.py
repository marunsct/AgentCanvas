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

from agentcanvas import outside
from agentcanvas.ir.models import Workflow

GUARD_PREFIX = "guard."
STREAMED = ("core.llm", "core.agent")  # steps whose written text is the answer when they finish the run
# the notes a guarded run's streams still carry, and which of their fields: how the run goes, never what it writes
# before the checks. A field that is not named here does not leave. A pause says that it waits (`ac.interrupt`); what
# it asks comes with RUN_FINISHED, whose copy the organisation's guards checked.
SAFE_CUSTOM: dict[str, tuple[str, ...]] = {
    "ac.policy": ("environment", "breaches"),
    "ac.queued": ("position", "limit", "server", "project"),
    "ac.usage": (
        "canvas_node_id", "model", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
        "cost_usd", "latency_ms", "cached", "failed",
    ),
    "ac.route": ("resource", "chosen", "default", "by", "reason", "considered"),
    "ac.guard": (
        "source", "guard", "guard_id", "stage", "node", "provider", "outcome", "categories", "latency_ms",
    ),
    "ac.warning": ("kind", "resource", "unpinned", "added", "changed", "outcome", "message"),
    "ac.interrupt": ("id", "kind", "canvas_node_id"),
}  # fmt: skip
STEP_KEYS = ("type", "stepName", "canvas_node_id", "status", "task_id", "seq")
CUSTOM_KEYS = ("type", "name", "canvas_node_id", "seq")
ERROR_KEYS = ("type", "code", "runId", "threadId", "usage", "duration_ms", "seq")
STOPPED = "' stopped the run"  # guardrails.stop_message, before its reasons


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


def _error(ev: dict[str, Any]) -> dict[str, Any]:
    """A guarded run's RUN_ERROR: the text of an exception may quote what a step wrote ("'<answer>' is not a number",
    a format check's findings), so only what failed is said. The run's page has the whole message."""
    if ev.get("code") != "error":
        return ev  # the server's own words (a limit, a guard that withheld the answer, a cancelled run)
    message = str(ev.get("message") or "")
    kind, sep, rest = message.partition(": ")
    if kind == "GuardrailError" and rest.startswith("Safety check '") and STOPPED in rest:
        said = rest.partition(STOPPED)[0] + STOPPED
    else:
        said = f"the run failed ({kind})" if sep and kind.isidentifier() else "the run failed"
    return {**{k: v for k, v in ev.items() if k in ERROR_KEYS}, "message": said}


def _unchecked(finished: dict[str, Any], checked: bool) -> bool:
    return finished.get("outcome") == "interrupt" and not checked


def caller_output(handle: Any, finished: dict[str, Any]) -> dict[str, Any] | None:
    """The output of a run's RUN_FINISHED as its caller reads it from a plain answer (`runs/wait`, the run's GET, its
    callback, MCP, A2A, an app): the same as its stream carries. At a pause of a guarded run that no organisation
    guard checked, none (`public_event`)."""
    wf = getattr(handle, "workflow", None)
    if wf is not None and _unchecked(finished, output_guarded(handle)) and has_guard_block(wf):
        return None
    return finished.get("output")


def public_event(ev: dict[str, Any], *, checked: bool = False) -> dict[str, Any] | None:
    """A guarded run's event as its public streams may carry it, or None: steps without their data, and the run's
    outcome. `checked`: the organisation's output guards looked at the outcome, a pause's included. Without them only
    the workflow's own safety blocks check, and at a pause those after it have not: the fields written so far stay
    inside, and the caller gets only what the pause asks."""
    kind = ev.get("type")
    if kind == "RUN_STARTED":
        return ev
    if kind == "RUN_ERROR":
        return _error(ev)
    if kind == "RUN_FINISHED":
        return {**ev, "output": None} if _unchecked(ev, checked) else ev
    if kind in ("STEP_STARTED", "STEP_FINISHED"):
        return {k: ev[k] for k in STEP_KEYS if k in ev}
    if kind == "CUSTOM" and (fields := SAFE_CUSTOM.get(str(ev.get("name")))) is not None:
        value = ev.get("value")
        shown = {k: value[k] for k in fields if k in value} if isinstance(value, dict) else {}
        return {**{k: ev[k] for k in CUSTOM_KEYS if k in ev}, "value": shown}
    return None


async def public_events(
    events: AsyncIterator[dict[str, Any]], *, guarded: bool, checked: bool = False
) -> AsyncIterator[dict[str, Any]]:
    """A run's events for a public stream: all of them, or for a guarded run only `public_event`s."""
    async for whole in events:
        ev = outside.event(whole)  # no policy's or safety rule's name, no server setting (agentcanvas/outside.py)
        if ev is None:
            continue
        if not guarded:
            yield ev
        elif (shown := public_event(ev, checked=checked)) is not None:
            yield shown
