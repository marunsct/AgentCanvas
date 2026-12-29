"""Runs, threads and the Inbox (tickets M1-T6, M4-T4…T8, M4-T10 — backend).

Run endpoints stream canonical events as Server-Sent Events (ADR 0007). Streams are views of a
background run: disconnecting does not stop it, `GET /v1/runs/{id}/events?after=<seq>` re-attaches on the replica
running it (on another one, `GET /v1/threads/{id}` reads the conversation).
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from agentcanvas import i18n
from agentcanvas.adapters.spi import ThreadStateAbility, require, supports
from agentcanvas.api import paging
from agentcanvas.api.audit import note, payload_hash, record_one
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import (
    CurrentUser,
    current_user,
    get_read_session,
    get_session,
    get_settings_dep,
    project_access,
)
from agentcanvas.connectors import own
from agentcanvas.db.models import (
    BatchItem,
    BatchRun,
    Deployment,
    InterruptTask,
    Project,
    Run,
    RunCallback,
    Thread,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.db.repositories import LIGHT_RUN, delete_thread_rows
from agentcanvas.db.retry import retrying
from agentcanvas.errors import (
    Conflict,
    DomainError,
    Forbidden,
    InvalidInput,
    NotFound,
    UpstreamError,
    WorkflowHasErrors,
)
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.observability import counted_stream
from agentcanvas.runtime.admission import Priority
from agentcanvas.runtime.runner import CANCELLED_BY_USER, RunHandle, Runner
from agentcanvas.runtime.tracing import web_url
from agentcanvas.runtime.trajectory import compact
from agentcanvas.runtime.types import ResumeSpec, ThreadState, is_tool_recording
from agentcanvas.services import approval_links, approvers, dispatch, legal_holds, org_settings, run_archive, timers
from agentcanvas.services.environments import require_environment
from agentcanvas.services.explain import explain
from agentcanvas.services.files import forget_deleted_blobs
from agentcanvas.services.redeploy import thread_version
from agentcanvas.services.releases import ReleaseService
from agentcanvas.services.run_search import RunSearchResult, RunSearchService
from agentcanvas.services.secrets import hide_secrets, to_hide
from agentcanvas.services.trajectory import ThreadTrajectory, build_run
from agentcanvas.services.workflows import WorkflowService
from agentcanvas.settings import Settings
from agentcanvas.validation.policies import CODES as POLICY_CODES

log = get_logger(__name__)
router = APIRouter(tags=["runs"])


def _travel(r: Runner, wf: Workflow) -> ThreadStateAbility:
    """The workflow's adapter, for history, replay and forks (S20: refused when its framework has no time travel)."""
    return require(r.adapter_for(wf), "time_travel", ThreadStateAbility)


SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def runner(request: Request) -> Runner:
    return request.app.state.runner


# ------------------------------------------------------------------ models ----
class Breakpoints(BaseModel):
    before: list[str] = Field(default_factory=list)  # canvas node ids
    after: list[str] = Field(default_factory=list)


class DebugOptions(BaseModel):
    """Debug-run aids (M4-T9); never part of the workflow or its exported code."""

    pins: dict[str, dict[str, Any]] | None = None  # canvas node id -> output to replay instead of running it
    mocks: dict[str, list[Any]] | None = None  # model resource name -> replies (text or {"tool_calls": [...]})
    dry_run: bool = False  # risky tools only record what they would do (FR-X-02)
    # where to pause; also on continue, resume and fork, so the run stops at the next one too
    breakpoints: Breakpoints | None = None


class RunRequest(DebugOptions):
    input: dict[str, Any] = Field(default_factory=dict)
    thread_id: str | None = None
    mode: Literal["normal", "debug"] = "normal"
    context: dict[str, Any] = Field(default_factory=dict)
    durability: Literal["exit", "async", "sync"] | None = None
    stream: bool = True  # false: return 202 {run_id} and let the client attach later
    priority: Priority | None = Field(
        None,
        description="its place in the organisation's run queue, when a concurrent-run limit holds it back "
        "(default: normal)",
    )
    environment: str | None = Field(
        None, pattern=r"^[a-z][a-z0-9-]{0,30}$",
        description="run the draft with this environment's secrets, variables and connections (people who may "
        "publish, in an environment that takes the draft without approval); left out: every environment's values",
    )  # fmt: skip


async def _run_as(session: AsyncSession, user: CurrentUser, environment: str | None) -> str | None:
    """The environment a draft run may use the values of (DEV-2). Its values reach the run, so only someone who could
    publish the draft there unapproved may: an environment whose rule asks for approvals, or takes versions only by
    promotion, keeps its values for its deployments."""
    environment = await require_environment(session, user.org_id, environment)
    if environment is None:
        return None
    may_change(user, environment)  # a token confined to other environments could not publish the draft here either
    if "deployment.publish" not in (user.permissions or frozenset()):
        raise Forbidden(f"running as {environment} needs the permission to publish ('deployment.publish')")
    rule = await ReleaseService(session).rule(user.org_id, environment)
    if rule.needs_approval or not rule.takes_draft:
        raise Forbidden(
            f"{environment} releases only with approval or by promotion, so its values are for its deployments: "
            "run the draft without an environment, or in one that takes the draft"
        )
    return environment


class ResumeRequest(DebugOptions):
    value: Any = None
    interrupt_id: str | None = Field(
        None,
        max_length=200,
        description="the pause this answers (an id from the run's interrupts); may be left out only while one waits",
    )
    stream: bool = True


class StateEdit(BaseModel):
    values: dict[str, Any]
    as_node: str | None = None  # canvas node id (or node name) the edit is attributed to
    checkpoint_id: str | None = None


class ForkRequest(DebugOptions):
    checkpoint_id: str
    values: dict[str, Any] | None = None  # optional edit applied before continuing ("edit & branch")
    as_node: str | None = None
    mode: Literal["branch", "copy"] = "branch"  # copy = continue in a new thread, original untouched
    stream: bool = True


class RunCallbackOut(BaseModel):
    url: str
    status: str = Field(description="pending, delivered or failed (given up after its last attempt)")
    attempts: int
    last_status: int | None = Field(None, description="the HTTP status the receiver answered last")
    last_error: str | None = None
    next_at: datetime | None = Field(None, description="when it is tried next (pending only)")
    delivered_at: datetime | None = None


class RunOut(BaseModel):
    id: str
    thread_id: str
    status: str
    mode: str
    ir_hash: str
    error: str | None
    started_at: datetime
    ended_at: datetime | None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    traced: bool = False  # GET /v1/runs/{id}/trace opens it in LangSmith
    queued: bool = Field(False, description="still waiting for a slot in the organisation's run queue (status running)")
    callback: RunCallbackOut | None = Field(
        default=None, description="the completion callback a deployment run asked for"
    )


