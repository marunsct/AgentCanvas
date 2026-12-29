"""The run orchestrator (build-guide/05 §5, review v0.6 V-10). Framework-neutral: it talks to adapters.

Each run executes in a background task that writes canonical events into a per-run buffer. HTTP
clients *subscribe* to that buffer, so a run survives a browser disconnect, can be re-attached
(`after=seq`) and cancelled. The runner also keeps the control DB in sync: thread/run status and
the Inbox (`interrupt_task` rows).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
import traceback
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError

from agentcanvas.adapters.spi import FrameworkAdapter, ModelService, ThreadStateAbility, supports
from agentcanvas.connectors import own
from agentcanvas.db import held
from agentcanvas.db.models import (
    AuditLog,
    CostAlert,
    Deployment,
    InterruptTask,
    Run,
    RunCallback,
    RunEvent,
    RunScore,
    SpendArchive,
    Thread,
    WorkflowRow,
)
from agentcanvas.db.repositories import AuditRepo, ScopeRepo
from agentcanvas.db.sealed import CONTENT_ORG
from agentcanvas.db.session import Database
from agentcanvas.errors import Conflict, InvalidInput, NotFound, Unavailable
from agentcanvas.ids import new_id
from agentcanvas.ir.canonical import ir_hash
from agentcanvas.ir.models import Budget, Workflow
from agentcanvas.log import get_logger
from agentcanvas.registry import MODEL_OVERLAY, ModelOverlay, model_info
from agentcanvas.runtime import masking, previews, streaming
from agentcanvas.runtime.admission import Admission, PodFull, Priority, QueueTimeout, priority_of
from agentcanvas.runtime.event_stream import TERMINAL, EventStream, background, remote_events, status_of
from agentcanvas.runtime.identity import CURRENT, GUARDS, RunIdentity
from agentcanvas.runtime.step_limit import capped, explained
from agentcanvas.runtime.tracing import trace_ref
from agentcanvas.runtime.trajectory import compact
from agentcanvas.runtime.types import CLIENT_TOOL, REPLAYABLE, ResumeSpec, RunMode, RunSpec
from agentcanvas.security import run_content
from agentcanvas.services import continuations, dispatch, offboarding, outbound, version_code
from agentcanvas.services.approvers import (
    answered,
    escalate_at,
    node_approvers,
    over,
    still_waits,
    withdraw,
)
from agentcanvas.services.files import DEFAULT_MAX_BYTES, FileService
from agentcanvas.services.secrets import sizing_masker, to_hide
from agentcanvas.services.spend_caps import SpendCaps, SpendCapStop, periods
from agentcanvas.workspace.versions import Lease

log = get_logger(__name__)
ResourcesFactory = Callable[[str, Workflow | None], Any]


STOPPED_BY_ADMIN = "stopped by an admin (stop all runs)"  # the kill switch (F-5); its reason is in the audit log
FORGET_PAGE = 500  # conversations whose saved state is deleted per query, when a workflow or project goes
CANCELLED_BY_USER = "cancelled by user"  # Stop pressed on the run
CONVERSATION_DELETED = "its conversation was deleted"
# experiments run their examples again themselves, and a test case's or Copilot test's caller is gone with the server
TEST_NOT_CONTINUED = "its server stopped; test runs are not continued on another server"
# its row was saved and nothing else: no step ran, so running it again repeats nothing (services/redeploy.py)
NEVER_STARTED = "its server stopped before the run started, and its input was not kept: nothing ran; run it again"
REMOTE_KEEP_S = 60.0  # a dispatched run's handle is kept this long after it ended (its caller reads it)


@dataclass
class RunHandle:
    run_id: str
    thread_id: str
    workflow_id: str
    events: list[dict[str, Any]] = field(default_factory=list)
    done: asyncio.Event = field(default_factory=asyncio.Event)
    changed: asyncio.Condition = field(default_factory=asyncio.Condition)
    task: asyncio.Task | None = None
    status: str = "running"
    finished_at: float | None = None
    usage: dict[str, Any] = field(
        default_factory=lambda: {
            "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "priced": True, "cache_hits": 0, "fallbacks": 0,
        }
    )  # fmt: skip
    workflow_name: str = ""
    # "event": started by an event handler (its lifecycle events are not re-delivered); "test": a saved test case
    origin: str = "user"
    emitted: list[dict[str, Any]] = field(default_factory=list)  # sdk.emit() events, delivered after the run
    event_depth: int = 0  # how many events led to this run (a handler's run emits events one level deeper)
    traced: bool = False  # sent to LangSmith ("Open trace", M6-T6)
    input: dict[str, Any] | None = None  # a fresh run's input: its model replies are recorded (FR-X-13)
    drained: bool = False  # stopped by a server shutdown; another instance continues it (FR-X-10)
    handed_over: bool = False  # it continues a run another instance handed over (FR-X-10)
    superseded: bool = False  # swept while this instance stalled: another instance continues it (S13)
    finishing: bool = False  # saving its outcome: a cancel now would cut the save short and wedge the thread
    # a task cancelled before it began never runs its code, so nothing would finish the run: until `_pump` starts,
    # a stop is a request it reads first (RT-10)
    started: bool = False
    stop_requested: bool = False
    stop_reason: str | None = None  # why it was stopped (`Run.stop_reason`); none: the person pressed Stop here
    decided: list[str] = field(default_factory=list)  # Inbox items this run answers (back to pending if it fails)
    # of those, the ones the framework no longer asks (moved past them): withdrawn rather than put back
    withdrawn: list[str] = field(default_factory=list)
    # its framework's saved state holds every pause the conversation has (LangGraph): what a finished run reports
    # is all that still waits, and older Inbox items it does not report are withdrawn
    holds_pauses: bool = False
    requested_by: str | None = None  # whose request it serves: its Inbox items name them (self-approval policy)
    approvers: dict[str, dict[str, Any]] = field(default_factory=dict)  # step -> who may decide its pause (E-6)
    deployment_id: str | None = None  # a run of a published deployment (online evaluators score these, S13)
    version_id: str | None = None
    trigger_id: str | None = None  # the schedule or webhook that started it (its result messages, HELP-2)
    environment: str | None = None  # whose secrets, variables and connections it uses (DEV-2)
    labels: dict[str, str] = field(default_factory=dict)  # what the deployment API caller tagged it with
    trace_redact: list[str] = field(default_factory=list)  # the workflow's fields that never reach a trace
    held: list[dict[str, Any]] = field(default_factory=list)  # last events, published once the run is saved (see _pump)
    size: int = 0  # about how many bytes its events take in memory (finished runs are evicted by this too)
    trimmed_to: int = 0  # events before this index were already looked at by `_trim`
    event_times: list[int] = field(default_factory=list)  # wall clock (ns) of each event, for trace export (S15)
    alerted: set[tuple[str, float]] = field(default_factory=set)  # (period, share) cost alerts this run checked
    routing: list[dict[str, Any]] = field(default_factory=list)  # the model each routed block got (services/routing.py)
    start_notes: list[dict[str, Any]] = field(default_factory=list)  # the start checks' events (`ac.policy`)
    guards: Any = None  # the organisation guards that apply to the run (services/org_guards.py `RunGuards`), or None
    own_connectors: own.Own | None = None  # the organisation's own connectors its blocks use (connectors/own.py)
    models: ModelOverlay | None = None  # the organisation's model registry its calls are priced with (AIQ-06a)
    # model -> [calls, timed calls, their milliseconds]: what services/model_stats.py counts (AIQ-06b)
    model_calls: dict[str, list[int]] = field(default_factory=dict)
    workflow: Any = None  # the workflow as the run executes it (its public streams ask runtime/streaming.py about it)
    fresh: bool = False  # it started a new conversation (created its thread)
    project_id: str | None = None
    began: datetime = field(default_factory=lambda: datetime.now(UTC))  # the day its spending counts in
    priority: int = 0  # in the run queue: 1 high, 0 normal, -1 low (runtime/admission.py)
    caller_run_id: str | None = None  # the run that called this deployment run (A2A, MCP): it works within its slot
    waiting: bool = False  # in the run queue, waiting for a slot: it has not begun its work
    # set once it has its slot (at once without a limit) or has ended: callers' time limits count from here
    admitted: asyncio.Event = field(default_factory=asyncio.Event)
    created_at: float = field(default_factory=time.perf_counter)
    admitted_at: float | None = None
    # the longest it may run from its slot (s): its budget's time limit, else the server's or organisation's backstop
    # (`Runner.max_run_seconds_of`, AGENTCANVAS_MAX_RUN_SECONDS); None: no limit
    time_limit_s: float | None = None
    # run by another server (a worker: AGENTCANVAS_ROLE=api dispatched it): this handle follows its row, and `follow`
    # is the run it follows (a run handed over on the way continues as another run)
    remote: bool = False
    follow: str = ""
    # its events are written to the shared stream as they happen (runtime/event_stream.py), so any server streams it
    shared: bool = False

    @property
    def queued_s(self) -> float:
        """How long it waited in the run queue (so far, while it still waits)."""
        return (self.admitted_at or time.perf_counter()) - self.created_at

    async def done_within(self, timeout_s: float, queue_s: float | None = None) -> Literal["queue", "run"] | None:
        """Wait for the run to end, `timeout_s` counted from when it took its slot: time in the run queue does not
        count (`queue_s` bounds it, else the queue's own maximum wait does). None once it ended, else which wait
        ran out ("queue" or "run"); the caller stops the run."""
        await held.release("waiting for a run")  # which needs connections itself to end
        try:
            await asyncio.wait_for(self.admitted.wait(), queue_s)
        except TimeoutError:
            return "queue"
        try:
            await asyncio.wait_for(self.done.wait(), timeout_s)
        except TimeoutError:
            return "run"
        return None


def _plain(value: Any) -> Any:
    """`value` as plain JSON data, a copy nobody else holds: what a database column can store."""
    return json.loads(json.dumps(value, default=str))


def _recording(h: RunHandle, status: str) -> dict[str, Any] | None:
    """The run as a cassette (FR-X-13): replaying its model replies and tool outputs should reproduce status, route
    and output. A fresh run that failed keeps only its input, so a reviewer can see it and correct it (S13)."""
    if h.input is None:
        return None
    if status not in REPLAYABLE:
        return {"input": h.input, "status": status} if status == "error" else None
    mocks: dict[str, list[Any]] = {}
    route: list[str] = []
    output: dict[str, Any] = {}
    for ev in [*h.events, *h.held]:  # the last events may still be held back until the run is saved
        if ev["type"] == "CUSTOM" and ev.get("name") == "ac.model_reply":
            mocks.setdefault(ev["value"]["resource"], []).append(ev["value"]["reply"])
        elif ev["type"] == "CUSTOM" and ev.get("name") == "ac.tool_io":  # tool resources replay these (S13)
            io = ev["value"]
            mocks.setdefault(io["resource"], []).append(
                {k: io[k] for k in ("tool", "args", "output", "error") if k in io}
            )
        elif ev["type"] == "STEP_STARTED" and ev.get("canvas_node_id") not in route:
            route.append(ev["canvas_node_id"])
        elif ev["type"] == "RUN_FINISHED":
            output = ev.get("output") or {}
    out = {"input": h.input, "mocks": mocks, "status": status, "route": route, "output": output}
    size = len(json.dumps(out, default=str))
    if size <= RECORDING_BYTES:
        return out
    # too big to keep whole (a run row is read back whole): the replies go first, then the output; the input stays,
    # so a reviewer still sees what the run was asked. Such a recording cannot be replayed.
    mb = f"{size / 1024 / 1024:.1f} MB"
    out = {**out, "mocks": {}, "truncated": f"the recording was {mb}, over {RECORDING_BYTES // 1024 // 1024} MB: "
           "its model replies and tool outputs were not kept, so it cannot be replayed"}  # fmt: skip
    if len(json.dumps(out, default=str)) > RECORDING_BYTES:
        out["output"] = {}
        out["truncated"] += "; nor was its output"
    return out


def _result_columns(h: RunHandle, interrupts: list[dict[str, Any]]) -> dict[str, Any]:
    """A deployment run's answer and pauses, whole, for its caller to read later from any server (E-2). Other runs
    are read in the app, from their conversation: they keep nothing extra."""
    if h.deployment_id is None:
        return {}
    finished = next((e for e in reversed([*h.events, *h.held]) if e["type"] == "RUN_FINISHED"), None)
    output = streaming.caller_output(h, finished) if finished else None
    if finished is not None:  # as the caller was told: what a pause asks, after the organisation's output guards
        interrupts = finished.get("interrupts") or []
    return {"output": _plain(output) if isinstance(output, dict) else None, "interrupts": _plain(interrupts) or None}


class BudgetExceeded(Exception):
    """A run went over its workflow budget (FR-X-15)."""

    ends_run = True  # also when it comes up inside a tool an agent called (`nodes.ends_run`)


def rubric_scores(h: Any) -> list[RunScore]:
    """The run's rubric grading rounds (FR-EVAL-08 `ac.rubric` end events) as run scores, so the thread's timeline
    keeps them after the live events are gone: 1 when the grader was satisfied, 0 when it asked for a revision or
    gave up, none when grading itself failed."""
    out = []
    for ev in [*h.events, *getattr(h, "held", [])]:  # the last events may still be held back until the run is saved
        if ev.get("type") != "CUSTOM" or ev.get("name") != "ac.rubric" or ev["value"].get("phase") != "end":
            continue
        v = ev["value"]
        result = str(v.get("result") or "")
        value = None if result in ("grader_error", "failed") else float(result == "satisfied")
        gaps = "; ".join(f"{c.get('name')}: {c.get('gap')}" for c in v.get("criteria") or [] if not c.get("passed"))
        out.append(
            RunScore(
                id=new_id("rsc"),
                run_id=h.run_id,
                thread_id=h.thread_id,
                workflow_id=h.workflow_id,
                deployment_id=h.deployment_id,
                evaluator="rubric",
                source="rubric",
                score=value,
                passed=value == 1.0,
                comment=f"{ev.get('canvas_node_id') or 'agent'}, round {int(v.get('iteration') or 0) + 1}: {result}. "
                f"{v.get('explanation') or ''} {gaps}".strip()[:2000],
                created_at=datetime.now(UTC),
            )
        )
    return out


RECORDING_BYTES = 8 * 1024 * 1024  # a run's recording on its row: past it, its replies and output are dropped
RUNNING_BYTES = 16 * 1024 * 1024  # a running run's events in memory before its oldest ones are shrunk
SEQ_BYTES = 16  # what `"seq": n` adds to an event measured before it had one
KEEP_RECENT = 100  # events at the end that are never emptied
TRIM_TEXT = 200  # what a trimmed event keeps of each long text in it


def _json_len(value: Any) -> int:
    """An event's length as the masker measures it (`secrets.sizing_masker`): JSON text with its characters as they
    are, not \\u escapes. Added and taken off a run's size the same way, or the size drifts for non-English text."""
    return len(json.dumps(value, default=str, ensure_ascii=False))


def _shrunk(value: Any) -> Any:
    """`value` with every string longer than TRIM_TEXT cut to that length (a copy; `value` is left as it is)."""
    if isinstance(value, str):
        return value if len(value) <= TRIM_TEXT else value[:TRIM_TEXT] + "…"
    if isinstance(value, dict):
        return {k: _shrunk(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_shrunk(v) for v in value]
    return value


def _without_secrets(text: str) -> str:
    """`text` with every project secret masked (the values traces are masked with)."""
    values = masking.secret_values()
    return masking.mask_strings(text, values) if values else text


def price(
    model_id: str | None,
    tokens_in: int,
    tokens_out: int,
    cache_read: int = 0,
    cache_write: int = 0,
    overlay: ModelOverlay | None = None,
) -> float | None:
    """USD for a model call from catalog prices; None when the model or its prices are unknown. `tokens_in`
    includes the input read from (`cache_read`) and written to (`cache_write`) the prompt cache, each at its own
    price when the catalog has one. A prompt above the model's long-context threshold is charged its long-context
    prices (the cache prices scaled like the input price).

    The organisation's registry (`overlay`, else the one in force for this task: registry.MODEL_OVERLAY) comes
    first: its own prices, and for a model with none its fallback price when it charges one (AIQ-06a)."""
    info = model_info(model_id, overlay)
    if info is None or info.price_in_per_mtok is None or info.price_out_per_mtok is None:
        org = overlay or MODEL_OVERLAY.get()
        if org is None or org.unpriced != "price" or org.fallback is None:
            return None
        return (tokens_in * org.fallback[0] + tokens_out * org.fallback[1]) / 1_000_000
    p_in, p_out, scale = info.price_in_per_mtok, info.price_out_per_mtok, 1.0
    if (
        info.price_above_tokens is not None
        and tokens_in > info.price_above_tokens
        and info.price_in_above_per_mtok is not None
        and info.price_out_above_per_mtok is not None
    ):
        scale = info.price_in_above_per_mtok / p_in if p_in else 1.0
        p_in, p_out = info.price_in_above_per_mtok, info.price_out_above_per_mtok
    read = info.price_cache_read_per_mtok * scale if info.price_cache_read_per_mtok is not None else p_in
    write = info.price_cache_write_per_mtok * scale if info.price_cache_write_per_mtok is not None else p_in
    plain = max(0, tokens_in - cache_read - cache_write)
    return (plain * p_in + cache_read * read + cache_write * write + tokens_out * p_out) / 1_000_000


def usage_price(model_id: str | None, usage: dict[str, Any], overlay: ModelOverlay | None = None) -> float | None:
    """`price` of a usage record (`input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`)."""
    return price(
        model_id, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)),
        int(usage.get("cache_read_tokens", 0)), int(usage.get("cache_write_tokens", 0)), overlay,
    )  # fmt: skip


