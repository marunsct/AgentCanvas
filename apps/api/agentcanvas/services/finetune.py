"""Fine-tuning export (G-10): good conversations as JSONL training examples.

Two sources, one file format at the end:

- **Accepted runs.** A run is accepted when people (annotation reviews, thumbs from API callers and share links) or,
  if asked, online evaluators scored it at least `min_score` on average and nobody gave it a thumbs-down. Its
  example is the run's turn as the model saw it: the input as the user message, then the tool calls the final model
  step asked for, their results, and its answer, taken from the events the run kept.
- **A dataset version.** Each example's input is the user message and its reference answer the assistant's.

An agent's model reads a system prompt and the conversation. The model of a step with a prompt of its own (Ask AI,
Decide with AI) reads one message only: that prompt with the workflow's fields filled in, so this is the user message
of its examples (`asked_by`), never the template. When what a field held at that moment is not known, the example is
left out and the reason said.

Formats: `openai` is OpenAI's chat fine-tuning format (`{"messages": [...], "tools": [...]}`, tool calls as
`tool_calls` with JSON-string arguments); `messages` is a plain one (`{"messages": [...], "metadata": {...}}`, tool
calls with their arguments as objects, scores and ids in `metadata`) for other trainers.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Run, RunScore, Thread, WorkflowVersion
from agentcanvas.expr import ExpressionError, decide_prompt, render_template
from agentcanvas.ir.models import Node, Workflow
from agentcanvas.registry import default_registry
from agentcanvas.runtime.trajectory import was_clipped
from agentcanvas.services import run_archive
from agentcanvas.services.run_search import strings
from agentcanvas.validation.analysis import node_writes, state_refs

Format = Literal["openai", "messages"]
HUMAN = ("annotation", "feedback")
MAX_EXAMPLES = 5000


class Skipped(BaseModel):
    ref: str
    reason: str


class Exported(BaseModel):
    examples: list[dict[str, Any]]
    skipped: list[Skipped] = Field(default_factory=list)


def user_text(input: Any) -> str:
    """The user's message in a run's input: the last user message of `messages`, else the input's strings."""
    messages = input.get("messages") if isinstance(input, dict) else None
    if isinstance(messages, str):
        return messages.strip()
    if isinstance(messages, list):
        for m in reversed(messages):
            if isinstance(m, dict) and m.get("role", m.get("type")) in ("user", "human"):
                return " ".join(strings(m.get("content"))).strip()
    if isinstance(input, dict):
        rest = {k: v for k, v in input.items() if k != "messages"}
        return "\n".join(strings(rest)).strip()
    return " ".join(strings(input)).strip()


class Unknown(Exception):
    """What the model read cannot be told: why."""


def _text(node: Node, key: str) -> str:
    text = node.config.get(key)
    return text.strip() if isinstance(text, str) else ""


def _asks(node: Node) -> bool:
    """A step whose model reads its prompt alone (Ask AI, Decide with AI): a person's step asks no model."""
    return node.type in ("core.llm", "core.decide") and bool(_text(node, "prompt"))


def answering(wf: Workflow | None, node_id: str | None = None, fields: Any = ()) -> Node | None:
    """The step an example teaches: the one that answered (a run), the one that writes the reference's field (a
    dataset), else the first with a prompt."""
    steps = [n for n in (wf.nodes if wf else []) if _asks(n) or _text(n, "system_prompt")]
    if node_id is not None and wf is not None and (found := next((n for n in wf.nodes if n.id == node_id), None)):
        return found
    writer = next((n for n in steps if n.config.get("output") in set(fields)), None)
    return writer or (steps[0] if steps else None)


def _writes(wf: Workflow, ids: set[str]) -> set[str]:
    reg = default_registry()
    return set().union(*(node_writes(n, m) for n in wf.nodes if n.id in ids and (m := reg.get(n.type))))


def _before(wf: Workflow, node_id: str) -> set[str]:
    """The steps that may run before this one."""
    found: set[str] = set()
    todo = [node_id]
    while todo:
        at = todo.pop()
        new = {e.source.node for e in wf.edges if e.kind != "wiring" and e.target.node == at} - found
        found |= new
        todo += new
    return found