def _run_out(run: Run) -> RunOut:
    return RunOut(
        id=run.id,
        thread_id=run.thread_id,
        status=run.status,
        mode=run.mode,
        ir_hash=run.ir_hash,
        error=run.error,
        started_at=run.started_at,
        ended_at=run.ended_at,
        tokens_in=run.tokens_in or 0,
        tokens_out=run.tokens_out or 0,
        cost_usd=float(run.cost_usd or 0),
        traced=bool(run.trace_url),
        queued=bool(run.queued) and run.status == "running",
    )


class ThreadOut(BaseModel):
    id: str
    workflow_id: str
    title: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    # the Runs page's summary (filled by GET /threads)
    workflow_name: str | None = None
    deployment_id: str | None = Field(None, description="set when the conversation came through a deployment's API")
    runs: int = 0
    tokens: int = 0
    cost_usd: float = 0.0
    last_started_at: datetime | None = None
    last_ended_at: datetime | None = None
    last_error: str | None = None
    last_run_id: str | None = None
    last_status: str | None = Field(
        None, description="how its last run ended: a conversation whose run was stopped is idle, and this is cancelled"
    )
    source: str = Field(
        "editor",
        description="where the conversation came from, by its first run: editor, api, trigger, event, test, share, "
        "ag-ui, mcp, a2a, app, slack, teams or shadow (a staged rollout's dry run of its candidate) (the Runs page's "
        "From column)",
    )


# what the Runs page may say a conversation came from through its first run's `channel` label (a caller of the
# deployment API sets labels too: anything else is shown as the API)
CHANNELS = ("share", "ag-ui", "slack", "teams", "app", "form", "email")


def run_source(origin: str | None, labels: dict[str, Any] | None, deployment_id: str | None) -> str:
    """Where a conversation came from, by its first run: its origin (a trigger, an event handler, a test), the
    channel a deployment's run came through, or the deployment's API, else the editor."""
    if origin in ("trigger", "event", "test", "app", "shadow"):
        return origin
    labels = labels or {}
    if (channel := labels.get("channel")) in CHANNELS:
        return str(channel)
    if labels.get("mcp_task"):
        return "mcp"
    if labels.get("a2a_task"):
        return "a2a"
    return "api" if deployment_id else "editor"


class ThreadPage(BaseModel):
    items: list[ThreadOut]
    next_cursor: str | None


class InterruptOut(BaseModel):
    id: str
    workflow_id: str | None = None
    workflow_name: str | None = None
    project_id: str | None = Field(None, description="the workflow's project: the Inbox spans the organisation")
    project_name: str | None = None
    thread_id: str
    run_id: str
    canvas_node_id: str
    node_label: str | None = Field(None, description="the waiting block's label (or name) in the workflow's draft")
    kind: str
    payload: dict[str, Any]
    status: str
    decision: dict[str, Any] | None
    created_at: datetime
    decided_at: datetime | None
    deciders: str | None = Field(
        None, description="who may decide it, when its step names them (roles, groups, people); none: any reviewer"
    )
    may_decide: bool = Field(True, description="whether you may decide it (who it names, approving your own runs)")
    why_not: str | None = Field(None, description="why you may not decide it")
    preview: bool = Field(
        False, description="a test or a dry run waits: deciding it continues the test, and nothing is sent"
    )
    batch_id: str | None = Field(None, description="the bulk run it belongs to, when it is a row of one")
    batch_name: str | None = Field(None, description="the bulk run's file")
    batch_row: int | None = Field(None, description="its row in the file (1 is the first after the header)")


class Decision(BaseModel):
    value: Any