COST_KEY = "cost_nano_usd"  # in a usage record: what its calls cost, each priced on its own (billionths of a USD)


def add_call(usage: dict[str, int], model_id: str | None, counts: dict[str, int]) -> None:
    """Add one model call's token counts to `usage`, and its price to COST_KEY when the model is priced. A call is
    priced on its own: a long-context price applies to one request's prompt, never to the sum of several."""
    for k, n in counts.items():
        usage[k] = usage.get(k, 0) + n
    cost = usage_price(model_id, counts)
    if cost is not None:
        usage[COST_KEY] = usage.get(COST_KEY, 0) + round(cost * 1e9)


def usage_cost(model_id: str | None, usage: dict[str, Any], overlay: ModelOverlay | None = None) -> float | None:
    """What a usage record cost: the sum of its calls' own prices, else (a record kept before calls were priced one
    by one) the price of its totals; None when the model has no price."""
    if COST_KEY in usage:
        return int(usage[COST_KEY]) / 1e9
    return usage_price(model_id, usage, overlay)


def tokens_of(usage: dict[str, Any]) -> dict[str, Any]:
    """A usage record without its cost: the token counts shown to people."""
    return {k: v for k, v in usage.items() if k != COST_KEY}


@dataclass
class Spent:
    """What was spent before a run: by its thread's earlier runs, and by all the workflow's other runs today and this
    month (UTC), on any API instance: runs still going count what they have spent so far (`_concurrent_spend`)."""

    thread_tokens: int = 0
    thread_cost: float = 0.0
    day_cost: float = 0.0
    month_cost: float = 0.0


def period_limits(budget: Budget | None, before: Spent, cost: float) -> list[tuple[str, float, float]]:
    """(period, limit, spent including this run) of each day or month limit the budget sets."""
    if budget is None:
        return []
    out = [("day", budget.daily_max_cost_usd, before.day_cost + cost),
           ("month", budget.monthly_max_cost_usd, before.month_cost + cost)]  # fmt: skip
    return [(p, limit, spent) for p, limit, spent in out if limit is not None]


def check_budget(budget: Budget | None, usage: dict[str, Any], before: Spent) -> None:
    """Raise BudgetExceeded when this run (or its thread, or the workflow today or this month) is over a limit."""
    if budget is None:
        return
    tokens, cost = usage["input_tokens"] + usage["output_tokens"], usage["cost_usd"]
    limits = [
        (budget.max_tokens, tokens, "tokens for this run"),
        (budget.max_cost_usd, cost, "USD for this run"),
        (budget.thread_max_tokens, before.thread_tokens + tokens, "tokens for this conversation"),
        (budget.thread_max_cost_usd, before.thread_cost + cost, "USD for this conversation"),
    ]
    for period, limit, spent in period_limits(budget, before, cost):
        if spent >= limit:  # an exhausted day or month does not start new runs
            raise BudgetExceeded(f"budget exceeded: {spent:g} of {limit:g} USD for this workflow this {period}")
    for limit, used, what in limits:
        if limit is not None and used > limit:
            raise BudgetExceeded(f"budget exceeded: {used:g} of {limit:g} {what}")


async def workflow_spend(s: Any, workflow_id: str, *, exclude_run: str | None = None) -> tuple[float, float]:
    """USD the workflow's runs spent today and this month (UTC), those still going at what they have spent so far."""
    p = periods()
    day, month = p["day"][1], p["month"][1]
    q = (
        select(
            func.coalesce(func.sum(case((Run.started_at >= day, Run.cost_usd), else_=0)), 0),
            func.coalesce(func.sum(Run.cost_usd), 0),
        )
        .join(Thread, Thread.id == Run.thread_id)
        # starting a run touches its conversation: only conversations touched this month can hold a run of this
        # month (thread_workflow_idx), not every one the workflow ever had (a day early, for clocks a little apart)
        .where(Thread.workflow_id == workflow_id, Thread.updated_at >= month - timedelta(days=1))
        .where(Run.started_at >= month)
    )
    if exclude_run is not None:
        q = q.where(Run.id != exclude_run)
    today, this_month = (await s.execute(q)).one()
    # and what conversations deleted since spent (retention, or deleted by hand): deleting does not reset a budget
    gone = select(
        func.coalesce(func.sum(case((SpendArchive.hour >= day, SpendArchive.cost_usd), else_=0)), 0),
        func.coalesce(func.sum(SpendArchive.cost_usd), 0),
    ).where(SpendArchive.workflow_id == workflow_id, SpendArchive.hour >= month)
    gone_today, gone_month = (await s.execute(gone)).one()
    return float(today) + float(gone_today), float(this_month) + float(gone_month)


async def running_spend(s: Any, workflow_id: str) -> dict[str, tuple[float, float]]:
    """What each of the workflow's running runs has saved so far: run id -> (USD counted today, this month)."""
    p = periods()
    day, month = p["day"][1], p["month"][1]
    q = (
        select(Run.id, Run.cost_usd, Run.started_at)
        .join(Thread, Thread.id == Run.thread_id)
        .where(Thread.workflow_id == workflow_id, Thread.updated_at >= month - timedelta(days=1))
        .where(Run.started_at >= month, Run.status == "running")
    )
    out: dict[str, tuple[float, float]] = {}
    for run_id, cost, started in (await s.execute(q)).all():
        at = started.replace(tzinfo=UTC) if started.tzinfo is None else started
        out[run_id] = (float(cost or 0) if at >= day else 0.0, float(cost or 0))
    return out


# how long one read of a workflow's day and month spending serves all its runs on this server, between their model
# calls: a day or month budget may be passed by what the workflow's other runs spend in that time
SPEND_READ_S = 2.0
# past its time limit and the close timeout, how much longer a run may take to save before it counts as overdue (s)
OVERDUE_GRACE_S = 60.0
_LEFT_BEHIND: set[asyncio.Future[Any]] = set()  # event streams that did not close in time, still winding down


@dataclass(frozen=True)
class StartCheck:
    """What a start check (`Runner.start_checks`) sees of a run about to start. A check may put in `changes` the run's
    `input` as it should run (the organisation's input guards hide what they found), what of `sent` changed likewise,
    and its `guards` (the organisation guards that apply to it, services/org_guards.py)."""

    workflow: Workflow  # as the run executes it (models routed)
    run_id: str
    org_id: str | None
    project_id: str | None
    deployment_id: str | None
    origin: str
    handed_over: bool
    resume: bool
    input: dict[str, Any] | None = None
    # what else its caller sends: `resume` (the answers to a paused run), `context` (the fields the caller fills, not
    # who it is), `client_tools` and `client_context`; `known`: keys in them the server chose
    sent: dict[str, Any] = field(default_factory=dict)
    known: tuple[str, ...] = ()
    changes: dict[str, Any] = field(default_factory=dict)
    trigger_id: str | None = None  # the trigger that started it
    # a trigger's run that waited in the run queue and is handed over: it never began, so whether its trigger would
    # start it now (holds, policies) is checked again, though it is handed over
    readmitted: bool = False
    environment: str | None = None  # whose secrets and connections it uses: its deployment's, or the draft run's own


