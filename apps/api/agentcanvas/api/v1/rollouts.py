"""Staged rollouts of a deployment: canary and shadow (AIQ-03). See services/rollout.py for what each does."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import idempotency, paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session, may_release_to
from agentcanvas.api.v1.deployments import checker, gate_failed
from agentcanvas.api.v1.workflows import service
from agentcanvas.db.models import DeploymentRollout, ReleaseRequest, WorkflowVersion
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.ir.models import Workflow
from agentcanvas.services import releases, rollout
from agentcanvas.services.deployments import DeploymentService
from agentcanvas.services.releases import ReleaseService
from agentcanvas.services.rollout import RolloutIn, RolloutOut
from agentcanvas.services.versions import VersionService
from agentcanvas.services.workflows import WorkflowService

router = APIRouter(tags=["releases"])


class AdvanceIn(BaseModel):
    message: str = Field(default="", max_length=500, description="said in the release history when it completes")


class AbortIn(BaseModel):
    reason: str = Field(default="", max_length=500, description="why it is stopped (the rollout and audit log keep it)")


@router.post(
    "/deployments/{dep_id}/rollout",
    response_model=RolloutOut,
    status_code=201,
    dependencies=[Depends(idempotency.for_user)],
)
async def start_rollout(
    dep_id: str,
    body: RolloutIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> RolloutOut:
    """Try a version on part of the deployment's traffic before it serves everyone: `canary` sends a share of new
    conversations to it, moving through `steps`; `shadow` runs a share of live runs again on it as dry runs nobody
    sees. The version is checked like a promotion (the environment's rule, policies, secrets, tests, release gate).
    Where the rule asks for approvals, the rollout waits (`status: pending`) for its release request to be approved."""
    dep = await DeploymentService(session).require(dep_id)
    may_release_to(user, dep.environment)  # a token confined to some environments (SEC-5)
    if not dep.active:
        raise Conflict("this deployment is unpublished: publish it first")
    body.plan()  # refused before anything is checked
    view = await svc.get(dep.workflow_id)
    project_id = view.row.project_id
    rel = ReleaseService(session)
    candidate = await VersionService(session).get(dep.workflow_id, body.version)
    if candidate.id == dep.version_id:
        raise Conflict(f"{dep.environment} serves v{candidate.semver} already: roll out another version")
    rule = await rel.require(user.org_id, dep.workflow_id, dep.environment, "promote", version=candidate)
    if await rollout.rolling(session, dep.id) is not None:
        raise Conflict(f"{dep.environment} has a rollout already: advance or abort it first")
    checked = await releases.check(
        session, checker(request, session, svc, dep.workflow_id, project_id, user), wf_id=dep.workflow_id,
        project_id=project_id, org_id=user.org_id, wf=Workflow.model_validate(candidate.ir),
        environment=dep.environment, commit=candidate.workspace_commit, version_id=candidate.id, user_id=user.id,
        override_reason=body.override_reason, may_override=user.role == "admin",
    )  # fmt: skip
    if checked.overridden:
        note(request, **checked.overridden)
    await gate_failed(request, checked, dep.workflow_id, project_id, dep.environment, user)
    checked.refuse_if_failed("rollout")
    request_id = None
    if rule.needs_approval:
        message = body.message or f"{body.mode} rollout of v{candidate.semver} to {dep.environment}"
        req = await rel.request(
            view.row, candidate, dep.environment, rule, user.id, action="rollout", checked=checked, message=message,
            override_reason=body.override_reason,
        )  # fmt: skip
        request_id = req.id
    dep = await DeploymentService(session).require(dep_id)  # as it is now: the checks committed meanwhile
    ro = await rollout.create(session, dep, candidate, body, user.id, request_id)
    note(request, rollout=ro.id, mode=ro.mode, version=candidate.semver, environment=dep.environment,
         percent=ro.percent, release_request=request_id)  # fmt: skip
    return await rollout.out(session, ro)


@router.get("/deployments/{dep_id}/rollout", response_model=RolloutOut)
async def get_rollout(dep_id: str, session: AsyncSession = Depends(get_session)) -> RolloutOut:
    """The deployment's latest rollout, with how its candidate compares with the live version now."""
    await DeploymentService(session).require(dep_id)
    ro = await rollout.latest(session, dep_id)
    if ro is None:
        raise NotFound("this deployment has had no rollout")
    return await rollout.out(session, ro, with_comparison=True)


class RolloutPage(BaseModel):
    items: list[RolloutOut]
    next_cursor: str | None = Field(description="where the next page starts (none: this is the last)")


@router.get("/deployments/{dep_id}/rollouts", response_model=RolloutPage)
async def list_rollouts(
    dep_id: str,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = paging.cursor_query(),
    session: AsyncSession = Depends(get_session),
) -> RolloutPage:
    """The deployment's rollouts, newest first (without comparisons), a page at a time."""
    await DeploymentService(session).require(dep_id)
    await rollout.latest(session, dep_id)  # a stale pending or superseded one is settled first
    q = select(DeploymentRollout).where(DeploymentRollout.deployment_id == dep_id)
    q = q.order_by(DeploymentRollout.created_at.desc(), DeploymentRollout.id.desc())
    if cursor:
        at = await session.get(DeploymentRollout, cursor)
        if at is None or at.deployment_id != dep_id:
            raise InvalidInput("cursor: not one of this deployment's rollouts")
        older = (DeploymentRollout.created_at < at.created_at) | (
            (DeploymentRollout.created_at == at.created_at) & (DeploymentRollout.id < at.id)
        )
        q = q.where(older)
    rows, next_cursor = paging.page(list((await session.scalars(q.limit(limit + 1))).all()), limit, lambda r: r.id)
    return RolloutPage(items=[await rollout.out(session, r) for r in rows], next_cursor=next_cursor)


@router.post("/deployments/{dep_id}/rollout/advance", response_model=RolloutOut)
async def advance_rollout(
    dep_id: str,
    request: Request,
    body: AdvanceIn | None = None,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> RolloutOut:
    """Move a canary to its next step; at its last step (and for a shadow rollout) complete it: the candidate is
    released to the deployment and serves everyone (the quick checks run once more; a rollout an environment's
    approvers approved is released with their approvals)."""
    body = body or AdvanceIn()
    dep = await DeploymentService(session).require(dep_id)
    may_release_to(user, dep.environment)
    ro = await rollout.rolling(session, dep.id)
    if ro is None:
        raise NotFound(f"{dep.environment} has no rollout in progress")
    if ro.status == "pending":
        raise Conflict("this rollout waits for its release request to be approved")
    if ro.mode == "canary" and ro.step + 1 < len(ro.steps or []):
        await rollout.next_step(session, ro, dep, user.id)
        await session.commit()
        note(request, rollout=ro.id, step=ro.step, percent=ro.percent)
        return await rollout.out(session, ro)
    candidate = await session.get(WorkflowVersion, ro.candidate_version_id)
    if candidate is None:
        raise NotFound("the rollout's candidate version is gone")
    view = await svc.get(dep.workflow_id)
    checked = await releases.check(
        session, checker(request, session, svc, dep.workflow_id, view.row.project_id, user),
        wf_id=dep.workflow_id, project_id=view.row.project_id, org_id=user.org_id,
        wf=Workflow.model_validate(candidate.ir), environment=dep.environment, quick=True,
        version_id=candidate.id,
    )  # fmt: skip
    checked.refuse_if_failed("complete the rollout")
    ro = await session.get(DeploymentRollout, ro.id, with_for_update=True, populate_existing=True)
    dep = await DeploymentService(session).require(dep_id)
    if ro is None or ro.status != "active" or dep.version_id != ro.live_version_id:
        raise Conflict("the rollout or its deployment changed meanwhile: look again")
    req = await session.get(ReleaseRequest, ro.request_id) if ro.request_id else None
    approved_by = [str(a.get("user_id")) for a in (req.approvals or [])] if req is not None else []
    await rollout.completed(session, ro, dep, user.id)  # committed with the release, or not at all
    message = body.message or ro.message or f"{ro.mode} rollout completed"
    dep, _ = await ReleaseService(session).release(
        view.row, dep.environment, candidate, user.id, action="promote", approved_by=approved_by,
        request_id=ro.request_id, message=message,
    )  # fmt: skip
    note(request, rollout=ro.id, completed=True, version=candidate.semver, environment=dep.environment)
    return await rollout.out(session, ro)


@router.post("/deployments/{dep_id}/rollout/abort", response_model=RolloutOut)
async def abort_rollout(
    dep_id: str,
    request: Request,
    body: AbortIn | None = None,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> RolloutOut:
    """Stop the rollout: new conversations get the live version again (it never stopped serving), and shadow runs
    stop. Conversations that began on the candidate continue on the live version when it can resume them. A pending
    rollout's release request is withdrawn with it."""
    body = body or AbortIn()
    dep = await DeploymentService(session).require(dep_id)
    may_release_to(user, dep.environment)
    ro = await rollout.abort(session, dep, user.id, body.reason)
    note(request, rollout=ro.id, reason=body.reason)
    return await rollout.out(session, ro)