# ----------------------------------------------------------------- helpers ----
def _sse(events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[str]:
    async def gen() -> AsyncIterator[str]:
        async for ev in events:
            yield f"id: {ev.get('seq', '')}\ndata: {json.dumps(ev, default=str)}\n\n"

    return counted_stream(gen())


def _respond(r: Runner, h: RunHandle, stream: bool) -> Response:
    headers = {"x-run-id": h.run_id, "x-thread-id": h.thread_id}
    if not stream:
        return Response(
            json.dumps({"run_id": h.run_id, "thread_id": h.thread_id}),
            status_code=202,
            media_type="application/json",
            headers=headers,
        )
    return StreamingResponse(
        _sse(r.subscribe(h.run_id)), media_type="text/event-stream", headers={**SSE_HEADERS, **headers}
    )


async def _thread_target(
    session: AsyncSession, settings: Settings, t: Thread, runnable: bool = True
) -> tuple[Workflow, dict[str, Any]]:
    """What a thread runs: its deployment's pinned version (M6-T4), or the draft; plus `Runner.start` kwargs."""
    svc = _svc(session, settings)
    if t.deployment_id:
        dep = await session.get(Deployment, t.deployment_id)
        ver = await session.get(WorkflowVersion, dep.version_id) if dep else None
        if ver is None:
            raise NotFound(f"the deployment of thread '{t.id}' no longer exists")
        ver = await thread_version(session, t.id, ver)  # FR-X-10: the new version only if it can resume it
        await svc.get(t.workflow_id)  # registers the workflow's project (workspace code)
        return Workflow.model_validate(ver.ir), {"deployment_id": dep.id, "version_id": ver.id}  # type: ignore[union-attr]
    if runnable:
        return await _runnable_workflow(svc, t.workflow_id), {}
    return (await svc.get(t.workflow_id)).workflow, {}


def _code(r: Runner, wf: Workflow, target: dict[str, Any]) -> AbstractAsyncContextManager[None]:
    """Reading or changing a conversation's saved state builds its graph: with the workspace files of the version it
    runs, inside this block."""
    return r.with_code(wf, target.get("version_id"))


async def handover_target(
    session: AsyncSession, settings: Settings, thread_id: str, version_id: str | None
) -> tuple[Workflow, dict[str, Any]]:
    """What a run handed over by a draining server continues on (FR-X-10): the version it was running, or the
    draft for a conversation in the editor."""
    t = await _thread(session, thread_id)
    ver = await session.get(WorkflowVersion, version_id) if t.deployment_id and version_id else None
    if ver is None:
        return await _thread_target(session, settings, t)
    await _svc(session, settings).get(t.workflow_id)  # registers the workflow's project (workspace code)
    return Workflow.model_validate(ver.ir), {"deployment_id": t.deployment_id, "version_id": ver.id}


async def _runnable_workflow(svc: WorkflowService, wf_id: str) -> Workflow:
    view = await svc.get(wf_id)
    # organisation policies are enforced at publish; they do not stop builders trying a draft
    errors = [d.model_dump() for d in view.diagnostics if d.severity == "error" and d.code not in POLICY_CODES]
    if errors:
        raise WorkflowHasErrors(f"workflow has {len(errors)} error(s); fix them before running", errors=errors)
    if not view.workflow.nodes:
        # a new workflow is not "wrong" (no red on an empty canvas), but there is nothing to run
        raise InvalidInput("this workflow has no steps yet: add one from the palette and connect it from START to END")
    return view.workflow


def _debugging(opts: DebugOptions) -> bool:
    bp = opts.breakpoints
    return bool(opts.pins or opts.mocks or opts.dry_run or (bp and (bp.before or bp.after)))


def _debug(wf: Workflow, opts: DebugOptions, mode: str) -> dict[str, Any]:
    """Validated pins, mocks and breakpoints as Runner.start keyword arguments."""
    if opts.breakpoints and mode != "debug":
        raise InvalidInput("breakpoints require mode 'debug'")
    if not _debugging(opts):
        return {}
    if mode != "debug":
        raise InvalidInput("pinned outputs, mock models and dry runs require mode 'debug'")
    for node_id in opts.pins or {}:
        n = wf.node(node_id)
        if n is None or n.type in ("core.router", "core.map"):
            raise InvalidInput(f"'{node_id}' cannot be pinned (unknown node, router or map)")
    models = {r.name for r in wf.resources if r.type == "model.chat"}
    tools = {r.name for r in wf.resources if r.type in ("tool.python", "tool.http", "mcp.server", "connector.app")}
    for name, replies in (opts.mocks or {}).items():
        if name in tools and replies and all(is_tool_recording(r) for r in replies):
            continue  # recorded tool outputs (FR-X-13 replay)
        if name not in models:
            raise InvalidInput(f"'{name}' is not a chat model resource of this workflow")
    bp = opts.breakpoints or Breakpoints()
    return {"pins": opts.pins or {}, "mocks": opts.mocks or {}, "dry_run": opts.dry_run,
            "breakpoints_before": bp.before, "breakpoints_after": bp.after}  # fmt: skip


def _context(wf: Workflow, given: dict[str, Any], user: CurrentUser) -> dict[str, Any]:
    ctx: dict[str, Any] = {}
    for f in wf.context.fields:
        if f.source == "user":
            ctx[f.name] = user.id  # never from client input or model output (doc 08 rule 2)
        elif f.source == "tenant":
            ctx[f.name] = user.org_id
        elif f.name in given:
            ctx[f.name] = given[f.name]
        elif f.required:
            raise InvalidInput(f"context field '{f.name}' is required")
    return ctx


async def _thread(session: AsyncSession, thread_id: str) -> Thread:
    t = await session.get(Thread, thread_id)
    if t is None:
        raise NotFound(f"thread '{thread_id}' not found")
    return t


def _svc(session: AsyncSession, settings: Settings) -> WorkflowService:
    return WorkflowService(session, settings)


# -------------------------------------------------------------------- runs ----
@router.post("/workflows/{wf_id}/runs/stream")
async def start_run(
    wf_id: str,
    body: RunRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
) -> Response:
    wf = await _runnable_workflow(_svc(session, settings), wf_id)
    debug = _debug(wf, body, body.mode)
    if body.thread_id:
        # thread ids are one namespace across organisations: an id in use anywhere else gets the same answer, so it
        # tells nothing about which workflow or organisation holds it
        t = await session.get(Thread, body.thread_id)
        if t is not None and t.workflow_id != wf_id:
            raise InvalidInput(
                f"thread id '{body.thread_id}' cannot be used here: continue a conversation of this workflow, or "
                "leave thread_id out (or choose another id) to start a new one"
            )
    h = await r.start(
        wf,
        thread_id=body.thread_id,
        input=body.input,
        mode=body.mode,
        context=_context(wf, body.context, user),
        durability=body.durability,
        user_id=user.id,
        # the organisation's service connection is its admins', not a project admin's (E-10)
        service_connection=user.org_role == "admin",
        priority=body.priority,
        environment=await _run_as(session, user, body.environment),
        **debug,
    )
    return _respond(r, h, body.stream)


@router.get("/runs/{run_id}", response_model=RunOut)
async def get_run(run_id: str, session: AsyncSession = Depends(get_session)) -> RunOut:
    run = await session.get(Run, run_id, options=LIGHT_RUN)
    if run is None:
        raise NotFound(f"run '{run_id}' not found")
    out = _run_out(run)
    if (cb := await session.get(RunCallback, run_id)) is not None:
        out.callback = RunCallbackOut(
            url=cb.url, status=cb.status, attempts=cb.attempts, last_status=cb.last_status, last_error=cb.last_error,
            next_at=cb.next_at if cb.status == "pending" else None, delivered_at=cb.delivered_at,
        )  # fmt: skip
    return out


@router.get("/runs/{run_id}/trace", status_code=307)
async def open_trace(
    run_id: str,
    format: Literal["redirect", "json"] = Query("redirect", description="json: return {url} instead of redirecting"),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Redirect to the run's LangSmith trace (M6-T6). The web app asks for `format=json`: a browser link
    cannot carry the sign-in token."""
    run = await session.get(Run, run_id)
    if run is None or not run.trace_url:
        raise NotFound(f"run '{run_id}' was not traced (set LANGSMITH_TRACING=true and LANGSMITH_API_KEY)")
    try:
        url = await asyncio.to_thread(web_url, run.trace_url)
    except Exception as exc:  # noqa: BLE001 - LangSmith unreachable or misconfigured
        raise UpstreamError(f"could not reach LangSmith: {exc}") from None
    if format == "json":
        return JSONResponse({"url": url})
    return Response(status_code=307, headers={"Location": url})


@router.get("/runs/{run_id}/events")
async def run_events(
    run_id: str,
    after: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
    r: Runner = Depends(runner),
) -> Response:
    """Follow a run's events, live, from after `after`. The server running a run keeps them; with the shared run
    event stream (AGENTCANVAS_RUN_EVENTS=shared, or a worker tier) every server streams every run, and a run that
    ended is followed for AGENTCANVAS_RUN_EVENTS_KEEP_S. Without it, on another server this answers 404 with the
    conversation to read instead (`GET /v1/threads/{id}`)."""
    local = run_id in r.handles or run_id in r.remote
    # from the shared stream: read with the request's session, which sees the caller's organisation's runs only
    if not local and r.stream is not None and await r.stream.has(session, run_id, r.share_events):
        return StreamingResponse(_sse(r.subscribe(run_id, after)), media_type="text/event-stream", headers=SSE_HEADERS)
    if not local:  # a 404 now, not a 200 stream that fails once it started
        row = (await session.execute(select(Run.status, Run.thread_id).where(Run.id == run_id))).first()
        if row is not None and row.status == "running":
            raise NotFound(
                f"run '{run_id}' is running on another server; follow its conversation with "
                f"GET /v1/threads/{row.thread_id} (and /history) instead"
            )
        raise NotFound(f"run '{run_id}' is not active on this server (finished runs are kept briefly)")
    return StreamingResponse(_sse(r.subscribe(run_id, after)), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/runs/{run_id}/cancel", status_code=202)
async def cancel_run(
    run_id: str, session: AsyncSession = Depends(get_session), r: Runner = Depends(runner)
) -> dict[str, Any]:
    """Stop a run. One running on this instance stops now. Requests are spread over the replicas, so the run may be
    running on another one: it is marked in the database and that instance stops it at its next heartbeat
    (`pending`, within `AGENTCANVAS_HANDOVER_INTERVAL_S`). A run paused at a Wait step is cancelled at once."""
    return await stop_run(session, r, run_id)


async def stop_run(session: AsyncSession, r: Runner, run_id: str) -> dict[str, Any]:
    """Stop a run wherever it runs (see `cancel_run`): {cancelled, pending}."""
    if run_id not in r.remote and await r.cancel(run_id):  # a run dispatched from here is stopped below, like any
        return {"cancelled": True, "pending": False}
    if (h := r.handles.get(run_id)) is not None and not h.done.is_set():  # here, saving its outcome: let it
        return {"cancelled": False, "pending": False}
    # dispatched to a worker that has not taken it yet (AGENTCANVAS_ROLE=api): it ends here, at once
    if await dispatch.end_unclaimed(session, [run_id], CANCELLED_BY_USER):
        await session.commit()
        return {"cancelled": True, "pending": False}
    asked = await session.execute(
        update(Run)
        .where(Run.id == run_id, Run.status == "running")
        .values(stop_requested=True, stop_reason=func.coalesce(Run.stop_reason, CANCELLED_BY_USER))
    )
    if asked.rowcount == 1:  # type: ignore[attr-defined]
        await dispatch.notify(session, "stop")  # a worker running it stops it at once, not at its next heartbeat
        await session.commit()
        return {"cancelled": True, "pending": True}
    # paused by a redeploy and waiting to be continued on another instance: cancelled here, so none continues it
    ended = await session.execute(
        update(Run)
        .where(Run.id == run_id, Run.handover.is_(True), Run.status != "running")
        .values(status="cancelled", error=CANCELLED_BY_USER, handover=False, stop_requested=True,
                stop_reason=CANCELLED_BY_USER, ended_at=datetime.now(UTC))
    )  # fmt: skip
    cancelled = ended.rowcount == 1  # type: ignore[attr-defined]
    if cancelled:
        thread_id = await session.scalar(select(Run.thread_id).where(Run.id == run_id))
        await session.execute(update(Thread).where(Thread.id == thread_id).values(status="idle"))
    else:  # paused at a Wait step (F-10): its wait ends here, so no timer or event continues it
        waits = await timers.waiting_items(session, [run_id])
        cancelled = bool(await timers.end_waits(session, waits, CANCELLED_BY_USER))
    await session.commit()
    return {"cancelled": cancelled, "pending": False}


# ------------------------------------------------------------------ search ----
def run_search(request: Request) -> RunSearchService:
    return request.app.state.run_search


@router.get("/projects/{project_id}/runs/search", response_model=RunSearchResult)
async def search_runs(
    project_id: str,
    q: str = Query(..., min_length=1, max_length=500, description='what to find: "customers asking for a refund"'),
    workflow_id: str | None = None,
    mode: Literal["hybrid", "semantic", "keyword"] = "hybrid",
    limit: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
    svc: RunSearchService = Depends(run_search),
) -> RunSearchResult:
    """Find conversations by meaning (G-10): the project's runs ranked against `q` with its embedding model, the
    best run of each conversation first. `stale` counts runs not in the index yet (`POST …/runs/search/index`)."""
    if workflow_id:
        row = await session.get(WorkflowRow, workflow_id)
        if row is None or row.project_id != project_id:
            raise NotFound(f"workflow '{workflow_id}' not found")
    return await svc.search(project_id, q, workflow_id=workflow_id, limit=limit, mode=mode)


@router.post("/projects/{project_id}/runs/search/index")
async def index_runs(project_id: str, svc: RunSearchService = Depends(run_search)) -> dict[str, int]:
    """Index the project's runs that are not in the search index (from before it, or made with another embedding
    model), newest first, at most 2000 a call."""
    return await svc.reindex(project_id)


# ----------------------------------------------------------------- threads ----
def _utc(t: datetime) -> datetime:
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


@router.get("/threads", response_model=ThreadPage)
async def list_threads(
    request: Request,
    workflow_id: str | None = None,
    project_id: str | None = Query(None, description="only this project's conversations"),
    status: str | None = Query(
        None,
        description="idle, running, interrupted or error; of the idle ones, `done` or `stopped` (their last run was "
        "cancelled)",
    ),
    since: datetime | None = Query(None, description="only conversations that began at or after this time (UTC)"),
    until: datetime | None = Query(None, description="only conversations that began before this time (UTC)"),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    session: AsyncSession = Depends(get_session),
    reader: AsyncSession = Depends(get_read_session),
    user: CurrentUser = Depends(current_user),
) -> ThreadPage:
    """Conversations (threads) newest first, each with its workflow's name and a summary of its runs: of the projects
    the caller sees. Read from the database's read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL)."""
    seen = (await project_access(request, session, user)).project_filter()
    q = (
        select(Thread, WorkflowRow.name)
        .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Project.org_id == user.org_id, seen)
    )
    if workflow_id:
        q = q.where(Thread.workflow_id == workflow_id)
    if project_id:
        q = q.where(WorkflowRow.project_id == project_id)
    if status in ("done", "stopped"):
        newest_run = select(Run.status).where(Run.thread_id == Thread.id).order_by(Run.started_at.desc(), Run.id.desc())
        ended = func.coalesce(newest_run.limit(1).correlate(Thread).scalar_subquery(), "")
        q = q.where(Thread.status == "idle", ended == "cancelled" if status == "stopped" else ended != "cancelled")
    elif status:
        q = q.where(Thread.status == status)
    if since:
        q = q.where(Thread.created_at >= _utc(since))
    if until:
        q = q.where(Thread.created_at < _utc(until))
    if cursor:
        # ordered by when each began, not by id: a caller may name its own threads ("support-42"), which sort anywhere
        # a thread of another organisation is as unknown as a missing one, so cursors cannot probe ids
        known = await reader.scalar(
            select(Thread.id)
            .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(Thread.id == cursor, Project.org_id == user.org_id, seen)
        )
        if known is None:
            raise paging.unknown(cursor)
        # compared in SQL, not through a bound value: SQLite keeps CURRENT_TIMESTAMP as text a datetime never equals
        after = select(Thread.created_at).where(Thread.id == cursor).scalar_subquery()
        q = q.where(or_(Thread.created_at < after, and_(Thread.created_at == after, Thread.id < cursor)))
    order = (Thread.created_at.desc(), Thread.id.desc())
    rows = list((await reader.execute(q.order_by(*order).limit(limit + 1))).all())
    page = rows[:limit]
    ids = [t.id for t, _ in page]
    totals: dict[str, tuple[int, int, float]] = {}
    last: dict[str, Any] = {}
    first: dict[str, Any] = {}
    if page:  # added up in SQL: a conversation with thousands of runs does not load them
        found = await reader.execute(
            select(Run.thread_id, func.count(), func.sum(Run.tokens_in + Run.tokens_out), func.sum(Run.cost_usd))
            .where(Run.thread_id.in_(ids))
            .group_by(Run.thread_id)
        )
        totals = {tid: (int(n), int(tokens or 0), float(cost or 0)) for tid, n, tokens, cost in found.tuples()}
        newest = func.row_number().over(partition_by=Run.thread_id, order_by=(Run.started_at.desc(), Run.id.desc()))
        ranked = (
            select(Run.thread_id, Run.id, Run.status, Run.started_at, Run.ended_at, Run.error, newest.label("n"))
            .where(Run.thread_id.in_(ids))
            .subquery()
        )
        last = {r.thread_id: r for r in (await reader.execute(select(ranked).where(ranked.c.n == 1))).all()}
        # where it came from: its first run's (a run resumed from the Inbox or a Wait step is the editor's or a timer's)
        oldest = func.row_number().over(partition_by=Run.thread_id, order_by=(Run.started_at.asc(), Run.id.asc()))
        ranked_first = (
            select(Run.thread_id, Run.origin, Run.labels, oldest.label("n")).where(Run.thread_id.in_(ids)).subquery()
        )
        first = {
            r.thread_id: r for r in (await reader.execute(select(ranked_first).where(ranked_first.c.n == 1))).all()
        }
    items = []
    for t, wf_name in page:
        n, tokens, cost = totals.get(t.id, (0, 0, 0.0))
        lr = last.get(t.id)
        fr = first.get(t.id)
        items.append(
            ThreadOut(
                id=t.id,
                workflow_id=t.workflow_id,
                title=t.title,
                status=t.status,
                created_at=t.created_at,
                updated_at=t.updated_at,
                workflow_name=wf_name,
                deployment_id=t.deployment_id,
                runs=n,
                tokens=tokens,
                cost_usd=cost,
                last_started_at=lr.started_at if lr else None,
                last_ended_at=lr.ended_at if lr else None,
                last_error=lr.error if lr else None,
                last_run_id=lr.id if lr else None,
                last_status=lr.status if lr else None,
                source=run_source(fr.origin if fr else None, fr.labels if fr else None, t.deployment_id),
            )
        )
    return ThreadPage(items=items, next_cursor=items[-1].id if len(rows) > limit else None)


