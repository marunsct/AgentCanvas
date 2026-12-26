"""The runtime for workflows designed for Google ADK (S29): what a generated ADK `Workflow` needs to run as the canvas
does.

A workflow becomes a native ADK 2 graph workflow (see `codegen`): one function node per block, joined by ADK's own
edges (`("START", a, b)`, route dicts for paths, a `JoinNode` where the canvas waits for every branch), and ADK
`Agent`s with `LiteLlm` models for the AI blocks, run as dynamic nodes (`ctx.run_node`). This module adds what the
canvas needs through the `@rt.step("<node id>")` decorator on each function:

* events: each step announces when it starts and finishes and what it changed, and the run ends with one
  RUN_FINISHED (or RUN_ERROR) carrying the output fields;
* fields: a step returns the fields it sets, merged with their reducers (append, sum, merge...) into the run's
  values, and passed on to ADK's session state as the step's `Event(state=...)`;
* paths: a path step returns its route, emitted as ADK's `Event(route=...)`;
* people: an approval or a question yields ADK's `RequestInput`, which pauses the workflow; the run is saved as a
  `Paused` value (JSON). Continuing it starts the workflow again from the saved fields and replays the steps that had
  finished (their routes come from the record, nothing runs twice) until the asking step gets the answer;
* a guard against endless loops: a step that runs more than `recursion_limit` times stops the run.

The same module runs inside AgentCanvas (in a worker process with ADK installed) and in exports. What differs is the
`Host`, which gives steps their models, tools, knowledge bases and workspace functions.

Only the standard library, `google-adk`, `pydantic`, `jsonschema` and `agentcanvas.expr` (vendored into
exports) are imported here.
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import inspect
import json
import os
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

os.environ.setdefault("OTEL_SDK_DISABLED", "true")  # runs are traced by AgentCanvas (or yours)
os.environ.setdefault("LITELLM_LOG", "ERROR")
# LiteLLM uses the price and header lists it ships with: no fetch from GitHub at each start
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
os.environ.setdefault("LITELLM_LOCAL_ANTHROPIC_BETA_HEADERS", "True")

from google.adk import Agent, Context, Event, Runner, Workflow
from google.adk.events import RequestInput
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.adk.sessions import InMemorySessionService
from google.adk.workflow import node as adk_node
from google.genai import types
from jsonschema import Draft202012Validator

from agentcanvas.expr import about, chosen, decide_prompt, decision, eval_condition, render_template

YES_WORDS = {"yes", "y", "true", "approve", "approved", "ok", "okay"}
ROLES = {"human": "user", "user": "user", "ai": "assistant", "assistant": "assistant", "system": "system"}
_MISSING: Any = object()


def render(template: str, state: Any) -> str:
    """A prompt or value with `{{ state.<field> }}` filled in (sandboxed Jinja)."""
    return render_template(template, dict(state))


def literal(text: str) -> Callable[[Any], str]:
    """An agent's instructions as they are: ADK would fill `{name}` in a plain string from the session state."""

    def instructions(context: Any) -> str:
        return text

    return instructions


class Host(Protocol):
    """What the steps of a workflow need from where they run."""

    def llm(self, resource: str, step: str, **settings: Any) -> BaseLlm:
        """The ADK model for the canvas model block `resource`, used by the step named `step`."""
        ...

    def tools(self, resources: list[str], step: str) -> list[Any]:
        """ADK tools (plain functions) for the canvas tool blocks `resources`."""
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


@dataclass
class Canvas:
    """What the canvas says about a workflow beyond its graph: its fields (reducer, default) and its output."""

    build: Callable[[], Workflow]
    name: str
    steps: dict[str, str]  # canvas node id -> block name
    channels: dict[str, tuple[str, Any]]
    outputs: list[str]
    recursion_limit: int = 25
    acts: bool = False  # a step sends something (an e-mail, a request, a message, a row)


