"""Prompt registry API (AIQ-10): a project's saved prompts, their versions and labels, diffs and where each is used.

Everyone in the project reads them; builders save versions and move labels. A block's prompt setting names one
(`Node.prompts`: name and label); test runs of the draft read the version the label points at, and saving a version
of the workflow or publishing it copies that text into the block first (`POST /workflows/{id}/prompts/sync` does it
on its own), so a published version never changes when a prompt does.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.workflows import service
from agentcanvas.db.models import AppUser, Prompt, PromptVersion
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.ir.commands import ReplaceNode
from agentcanvas.ir.models import PROMPT_LABEL, PROMPT_NAME
from agentcanvas.services import prompts
from agentcanvas.services.prompts import MAX_DESCRIPTION, MAX_LABELS, MAX_MESSAGE, MAX_TEXT, PromptService
from agentcanvas.services.workflows import WorkflowService, WorkflowView

router = APIRouter(tags=["prompts"])
BASE = "/projects/{project_id}/prompts"
NAME = Path(pattern=PROMPT_NAME.pattern, description="the prompt's name, e.g. support-triage")
LABEL = Path(pattern=PROMPT_LABEL.pattern, description="a label, e.g. production ('latest' is not one: it moves alone)")
Labels = list[str]


class PromptOut(BaseModel):
    name: str
    description: str
    latest: int = Field(description="the newest version's number (what the label 'latest' points at)")
    labels: dict[str, int] = Field(description="label -> the version it points at")
    updated_at: datetime


class PromptDetail(PromptOut):
    text: str = Field(description="the newest version's text")
    created_at: datetime


class PromptPage(BaseModel):
    items: list[PromptOut]
    next_cursor: str | None = None


class PromptIn(BaseModel):
    name: str = Field(pattern=PROMPT_NAME.pattern, description="lower case letters, digits, '-' and '_'")
    text: str = Field(min_length=1, max_length=MAX_TEXT, description="version 1's text: a template, like a block's")
    description: str = Field("", max_length=MAX_DESCRIPTION)
    message: str = Field("", max_length=MAX_MESSAGE, description="what this version is for")
    labels: Labels = Field(default_factory=list, max_length=MAX_LABELS, description="labels that point at it")


class PromptPatch(BaseModel):
    description: str = Field(max_length=MAX_DESCRIPTION)


class PromptVersionIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    message: str = Field("", max_length=MAX_MESSAGE, description="what changed")
    labels: Labels = Field(default_factory=list, max_length=MAX_LABELS, description="labels to move to it")


class PromptVersionOut(BaseModel):
    number: int
    text: str
    message: str
    labels: list[str] = Field(description="the labels that point at it now ('latest' included)")
    created_by: str | None
    created_at: datetime


class PromptVersionPage(BaseModel):
    items: list[PromptVersionOut]
    next_cursor: str | None = None


class PromptLabelIn(BaseModel):
    version: int = Field(ge=1, description="the version the label points at from now on")


class PromptDiffOut(BaseModel):
    a: int
    b: int
    lines: list[str] = Field(description="unified diff lines from version a to version b (empty: the same text)")


class PromptUsedBlock(BaseModel):
    node_id: str
    block: str = Field(description="the block's name (inside subflows: their names first, '/' between)")
    field: str
    label: str


class PromptUsedDraft(BaseModel):
    workflow_id: str
    workflow_name: str
    blocks: list[PromptUsedBlock]


class PromptUsedDeployment(BaseModel):
    deployment_id: str
    environment: str
    workflow_id: str
    workflow_name: str
    semver: str
    versions: list[int] = Field(description="the prompt's versions the published workflow version holds")


class PromptUsageOut(BaseModel):
    drafts: list[PromptUsedDraft] = Field(description="workflows whose draft names it: their test runs use it")
    deployments: list[PromptUsedDeployment] = Field(description="deployments running a version published with its text")


class PromptSyncOut(BaseModel):
    changed: list[str] = Field(description="the blocks whose text was brought up to date (top-level block ids)")
    version: int = Field(description="the draft's version after it (If-Match)")


def _out(row: Prompt) -> PromptOut:
    return PromptOut(name=row.name, description=row.description or "", latest=row.latest,
                     labels=dict(row.labels or {}), updated_at=row.updated_at)  # fmt: skip


def _version(row: Prompt, v: PromptVersion) -> PromptVersionOut:
    labels = sorted(k for k, n in (row.labels or {}).items() if n == v.number)
    if v.number == row.latest:
        labels = ["latest", *labels]
    return PromptVersionOut(number=v.number, text=v.text, message=v.message or "", labels=labels,
                            created_by=v.created_by, created_at=v.created_at)  # fmt: skip


async def _by(session: AsyncSession, user: CurrentUser) -> str | None:
    return user.id if await session.get(AppUser, user.id) else None  # a service account is no person


@router.get(BASE, response_model=PromptPage)
async def list_prompts(
    project_id: str,
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = paging.cursor_query(),
    session: AsyncSession = Depends(get_session),
) -> PromptPage:
    """The project's saved prompts, by name."""
    await ProjectRepo(session).require(project_id)
    await paging.check_cursor(session, cursor, Prompt.name == cursor, Prompt.project_id == project_id)
    rows = await PromptService(session).list(project_id, limit + 1, cursor)
    found, next_cursor = paging.page(rows, limit, lambda r: r.name)
    return PromptPage(items=[_out(r) for r in found], next_cursor=next_cursor)


