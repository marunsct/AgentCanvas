"""The flow runtime for workflows designed for the OpenAI Agents SDK (S25).

The SDK has agents, tools and handoffs but no graph, so a workflow becomes plain Python (see `codegen`): one `Agent`
per AI block, one async function per block, and a `Flow` that names the steps and what follows each. This module
runs that `Flow` in supersteps, the way the canvas draws it: steps side by side run in the same round, a "wait for
all" step waits for every branch, paths follow the first CEL rule that matches (a "Decide with AI" step's path is
the choice its model made), and fields merge with their reducers. AI steps are `Runner.run` calls; a tool that needs
approval pauses the run with the SDK's own `RunState`, which is saved with the pause and approved or rejected when a
person answers.

A paused run is a `Paused` value that turns into JSON and back, so the caller decides where it lives (AgentCanvas
keeps it in memory, an exported project in a file). The same module runs inside AgentCanvas and in exports: what
differs is the `Host`, which gives steps their models, tools, knowledge bases and workspace functions.

Only the standard library, `agents`, `jsonschema` and `agentcanvas.expr` (vendored into exports) are imported here.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from agents import Agent, MaxTurnsExceeded, Model, Runner, RunState, set_tracing_disabled
from jsonschema import Draft202012Validator

from agentcanvas.expr import about, chosen, decide_prompt, decision, eval_condition, render_template

set_tracing_disabled(True)  # runs are traced by AgentCanvas (or your own tracer), never sent to OpenAI's

YES_WORDS = {"yes", "y", "true", "approve", "approved", "ok", "okay"}
ROLES = {"human": "user", "user": "user", "ai": "assistant", "assistant": "assistant", "system": "system"}
_MISSING: Any = object()


def render(template: str, state: dict[str, Any]) -> str:
    """A prompt or value with `{{ state.<field> }}` filled in (sandboxed Jinja)."""
    return render_template(template, state)


class Host(Protocol):
    """What the steps of a flow need from where they run."""

    def model(self, resource: str, step: str) -> Any:
        """The agents `Model` for the canvas model block `resource`, used by the step named `step`."""
        ...

    def tools(self, resources: list[str], approve: list[str], step: str) -> list[Any]:
        """Agents tools for the canvas tool blocks `resources`; those named in `approve` need a person's yes."""
        ...

    async def search(
        self, knowledge_base: str, query: str, *, mode: str, top_k: int, min_score: float
    ) -> list[dict[str, Any]]: ...

    async def script(self, import_path: str, state: dict[str, Any]) -> dict[str, Any]: ...

    async def action(
        self, node_id: str, name: str, type_: str, config: dict[str, Any], state: dict[str, Any], *, task: str
    ) -> dict[str, Any]:
        """Run a step that acts (`type_`, e.g. "action.email"); `task` is the same when the step runs again after a
        failed continuation, so the host never sends the same thing twice."""
        ...