@router.get("/threads/{thread_id}")
async def get_thread(
    thread_id: str,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
) -> dict[str, Any]:
    t = await _thread(session, thread_id)
    wf, target = await _thread_target(session, settings, t, runnable=False)
    adapter = r.adapter_for(wf)
    if supports(adapter, "thread_state"):
        async with _code(r, wf, target):
            res = r.resources(thread_id, wf)
            with own.using(await own.of_workflow(session, wf)):
                state = await cast(ThreadStateAbility, adapter).get_state(wf, thread_id, res)
    else:  # S20: a framework without saved state still shows the conversation, without its values
        res = r.resources(thread_id, wf)
        state = ThreadState(values={}, next=[], interrupts=[], checkpoint_id=None)
    return hide_secrets({
        "id": t.id,
        "workflow_id": t.workflow_id,
        "status": t.status,
        "title": t.title,
        "active_run_id": r.active_by_thread.get(thread_id),
        "values": state.values,
        "next": state.next,
        "checkpoint_id": state.checkpoint_id,
        "step": state.step,
        "interrupts": [i.__dict__ for i in state.interrupts],
        "state_available": supports(adapter, "thread_state"),
    }, _secrets(res))  # fmt: skip


def _idle(r: Runner, thread_id: str) -> None:
    """Checkpoints of a running thread are the run's to write: an edit now would race it."""
    if thread_id in r.active_by_thread:
        raise Conflict(f"thread '{thread_id}' has an active run", run_id=r.active_by_thread[thread_id])