def asked_by(wf: Workflow, node: Node, input: Any, events: list[dict[str, Any]] | None = None) -> str:
    """The message the model of `node` read: its prompt with the fields filled in, from the input and, for a run
    (its `events`), what the steps before it wrote as far as the run kept it. Raises `Unknown`."""
    state = {c.name: c.default for c in wf.state.channels if c.default is not None}
    state |= input if isinstance(input, dict) else {}
    if events is None:
        written = _writes(wf, _before(wf, node.id))
    else:
        ran = [e.get("node") for e in events if e.get("type") == "STEP_STARTED"]
        last = len(ran) - 1 - ran[::-1].index(node.id) if node.id in ran else len(ran)
        written = _writes(wf, {str(n) for n in ran[:last]})
        after = _writes(wf, {str(n) for n in ran[last:]})
        done = next((e for e in reversed(events) if e.get("type") == "RUN_FINISHED"), {}).get("output") or {}
        for name in written - after:  # its last value is the one the step read
            if name in done and not was_clipped(done[name]):
                state[name] = done[name]
                written = written - {name}
    prompt = _text(node, "prompt")
    if unknown := sorted(state_refs(prompt, "template") & written):
        gone = "wrote and the run did not keep" if events is not None else "writes: the example does not have it"
        raise Unknown(f"the prompt uses `{unknown[0]}`, which an earlier step {gone}")
    try:
        text = render_template(prompt, state)
    except ExpressionError as exc:
        raise Unknown(f"its prompt cannot be filled in: {exc}"[:300]) from None
    if node.type == "core.decide":
        text = decide_prompt(text, {c["route"]: c.get("description", "") for c in node.config.get("cases") or []})
    return text