class FallbackModel(Model):
    """A model block with backup models (S26): a call that fails goes to the next model in order, and the first
    answer wins. A streamed answer fails over only before its first event."""

    def __init__(self, models: list[Any]):
        self.models = models

    async def get_response(self, *args: Any, **kwargs: Any) -> Any:
        for i, model in enumerate(self.models):
            try:
                return await model.get_response(*args, **kwargs)
            except Exception:
                if i == len(self.models) - 1:
                    raise
        raise AssertionError("unreachable")

    async def stream_response(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        for i, model in enumerate(self.models):
            started = False
            try:
                async for event in model.stream_response(*args, **kwargs):
                    started = True
                    yield event
                return
            except Exception:
                if started or i == len(self.models) - 1:
                    raise


class Interrupted(Exception):
    """A step waits for a person. `native` is what the step needs to continue (an agent's saved `RunState`)."""

    def __init__(self, payload: dict[str, Any], native: str | None = None):
        super().__init__("interrupted")
        self.payload = payload
        self.native = native


StepFn = Callable[[dict[str, Any], "Run"], Awaitable[dict[str, Any]]]


@dataclass
class Step:
    name: str
    type: str
    run: StepFn | None = None  # None: a path (router) or "wait for all" (join), which change nothing
    cases: list[tuple[str, str]] = field(default_factory=list)  # router: (CEL rule, route), first match wins
    default: str = "default"
    decides: str | None = None  # a Decide with AI step: the field its decision is saved in, which picks the path
    min_confidence: float | None = None  # ... below which it takes `default`
    disabled: bool = False


@dataclass
class Flow:
    name: str
    steps: dict[str, Step]  # canvas node id -> step
    start: list[str]
    next: dict[str, list[str] | dict[str, list[str]]]  # node id -> following ids (a router: per route)
    channels: dict[str, tuple[str, Any]]  # field -> (reducer, default)
    outputs: list[str]
    recursion_limit: int = 25
    max_turns: int = 10  # model calls one agent step may make

    @property
    def acts(self) -> bool:
        """Whether a step sends something (an e-mail, a request, a message, a row)."""
        return any(s.type.startswith("action.") for s in self.steps.values())

    def following(self, node_id: str, values: dict[str, Any]) -> list[str]:
        nxt = self.start if node_id == "START" else self.next.get(node_id, [])
        if isinstance(nxt, dict):
            step = self.steps[node_id]
            if step.decides is not None:
                route = chosen(values.get(step.decides), step.default, step.min_confidence)
            else:
                route = next((r for when, r in step.cases if eval_condition(when, values)), step.default)
            return list(nxt.get(route, []))
        return list(nxt)

    def before(self, node_id: str) -> set[str]:
        out = {src for src, nxt in self.next.items() for ids in _targets(nxt) if node_id in ids}
        return out | ({"START"} if node_id in self.start else set())


def _targets(nxt: list[str] | dict[str, list[str]]) -> list[list[str]]:
    return list(nxt.values()) if isinstance(nxt, dict) else [nxt]


@dataclass
class Paused:
    """A run waiting for a person: where it stopped and what it had done (JSON-safe)."""

    values: dict[str, Any]
    node_id: str  # the step that asked
    frontier: list[str]  # steps still to run in that round (the asking one first)
    done: list[str]
    payload: dict[str, Any]
    interrupt_id: str
    steps: int
    native: str | None = None  # the asking step's own state (an agent's RunState)
    next_round: list[str] = field(default_factory=list)  # steps the round's finished steps lead to
    arrived: dict[str, list[str]] = field(default_factory=dict)  # "wait for all" step -> branches in since it ran
    root: str | None = None  # names the run its steps that act belong to (a workflow without any has none)

    def to_json(self) -> str:
        doc = asdict(self)
        if self.root is None:  # nothing that acts: the pause stays readable by an earlier version
            del doc["root"]
        return json.dumps(doc, default=str)

    @classmethod
    def from_json(cls, text: str) -> Paused:
        return cls(**json.loads(text))


def _reduce(reducer: str, old: Any, new: Any) -> Any:
    if reducer in ("append", "add_messages"):
        return [*(old or []), *(new if isinstance(new, list) else [new])]
    if reducer == "sum":
        return (old or 0) + (new or 0)
    if reducer == "merge":
        return {**(old or {}), **(new or {})}
    return new


def new_root(host: Any) -> str:
    """A name for a run whose steps act: they are never repeated under it. One begun by a host that only previews
    says so, and stays a preview when it is continued."""
    return ("preview-" if getattr(host, "preview", False) else "") + uuid.uuid4().hex


def interrupt_kind(payload: dict[str, Any]) -> str:
    if "action_requests" in payload:
        return "tool_approval"
    return "approval" if payload.get("kind") == "approval" else "input"


# ------------------------------------------------------------------ running ----
async def run(
    flow: Flow,
    host: Host,
    *,
    input: dict[str, Any] | None = None,
    resume: tuple[Paused, Any] | None = None,
    run_id: str = "run",
) -> AsyncIterator[dict[str, Any]]:
    """Run `flow` from the start with `input`, or continue a paused run with a person's answer. Yields AG-UI style
    events; the last one is RUN_FINISHED (outcome success or interrupt; a pause carries `paused`) or RUN_ERROR."""
    if resume is not None:
        paused, answer = resume
        values, frontier, done, steps = _copy(paused.values), list(paused.frontier), set(paused.done), paused.steps
        answers = {paused.node_id: answer}
        native = {paused.node_id: paused.native} if paused.native else {}
        rounds = _Rounds(list(paused.next_round), {k: set(v) for k, v in paused.arrived.items()}, resumed=True)
        root = paused.root or (paused.interrupt_id if flow.acts else None)
    else:
        values = {k: _copy(default) for k, (_, default) in flow.channels.items()}
        values.update(_copy(input or {}))
        rounds = _Rounds([], {})
        frontier = [n for n in rounds.lead(flow, "START", values) if n != "END"]
        done, steps, answers, native = set(), 0, {}, {}
        root = new_root(host) if flow.acts else None
    try:
        async for ev in _loop(flow, host, values, frontier, done, steps, answers, native, run_id, rounds, root):
            yield ev
    except Exception as exc:  # noqa: BLE001 - every failure ends the run as RUN_ERROR
        yield {"type": "RUN_ERROR", "code": "error", "message": f"{type(exc).__name__}: {exc}"}


async def _loop(
    flow: Flow,
    host: Host,
    values: dict[str, Any],
    frontier: list[str],
    done: set[str],
    steps: int,
    answers: dict[str, Any],
    native: dict[str, str],
    run_id: str,
    rounds: _Rounds,
    root: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    while frontier := rounds.ready(flow, frontier):
        steps += 1
        if steps > flow.recursion_limit:
            yield {
                "type": "RUN_ERROR",
                "code": "recursion_limit",
                "message": f"stopped after {flow.recursion_limit} steps without reaching END",
            }
            return
        following, rounds.following = rounds.following, []
        for i, node_id in enumerate(frontier):
            step = flow.steps[node_id]
            yield {"type": "STEP_STARTED", "stepName": step.name, "canvas_node_id": node_id, "task_id": node_id}
            started = time.perf_counter()
            ctx = Run(flow, host, node_id, step.name, answers.get(node_id, _MISSING), native.get(node_id))
            ctx.task = f"{root}:{steps}"
            try:
                update = {} if step.disabled or step.run is None else await step.run(values, ctx)
            except Interrupted as intr:
                info = {
                    "id": f"{run_id}:{node_id}",
                    "kind": interrupt_kind(intr.payload),
                    "canvas_node_id": node_id,
                    "payload": intr.payload,
                }
                paused = Paused(
                    values=_copy(values), node_id=node_id, frontier=[node_id, *frontier[i + 1 :]],
                    done=sorted(done), payload=intr.payload, interrupt_id=info["id"], steps=steps - 1,
                    native=intr.native, next_round=following,
                    arrived={k: sorted(v) for k, v in rounds.arrived.items() if v}, root=root,
                )  # fmt: skip
                yield {
                    "type": "STEP_FINISHED", "stepName": step.name, "canvas_node_id": node_id, "status": "interrupted",
                    "task_id": node_id, "duration_ms": _ms(started),
                }  # fmt: skip
                yield {"type": "CUSTOM", "name": "ac.interrupt", "value": info}
                yield {
                    "type": "RUN_FINISHED", "outcome": "interrupt", "breakpoint": False, "interrupts": [info],
                    "next": [node_id], "checkpoint_id": None, "output": outputs(flow, values), "paused": paused,
                }  # fmt: skip
                return
            answers.pop(node_id, None)
            native.pop(node_id, None)
            for k, v in update.items():
                values[k] = _reduce(flow.channels.get(k, ("replace", None))[0], values.get(k), v)
            done.add(node_id)
            yield {
                "type": "STEP_FINISHED", "stepName": step.name, "canvas_node_id": node_id, "status": "ok",
                "task_id": node_id, "duration_ms": _ms(started),
            }  # fmt: skip
            if update:
                yield {"type": "STATE_DELTA", "canvas_node_id": node_id, "delta": update}
            for nxt in rounds.lead(flow, node_id, values):
                if nxt not in following:
                    following.append(nxt)
        frontier = [n for n in following if n != "END"]
    yield {
        "type": "RUN_FINISHED", "outcome": "success", "breakpoint": False, "interrupts": [], "next": [],
        "checkpoint_id": None, "output": outputs(flow, values),
    }  # fmt: skip


@dataclass
class _Rounds:
    """Which steps run next (the same rule as `agentcanvas.adapters.supersteps`, which this file cannot import because
    exports vendor it). A "wait for all" step runs once every branch into it has arrived since it last ran (a loop
    waits again on each pass); one still waiting when nothing else is left is dropped, as when a path skipped one of
    its branches. A resumed round goes on as it was, and the round after it is kept apart, so no step runs twice."""

    following: list[str]
    arrived: dict[str, set[str]]
    resumed: bool = False

    def lead(self, flow: Flow, node_id: str, values: dict[str, Any]) -> list[str]:
        nxt = flow.following(node_id, values)
        for target in nxt:
            if target in flow.steps and flow.steps[target].type == "core.join":
                self.arrived.setdefault(target, set()).add(node_id)
        return nxt

    def ready(self, flow: Flow, frontier: list[str]) -> list[str]:
        if self.resumed:
            self.resumed = False
            return frontier
        out = []
        for node_id in frontier:
            if flow.steps[node_id].type != "core.join":
                out.append(node_id)
            elif flow.before(node_id) <= self.arrived.get(node_id, set()):
                self.arrived[node_id] = set()
                out.append(node_id)
        return out


def outputs(flow: Flow, values: dict[str, Any]) -> dict[str, Any]:
    return {k: values[k] for k in flow.outputs if k in values}


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _copy(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str)) if isinstance(value, list | dict) else value


# ------------------------------------------------------------------ steps ----
class Run:
    """What one step of a flow can do: call agents, ask a person, search, run workspace code."""

    def __init__(
        self, flow: Flow, host: Host, node_id: str, name: str, answer: Any = _MISSING, native: str | None = None
    ):
        self.flow, self.host, self.node_id, self.name = flow, host, node_id, name
        self._answer, self._native = answer, native
        self.task = ""  # which run of the step this is: the same when it runs again after a failed continuation

    # ---- models and tools ----
    def model(self, resource: str) -> Any:
        return self.host.model(resource, self.name)

    def tools(self, resources: list[str], approve: list[str] | None = None) -> list[Any]:
        return self.host.tools(resources, list(approve or []), self.name)

    # ---- AI ----
    async def text(self, agent: Agent[Any], prompt: str) -> str:
        """One answer from `agent` to `prompt` (an "Ask AI" step)."""
        result = await Runner.run(agent, prompt, max_turns=self.flow.max_turns)
        return str(result.final_output)

    def decide_prompt(self, prompt: str, choices: dict[str, str]) -> str:
        """What a Decide with AI step asks its model: the rendered question, the options and the answer's shape."""
        return decide_prompt(prompt, choices)

    def decision(self, reply: str, choices: dict[str, str], *, output: str) -> dict[str, Any]:
        """The model's decision, saved in `output`; FLOW follows its choice (see `Step.decides`)."""
        return {output: decision(reply, choices)}

    async def agent(
        self,
        agent: Agent[Any],
        messages: Any,
        *,
        output: str = "messages",
        structured: bool = False,
        max_turns: int | None = None,
        stop_at_limit: bool = True,
    ) -> dict[str, Any]:
        """An agent's turn in the conversation `messages`: its answer is appended to `output` (and, with an output
        type, also written to `structured_response`). Tools that need approval pause the run here. After
        `max_turns` model calls the agent stops with a note (or, `stop_at_limit=False`, the run fails)."""
        turns = max_turns or self.flow.max_turns
        try:
            final = await self._agent(agent, messages, turns)
        except MaxTurnsExceeded:
            if not stop_at_limit:
                raise
            note = f"Stopped: {agent.name} reached its limit of {turns} model calls before finishing."
            return {output: [{"type": "ai", "role": "assistant", "content": note, "name": agent.name}]}
        if structured and hasattr(final, "model_dump"):
            data = final.model_dump(mode="json")
            text = json.dumps(data, ensure_ascii=False)
            reply = {"type": "ai", "role": "assistant", "content": text, "name": agent.name}
            return {output: [reply], "structured_response": data}
        return {output: [{"type": "ai", "role": "assistant", "content": str(final), "name": agent.name}]}

    async def _agent(self, agent: Agent[Any], messages: Any, turns: int) -> Any:
        if self._native is not None and self._answer is not _MISSING:  # a person answered the tool approvals
            saved = json.loads(json.loads(self._native)["state"])
            pending = (await RunState.from_json(agent, saved)).get_interruptions()
            decisions = _decisions(self._answer, len(pending))
            asked = [_args(item) for item in pending]
            for i, decision in enumerate(decisions):
                if decision.get("type") == "edit":  # the SDK runs a call as the state has it: change it there
                    asked[i] = (decision.get("edited_action") or {}).get("args") or {}
                    _with_arguments(saved, str(pending[i].call_id), asked[i], f"call_{uuid.uuid4().hex[:24]}")
            state = await RunState.from_json(agent, saved)
            if [_args(item) for item in state.get_interruptions()] != asked:  # calls without an id of their own
                raise ValueError("the edited tool call could not be told apart from another one: nothing was run")
            for item, decision in zip(state.get_interruptions(), decisions, strict=True):
                if decision.get("type", "approve") in ("approve", "edit"):
                    state.approve(item)
                else:
                    state.reject(item, rejection_message=str(decision.get("message") or "Rejected by a person."))
            result = await Runner.run(agent, state, max_turns=turns)
        else:
            result = await Runner.run(agent, to_input(messages), max_turns=turns)
        if result.interruptions:
            requests = [
                {"name": item.tool_name, "args": _args(item),
                 "description": f"{agent.name} wants to call {item.tool_name}"}
                for item in result.interruptions
            ]  # fmt: skip
            review = [{"action_name": r["name"], "allowed_decisions": ["approve", "edit", "reject"]} for r in requests]
            raise Interrupted(
                {"action_requests": requests, "review_configs": review, "canvas_node_id": self.node_id},
                native=json.dumps({"state": result.to_state().to_string()}),
            )
        return result.final_output

    # ---- people ----
    def approval(self, state: dict[str, Any], *, show: str, output: str, also: Sequence[str] = ()) -> dict[str, Any]:
        """Pause until a person approves or rejects `show` (and maybe edits it), reading `also` beside it."""
        if self._answer is _MISSING:
            raise Interrupted(
                {"kind": "approval", "canvas_node_id": self.node_id, "value": state.get(show), **about(state, also)}
            )
        decision = self._answer if isinstance(self._answer, dict) else {"approved": self._answer}
        approved = decision.get("approved")
        if isinstance(approved, str):  # "no" / "false" must not read as approval
            approved = approved.strip().lower() in YES_WORDS
        out: dict[str, Any] = {output: bool(approved)}
        if decision.get("value") is not None:
            out[show] = decision["value"]
        return out

    def ask(
        self, state: dict[str, Any], *, prompt: str, output: str, schema: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Pause until a person answers `prompt`; an answer that does not fit `schema` is asked again."""
        request: dict[str, Any] = {"kind": "input", "canvas_node_id": self.node_id, "prompt": render(prompt, state)}
        if schema:
            request["response_schema"] = schema
        if self._answer is _MISSING:
            raise Interrupted(request)
        if schema:
            problems = sorted(Draft202012Validator(schema).iter_errors(self._answer), key=str)
            if problems:
                raise Interrupted({**request, "error": problems[0].message})
        return {output: self._answer}

    # ---- knowledge and code ----
    async def search(
        self,
        knowledge_base: str,
        query: str,
        *,
        output: str,
        mode: str = "hybrid",
        top_k: int = 5,
        min_score: float = 0.0,
        sources_output: str | None = None,
    ) -> dict[str, Any]:
        found = await self.host.search(knowledge_base, query, mode=mode, top_k=top_k, min_score=min_score)
        out: dict[str, Any] = {output: found}
        if sources_output:
            out[sources_output] = [{k: r.get(k) for k in ("cite", "title", "source", "page")} for r in found]
        return out

    async def script(self, import_path: str, state: dict[str, Any]) -> dict[str, Any]:
        return dict(await self.host.script(import_path, dict(state)) or {})

    # ---- acting ----
    async def action(self, type_: str, config: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        """Send an e-mail, make a web request, post a message or add a row, as `config` says with the run's fields.
        Where the flow runs does it, once: previewed in a test, refused past the run's limits."""
        done = await self.host.action(self.node_id, self.name, type_, config, _copy(state), task=self.task)
        return dict(done or {})


# ------------------------------------------------------------------ helpers ----
def to_input(messages: Any) -> Any:
    """A conversation as the SDK's input items: canvas, LangChain-style and OpenAI-style messages all work."""
    if isinstance(messages, str):
        return messages
    items = []
    for given in messages or []:
        if isinstance(given, str):
            items.append({"role": "user", "content": given})
            continue
        m = given if isinstance(given, dict) else {"type": getattr(given, "type", "human"),
                                                   "content": getattr(given, "content", str(given))}  # fmt: skip
        role = ROLES.get(str(m.get("role") or m.get("type") or "user"))
        content = m.get("content")
        if role is None or content in (None, ""):
            continue  # tool messages and empty tool-call turns: the SDK keeps its own within a run
        if not isinstance(content, str):
            content = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
        items.append({"role": role, "content": content})
    return items


def _decisions(answer: Any, count: int) -> list[dict[str, Any]]:
    """A person's answer to tool approvals as one decision per call (a bare yes/no applies to all)."""
    if isinstance(answer, dict) and isinstance(answer.get("decisions"), list):
        found = [d if isinstance(d, dict) else {"type": "approve" if d else "reject"} for d in answer["decisions"]]
        return (found + [found[-1] if found else {"type": "reject"}] * count)[:count]
    if isinstance(answer, dict):
        answer = answer.get("approved")
    if isinstance(answer, str):
        answer = answer.strip().lower() in YES_WORDS
    return [{"type": "approve" if answer else "reject"}] * count


def _args(item: Any) -> dict[str, Any]:
    raw = item.arguments
    try:
        args = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {"input": raw}
    return args if isinstance(args, dict) else {"input": args}


def _with_arguments(saved: Any, call_id: str, args: dict[str, Any], new_id: str) -> None:
    """Make the tool call `call_id` one with other arguments everywhere in a saved run (`RunState.to_json`): the call
    that is to run, and the conversation, so the model reads what was really asked of the tool. The call gets an id of
    its own: the SDK keeps which arguments an id was used with and refuses others."""
    if isinstance(saved, list):
        for item in saved:
            _with_arguments(item, call_id, args, new_id)
    elif isinstance(saved, dict):
        if saved.get("call_id") == call_id and "arguments" in saved:
            saved["arguments"], saved["call_id"] = json.dumps(args, ensure_ascii=False), new_id
        for item in saved.values():
            _with_arguments(item, call_id, args, new_id)