def _secrets(resources: Any) -> dict[str, str]:
    return to_hide(resources)


@router.get("/threads/{thread_id}/history")
async def thread_history(
    thread_id: str,
    include_values: bool = False,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
    pages: paging.Pager = paging.pager(100, 1000),
) -> list[dict[str, Any]]:
    """The states the conversation went through, newest first. The cursor is a checkpoint's id."""
    limit = pages.limit or 100
    t = await _thread(session, thread_id)
    wf, target = await _thread_target(session, settings, t, runnable=False)
    async with _code(r, wf, target):
        res = r.resources(thread_id, wf)
        with own.using(await own.of_workflow(session, wf)):
            travel = _travel(r, wf)
            if (
                pages.cursor
                and (await travel.get_state(wf, thread_id, res, pages.cursor)).checkpoint_id != pages.cursor
            ):
                raise paging.unknown(pages.cursor)
            found = await travel.history(wf, thread_id, res, limit + 1, include_values, before=pages.cursor)
    items = pages.page(found, lambda c: c.checkpoint_id)
    out = [{k: v for k, v in c.__dict__.items() if include_values or k != "values"} for c in items]
    return hide_secrets(out, _secrets(res))


@router.get("/threads/{thread_id}/checkpoints/{checkpoint_id}")
async def thread_checkpoint(
    thread_id: str,
    checkpoint_id: str,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
) -> dict[str, Any]:
    """The state saved at one checkpoint: the Timeline lists checkpoints without it and reads the one picked."""
    t = await _thread(session, thread_id)
    wf, target = await _thread_target(session, settings, t, runnable=False)
    async with _code(r, wf, target):
        res = r.resources(thread_id, wf)
        with own.using(await own.of_workflow(session, wf)):
            state = await _travel(r, wf).get_state(wf, thread_id, res, checkpoint_id)
    if state.checkpoint_id != checkpoint_id:
        raise NotFound(f"checkpoint '{checkpoint_id}' not found in thread '{thread_id}'")
    out = {"checkpoint_id": state.checkpoint_id, "step": state.step, "next": state.next, "values": state.values}
    return hide_secrets(out, _secrets(res))