@dataclass
class Paused:
    """A run waiting for a person: its fields, the steps that had finished and the step that asks (JSON-safe)."""

    values: dict[str, Any]
    node_id: str  # the step that asked
    occurrence: int  # which run of that step (a step in a loop asks once per round)
    done: list[list[Any]]  # [node id, occurrence, route or None] for each finished step, in order
    payload: dict[str, Any]
    interrupt_id: str
    answers: list[Any] = field(default_factory=list)  # earlier answers to the asking step
    calls: list[list[Any]] = field(default_factory=list)  # [tool, args, result] of the asking step's answered calls
    # the asking step's model answers so far (ADK `LlmResponse`s as JSON), given again in order when its turn runs
    # again: a real model drafts a new reply each time, so the call a person approved would never come back
    replies: list[Any] = field(default_factory=list)
    root: str | None = None  # names the run its steps that act belong to (a workflow without any has none)

    def to_json(self) -> str:
        doc = asdict(self)
        if self.root is None:  # nothing that acts: the pause stays readable by an earlier version
            del doc["root"]
        return json.dumps(doc, default=str)

    @classmethod
    def from_json(cls, text: str) -> Paused:
        return cls(**json.loads(text))


class Interrupted(Exception):
    """A step waits for a person."""

    def __init__(self, payload: dict[str, Any]):
        super().__init__("interrupted")
        self.payload = payload