@router.post(BASE, response_model=PromptDetail, status_code=201)
async def create_prompt(
    project_id: str,
    body: PromptIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> PromptDetail:
    """Save a new prompt with its first version."""
    await ProjectRepo(session).require(project_id)
    row, v = await PromptService(session).create(
        project_id, body.name, body.text, description=body.description, message=body.message, labels=body.labels,
        user_id=await _by(session, user),
    )  # fmt: skip
    note(request, prompt=row.name, version=1)
    return PromptDetail(**_out(row).model_dump(), text=v.text, created_at=row.created_at)


@router.get(BASE + "/{prompt_name}", response_model=PromptDetail)
async def get_prompt(
    project_id: str, prompt_name: str = NAME, session: AsyncSession = Depends(get_session)
) -> PromptDetail:
    """A prompt, with its newest version's text."""
    svc = PromptService(session)
    row = await svc.get(project_id, prompt_name)
    newest = await svc.version(row, row.latest)
    return PromptDetail(**_out(row).model_dump(), text=newest.text, created_at=row.created_at)


@router.patch(BASE + "/{prompt_name}", response_model=PromptOut)
async def update_prompt(
    project_id: str,
    body: PromptPatch,
    request: Request,
    prompt_name: str = NAME,
    session: AsyncSession = Depends(get_session),
) -> PromptOut:
    """Change a prompt's description (its text changes by saving a version)."""
    row = await PromptService(session).update(project_id, prompt_name, body.description)
    note(request, prompt=row.name)
    return _out(row)


@router.delete(BASE + "/{prompt_name}", status_code=204)
async def delete_prompt(
    project_id: str, request: Request, prompt_name: str = NAME, session: AsyncSession = Depends(get_session)
) -> Response:
    """Delete a prompt and all its versions; refused (409) while a workflow's draft names it. Published versions
    keep their own copy of its text."""
    await PromptService(session).delete(project_id, prompt_name)
    note(request, prompt=prompt_name)
    return Response(status_code=204)


@router.get(BASE + "/{prompt_name}/versions", response_model=PromptVersionPage)
async def list_prompt_versions(
    project_id: str,
    prompt_name: str = NAME,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = paging.cursor_query(),
    session: AsyncSession = Depends(get_session),
) -> PromptVersionPage:
    """A prompt's versions, newest first, with their text."""
    svc = PromptService(session)
    row = await svc.get(project_id, prompt_name)
    rows = await svc.versions(row, limit + 1, paging.int_cursor(cursor))
    found, next_cursor = paging.page(rows, limit, lambda v: str(v.number))
    return PromptVersionPage(items=[_version(row, v) for v in found], next_cursor=next_cursor)


@router.post(BASE + "/{prompt_name}/versions", response_model=PromptVersionOut, status_code=201)
async def add_prompt_version(
    project_id: str,
    body: PromptVersionIn,
    request: Request,
    prompt_name: str = NAME,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> PromptVersionOut:
    """Save the prompt's next version (409 when its text is the newest version's), moving `labels` to it. Drafts
    whose blocks follow 'latest' or a moved label use it in their next test run; published versions do not change."""
    svc = PromptService(session)
    v = await svc.add_version(
        project_id, prompt_name, body.text, message=body.message, labels=body.labels,
        user_id=await _by(session, user),
    )  # fmt: skip
    note(request, prompt=prompt_name, version=v.number, labels=body.labels)
    return _version(await svc.get(project_id, prompt_name), v)


@router.get(BASE + "/{prompt_name}/versions/{version}", response_model=PromptVersionOut)
async def get_prompt_version(
    project_id: str,
    prompt_name: str = NAME,
    version: int = Path(ge=1),
    session: AsyncSession = Depends(get_session),
) -> PromptVersionOut:
    svc = PromptService(session)
    row = await svc.get(project_id, prompt_name)
    return _version(row, await svc.version(row, version))


@router.put(BASE + "/{prompt_name}/labels/{label}", response_model=PromptOut)
async def set_prompt_label(
    project_id: str,
    body: PromptLabelIn,
    request: Request,
    prompt_name: str = NAME,
    label: str = LABEL,
    session: AsyncSession = Depends(get_session),
) -> PromptOut:
    """Point a label at a version (a new label, or one moved: a rollback is moving it back)."""
    row = await PromptService(session).set_label(project_id, prompt_name, label, body.version)
    note(request, prompt=prompt_name, label=label, version=body.version)
    return _out(row)


@router.delete(BASE + "/{prompt_name}/labels/{label}", status_code=204)
async def delete_prompt_label(
    project_id: str,
    request: Request,
    prompt_name: str = NAME,
    label: str = LABEL,
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Remove a label. Blocks that name it fall back to their own text (W133) until it is set again."""
    await PromptService(session).remove_label(project_id, prompt_name, label)
    note(request, prompt=prompt_name, label=label)
    return Response(status_code=204)


@router.get(BASE + "/{prompt_name}/diff", response_model=PromptDiffOut)
async def diff_prompt_versions(
    project_id: str,
    prompt_name: str = NAME,
    a: int = Query(ge=1, description="the older version"),
    b: int = Query(ge=1, description="the newer version"),
    session: AsyncSession = Depends(get_session),
) -> PromptDiffOut:
    """What changed from version a to version b."""
    svc = PromptService(session)
    row = await svc.get(project_id, prompt_name)
    return PromptDiffOut(a=a, b=b, lines=await svc.diff(row, a, b))


@router.get(BASE + "/{prompt_name}/usage", response_model=PromptUsageOut)
async def prompt_usage(
    project_id: str, prompt_name: str = NAME, session: AsyncSession = Depends(get_session)
) -> PromptUsageOut:
    """Where the prompt is used: workflows' drafts that name it, and live deployments published with its text."""
    svc = PromptService(session)
    await svc.get(project_id, prompt_name)
    return PromptUsageOut.model_validate(await svc.usage(project_id, prompt_name))


@router.post("/workflows/{wf_id}/prompts/sync", response_model=PromptSyncOut)
async def sync_prompts(
    wf_id: str, request: Request, session: AsyncSession = Depends(get_session), svc: WorkflowService = Depends(service)
) -> PromptSyncOut:
    """Copy into the draft's blocks the text their saved prompts' labels point at now, and note those versions: what
    saving a version or publishing does first. An edit of the draft like any other."""
    view, changed = await sync_draft(svc, session, wf_id)
    note(request, blocks=changed)
    return PromptSyncOut(changed=changed, version=view.row.version)


async def sync_draft(svc: WorkflowService, session: AsyncSession, wf_id: str) -> tuple[WorkflowView, list[str]]:
    """(the draft's view, the ids of the blocks brought up to date): the saved prompts' text copied in."""
    view = await svc.get(wf_id)
    nodes = await prompts.pinned(session, view.workflow, view.row.project_id)
    if not nodes:
        return view, []
    view, _ = await svc.apply_commands(wf_id, [ReplaceNode(node=n) for n in nodes], view.row.version)
    return view, [n.id for n in nodes]
