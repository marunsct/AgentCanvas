"""The run queue, seen and shaped (OPS-4): what waits in the organisation's run queue, per project, and the
runs-at-once limits of a project and of a deployment of their own (runtime/admission.py "Fair queueing")."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import Organization, Project, Run, Thread, WorkflowRow
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.runtime.admission import PROJECT_KEY, project_quota
from agentcanvas.services import org_settings
from agentcanvas.services.deployments import DeploymentService

router = APIRouter(tags=["run queue"])


class RunLimit(BaseModel):
    max_concurrent_runs: int | None = Field(
        default=None, ge=1, le=100_000,
        description="the most runs that go at once, for everyone together; more wait in the run queue. null: no limit "
        "of its own (the organisation's still holds)",
    )  # fmt: skip


class RunQueueProject(BaseModel):
    project_id: str
    name: str
    running: int = Field(description="its runs that hold a slot")
    waiting: int = Field(description="its runs waiting for a slot or for a worker")
    oldest_wait_s: float | None = Field(description="how long its longest-waiting run has waited, in seconds")
    max_concurrent_runs: int | None = Field(description="its own runs-at-once limit (null: none)")


class RunQueueOut(BaseModel):
    limit: int | None = Field(description="the organisation's runs-at-once limit (null: none)")
    running: int
    waiting: int = Field(description="the queue's depth: runs waiting for a slot or for a worker")
    oldest_wait_s: float | None
    projects: list[RunQueueProject] = Field(description="the projects with runs going or waiting, most waiting first")


@router.get("/org/queue", response_model=RunQueueOut)
async def org_queue(
    request: Request, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> RunQueueOut:
    """The organisation's run queue now: how many runs go and wait, and the longest wait, per project. A project's
    runs past its own limit, or the organisation's, wait; slots go round the projects (oldest first in each)."""
    org = await session.get(Organization, user.org_id)
    if org is None:
        raise NotFound(f"organisation '{user.org_id}' not found")
    limit = org_settings.effective(request.app.state.settings, org.settings)["max_concurrent_runs"] or None
    q = (
        select(Project.id, Project.name, Project.settings, Run.queued, func.count(), func.min(Run.started_at))
        .select_from(Run)
        .join(Thread, Thread.id == Run.thread_id)
        .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Project.org_id == user.org_id, Run.status == "running")
        .group_by(Project.id, Project.name, Project.settings, Run.queued)
    )
    now = datetime.now(UTC)
    per: dict[str, RunQueueProject] = {}
    for pid, name, settings, queued, n, since in (await session.execute(q)).all():
        p = per.setdefault(pid, RunQueueProject(project_id=pid, name=name, running=0, waiting=0, oldest_wait_s=None,
                                             max_concurrent_runs=project_quota(settings) or None))  # fmt: skip
        if queued:
            p.waiting += n
            if since is not None:
                began = since if since.tzinfo else since.replace(tzinfo=UTC)
                p.oldest_wait_s = round(max((now - began).total_seconds(), 0.0), 1)
        else:
            p.running += n
    projects = sorted(per.values(), key=lambda p: (-p.waiting, -(p.oldest_wait_s or 0), p.name))
    waits = [p.oldest_wait_s for p in projects if p.oldest_wait_s is not None]
    return RunQueueOut(
        limit=limit, running=sum(p.running for p in projects), waiting=sum(p.waiting for p in projects),
        oldest_wait_s=max(waits) if waits else None, projects=projects,
    )  # fmt: skip


def _within(request: Request, org: Organization | None, value: int | None) -> None:
    """A limit of its own above the organisation's would never bind: refused, like a spending cap above it."""
    limit = org_settings.effective(request.app.state.settings, org.settings if org else None)["max_concurrent_runs"]
    if value is not None and limit and value > limit:
        raise InvalidInput(f"max_concurrent_runs: at most the organisation's limit, {limit} runs at once")


@router.get("/projects/{project_id}/run-limit", response_model=RunLimit)
async def get_project_run_limit(project_id: str, session: AsyncSession = Depends(get_session)) -> RunLimit:
    """The project's own runs-at-once limit (null: none)."""
    p = await ProjectRepo(session).require(project_id)
    return RunLimit(max_concurrent_runs=project_quota(p.settings) or None)


@router.put("/projects/{project_id}/run-limit", response_model=RunLimit)
async def put_project_run_limit(
    project_id: str, body: RunLimit, request: Request, session: AsyncSession = Depends(get_session)
) -> RunLimit:
    """Set the most of the project's runs that go at once (project admins and organisation admins; null: none).
    Never above the organisation's limit. Its runs past it wait in the run queue, and other projects' runs go by."""
    p = await ProjectRepo(session).require(project_id, lock=True)
    _within(request, await session.get(Organization, p.org_id), body.max_concurrent_runs)
    rest = {k: v for k, v in (p.settings or {}).items() if k != PROJECT_KEY}
    p.settings = {**rest, **({PROJECT_KEY: body.max_concurrent_runs} if body.max_concurrent_runs else {})}
    await session.commit()
    note(request, max_concurrent_runs=body.max_concurrent_runs)
    return body


@router.get("/deployments/{dep_id}/run-limit", response_model=RunLimit)
async def get_deployment_run_limit(dep_id: str, session: AsyncSession = Depends(get_session)) -> RunLimit:
    """The deployment's own runs-at-once limit, for everyone together (null: none)."""
    return RunLimit(max_concurrent_runs=(await DeploymentService(session).require(dep_id)).max_concurrent_runs)


@router.put("/deployments/{dep_id}/run-limit", response_model=RunLimit)
async def put_deployment_run_limit(
    dep_id: str, body: RunLimit, request: Request, session: AsyncSession = Depends(get_session)
) -> RunLimit:
    """Set the most of the deployment's runs that go at once, for everyone together (null: none). Never above the
    organisation's limit. Its runs past it wait in the run queue; the project's own limit still holds."""
    dep = await DeploymentService(session).require(dep_id)
    org_id = await session.scalar(
        select(Project.org_id)
        .join(WorkflowRow, WorkflowRow.project_id == Project.id)
        .where(WorkflowRow.id == dep.workflow_id)
    )
    _within(request, await session.get(Organization, org_id) if org_id else None, body.max_concurrent_runs)
    dep.max_concurrent_runs = body.max_concurrent_runs
    await session.commit()
    note(request, max_concurrent_runs=body.max_concurrent_runs)
    return body
