"""C-ACT: steps that act (HTTP request, Send email, Post message, Add row) keep their promises on every framework.

A flow that writes to somebody must do so the same way whatever runs it: a test, a shadow or a dry run only shows what
it would send, also after a person approved it; a send happens once, also when a continuation fails and is tried again;
a run makes no more than its cap, nothing once it is being stopped, and never reaches an internal address; each live
action is recorded. Each case drives an adapter's `execute` with an `Outbox` in place of the project's gateway (its
sends are answered from memory) and returns the problems it found. `tests/test_conformance.py` runs them on every
adapter whose manifest says it can run these steps.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

import httpx

from agentcanvas.adapters.langchain.actions import ActionContext, ActionGateway, Policy
from agentcanvas.conformance import _flow, _node, _set, _wf, check_events
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.registry.adapters import AdapterManifest
from agentcanvas.runtime.types import ResumeSpec, RunSpec

ACTIONS = ("action.http", "action.email", "action.message", "action.add_row")
FIELDS = ["who", "to", "draft", "first", "second", "third", "fourth"]


class Outbox(ActionGateway):
    """A project's gateway in memory: what was sent, what was recorded, a cap and a stop button. `answers`: HTTP
    statuses or exceptions, in turn (then 201)."""

    def __init__(self, *answers: int | Exception, limit: int = 50, stop: bool = False, online: bool = False):
        super().__init__()
        self.answers, self.limit, self.stop = list(answers), limit, stop
        self.requests: list[httpx.Request] = []
        self.rows: list[dict[str, str]] = []
        self.entries: list[dict[str, Any]] = []
        self.transport = None if online else httpx.MockTransport(self._answer)  # online: the real address checks

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else 201
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, json={"id": "T-1"})

    async def policy(self) -> Policy:
        return Policy(limit=self.limit)

    async def stopped(self, run_id: str | None) -> bool:
        return self.stop

    async def add_row(self, table: str, row: dict[str, str], ctx: ActionContext) -> dict[str, Any]:
        self.rows.append(row)
        return {"table": table, "row_id": f"row_{len(self.rows)}"}

    async def record(self, entry: dict[str, Any]) -> None:
        self.entries.append(entry)

    @property
    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]

    @property
    def statuses(self) -> list[str]:
        return [str(e["status"]) for e in self.entries]


@dataclass
class ActCase:
    id: str
    title: str
    check: Callable[[Any], Awaitable[list[str]]]  # an adapter -> the problems found


def applicable(manifest: AdapterManifest) -> bool:
    return all(manifest.support(t) != "unsupported" for t in ACTIONS)


# ---------------------------------------------------------------- driving an adapter ----
def http(id_: str, output: str, **config: Any) -> dict[str, Any]:
    return _node(id_, "action.http", method="POST", url=f"https://api.example.com/{id_}", output=output,
                 body={"text": "{{ state.draft }}", "who": "{{ state.who }}"}, **config)  # fmt: skip


def line(adapter: Any, *nodes: dict[str, Any]) -> Workflow:
    """The steps one after the other, on the adapter's framework."""
    ids = ["START", *(n["id"] for n in nodes), "END"]
    doc = _wf("acting", FIELDS, list(nodes), [_flow(a, b) for a, b in pairwise(ids)])
    doc["state"]["channels"].append({"name": "approved", "type": {"type": "boolean"}, "default": False})
    return Workflow.model_validate({**doc, "framework": adapter.id})


@dataclass
class Conversation:
    """One thread of a workflow on an adapter, whose sends land in `outbox`."""

    adapter: Any
    wf: Workflow
    outbox: Outbox
    origin: str = "playground"
    dry_run: bool = False
    thread: str = ""

    async def run(self, **given: Any) -> list[dict[str, Any]]:
        self.thread = self.thread or new_id("th")
        resources = self.adapter.new_resources()
        resources.actions = self.outbox
        spec = RunSpec(workflow=self.wf, thread_id=self.thread, run_id=new_id("run"), dry_run=self.dry_run,
                       labels={"origin": self.origin}, **given)  # fmt: skip
        return [ev async for ev in self.adapter.execute(spec, resources)]

    async def start(self, **input: Any) -> list[dict[str, Any]]:
        return await self.run(input={"who": "Ada", "to": "ada@example.com", **input})

    async def answer(self, value: Any) -> list[dict[str, Any]]:
        return await self.run(resume=ResumeSpec(value=value))

    async def again(self, value: Any) -> list[dict[str, Any]]:
        """What a person does when a continuation failed: try it again (LangGraph goes on from its checkpoint)."""
        return await self.run() if self.adapter.manifest.has("thread_state") else await self.answer(value)