@router.get("/threads/{thread_id}/explain")
async def explain_thread(
    thread_id: str,
    limit: int = Query(200, ge=1, le=1000),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
) -> list[dict[str, Any]]:
    """Explain mode (FR-X-17): what ran at each super-step, what it wrote and why routers chose their route."""
    t = await _thread(session, thread_id)
    wf, target = await _thread_target(session, settings, t, runnable=False)
    async with _code(r, wf, target):
        res = r.resources(thread_id, wf)
        with own.using(await own.of_workflow(session, wf)):
            history = await _travel(r, wf).history(wf, thread_id, res, limit, include_values=True)
    return hide_secrets(explain(wf, history), _secrets(res))


@router.get("/threads/{thread_id}/runs", response_model=list[RunOut])
async def thread_runs(
    thread_id: str, session: AsyncSession = Depends(get_session), pages: paging.Pager = paging.pager()
) -> list[RunOut]:
    await _thread(session, thread_id)
    q = select(Run).options(*LIGHT_RUN).where(Run.thread_id == thread_id)
    return [_run_out(x) for x, _ in await pages.read(session, q, Run.id, Run.id)]


@router.get("/threads/{thread_id}/trajectory", response_model=ThreadTrajectory)
async def thread_trajectory(
    thread_id: str,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
) -> ThreadTrajectory:
    """The conversation as a tree (G-10): each run's steps, helper agents, model replies, tool calls and framework
    parts, with times and tokens. A run still going on shows what it did so far."""
    t = await _thread(session, thread_id)
    try:
        wf: Workflow | None = (await _thread_target(session, settings, t, runnable=False))[0]
    except NotFound:  # its deployment is gone: the tree still shows, with step ids for labels
        wf = None
    q = select(Run).options(defer(Run.recording), defer(Run.context)).where(Run.thread_id == thread_id)
    runs = (await session.scalars(q.order_by(Run.started_at, Run.id))).all()
    await run_archive.hydrate(runs)  # OPS-12: an old run's steps from the blob store
    out = []
    for i, run in enumerate(runs, 1):
        events = run.events
        h = r.handles.get(run.id)
        if h is not None and not h.done.is_set():  # still running here: what it did so far
            events = compact(list(h.events), h.event_times, time.time_ns())
        out.append(build_run(run.id, events, wf, status=run.status, started_at=run.started_at, index=i,
                             error=run.error))  # fmt: skip
    res = r.resources(thread_id, wf) if wf is not None else None
    return ThreadTrajectory.model_validate(
        hide_secrets(ThreadTrajectory(thread_id=t.id, workflow_id=t.workflow_id, runs=out).model_dump(), _secrets(res))
    )


@router.post("/threads/{thread_id}/resume")
async def resume_thread(
    thread_id: str,
    body: ResumeRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
) -> Response:
    debugging = _debugging(body)
    if debugging and not user.can("workflow.edit"):
        # reviewers answer what the run asks; pins and scripted replies would let them drive its tools
        raise Forbidden(f"your role '{user.role}' can resume but not with debug pins, mocks, breakpoints or dry runs")
    t = await _thread(session, thread_id)
    task = await approvers.answered(session, t.id, body.interrupt_id)  # the named pause, else the only one
    tasks = [task] if task else []
    await _not_your_own(session, settings, user, tasks)
    await approvers.check(session, tasks, _decider(user))
    wf, target_kw = await _thread_target(session, settings, t)
    note(request, interrupt_id=task.id if task else None, payload_sha256=payload_hash(body.value))
    h = await r.start(
        wf,
        thread_id=thread_id,
        resume=ResumeSpec(body.value, task.id if task else None),
        user_id=user.id,
        service_connection=user.org_role == "admin",
        mode="debug" if debugging else "normal",
        **_debug(wf, body, "debug"),
        **target_kw,
    )
    return _respond(r, h, body.stream)


