"""What a sample test would really do, in a form a person can read (N6): the wizard's "Try the sample".

A saved test stops where its run stops, so "it waits for a person, as it should" was all a wizard could say: not the
e-mail, the message or the row the job is for. `follow` goes on from there: it answers each approval with Approve, as
a dry run of the same test conversation, so nothing after it acts either, and reads from the runs' events what waited,
what would have been sent, and what came out. The test's own pass or fail is decided before, at its first stop.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from agentcanvas.db.models import TestCase
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime.types import ResumeSpec
from agentcanvas.services import approval_links
from agentcanvas.services.apps import ResultItem, result_of
from agentcanvas.services.share import answer_text, input_shape

MAX_STOPS = 5  # approvals one sample goes past
APPROVALS = ("approval", "tool_approval")


class WaitsFor(BaseModel):
    step: str = Field(description="the step's label")
    kind: str = Field(description="approval, tool_approval or input")
    value: Any = Field(default=None, description="what the person would see: the text, fields or tool calls")


class WouldSend(BaseModel):
    step: str
    kind: str = Field(description="email, message, row, http, connector, or tool for an agent's own tool")
    summary: str
    fields: dict[str, Any] = Field(default_factory=dict, description="what it would send, by field")


class Outcome(BaseModel):
    waits_for: list[WaitsFor] = Field(default_factory=list, description="what a person would be asked, in order")
    sends: list[WouldSend] = Field(default_factory=list, description="what it would send or save; nothing was")
    answer: str = Field(default="", description="what the run answered, when it sends nothing")
    result: list[ResultItem] = Field(default_factory=list)
    stopped: str | None = Field(default=None, description="why the sample could not be followed to its end")


def labels(wf: Workflow) -> dict[str, str]:
    """Each step's label by its id and its name, inside loops and subworkflows too."""
    out: dict[str, str] = {}

    def walk(nodes: Any) -> None:
        for n in nodes or []:
            if not isinstance(n, dict):
                continue
            label = n.get("label") or str(n.get("name") or n.get("id")).replace("_", " ").capitalize()
            out.setdefault(str(n.get("id")), label)
            out.setdefault(str(n.get("name")), label)
            for v in n.values():
                if isinstance(v, dict) and isinstance(v.get("nodes"), list):
                    walk(v["nodes"])

    doc = wf.model_dump(mode="json", by_alias=True)
    walk(doc.get("nodes"))
    for sub in (doc.get("subgraphs") or {}).values() if isinstance(doc.get("subgraphs"), dict) else []:
        walk((sub or {}).get("nodes"))
    return out


def _finished(events: list[dict[str, Any]]) -> tuple[str, dict[str, Any], list[dict[str, Any]], str | None]:
    """How a run ended: its status, output, pauses and error."""
    for ev in reversed(events):
        if ev["type"] == "RUN_FINISHED":
            return ev.get("status") or "success", ev.get("output") or {}, ev.get("interrupts") or [], None
        if ev["type"] == "RUN_ERROR":
            return "error", {}, [], ev.get("message") or "the run failed"
    return "error", {}, [], "the run was stopped"


def _sends(events: list[dict[str, Any]], names: dict[str, str]) -> list[WouldSend]:
    out = []
    for ev in events:
        v = ev.get("value")
        if ev["type"] != "CUSTOM" or not isinstance(v, dict):
            continue
        if ev.get("name") == "ac.action" and v.get("status") == "preview":
            step = names.get(str(v.get("canvas_node_id"))) or names.get(str(v.get("node"))) or str(v.get("node") or "")
            fields = v.get("would_send")
            out.append(
                WouldSend(
                    step=step, kind=str(v.get("kind") or ""), summary=str(v.get("summary") or ""),
                    fields={k: x for k, x in fields.items() if x not in (None, "", [], {})}
                    if isinstance(fields, dict) else {},
                )
            )  # fmt: skip
        elif ev.get("name") == "ac.dry_run":
            tool, args = str(v.get("tool") or ""), v.get("args")
            fields = args if isinstance(args, dict) else {}
            out.append(WouldSend(step=names.get(tool, tool), kind="tool", summary=f"use {tool}", fields=fields))
    return out


async def follow(
    runner: Any, wf: Workflow, case: TestCase, events: list[dict[str, Any]], thread_id: str, user_id: str | None,
    timeout_s: float, version_id: str | None = None, code_commit: str | None = None,
) -> Outcome:  # fmt: skip
    """The outcome of a sample whose first run left `events` on `thread_id`."""
    names = labels(wf)
    out = Outcome(sends=_sends(events, names))
    status, output, pauses, error = _finished(events)
    while status == "interrupted" and pauses:
        pause = next((p for p in pauses if p.get("kind") in APPROVALS), pauses[0])
        kind, payload = str(pause.get("kind") or "input"), pause.get("payload")
        payload = payload if isinstance(payload, dict) else {"value": payload}
        value = payload.get("action_requests") if kind == "tool_approval" else payload.get("value")
        if kind == "input":
            value = payload.get("prompt") or payload.get("question")
        step = names.get(str(pause.get("canvas_node_id"))) or ""
        out.waits_for.append(WaitsFor(step=step, kind=kind, value=value))
        if kind not in APPROVALS:
            return out  # it needs an answer nobody can guess: the question is the outcome
        if len(out.waits_for) > MAX_STOPS:
            out.stopped = f"it asks more than {MAX_STOPS} times"
            return out
        try:
            handle = await runner.start(
                wf, thread_id=thread_id, resume=ResumeSpec(approval_links.decision(kind, payload, "approve", None),
                                                           pause.get("id")),
                mode="debug", dry_run=True, mocks=case.mocks or None, pins=case.pins or None, user_id=user_id,
                decided_by=user_id, origin="test", version_id=version_id, code_commit=code_commit,
            )  # fmt: skip
        except Exception as exc:  # noqa: BLE001 - said to the person who tried it
            out.stopped = str(exc)
            return out
        if await handle.done_within(timeout_s) is not None:
            await runner.cancel(handle.run_id)
            out.stopped = f"it took longer than {timeout_s:g} s"
            return out
        events = handle.events
        out.sends += _sends(events, names)
        status, output, pauses, error = _finished(events)
    if status != "success":
        out.stopped = error or f"the run ended as {status}"
        return out
    if not out.sends:
        out.answer = answer_text(output, input_shape(wf, None))
        out.result = [] if out.answer else result_of(wf, None, output)
    return out