def opening(
    wf: Workflow | None, node: Node | None, system: str | None, input: Any, events: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """The messages before the answer: the system message (`system`, typed by the person; None: the step's own) and
    what the user, or the step's prompt, said. Raises `Unknown`; without anything asked: no messages."""
    if wf is not None and node is not None and _asks(node):
        asked, own = asked_by(wf, node, input, events), ""
    else:
        asked, own = user_text(input), _text(node, "system_prompt") if node is not None else ""
    if not asked:
        return []
    said = system if system is not None else own
    return [*([{"role": "system", "content": said}] if said else []), {"role": "user", "content": asked}]


def accepted(scores: list[RunScore], min_score: float, include_online: bool) -> tuple[bool, str]:
    """Whether a run's scores accept it, and why not."""
    counted = [
        s for s in scores if s.score is not None and (s.source in HUMAN or (include_online and s.source == "online"))
    ]
    if not counted:
        return False, "nobody has scored it"
    if any(s.source == "feedback" and (s.score or 0) < 0.5 for s in counted):
        return False, "it got a thumbs-down"
    mean = sum(s.score or 0 for s in counted) / len(counted)
    if mean < min_score:
        return False, f"its scores average {mean:.2f}, under {min_score:g}"
    return True, ""


def turns(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The final model step's turns as normalised messages: assistant messages (with `tool_calls` as {name, arguments})
    and `tool` messages with the results, in order. Replies of helper agents are left out."""
    replies = [e for e in events if e.get("type") == "ac.model_reply"]
    if not replies:
        return []
    last = replies[-1].get("value") or {}
    node, own = last.get("canvas_node_id"), last.get("agent")  # the agent's own name: others are its helpers
    replies = [e for e in replies if (e.get("value") or {}).get("agent") == own]
    out: list[dict[str, Any]] = []
    tool_events = [e for e in events if e.get("type") == "ac.tool_io" and (e.get("value") or {}).get("agent") == own]
    used: set[int] = set()
    for e in replies:
        value = e.get("value") or {}
        if value.get("canvas_node_id") != node:
            continue
        reply = value.get("reply")
        calls = reply.get("tool_calls") if isinstance(reply, dict) else None
        text = reply.get("content") if isinstance(reply, dict) else reply
        if calls:
            out.append({"role": "assistant", "content": text or "", "tool_calls": [
                {"name": c.get("name"), "arguments": c.get("args") or {}} for c in calls]})  # fmt: skip
            for c in calls:
                for i, t in enumerate(tool_events):
                    tv = t.get("value") or {}
                    if i not in used and tv.get("tool") == c.get("name"):
                        used.add(i)
                        body = tv.get("output") if "error" not in tv else f"error: {tv['error']}"
                        content = body if isinstance(body, str) else json.dumps(body, default=str)
                        out.append({"role": "tool", "name": c.get("name"), "content": content})
                        break
        else:
            out.append({"role": "assistant", "content": str(text or "")})
    return out


def unanswered(messages: list[dict[str, Any]]) -> list[str]:
    """The tool calls without a result right after them (OpenAI refuses such a file: every call needs its answer)."""
    out: list[str] = []
    waiting: list[str] = []
    for m in messages:
        if m["role"] == "tool":
            if waiting:
                waiting.pop(0)
            continue
        out += waiting
        waiting = [str(c.get("name")) for c in m.get("tool_calls") or []] if m["role"] == "assistant" else []
    return out + waiting


def incomplete(run_events: list[dict[str, Any]], replies: list[dict[str, Any]]) -> str:
    """Why a run's recorded turn is not the whole conversation, or "" when it is."""
    if any(e.get("type") == "ac.truncated" for e in run_events):
        return "the run kept only its first events (it had too many): its conversation is cut short"
    if any(was_clipped(m.get("content")) or was_clipped(m.get("tool_calls")) for m in replies):
        return "a message or tool result was too long and kept cut short: it would teach a cut-off answer"
    if missing := unanswered(replies):
        return f"the tool call {missing[0]} has no recorded result"
    return ""


def _schema_of(value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int | float):
        return {"type": "number"}
    if isinstance(value, list):
        return {"type": "array"}
    if isinstance(value, dict):
        return {"type": "object"}
    return {"type": "string"}


def render(messages: list[dict[str, Any]], fmt: Format, metadata: dict[str, Any]) -> dict[str, Any]:
    """One training example in the chosen format."""
    if fmt == "messages":
        return {"messages": messages, "metadata": metadata}
    out_messages: list[dict[str, Any]] = []
    tools: dict[str, dict[str, Any]] = {}
    pending: list[str] = []  # ids of this assistant message's tool calls the next tool messages answer
    for n, m in enumerate(messages):
        if m["role"] == "assistant" and m.get("tool_calls"):
            pending = []  # an earlier message's unanswered calls never take this one's results
            calls = []
            for k, c in enumerate(m["tool_calls"]):
                cid = f"call_{n}_{k}"
                pending.append(cid)
                arguments = json.dumps(c["arguments"], default=str)
                calls.append({"id": cid, "type": "function", "function": {"name": c["name"], "arguments": arguments}})
                params = tools.setdefault(c["name"], {})
                for key, value in (c["arguments"] or {}).items():
                    params.setdefault(key, _schema_of(value))
            out_messages.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": calls})
        elif m["role"] == "tool":
            out_messages.append({"role": "tool", "tool_call_id": pending.pop(0) if pending else "call_0",
                                 "content": m["content"]})  # fmt: skip
        else:
            out_messages.append({"role": m["role"], "content": m["content"]})
    out: dict[str, Any] = {"messages": out_messages}
    if tools:  # inferred from the calls seen: the fine-tuning API wants the functions listed
        out["tools"] = [
            {"type": "function", "function": {"name": name, "parameters": {"type": "object", "properties": props}}}
            for name, props in tools.items()
        ]
    return out


class FinetuneService:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def from_runs(
        self,
        wf: Workflow | None,
        wf_id: str,
        *,
        run_ids: list[str] | None,
        fmt: Format,
        min_score: float,
        include_online: bool,
        system: str | None,
        limit: int,
    ) -> Exported:
        q = (
            select(Run)
            .join(Thread, Thread.id == Run.thread_id)
            .where(Thread.workflow_id == wf_id, Run.status == "success")
            .order_by(Run.started_at.desc())
        )
        if run_ids is not None:
            q = q.where(Run.id.in_(run_ids))
        runs = list((await self.s.scalars(q)).all())
        await run_archive.hydrate(runs)  # OPS-12: old runs are good training data too
        scores: dict[str, list[RunScore]] = {}
        if runs:
            found = await self.s.scalars(select(RunScore).where(RunScore.run_id.in_([r.id for r in runs])))
            for sc in found:
                scores.setdefault(sc.run_id, []).append(sc)
        ran = await self._versions(runs)
        out = Exported(examples=[])
        for run in runs:
            if len(out.examples) >= limit:
                break
            ok, why = accepted(scores.get(run.id, []), min_score, include_online)
            if not ok:
                if run_ids is not None:  # asked for by name: say why it is not in
                    out.skipped.append(Skipped(ref=run.id, reason=why))
                continue
            events = run.events or []
            its_wf = ran.get(run.workflow_version_id or "", wf)  # the prompt it ran with, not today's
            step = answering(its_wf, next((
                str((e.get("value") or {}).get("canvas_node_id")) for e in reversed(events)
                if e.get("type") == "ac.model_reply"), None))  # fmt: skip
            try:
                before = opening(its_wf, step, system, (run.recording or {}).get("input"), events)
            except Unknown as exc:
                out.skipped.append(Skipped(ref=run.id, reason=str(exc)))
                continue
            replies = turns(events)
            if step is not None and _asks(step):  # asked again in a loop: each time a conversation of its own
                replies = replies[-1:]
            if not before or not replies or replies[-1]["role"] != "assistant":
                out.skipped.append(Skipped(ref=run.id, reason="no recorded input and answer to learn from"))
                continue
            if why := incomplete(events, replies):
                out.skipped.append(Skipped(ref=run.id, reason=why))
                continue
            messages = [*before, *replies]
            human = [s for s in scores[run.id] if s.source in HUMAN]
            meta = {"run_id": run.id, "thread_id": run.thread_id, "workflow_id": wf_id,
                    "scores": {s.evaluator: s.score for s in scores[run.id]}, "reviewed_by": len(human)}  # fmt: skip
            out.examples.append(render(messages, fmt, meta))
        if run_ids is not None:
            known = {r.id for r in runs}
            out.skipped += [
                Skipped(ref=r, reason="not a successful run of this workflow") for r in run_ids if r not in known
            ]
        return out

    async def _versions(self, runs: list[Run]) -> dict[str, Workflow]:
        """The workflow versions the runs ran, by id."""
        ids = {r.workflow_version_id for r in runs if r.workflow_version_id}
        if not ids:
            return {}
        rows = await self.s.execute(select(WorkflowVersion.id, WorkflowVersion.ir).where(WorkflowVersion.id.in_(ids)))
        return {i: Workflow.model_validate(ir) for i, ir in rows.all()}

    @staticmethod
    def from_examples(
        examples: list[dict[str, Any]], ds_id: str, fmt: Format, system: str | None, wf: Workflow | None, limit: int
    ) -> Exported:
        out = Exported(examples=[])
        for ex in examples:
            if len(out.examples) >= limit:
                break
            reference = ex.get("reference")
            answer = " ".join(strings(reference)).strip()
            step = answering(wf, fields=reference if isinstance(reference, dict) else ())
            try:
                before = opening(wf, step, system, ex.get("input")) if answer else []
            except Unknown as exc:
                out.skipped.append(Skipped(ref=str(ex.get("id")), reason=str(exc)))
                continue
            if not before:
                out.skipped.append(
                    Skipped(ref=str(ex.get("id")), reason="the example has no input text or no reference answer")
                )
                continue
            messages = [*before, {"role": "assistant", "content": answer}]
            out.examples.append(
                render(messages, fmt, {"dataset_id": ds_id, "example_id": ex.get("id"), "split": ex.get("split")})
            )
        return out


def to_jsonl(examples: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(e, ensure_ascii=False, default=str) + "\n" for e in examples)