class StopRun(Exception):
    """The run cannot go on (a step ran too many times, an agent made too many model calls)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def new_root(host: Any) -> str:
    """A name for a run whose steps act: they are never repeated under it. One begun by a host that only previews
    says so, and stays a preview when it is continued."""
    return ("preview-" if getattr(host, "preview", False) else "") + uuid.uuid4().hex


def paused_root(paused: Paused) -> str:
    return paused.root or paused.interrupt_id


def interrupt_kind(payload: dict[str, Any]) -> str:
    if "action_requests" in payload:
        return "tool_approval"
    return "approval" if payload.get("kind") == "approval" else "input"


def _reduce(reducer: str, old: Any, new: Any) -> Any:
    if reducer in ("append", "add_messages"):
        return [*(old or []), *(new if isinstance(new, list) else [new])]
    if reducer == "sum":
        return (old or 0) + (new or 0)
    if reducer == "merge":
        return {**(old or {}), **(new or {})}
    return new


def _copy(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str)) if isinstance(value, list | dict) else value


# ------------------------------------------------------------------ one run ----
_RUN: contextvars.ContextVar[_Execution] = contextvars.ContextVar("agentcanvas_adk_run")


class _Execution:
    """The run in progress: its values, events, the record of finished steps, and the answer to a pause."""

    def __init__(self, canvas: Canvas, host: Host, run_id: str, values: dict[str, Any],
                 resume: tuple[Paused, Any] | None):  # fmt: skip
        self.canvas, self.host, self.run_id, self.values = canvas, host, run_id, values
        self.events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self.seen: Counter[str] = Counter()
        # names this run for its steps that act (`task`); `preview-`: a run that only shows what it would send stays one
        self.root = (paused_root(resume[0]) if resume else new_root(host)) if canvas.acts else None
        self.done: list[list[Any]] = []
        self.replay: dict[tuple[str, int], str | None] = {}
        self.answers: tuple[str, int, list[Any]] | None = None  # the step that asked, and its answers so far
        # the asking step's tool calls: the one the person was asked about with their answer ([tool, args, answer]),
        # and the calls answered before ([tool, args, result], replayed instead of run again)
        self.calls: tuple[list[Any] | None, list[list[Any]]] = (None, [])
        self.replies: list[Any] = []  # the asking step's recorded model answers, replayed before it asks the model
        # node id, occurrence, payload, interrupt id, the step's answers so far, its answered tool calls, its model
        # answers
        self.asked: tuple[str, int, dict[str, Any], str, list[Any], list[list[Any]], list[Any]] | None = None
        if resume is not None:
            paused, answer = resume
            self.done = [list(d) for d in paused.done]
            self.replay = {(d[0], d[1]): d[2] for d in paused.done}
            self.answers = (paused.node_id, paused.occurrence, [*paused.answers, answer])
            request = (paused.payload.get("action_requests") or [None])[0]
            pending = [request.get("name"), request.get("args") or {}, answer] if isinstance(request, dict) else None
            self.calls = (pending, [list(c) for c in paused.calls])
            self.replies = list(paused.replies)

    def emit(self, event: dict[str, Any]) -> None:
        self.events.put_nowait(event)

    async def step(self, ctx: Context, node_id: str, fn: Callable[..., Awaitable[Any]], disabled: bool) -> Any:
        """Run one step: (fields it set, its route) or Interrupted."""
        self.seen[node_id] += 1
        n = self.seen[node_id]
        if (node_id, n) in self.replay:  # finished before the pause: its fields are in the saved values already
            return {}, self.replay[(node_id, n)]
        name = self.canvas.steps.get(node_id, fn.__name__)
        if n > self.canvas.recursion_limit:
            raise StopRun(
                "recursion_limit", f"stopped: '{name}' ran {self.canvas.recursion_limit} times without reaching END"
            )
        started = time.perf_counter()
        self.emit({"type": "STEP_STARTED", "stepName": name, "canvas_node_id": node_id, "task_id": f"{node_id}#{n}"})
        mine = self.answers is not None and self.answers[:2] == (node_id, n)
        answers = self.answers[2] if self.answers and mine else []
        run = Run(self, ctx, node_id, name, answers, calls=self.calls if mine else None,
                  replies=self.replies if mine else None)  # fmt: skip
        run.task = f"{self.root}:{n}"
        try:
            try:
                out = None if disabled else await fn(run)
            except Exception as exc:  # noqa: BLE001 - ADK may wrap a pause or a stop: unwrap it, else re-raise
                raise _cause(exc, Interrupted) or _cause(exc, StopRun) or exc from None
        except Interrupted as intr:
            interrupt_id = f"{self.run_id}:{node_id}"
            if self.asked is None:  # one question at a time: the first step that asks is the one continued
                self.asked = (node_id, n, intr.payload, interrupt_id, list(answers), run.answered_calls(),
                              run.model_replies())  # fmt: skip
            self.emit({
                "type": "STEP_FINISHED", "stepName": name, "canvas_node_id": node_id, "status": "interrupted",
                "task_id": f"{node_id}#{n}", "duration_ms": _ms(started),
            })  # fmt: skip
            self.emit({"type": "CUSTOM", "name": "ac.interrupt", "value": {
                "id": interrupt_id, "kind": interrupt_kind(intr.payload), "canvas_node_id": node_id,
                "payload": intr.payload}})  # fmt: skip
            raise
        except Exception:
            self.emit({
                "type": "STEP_FINISHED", "stepName": name, "canvas_node_id": node_id, "status": "error",
                "task_id": f"{node_id}#{n}", "duration_ms": _ms(started),
            })  # fmt: skip
            raise
        if isinstance(out, tuple):  # a Decide with AI step: the decision it saves, and the path it picks
            update, route = out
        else:
            route = out if isinstance(out, str) else None
            update = out if isinstance(out, dict) else {}
        merged = {}
        for k, v in update.items():
            merged[k] = self.values[k] = _reduce(self.canvas.channels.get(k, ("replace", None))[0],
                                                 self.values.get(k), v)  # fmt: skip
        self.done.append([node_id, n, route])
        self.emit({
            "type": "STEP_FINISHED", "stepName": name, "canvas_node_id": node_id, "status": "ok",
            "task_id": f"{node_id}#{n}", "duration_ms": _ms(started),
        })  # fmt: skip
        if update:
            self.emit({"type": "STATE_DELTA", "canvas_node_id": node_id, "delta": _copy(update)})
        return _copy(merged), route


def step(node_id: str, *, disabled: bool = False) -> Any:
    """Make `async def fn(run)` a node of an ADK workflow that runs as the canvas does: events, field merging, paths,
    pauses and replay. The function returns the fields it sets (a path step: its route; a Decide with AI step: both,
    as a pair)."""

    def decorate(fn: Callable[..., Awaitable[Any]]) -> Any:
        async def canvas_step(ctx: Context, node_input: Any = None) -> AsyncIterator[Any]:
            try:
                update, route = await _RUN.get().step(ctx, node_id, fn, disabled)
            except Interrupted as intr:
                yield RequestInput(message=str(intr.payload.get("prompt") or "Approve?"), payload=intr.payload)
                return
            if update or route is not None:
                yield Event(state=update or None, route=route)

        canvas_step.__name__ = canvas_step.__qualname__ = fn.__name__
        canvas_step.__doc__ = fn.__doc__
        # rerun_on_resume: agents run as dynamic child nodes (ctx.run_node), which ADK requires it for
        return adk_node(canvas_step, name=fn.__name__, rerun_on_resume=True)

    return decorate


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _first_text(values: dict[str, Any]) -> str:
    for m in reversed(values.get("messages") or []):
        content = m.get("content") if isinstance(m, dict) else getattr(m, "content", None)
        if isinstance(content, str) and content:
            return content
    return "start"


async def run(
    canvas: Canvas,
    host: Host,
    *,
    input: dict[str, Any] | None = None,
    resume: tuple[Paused, Any] | None = None,
    run_id: str = "run",
) -> AsyncIterator[dict[str, Any]]:
    """Run the workflow from the start with `input`, or continue a paused run with a person's answer. Yields AG-UI
    style events; the last one is RUN_FINISHED (outcome success or interrupt; a pause carries `paused`) or
    RUN_ERROR."""
    if resume is not None:
        values = _copy(resume[0].values)
    else:
        values = {k: _copy(default) for k, (_, default) in canvas.channels.items()}
        values.update(_copy(input or {}))
    ex = _Execution(canvas, host, run_id, values, resume)
    token = _RUN.set(ex)
    outcome: dict[str, Any] = {}
    app = "".join(c if c.isalnum() else "_" for c in canvas.name).strip("_") or "canvas"

    async def go() -> None:
        try:
            sessions = InMemorySessionService()
            runner = Runner(app_name=app, node=canvas.build(), session_service=sessions)
            session = await sessions.create_session(app_name=app, user_id="canvas", state=_copy(values))
            message = types.Content(role="user", parts=[types.Part(text=_first_text(values))])
            async for _ in runner.run_async(user_id="canvas", session_id=session.id, new_message=message):
                pass  # the steps report through `ex.events`
        except StopRun as exc:
            outcome["error"] = {"type": "RUN_ERROR", "code": exc.code, "message": str(exc)}
        except Exception as exc:  # noqa: BLE001 - every failure ends the run as RUN_ERROR
            stop = _cause(exc, StopRun)
            if stop is not None:
                outcome["error"] = {"type": "RUN_ERROR", "code": stop.code, "message": str(stop)}
            else:
                outcome["error"] = {"type": "RUN_ERROR", "code": "error", "message": f"{type(exc).__name__}: {exc}"}
        finally:
            ex.events.put_nowait(None)

    task = asyncio.create_task(go())
    try:
        while (ev := await ex.events.get()) is not None:
            yield ev
    finally:
        _RUN.reset(token)
        if not task.done():
            task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    out = outputs(canvas, ex.values)
    if "error" in outcome:
        yield outcome["error"]
    elif ex.asked is not None:
        node_id, occurrence, payload, interrupt_id, answers, calls, replies = ex.asked
        paused = Paused(values=_copy(ex.values), node_id=node_id, occurrence=occurrence, done=list(ex.done),
                        payload=payload, interrupt_id=interrupt_id, answers=_copy(answers),
                        calls=_copy(calls), replies=_copy(replies), root=ex.root)  # fmt: skip
        info = {"id": interrupt_id, "kind": interrupt_kind(payload), "canvas_node_id": node_id, "payload": payload}
        yield {
            "type": "RUN_FINISHED", "outcome": "interrupt", "breakpoint": False, "interrupts": [info],
            "next": [node_id], "checkpoint_id": None, "output": out, "paused": paused,
        }  # fmt: skip
    else:
        yield {
            "type": "RUN_FINISHED", "outcome": "success", "breakpoint": False, "interrupts": [], "next": [],
            "checkpoint_id": None, "output": out,
        }  # fmt: skip


def _cause[E: BaseException](exc: BaseException, kind: type[E]) -> E | None:
    """An exception of `kind` raised inside ADK, which may wrap it (or group it with others)."""
    seen: set[int] = set()
    todo: list[BaseException] = [exc]
    while todo:
        e = todo.pop()
        if id(e) in seen:
            continue
        seen.add(id(e))
        if isinstance(e, kind):
            return e
        todo += [x for x in (e.__cause__, e.__context__) if x is not None]
        todo += list(getattr(e, "exceptions", ()))
        error = getattr(e, "error", None)
        if isinstance(error, BaseException):
            todo.append(error)
    return None


def outputs(canvas: Canvas, values: dict[str, Any]) -> dict[str, Any]:
    return {k: _copy(values[k]) for k in canvas.outputs if k in values}


# ------------------------------------------------------------------ steps ----
class _Replayed(BaseLlm):
    """A step's model that records its answers and, when the step's turn runs again after a person answered, gives
    the recorded ones again before it asks the model: the agent then makes the very tool call the person approved
    (a real model would draft new arguments, and the person would be asked again and again)."""

    inner: BaseLlm
    turn: Any  # the `Run` of the step

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncIterator[LlmResponse]:
        turn: Run = self.turn
        if turn._replay:
            recorded = turn._replay.pop(0)
            turn._replies.append(recorded)
            for answer in recorded:
                yield LlmResponse.model_validate(answer)
            return
        given: list[Any] = []
        try:
            async for answer in self.inner.generate_content_async(llm_request, stream=stream):
                given.append(answer.model_dump(mode="json", exclude_none=True))
                yield answer
        finally:
            if given:
                turn._replies.append(given)


class Run:
    """What one step can do: call models and agents, pick a path, ask a person, search, run code."""

    def __init__(
        self,
        ex: _Execution,
        ctx: Context,
        node_id: str,
        name: str,
        answers: list[Any] | None = None,
        *,
        calls: tuple[list[Any] | None, list[list[Any]]] | None = None,
        replies: list[Any] | None = None,
    ):
        self._ex, self.ctx, self.node_id, self.name = ex, ctx, node_id, name
        self.task = ""  # which run of the step this is: the same when it runs again after a failed continuation
        self._answers = list(answers or [])  # a person's answers to this step, oldest first
        self._answer = self._answers[-1] if self._answers else _MISSING  # an approval or question: the latest
        pending, earlier = calls or (None, [])
        self._pending = pending  # [tool, args, answer]: the call a person was asked about, and their answer
        self._earlier = [list(c) for c in earlier]  # [tool, args, result] of calls answered before, not replayed yet
        self._answered: list[list[Any]] = []  # [tool, args, result] of the calls answered so far in this run
        self._replay = list(replies or [])  # model answers recorded before the pause, given again first
        self._replies: list[Any] = []  # every model answer of this turn, recorded and replayed

    def answered_calls(self) -> list[list[Any]]:
        """The step's tool calls a person answered (approved, edited or rejected), with their results."""
        return [*self._answered, *self._earlier]

    @property
    def state(self) -> dict[str, Any]:
        """The run's fields as this step sees them."""
        return self._ex.values

    # ---- models and tools ----
    def model_replies(self) -> list[Any]:
        """The step's model answers so far, oldest first (saved with a pause, replayed when the turn runs again)."""
        return list(self._replies)

    def llm(self, resource: str, **settings: Any) -> BaseLlm:
        inner = self._ex.host.llm(resource, self.name, **settings)
        return _Replayed(model=inner.model, inner=inner, turn=self)  # ADK puts `model` in the request: the same name

    def tools(self, resources: list[str], *, approve: list[str] | None = None) -> list[Any]:
        """ADK tools for the canvas tool blocks `resources`; the calls of the tools named in `approve` wait for a
        person (they approve, edit the arguments or reject the call)."""
        wanted = set(approve or [])  # tool block names (or the names of their tools)
        return [
            self._approved(t) if res in wanted or t.__name__ in wanted else t
            for res in resources
            for t in self._ex.host.tools([res], self.name)
        ]

    def _approved(self, tool: Callable[..., Any]) -> Callable[..., Awaitable[Any]]:
        name = tool.__name__

        @functools.wraps(tool)
        async def ask_first(**args: Any) -> Any:
            # the agent's whole turn runs again after each answer: a call answered before gives its result again
            for i, (done, done_args, result) in enumerate(self._earlier):
                if done == name and _same(done_args, args):
                    self._answered.append(self._earlier.pop(i))
                    return result
            pending = self._pending
            if pending is None or pending[0] != name or not _same(pending[1], args):  # a new call: ask about it
                request = {"name": name, "args": args, "description": f"{self.name} wants to call {name}"}
                raise Interrupted({
                    "action_requests": [request], "canvas_node_id": self.node_id,
                    "review_configs": [{"action_name": name, "allowed_decisions": ["approve", "edit", "reject"]}],
                })  # fmt: skip
            self._pending = None  # an answer counts for the very call the person saw, once
            decision = _decision(pending[2])
            kind = decision.get("type", "approve")
            if kind not in ("approve", "edit"):
                result: Any = str(decision.get("message") or "A person rejected this tool call.")
            else:
                given = ((decision.get("edited_action") or {}).get("args") or args) if kind == "edit" else args
                out = tool(**given)
                result = await out if inspect.isawaitable(out) else out
            self._answered.append([name, _copy(args), _copy(result)])
            return result

        return ask_first

    def call_limit(self, limit: int) -> Callable[..., None]:
        """A `before_model_callback` that stops the run when an agent asks its model more than `limit` times."""
        calls = [0]

        def check(callback_context: Any, llm_request: Any) -> None:
            calls[0] += 1
            if calls[0] > limit:
                raise StopRun("model_call_limit", f"stopped: '{self.name}' asked its model more than {limit} times")

        return check

    # ---- AI ----
    async def text(self, llm: BaseLlm, prompt: str) -> str:
        """One answer from the model to `prompt` (an "Ask AI" step)."""
        request = LlmRequest(model=llm.model, contents=[types.Content(role="user", parts=[types.Part(text=prompt)])])
        texts: list[str] = []
        async for reply in llm.generate_content_async(request):
            if reply.error_message:
                raise RuntimeError(f"the model failed: {reply.error_message}")
            if reply.content and not reply.partial:
                texts += [p.text for p in reply.content.parts or [] if p.text and not p.thought]
        return "".join(texts)

    async def agent(
        self, agent: Agent, messages: Any, *, output: str = "messages", structured: bool = False
    ) -> dict[str, Any]:
        """An agent's turn in the conversation `messages`, run as a dynamic node of the workflow: its answer is
        appended to `output` (and, with structured output, also written to `structured_response`)."""
        result = await self.ctx.run_node(agent, node_input=conversation(messages))
        if structured and result is not None and not isinstance(result, str):
            data = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
            reply = {"type": "ai", "role": "assistant", "content": json.dumps(data, ensure_ascii=False),
                     "name": agent.name}  # fmt: skip
            return {output: [reply], "structured_response": data}
        text = result if isinstance(result, str) else json.dumps(result, default=str) if result is not None else ""
        return {output: [{"type": "ai", "role": "assistant", "content": text, "name": agent.name}]}

    # ---- paths ----
    def route(self, cases: list[tuple[str, str]], default: str = "default") -> str:
        """The first route whose CEL rule matches the fields (else `default`)."""
        return next((r for when, r in cases if eval_condition(when, self.state)), default)

    def decide_prompt(self, prompt: str, choices: dict[str, str]) -> str:
        """What a Decide with AI step asks its model: the rendered question, the options and the answer's shape."""
        return decide_prompt(prompt, choices)

    def decide(
        self, reply: str, choices: dict[str, str], *, output: str, default: str = "default",
        min_confidence: float | None = None,
    ) -> tuple[dict[str, Any], str]:  # fmt: skip
        """The model's decision, saved in `output`, and the route it picks: its choice, or `default` when it made
        none or is less sure than `min_confidence`."""
        made = decision(reply, choices)
        return {output: made}, chosen(made, default, min_confidence)

    # ---- people ----
    def approval(self, *, show: str, output: str, also: Sequence[str] = ()) -> dict[str, Any]:
        """Pause until a person approves or rejects `show` (and maybe edits it), reading `also` beside it."""
        if self._answer is _MISSING:
            raise Interrupted(
                {
                    "kind": "approval",
                    "canvas_node_id": self.node_id,
                    "value": self.state.get(show),
                    **about(self.state, also),
                }
            )
        decision = self._answer if isinstance(self._answer, dict) else {"approved": self._answer}
        approved = decision.get("approved")
        if isinstance(approved, str):  # "no" / "false" must not read as approval
            approved = approved.strip().lower() in YES_WORDS
        out: dict[str, Any] = {output: bool(approved)}
        if decision.get("value") is not None:
            out[show] = decision["value"]
        return out

    def ask(self, *, prompt: str, output: str, schema: dict[str, Any] | None = None) -> dict[str, Any]:
        """Pause until a person answers `prompt`; an answer that does not fit `schema` is asked again."""
        request: dict[str, Any] = {"kind": "input", "canvas_node_id": self.node_id,
                                   "prompt": render(prompt, self.state)}  # fmt: skip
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
        found = await self._ex.host.search(knowledge_base, query, mode=mode, top_k=top_k, min_score=min_score)
        out: dict[str, Any] = {output: found}
        if sources_output:
            out[sources_output] = [{k: r.get(k) for k in ("cite", "title", "source", "page")} for r in found]
        return out

    async def script(self, import_path: str) -> dict[str, Any]:
        return dict(await self._ex.host.script(import_path, _copy(self.state)) or {})

    # ---- acting ----
    async def action(self, type_: str, config: dict[str, Any]) -> dict[str, Any]:
        """Send an e-mail, make a web request, post a message or add a row, as `config` says with the run's fields.
        Where the flow runs does it, once: previewed in a test, refused past the run's limits."""
        done = await self._ex.host.action(self.node_id, self.name, type_, config, _copy(self.state), task=self.task)
        return dict(done or {})


