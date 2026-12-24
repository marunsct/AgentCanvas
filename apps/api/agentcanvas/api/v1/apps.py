"""Apps (HELP-6): a published deployment as a form or a chat for the organisation's own people.

Builders set a deployment's app under `/v1/deployments/{dep_id}/app`. Members, the run-only `user` role included,
find the apps in the gallery (`GET /v1/apps`) and run them under `/v1/apps/{app_id}/...`: every route there needs only
`apps.use` (`security/permissions.py`), so that prefix holds nothing but running an app and reading one's own runs of
it. See `services/apps.py` for who finds which app and what a person sees.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session, project_access
from agentcanvas.api.v1.deployments import _continue_on, count_call, own_run, own_thread
from agentcanvas.api.v1.files import FileOut, file_out, file_service, read_upload, serve
from agentcanvas.api.v1.protocols import _pending, answer_value
from agentcanvas.api.v1.runs import SSE_HEADERS, _context
from agentcanvas.db.models import DeploymentApp, Run, Thread
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.observability import counted_stream
from agentcanvas.runtime import streaming
from agentcanvas.runtime.runner import RunHandle
from agentcanvas.runtime.types import ResumeSpec
from agentcanvas.services import approvers, enduser_limits, rollout
from agentcanvas.services.apps import (
    AppService,
    AppSettingsIn,
    FormShape,
    Found,
    LayoutItem,
    ResultItem,
    end_user,
    file_ids,
    files_mark,
    form_input,
    form_shape,
    outputs,
    pinned,
    result_of,
)
from agentcanvas.services.deployments import DeploymentService
from agentcanvas.services.disclosure import AI_HEADER
from agentcanvas.services.files import FileService, ref_of
from agentcanvas.services.run_results import ResultRepo
from agentcanvas.services.share import (
    InputShape,
    answer_text,
    input_shape,
    question_of,
    run_input,
    text_inputs,
)

log = get_logger(__name__)
router = APIRouter(tags=["apps"])
# The runs and conversations under /apps are named `app_run_id` and `app_thread_id`, not `run_id` and `thread_id`:
# those would make `api/deps.org_scope` ask whether the caller sees the run's project, and an app for the whole
# organisation of a private project would then be refused to the people it is for. `AppService.open` and `own_run`
# / `own_thread` (the caller's own runs of this app) are the checks here.

APPROVAL_WAIT = "This needs approval before it can continue: find the result under Your runs once it is decided."
WAIT_NOTE = "This app waits before it goes on, and finishes on its own later: find the result under Your runs."
SORRY = "Something went wrong while this ran. Please try again, or tell the people who built the app."
GUARD_BLOCKED = "The result was withheld by your organisation's safety rules."
RESTARTED = "The service restarted while this ran; please run it again."


# ------------------------------------------------------------------------------------- builders ----
class AppSettingsOut(BaseModel):
    deployment_id: str
    environment: str
    enabled: bool
    title: str = Field(description="the gallery's name for it (the workflow's name until one is set)")
    description: str
    icon: str
    category: str
    mode: str = Field(description="form: a form and its result; chat: a conversation")
    audience: str = Field(description="org: every member; project: the project's members; link: who has the address")
    output_layout: list[LayoutItem]
    submit_label: str
    path: str = Field(description="the app's page, relative to the web app")
    outputs: list[str] = Field(description="the output fields a result may show")
    can_chat: bool = Field(description="the workflow has a text input a chat message could go to")
    form: FormShape = Field(description="the form people fill in, as the published version asks for it")
    updated_at: datetime | None = None


def _settings_out(app: DeploymentApp | None, dep: Any, wf: Workflow) -> AppSettingsOut:
    app = app or DeploymentApp(deployment_id=dep.id, enabled=False, output_layout=[])
    return AppSettingsOut(
        deployment_id=dep.id, environment=dep.environment, enabled=bool(app.enabled), title=app.title or wf.name,
        description=app.description or "", icon=app.icon or "", category=app.category or "", mode=app.mode or "form",
        audience=app.audience or "org",
        output_layout=[LayoutItem.model_validate(i) for i in app.output_layout or [] if isinstance(i, dict)],
        submit_label=app.submit_label or "", path=f"/apps/{dep.id}", outputs=outputs(wf),
        can_chat=bool(text_inputs(wf)), form=form_shape(wf), updated_at=app.updated_at,
    )  # fmt: skip


@router.get("/deployments/{dep_id}/app", response_model=AppSettingsOut)
async def get_app(dep_id: str, session: AsyncSession = Depends(get_session)) -> AppSettingsOut:
    """The deployment's app settings (an app starts switched off; reading them creates nothing)."""
    dep = await DeploymentService(session).require(dep_id)
    return _settings_out(await AppService(session).settings(dep_id), dep, await pinned(session, dep))