def made(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e["value"] for e in events if e["type"] == "CUSTOM" and e.get("name") == "ac.action"]


def _want(problems: list[str], ok: Any, message: str) -> None:
    if not ok:
        problems.append(message)


# ---------------------------------------------------------------- the cases ----
DRAFT = _set("n_draft", draft="Hello {{ state.who }}")
REVIEW = _node("n_review", "core.approval", show="draft", output="approved")


async def _live(adapter: Any) -> list[str]:
    box = Outbox()
    events = await Conversation(adapter, line(adapter, DRAFT, http("n_one", "first")), box).start()
    problems = check_events(line(adapter, DRAFT, http("n_one", "first")), events)
    _want(problems, box.paths == ["/n_one"], f"sent {box.paths}, expected one request")
    _want(problems, box.requests and b"Hello Ada" in box.requests[0].content, "the request lacks the run's fields")
    out = (events[-1].get("output") or {}).get("first") or {}
    _want(problems, out.get("ok") and out.get("status") == "sent" and out.get("status_code") == 201, f"output: {out}")
    seen = [(m["mode"], m["status"], m["canvas_node_id"]) for m in made(events)]
    _want(problems, seen == [("live", "sent", "n_one")],
          f"ac.action events: {made(events)}")  # fmt: skip
    _want(problems, box.statuses == ["sent"] and box.entries[0]["run_id"], f"recorded {box.entries}")
    return problems


def _all_four() -> list[dict[str, Any]]:
    return [
        DRAFT, http("n_one", "first"),
        _node("n_two", "action.email", to="{{ state.to }}", subject="About {{ state.who }}", body="{{ state.draft }}",
              output="second"),
        _node("n_three", "action.message", connection="Team", text="{{ state.draft }}", output="third"),
        _node("n_four", "action.add_row", table="Log", values={"Who": "{{ state.who }}"}, output="fourth"),
    ]  # fmt: skip


def _preview(origin: str, dry_run: bool) -> Callable[[Any], Awaitable[list[str]]]:
    async def check(adapter: Any) -> list[str]:
        box, wf = Outbox(), line(adapter, *_all_four())
        events = await Conversation(adapter, wf, box, origin, dry_run).start()
        problems = check_events(wf, events)
        _want(problems, not box.requests and not box.rows, "a run that must only preview sent something")
        _want(problems, not box.entries, f"previews are not actions, yet recorded {box.entries}")
        _want(problems, [m["mode"] for m in made(events)] == ["preview"] * 4, f"ac.action events: {made(events)}")
        output = events[-1].get("output") or {}
        for name in ("first", "second", "third", "fourth"):
            _want(problems, (output.get(name) or {}).get("status") == "preview", f"output '{name}': {output.get(name)}")
        _want(problems, "Hello Ada" in str((output.get("second") or {}).get("email")), "the preview hides the e-mail")
        return problems

    return check


async def _preview_after_approval(adapter: Any) -> list[str]:
    """The run that answers a test's pause is told by the runner that it continues a test (runtime/previews.py)."""
    box, wf = Outbox(), line(adapter, DRAFT, REVIEW, http("n_one", "first"))
    talk = Conversation(adapter, wf, box, "test")
    paused, events = await talk.start(), await talk.answer({"approved": True})
    problems = check_events(wf, paused) + check_events(wf, events)
    _want(problems, not box.requests, "approving a test sent something")
    _want(problems, [m["mode"] for m in made(events)] == ["preview"], f"ac.action events: {made(events)}")
    return problems


async def _once(adapter: Any) -> list[str]:
    """The first step sent, the second could not reach its service, so the continuation failed; it is tried again."""
    box = Outbox(201, httpx.ConnectError("refused"))
    wf = line(adapter, DRAFT, REVIEW, http("n_one", "first"), http("n_two", "second"))
    talk = Conversation(adapter, wf, box)
    await talk.start()
    failed, events = await talk.answer({"approved": True}), await talk.again({"approved": True})
    problems = check_events(wf, events)
    _want(problems, failed[-1]["type"] == "RUN_ERROR", "the continuation whose send failed did not end with an error")
    _want(problems, box.paths == ["/n_one", "/n_two", "/n_two"], f"requests {box.paths}: the first must go out once")
    if not adapter.manifest.has("thread_state"):  # LangGraph does not even run the step again
        out = (events[-1].get("output") or {}).get("first") or {}
        _want(problems, out.get("status") == "duplicate" and out.get("ok"), f"the step run again says {out}")
    new = await _second_request(talk)
    _want(problems, box.paths[3:] == ["/n_one", "/n_two"], f"a new request on the thread sent {box.paths[3:]} ({new})")
    return problems