# ------------------------------------------------------------------ helpers ----
def _same(a: Any, b: Any) -> bool:
    """The same tool arguments (compared as JSON)."""
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def _decision(answer: Any) -> dict[str, Any]:
    """A person's answer to one tool call as a decision (approve, edit or reject)."""
    if isinstance(answer, dict) and isinstance(answer.get("decisions"), list):
        found = answer["decisions"][:1] or [False]
        d = found[0]
        return d if isinstance(d, dict) else {"type": "approve" if d else "reject"}
    if isinstance(answer, dict):
        answer = answer.get("approved")
    if isinstance(answer, str):
        answer = answer.strip().lower() in YES_WORDS
    return {"type": "approve" if answer else "reject"}


def conversation(messages: Any) -> str:
    """What an agent is asked: the latest message, after the earlier turns of the conversation if any."""
    if isinstance(messages, str):
        return messages
    turns = []
    for given in messages or []:
        if isinstance(given, str):
            turns.append(("user", given))
            continue
        m = given if isinstance(given, dict) else {"type": getattr(given, "type", "human"),
                                                   "content": getattr(given, "content", str(given))}  # fmt: skip
        role = ROLES.get(str(m.get("role") or m.get("type") or "user"))
        content = m.get("content")
        if role not in ("user", "assistant") or content in (None, ""):
            continue
        if not isinstance(content, str):
            content = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
        turns.append((role, content))
    if not turns:
        return "Go ahead."
    if len(turns) == 1:
        return turns[0][1]
    earlier = "\n".join(f"{role}: {text}" for role, text in turns[:-1])
    return f"The conversation so far:\n{earlier}\n\nThe latest message:\n{turns[-1][1]}"


def new_id() -> str:
    return uuid.uuid4().hex
