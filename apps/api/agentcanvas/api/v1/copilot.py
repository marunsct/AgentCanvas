"""Copilot endpoints (S14): chat about a workflow, get its changes as proposals, and the Copilot's model setting.

`POST /workflows/{wf_id}/copilot/messages` streams the answer as Server-Sent Events: `start`, `text`, `tool`,
`brief`, `usage`, `proposal`, `error`, and always `done` last. A proposal is applied by the editor through the normal
`POST /workflows/{wf_id}/commands` (so it is one undo step), then reported here as accepted or rejected.
`POST /workflows/{wf_id}/copilot/stop` ends the answer being written: the turn is cancelled on the server, so the
model call stops spending tokens, and the stream ends with `done` (`stopped: true`).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import audit, paging
from agentcanvas.api.deps import CurrentUser, also, current_user, get_session, get_settings_dep, if_match
from agentcanvas.api.v1.model_choices import ModelOption, ready_chat_models
from agentcanvas.api.v1.runs import _context as run_context
from agentcanvas.api.v1.workflows import CommandResult
from agentcanvas.api.v1.workflows import _out as _workflow_out
from agentcanvas.api.v1.workspace import _off_loop
from agentcanvas.copilot import service as copilot_service
from agentcanvas.copilot import settings as copilot_settings
from agentcanvas.copilot.apps import AppsAccess
from agentcanvas.copilot.ask_runs import ask_runs
from agentcanvas.copilot.pack import Pack, build_pack
from agentcanvas.copilot.runs import RunAccess, RunFinder
from agentcanvas.copilot.service import CopilotTurn, context_window, diff, sized, window_problem
from agentcanvas.copilot.settings import CopilotSettings, ResolvedModel
from agentcanvas.copilot.tools import ToolContext, carry_pending
from agentcanvas.db import held
from agentcanvas.db.models import CopilotConversation, TestCase, WorkflowRow
from agentcanvas.db.repositories import ProjectRepo, WorkflowRepo
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound, TooManyRequests
from agentcanvas.ids import new_id
from agentcanvas.ir.commands import CommandError, apply_batch, parse_commands
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.model_errors import safe_failure
from agentcanvas.observability import counted_stream
from agentcanvas.registry import ModelOverlay, Registry, billed_tokens, default_registry, use_models
from agentcanvas.runtime.runner import tokens_of, usage_cost
from agentcanvas.services.knowledge import KnowledgeService
from agentcanvas.services.run_search import FoundRun
from agentcanvas.services.testcases import Expect
from agentcanvas.services.triggers import TriggerIn, TriggerService
from agentcanvas.services.workflows import WorkflowService, WorkflowView, list_templates
from agentcanvas.settings import Settings
from agentcanvas.validation.allow_lists import AllowLists
from agentcanvas.validation.policies import Policy
from agentcanvas.workspace import remote

router = APIRouter(tags=["copilot"])
log = get_logger(__name__)
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
LEASE = timedelta(minutes=15)  # a turn holds its conversation this long at most (a crashed server's lease expires)
RENEW_S = 120.0  # a running turn renews its lease this often, so a long one (a busy local server) keeps it
PACKS = 16  # knowledge packs kept, least recently used dropped first
_packs: OrderedDict[str, Pack] = OrderedDict()
STOP_WAIT_S = 10.0  # Stop waits this long for the stopped answer to be saved


@dataclass
class _Running:
    """A turn answering in this process: Stop cancels its task and waits for `saved`."""

    task: asyncio.Task[None]
    saved: asyncio.Event = field(default_factory=asyncio.Event)


_running: dict[str, _Running] = {}  # conversation id -> its turn


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    mode: Literal["build", "ask"] = "build"
    allow_real_runs: bool = Field(False, description="the person allows test runs that call real models")


class ProposalDecision(BaseModel):
    status: Literal["accepted", "rejected"]
    commands: list[int] | None = Field(
        None, description="accepted: the indices of the changes kept (the editor applied those); null = all"
    )
    tests: list[int] | None = Field(None, description="accepted: the indices of the tests to save; null = all")
    files: list[int] | None = Field(None, description="accepted: the indices of the files to write; null = all")
    triggers: list[int] | None = Field(None, description="accepted: the indices of the triggers to make; null = all")
    notes: bool = Field(True, description="accepted: add the proposal's notes to the project's Copilot notes")


class ModelInfoOut(BaseModel):
    model: str | None = None
    origin: str | None = None
    problem: str | None = Field(default=None, description="why the Copilot cannot answer yet, in plain words")


class ConversationOut(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)  # every field is sent

    id: str | None
    enabled: bool
    messages: list[dict[str, Any]]
    brief: dict[str, Any] | None
    proposals: list[dict[str, Any]]
    pending: dict[str, Any] | None = Field(default=None, description="the open proposal with its diff and preview")
    usage: dict[str, int]
    chosen_model: str | None = Field(None, description="the model chosen for this conversation; null: the project's")
    cost_usd: float | None = Field(
        None,
        description="what the conversation's answers cost, where the model's price is known (each answer's own "
        "`usage` and `cost_usd` are on its message)",
    )
    token_cap: int
    model: ModelInfoOut
    pack_tokens: int


class SettingsOut(CopilotSettings):
    resolved: ModelInfoOut | None = None


def _engine(settings: Settings) -> type[CopilotTurn]:
    """The loop (default) or the Deep Agents harness (AGENTCANVAS_COPILOT_ENGINE=deepagents)."""
    if settings.copilot_engine == "deepagents":
        from agentcanvas.adapters.langchain.copilot import DeepAgentTurn

        return DeepAgentTurn
    return CopilotTurn


def _service(request: Request, session: AsyncSession, settings: Settings) -> WorkflowService:
    return WorkflowService(session, settings, request.app.state.projects.registry)


def _pack(registry: Registry, templates: dict[str, dict[str, Any]]) -> Pack:
    # a built-in block is known by its version; a project's own block by everything the pack says about it, so two
    # projects' blocks of the same name never share a pack, and an edited block shows at once
    shape = [[m.type, m.version] if m.provenance == "builtin" else m.model_dump(mode="json") for m in registry.all()]
    key = hashlib.sha256(json.dumps([shape, sorted(templates)], sort_keys=True, default=str).encode()).hexdigest()
    if key in _packs:
        _packs.move_to_end(key)
        return _packs[key]
    _packs[key] = build_pack(registry, templates)
    while len(_packs) > PACKS:  # one per registry shape in use: projects with their own blocks no longer evict
        _packs.popitem(last=False)  # each other on every request (F-5)
    return _packs[key]


async def _conversation(
    session: AsyncSession, wf_id: str, user_id: str, lock: bool = False
) -> CopilotConversation | None:
    q = select(CopilotConversation).where(
        CopilotConversation.workflow_id == wf_id,
        CopilotConversation.user_id == user_id,
        CopilotConversation.archived_at.is_(None),
    )
    return await session.scalar(q.with_for_update() if lock else q)


def _aware(t: datetime | None) -> datetime | None:
    return t.replace(tzinfo=UTC) if t is not None and t.tzinfo is None else t


async def _model(
    svc: WorkflowService,
    view: WorkflowView,
    project_settings: dict[str, Any],
    cs: CopilotSettings,
    mode: str = "build",
    override: str | None = None,
) -> ResolvedModel:
    registry = await svc.org_registry(view.row.project_id) or default_registry()
    policies = await svc.policies(view.row.project_id)
    lists = await svc.allow_lists(view.row.project_id)  # the organisation's approved models (AIQ-06a)
    return copilot_settings.resolve(cs, project_settings, view.workflow, registry, policies, mode, override, lists)


async def _pricing(request: Request, svc: WorkflowService, project_id: str, model: str) -> ModelOverlay:
    """The organisation's model registry the Copilot's calls are priced with; refused (422) when the organisation
    refuses models without a price, this one has none and a spending cap binds the project."""
    overlay = await svc.models(project_id)
    org_models = getattr(request.app.state, "org_models", None)
    if org_models is not None:
        await org_models.refuse_unpriced(project_id, model, overlay)
    return overlay


def _pending(conv: CopilotConversation | None, view: WorkflowView) -> dict[str, Any] | None:
    """The latest open proposal, previewed on the current draft (it may no longer apply after other edits)."""
    open_ = [p for p in (conv.proposals if conv else []) if p.get("status") == "pending"]
    if not open_:
        return None
    p = open_[-1]
    try:
        after, _ = apply_batch(view.workflow, parse_commands(p["commands"]))
    except (CommandError, ValueError) as exc:
        return {**p, "stale": True, "problem": f"the workflow changed since: {exc}"}
    return {**p, "stale": False, "diff": diff(view.workflow, after), "preview": after.model_dump(mode="json")}


@router.get("/workflows/{wf_id}/copilot", response_model=ConversationOut)
async def get_conversation(
    wf_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> ConversationOut:
    svc = _service(request, session, settings)
    view = await svc.get(wf_id)
    project = await ProjectRepo(session).require(view.row.project_id)
    cs = copilot_settings.load(project.settings)
    conv = await _conversation(session, wf_id, user.id)
    registry = svc.registry(view.row.project_id) or default_registry()
    try:
        m = await _model(svc, view, project.settings or {}, cs, override=conv.model if conv else None)
        # a window too small for a turn is said before the person types (the turn refuses it too)
        model = ModelInfoOut(model=m.model, origin=m.origin, problem=window_problem(context_window(m, registry)))
    except InvalidInput as exc:
        model = ModelInfoOut(problem=str(exc))
    return ConversationOut(
        id=conv.id if conv else None,
        enabled=cs.enabled,
        messages=conv.messages if conv else [],
        brief=conv.brief if conv else None,
        proposals=[_listed(p) for p in (conv.proposals if conv else [])],
        pending=_pending(conv, view),
        usage=tokens_of(conv.usage or {}) if conv else {},
        chosen_model=conv.model if conv else None,
        cost_usd=_spent(conv.messages if conv else []),
        token_cap=cs.token_cap,
        model=model,
        pack_tokens=_pack(registry, list_templates(settings)).tokens,
    )


def _spent(messages: list[dict[str, Any]]) -> float | None:
    costs = [m["cost_usd"] for m in messages if isinstance(m.get("cost_usd"), int | float)]
    return round(sum(costs), 6) if costs else None


def _listed(p: dict[str, Any]) -> dict[str, Any]:
    """A past proposal as the conversation lists it: what it was, without its commands or files' contents."""
    out = {k: v for k, v in p.items() if k not in ("commands", "files")}
    if p.get("files"):
        out["files"] = [f["path"] for f in p["files"]]
    return out