@router.post("/threads/{thread_id}/continue")
async def continue_thread(
    thread_id: str,
    stream: bool = True,
    body: DebugOptions | None = None,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Continue after a breakpoint (input None), as far as the next one of `breakpoints`."""
    t = await _thread(session, thread_id)
    wf, target_kw = await _thread_target(session, settings, t)
    debug = _debug(wf, body or DebugOptions(), "debug")
    h = await r.start(wf, thread_id=thread_id, input=None, mode="debug", user_id=user.id, **debug, **target_kw)
    return _respond(r, h, stream)


@router.post("/threads/{thread_id}/state")
async def edit_state(
    thread_id: str,
    body: StateEdit,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
) -> dict[str, Any]:
    """Edit the conversation's state (a new checkpoint). A question it was waiting at is then no longer asked: its
    Inbox item is withdrawn (`withdrawn` lists them), and Continue runs the step again, which asks anew."""
    t = await _thread(session, thread_id)
    wf, target = await _thread_target(session, settings, t, runnable=False)
    _idle(r, thread_id)
    async with _code(r, wf, target):
        with own.using(await own.of_workflow(session, wf)):
            cid = await require(r.adapter_for(wf), "thread_state", ThreadStateAbility).update_state(
                wf, thread_id, r.resources(thread_id, wf), body.values, body.as_node, body.checkpoint_id
            )
        withdrawn = await r.withdraw_moved_past(wf, thread_id)
    if withdrawn:
        note(request, withdrawn=withdrawn)
    return {"checkpoint_id": cid, "withdrawn": withdrawn}


@router.post("/threads/{thread_id}/fork")
async def fork_thread(
    thread_id: str,
    body: ForkRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Time travel: continue from a past checkpoint, optionally after editing it (M4-T7)."""
    t = await _thread(session, thread_id)
    wf, target_kw = await _thread_target(session, settings, t)
    debug = _debug(wf, body, "debug")
    target, checkpoint = thread_id, body.checkpoint_id
    if body.mode == "branch":
        _idle(r, thread_id)
    if body.mode == "copy":
        from agentcanvas.ids import new_id

        target = new_id("th")
        session.add(
            Thread(
                id=target,
                workflow_id=t.workflow_id,
                deployment_id=t.deployment_id,
                title=f"fork of {t.title or t.id}",
                created_by=user.id,
            )
        )
        await session.commit()
    try:
        if body.mode == "copy" or body.values is not None:
            async with _code(r, wf, target_kw):
                with own.using(await own.of_workflow(session, wf)):
                    resources = r.resources(target, wf)
                    if body.mode == "copy":
                        checkpoint = await _travel(r, wf).copy_thread(
                            wf, thread_id, target, resources, body.checkpoint_id
                        )
                    if body.values is not None:
                        checkpoint = await _travel(r, wf).update_state(
                            wf, target, resources, body.values, body.as_node, checkpoint
                        )
        h = await r.start(
            wf,
            thread_id=target,
            input=None,
            checkpoint_id=checkpoint,
            user_id=user.id,
            context_from=thread_id,
            mode="debug" if debug else "normal",
            **debug,
            **target_kw,
        )
    except Exception:
        if target != thread_id:  # nothing runs in the copy: it would stay as a conversation nobody asked for
            await session.rollback()
            if not await session.scalar(select(func.count()).select_from(Run).where(Run.thread_id == target)):
                await r.forget_threads([target])
                await delete_thread_rows(session, target)
                await session.commit()
        raise
    return _respond(r, h, body.stream)


@router.delete("/threads/{thread_id}", status_code=204)
async def delete_thread(
    thread_id: str,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    r: Runner = Depends(runner),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """Delete a conversation. Its run, if one is going, is stopped first: it writes its last checkpoint and status as
    it stops, and deleting under it would leave that state behind. A run on another replica is asked to stop through
    its row and stops at that replica's next heartbeat; this waits for it, or answers 409 if it did not stop. A
    conversation a legal hold keeps is not deleted (409)."""
    await _thread(session, thread_id)
    held = await legal_holds.held(session, user.org_id)
    held.refuse("this conversation cannot be deleted", await held.covering_thread(session, thread_id))
    if r.handles.get(r.active_by_thread.get(thread_id, "")) is None:  # running elsewhere, or not at all
        await _stop_elsewhere(session, thread_id, settings.handover_interval_s + STOP_MARGIN_S)
    # a run here is stopped first (it writes its last checkpoint as it stops) and one that just ended finishes its
    # hooks; what still writes under the rows (another server's run search, the notifier) can deadlock the delete
    await r.forget_threads([thread_id])

    async def rows() -> None:
        await delete_thread_rows(session, thread_id)
        await session.commit()

    await retrying(session, rows, what="conversation delete")
    await forget_deleted_blobs(session)  # its archived runs (OPS-12), now that the rows are gone
    return Response(status_code=204)


STOP_MARGIN_S = 5.0  # beyond one heartbeat interval: the run's replica stops it and saves its outcome


async def _stop_elsewhere(session: AsyncSession, thread_id: str, timeout_s: float) -> None:
    """Ask the thread's run on another replica to stop (its heartbeat reads the mark) and wait until it has."""
    running = (Run.thread_id == thread_id, Run.status == "running")
    ids = list((await session.scalars(select(Run.id).where(*running))).all())
    # one dispatched to a worker that has not taken it yet ends here; a worker running one is told at once
    asked = await dispatch.stop(session, ids, CANCELLED_BY_USER)
    await session.commit()
    if not asked:
        return
    deadline = time.monotonic() + timeout_s
    while await session.scalar(select(func.count()).select_from(Run).where(*running)):
        if time.monotonic() >= deadline:
            raise Conflict("this conversation's run is still stopping on another server; try again in a few seconds")
        await asyncio.sleep(0.5)
        await session.commit()  # a fresh snapshot for the next look


# ------------------------------------------------------------------- inbox ----
def _intr(
    x: InterruptTask,
    workflow_id: str | None = None,
    workflow_name: str | None = None,
    ir: dict | None = None,
    project: Project | None = None,
    refused: str | None = None,
    preview: bool = False,
    batch: tuple[str, str, int] | None = None,
    locale: str = "en",
) -> InterruptOut:
    node = next((n for n in (ir or {}).get("nodes", []) if n.get("id") == x.canvas_node_id), None)
    policy = approvers.Approvers.of(x.approvers)
    return InterruptOut(
        node_label=(node.get("label") or str(node.get("name", "")).replace("_", " ").capitalize() or None)
        if node
        else None,
        id=x.id,
        workflow_id=workflow_id,
        workflow_name=workflow_name,
        project_id=project.id if project else None,
        project_name=project.name if project else None,
        thread_id=x.thread_id,
        run_id=x.run_id,
        canvas_node_id=x.canvas_node_id,
        kind=x.kind,
        payload=x.payload,
        status=x.status,
        decision=x.decision,
        created_at=x.created_at,
        decided_at=x.decided_at,
        deciders=policy.summary(x.assignee_role, locale) if policy.named else None,
        may_decide=refused is None,
        why_not=refused,
        preview=preview,
        batch_id=batch[0] if batch else None,
        batch_name=batch[1] if batch else None,
        batch_row=batch[2] if batch else None,
    )


@router.get("/inbox", response_model=list[InterruptOut], tags=["inbox"])
async def inbox(
    request: Request,
    status: Literal["pending", "decided", "expired", "withdrawn"] = "pending",
    workflow_id: str | None = None,
    batch_id: str | None = Query(None, description="only the rows of this bulk run"),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(100),
) -> list[InterruptOut]:
    """What waits for a person (or was decided, expired, or withdrawn because the conversation moved past it), of
    the projects the caller sees, with whether they may decide each: by their role in its project."""
    access = await project_access(request, session, user)
    q = (
        select(InterruptTask, Thread.workflow_id, WorkflowRow.name, Project, Thread.preview)
        .join(Thread, Thread.id == InterruptTask.thread_id)
        .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Project.org_id == user.org_id, access.project_filter())
    )
    known = q.with_only_columns(InterruptTask.id)
    q = q.where(InterruptTask.status == status)
    if workflow_id:
        q = q.where(Thread.workflow_id == workflow_id)
    if batch_id:
        q = q.where(InterruptTask.thread_id.in_(select(BatchItem.thread_id).where(BatchItem.batch_id == batch_id)))
    # newest first: a long backlog must not hide what is waiting right now
    # a pause decided since the last page is still a place in the list (`known`)
    found = await pages.read(session, q, InterruptTask.id, InterruptTask.created_at, newest=True, known=known)
    rows = [(x, wid, name, p, preview) for x, wid, name, p, preview, _ in found]
    # each workflow's document once, for its steps' labels: not once per waiting item (F-2)
    wids = {row[1] for row in rows}
    irs = dict(
        (await session.execute(select(WorkflowRow.id, WorkflowRow.draft_ir).where(WorkflowRow.id.in_(wids)))).all()
    )
    me = await approvers.member(session, _decider(user)) if rows and status == "pending" else None
    own_ok = (await org_settings.of_org(session, settings, user.org_id)).approve_own_runs if me else True
    ruled = [x.id for x, *_ in rows if not own_ok or approvers.Approvers.of(x.approvers).not_initiator] if me else []
    started = await approvers.starters(session, ruled)

    locale = await i18n.for_person(session, settings, user.id, user.org_id, request.headers.get("accept-language"))

    def refused(x: InterruptTask, project_id: str) -> str | None:
        if x.kind == "timer":  # waiting, but not for a person
            return i18n.t("deciders.onItsOwn", locale)
        if me is None:
            return None
        role = access.role_in(project_id) or "viewer"
        if "inbox.decide" not in (access.permissions_in(project_id) or ()):
            return i18n.t("deciders.role", locale)
        by = started.get(x.id, frozenset())
        if not own_ok and (why := approvers.own_run(user.id, by)):
            return i18n.t(why, locale)
        policy = approvers.Approvers.of(x.approvers)
        return approvers.refusal(policy, x.assignee_role, replace(me, role=role), by, locale)

    in_batch = select(BatchItem.thread_id, BatchRun.id, BatchRun.name, BatchItem.position).join(
        BatchRun, BatchRun.id == BatchItem.batch_id
    )
    of = in_batch.where(BatchItem.thread_id.in_({x.thread_id for x, *_ in rows}))
    batches = {th: (b, name, n) for th, b, name, n in (await session.execute(of)).all()} if rows else {}
    return [
        _intr(
            x,
            wid,
            name,
            irs.get(wid),
            p,
            refused(x, p.id),
            batch=batches.get(x.thread_id),
            locale=locale,
            preview=bool(preview),
        )
        for x, wid, name, p, preview in rows
    ]


async def _not_your_own(
    session: AsyncSession, settings: Settings, user: CurrentUser, tasks: list[InterruptTask]
) -> None:
    """With approving your own runs off (the organisation's or the server's setting), the person whose run asked
    (`approvers.starters`) may not answer it: an approval step is then a four-eyes control."""
    if not tasks or (await org_settings.of_org(session, settings, user.org_id)).approve_own_runs:
        return
    for started in (await approvers.starters(session, [x.id for x in tasks])).values():
        if why := approvers.own_run(user.id, started):
            raise Forbidden(i18n.said("decide.ownRun" if why == "deciders.ownRun" else why))


def _decider(user: CurrentUser) -> approvers.Decider:
    return approvers.Decider(user.id, user.role, user.org_id)


async def _decide(
    session: AsyncSession,
    settings: Settings,
    r: Runner,
    user: CurrentUser,
    task: InterruptTask,
    value: Any,
    locale: str = "en",
) -> RunHandle:
    """Answer one waiting item as `user` and go on with its run, or refuse (in `locale`): it no longer waits, it is
    their own run and four eyes are asked for, or its step names others."""
    if task.status != "pending":
        raise Conflict(approvers.over(task.id, task.status))
    if task.kind == "timer":
        raise Conflict(i18n.said("decide.timer", why=i18n.said("deciders.onItsOwn")))
    t = await _thread(session, task.thread_id)
    await _not_your_own(session, settings, user, [task])
    await approvers.check(session, [task], _decider(user), locale)
    wf, target_kw = await _thread_target(session, settings, t)
    return await r.start(
        wf,
        thread_id=t.id,
        resume=ResumeSpec(value, task.id),
        user_id=user.id,
        decided_by=user.id,
        **target_kw,
    )


@router.post("/inbox/{interrupt_id}/decision", tags=["inbox"])
async def decide(
    interrupt_id: str,
    body: Decision,
    request: Request,
    stream: bool = False,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
) -> Response:
    task = await session.get(InterruptTask, interrupt_id)
    if task is None:
        raise NotFound(f"inbox item '{interrupt_id}' not found")
    note(request, kind=task.kind, payload_sha256=payload_hash(body.value))
    h = await _decide(session, settings, r, user, task, body.value, i18n.reader(request))
    return _respond(r, h, stream)


MAX_TOGETHER = 50  # items decided in one request


class DecideTogether(BaseModel):
    interrupt_ids: list[str] = Field(
        min_length=1, max_length=MAX_TOGETHER, description="the waiting items: all of one approval step"
    )
    decision: Literal["approve", "reject"] = Field(description="approve each as asked, without edits, or reject each")
    message: str = Field("", max_length=2000, description="why they are rejected, told to the agent (tool calls only)")


class DecidedItem(BaseModel):
    id: str
    ok: bool
    run_id: str | None = Field(default=None, description="the run that goes on")
    error: str | None = Field(
        default=None, description="why this one was not decided; it still waits unless it says otherwise"
    )


class DecidedTogether(BaseModel):
    decided: int
    failed: int
    results: list[DecidedItem] = Field(description="one for each item asked, in the order asked")


@router.post("/workflows/{wf_id}/inbox/decisions", tags=["inbox"])
async def decide_together(
    wf_id: str,
    body: DecideTogether,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
) -> DecidedTogether:
    """Approve or reject several waiting items of one approval step. Each is checked and decided on its own, exactly
    as `POST /inbox/{id}/decision` does (who the step names, four eyes, whether it still waits), and has its own
    `decide` entry in the audit log: one that is refused is reported in its result and holds back none of the others."""
    ids = list(dict.fromkeys(body.interrupt_ids))
    q = select(InterruptTask).join(Thread, Thread.id == InterruptTask.thread_id)
    found = {x.id: x for x in await session.scalars(q.where(InterruptTask.id.in_(ids), Thread.workflow_id == wf_id))}
    if any(x.kind not in ("approval", "tool_approval") for x in found.values()):
        raise InvalidInput(i18n.said("decide.together.question"))
    if len({(x.kind, x.canvas_node_id) for x in found.values()}) > 1:
        raise InvalidInput(i18n.said("decide.together.steps"))
    # read now: a refusal below rolls the session back
    asked = {i: (x.kind, approval_links.decision(x.kind, x.payload, body.decision, body.message or None))
             for i, x in found.items()}  # fmt: skip
    results, locale = [], i18n.reader(request)
    for i in ids:
        if i not in asked:
            results.append(DecidedItem(id=i, ok=False, error=i18n.t("decide.together.gone", locale)))
            continue
        kind, value = asked[i]
        await session.rollback()  # a fresh look: someone may have decided it while the others were decided
        try:
            task = await session.get(InterruptTask, i, populate_existing=True)
            if task is None:
                raise NotFound(i18n.said("decide.together.gone"))
            h = await _decide(session, settings, r, user, task, value, locale)
        except DomainError as e:
            results.append(DecidedItem(id=i, ok=False, error=i18n.tell(e.detail, locale)))
            continue
        except Exception:
            log.exception("inbox.decide_failed", interrupt_id=i)
            results.append(DecidedItem(id=i, ok=False, error=i18n.t("decide.together.failed", locale)))
            continue
        await record_one(request, "decide", f"interrupt_id={i}", params={"interrupt_id": i}, kind=kind,
                         payload_sha256=payload_hash(value), together=len(ids))  # fmt: skip
        results.append(DecidedItem(id=i, ok=True, run_id=h.run_id))
    done = sum(x.ok for x in results)
    return DecidedTogether(decided=done, failed=len(results) - done, results=results)