@router.put("/deployments/{dep_id}/app", response_model=AppSettingsOut)
async def put_app(
    dep_id: str,
    body: AppSettingsIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> AppSettingsOut:
    """Switch the deployment's app on or off and set how it shows in the gallery, who finds it, whether it is a form
    or a chat, and how its result shows."""
    dep = await DeploymentService(session).require(dep_id)
    wf = await pinned(session, dep)
    if body.enabled is not None or body.audience is not None:
        note(request, enabled=body.enabled, audience=body.audience)  # the audit log keeps who could find it
    app = await AppService(session).update(dep, wf, body, user.id)
    return _settings_out(app, dep, wf)


# ------------------------------------------------------------------------------------- members ----
class AppCard(BaseModel):
    id: str
    title: str
    description: str
    icon: str
    category: str
    mode: str
    environment: str = Field(description="the deployment's environment (prod, staging…)")


class AppInfo(AppCard):
    submit_label: str
    form: FormShape
    chat: InputShape | None = Field(default=None, description="a chat app: the input each message goes to")
    output_layout: list[LayoutItem]
    ai_notice: str = Field(description="always shown: tells people they are using an AI")


async def _open(request: Request, session: AsyncSession, user: CurrentUser, app_id: str) -> Found:
    access = await project_access(request, session, user)
    return await AppService(session).open(app_id, user.org_id, access, user.token_projects)


def _card(app: DeploymentApp, dep: Any, name: str) -> dict[str, Any]:
    return {
        "id": dep.id, "title": app.title or name, "description": app.description or "", "icon": app.icon or "",
        "category": app.category or "", "mode": app.mode or "form", "environment": dep.environment,
    }  # fmt: skip


@router.get("/apps", response_model=list[AppCard])
async def list_apps(
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(),
) -> list[AppCard]:
    """The apps shared with you: those of your organisation for everyone, and those of the projects you see."""
    access = await project_access(request, session, user)
    found = await AppService(session).gallery(user.org_id, access, user.token_projects)
    return [AppCard(**_card(app, dep, name)) for app, dep, _, name in pages.window(found, lambda f: f[1].id)]


@router.get("/apps/{app_id}", response_model=AppInfo)
async def get_app_info(
    app_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> AppInfo:
    """What an app's page shows before it runs: its form (or chat), and how its result shows. Nothing of the
    workflow's steps."""
    f = await _open(request, session, user, app_id)
    chat = input_shape(f.wf, None) if f.app.mode == "chat" else None
    return AppInfo(
        **_card(f.app, f.dep, f.wf.name), submit_label=f.app.submit_label or "", form=form_shape(f.wf), chat=chat,
        output_layout=[LayoutItem.model_validate(i) for i in f.app.output_layout or [] if isinstance(i, dict)],
        ai_notice=i18n.t("share.aiNoticeInternal", await _locale(request, session, user)),
    )  # fmt: skip


async def _locale(request: Request, session: AsyncSession, user: CurrentUser) -> str:
    return await i18n.for_person(
        session, request.app.state.settings, user.id, user.org_id, request.headers.get("accept-language")
    )


class AppRunIn(BaseModel):
    input: dict[str, Any] = Field(default_factory=dict, description="a form app: the form's values")
    message: str | None = Field(default=None, max_length=20_000, description="a chat app: the message")
    thread_id: str | None = Field(
        default=None, max_length=200, description="a chat app: continue one of your conversations"
    )
    files: list[str] = Field(default_factory=list, max_length=10, description="ids of files you uploaded to this app")


class AppResumeIn(BaseModel):
    interrupt_id: str | None = Field(default=None, max_length=200, description="the question this answers")
    text: str = Field(max_length=20_000, description="the answer")


async def _attached(session: AsyncSession, f: Found, user: CurrentUser, ids: list[str]) -> dict[str, Any]:
    """The run input for the files the person attached (their own uploads to this app)."""
    if not ids:
        return {}
    shape = form_shape(f.wf).attachments
    if shape is None:
        raise InvalidInput("this app does not take files")
    if len(set(ids)) != len(ids) or (len(ids) > 1 and not shape.multiple):
        raise InvalidInput("this app takes one file at a time" if not shape.multiple else "a file twice")
    rows = await FileService(session).of_visitor(f.dep.id, files_mark(user.id), ids)
    refs = [ref_of(r) for r in rows]
    return {shape.field: refs if shape.multiple else refs[0]}


def _finished(ev: dict[str, Any], f: Found, wf: Workflow, written: list[str]) -> dict[str, Any]:
    """RUN_FINISHED as a person running the app sees it: the result the builder chose, the answer, and the questions
    the run asks them (approvals and waits are not theirs: they are told so)."""
    paused = ev.get("interrupts") or []
    questions = [
        {"id": i.get("id"), "question": question_of(i)} for i in paused if (i.get("kind") or "input") == "input"
    ]
    waiting = None
    if paused and not questions:
        waiting = "timer" if all(i.get("kind") == "timer" for i in paused) else "approval"
    output = ev.get("output")
    answer = answer_text(output, input_shape(wf, None)) if output else "".join(written)
    return {
        "type": "RUN_FINISHED", "runId": ev.get("runId"), "threadId": ev.get("threadId"),
        "status": "interrupted" if paused else (ev.get("status") or "success"),
        "result": [i.model_dump() for i in result_of(wf, f.app.output_layout, output)] if not paused else [],
        "answer": "" if paused else answer, "questions": questions, "waiting": waiting,
        "note": WAIT_NOTE if waiting == "timer" else APPROVAL_WAIT if waiting else None,
        "generated_by": {"kind": "ai"},
    }  # fmt: skip


def _events(h: RunHandle, runner: Any, f: Found, wf: Workflow) -> AsyncIterator[str]:
    """The run's stream as the person sees it: that it started, how many steps it took so far, the answer as the
    steps that finish the run write it (none when a safety check covers the answer), then its result."""
    streamed = streaming.answer_steps(wf, h)
    written: list[str] = []

    async def gen() -> AsyncIterator[str]:
        def sse(ev: dict[str, Any]) -> str:
            return f"data: {json.dumps(ev, default=str)}\n\n"

        steps = 0
        yield sse({"type": "RUN_STARTED", "runId": h.run_id, "threadId": h.thread_id})
        async for ev in runner.subscribe(h.run_id):
            kind = ev.get("type")
            if kind == "STEP_STARTED":
                steps += 1
                yield sse({"type": "PROGRESS", "steps": steps})
            elif (
                kind == "TEXT_MESSAGE_CONTENT"
                and isinstance(ev.get("delta"), str)
                and ev.get("canvas_node_id") in (streamed)
            ):
                written.append(ev["delta"])
                yield sse({"type": "TEXT_MESSAGE_CONTENT", "delta": ev["delta"]})
            elif kind == "RUN_FINISHED":
                yield sse(_finished({**ev, "runId": h.run_id, "threadId": h.thread_id}, f, wf, written))
            elif kind == "RUN_ERROR":
                code = ev.get("code")
                message = RESTARTED if code == "redeploy" else GUARD_BLOCKED if code == "guard_blocked" else SORRY
                yield sse({"type": "RUN_ERROR", "runId": h.run_id, "message": message})

    return gen()


def _stream(request: Request, h: RunHandle, f: Found, wf: Workflow) -> Response:
    return StreamingResponse(
        counted_stream(_events(h, request.app.state.runner, f, wf)),
        media_type="text/event-stream",
        headers={**SSE_HEADERS, "x-run-id": h.run_id, "x-thread-id": h.thread_id, **AI_HEADER},
    )


@router.post("/apps/{app_id}/runs/stream")
async def app_run_stream(
    app_id: str,
    body: AppRunIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Run the app: a form's values (`input`), or a chat's message (`message`, `thread_id` to go on with one of your
    conversations), streaming what you see of it (SSE). The run checks the organisation's policies and holds, its
    guards, and the deployment's limits, yours included as its end user."""
    f = await _open(request, session, user, app_id)
    wf, version_id, me = f.wf, f.dep.version_id, end_user(f.dep.id, user.id)
    if not body.thread_id:  # a new conversation: a canary's share of them runs its candidate (AIQ-03)
        wf, version_id = await rollout.serve(session, f.dep, wf, me)
    attached = await _attached(session, f, user, body.files)
    if f.app.mode == "chat":
        if not (body.message or "").strip() and not attached:
            raise InvalidInput("write a message or attach a file")
        text = (body.message or "").strip() or "Please look at the attached file."
        payload = {**run_input(input_shape(wf, None), text), **attached}
    else:
        if body.thread_id:
            raise InvalidInput("a form app starts afresh every time: leave out thread_id")
        payload = {**form_input(wf, body.input), **attached}
    if body.thread_id:
        await own_thread(session, f.dep, body.thread_id, me)
        wf, version_id = await _continue_on(session, f.dep, wf, body.thread_id)
    await count_call(request, session, f.dep, wf)  # the deployment's and the project's rate limits
    await enduser_limits.check(request, session, f.dep, me)  # and each end user's (AIQ-09)
    note(request, app=f.dep.id)
    h = await request.app.state.runner.start(
        wf, thread_id=body.thread_id or new_id("th"), input=payload, context=_context(wf, {}, user),
        deployment_id=f.dep.id, version_id=version_id, origin="app", labels={"channel": "app"}, user_id=user.id,
        end_user=me, visitor_hash=files_mark(user.id),
    )  # fmt: skip
    await session.close()  # no connection held while the run works
    return _stream(request, h, f, wf)


@router.post("/apps/{app_id}/threads/{app_thread_id}/resume")
async def app_resume(
    app_id: str,
    app_thread_id: str,
    body: AppResumeIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Answer the question one of your runs of this app asks, streaming what follows (SSE). Approvals are not given
    here: they wait for the people who decide them (Inbox)."""
    f = await _open(request, session, user, app_id)
    me, thread_id = end_user(f.dep.id, user.id), app_thread_id
    await own_thread(session, f.dep, thread_id, me)
    pending = await _pending(request, session, thread_id, body.interrupt_id)
    if pending is None:
        raise InvalidInput("this run is not waiting for an answer")
    if (pending.get("kind") or "input") != "input":
        raise InvalidInput("this run waits for an approval or for its time to come, not for your answer")
    await enduser_limits.check(request, session, f.dep, me)
    iid = await approvers.check_pending(session, thread_id, body.interrupt_id, approvers.CALLER)
    wf, version_id = await _continue_on(session, f.dep, f.wf, thread_id)
    h = await request.app.state.runner.start(
        wf, thread_id=thread_id, resume=ResumeSpec(answer_value(pending, None, body.text, None), iid),
        deployment_id=f.dep.id, version_id=version_id, origin="app", labels={"channel": "app"}, user_id=user.id,
        decided_by=user.id,
    )  # fmt: skip
    await session.close()
    return _stream(request, h, f, wf)


@router.post("/apps/{app_id}/files", response_model=FileOut, status_code=201)
async def app_upload(
    app_id: str,
    request: Request,
    file: Annotated[UploadFile, File(description="an image, PDF, .docx or text file")],
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> FileOut:
    """Attach a file to the app's file input: only your own runs of this app may use it (its media types and the
    size limit are the input's)."""
    f = await _open(request, session, user, app_id)
    shape = form_shape(f.wf).attachments
    if shape is None:
        raise InvalidInput("this app does not take files")
    await count_call(request, session, f.dep, f.wf)
    files = file_service(request, session)
    row = await files.add(
        f.project_id, file.filename, await read_upload(file, files), source="app", deployment_id=f.dep.id,
        visitor_hash=files_mark(user.id), accept=shape.accept, created_by=user.id,
    )  # fmt: skip
    note(request, file=row.id, media_type=row.media_type, size=row.size)
    return file_out(row)


class AppRunOut(BaseModel):
    run_id: str
    thread_id: str
    title: str | None = Field(default=None, description="what the run was started with, shortened")
    status: str
    started_at: datetime
    ended_at: datetime | None = None


@router.get("/apps/{app_id}/runs", response_model=list[AppRunOut])
async def list_app_runs(
    app_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(50, 100),
) -> list[AppRunOut]:
    """Your own runs of this app, newest first: nobody else's."""
    f = await _open(request, session, user, app_id)
    last = (
        select(Run.thread_id, func.max(Run.started_at).label("at"))
        .join(Thread, Thread.id == Run.thread_id)
        .where(Thread.deployment_id == f.dep.id, Thread.end_user == end_user(f.dep.id, user.id))
        .group_by(Run.thread_id)
        .subquery()
    )
    q = (
        select(Run.id, Run.thread_id, Thread.title, Run.status, Run.started_at, Run.ended_at)
        .join(last, (last.c.thread_id == Run.thread_id) & (last.c.at == Run.started_at))
        .join(Thread, Thread.id == Run.thread_id)
    )
    # a run that is no longer its conversation's last is still a place in the list
    known = (
        select(Run.id)
        .join(Thread, Thread.id == Run.thread_id)
        .where(Thread.deployment_id == f.dep.id, Thread.end_user == end_user(f.dep.id, user.id))
    )
    return [
        AppRunOut(run_id=r.id, thread_id=r.thread_id, title=r.title, status=r.status, started_at=r.started_at,
                  ended_at=r.ended_at)
        for r in await pages.read(session, q, Run.id, Run.started_at, newest=True, known=known)
    ]  # fmt: skip


class AppResultOut(BaseModel):
    run_id: str
    thread_id: str
    status: str = Field(description="running, success, interrupted, error or cancelled")
    result: list[ResultItem] = Field(default_factory=list)
    answer: str = ""
    questions: list[dict[str, Any]] = Field(default_factory=list, description="what the run asks you: [{id, question}]")
    waiting: str | None = Field(default=None, description="approval or timer: it waits, not for you")
    note: str | None = None
    error: str | None = Field(
        default=None, description="what went wrong, in a sentence (details stay with the builders)"
    )


@router.get("/apps/{app_id}/runs/{app_run_id}", response_model=AppResultOut)
async def get_app_run(
    app_id: str,
    app_run_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> AppResultOut:
    """One of your runs of this app: running, its result, or what it waits for. Another person's is not found."""
    f, found = await _own_result(request, session, user, app_id, app_run_id)
    wf = await _version_of(session, f, found.thread_id)
    if found.status == "running":
        return AppResultOut(run_id=found.run_id, thread_id=found.thread_id, status="running")
    if found.status in ("error", "cancelled"):
        return AppResultOut(
            run_id=found.run_id, thread_id=found.thread_id, status=found.status,
            error=SORRY if found.status == "error" else "This run was stopped.",
        )  # fmt: skip
    ev = {"output": found.output, "interrupts": found.interrupts, "status": found.status}
    shown = _finished(ev, f, wf, [])
    return AppResultOut(
        run_id=found.run_id, thread_id=found.thread_id, status=shown["status"], result=shown["result"],
        answer=shown["answer"], questions=shown["questions"], waiting=shown["waiting"], note=shown["note"],
    )  # fmt: skip


async def _own_result(request: Request, session: AsyncSession, user: CurrentUser, app_id: str, run_id: str):
    f = await _open(request, session, user, app_id)
    await own_run(session, f.dep, run_id, end_user(f.dep.id, user.id))
    found = await ResultRepo(session, request.app.state.runner).of(run_id, f.dep.id)
    if found is None:
        raise NotFound(f"run '{run_id}' not found")
    return f, found


async def _version_of(session: AsyncSession, f: Found, thread_id: str) -> Workflow:
    """The workflow version the conversation ran on: its outputs are what its result can show."""
    wf, _ = await _continue_on(session, f.dep, f.wf, thread_id)
    return wf


@router.get(
    "/apps/{app_id}/runs/{app_run_id}/files/{file_id}",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
async def get_app_run_file(
    app_id: str,
    app_run_id: str,
    file_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """A file the result of one of your runs shows, as a download. Any other file is not found."""
    f, found = await _own_result(request, session, user, app_id, app_run_id)
    wf = await _version_of(session, f, found.thread_id)
    if found.status != "success" or file_id not in file_ids(result_of(wf, f.app.output_layout, found.output)):
        raise NotFound(f"file '{file_id}' not found")
    files = file_service(request, session)
    row = await files.get(f.project_id, file_id, with_data=True)
    return serve(row, await files.read(row))