class Runner:
    def __init__(
        self,
        db: Database,
        adapter: FrameworkAdapter,
        resources_factory: ResourcesFactory | None = None,
        keep_finished: int = 500,
        keep_bytes: int = 256 * 1024 * 1024,
        adapters: dict[str, FrameworkAdapter] | None = None,
        models: ModelService | None = None,
    ):
        self.db = db
        self.adapter = adapter  # the host's default framework: long-term memory, MCP browsing, retention
        self.adapters: dict[str, FrameworkAdapter] = {adapter.id: adapter, **(adapters or {})}  # S20: by framework
        self._models = models
        self.resources_factory: ResourcesFactory = resources_factory or (lambda _t, _w: adapter.default_resources())
        # (thread id, workflow, environment) -> the resolver of a run in that environment (DEV-2); set by the server
        self.environment_resources: Callable[[str, Workflow | None, str], Any] | None = None
        self.handles: OrderedDict[str, RunHandle] = OrderedDict()
        self.active_by_thread: dict[str, str] = {}
        self._keep = keep_finished
        self._keep_bytes = keep_bytes  # finished runs' events kept in memory: 500 runs of big outputs must not fill it
        # called after every run, before it counts as done (metrics, online evaluators, trace export)
        self.finish_hooks: list[Callable[[RunHandle, str, str | None, list[dict[str, Any]]], Any]] = []
        # called once it is done and its thread free (event delivery: run.completed / run.failed / interrupt.raised,
        # sdk.emit events), so a handler can start the thread's next run and no caller waits for handlers
        self.after_hooks: list[Callable[[RunHandle, str, str | None, list[dict[str, Any]]], Any]] = []
        self.alert_hooks: list[Callable[[CostAlert], Any]] = []  # S26: called on each new cost alert (metrics)
        # called when a run starts (metrics)
        self.start_hooks: list[Callable[[RunHandle], None]] = []
        # called once per run with the seconds from its slot to its workflow's first event (metrics: the SLO's
        # "time to first event", docs/user-guide/slo.md)
        self.first_event_hooks: list[Callable[[RunHandle, float], None]] = []
        # awaited before a run starts (the project's secrets, reloaded when another instance changed them)
        self.prepare_hooks: list[Callable[[Workflow], Awaitable[None]]] = []
        # awaited once the run's organisation is known, before anything is saved (held runs, the policy gate): one
        # raises to refuse the run, or returns events the run publishes first (`ac.policy`)
        self.start_checks: list[Callable[[StartCheck], Awaitable[list[dict[str, Any]]]]] = []
        self.max_steps: int | None = None  # the server's limit on a run's steps (AGENTCANVAS_RECURSION_LIMIT)
        self.draining = False  # shutting down: no new runs (FR-X-10)
        # picks the models of blocks that list `cheapest_of` (db session, workflow, project id, and the
        # run id when its scores will count for the models that answer it -> workflow, notes)
        self.router: (
            Callable[[Any, Workflow, str, str | None], Awaitable[tuple[Workflow, list[dict[str, Any]]]]] | None
        ) = None
        # a draft's run: blocks that take a saved prompt get the text its label points at now (AIQ-10; db session,
        # workflow, project id -> workflow, notes). Published versions hold their text: never for a deployment's run
        self.prompts: Callable[[Any, Workflow, str], Awaitable[tuple[Workflow, list[dict[str, Any]]]]] | None = None
        # (workflow, version, connector) -> the tool drift last audited for runs the deployment's record does not
        # cover: a draft schedule that runs every minute is audited once per change, not once per run (per server)
        self._drift_seen: OrderedDict[tuple[str, str, str], dict[str, Any]] = OrderedDict()
        # G-5: files sent inline in a run's input (AGENTCANVAS_MAX_UPLOAD_MB, AGENTCANVAS_MAX_PROJECT_FILES_MB)
        self.max_file_bytes, self.max_project_file_bytes = DEFAULT_MAX_BYTES, 0
        # which workspace files a version's runs load (services/version_code.py); None: the resolver's own
        self.code: version_code.VersionCode | None = None
        self.admission: Admission | None = None  # the run queue, with a concurrent-run limit (runtime/admission.py)
        # project id -> the longest a run whose budget sets no time limit may take, in seconds (0: no limit): the
        # server's AGENTCANVAS_MAX_RUN_SECONDS or its organisation's lower one. None: no backstop (a bare Runner)
        self.max_run_seconds_of: Callable[[str | None], Awaitable[float]] | None = None
        # how long a stopped run's framework gets to close before the run is saved anyway
        # (AGENTCANVAS_RUN_CLOSE_TIMEOUT_S)
        self.close_timeout_s = 30.0
        self.caps: SpendCaps | None = None  # the organisations' and projects' spending caps (services/spend_caps.py)
        # the organisations' model registries (services/org_models.py `OrgModels`): AI judges' models and prices
        self.org_models: Any = None
        # workflow id -> (good until, USD spent today, this month, its running runs' share): `_concurrent_spend`
        self._spend_reads: dict[str, tuple[float, float, float, dict[str, tuple[float, float]]]] = {}
        # AGENTCANVAS_ROLE=api: the runs started here are checked and saved here and run by a worker
        # (services/dispatch.py); their handles (`remote`) follow their rows, every `remote_poll_s`
        self.dispatch = False
        # awaited once such a run is saved, with its start check (the organisation guards' input decisions are kept)
        self.dispatched_hooks: list[Callable[[StartCheck], Awaitable[None]]] = []
        self.remote: OrderedDict[str, RunHandle] = OrderedDict()
        self.remote_poll_s = 0.5
        self._follower: asyncio.Task | None = None
        # OPS-2b: the shared run event stream (runtime/event_stream.py); None: a run is streamed by its server only.
        # `share_events`: this server's own runs are written there too (AGENTCANVAS_RUN_EVENTS=shared, or a role of
        # api or worker); the runs it took from an API server always are
        self.stream: EventStream | None = None
        self.share_events = False
        self._mirrors: dict[str, asyncio.Task] = {}  # run id -> the task that streams a dispatched run here
        # the most runs this server runs at once (AGENTCANVAS_MAX_RUNS_PER_SERVER); 0: no limit. `admission` keeps
        # the runs past it waiting, and the hand-over and the dispatch take no more than `room()`
        self.max_runs = 0

    @property
    def models(self) -> ModelService:
        """Model calls outside workflows (LLM judges), framework-neutral (S20)."""
        if self._models is None:
            from agentcanvas.adapters import model_service

            self._models = model_service()
        return self._models

    def adapter_for(self, wf: Workflow) -> FrameworkAdapter:
        """The adapter of the workflow's framework (S20); a plain 409 when this server does not have it."""
        found = self.adapters.get(wf.framework)
        if found is None:
            raise Conflict(
                f"this workflow is designed for '{wf.framework}', which this server does not have; "
                f"installed: {', '.join(self.adapters)}"
            )
        return found

    async def forget_thread(self, thread_id: str) -> None:
        """Delete a conversation's saved state in every framework that keeps one."""
        for a in self.adapters.values():
            if supports(a, "thread_state"):
                await cast(ThreadStateAbility, a).delete_thread(thread_id)

    async def prune_threads(self, thread_ids: list[str]) -> set[str]:
        """Keep only the latest saved state of each conversation in every framework that can (OPS-12): it continues
        from there, and its earlier states (history, replay from a step) are gone. The conversations pruned."""
        pruned: set[str] = set()
        for a in self.adapters.values():
            prune = getattr(a, "prune_threads", None) if supports(a, "thread_state") else None
            if prune is not None:
                pruned.update(await prune(thread_ids))
        return pruned

    async def forget_threads(self, thread_ids: list[str], wait_s: float = 10.0) -> None:
        """Delete conversations' saved state, stopping first the runs this instance has on them: a run writes its
        last checkpoint as it stops, which must not land after the delete. A run that has just ended is let finish
        its hooks too (they write under the conversation's rows after its last event reached the client), within
        the same `wait_s`."""
        stopping = []
        for thread_id in thread_ids:
            h = self.handles.get(self.active_by_thread.get(thread_id, ""))
            if h is not None and await self.cancel(h.run_id):
                stopping.append(h.done.wait())
        wanted = set(thread_ids)
        ending = [h for h in self.handles.values() if h.thread_id in wanted and h.finishing and not h.done.is_set()]
        stopping += [h.done.wait() for h in ending]
        if stopping:
            await held.release("waiting for runs to stop")  # they need a connection to save their end
            try:
                await asyncio.wait_for(asyncio.gather(*stopping), timeout=wait_s)
            except TimeoutError:
                pass
        for thread_id in thread_ids:
            await self.forget_thread(thread_id)

    async def forget_conversations(self, s: Any, *where: Any) -> int:
        """Delete the saved state of every conversation matching `where` (on `Thread` and its `WorkflowRow`), a
        page at a time; called before their rows go (a workflow or project deleted), since the rows are the only
        index of what to delete, and before the caller writes anything (each page's read is ended, so no
        transaction stays open while runs stop). Returns how many conversations."""
        done, after = 0, ""
        while True:
            q = (
                select(Thread.id)
                .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
                .where(Thread.id > after, *where)
            )
            page = list((await s.scalars(q.order_by(Thread.id).limit(FORGET_PAGE))).all())
            await s.commit()
            await self.forget_threads(page)
            done += len(page)
            if len(page) < FORGET_PAGE:
                return done
            after = page[-1]

    def resources(self, thread_id: str, wf: Workflow | None, environment: str | None = None) -> Any:
        """The run's resolver; with `environment` (DEV-2), the one with that environment's secrets, variables and
        connections, when the server has `environment_resources` (a bare Runner, or a test's factory: the same)."""
        if environment and self.environment_resources is not None:
            return self.environment_resources(thread_id, wf, environment)
        return self.resources_factory(thread_id, wf)

    def with_code(self, wf: Workflow, version_id: str | None) -> AbstractAsyncContextManager[None]:
        """A block in which `resources` loads the workspace files of the version `version_id` (its commit gone:
        `CodeMissing`), or the live ones: for reading a conversation's saved state, which builds its graph."""
        if self.code is None:
            return contextlib.nullcontext()
        return self.code.using(wf, None, version_id)

    # --------------------------------------------------------------- start ----
    def _busy(self, thread_id: str, workflow_id: str) -> Exception:
        """The refusal for a thread that already has a run. `active_by_thread` is one map for every organisation, and
        thread ids are one namespace (F2 of the isolation audit): the run's id goes to the caller only when the run
        is of this workflow, so of the caller's own organisation. For a thread of any other workflow the answer is the
        one the runs route gives, which says nothing of who holds the id."""
        run_id = self.active_by_thread.get(thread_id)
        h = self.handles.get(run_id or "")
        if h is not None and h.workflow_id != workflow_id:
            return InvalidInput(
                f"thread id '{thread_id}' cannot be used here: continue a conversation of this workflow, or "
                "leave thread_id out (or choose another id) to start a new one"
            )
        # the run of this workflow; or one just reserved, whose handle is not made yet: no id is given for that
        return Conflict(
            f"thread '{thread_id}' already has an active run", **({"run_id": run_id} if h is not None else {})
        )

    @run_content.keeps_org
    @version_code.scoped
    async def start(
        self,
        wf: Workflow,
        *,
        thread_id: str | None = None,
        input: dict[str, Any] | None = None,
        resume: ResumeSpec | None = None,
        mode: RunMode = "normal",
        breakpoints_before: list[str] | None = None,
        breakpoints_after: list[str] | None = None,
        context: dict[str, Any] | None = None,
        durability: Literal["exit", "async", "sync"] | None = None,
        checkpoint_id: str | None = None,
        user_id: str | None = None,
        decided_by: str | None = None,
        context_from: str | None = None,
        pins: dict[str, dict[str, Any]] | None = None,
        mocks: dict[str, list[Any]] | None = None,
        dry_run: bool = False,
        origin: str = "user",
        deployment_id: str | None = None,
        version_id: str | None = None,
        labels: dict[str, str] | None = None,
        event_depth: int = 0,
        visitor_hash: str | None = None,
        project_files: bool = False,
        service_connection: bool = False,
        priority: Priority | None = None,
        queue_key: str | None = None,
        handed_over: bool = False,
        caller_run_id: str | None = None,
        end_user: str | None = None,
        client_tools: list[dict[str, Any]] | None = None,
        client_context: list[dict[str, str]] | None = None,
        trigger_id: str | None = None,
        environment: str | None = None,
        readmit: bool = False,
        code_commit: str | None = None,
        keep_callback: bool = True,
    ) -> RunHandle:
        """Start a run. `context=None` reuses the context of the last run on `context_from` (default: this thread).
        A deployment's run takes only files given to that deployment (`visitor_hash`: a share link's visitor, whose
        own uploads on the link it may use); `project_files`: the input was written by a builder (a schedule's), so
        any of the project's files. `service_connection`: the person who starts it may use the organisation's service
        connection (an admin); a deployment's runs always may. `priority`: its place in the organisation's run queue
        when a concurrent-run limit holds it back (default: low for test runs, else normal); `queue_key`: the run a
        hand-over continues, whose place in that queue it keeps; `handed_over`: started by the hand-over;
        `caller_run_id`: the run of the organisation that called this deployment run (it takes no place in the
        queue while that run holds a slot: runtime/nesting.py). `end_user`: the deployment API's end user a new
        conversation belongs to (kept for erasure and export requests). `client_tools` and `client_context`: the
        tools the caller's application runs itself and what it tells the agents (AG-UI, `RunSpec`). `environment`:
        whose secrets, variables and connections a draft run uses (DEV-2); a deployment's run always uses its
        deployment's environment, whatever is given. `trigger_id`: the trigger that starts it (kept on its row, so a
        hand-over knows it); `readmit`: a hand-over of a trigger's run that never began (it waited in the run
        queue): holds and policies are checked again, as for the trigger's new runs. `code_commit`: the workspace
        commit whose files it loads, for a run of what is about to become a version (a publish's tests and gate); a
        run with a `version_id` loads its version's. `keep_callback`: an answer's run calls back where the run that
        asked was to (services/callbacks.py); not when the caller answers and gets the result itself."""
        if self.draining:
            raise Unavailable("this server is restarting; retry the request", retry_after=5)
        # the caller (a route, a trigger, a job) read what to run with a session of its own: its connection goes back
        # now, not while the sessions below wait for theirs (db/held.py)
        await held.release("starting a run")
        adapter = self.adapter_for(wf)
        if mode == "debug" and (breakpoints_before or breakpoints_after) and not supports(adapter, "breakpoints"):
            raise Conflict(f"{adapter.manifest.label} does not support breakpoints; run without them")
        thread_id = thread_id or new_id("th")
        if thread_id in self.active_by_thread:  # double-texting policy "reject" (FR-RUN-11 later adds others)
            raise self._busy(thread_id, wf.id)
        run_id = new_id("run")
        self.active_by_thread[thread_id] = run_id  # reserved before any await: a concurrent start is refused
        routed, routing = wf, []  # the workflow as this run executes it, and why each routed block got its model
        opening: list[dict[str, Any]] = []  # a dispatched run's first events (`_opening`)
        code: Lease | None = None  # its version's workspace files, held until it ends
        try:
            # the run resolves secrets and workspace code from the workflow's own project: read it here, at every
            # start, instead of trusting a map filled only when some service happened to load the workflow (after
            # a restart, a hand-over or on another replica it was missing and the default project was used). The
            # prepare hooks (the secrets refresh, the security gate) read it too, so it is known before they run.
            async with self.db.sessionmaker() as s:
                project_id = await s.scalar(select(WorkflowRow.project_id).where(WorkflowRow.id == wf.id))
                content_org = await run_content.org_of_project(s, project_id)
            # SEC-8: what the run writes is its organisation's (its key ready: a key that cannot be had starts nothing)
            CONTENT_ORG.set(content_org)
            await run_content.ready(content_org)
            if project_id is not None:
                from agentcanvas.services.projects import PROJECT_OF

                PROJECT_OF[wf.id] = project_id
            # before the hooks: the security gate checks the code the run will load
            code = await self._take_code(wf, project_id, version_id, deployment_id, code_commit)
            if self.caps is not None and not handed_over:  # a run handed over stops at its first check instead
                await self.caps.refuse(project_id)  # an organisation or project at a spending cap starts nothing
            for prepare in self.prepare_hooks:
                await prepare(wf)
            async with self.db.sessionmaker() as s:
                thread = await s.get(Thread, thread_id)
                fresh = thread is None
                if thread is not None and thread.workflow_id != wf.id:
                    raise Conflict(f"thread '{thread_id}' belongs to workflow '{thread.workflow_id}'")
                if thread is not None and thread.deployment_id != deployment_id:  # published and draft never mix
                    raise Conflict(
                        f"thread '{thread_id}' belongs to {'a deployment' if thread.deployment_id else 'the draft'}"
                    )
                if thread is not None and thread.status == "running":  # claimed after the checks; refused now
                    raise Conflict(f"thread '{thread_id}' already has an active run")
                if thread is not None and (resume is not None or input is None or handed_over):
                    # a test or a dry run that paused goes on as one, whoever answers it: it never starts to act
                    origin, dry_run = await previews.continued(s, thread, origin, dry_run)
                own_fields = {f.name for f in wf.context.fields if f.source == "input"}
                sent = {
                    # a Wait step's time or event is no answer of a person
                    "resume": resume.value if resume is not None and not resume.wake else None,
                    "context": {k: v for k, v in (context or {}).items() if k in own_fields},
                    "client_tools": client_tools, "client_context": client_context,
                }  # fmt: skip
                if context is None:
                    context = await self._last_context(s, context_from or thread_id)
                org_id = await ScopeRepo(s).org_of("workflow", wf.id)  # None for workflows outside the database
                if deployment_id is not None:  # its environment's values, also for its triggers and hand-overs
                    environment = await s.scalar(select(Deployment.environment).where(Deployment.id == deployment_id))
                await offboarding.refuse_if_closed(s, org_id)  # E-7: whatever starts it (schedules, events, hand-over)
                prompted: list[dict[str, Any]] = []  # which saved prompt versions a draft's blocks use (`ac.prompts`)
                if self.prompts is not None and project_id is not None and deployment_id is None and version_id is None:
                    try:
                        routed, prompted = await self.prompts(s, routed, project_id)
                    except Exception:  # the blocks keep their own text, as when a prompt is missing
                        log.exception("run.prompts_failed", run_id=run_id)
                if self.router is not None and project_id is not None:
                    try:
                        # a deployment's run is scored: a few of them try a model scored too little (routing.py)
                        scored = run_id if deployment_id is not None and origin != "shadow" else None
                        routed, routing = await self.router(s, routed, project_id, scored)
                    except Exception:
                        log.exception("run.routing_failed", run_id=run_id)
                # Only reads so far: end the transaction, so the connection goes back to the pool while the start
                # checks below open sessions of their own. Holding it meanwhile starved the pool when many runs
                # started at once (each waited for a second connection), and on SQLite the Thread row, flushed by
                # the first query, also held the one write lock: 25 starts together deadlocked until the busy timeout.
                await s.commit()
                check = StartCheck(
                    workflow=routed, run_id=run_id, org_id=org_id, project_id=project_id, deployment_id=deployment_id,
                    origin=origin, handed_over=handed_over, resume=resume is not None, input=input,
                    sent={k: v for k, v in sent.items() if v},
                    known=tuple(resume.value) if resume is not None and resume.by_id else (),
                    trigger_id=trigger_id, readmitted=handed_over and readmit and trigger_id is not None,
                    environment=environment,
                )  # fmt: skip
                notes = [ev for start_check in self.start_checks for ev in await start_check(check)]
                notes = [*prompted, *notes]
                # what the organisation's input guards hid stays hidden from here on (the conversation's title too)
                input = check.changes.get("input", input)
                if resume is not None and "resume" in check.changes:
                    resume = replace(resume, value=check.changes["resume"])
                if "context" in check.changes:
                    context = {**(context or {}), **check.changes["context"]}
                client_tools = check.changes.get("client_tools", client_tools)
                client_context = check.changes.get("client_context", client_context)
                own_connectors = await own.load(s, org_id, routed)
                own.refuse(own_connectors, routed)  # one may be switched off or removed since it was published
                if fresh:
                    s.add(
                        Thread(
                            id=thread_id,
                            workflow_id=wf.id,
                            deployment_id=deployment_id,
                            status="running",
                            created_by=user_id,
                            title=_title(input),
                            end_user=end_user,
                            preview=previews.kept(origin, dry_run),
                        )
                    )
                else:
                    # claimed in the database, not only in this process: two replicas cannot run one conversation at
                    # once (an orphaned run's thread is released by the hand-over sweep)
                    free = (Thread.id == thread_id, Thread.status != "running")
                    now = {"status": "running", "preview": previews.kept(origin, dry_run)}
                    claimed = await s.execute(update(Thread).where(*free).values(**now))
                    if claimed.rowcount == 0:  # type: ignore[attr-defined]
                        raise Conflict(f"thread '{thread_id}' already has an active run")
                if input and project_id is not None:  # G-5: files as the project keeps them, bytes stored first
                    schemas = {c.name: c.type for c in wf.state.channels}
                    input = await FileService(s, self.max_file_bytes, self.max_project_file_bytes).claim(
                        project_id, input, schemas, deployment_id=None if project_files else deployment_id,
                        visitor_hash=visitor_hash,
                    )  # fmt: skip
                await s.flush()
                row = Run(
                    id=run_id,
                    thread_id=thread_id,
                    workflow_version_id=version_id,
                    ir_hash=ir_hash(wf),
                    mode=mode,
                    status="running",
                    context=context,
                    trace_url=trace_ref(run_id),
                    labels=labels or None,
                    origin=origin,
                    priority=priority_of(priority, origin),
                    queue_key=queue_key,
                    event_depth=event_depth,
                    trigger_id=trigger_id,
                )
                if input is not None and resume is None:  # until it saved it itself: what starts it again
                    row.pending = _pending_of(
                        input, None, [], mode=mode, breakpoints_before=breakpoints_before or [],
                        breakpoints_after=breakpoints_after or [], durability=durability, checkpoint_id=checkpoint_id,
                        pins=pins or {}, mocks=mocks or {}, dry_run=dry_run, user_id=user_id,
                        service_connection=service_connection or deployment_id is not None, fresh=fresh,
                    )  # fmt: skip
                s.add(row)
                decided: list[str] = []
                requested_by, unattended = user_id, deployment_id is not None
                if resume is not None:
                    who = decided_by or (None if resume.wake else user_id)  # a Wait step's time came: nobody
                    decided, resume = await self._decide_interrupts(s, thread_id, resume, who)
                    await outbound.emit_decided(s, org_id, project_id, decided)  # with the decision (event webhooks)
                    # an answer continues the request of whoever asked, not of who answered
                    asked_by = select(InterruptTask.requested_by).where(InterruptTask.id.in_(decided))
                    askers = (await s.scalars(asked_by)).all()
                    requested_by = next((u for u in askers if u), None)
                    if again := await continuations.callback_of(s, decided) if keep_callback else None:
                        s.add(RunCallback(run_id=run_id, deployment_id=again.deployment_id, url=again.url))
                    # a trigger's run stays nobody's when a person answers its approval: what comes after it acts as
                    # the organisation, like what came before (a pause a person's own message led to is theirs)
                    started_by_nobody = thread is not None and thread.created_by is None and org_id is not None
                    unattended = unattended or (started_by_nobody and bool(askers) and requested_by is None)
                elif not fresh and (input is not None or checkpoint_id is not None):
                    # a new message (or a replay) leaves the step the conversation waited at: its Wait steps end
                    # rather than wake a run that has moved on
                    await s.execute(
                        update(InterruptTask)
                        .where(InterruptTask.thread_id == thread_id, InterruptTask.status == "pending")
                        .where(InterruptTask.kind == "timer")
                        .values(status="cancelled", decided_at=datetime.now(UTC))
                    )
                if resume is not None or handed_over:
                    held_by = queue_key if handed_over else None
                    kept = await continuations.labels_after(s, thread_id, decided, held_by)
                    row.labels = {**(row.labels or {}), **kept} or None
                if self.dispatch:  # role api: a worker runs it, from what its row keeps (services/dispatch.py)
                    row.queued, row.handover = True, True
                    row.pending = _pending_of(
                        input, resume, decided, mode=mode, breakpoints_before=breakpoints_before or [],
                        breakpoints_after=breakpoints_after or [], durability=durability, checkpoint_id=checkpoint_id,
                        pins=pins or {}, mocks=mocks or {}, dry_run=dry_run, user_id=user_id,
                        service_connection=service_connection or unattended, unattended=unattended,
                    ) | {"dispatch": _plain({
                        "workflow": routed.model_dump(mode="json"), "routing": routing, "notes": notes,
                        "requested_by": requested_by, "fresh": fresh, "caller_run_id": caller_run_id,
                        "trigger_id": trigger_id, "client_tools": client_tools or [],
                        "client_context": client_context or [], "environment": environment or None,
                        "code_commit": code_commit,
                    })}  # fmt: skip
                    opening = self._opening(run_id, thread_id, routed, mode, routing, notes)
                    if self.stream is not None:  # its stream begins here: its worker and any server go on from it
                        s.add_all(EventStream.rows_of(run_id, opening))
                    await dispatch.notify(s, run_id)  # workers listening hear of it once this commits
                await s.commit()
        except IntegrityError as exc:
            self.active_by_thread.pop(thread_id, None)
            _let_go(code)
            if _thread_taken(exc):  # another replica created this new thread a moment earlier (R-6)
                raise Conflict(f"thread '{thread_id}' already has an active run") from exc
            raise  # anything else is not a busy thread: never report it as one (RT-20)
        except BaseException:
            self.active_by_thread.pop(thread_id, None)
            _let_go(code)
            raise

        if self.dispatch:
            _let_go(code)  # its worker takes them itself (`adopt`)
            for hook in self.dispatched_hooks:  # its finish hooks run on the worker: what its start found is kept here
                try:
                    await hook(check)
                except Exception:
                    log.exception("run.dispatched_hook_failed", run_id=run_id)
            # its conversation is held in the database until its worker frees it: not by this server
            self.active_by_thread.pop(thread_id, None)
            return self._remote_handle(
                run_id, thread_id, wf, origin=origin, deployment_id=deployment_id, version_id=version_id,
                labels=labels, project_id=project_id, priority=priority_of(priority, origin), opening=opening,
                guards=check.changes.get("guards"),
            )  # fmt: skip
        return self._launch(
            routed, run_id=run_id, thread_id=thread_id, input=input, resume=resume, mode=mode,
            breakpoints_before=breakpoints_before or [], breakpoints_after=breakpoints_after or [],
            context=context or {}, durability=durability, checkpoint_id=checkpoint_id, pins=pins or {},
            dry_run=dry_run, mocks=mocks or {}, org_id=org_id, user_id=user_id,
            service_connection=service_connection or unattended, unattended=unattended, origin=origin,
            deployment_id=deployment_id, version_id=version_id, labels=labels or {}, client_tools=client_tools or [],
            client_context=client_context or [], event_depth=event_depth, handed_over=handed_over, routing=routing,
            notes=notes, guards=check.changes.get("guards"), project_id=project_id,
            priority=priority_of(priority, origin), fresh=fresh, caller_run_id=caller_run_id, trigger_id=trigger_id,
            decided=decided, requested_by=requested_by, environment=environment,
            models=check.changes.get("models"),
            own_connectors=own_connectors, code=code,
        )  # fmt: skip

    async def _take_code(
        self, wf: Workflow, project_id: str | None, version_id: str | None, deployment_id: str | None,
        commit: str | None,
    ) -> Lease | None:  # fmt: skip
        """The workspace files a run of this version loads, for what follows here and for the run; None: the live
        ones (a draft, a version from before code was pinned, a server without a workspace)."""
        if self.code is None or project_id is None:
            return None
        held = await self.code.lease(
            wf, project_id, version_id=version_id, commit=commit, deployment_id=deployment_id
        )  # fmt: skip
        version_code.CURRENT.set(held.code if held is not None else None)
        return held

    def _launch(
        self,
        wf: Workflow,
        *,
        run_id: str,
        thread_id: str,
        input: dict[str, Any] | None,
        resume: ResumeSpec | None,
        mode: RunMode,
        breakpoints_before: list[str],
        breakpoints_after: list[str],
        context: dict[str, Any],
        durability: Literal["exit", "async", "sync"] | None,
        checkpoint_id: str | None,
        pins: dict[str, dict[str, Any]],
        dry_run: bool,
        mocks: dict[str, list[Any]],
        org_id: str | None,
        user_id: str | None,
        service_connection: bool,
        unattended: bool,
        origin: str,
        deployment_id: str | None,
        version_id: str | None,
        labels: dict[str, str],
        client_tools: list[dict[str, Any]],
        client_context: list[dict[str, str]],
        event_depth: int,
        handed_over: bool,
        routing: list[dict[str, Any]],
        notes: list[dict[str, Any]],
        guards: Any,
        project_id: str | None,
        priority: int,
        fresh: bool,
        caller_run_id: str | None,
        trigger_id: str | None,
        decided: list[str],
        requested_by: str | None,
        environment: str | None = None,
        models: Any = None,
        own_connectors: own.Own | None = None,
        opened: list[dict[str, Any]] | None = None,
        code: Lease | None = None,
    ) -> RunHandle:
        """Begin a run whose start was checked and saved (`start`, or `adopt` for a run an API server dispatched):
        its handle, and the task that runs it here. `wf`: the workflow as the run executes it (models routed).
        `opened`: the first events of a dispatched run, which its API server published (its stream goes on from
        them, and they are not published again)."""
        spec = RunSpec(
            workflow=wf,
            thread_id=thread_id,
            run_id=run_id,
            input=input,
            resume=resume,
            mode=mode,
            breakpoints_before=breakpoints_before,
            breakpoints_after=breakpoints_after,
            context=context,
            durability=durability,
            checkpoint_id=checkpoint_id,
            pins=pins,
            dry_run=dry_run,
            mocks=mocks,
            org_id=org_id,
            user_id=user_id,
            service_connection=service_connection,
            unattended=unattended,
            pin_tools=deployment_id is not None or origin == "trigger",
            client_tools=list(client_tools),
            client_context=list(client_context),
            environment=environment or None,
            labels={
                k: v
                for k, v in {"origin": origin, "deployment_id": deployment_id, "version_id": version_id}.items()
                if v
            },
        )
        handle = RunHandle(
            run_id=run_id, thread_id=thread_id, workflow_id=wf.id, workflow_name=wf.name, origin=origin,
            deployment_id=deployment_id, version_id=version_id, labels=dict(labels),
            trace_redact=list(wf.settings.trace_redact),
        )  # fmt: skip
        handle.traced = trace_ref(run_id) is not None
        handle.event_depth, handle.handed_over = event_depth, handed_over
        handle.routing = routing
        handle.start_notes = notes
        handle.guards = guards  # the organisation guards that apply to this run (AIQ-02b)
        handle.models = models  # the organisation's prices (services/org_models.py, AIQ-06a)
        handle.own_connectors = own_connectors
        handle.workflow = wf
        handle.project_id, handle.priority = project_id, priority
        handle.fresh = fresh
        handle.caller_run_id = caller_run_id
        handle.trigger_id = trigger_id
        handle.environment = environment or None
        handle.decided = decided  # an error before the answer is applied puts them back in the Inbox (R-4)
        handle.requested_by = requested_by
        handle.approvers = node_approvers(wf)
        handle.shared = self.stream is not None and (self.share_events or opened is not None)
        for event in opened or []:
            handle.events.append(event)
            handle.event_times.append(time.time_ns())
            handle.size += _json_len(event)
        if input is not None and resume is None and checkpoint_id is None and origin != "test":
            handle.input = _plain(input)  # a copy: the engine may turn the caller's message dicts into objects in place
        self.handles[run_id] = handle
        for hook in self.start_hooks:
            try:
                hook(handle)
            except Exception:
                log.exception("run.start_hook_failed", run_id=run_id)
        handle.task = asyncio.create_task(self._pump(handle, spec), name=f"run:{run_id}")
        if code is not None:  # however it ends, also when it is cancelled before it began
            handle.task.add_done_callback(lambda _: code.release())
        self._evict()
        return handle

    # ------------------------------------------------------- worker tier ----
    def room(self) -> int | None:
        """How many more runs this server may take on now (hand-overs, dispatched runs); None: no limit. Every run of
        this server that has not ended counts, waiting ones too, except runs working within their caller's slot."""
        if not self.max_runs:
            return None
        here = sum(1 for h in self.handles.values() if h.task and not h.done.is_set() and h.caller_run_id is None)
        return max(self.max_runs - here, 0)

    @run_content.keeps_org
    @version_code.scoped
    async def adopt(self, run_id: str) -> RunHandle:
        """Run here a run an API server dispatched (AGENTCANVAS_ROLE=api) and this server claimed
        (services/dispatch.py), under the id its caller holds. Its start was checked and saved there (the
        organisation's policies, holds, input guards, spending caps, files, answers); here the prepare hooks (the
        project's secrets, the security gate), whether the organisation is closed or suspended, and the guards that
        apply to it are read again, since time passed and this is another server."""
        if self.draining:
            raise Unavailable("this server is restarting", retry_after=5)
        async with self.db.sessionmaker() as s:
            content_org = await ScopeRepo(s).org_of("run", run_id)
        CONTENT_ORG.set(content_org)  # SEC-8: its start arguments and events are its organisation's
        await run_content.ready(content_org)
        async with self.db.sessionmaker() as s:
            row = await s.get(Run, run_id)
            thread = await s.get(Thread, row.thread_id) if row is not None else None
            if row is None or thread is None:
                raise NotFound(f"run '{run_id}' is gone")
            kept = dict(row.pending or {})
            opened = None
            if self.stream is not None:  # what its API server published of it: its stream goes on from there
                q = select(RunEvent.payload).where(RunEvent.run_id == run_id).order_by(RunEvent.seq)
                opened = [e for e in (await s.scalars(q)).all() if isinstance(e, dict)]
            await s.commit()
        d = kept.get("dispatch")
        if not isinstance(d, dict) or not isinstance(d.get("workflow"), dict):
            raise InvalidInput("its start was not kept; start the run again")
        wf = Workflow.model_validate(d["workflow"])
        thread_id = row.thread_id
        if thread_id in self.active_by_thread:
            raise self._busy(thread_id, wf.id)
        self.active_by_thread[thread_id] = run_id
        resume = kept.get("resume")
        answer = (
            ResumeSpec(
                value=resume.get("value"), interrupt_id=resume.get("interrupt_id"), wake=bool(resume.get("wake")),
                by_id=bool(resume.get("by_id")),
            )
            if isinstance(resume, dict)
            else None
        )  # fmt: skip
        code: Lease | None = None
        try:
            async with self.db.sessionmaker() as s:
                project_id = await s.scalar(select(WorkflowRow.project_id).where(WorkflowRow.id == wf.id))
            if project_id is not None:
                from agentcanvas.services.projects import PROJECT_OF

                PROJECT_OF[wf.id] = project_id
            code = await self._take_code(
                wf, project_id, row.workflow_version_id, thread.deployment_id, d.get("code_commit")
            )
            for prepare in self.prepare_hooks:
                await prepare(wf)
            async with self.db.sessionmaker() as s:
                org_id = await ScopeRepo(s).org_of("workflow", wf.id)
                await offboarding.refuse_if_closed(s, org_id)  # suspended (by its admin, Matura, the operator) since
            # admitted at its start (held runs, policies, input guards): what is read again is which guards apply
            check = StartCheck(
                workflow=wf, run_id=run_id, org_id=org_id, project_id=project_id, deployment_id=thread.deployment_id,
                origin=row.origin or "user", handed_over=True, resume=answer is not None, input=kept.get("input"),
                trigger_id=d.get("trigger_id") or row.trigger_id, environment=d.get("environment"),
            )  # fmt: skip
            for start_check in self.start_checks:
                await start_check(check)
            async with self.db.sessionmaker() as s:
                own_connectors = await own.load(s, org_id, wf)
            own.refuse(own_connectors, wf)
            again = None  # from here on the run holds it; its input stays until it ends (`start`)
            if kept.get("input") is not None and answer is None:
                again = {k: v for k, v in kept.items() if k != "dispatch"} | {"fresh": bool(d.get("fresh"))}
            async with self.db.sessionmaker() as s:
                await s.execute(update(Run).where(Run.id == run_id).values(pending=again))
                await s.commit()
        except BaseException:
            self.active_by_thread.pop(thread_id, None)
            _let_go(code)
            raise
        origin = row.origin or "user"
        deployment_id = thread.deployment_id
        return self._launch(
            wf, run_id=run_id, thread_id=thread_id, input=kept.get("input"), resume=answer,
            mode=kept.get("mode") or "normal", breakpoints_before=list(kept.get("breakpoints_before") or []),
            breakpoints_after=list(kept.get("breakpoints_after") or []), context=dict(row.context or {}),
            durability=kept.get("durability"), checkpoint_id=kept.get("checkpoint_id"), pins=kept.get("pins") or {},
            dry_run=bool(kept.get("dry_run")), mocks=kept.get("mocks") or {}, org_id=org_id,
            user_id=kept.get("user_id"), service_connection=bool(kept.get("service_connection")),
            unattended=bool(kept.get("unattended")), origin=origin,
            deployment_id=deployment_id, version_id=row.workflow_version_id, labels=dict(row.labels or {}),
            client_tools=list(d.get("client_tools") or []), client_context=list(d.get("client_context") or []),
            event_depth=row.event_depth or 0, handed_over=False, routing=list(d.get("routing") or []),
            notes=list(d.get("notes") or []), guards=check.changes.get("guards"), project_id=project_id,
            priority=row.priority or 0, fresh=bool(d.get("fresh")), caller_run_id=d.get("caller_run_id"),
            trigger_id=d.get("trigger_id") or row.trigger_id, decided=list(kept.get("decided") or []),
            requested_by=d.get("requested_by"), environment=d.get("environment"),
            models=check.changes.get("models"), own_connectors=own_connectors, opened=opened,
            code=code,
        )  # fmt: skip

    @staticmethod
    def _opening(
        run_id: str, thread_id: str, wf: Workflow, mode: str, routing: list[dict[str, Any]], notes: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """A run's first events, numbered: its start, the models routing gave its blocks, and its start checks' notes
        (as `_pump` publishes them)."""
        started = {"type": "RUN_STARTED", "runId": run_id, "threadId": thread_id, "workflowId": wf.id, "mode": mode,
                   "adapter": wf.framework}  # fmt: skip
        route = [{"type": "CUSTOM", "name": "ac.route", "value": n} for n in routing]
        return [{**event, "seq": i + 1} for i, event in enumerate([started, *route, *notes])]

    def _remote_handle(
        self,
        run_id: str,
        thread_id: str,
        wf: Workflow,
        *,
        origin: str,
        deployment_id: str | None,
        version_id: str | None,
        labels: dict[str, str] | None,
        project_id: str | None,
        priority: int,
        opening: list[dict[str, Any]],
        guards: Any,
    ) -> RunHandle:
        """The handle of a run dispatched to a worker: what the caller waits on and streams from. Its start and notes
        now; then, with the shared stream, its events as the worker publishes them, else its steps and outcome once
        its row says it ended."""
        h = RunHandle(
            run_id=run_id, thread_id=thread_id, workflow_id=wf.id, workflow_name=wf.name, origin=origin,
            deployment_id=deployment_id, version_id=version_id, labels=dict(labels or {}),
            trace_redact=list(wf.settings.trace_redact), remote=True, follow=run_id,
        )  # fmt: skip
        h.workflow, h.project_id, h.priority = wf, project_id, priority
        h.guards = guards  # the worker applies them; here they say what its caller's stream may carry
        h.traced = trace_ref(run_id) is not None
        for event in opening:
            h.events.append(event)
            h.event_times.append(time.time_ns())
        self._prune_remote()
        self.remote[run_id] = h
        if self.stream is not None:
            self._mirrors[run_id] = background(self._mirror(h), f"runner:mirror:{run_id}")
        if self._follower is None or self._follower.done():  # every dispatched run's row: one query a round
            self._follower = background(self._follow_remote(), "runner:remote")
        return h

    async def _mirror(self, h: RunHandle) -> None:
        """Stream a dispatched run here as its worker publishes it (the shared stream), until it ends; then its
        status and figures as its row keeps them."""
        assert self.stream is not None
        tail = self.stream.tail(h.run_id, after=len(h.events))
        try:
            for attempt in range(5):
                try:
                    async for got in tail:
                        h.follow = tail.run_id
                        event = got
                        if got.get("type") in TERMINAL:
                            event = {**got, "runId": h.run_id, "threadId": h.thread_id}
                            h.status = status_of(event)
                        await self._emit(h, event)
                    break
                except Exception:  # the database went away for a moment: follow on from where it stopped
                    log.exception("runner.mirror_failed", run_id=h.run_id, attempt=attempt)
                    await asyncio.sleep(1.0)
                    tail = self.stream.tail(tail.run_id, after=0 if tail.run_id != h.run_id else len(h.events))
            else:
                lost = "its events could not be followed"
                await self._emit(
                    h,
                    {
                        "type": "RUN_ERROR",
                        "code": "internal",
                        "runId": h.run_id,
                        "threadId": h.thread_id,
                        "message": lost,
                    },
                )
            try:
                async with self.db.sessionmaker() as s:
                    cols = (Run.status, Run.tokens_in, Run.tokens_out, Run.cost_usd)
                    row = (await s.execute(select(*cols).where(Run.id == tail.run_id))).first()
                    await s.commit()
                if row is not None and row.status != "running":
                    h.status = row.status
                    h.usage.update(input_tokens=row.tokens_in or 0, output_tokens=row.tokens_out or 0,
                                   cost_usd=row.cost_usd or 0.0)  # fmt: skip
            except Exception:
                log.exception("runner.mirror_row_failed", run_id=h.run_id)
        finally:
            self._mirrors.pop(h.run_id, None)
            if h.status == "running":
                h.status = "error"
            h.admitted_at = h.admitted_at or time.perf_counter()
            h.admitted.set()
            h.finished_at = time.monotonic()
            h.done.set()
            async with h.changed:
                h.changed.notify_all()

    async def _follow_remote(self) -> None:
        """Follow the rows of this server's dispatched runs until each ends (one query a round for all of them)."""
        while True:
            self._prune_remote()
            live = {h.follow or h.run_id: h for h in self.remote.values() if not h.done.is_set()}
            if not live:
                self._follower = None
                return
            try:
                await self._poll_remote(live)
            except Exception:
                log.exception("runner.remote_poll_failed")
            await asyncio.sleep(self.remote_poll_s)

    def _prune_remote(self) -> None:
        """Forget dispatched runs that ended a while ago (their callers have read them), and the oldest ended ones
        past `keep_finished`."""
        now = time.monotonic()
        ended = [run_id for run_id, h in self.remote.items() if h.finished_at is not None]
        for run_id in ended:
            h = self.remote[run_id]
            if now - (h.finished_at or now) > REMOTE_KEEP_S or len(self.remote) > self._keep:
                del self.remote[run_id]

    async def _poll_remote(self, live: dict[str, RunHandle]) -> None:
        cols = (Run.id, Run.thread_id, Run.status, Run.error, Run.queued, Run.handover, Run.queue_key)
        async with self.db.sessionmaker() as s:
            rows = {r.id: r for r in (await s.execute(select(*cols).where(Run.id.in_(list(live))))).all()}
            ended: list[tuple[RunHandle, Any]] = []
            for run_id, h in live.items():
                r = rows.get(run_id)
                if r is not None and r.status == "running":
                    if not r.handover and not r.queued and not h.admitted.is_set():  # a worker took it on
                        h.admitted_at = time.perf_counter()
                        h.admitted.set()
                    continue
                if h.run_id in self._mirrors:  # the shared stream carries it to its end (`_mirror`)
                    continue
                if r is not None and r.status == "interrupted" and r.error is not None:
                    # stopped by a restart (its worker drained or died): the hand-over continues it as another run
                    nxt = await s.scalar(
                        select(Run.id)
                        .where(Run.thread_id == r.thread_id, Run.queue_key == (r.queue_key or r.id), Run.id != r.id)
                        .order_by(Run.started_at.desc(), Run.id.desc())
                        .limit(1)
                    )
                    if nxt is not None:
                        h.follow = nxt
                    continue
                ended.append((h, r))
            for h, r in ended:
                await self._remote_ended(s, h, r)
            await s.commit()

    async def _remote_ended(self, s: Any, h: RunHandle, r: Any) -> None:
        """A dispatched run ended: its steps and outcome as its row keeps them, then its handle is done."""
        if r is None:  # its conversation was deleted meanwhile
            status, events = "cancelled", [{"type": "RUN_ERROR", "code": "cancelled", "message": CONVERSATION_DELETED}]
        else:
            cols = (Run.id, Run.status, Run.error, Run.output, Run.interrupts, Run.events, Run.tokens_in,
                    Run.tokens_out, Run.cost_usd)  # fmt: skip
            row = (await s.execute(select(*cols).where(Run.id == r.id))).one()  # some are deferred: named here
            interrupts = row.interrupts
            if row.status == "interrupted" and interrupts is None:  # not kept on the row (not a deployment's run)
                asked = select(InterruptTask).where(InterruptTask.run_id == row.id, InterruptTask.status == "pending")
                interrupts = [{"id": t.id, "kind": t.kind, "payload": t.payload, "canvas_node_id": t.canvas_node_id}
                              for t in (await s.scalars(asked)).all()]  # fmt: skip
            status, events = row.status, remote_events(row, interrupts or [])
            h.usage.update(
                input_tokens=row.tokens_in or 0, output_tokens=row.tokens_out or 0, cost_usd=row.cost_usd or 0.0
            )
        h.status = status
        for event in events:
            await self._emit(h, {**event, "runId": h.run_id, "threadId": h.thread_id})
        h.admitted_at = h.admitted_at or time.perf_counter()
        h.admitted.set()
        h.finished_at = time.monotonic()
        h.done.set()
        async with h.changed:
            h.changed.notify_all()

    @staticmethod
    async def _last_context(s: Any, thread_id: str) -> dict[str, Any]:
        q = select(Run.context).where(Run.thread_id == thread_id).order_by(Run.id.desc()).limit(1)
        return (await s.scalar(q)) or {}

    async def _decide_interrupts(
        self, s: Any, thread_id: str, resume: ResumeSpec, decided_by: str | None
    ) -> tuple[list[str], ResumeSpec]:
        """Mark the answered Inbox items decided; returns their ids (none for a breakpoint) and the resume naming
        them: the engine is always told which pause an answer is for (strict resume), so parallel pauses answer
        separately. `resume.by_id`: several pauses answered together, each with its own answer (AG-UI). A Wait step
        (kind "timer") is ended only by its time or its event (`resume.wake`): nobody can answer it, and an answer
        that names nothing goes to the one other pause waiting, never to a Wait step."""

        def decision(value: Any) -> dict[str, Any]:
            return value if isinstance(value, dict) else {"value": value}

        now = datetime.now(UTC)
        if resume.wake:
            row = await s.get(InterruptTask, resume.interrupt_id) if resume.interrupt_id else None
            if row is None or row.kind != "timer" or row.status != "pending":
                raise Conflict("this Wait step is no longer waiting")
            pairs: list[tuple[str | None, Any]] = [(row.id, resume.value)]
        elif resume.by_id:
            pairs = list(resume.value.items())
        else:
            pairs = [(resume.interrupt_id, resume.value)]
            if not resume.interrupt_id:  # names nothing: the one pause a person may answer, beside any Wait steps
                waiting = (InterruptTask.thread_id == thread_id, InterruptTask.status == "pending")
                kinds = (await s.execute(select(InterruptTask.id, InterruptTask.kind).where(*waiting))).all()
                others = [i for i, kind in kinds if kind != "timer"]
                if len(others) < len(kinds):  # a Wait step waits too
                    if len(others) != 1:
                        raise Conflict(
                            "this conversation also waits at a Wait step: name the item to answer (interrupt_id)"
                            if others
                            else "this run is at a Wait step: it continues on its own when the time comes or its "
                            "event arrives, and cannot be answered (Stop cancels it)"
                        )
                    pairs = [(others[0], resume.value)]
        ids: list[str] = []
        for asked, value in pairs:
            row = await s.get(InterruptTask, asked) if asked else None
            if asked and row is None and await self._client_tool_call(s, thread_id, asked):
                continue  # a tool call the caller's application answers (AG-UI): no Inbox item to decide
            if row is not None and row.kind == "timer" and not resume.wake:
                raise Conflict(
                    "this run's wait was cancelled, and the run with it"
                    if row.status == "cancelled"
                    else "this run is at a Wait step: it continues on its own when the time comes or its event "
                    "arrives, and cannot be answered (Stop cancels it)"
                )
            task = await answered(s, thread_id, asked)  # unknown, decided or expired: refused with the reason
            if task is None:  # a breakpoint: nothing waits in the Inbox
                continue
            res = await s.execute(
                update(InterruptTask)
                .where(InterruptTask.id == task.id, InterruptTask.status == "pending")
                .values(status="decided", decision=decision(value), decided_by=decided_by, decided_at=now)
            )
            if res.rowcount == 0:  # type: ignore[attr-defined]
                raise Conflict(over(task.id, "decided"))  # a concurrent decision won
            ids.append(task.id)
        if resume.by_id or not ids:
            return ids, resume
        return ids, replace(resume, interrupt_id=ids[0])

    @staticmethod
    async def _client_tool_call(s: Any, thread_id: str, interrupt_id: str) -> bool:
        """Whether the conversation's last run paused for this tool call of the caller's application (AG-UI)."""
        paused = (Run.thread_id == thread_id, Run.status == "interrupted")  # not the run being started to answer it
        q = select(Run.interrupts).where(*paused).order_by(Run.started_at.desc(), Run.id.desc())
        asked = await s.scalar(q.limit(1)) or []
        return any(isinstance(i, dict) and i.get("id") == interrupt_id and i.get("kind") == CLIENT_TOOL for i in asked)

    async def _tool_drift(self, h: RunHandle, spec: RunSpec, warning: dict[str, Any]) -> None:
        """An app connector's server changed tools this run's version pinned (E-4): the deployment keeps it for the
        editor, and the change is audited once (not on every run that meets it). Never fails the run."""
        resource = str(warning.get("resource") or "")
        seen = {k: warning[k] for k in ("added", "changed", "outcome", "unpinned") if warning.get(k) is not None}
        drifted = bool(warning.get("added") or warning.get("changed"))  # an unpinned old version is only shown
        try:
            async with self.db.sessionmaker() as s:
                dep = await s.get(Deployment, h.deployment_id) if h.deployment_id else None
                if dep is not None and dep.version_id == h.version_id:  # what the deployment serves now
                    kept = dict(dep.tool_drift or {})
                    before = {k: v for k, v in (kept.get(resource) or {}).items() if k not in ("run_id", "seen_at")}
                    new = before != seen
                    if new:
                        kept[resource] = {**seen, "run_id": h.run_id, "seen_at": datetime.now(UTC).isoformat()}
                        dep.tool_drift = kept
                else:  # a draft schedule, or a conversation still on an older version
                    key = (h.workflow_id, h.version_id or "", resource)
                    new = self._drift_seen.get(key) != seen
                    self._drift_seen[key] = seen
                    while len(self._drift_seen) > 1000:
                        self._drift_seen.popitem(last=False)
                if new and drifted and spec.org_id:
                    detail = {
                        "workflow_id": h.workflow_id, "deployment_id": h.deployment_id, "version_id": h.version_id,
                        "resource": resource, **seen,
                    }  # fmt: skip
                    row = AuditLog(
                        org_id=spec.org_id, actor_id=None, action="mcp_tool_drift", target=f"run_id={h.run_id}",
                        detail=detail,
                    )  # fmt: skip
                    await AuditRepo(s).add(row, commit=False)  # the outbox takes it to the SIEM
                await s.commit()
        except Exception:
            log.exception("run.tool_drift_not_recorded", run_id=h.run_id, resource=resource)

    # ---------------------------------------------------------------- pump ----
    async def _emit(self, h: RunHandle, event: dict[str, Any], size: int | None = None) -> None:
        """Publish an event. `size`: its length as JSON text when the caller measured it already (the masker did)."""
        event = {**event, "seq": len(h.events) + 1}
        h.events.append(event)
        if h.shared and self.stream is not None:  # any server streams it (OPS-2b): written as it is now, whole
            self.stream.append(h.run_id, event)
        h.size += _json_len(event) if size is None else size + SEQ_BYTES
        if h.size > RUNNING_BYTES:
            self._trim(h)
        h.event_times.append(time.time_ns())
        async with h.changed:
            h.changed.notify_all()

    async def _pump(self, h: RunHandle, spec: RunSpec) -> None:
        h.started = True  # from here on a cancel reaches the code below, which always finishes the run
        started = time.perf_counter()
        # app connectors that sign in read it per call (G-7), and A2A and MCP calls name the run (runtime/nesting.py)
        CURRENT.set(RunIdentity(
            spec.org_id, spec.user_id, spec.service_connection, spec.unattended, project_id=h.project_id,
            environment=spec.environment, run_id=h.run_id,
        ))  # fmt: skip
        CONTENT_ORG.set(spec.org_id)  # SEC-8: what the run stores is encrypted with its organisation's key
        GUARDS.set(h.guards)  # tool results, knowledge and what steps send pass the organisation's guards there
        own.CURRENT.set(h.own_connectors)  # its blocks find its own organisation's connectors, never another's
        MODEL_OVERLAY.set(h.models)  # the run's model calls are priced with the organisation's registry (AIQ-06a)
        status, error, interrupts = "error", None, []
        # The run's last events are published only after the run is finalised (saved, thread released): a client
        # that sends its next message the moment it reads RUN_FINISHED must find the thread free, not 'already has
        # an active run'. Everything from the first terminal event on waits here, in order.
        held = h.held

        async def emit(event: dict[str, Any], size: int | None = None) -> None:
            if held or event["type"] in ("RUN_FINISHED", "RUN_ERROR"):
                held.append(event)
            else:
                await self._emit(h, event, size)

        # every adapter's events are masked here, with the project's secret values: a framework that forgets to
        # cannot put a key a model or a tool echoed into the stream, the stored run or its recording (RT-13); the
        # masker measures each event's size on the way (`_emit`)
        hide: Callable[[Any], tuple[Any, int]] = lambda payload: (payload, 0)  # noqa: E731 - set with the resources

        def late_usage(record: dict[str, Any]) -> None:  # reported after the run stopped: before its last event
            event = self._priced(h, {"type": "CUSTOM", "name": "ac.usage", "value": hide(record)[0]})
            at = next((i for i, e in enumerate(held) if e["type"] in ("RUN_FINISHED", "RUN_ERROR")), len(held))
            held.insert(at, event)

        spec.on_usage = late_usage
        budget = spec.workflow.settings.budget
        events: Any = None  # the adapter's async generator (closed in `finally`)
        by_period = budget is not None and (
            budget.daily_max_cost_usd is not None or budget.monthly_max_cost_usd is not None
        )
        try:
            if h.stop_requested:  # stopped before its task began (`_stop_task`)
                raise asyncio.CancelledError
            if h.fresh:  # a new conversation starts empty, whatever saved state a deleted one left under its id
                # (callers choose ids, across organisations); cleared once its thread row is ours, so never under a
                # run another server has on it
                await self.forget_thread(h.thread_id)
            if not h.events:  # a dispatched run's API server published these already (`_launch`, `opened`)
                await self._emit(
                    h,
                    {
                        "type": "RUN_STARTED",
                        "runId": h.run_id,
                        "threadId": h.thread_id,
                        "workflowId": h.workflow_id,
                        "mode": spec.mode,
                        "adapter": spec.workflow.framework,
                    },
                )
                for note in h.routing:
                    await self._emit(h, {"type": "CUSTOM", "name": "ac.route", "value": note})
                for event in h.start_notes:
                    await self._emit(h, event)
            if self.admission is not None:  # past the organisation's concurrent-run limit it waits for a slot

                async def queued(place: dict[str, Any]) -> None:
                    h.waiting = True
                    await self._emit(h, {"type": "CUSTOM", "name": "ac.queued", "value": place})

                await self.admission.wait(
                    h.run_id,
                    spec.org_id,
                    h.project_id,
                    queued,
                    lambda: _pending(h, spec),
                    caller=h.caller_run_id,
                    deployment_id=h.deployment_id,
                )
                h.waiting = False
                started = time.perf_counter()  # its duration (and budget's time limit) count from here
            h.admitted_at = time.perf_counter()
            h.admitted.set()
            before = await self._spent(h, budget) if budget else Spent()
            check_budget(budget, h.usage, before)  # a conversation that is already over budget does not start
            await self._spend_caps(h, saved=True)  # nor one whose organisation reached a cap while it waited
            resources = self.resources(spec.thread_id, spec.workflow, spec.environment)
            hide = sizing_masker(list(to_hide(resources).values()))
            adapter = self.adapter_for(spec.workflow)
            h.holds_pauses = supports(adapter, "thread_state")
            h.time_limit_s = await self._time_limit(h, budget)
            # a run that saves its state as it goes shows by it that it began; any other says so before it does
            saves = h.holds_pauses and (spec.durability or spec.workflow.settings.durability) != "exit"
            unsaid = spec.input is not None and spec.resume is None and not saves
            if unsaid and not h.holds_pauses:
                await self._begun(h)
                unsaid = False
            asked = spec.workflow.settings.recursion_limit
            events = adapter.execute(replace(spec, workflow=capped(spec.workflow, self.max_steps)), resources)
            first = True
            async with asyncio.timeout(h.time_limit_s):
                async for unmasked in events:
                    if unsaid and unmasked["type"] == "STEP_STARTED":  # the step starts once this is taken
                        await self._begun(h)
                        unsaid = False
                    if first:  # the workflow answered: how long it took from the slot (graph build, state, step)
                        first = False
                        for hook in self.first_event_hooks:
                            hook(h, time.perf_counter() - (h.admitted_at or started))
                    raw, size = hide(unmasked)
                    if raw["type"] == "CUSTOM" and raw.get("name") == "ac.usage":
                        priced = self._priced(h, raw)
                        await emit(priced)
                        now = await self._concurrent_spend(h, before) if by_period else before
                        await self._cost_alerts(h, budget, now)
                        check_budget(budget, h.usage, now)
                        await self._spend_caps(h, saved=by_period)
                        continue
                    for note in h.guards.take_unsent() if h.guards is not None else ():
                        await emit(note)  # what the organisation's guards decided outside a graph's own stream
                    ev = raw
                    if ev["type"] == "CUSTOM" and isinstance(ev.get("value"), dict) and "ac_event" in ev["value"]:
                        h.emitted.append(ev["value"])
                    if ev["type"] == "CUSTOM" and ev.get("name") == "ac.warning" and _is_drift(ev.get("value")):
                        await self._tool_drift(h, spec, ev["value"])
                    if ev["type"] == "RUN_FINISHED":
                        interrupts = ev.get("interrupts", [])
                        status = "interrupted" if ev["outcome"] == "interrupt" else "success"
                        ev = {
                            **raw,
                            "runId": h.run_id,
                            "threadId": h.thread_id,
                            "status": status,
                            "duration_ms": round((time.perf_counter() - started) * 1000),
                            "usage": dict(h.usage),
                            "traced": h.traced,
                        }
                        if h.guards is not None:  # the answer passes the organisation's output guards first
                            ev, notes = await h.guards.check_finished(ev)
                            for note in notes:
                                await emit(note)
                            if ev["type"] == "RUN_ERROR":
                                status, error, interrupts = "error", ev.get("message"), []
                    elif ev["type"] == "RUN_ERROR":
                        raw = {**raw, "message": in_words(raw.get("message"))}
                        if raw.get("code") == "recursion_limit" and self.max_steps and asked > self.max_steps:
                            raw["message"] = explained(raw["message"], asked, self.max_steps)
                        status, error = "error", raw["message"]
                        if ev.get("code") == "unknown_interrupt" and ev.get("reason") == "not_pending":
                            refused = set(ev.get("interrupt_ids") or [])  # moved past: no answer can apply
                            h.withdrawn = [i for i in h.decided if i in refused]
                        ev = {**raw, "runId": h.run_id, "threadId": h.thread_id}
                    await emit(ev, size if ev is raw else None)
        except (BudgetExceeded, TimeoutError) as exc:
            status, code = "error", "budget_exceeded"
            seconds = budget.max_seconds if budget else None
            error = str(exc) if isinstance(exc, BudgetExceeded) else f"budget exceeded: ran longer than {seconds} s"
            if isinstance(exc, TimeoutError) and not seconds:  # the backstop, not the workflow's own limit
                code = "run_timeout"
                error = (
                    f"stopped: ran longer than {h.time_limit_s:g} s, the longest a run may take here "
                    "(AGENTCANVAS_MAX_RUN_SECONDS, or the organisation's lower limit); give the workflow a time limit "
                    "of its own in its budget if it needs longer"
                )
            await emit(
                {
                    "type": "RUN_ERROR",
                    "code": code,
                    "message": error,
                    "usage": dict(h.usage),
                    "runId": h.run_id,
                    "threadId": h.thread_id,
                },
            )
        except SpendCapStop as exc:
            status, error = "error", str(exc)
            await emit(
                {"type": "RUN_ERROR", "code": "spending_cap", "message": error, "usage": dict(h.usage),
                 "runId": h.run_id, "threadId": h.thread_id},
            )  # fmt: skip
        except PodFull as exc:  # it never began here: a server with room continues it (services/redeploy.py)
            h.drained = True
            status, error = "interrupted", str(exc)
            await emit(
                {"type": "RUN_ERROR", "code": "redeploy", "message": error, "runId": h.run_id,
                 "threadId": h.thread_id},
            )  # fmt: skip
        except QueueTimeout as exc:  # it never began: nothing to stop or save but its outcome
            status, error = "error", str(exc)
            await emit(
                {"type": "RUN_ERROR", "code": "queue_timeout", "message": error, "runId": h.run_id,
                 "threadId": h.thread_id},
            )  # fmt: skip
        except asyncio.CancelledError:
            if h.superseded:
                status, error, code = "interrupted", "another server took this run over", "superseded"
            elif h.drained:  # paused at the last checkpoint; another instance continues it (FR-X-10)
                status, error = "interrupted", "paused for a server restart; it continues automatically"
                code = "redeploy"
            else:
                status, error, code = "cancelled", h.stop_reason or CANCELLED_BY_USER, "cancelled"
            await emit(
                {
                    "type": "RUN_ERROR",
                    "code": code,
                    "message": error,
                    "runId": h.run_id,
                    "threadId": h.thread_id,
                },
            )
        except Exception as exc:  # noqa: BLE001 - raised before the adapter could redact it (graph build, MCP): R-7
            status, error = "error", _without_secrets(f"{type(exc).__name__}: {exc}")
            trace = _without_secrets("".join(traceback.format_exception(exc)))
            log.error("run.crashed", run_id=h.run_id, error=error, traceback=trace)
            await emit(
                {"type": "RUN_ERROR", "code": "internal", "message": error, "runId": h.run_id, "threadId": h.thread_id},
            )
        finally:
            h.finishing = True  # from here on the run only saves itself; `cancel()` and friends leave it alone
            try:
                await self._close(h, events, status, error, interrupts, held)
            finally:  # however the save went, whoever waits for the run is told it is over
                if h.shared and self.stream is not None:  # after its last events: its stream ends here
                    self.stream.end(h.run_id, len(h.events) + 1)
                h.admitted_at = h.admitted_at or time.perf_counter()
                h.admitted.set()
                h.finished_at = time.monotonic()
                h.done.set()
                if self.admission is not None:
                    self.admission.freed(h.run_id)
                self._evict()  # a quiet server must not hold finished runs' events beyond its limits
                async with h.changed:
                    h.changed.notify_all()
            # event handlers may take long and start or resume runs (on this thread too): nobody waiting for the
            # run waits for them, but they still run in its task, so a shutdown lets them finish
            await self._hooks(self.after_hooks, h, status, error, interrupts)

    async def _close(
        self,
        h: RunHandle,
        events: Any,
        status: str,
        error: str | None,
        interrupts: list[dict[str, Any]],
        held: list[dict[str, Any]],
    ) -> None:
        """Save a run's outcome, free its thread, publish its last events and run the finish hooks."""
        try:
            if events is not None:
                await self._close_events(h, events)
            h.status = status
            await self._finish(h, status, error, interrupts)
        finally:  # even if finalising was cut short: the thread is released and the last events are published
            if self.caps is not None:
                self.caps.ended(h.run_id)
            if self.active_by_thread.get(h.thread_id) == h.run_id:  # the thread is free for its next run
                del self.active_by_thread[h.thread_id]
            for event in held:
                await self._emit(h, event)
        await self._hooks(self.finish_hooks, h, status, error, interrupts)

    async def _close_events(self, h: RunHandle, events: Any) -> None:
        """Close the adapter's event stream (stops the graph if we left early: budget, time limit, cancel), giving it
        `close_timeout_s`. A framework stuck in a call that ignores cancellation is left to finish in the background
        (not awaited: `wait_for` would wait for the cancellation too) and the run is saved anyway, so its thread and
        its slot are freed."""
        closing = asyncio.ensure_future(events.aclose())
        done, _ = await asyncio.wait({closing}, timeout=self.close_timeout_s)
        if not done:
            log.warning("run.close_timeout", run_id=h.run_id, seconds=self.close_timeout_s)
            _LEFT_BEHIND.add(closing)  # kept referenced until it ends, whenever that is
            closing.add_done_callback(_LEFT_BEHIND.discard)
            closing.cancel()
            return
        if not closing.cancelled() and (exc := closing.exception()) is not None:
            # an adapter that fails to stop must not leave the run "running" until a sweep
            log.error("run.close_failed", run_id=h.run_id, error=_without_secrets(f"{type(exc).__name__}: {exc}"))

    @staticmethod
    async def _hooks(hooks: list[Callable[..., Any]], h: RunHandle, *args: Any) -> None:
        for hook in hooks:
            try:
                await hook(h, *args)
            except Exception:
                log.exception("run.finish_hook_failed", run_id=h.run_id)

    async def _begun(self, h: RunHandle) -> None:
        """Its first step starts now and nothing it saved will show it: from here on it is never started again."""
        async with self.db.sessionmaker() as s:
            await s.execute(update(Run).where(Run.id == h.run_id).values(pending={"begun": True}))
            await s.commit()

    async def _finish(self, h: RunHandle, status: str, error: str | None, interrupts: list[dict[str, Any]]) -> None:
        thread_status = {"success": "idle", "interrupted": "interrupted", "cancelled": "idle"}.get(status, "error")
        try:
            async with self.db.sessionmaker() as s:
                res = await s.execute(
                    update(Run)
                    .where(Run.id == h.run_id, Run.status == "running")  # a swept run belongs to its new instance
                    .values(
                        status=status,
                        error=error,
                        ended_at=datetime.now(UTC),
                        tokens_in=h.usage["input_tokens"],
                        tokens_out=h.usage["output_tokens"],
                        cost_usd=h.usage["cost_usd"],
                        cache_hits=h.usage["cache_hits"],
                        fallbacks=h.usage["fallbacks"],
                        models=sorted(h.model_calls)[:50] or None,
                        recording=_recording(h, status),
                        events=compact([*h.events, *h.held], h.event_times, time.time_ns()),
                        handover=h.drained,
                        **({} if h.drained else {"pending": None}),  # else its next server may need it
                        **_result_columns(h, interrupts),
                    )
                )
                if res.rowcount == 0:  # type: ignore[attr-defined]
                    gone = await s.get(Thread, h.thread_id) is None
                    await s.commit()
                    if gone:  # deleted while it ran: what its last checkpoint saved must not outlive it
                        await self.forget_thread(h.thread_id)
                    return
                await s.execute(update(Thread).where(Thread.id == h.thread_id).values(status=thread_status))
                untouched = not any(e.get("type") == "STEP_FINISHED" for e in h.events)
                # failed, cancelled or stopped by a restart before the answer took: the run still waits for it
                stopped = status in ("error", "cancelled") or (status == "interrupted" and h.drained)
                if stopped and h.decided and untouched:
                    back = [i for i in h.decided if i not in h.withdrawn]
                    await s.execute(
                        update(InterruptTask)
                        .where(InterruptTask.id.in_(back), InterruptTask.status == "decided")
                        .values(status="pending", decision=None, decided_by=None, decided_at=None)
                    )
                    # the framework moved past these: the answer never applied, and no answer ever will
                    await s.execute(
                        update(InterruptTask)
                        .where(InterruptTask.id.in_(h.withdrawn), InterruptTask.status == "decided")
                        .values(status="withdrawn", decision=None, decided_by=None, decided_at=datetime.now(UTC))
                    )
                    if thread_status in ("error", "idle"):
                        # nothing ran: the conversation is as it was, and waits only while something still waits
                        waits = bool(back) or await still_waits(s, h.thread_id)
                        settled = "interrupted" if waits else "idle"
                        await s.execute(update(Thread).where(Thread.id == h.thread_id).values(status=settled))
                for intr in interrupts:
                    if intr.get("kind") == CLIENT_TOOL:  # the caller's application answers it: not an Inbox item
                        continue
                    asked = {
                        "run_id": h.run_id, "canvas_node_id": intr.get("canvas_node_id") or "", "kind": intr["kind"],
                        "payload": _as_object(intr["payload"]), "requested_by": h.requested_by,
                        "approvers": h.approvers.get(intr.get("canvas_node_id") or ""), "assignee_role": None,
                        "noticed": None,  # announced again when asked again
                        "escalate_at": escalate_at(h.approvers.get(intr.get("canvas_node_id") or "")),
                        "escalated_at": None, **_waiting(intr),
                    }  # fmt: skip
                    row = await s.get(InterruptTask, intr["id"])
                    if row is None:
                        s.add(InterruptTask(id=intr["id"], thread_id=h.thread_id, **asked))
                    elif row.status != "pending":  # asked again (its answer did not take): open it again
                        await s.execute(
                            update(InterruptTask)
                            .where(InterruptTask.id == intr["id"])
                            .values(status="pending", decision=None, decided_by=None, decided_at=None, **asked)
                        )
                if status in ("success", "interrupted") and not h.drained and not h.superseded:
                    # the run reported every pause its conversation still has: a Wait step it left behind (a time
                    # that passed while another branch waited) must not wake the conversation later
                    reported = [i["id"] for i in interrupts]
                    if h.holds_pauses:  # and a question it moved past (a new message, a replay) is withdrawn
                        await withdraw(s, h.thread_id, reported, datetime.now(UTC))
                    else:
                        left = (InterruptTask.thread_id == h.thread_id, InterruptTask.status == "pending")
                        await s.execute(
                            update(InterruptTask)
                            .where(*left, InterruptTask.kind == "timer", InterruptTask.id.not_in(reported))
                            .values(status="cancelled", decided_at=datetime.now(UTC))
                        )
                s.add_all(rubric_scores(h))
                await s.commit()
        except Exception:
            log.exception("run.finish_failed", run_id=h.run_id)
            await self._finish_bare(h, status, error, thread_status)
        except asyncio.CancelledError:  # a shutdown that would not wait: leave at least the status and a free thread
            await self._finish_bare(h, status, error, thread_status)
            raise

    async def _finish_bare(self, h: RunHandle, status: str, error: str | None, thread_status: str) -> None:
        """The least a finished run must leave in the database when saving everything failed (a recording or a usage
        figure the column cannot store): its status and a free thread. Without it the thread would stay 'running' and
        refuse every later message. Its tokens and cost are kept too (budgets and reports count them), unless they
        are what could not be stored."""
        usage = {
            "tokens_in": h.usage["input_tokens"], "tokens_out": h.usage["output_tokens"],
            "cost_usd": h.usage["cost_usd"], "cache_hits": h.usage["cache_hits"], "fallbacks": h.usage["fallbacks"],
        }  # fmt: skip
        for extra in (usage, {}):
            try:
                async with self.db.sessionmaker() as s:
                    await s.execute(
                        update(Run)
                        .where(Run.id == h.run_id, Run.status == "running")
                        .values(status=status, error=error, ended_at=datetime.now(UTC), handover=h.drained, **extra)
                    )
                    await s.execute(update(Thread).where(Thread.id == h.thread_id).values(status=thread_status))
                    await s.commit()
                return
            except Exception:
                log.exception("run.finish_bare_failed", run_id=h.run_id, with_usage=bool(extra))

    def _priced(self, h: RunHandle, raw: dict[str, Any]) -> dict[str, Any]:
        """Add the cost to a usage event and to the run's totals."""
        v = dict(raw["value"])
        if v.get("cached"):  # the model gateway answered from its cache (S26)
            h.usage["cache_hits"] += 1
        if v.get("failed"):  # ... or a backup model answered
            h.usage["fallbacks"] += 1
        has_tokens = v["input_tokens"] or v["output_tokens"]
        v["cost_usd"] = usage_price(v.get("model"), v, h.models) if has_tokens else 0.0
        if has_tokens and isinstance(model := v.get("model"), str) and model:  # a call the model answered
            counted = h.model_calls.setdefault(model, [0, 0, 0])
            counted[0] += 1
            took = v.get("latency_ms")
            if isinstance(took, int) and not isinstance(took, bool) and 0 <= took < 86_400_000:
                counted[1] += 1
                counted[2] += took
        h.usage["input_tokens"] += v["input_tokens"]
        h.usage["output_tokens"] += v["output_tokens"]
        if v["cost_usd"] is None:
            h.usage["priced"] = False  # at least one model has no catalog price: the cost is a lower bound
        else:
            h.usage["cost_usd"] += v["cost_usd"]
            if self.caps is not None and v["cost_usd"]:
                self.caps.note(h.project_id, h.run_id, float(h.usage["cost_usd"]), h.began)
        return {**raw, "value": v}

    async def _spent(self, h: RunHandle, budget: Budget) -> Spent:
        """What the run's thread, and its workflow today and this month, spent before it."""
        async with self.db.sessionmaker() as s:
            q = select(
                func.coalesce(func.sum(Run.tokens_in + Run.tokens_out), 0), func.coalesce(func.sum(Run.cost_usd), 0)
            ).where(Run.thread_id == h.thread_id, Run.id != h.run_id)
            tokens, cost = (await s.execute(q)).one()
            out = Spent(thread_tokens=int(tokens), thread_cost=float(cost))
            if budget.daily_max_cost_usd or budget.monthly_max_cost_usd:
                out.day_cost, out.month_cost = await workflow_spend(s, h.workflow_id, exclude_run=h.run_id)
        return out

    async def _spend_caps(self, h: RunHandle, saved: bool) -> None:
        """Stop the run when its organisation or project reached a spending cap (services/spend_caps.py), and raise
        the cap's alerts it crossed. The run's spending is saved on its row first (unless `saved`), so the other
        runs, here and on other servers, count it. If the database does not answer, the run carries on."""
        if self.caps is None:
            return
        try:
            if await self.caps.config(h.project_id) is None:
                return
            if not saved:
                async with self.db.sessionmaker() as s:
                    running = (Run.id == h.run_id, Run.status == "running")
                    await s.execute(update(Run).where(*running).values(cost_usd=h.usage["cost_usd"]))
                    await s.commit()
            alerts, over = await self.caps.check(h.project_id, h.run_id, float(h.usage["cost_usd"]))
        except Exception:
            log.warning("run.spend_cap_check_failed", run_id=h.run_id, exc_info=True)
            return
        for value in alerts:
            await self._emit(h, {"type": "CUSTOM", "name": "ac.cost_alert", "value": value})
        if over is not None:
            raise SpendCapStop(over)

    async def _concurrent_spend(self, h: RunHandle, before: Spent) -> Spent:
        """Save what the run has spent so far on its row, and read what the workflow's other runs have spent, on any
        API instance. Every run does the same after each model call, so runs going at once, here or on other replicas,
        stop a day or month budget within a model call of each other's spending (G-8), or within `SPEND_READ_S`: the
        workflow's spending is read once for all its runs on this server in that time, not after every model call of
        every run. If the database does not answer, the run carries on with what it knew."""
        try:
            async with self.db.sessionmaker() as s:
                await s.execute(
                    update(Run).where(Run.id == h.run_id, Run.status == "running").values(cost_usd=h.usage["cost_usd"])
                )
                await s.commit()
                day, month, running = await self._workflow_spend(s, h.workflow_id)
        except Exception:
            log.warning("run.spend_sync_failed", run_id=h.run_id, exc_info=True)
            return before
        own_day, own_month = running.get(h.run_id, (0.0, 0.0))  # this run's own, as it was read
        return replace(before, day_cost=day - own_day, month_cost=month - own_month)

    async def _workflow_spend(self, s: Any, workflow_id: str) -> tuple[float, float, dict[str, tuple[float, float]]]:
        """The workflow's spending today and this month, and its running runs' share of it, read at most every
        `SPEND_READ_S` on this server."""
        now = time.monotonic()
        hit = self._spend_reads.get(workflow_id)
        if hit is not None and hit[0] > now:
            return hit[1], hit[2], hit[3]
        day, month = await workflow_spend(s, workflow_id)
        running = await running_spend(s, workflow_id)
        if len(self._spend_reads) > 1000:  # a long-running server with many workflows
            self._spend_reads = {k: v for k, v in self._spend_reads.items() if v[0] > now}
        self._spend_reads[workflow_id] = (now + SPEND_READ_S, day, month, running)
        return day, month, running

    async def _cost_alerts(self, h: RunHandle, budget: Budget | None, before: Spent) -> None:
        """Raise the cost alerts (S26) this run's spending crosses: once per workflow, period and share, however many
        runs and servers cross it together."""
        if budget is None:
            return
        for period, limit, spent in period_limits(budget, before, h.usage["cost_usd"]):
            for share in budget.alerts():
                if spent < limit * share or (period, share) in h.alerted:
                    continue
                h.alerted.add((period, share))
                label = periods()[period][0]
                what = "reached its" if share >= 1 else f"used {share:.0%} of its"
                message = f"{h.workflow_name or h.workflow_id} {what} {period} budget: {spent:.4g} of {limit:g} USD"
                alert = CostAlert(
                    id=new_id("cal"), workflow_id=h.workflow_id, run_id=h.run_id, period=period, period_start=label,
                    share=share, spent_usd=spent, limit_usd=limit, message=message,
                )  # fmt: skip
                try:
                    async with self.db.sessionmaker() as s:
                        s.add(alert)
                        await s.commit()
                except IntegrityError:
                    continue  # another run raised it first
                except Exception:
                    log.exception("cost_alert.save_failed", run_id=h.run_id)
                    continue
                log.warning("cost_alert", workflow_id=h.workflow_id, period=period, share=share, spent_usd=spent)
                for hook in self.alert_hooks:
                    try:
                        hook(alert)
                    except Exception:
                        log.exception("cost_alert.hook_failed", run_id=h.run_id)
                value = {"period": period, "period_start": label, "share": share, "spent_usd": round(spent, 6),
                         "limit_usd": limit, "message": message}  # fmt: skip
                await self._emit(h, {"type": "CUSTOM", "name": "ac.cost_alert", "value": value})

    @staticmethod
    def _trim(h: RunHandle) -> None:
        """A run going on for hours keeps every event for late subscribers: past RUNNING_BYTES the oldest are
        shrunk in place, token deltas emptied and long text in other events (step outputs, tool answers) cut to
        TRIM_TEXT characters. Their numbers stay, so `after=` still works; the full text is in the run's final
        events and its checkpoint (R-8). Each event is looked at once: `trimmed_to` remembers where this stopped,
        so a long run does not rescan its whole list on every new event (RT-14)."""
        end = len(h.events) - KEEP_RECENT  # the newest stay whole, whatever the size
        i = h.trimmed_to
        while i < end and h.size > RUNNING_BYTES * 3 // 4:
            ev = h.events[i]
            i += 1
            if ev.get("type") in ("RUN_STARTED", "RUN_FINISHED", "RUN_ERROR") or ev.get("trimmed"):
                continue
            if ev.get("type") == "TEXT_MESSAGE_CONTENT":
                small = {**ev, "delta": "", "trimmed": True} if ev.get("delta") else ev
            else:
                shrunk = _shrunk(ev)
                small = {**shrunk, "trimmed": True} if shrunk != ev else ev
            if small is not ev:
                h.size -= _json_len(ev) - _json_len(small)
                h.events[i - 1] = small
        h.trimmed_to = i

    def _evict(self) -> None:
        """Forget the oldest finished runs beyond `keep_finished` and `keep_bytes` of events (running ones stay)."""
        finished = [rid for rid, h in self.handles.items() if h.done.is_set()]
        for rid in finished[: max(0, len(finished) - self._keep)]:  # running runs do not count (R-8)
            self.handles.pop(rid, None)
        total = sum(h.size for h in self.handles.values() if h.done.is_set())
        for rid in [rid for rid, h in self.handles.items() if h.done.is_set()]:
            if total <= self._keep_bytes:
                break
            total -= self.handles.pop(rid).size

    # ------------------------------------------------------------ consumers ----
    async def subscribe(self, run_id: str, after: int = 0) -> AsyncIterator[dict[str, Any]]:
        """A run's events from after `after`, until it ends: from its handle here, else from the shared stream (another
        server runs it, OPS-2b). Callers outside a request check first that the caller may see the run."""
        h = self.handles.get(run_id) or self.remote.get(run_id)
        if h is None and self.stream is not None:
            async with self.db.sessionmaker() as s:
                there = await self.stream.has(s, run_id, running=self.share_events)
                await s.commit()
            if there:
                async for event in self.stream.tail(run_id, after):
                    yield event
                return
        if h is None:
            raise NotFound(f"run '{run_id}' is not active on this server (finished runs are kept briefly)")
        i = after
        while True:
            while i < len(h.events):
                yield h.events[i]
                i += 1
            if h.done.is_set():
                return
            async with h.changed:
                if i >= len(h.events) and not h.done.is_set():
                    await h.changed.wait()

    async def wait(self, run_id: str) -> RunHandle:
        h = self.handles.get(run_id) or self.remote[run_id]
        await h.done.wait()
        return h

    @staticmethod
    def _stoppable(h: RunHandle) -> bool:
        """Still doing its work: a run that is saving its outcome finishes that first (a second cancel, a drain or a
        superseded heartbeat used to cut the save short and leave its thread `running`)."""
        return h.task is not None and not h.done.is_set() and not h.finishing

    async def cancel(self, run_id: str, reason: str | None = None) -> bool:
        if (far := self.remote.get(run_id)) is not None and run_id not in self.handles:  # its worker stops it
            if far.done.is_set():
                return False
            async with self.db.sessionmaker() as s:
                stopped = await dispatch.stop(s, [far.follow or run_id], reason or CANCELLED_BY_USER)
                await s.commit()
            return bool(stopped)
        h = self.handles.get(run_id)
        if h is None or not self._stoppable(h):
            return False
        h.stop_reason = reason or h.stop_reason
        self._stop_task(h)
        return True

    @staticmethod
    def _stop_task(h: RunHandle) -> None:
        if h.started:
            h.task.cancel()  # type: ignore[union-attr]
        else:
            h.stop_requested = True

    async def drain(self, grace_s: float) -> list[str]:
        """Stop taking runs, give running ones `grace_s` to finish, then stop the rest at their last checkpoint
        and mark them for hand-over (`Run.handover`); returns the ids of the runs handed over (FR-X-10)."""
        self.draining = True
        if self.admission is not None:
            self.admission.close()  # a waiting run would be cut off at the end of the grace period: none starts
        running = [h for h in self.handles.values() if h.task and not h.done.is_set()]
        # a waiting run has not begun: it is handed over at once, its input kept on its row
        cut = [h for h in running if h.waiting and self._stoppable(h)]
        for h in cut:
            self._hand_over(h)
        if running and grace_s > 0:
            waiters = [asyncio.ensure_future(h.done.wait()) for h in running]
            _, pending = await asyncio.wait(waiters, timeout=grace_s)
            for w in pending:  # runs that did not finish in time: their waiters would otherwise outlive the loop
                w.cancel()
        left = [h for h in running if h not in cut and self._stoppable(h)]
        for h in left:
            self._hand_over(h)
        left = cut + left
        await asyncio.gather(*(h.task for h in left if h.task), return_exceptions=True)
        if left:
            log.info("runner.drained", runs=[h.run_id for h in left])
        return [h.run_id for h in left]

    def _hand_over(self, h: RunHandle) -> None:
        """Stop a run for the drain: another instance continues it, unless it is a test run (nobody waits for it)."""
        if h.origin == "test":
            h.stop_reason = TEST_NOT_CONTINUED
        else:
            h.drained = True
        self._stop_task(h)

    def active(self) -> list[str]:
        return [h.run_id for h in self.handles.values() if h.task and not h.done.is_set()]

    async def _time_limit(self, h: RunHandle, budget: Budget | None) -> float | None:
        """The longest the run may take from now: its budget's time limit, else the backstop (None: no limit)."""
        if budget is not None and budget.max_seconds:
            return float(budget.max_seconds)
        if self.max_run_seconds_of is None:
            return None
        seconds = await self.max_run_seconds_of(h.project_id)
        return float(seconds) if seconds and seconds > 0 else None

    def _running(self) -> list[RunHandle]:
        """Runs of this process that have their slot and have not ended (not those waiting in the queue)."""
        return [h for h in self.handles.values() if h.task and h.admitted_at and not h.waiting and not h.done.is_set()]

    def oldest_run_s(self) -> float:
        """How long the oldest running run of this process has been running, from its slot (0: none runs)."""
        now = time.perf_counter()
        return max((now - (h.admitted_at or now) for h in self._running()), default=0.0)

    def overdue_runs(self) -> int:
        """Runs still going well past their time limit: stopping them should have taken at most the close timeout,
        so these are stuck in the save or in a framework that ignores cancellation (alert AgentCanvasRunStuck)."""
        now, grace = time.perf_counter(), self.close_timeout_s + OVERDUE_GRACE_S
        return sum(
            1 for h in self._running() if h.time_limit_s and now - (h.admitted_at or now) > h.time_limit_s + grace
        )

    async def heartbeat(self) -> list[str]:
        """Mark this instance's running runs as alive (the orphan sweep skips them). A run that is no longer
        `running` was swept while this instance stalled and another instance continues it: it stops here.
        Returns the ids of the runs stopped."""
        ids = self.active()
        if not ids:
            return []
        async with self.db.sessionmaker() as s:
            await s.execute(
                update(Run).where(Run.id.in_(ids), Run.status == "running").values(heartbeat_at=datetime.now(UTC))
            )
            rows = (
                await s.execute(select(Run.id, Run.status, Run.stop_requested, Run.stop_reason).where(Run.id.in_(ids)))
            ).all()
            await s.commit()
        gone = [run_id for run_id, status, _, _ in rows if status != "running"]
        asked = [(run_id, reason) for run_id, status, stop, reason in rows if stop and status == "running"]
        # its row was deleted (its conversation, on another instance or by retention): nothing to save it to
        deleted = sorted(set(ids) - {run_id for run_id, *_ in rows})
        for run_id, reason in asked:  # Stop or the kill switch (F-5), pressed on another instance
            await self.cancel(run_id, reason or STOPPED_BY_ADMIN)
        for run_id in deleted:
            await self.cancel(run_id, CONVERSATION_DELETED)
        for run_id in gone:
            h = self.handles.get(run_id)
            if h is not None and self._stoppable(h):
                log.warning("run.superseded", run_id=run_id)
                h.superseded = True
                self._stop_task(h)
        return gone + [run_id for run_id in deleted if run_id in self.handles]

    async def shutdown(self) -> None:
        if self._follower is not None:
            self._follower.cancel()
            await asyncio.gather(self._follower, return_exceptions=True)
            self._follower = None
        mirrors = list(self._mirrors.values())
        for task in mirrors:
            task.cancel()
        await asyncio.gather(*mirrors, return_exceptions=True)
        for h in list(self.handles.values()):
            if self._stoppable(h):
                self._stop_task(h)
        await asyncio.gather(*(h.task for h in self.handles.values() if h.task), return_exceptions=True)

    # -------------------------------------------------------------- queries ----
    async def pending_interrupts(self, thread_id: str) -> list[InterruptTask]:
        async with self.db.sessionmaker() as s:
            q = select(InterruptTask).where(InterruptTask.thread_id == thread_id, InterruptTask.status == "pending")
            return list((await s.scalars(q)).all())

    async def withdraw_moved_past(self, wf: Workflow, thread_id: str) -> list[str]:
        """After the conversation's saved state was changed outside a run (a state edit): withdraw the Inbox items
        it no longer asks, and release the conversation when nothing is left to wait for. Returns the ids withdrawn
        (none for a framework whose state does not hold its pauses)."""
        adapter = self.adapter_for(wf)
        if not supports(adapter, "thread_state"):
            return []
        read_at = datetime.now(UTC)
        async with self.db.sessionmaker() as s:
            mine = await own.of_workflow(s, wf)
        with own.using(mine):
            state = await cast(ThreadStateAbility, adapter).get_state(wf, thread_id, self.resources(thread_id, wf))
        async with self.db.sessionmaker() as s:
            held = [i.id for i in state.interrupts]
            gone = await withdraw(s, thread_id, held, datetime.now(UTC), asked_before=read_at)
            if gone and not await still_waits(s, thread_id):
                waiting = (Thread.id == thread_id, Thread.status == "interrupted")
                await s.execute(update(Thread).where(*waiting).values(status="idle"))
            await s.commit()
        return gone


def _let_go(code: Lease | None) -> None:
    if code is not None:
        code.release()


def _pending(h: RunHandle, spec: RunSpec) -> dict[str, Any]:
    """What a waiting run was started with: no checkpoint holds it before the run takes a slot, so a hand-over
    starts the run again with it (services/redeploy.py)."""
    return _pending_of(
        spec.input, spec.resume, h.decided, mode=spec.mode, breakpoints_before=spec.breakpoints_before,
        breakpoints_after=spec.breakpoints_after, durability=spec.durability, checkpoint_id=spec.checkpoint_id,
        pins=spec.pins, mocks=spec.mocks, dry_run=spec.dry_run, user_id=spec.user_id,
        service_connection=spec.service_connection, fresh=h.fresh,
    )  # fmt: skip


def _pending_of(
    input: dict[str, Any] | None, resume: ResumeSpec | None, decided: list[str], **start: Any
) -> dict[str, Any]:
    """A run's start arguments as its row keeps them (`Run.pending`), plain JSON: `_pending`, and a dispatched run's."""
    answer = (
        {"value": resume.value, "interrupt_id": resume.interrupt_id, "wake": resume.wake, "by_id": resume.by_id}
        if resume
        else None
    )
    return _plain({"input": input, "resume": answer, "decided": decided, **start})


def _thread_taken(exc: IntegrityError) -> bool:
    """The insert of a new thread lost to one with the same id: SQLite names the column, Postgres the key."""
    text = str(exc.orig)
    return "thread.id" in text or "thread_pkey" in text


def _title(input: dict[str, Any] | None) -> str | None:
    if not input:
        return None
    first = next((v for v in input.values() if isinstance(v, str) and v), None)
    return first[:80] if first else None


def _as_object(payload: Any) -> dict[str, Any]:
    return payload if isinstance(payload, dict) else {"value": payload}


def _waiting(intr: dict[str, Any]) -> dict[str, Any]:
    """A Wait step's Inbox columns (services/timers.py): when it is due and the event that wakes it sooner. It is
    nobody's to decide or be told about."""
    if intr.get("kind") != "timer":
        return {"due_at": None, "wait_event": None, "wait_key": None, "claimed_until": None}
    payload = _as_object(intr.get("payload"))
    try:
        due = datetime.fromisoformat(str(payload.get("due_at")))
    except ValueError:  # the step always names one; a payload without it is due now rather than never
        due = datetime.now(UTC)
    key = payload.get("key")
    return {
        "due_at": due if due.tzinfo else due.replace(tzinfo=UTC), "wait_event": payload.get("event") or None,
        "wait_key": None if key in (None, "") else str(key), "claimed_until": None, "approvers": None,
        "escalate_at": None, "noticed": "timer",
    }  # fmt: skip


_OURS = re.compile(r"^(?:ActionError|ExpressionError): ")


def in_words(message: Any) -> Any:
    """A run's error without the name of our own exception in front: those are written for the person who reads it.
    Other names stay (a KeyError says little without it)."""
    return _OURS.sub("", message) if isinstance(message, str) else message


def _is_drift(value: Any) -> bool:
    return isinstance(value, dict) and value.get("kind") == "mcp_tool_drift"