DECIDED = ("accepted", "rejected")


def merge_proposals(stored: list[dict[str, Any]], turn: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The turn's proposals over the stored ones, except that a decision recorded meanwhile wins. A new proposal that
    carried an open one which was accepted meanwhile keeps only what this turn added (the rest is in the draft)."""
    by_id = {p.get("id"): p for p in stored}
    accepted = {p.get("id"): p for p in stored if p.get("status") == "accepted"}
    out = []
    for p in turn:
        old = by_id.pop(p.get("id"), None)
        if old is not None and old.get("status") in DECIDED:
            out.append(old)
        elif (carried := p.get("carried")) and carried.get("id") in accepted and p.get("status") == "pending":
            out.append(_without_carried(p, carried, list(accepted[carried["id"]].get("files") or [])))
        else:
            out.append(p)
    merged = [*by_id.values(), *out]
    # two turns that overlapped (another API process) each left one pending: only the newest stays open
    pending = [p for p in merged if p.get("status") == "pending"]
    return [{**p, "status": "superseded"} if p in pending[:-1] else p for p in merged]


def _without_carried(p: dict[str, Any], carried: dict[str, Any], written: list[dict[str, Any]]) -> dict[str, Any]:
    """A proposal without the accepted one it started from: its commands are applied and its files (`written`)
    written already. Commands, tests, notes and triggers only grow after the carried ones; files do not keep
    their places (a file proposed again moves to the end), so a carried file is recognised by its path and
    content. A file of this turn that rewrites a written one now starts from what was written."""
    rest = {k: list(p.get(k) or [])[int(carried.get(k) or 0) :] for k in ("commands", "tests", "notes", "triggers")}
    on_disk = {f.get("path"): f.get("content") for f in written}
    rest["files"] = [
        {**f, "before": on_disk[f.get("path")]} if f.get("path") in on_disk else f
        for f in p.get("files") or []
        if (f.get("path"), f.get("content")) not in on_disk.items()
    ]
    summary, prefix = str(p.get("summary") or ""), str(carried.get("summary") or "")
    if prefix and summary.startswith(f"{prefix}; "):
        summary = summary[len(prefix) + 2 :]
    elif prefix and summary == prefix:
        summary = "Changes to the workflow"
    out = {k: v for k, v in p.items() if k != "carried"}
    return {**out, **rest, "summary": summary, "status": "pending" if any(rest.values()) else "superseded"}


@router.post("/workflows/{wf_id}/copilot/messages", response_class=StreamingResponse)
async def send_message(
    wf_id: str,
    body: MessageIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> StreamingResponse:
    """Ask the Copilot (`ask`: questions only, any role) or have it build (`build`: builders) — an SSE stream."""
    if body.mode == "build" and not user.can("workflow.edit"):
        raise Forbidden("only builders can have the Copilot change workflows; use Ask mode for questions")
    leased: list[str] = []
    try:
        return await _start_turn(wf_id, body, request, session, settings, user, leased)
    except BaseException:
        # the turn never started streaming: an uncommitted lease goes with the rollback, which also lets go of the
        # row lock before the release below (on Postgres it would otherwise wait for this session for ever)
        await session.rollback()
        if leased:
            await _release(request.app.state.db, leased[0])
        raise


async def _release(db: Any, conv_id: str) -> None:
    async with db.sessionmaker() as s:
        row = await s.get(CopilotConversation, conv_id, with_for_update=True)
        if row is not None:
            row.busy_until = None
            await s.commit()


async def _start_turn(
    wf_id: str,
    body: MessageIn,
    request: Request,
    session: AsyncSession,
    settings: Settings,
    user: CurrentUser,
    leased: list[str],
) -> StreamingResponse:
    svc = _service(request, session, settings)
    view = await svc.get(wf_id)
    project_id = view.row.project_id
    project = await ProjectRepo(session).require(project_id)
    cs = copilot_settings.load(project.settings)
    if not cs.enabled:
        raise Forbidden("the Copilot is switched off for this project")
    caps = request.app.state.spend_caps
    await caps.refuse(project_id)  # its answers count against the organisation's and project's spending caps
    now = datetime.now(UTC)
    conv = await _conversation(session, wf_id, user.id, lock=True)  # the lease: one turn at a time, on any replica
    model = await _model(svc, view, project.settings or {}, cs, body.mode, conv.model if conv else None)
    overlay = await _pricing(request, svc, project_id, model.model)
    if conv is None:
        conv = CopilotConversation(id=new_id("cpc"), workflow_id=wf_id, user_id=user.id, messages=[], proposals=[])
        conv.usage = {}
        session.add(conv)
    elif (until := _aware(conv.busy_until)) is not None and until > now:
        raise Conflict("the Copilot is still answering your last message")
    conv.busy_until = now + LEASE
    try:
        await session.flush()
    except IntegrityError as exc:  # the same person's first message from another tab won
        raise Conflict("the Copilot is still answering your last message") from exc
    leased.append(conv.id)
    usage: dict[str, int] = dict(conv.usage or {})
    if billed_tokens(usage) >= cs.token_cap:
        raise TooManyRequests("this conversation reached its token limit; start a new chat")
    registry = svc.registry(project_id) or default_registry()
    templates = list_templates(settings)

    async def validate(wf: Workflow) -> list[Any]:
        return await svc._validate(wf, project_id)

    runs = RunAccess(
        request.app.state.runner, request.app.state.db.sessionmaker, view.workflow,
        lambda wf, given: run_context(wf, given, user), user.id,
    )  # fmt: skip
    db = request.app.state.db

    async def knowledge_bases() -> list[dict[str, Any]]:  # the stream outlives this request's session
        async with db.sessionmaker() as s:
            rows = await KnowledgeService(s).list(project_id)
        return [
            {"name": kb.name, "description": kb.description, "documents": documents, "chunks": chunks,
             "embedding_model": (kb.embedding or {}).get("model") or "builtin", "stale": kb.stale}
            for kb, documents, chunks in rows
        ]  # fmt: skip

    async def go_live_list() -> dict[str, Any]:  # the stream outlives this request's session
        from agentcanvas.api.v1.recipes import _checklist

        async with db.sessionmaker() as s:
            out = await _checklist(request, s, settings, wf_id, user)
        return out.model_dump(mode="json")

    async def exported(wf: Workflow) -> Workflow:  # the stream outlives this request's session
        async with db.sessionmaker() as s:
            return await WorkflowService(s, settings, request.app.state.projects.registry).for_export(wf, project_id)

    async def file_users(path: str) -> list[str]:
        """The project's other workflows with a block that runs the code of `path` (blocks name it `scripts.x:run`)."""
        module = path.rsplit(".", 1)[0].replace("/", ".")
        async with db.sessionmaker() as s:
            rows = await s.execute(
                select(WorkflowRow.name, WorkflowRow.draft_ir)
                .where(WorkflowRow.project_id == project_id, WorkflowRow.id != wf_id)
                .order_by(WorkflowRow.name)
            )
            return [name for name, ir in rows if f'"{module}:' in json.dumps(ir)]

    await remote.fresh(project_id)  # the Copilot reads the workspace's code
    ctx = ToolContext(
        workflow=view.workflow, registry=registry, templates=templates, validate=validate, brief=conv.brief,
        runs=runs, run_finder=RunFinder(request.app.state.run_search, project_id),
        secret_names=sorted(request.app.state.projects.secrets.get(project_id, {})),
        allow_real_runs=body.allow_real_runs, workspace=request.app.state.projects.workspace(project_id),
        knowledge=knowledge_bases, go_live=go_live_list, exported=exported,
        file_users=file_users,
        apps=AppsAccess(db, project.org_id, user.id, project_id, wf_id, settings.connectors_enabled),
        project_model=(project.settings or {}).get("default_model"),
    )  # fmt: skip
    carry_pending(ctx, list(conv.proposals or []))
    factory = getattr(request.app.state, "resources_factory", None)
    resources = (
        factory(f"copilot:{conv.id}", view.workflow)
        if factory
        else request.app.state.projects.for_workflow(view.workflow)
    )
    turn = _engine(settings)(
        request.app.state.models, resources, model, _pack(registry, templates), ctx,
        history=list(conv.messages or []), proposals=[dict(p) for p in conv.proposals or []], usage=usage,
        token_cap=cs.token_cap, base_version=view.row.version, project_notes=cs.notes, saved=view.workflow,
    )  # fmt: skip
    conv_id = conv.id
    seen_messages = len(turn.history)
    usage_before = dict(usage)
    spent_before = _spent(list(conv.messages or []))  # the earlier answers' costs, as GET /copilot sums them
    await session.commit()  # the stream outlives this request's session (it is closed when the response starts)

    async def save() -> None:
        """Merge this turn into the row as it is now: decisions taken meanwhile (another tab) are kept."""
        spent = {k: v - usage_before.get(k, 0) for k, v in turn.usage.items() if v > usage_before.get(k, 0)}
        cost = usage_cost(model.model, spent, overlay) if spent else None  # each model call priced on its own
        if spent:  # the spending caps count it, whatever becomes of the conversation
            await caps.record(project_id, "copilot", cost, spent.get("input_tokens", 0), spent.get("output_tokens", 0))
        async with db.sessionmaker() as s:
            row = await s.get(CopilotConversation, conv_id, with_for_update=True)
            if row is None:  # "New chat" while answering
                return
            new = [dict(m) for m in turn.history[seen_messages:]]
            answer = next((m for m in reversed(new) if m.get("role") == "assistant"), None)
            if answer is not None and spent:  # what this answer cost, shown under it and summed for the conversation
                answer.update(usage=tokens_of(spent), model=model.model, cost_usd=cost)
            row.messages = [*(row.messages or []), *new]
            row.busy_until = None
            if not row.title:  # the first question names the conversation in the thread list
                first = next((m.get("content", "") for m in row.messages if m.get("role") == "user"), "")
                row.title = " ".join(first.split())[:80] or None
            row.proposals = merge_proposals(list(row.proposals or []), turn.proposals)
            row.brief = ctx.brief
            now = dict(row.usage or {})
            for k, v in turn.usage.items():
                now[k] = now.get(k, 0) + v - usage_before.get(k, 0)
            row.usage = now
            await s.commit()

    def priced(event: dict[str, Any]) -> dict[str, Any]:
        if event["type"] in ("usage", "done"):  # what the conversation has cost so far, when the price is known
            used = event["usage"]
            turn_used = {k: v - usage_before.get(k, 0) for k, v in used.items() if isinstance(v, int)}
            now = usage_cost(model.model, turn_used, overlay)  # this turn, on top of the earlier answers (as a reload)
            total = None if now is None and spent_before is None else (spent_before or 0) + (now or 0)
            return {**event, "usage": tokens_of(used), "cost_usd": total}
        return event

    async def pump(queue: asyncio.Queue[Any]) -> None:
        """The turn runs in a task of its own, so `POST …/copilot/stop` can end it however long a model call takes."""
        try:
            with use_models(overlay):  # each call is priced with the organisation's registry as it is made
                async for event in turn.run(body.text.strip(), body.mode):
                    queue.put_nowait(event)
        except Exception as exc:  # noqa: BLE001 - the stream turns it into an `error` event
            queue.put_nowait(exc)
        finally:
            queue.put_nowait(None)

    async def renew() -> None:
        """Keep the lease while the turn runs: a turn may outlast LEASE (a local server's queue, test runs), and
        another tab or replica must not start a second turn meanwhile. A crashed server stops renewing."""
        while True:
            await asyncio.sleep(RENEW_S)
            try:
                async with db.sessionmaker() as s:
                    row = await s.get(CopilotConversation, conv_id, with_for_update=True)
                    if row is None or row.busy_until is None:
                        return
                    row.busy_until = datetime.now(UTC) + LEASE
                    await s.commit()
            except Exception:  # a missed renewal is tried again; the lease still runs for LEASE
                log.warning("copilot.lease_renewal_failed", conversation=conv_id, exc_info=True)

    async def stream() -> AsyncIterator[str]:
        done = False
        queue: asyncio.Queue[Any] = asyncio.Queue()
        running = _Running(asyncio.create_task(pump(queue)))
        _running[conv_id] = running
        renewing = asyncio.create_task(renew())

        async def finish() -> None:
            running.task.cancel()  # a dropped connection ends the turn too
            renewing.cancel()
            await asyncio.gather(running.task, renewing, return_exceptions=True)
            try:
                await save()
            finally:
                _running.pop(conv_id, None)
                running.saved.set()

        try:
            while (item := await queue.get()) is not None:
                if isinstance(item, Exception):
                    raise item
                if item["type"] == "proposal":  # older open proposals are replaced by the new one
                    for p in turn.proposals[:-1]:
                        if p.get("status") == "pending":
                            p["status"] = "superseded"
                done = done or item["type"] == "done"
                yield f"data: {json.dumps(priced(item), default=str)}\n\n"
            if not done:  # stopped: what was said is kept, marked as stopped
                stopped = priced({"type": "done", "usage": dict(turn.usage), "cap": turn.token_cap, "stopped": True})
                yield f"data: {json.dumps(stopped, default=str)}\n\n"
        except Exception as exc:  # the stream still ends with `error` and `done`, never just stops
            if done:
                raise
            failed = {"type": "error", "message": safe_failure(exc, where="copilot", prefix="the Copilot failed")}
            yield f"data: {json.dumps(failed)}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'usage': dict(turn.usage), 'cap': turn.token_cap})}\n\n"
        finally:
            await asyncio.shield(finish())

    return StreamingResponse(counted_stream(stream()), media_type="text/event-stream", headers=SSE_HEADERS)


class StopOut(BaseModel):
    stopped: bool = Field(description="a turn was answering on this server and has been ended; its text is kept")


@router.post("/workflows/{wf_id}/copilot/stop", response_model=StopOut)
async def stop_turn(
    wf_id: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> StopOut:
    """End the Copilot's answer to your last message (the panel's Stop button): the model call is cancelled, so no
    more tokens are spent; what was said so far stays in the conversation, marked stopped. `stopped: false` when
    nothing is answering on this server (it already finished, or another replica answers: closing the stream ends it
    there too)."""
    conv = await _conversation(session, wf_id, user.id)
    running = _running.get(conv.id) if conv else None
    if running is None or running.task.done():
        return StopOut(stopped=False)
    running.task.cancel()
    await held.release("waiting for the answer to be saved")  # saving it needs a connection
    with contextlib.suppress(TimeoutError):  # the answer is saved before this returns: the panel reloads it next
        await asyncio.wait_for(running.saved.wait(), STOP_WAIT_S)
    return StopOut(stopped=True)


async def _current(ws: Any, path: str) -> str | None:
    """A workspace file's text now (None: there is no such file)."""

    def read() -> str | None:
        try:
            return ws.read(path)
        except FileNotFoundError:
            return None

    return await _off_loop(ws, read)


@router.post("/workflows/{wf_id}/copilot/proposals/{proposal_id}", status_code=204)
async def decide_proposal(
    wf_id: str,
    proposal_id: str,
    body: ProposalDecision,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Record what the person did with a proposal: rejected, or accepted with its commands already applied by the
    client (tests, notes and workspace files are saved here). The editor accepts through `…/accept` instead, which
    applies the commands too, all or nothing."""
    conv, proposals, match = await _open_proposal(session, wf_id, proposal_id, user)
    _decide(match, body, user)
    conv.proposals = proposals
    if body.status == "accepted":
        kept_tests, kept_files = _kept(match, body)
        _may_accept(user, kept_tests, kept_files)
        await _check_files(request, session, wf_id, kept_files)
        await _save_extras(session, wf_id, match, kept_tests, body.notes, user)
        await _save_triggers(request, session, wf_id, match, body.triggers)
        undo = await _write_files(request, session, wf_id, match, kept_files, user)
        async with _undone_on_failure(undo):
            await session.commit()
        return Response(status_code=204)
    await session.commit()
    return Response(status_code=204)


class AcceptIn(BaseModel):
    commands: list[int] | None = Field(None, description="the indices of the changes to apply; null = all")
    tests: list[int] | None = Field(None, description="the indices of the tests to save; null = all")
    files: list[int] | None = Field(None, description="the indices of the files to write; null = all")
    triggers: list[int] | None = Field(
        None, description="the indices of the triggers to make, switched off; null = all"
    )
    notes: bool = Field(True, description="add the proposal's notes to the project's Copilot notes")


class AcceptOut(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)  # every field is sent

    workflow: CommandResult | None = Field(
        None, description="the saved draft and the inverse batch (one undo step); null when no change was kept"
    )


@router.post("/workflows/{wf_id}/copilot/proposals/{proposal_id}/accept", response_model=AcceptOut)
async def accept_proposal(
    wf_id: str,
    proposal_id: str,
    body: AcceptIn,
    request: Request,
    response: Response,
    version: int = Depends(if_match),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> AcceptOut:
    """Accept a proposal, or the ticked part of it, all or nothing: the kept changes are applied to the draft the
    editor has (`If-Match`), its tests and notes saved, its triggers made (switched off), its workspace files
    written and the proposal marked accepted, or none of it happens. Refused (409) when the draft or a file changed
    since in a way the proposal no longer fits; refused (422) when leaving changes out would break the
    workflow (a step without the field it writes, a wire without its step)."""
    conv, proposals, match = await _open_proposal(session, wf_id, proposal_id, user)
    decision = ProposalDecision(status="accepted", **body.model_dump())
    kept_tests, kept_files = _kept(match, decision)
    svc = _service(request, session, settings)
    row = await session.get(WorkflowRow, wf_id, with_for_update=True, populate_existing=True)  # held to the commit
    if row is None:
        raise NotFound(f"workflow '{wf_id}' not found")
    if row.version != version:
        raise Conflict(
            "the workflow was changed since you opened it (another tab or person); reload it and review the "
            "proposal again",
            expected_version=version,
        )
    commands = list(match.get("commands") or [])
    keep = sorted(set(range(len(commands)) if body.commands is None else body.commands))
    result: CommandResult | None = None
    new: Workflow | None = None
    inverse: list[Any] = []
    if keep:
        current = Workflow.model_validate(row.draft_ir)
        try:
            new, inverse = apply_batch(current, parse_commands([commands[i] for i in keep]))
        except (CommandError, ValueError) as exc:
            raise Conflict(f"the proposal no longer fits the workflow: {exc}; ask the Copilot again") from exc
        if len(keep) < len(commands):  # partly accepted: never a draft broken by what was left out
            await _check_subset(svc, row.project_id, current, commands, new)
    _may_accept(user, kept_tests, kept_files)
    await _check_files(request, session, wf_id, kept_files)
    _decide(match, decision, user)
    conv.proposals = proposals
    await _save_extras(session, wf_id, match, kept_tests, body.notes, user)
    await _save_triggers(request, session, wf_id, match, body.triggers)
    undo = await _write_files(request, session, wf_id, match, kept_files, user)
    async with _undone_on_failure(undo):  # saving the draft fails: the files written go back as they were
        if new is not None:
            view = await svc._save(wf_id, new, version)  # commits everything above with it
            response.headers["ETag"] = f'"{view.row.version}"'
            result = CommandResult(**_workflow_out(view).model_dump(), inverse=inverse)
        else:
            await session.commit()
    return AcceptOut(workflow=result)


@contextlib.asynccontextmanager
async def _undone_on_failure(undo: Callable[[], Awaitable[None]]) -> AsyncIterator[None]:
    """What follows the file writes (the draft's save, the commit) fails: the files are put back, so an accept is
    all or nothing, its workspace files included."""
    try:
        yield
    except BaseException:
        await asyncio.shield(undo())
        raise


async def _open_proposal(
    session: AsyncSession, wf_id: str, proposal_id: str, user: CurrentUser
) -> tuple[CopilotConversation, list[dict[str, Any]], dict[str, Any]]:
    conv = await _conversation(session, wf_id, user.id, lock=True)  # two tabs cannot both accept it
    proposals = [dict(p) for p in (conv.proposals if conv else [])]
    match = next((p for p in proposals if p["id"] == proposal_id), None)
    if conv is None or match is None:
        raise NotFound(f"proposal '{proposal_id}' not found")
    if match["status"] != "pending":
        raise Conflict(f"proposal '{proposal_id}' is already {match['status']}")
    return conv, proposals, match


def _check_indices(match: dict[str, Any], body: ProposalDecision) -> None:
    for what, kept, noun in (("commands", body.commands, "changes"), ("tests", body.tests, "tests"),
                             ("files", body.files, "files"), ("triggers", body.triggers, "triggers")):  # fmt: skip
        total = len(match.get(what) or [])
        if body.status == "accepted" and kept is not None and any(not 0 <= i < total for i in kept):
            raise InvalidInput(f"the proposal has {total} {noun}; keep indices from 0 to {total - 1}")


def _decide(match: dict[str, Any], body: ProposalDecision, user: CurrentUser) -> None:
    _check_indices(match, body)
    match["status"] = body.status
    match["decided_by"], match["decided_at"] = user.id, datetime.now(UTC).isoformat()  # a version credits it
    if body.status == "accepted" and body.commands is not None:  # partly accepted: what was kept, for the record
        match["accepted_commands"] = sorted(set(body.commands))
    if body.status == "accepted" and body.files is not None:
        match["accepted_files"] = sorted({f["path"] for i, f in enumerate(match.get("files") or []) if i in body.files})


def _kept(match: dict[str, Any], body: ProposalDecision) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The tests and files the person kept."""
    _check_indices(match, body)
    tests = [t for i, t in enumerate(match.get("tests") or []) if body.tests is None or i in body.tests]
    files = [f for i, f in enumerate(match.get("files") or []) if body.files is None or i in body.files]
    return tests, files


async def _check_subset(
    svc: WorkflowService, project_id: str, current: Workflow, commands: list[dict[str, Any]], subset: Workflow
) -> None:
    """The ticked changes must not leave the draft with errors the whole proposal would not have."""

    def key(d: Any) -> tuple[Any, ...]:
        return d.code, d.node_id, d.edge_id, d.message

    try:
        whole, _ = apply_batch(current, parse_commands(commands))
        expected = {key(d) for d in await svc._validate(whole, project_id) if d.severity == "error"}
    except (CommandError, ValueError):  # the whole proposal no longer applies: judge the part on its own
        expected = {key(d) for d in await svc._validate(current, project_id) if d.severity == "error"}
    new = [d for d in await svc._validate(subset, project_id) if d.severity == "error" and key(d) not in expected]
    if new:
        listed = "; ".join(f"{d.code} {d.message}" for d in new[:3])
        raise InvalidInput(
            f"without the changes you left out the workflow would have {len(new)} new problem"
            f"{'s' if len(new) > 1 else ''}: {listed}. Tick the changes these need, or accept them all"
        )


def _may_accept(user: CurrentUser, tests: list[dict[str, Any]], files: list[dict[str, Any]]) -> None:
    """Accepting code and tests needs what writing them by hand needs."""
    if files:
        also(user, "code.edit", "also.copilotFiles")
    if tests:
        also(user, "eval.manage", "also.copilotTests")


async def _check_files(request: Request, session: AsyncSession, wf_id: str, files: list[dict[str, Any]]) -> None:
    """Every file can be written, and none changed since the Copilot read it (those edits would be lost)."""
    if not files:
        return
    row = await WorkflowRepo(session).require(wf_id)
    ws = request.app.state.projects.workspace(row.project_id)
    for f in files:  # every file is checked before any is written
        await _off_loop(ws, lambda f=f: ws.check(f["path"], f["content"]))
    if changed := [f["path"] for f in files if "before" in f and await _current(ws, f["path"]) != f["before"]]:
        raise Conflict(
            f"{', '.join(changed)} changed since the proposal; ask the Copilot again so it starts from the "
            "current version"
        )


async def _write_files(
    request: Request,
    session: AsyncSession,
    wf_id: str,
    match: dict[str, Any],
    files: list[dict[str, Any]],
    user: CurrentUser,
) -> Callable[[], Awaitable[None]]:
    """One commit per file, credited to the person who accepted. A write that fails puts back the files already
    written (as the proposal found them), so nothing is half done. Returns what puts them all back, for a failure
    after the writes (saving the draft)."""
    written: list[dict[str, Any]] = []

    async def undo() -> None:
        for f in reversed(written):
            with contextlib.suppress(Exception):
                if f.get("before") is None:
                    await _off_loop(ws, lambda f=f: ws.delete(f["path"]))
                else:
                    await _off_loop(ws, lambda f=f: ws.write(f["path"], f["before"], f"Copilot: undo {f['path']}"))
        written.clear()

    if not files:
        return undo
    row = await WorkflowRepo(session).require(wf_id)
    ws = request.app.state.projects.workspace(row.project_id)
    who = user.email or user.id
    try:
        for f in files:
            message = f"Copilot: {match.get('summary') or 'change'} ({f['path']}, accepted by {who})"[:300]
            await _off_loop(ws, lambda f=f, message=message: ws.write(f["path"], f["content"], message))
            written.append(f)
    except Exception:
        await undo()
        raise
    return undo


async def _save_extras(
    session: AsyncSession,
    wf_id: str,
    match: dict[str, Any],
    tests: list[dict[str, Any]],
    notes: bool,
    user: CurrentUser,
) -> None:
    """The accepted proposal's tests (as test cases) and notes (into the project's Copilot notes), not committed."""
    for t in tests:  # as TestCaseService.add, which commits: these are saved with the rest of the accept
        session.add(TestCase(
            id=new_id("tc"), workflow_id=wf_id, name=t["name"], input=t["input"], context=None,
            mocks=t.get("mocks") or {}, pins={},
            expect=Expect.model_validate(t.get("expect") or {}).model_dump(mode="json"), created_by=user.id,
        ))  # fmt: skip
    if notes and (added := match.get("notes")):
        row = await WorkflowRepo(session).require(wf_id)
        project = await ProjectRepo(session).require(row.project_id, lock=True)
        cs = copilot_settings.load(project.settings)
        merged = "\n".join([cs.notes, *(f"- {n}" for n in added)]).strip()[-4000:]
        project.settings = {
            **(project.settings or {}),
            "copilot": {**cs.model_dump(exclude_none=True), "notes": merged},
        }


async def _save_triggers(
    request: Request, session: AsyncSession, wf_id: str, match: dict[str, Any], keep: list[int] | None
) -> None:
    """The accepted proposal's triggers, made as the Triggers page makes them (checked again: an app may have gone
    since) but switched off, not committed. The person turns them on; that is audited on its own."""
    triggers = TriggerService(session, request.app.state.keyring)
    made = []
    for i, t in enumerate(match.get("triggers") or []):
        if keep is None or i in keep:
            body = TriggerIn(kind=t["kind"], config=t["config"])
            trig, _ = await triggers.create(wf_id, body, enabled=False, commit=False)
            made.append(trig.id)
    if made:
        audit.note(request, triggers=made)


@router.delete("/workflows/{wf_id}/copilot", status_code=204)
async def new_chat(
    wf_id: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> Response:
    """Start over: the open conversation is archived (listed under the person's conversations), or dropped when it
    has no messages."""
    conv = await _conversation(session, wf_id, user.id, lock=True)
    if conv is not None:
        if (until := _aware(conv.busy_until)) is not None and until > datetime.now(UTC):
            raise Conflict("the Copilot is still answering; stop it first")
        if conv.messages:
            conv.archived_at = datetime.now(UTC)
        else:
            await session.delete(conv)
        await session.commit()
    return Response(status_code=204)


class CopilotThreadOut(BaseModel):
    id: str
    title: str | None
    messages: int
    open: bool = Field(description="the conversation the panel shows; the others are archived")
    created_at: datetime
    updated_at: datetime


async def _thread(session: AsyncSession, wf_id: str, user_id: str, conv_id: str) -> CopilotConversation:
    row = await session.get(CopilotConversation, conv_id, with_for_update=True)
    if row is None or row.workflow_id != wf_id or row.user_id != user_id:
        raise NotFound(f"conversation '{conv_id}' not found")
    return row


@router.get("/workflows/{wf_id}/copilot/threads", response_model=list[CopilotThreadOut])
async def list_threads(
    wf_id: str,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(),
) -> list[CopilotThreadOut]:
    """The person's Copilot conversations about this workflow, newest first."""
    q = select(CopilotConversation).where(
        CopilotConversation.workflow_id == wf_id, CopilotConversation.user_id == user.id
    )
    rows = await pages.read(session, q, CopilotConversation.id, CopilotConversation.updated_at, newest=True)
    return [
        CopilotThreadOut(
            id=r.id,
            title=r.title,
            messages=len(r.messages or []),
            open=r.archived_at is None,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r, _ in rows
    ]


@router.post("/workflows/{wf_id}/copilot/threads/{conv_id}/open", status_code=204)
async def open_thread(
    wf_id: str, conv_id: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> Response:
    """Reopen an archived conversation; the open one is archived (or dropped when empty)."""
    target = await _thread(session, wf_id, user.id, conv_id)
    current = await _conversation(session, wf_id, user.id, lock=True)
    if current is not None and current.id != target.id:
        if (until := _aware(current.busy_until)) is not None and until > datetime.now(UTC):
            raise Conflict("the Copilot is still answering; stop it first")
        if current.messages:
            current.archived_at = datetime.now(UTC)
        else:
            await session.delete(current)
        await session.flush()
    target.archived_at = None
    await session.commit()
    return Response(status_code=204)


class ChatModelIn(BaseModel):
    model: str | None = Field(
        None, pattern=r"^[a-z0-9_\-]+:.+$", description="provider:model for this conversation; null: the project's"
    )


async def _ready_models(
    request: Request,
    project_id: str,
    project_settings: dict[str, Any],
    cs: CopilotSettings,
    wf: Workflow,
    registry: Registry,
    policies: list[Policy],
    lists: AllowLists | None = None,
) -> list[ModelOption]:
    """The models set up to answer here (`model_choices`), with the Copilot's own and the workflow's among them, that
    pass the Copilot's checks (tool calling, local-only, policies, the organisation's approved models)."""
    default = (project_settings.get("default_model") or {}).get("model")
    configured = [m for m in (cs.model, cs.ask_model, default) if m] + [
        str(r.config["model"])
        for r in wf.resources
        if r.type == "model.chat" and isinstance(r.config.get("model"), str)
    ]

    def base_url(model: str) -> Any:
        return copilot_settings.endpoint_for(model, cs, project_settings).get("base_url")

    ready = await ready_chat_models(
        request, project_id, project_settings, registry, configured, lambda pid: base_url(f"{pid}:-")
    )
    options = []
    for option in ready:
        url = base_url(option.id)
        try:
            copilot_settings.check_model(
                option.id, cs, policies, registry, url if isinstance(url, str) else None, lists
            )
        except InvalidInput:
            continue
        options.append(option)
    return options


@router.get("/workflows/{wf_id}/copilot/models", response_model=list[ModelOption])
async def chat_models(
    wf_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> list[ModelOption]:
    """The models the conversation can switch to (PLAN §2.3): only those set up to answer here, so the menu does not
    offer a model that would fail for want of a key or a running server."""
    svc = _service(request, session, settings)
    view = await svc.get(wf_id)
    project_id = view.row.project_id
    project = await ProjectRepo(session).require(project_id)
    registry = await svc.org_registry(project_id) or default_registry()
    return await _ready_models(
        request, project_id, project.settings or {}, copilot_settings.load(project.settings), view.workflow,
        registry, await svc.policies(project_id), await svc.allow_lists(project_id),
    )  # fmt: skip


@router.put("/workflows/{wf_id}/copilot/model", response_model=ModelInfoOut)
async def choose_chat_model(
    wf_id: str,
    body: ChatModelIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> ModelInfoOut:
    """Switch the model of the open conversation (PLAN §2.3). It must pass the project's model policies and privacy
    setting; "New chat" goes back to the project's."""
    svc = _service(request, session, settings)
    view = await svc.get(wf_id)
    project = await ProjectRepo(session).require(view.row.project_id)
    cs = copilot_settings.load(project.settings)
    chosen = await _model(svc, view, project.settings or {}, cs, override=body.model)  # 422 when not allowed
    conv = await _conversation(session, wf_id, user.id, lock=True)
    if conv is None:
        conv = CopilotConversation(id=new_id("cpc"), workflow_id=wf_id, user_id=user.id, messages=[], proposals=[])
        conv.usage = {}
        session.add(conv)
    conv.model = body.model
    await session.commit()
    return ModelInfoOut(model=chosen.model, origin=chosen.origin)


class CopilotThreadPatch(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@router.patch("/workflows/{wf_id}/copilot/threads/{conv_id}", response_model=CopilotThreadOut)
async def rename_thread(
    wf_id: str,
    conv_id: str,
    body: CopilotThreadPatch,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> CopilotThreadOut:
    row = await _thread(session, wf_id, user.id, conv_id)
    row.title = body.title.strip()
    await session.commit()
    await session.refresh(row)  # updated_at comes from the database
    return CopilotThreadOut(id=row.id, title=row.title, messages=len(row.messages or []), open=row.archived_at is None,
                     created_at=row.created_at, updated_at=row.updated_at)  # fmt: skip


@router.delete("/workflows/{wf_id}/copilot/threads/{conv_id}", status_code=204)
async def delete_thread(
    wf_id: str, conv_id: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> Response:
    row = await _thread(session, wf_id, user.id, conv_id)
    if (until := _aware(row.busy_until)) is not None and until > datetime.now(UTC):
        raise Conflict("the Copilot is still answering; stop it first")
    await session.delete(row)
    await session.commit()
    return Response(status_code=204)


@router.get("/projects/{project_id}/copilot-settings", response_model=SettingsOut)
async def get_copilot_settings(project_id: str, session: AsyncSession = Depends(get_session)) -> SettingsOut:
    project = await ProjectRepo(session).require(project_id)
    cs = copilot_settings.load(project.settings)
    resolved = None
    if cs.source == "separate" and cs.model:
        resolved = ModelInfoOut(model=cs.model, origin="Copilot settings")
    elif default := (project.settings or {}).get("default_model"):
        resolved = ModelInfoOut(model=default.get("model"), origin="project default")
    return SettingsOut(**cs.model_dump(), resolved=resolved)


@router.put("/projects/{project_id}/copilot-settings", response_model=SettingsOut)
async def put_copilot_settings(
    project_id: str,
    body: CopilotSettings,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> SettingsOut:
    """Turn the Copilot on or off, pick its model (the project's or a separate one) and its token limit. Fields left
    out keep their saved value (an explicit null clears one), so a client that does not know a field cannot erase it."""
    project = await ProjectRepo(session).require(project_id, lock=True)
    saved = copilot_settings.load(project.settings).model_dump()
    body = CopilotSettings.model_validate({**saved, **body.model_dump(include=body.model_fields_set)})
    if body.source == "separate" and not body.model:
        raise InvalidInput("choose the Copilot's model, or use the workflow's model")
    chosen = [m for m in (body.model if body.source == "separate" else None, body.ask_model) if m]
    if chosen:  # the question model too: a bad one would only fail later, on every question
        svc = WorkflowService(session, settings, request.app.state.projects.registry)
        registry = await svc.org_registry(project_id) or default_registry()
        policies, lists = await svc.policies(project_id), await svc.allow_lists(project_id)
        for m in chosen:
            copilot_settings.check_model(m, body, policies, registry, body.base_url if m == body.model else None, lists)
    project.settings = {**(project.settings or {}), "copilot": body.model_dump(exclude_none=True)}
    await session.commit()
    return await get_copilot_settings(project_id, session)


# ------------------------------------------------------------------ code help (S17) ----
CODE_KINDS = {
    "scripts": "a Script step: `def run(state: dict) -> dict` (or async) that reads workflow fields with "
    "`state.get(...)` and returns only the fields to update; an optional second parameter `runtime` gives the "
    "LangGraph runtime",
    "tools": "a tool the AI can call: a function decorated with `@tool` from `langchain_core.tools`, with typed "
    "arguments and a docstring the model reads to decide when to call it; it returns a string or JSON-able value",
    "nodes": "a custom block: a function `(state: dict, cfg: dict) -> dict` decorated with "
    "`@canvas_node(name='acme.my_block', label=..., writes=[...])` from `agentcanvas.sdk`",
    "events": "an event handler: `@on('type', filter=..., dedup_key=...)` from `agentcanvas.sdk` on "
    "`def handler(event, act)`, which may call `act.start_workflow(name, input=..., environment='prod')` "
    "(without `environment` the draft runs, which release rules refuse)",
}
CODE_SYSTEM = """You help a beginner write Python code for AgentCanvas, a visual agent-workflow builder.
The file is {path}. It is {kind}.
Secrets come from `agentcanvas.sdk.secret("NAME")`, never from literals. Keep code short, plain and commented
where a beginner would wonder why. Use only the standard library and packages the file already imports, unless asked.
Answer in two parts: first a few plain sentences for the person; then, unless you are only explaining, the WHOLE
updated file in one ```python fenced block (nothing after it). Never include more than one code block."""
FENCE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)


class CodeHelpIn(BaseModel):
    action: Literal["write", "explain", "fix"]
    path: str = Field(min_length=1, max_length=500)
    content: str = Field("", max_length=200_000, description="the file as it is in the editor, unsaved edits included")
    selection: str | None = Field(None, max_length=50_000, description="the selected lines, when any")
    instruction: str = Field("", max_length=4000, description="what to write, or what to change")
    problems: list[str] = Field(default_factory=list, max_length=50, description="ruff findings shown for the file")


class CodeHelpOut(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)  # every field is sent

    text: str = Field(description="the Copilot's explanation, in plain words")
    code: str | None = Field(None, description="the whole proposed file, to show as a diff; never saved here")
    model: str
    usage: dict[str, int] = Field(default_factory=dict)


def _kind(path: str) -> str:
    parts = path.strip("/").split("/")
    folder = parts[2] if parts[0] == "flows" and len(parts) > 3 else parts[0]
    return CODE_KINDS.get(folder, "a helper module other workspace code imports")


def code_prompt(body: CodeHelpIn) -> list[dict[str, Any]]:
    """The model's messages for one code-help request (pure, so it is testable without a model)."""
    task = {
        "write": f"Write or extend the code as asked: {body.instruction or 'a useful starting point for this file'}",
        "explain": "Explain what this code does, step by step, for a beginner. Do not change it; no code block.",
        "fix": "Fix the problems below (and any bug you are sure of), changing as little as possible."
        + (f" Also: {body.instruction}" if body.instruction else ""),
    }[body.action]
    parts = [task, f"Current file `{body.path}`:\n```python\n{body.content}\n```"]
    if body.selection:
        parts.append(f"Focus on this selected part:\n```python\n{body.selection}\n```")
    if body.problems:
        parts.append("Problems the linter reports:\n" + "\n".join(f"- {p}" for p in body.problems))
    system = CODE_SYSTEM.format(path=body.path, kind=_kind(body.path))
    return [{"role": "system", "content": system, "cache": True}, {"role": "user", "content": "\n\n".join(parts)}]


def split_reply(content: str, action: str) -> tuple[str, str | None]:
    """(explanation, whole proposed file or None) from the model's answer."""
    blocks = FENCE.findall(content)
    if action == "explain" or not blocks:
        return content.strip(), None
    code = blocks[-1]
    text = FENCE.sub("", content).strip()
    return text or "Here is the updated file.", code if code.endswith("\n") else code + "\n"


@router.post("/workflows/{wf_id}/copilot/code", response_model=CodeHelpOut)
async def code_help(
    wf_id: str,
    body: CodeHelpIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> CodeHelpOut:
    """Copilot help in the code editor (S17): write code from a description, explain it, or fix it. The answer is a
    proposal the editor shows as a diff; nothing is written to the workspace here."""
    if body.action != "explain" and not user.can("code.edit"):
        raise Forbidden("only builders can have the Copilot write code; Explain works for every role")
    svc = _service(request, session, settings)
    view = await svc.get(wf_id)
    project = await ProjectRepo(session).require(view.row.project_id)
    cs = copilot_settings.load(project.settings)
    if not cs.enabled:
        raise Forbidden("the Copilot is switched off for this project")
    caps = request.app.state.spend_caps
    await caps.refuse(view.row.project_id)
    model = await _model(svc, view, project.settings or {}, cs, "ask" if body.action == "explain" else "build")
    registry = svc.registry(view.row.project_id) or default_registry()
    model = sized(model, registry)  # Ollama: the whole window
    limit, local = copilot_service.call_limit(model, registry), copilot_service.is_local(model, registry)
    overlay = await _pricing(request, svc, view.row.project_id, model.model)
    factory = getattr(request.app.state, "resources_factory", None)
    resources = (
        factory(f"copilot-code:{wf_id}", view.workflow)
        if factory
        else request.app.state.projects.for_workflow(view.workflow)
    )
    usage: dict[str, int] = {}
    try:
        with use_models(overlay):
            reply = await asyncio.wait_for(
                request.app.state.models.chat(
                    resources, model.model, code_prompt(body), [], usage=usage, config=model.config
                ),
                limit,
            )
    except TimeoutError as exc:  # a model that never answers no longer holds the request (and a worker) for ever
        raise InvalidInput(copilot_service.late(limit, local)) from exc
    except Exception as exc:
        raise InvalidInput(safe_failure(exc, where="code_help", model=model.model)) from exc
    finally:  # a failed call may have used tokens too
        if usage:
            cost = usage_cost(model.model, usage, overlay)
            await caps.record(view.row.project_id, "copilot", cost, usage.get("input_tokens", 0),
                              usage.get("output_tokens", 0))  # fmt: skip
    text, code = split_reply(str(reply.get("content") or ""), body.action)
    return CodeHelpOut(text=text, code=code, model=model.model, usage=tokens_of(usage))


# ------------------------------------------------------------- F-11: Ask about runs ----
ASKS_PER_MINUTE = 10  # questions one person asks the Runs page's Ask box, on every server together


class RunAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000, description='e.g. "failed runs about refunds last week"')
    workflow_id: str | None = Field(None, description="keep the searches to this workflow (the page's filter)")


class RunAskOut(BaseModel):
    answer: str = Field(description="the Copilot's answer in a few sentences; empty when `error` says why")
    runs: list[FoundRun] = Field(description="the runs its searches returned, in the order they were found")
    searches: list[dict[str, Any]] = Field(description="each search's filters and how many runs matched them")
    error: str | None = None
    model: str
    usage: dict[str, int]
    cost_usd: float | None = Field(None, description="what the answer cost, where the model's price is known")


@router.post("/projects/{project_id}/runs/ask", response_model=RunAskOut)
async def ask_about_runs(
    project_id: str,
    body: RunAskIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> RunAskOut:
    """Ask the Copilot about the project's runs (the Runs page's Ask box): it searches them with `search_runs` only
    and answers in a few sentences, with the runs it found. Nothing is kept. Counts against the spending caps."""
    project = await ProjectRepo(session).require(project_id)
    cs = copilot_settings.load(project.settings)
    if not cs.enabled:
        raise Forbidden("the Copilot is switched off for this project")
    workflow: tuple[str, str] | None = None
    if body.workflow_id:
        row = await session.get(WorkflowRow, body.workflow_id)
        if row is None or row.project_id != project_id:
            raise NotFound(f"workflow '{body.workflow_id}' not found")
        workflow = (row.id, row.name)
    await request.app.state.ratelimit.hit((f"runs-ask:{user.id}", ASKS_PER_MINUTE))
    caps = request.app.state.spend_caps
    await caps.refuse(project_id)
    svc = _service(request, session, settings)
    registry = await svc.org_registry(project_id) or default_registry()
    stand_in = Workflow(id=f"wf_runs_{project_id}", name="Runs")  # no workflow is open: the project's model decides
    try:
        model = copilot_settings.resolve(
            cs, project.settings or {}, stand_in, registry, await svc.policies(project_id), "ask",
            lists=await svc.allow_lists(project_id),
        )  # fmt: skip
    except InvalidInput as exc:
        if "needs a model" not in str(exc):
            raise
        raise InvalidInput(
            "the Copilot needs a model: finish first-run setup or choose one in the project's Copilot settings"
        ) from None
    model = sized(model, registry)  # Ollama: the whole window
    overlay = await _pricing(request, svc, project_id, model.model)
    await session.commit()  # no transaction held open while the model answers
    factory = getattr(request.app.state, "resources_factory", None)
    resources = (
        factory(f"copilot-runs:{project_id}", stand_in) if factory else request.app.state.projects.resources(project_id)
    )
    finder = RunFinder(request.app.state.run_search, project_id)
    usage: dict[str, int] = {}
    try:
        with use_models(overlay):
            out = await ask_runs(
                request.app.state.models, resources, model, finder, body.question.strip(), usage=usage,
                token_cap=cs.token_cap, workflow=workflow, timeout=copilot_service.call_limit(model, registry),
                local=copilot_service.is_local(model, registry),
            )  # fmt: skip
    finally:  # a failed call may have used tokens too
        cost = usage_cost(model.model, usage, overlay) if usage else None
        if usage:
            await caps.record(project_id, "copilot", cost, usage.get("input_tokens", 0),
                              usage.get("output_tokens", 0))  # fmt: skip
    return RunAskOut(
        answer=out["answer"], runs=[FoundRun.model_validate(r) for r in finder.found[:50]], searches=out["searches"],
        error=out["error"], model=model.model, usage=tokens_of(usage), cost_usd=cost,
    )  # fmt: skip