async def _second_request(talk: Conversation) -> str:
    """The same words again on the same conversation are a new request: sent again, not taken for a repeat."""
    await talk.start()
    return str((await talk.answer({"approved": True}))[-1].get("type"))


async def _unknown_fate(adapter: Any) -> list[str]:
    """A request that left without an answer may have arrived: trying the continuation again does not repeat it."""
    box = Outbox(httpx.ReadTimeout("slow"))
    wf = line(adapter, DRAFT, REVIEW, http("n_one", "first"))
    talk = Conversation(adapter, wf, box)
    await talk.start()
    await talk.answer({"approved": True})
    events = await talk.again({"approved": True})
    problems = check_events(wf, events)
    _want(problems, box.paths == ["/n_one"], f"requests {box.paths}: it may have arrived the first time")
    _want(problems, box.statuses == ["failed", "duplicate"], f"recorded {box.statuses}")
    return problems


async def _cap(adapter: Any) -> list[str]:
    box = Outbox(limit=2)
    steps = [http(f"n_s{i}", f, on_error="continue") for i, f in enumerate(("first", "second", "third"))]
    events = await Conversation(adapter, line(adapter, *steps), box).start(draft="x")
    problems: list[str] = []
    _want(problems, events[-1]["type"] == "RUN_ERROR" and "made its 2 actions" in events[-1]["message"],
          f"past the cap the run must stop, whatever 'If it fails' says: {events[-1]}")  # fmt: skip
    _want(problems, len(box.requests) == 2, f"sent {len(box.requests)}, the cap is 2")
    _want(problems, box.statuses == ["sent", "sent", "refused"], f"recorded {box.statuses}")
    return problems


async def _stopped(adapter: Any) -> list[str]:
    box = Outbox(stop=True)
    events = await Conversation(adapter, line(adapter, http("n_one", "first", on_error="continue")), box).start()
    problems: list[str] = []
    _want(problems, events[-1]["type"] == "RUN_ERROR" and "being stopped" in events[-1]["message"], f"{events[-1]}")
    _want(problems, not box.requests, "a run that is being stopped sent something")
    return problems


async def _addresses(adapter: Any) -> list[str]:
    problems: list[str] = []
    for url, error in (("http://127.0.0.1:9/x", "private or internal"), ("http://169.254.169.254/latest", "")):
        step = _node("n_one", "action.http", method="POST", url=url, output="first")
        events = await Conversation(adapter, line(adapter, step), Outbox(online=True)).start()
        _want(problems, events[-1]["type"] == "RUN_ERROR" and error in events[-1]["message"], f"{url}: {events[-1]}")
    return problems


async def _goes_on(adapter: Any) -> list[str]:
    box = Outbox(500)
    wf = line(adapter, http("n_one", "first", on_error="continue"), _set("n_after", draft="went on"))
    events = await Conversation(adapter, wf, box).start()
    problems, output = check_events(wf, events), events[-1].get("output") or {}
    first = output.get("first") or {}
    _want(problems, first.get("ok") is False and "HTTP 500" in str(first.get("error")), f"output: {first}")
    _want(problems, output.get("draft") == "went on", "the flow did not go on after the failure")
    return problems


ACT_CASES = [
    ActCase("act/live", "a request is sent once with the run's fields, told and recorded", _live),
    ActCase("act/test-previews", "a test only shows what all four steps would send", _preview("test", False)),
    ActCase("act/shadow-previews", "a shadow run only shows what it would send", _preview("shadow", False)),
    ActCase("act/dry-run-previews", "a dry run only shows what it would send", _preview("playground", True)),
    ActCase("act/approved-test-previews", "approving a test sends nothing", _preview_after_approval),
    ActCase("act/once", "a continuation tried again does not repeat what was sent; a new request is sent", _once),
    ActCase("act/unknown-fate", "a request that may have arrived is not repeated", _unknown_fate),
    ActCase("act/cap", "a run stops at its cap of actions", _cap),
    ActCase("act/stop-button", "a run that is being stopped sends nothing more", _stopped),
    ActCase("act/addresses", "internal and cloud metadata addresses are refused", _addresses),
    ActCase("act/if-it-fails", "a failure goes into the output field and the flow goes on", _goes_on),
]
