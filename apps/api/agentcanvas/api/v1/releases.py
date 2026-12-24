"""Promotion, rollback, release history, environment rules and release approval (DEV-1, AIQ-04).

See services/releases.py for what each does. Publishing the draft stays `POST /workflows/{wf_id}/publish`
(api/v1/deployments.py); like a promotion it answers 202 with a release request when the environment needs approval.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import idempotency, paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import (
    CurrentUser,
    current_user,
    get_session,
    may_release_to,
    project_access,
    refuse_token,
)
from agentcanvas.api.v1.deployments import (
    PENDING,
    DeploymentOut,
    PublishOut,
    _dep,
    check_environment,
    checker,
    gate_failed,
    pending_response,
)
from agentcanvas.api.v1.gitsync import sync_after_version
from agentcanvas.api.v1.workflows import service
from agentcanvas.db.models import Organization, Project, ReleaseRequest, WorkflowRow, WorkflowVersion
from agentcanvas.errors import Conflict, NotFound
from agentcanvas.ir.models import Workflow
from agentcanvas.security import permissions
from agentcanvas.services import releases, version_code, version_model
from agentcanvas.services.deployments import DeploymentService
from agentcanvas.services.releases import ReleaseRequestOut, ReleaseRule, ReleaseService
from agentcanvas.services.workflows import WorkflowService

router = APIRouter(tags=["releases"])
ENV = Annotated[str, StringConstraints(pattern=releases.ENV_PATTERN)]


class PromoteIn(BaseModel):
    to_environment: ENV = Field(description="the environment that will serve the version")
    from_environment: ENV | None = Field(default=None, description="promote what this environment serves now")
    version: str | None = Field(
        default=None, max_length=40, description="or a version by id or semver (when the target's rule allows it)"
    )
    message: str = Field(default="", max_length=500)
    override_reason: str | None = Field(
        default=None, max_length=500, description="admins: promote although the release gate fails (audited)"
    )


class RollbackIn(BaseModel):
    version: str | None = Field(default=None, max_length=40,
        description="a version this environment served before, by id or semver (none: the release before this one)",
    )  # fmt: skip
    message: str = Field(default="", max_length=500)


class DeploymentReleaseOut(BaseModel):
    id: str
    deployment_id: str
    environment: str
    version_id: str | None = Field(description="none: the version was deleted since")
    semver: str
    previous_semver: str | None = Field(description="what the environment served before it")
    action: Literal["publish", "promote", "rollback"]
    from_environment: str | None
    released_by: str | None
    released_by_email: str | None
    approved_by: list[str]
    approved_by_emails: list[str]
    request_id: str | None
    message: str
    created_at: datetime
    current: bool = Field(description="the release the environment serves now")
    runs_live_code: bool = Field(
        False,
        description="the version was saved before a version kept its workspace files, and it uses some: its runs load "
        "the workspace as it is now",
    )
    follows_project_model: bool = Field(
        False,
        description="the version was saved before a version kept the project's model, and it has blocks that follow "
        "it: its runs use the project's model as it is now",
    )


class RollbackOut(BaseModel):
    deployment: DeploymentOut
    release: DeploymentReleaseOut


class DecisionIn(BaseModel):
    comment: str = Field(default="", max_length=500)


class ApproveOut(BaseModel):
    request: ReleaseRequestOut
    deployment: DeploymentOut | None = Field(
        default=None, description="the deployment, once the last approval released it"
    )
    api_key: str | None = Field(
        default=None, description="shown once: when the release created the deployment's first key"
    )


class RuleIn(BaseModel):
    required_approvals: int = Field(default=0, ge=0, le=5)
    approver_roles: list[Literal["reviewer", "builder", "admin"]] = Field(default_factory=list, max_length=3)
    allow_self: bool = False
    must_come_from: ENV | None = None
    direct_publish: bool = True
    request_ttl_hours: int = Field(default=releases.DEFAULT_TTL_HOURS, ge=1, le=720)


# ------------------------------------------------------------------------------------------- promotion ----
@router.post(
    "/workflows/{wf_id}/promote",
    response_model=PublishOut,
    responses=PENDING,  # type: ignore[arg-type]
    dependencies=[Depends(idempotency.for_user)],
)
async def promote(
    wf_id: str,
    body: PromoteIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> Any:
    """Release a version another environment serves (or a version by id or semver) to `to_environment`, unchanged:
    the same version id, checked against the target (its policies, secrets, tests, contract and release gate). When
    the target's rule asks for approvals it waits for them (202)."""
    view = await svc.get(wf_id)
    project_id = view.row.project_id
    may_release_to(user, body.to_environment)  # a token confined to some environments (SEC-5)
    await check_environment(session, user.org_id, body.to_environment)
    rel = ReleaseService(session)
    version, source = await rel.promote(
        wf_id, version=body.version, from_environment=body.from_environment, to_environment=body.to_environment
    )
    rule = await rel.require(
        user.org_id, wf_id, body.to_environment, "promote", version=version, from_environment=source
    )
    _, live = await releases.live_of(session, wf_id, body.to_environment)
    if live is not None and live.id == version.id:
        raise Conflict(f"{body.to_environment} serves v{version.semver} already")
    checked = await releases.check(
        session, checker(request, session, svc, wf_id, project_id, user), wf_id=wf_id, project_id=project_id,
        org_id=user.org_id, wf=Workflow.model_validate(version.ir), environment=body.to_environment,
        commit=version.workspace_commit, version_id=version.id, user_id=user.id,
        override_reason=body.override_reason, may_override=user.role == "admin",
    )  # fmt: skip
    if checked.overridden:
        note(request, **checked.overridden)
    await gate_failed(request, checked, wf_id, project_id, body.to_environment, user)
    checked.refuse_if_failed("promote")
    message = body.message or f"promoted from {source or 'v' + version.semver} to {body.to_environment}"
    note(request, environment=body.to_environment, version=version.semver, from_environment=source)
    if rule.needs_approval:
        req = await rel.request(
            view.row, version, body.to_environment, rule, user.id, action="promote", checked=checked,
            from_environment=source, message=message, override_reason=body.override_reason,
        )  # fmt: skip
        note(request, release_request=req.id)
        out = await releases.request_out(session, req, view.row, version, user.id, user.role)
        return pending_response(req, out, checked.checks)
    dep, key = await rel.release(
        view.row, body.to_environment, version, user.id, action="promote", from_environment=source, message=message
    )
    note(request, deployment=dep.id)
    prefix = (await DeploymentService(session).newest_prefixes([dep.id])).get(dep.id)
    return PublishOut(deployment=_dep(dep, version, prefix), api_key=key, checklist=checked.checks)


# -------------------------------------------------------------------------------------------- rollback ----
async def _release_outs(
    session: AsyncSession, rows: list[Any], environment: str, current_version: str | None, active: bool
) -> list[DeploymentReleaseOut]:
    ids = {r.previous_version_id for r in rows if r.previous_version_id}
    semvers = (
        dict((await session.execute(select(WorkflowVersion.id, WorkflowVersion.semver).where(
            WorkflowVersion.id.in_(ids)))).tuples().all()) if ids else {}
    )  # fmt: skip
    live_code = await version_code.live_code_of(session, [r.version_id for r in rows if r.version_id])
    live_model = await version_model.live_model_of(session, [r.version_id for r in rows if r.version_id])
    people = {r.released_by or "" for r in rows} | {u for r in rows for u in r.approved_by or []}
    found = await releases.emails(session, people)
    newest = rows[0].id if rows else None
    return [
        DeploymentReleaseOut(
            id=r.id, deployment_id=r.deployment_id, environment=environment, version_id=r.version_id, semver=r.semver,
            previous_semver=semvers.get(r.previous_version_id or ""), action=r.action,
            from_environment=r.from_environment, released_by=r.released_by,
            released_by_email=found.get(r.released_by or ""), approved_by=list(r.approved_by or []),
            approved_by_emails=[found[u] for u in r.approved_by or [] if u in found], request_id=r.request_id,
            message=r.message, created_at=r.created_at,
            current=active and r.id == newest and r.version_id == current_version,
            runs_live_code=r.version_id in live_code, follows_project_model=r.version_id in live_model,
        )
        for r in rows
    ]  # fmt: skip


@router.get("/deployments/{dep_id}/releases", response_model=list[DeploymentReleaseOut])
async def list_releases(
    dep_id: str,
    request: Request,
    response: Response,
    limit: int | None = Query(None, ge=1, le=500, description="at most this many (default: all of them)"),
    cursor: str | None = paging.cursor_query(),
    session: AsyncSession = Depends(get_session),
) -> list[DeploymentReleaseOut]:
    """The deployment's releases (publish, promote, rollback), newest first; a page at a time with `limit` and
    `cursor` (`X-Next-Cursor`, `Link`)."""
    dep = await DeploymentService(session).require(dep_id)
    rows = await ReleaseService(session).history(dep_id)
    outs = await _release_outs(session, rows, dep.environment, dep.version_id, dep.active)
    found, next_cursor = paging.window(outs, limit, cursor, lambda r: r.id)
    paging.next_link(request, response, next_cursor)
    return found


@router.post("/deployments/{dep_id}/rollback", response_model=RollbackOut, dependencies=[Depends(idempotency.for_user)])
async def rollback(
    dep_id: str,
    request: Request,
    body: RollbackIn | None = None,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> RollbackOut:
    """Point the deployment back at a version it served before (by default the release before this one), in one
    call: its keys, share link and endpoints stay. No new approval (the version was released here before); the quick
    checks run (validation, policies, secrets). Where a release rule or gate protects the environment, only to one of
    the last 5 versions it served, or one it served in the last 30 days: promote an older one."""
    body = body or RollbackIn()
    rel = ReleaseService(session)
    dep = await DeploymentService(session).require(dep_id)
    may_release_to(user, dep.environment)  # a token confined to some environments (SEC-5)
    if not dep.active:
        raise Conflict("this deployment is unpublished: publish it again instead")
    view = await svc.get(dep.workflow_id)
    version = await rel.rollback_target(dep, body.version, user.org_id)
    checked = await releases.check(
        session, checker(request, session, svc, dep.workflow_id, view.row.project_id, user),
        wf_id=dep.workflow_id, project_id=view.row.project_id, org_id=user.org_id,
        wf=Workflow.model_validate(version.ir), environment=dep.environment, quick=True,
        version_id=version.id,
    )  # fmt: skip
    checked.refuse_if_failed("rollback")
    was = dep.version_id
    dep, release = await rel.rollback(dep, version, user.id, body.message)
    note(request, environment=dep.environment, version=version.semver, rolled_back_from=was)
    prefix = (await DeploymentService(session).newest_prefixes([dep.id])).get(dep.id)
    out = (await _release_outs(session, [release], dep.environment, dep.version_id, dep.active))[0]
    return RollbackOut(deployment=_dep(dep, version, prefix), release=out)


# --------------------------------------------------------------------------------------------- the rules ----
async def _environments(session: AsyncSession, org_id: str) -> list[str] | None:
    org = await session.get(Organization, org_id)
    return org.environments if org is not None else None


@router.get("/org/environment-rules", response_model=list[ReleaseRule])
async def list_rules(
    session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> list[ReleaseRule]:
    """The organisation's environment rules (an environment without one takes releases as before)."""
    return await ReleaseService(session).rules(user.org_id)


@router.get("/org/environments/{name}/rule", response_model=ReleaseRule)
async def get_rule(
    name: ENV, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> ReleaseRule:
    """An environment's rule (`configured` false: the defaults, no approval needed)."""
    return await ReleaseService(session).rule(user.org_id, name)


@router.put("/org/environments/{name}/rule", response_model=ReleaseRule)
async def set_rule(
    name: ENV,
    body: RuleIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ReleaseRule:
    """Set what it takes to release into an environment (admins). Requests already waiting keep the rule they were
    asked under."""
    rule = ReleaseRule(environment=name, **body.model_dump())
    out = await ReleaseService(session).set_rule(user.org_id, rule, user.id, await _environments(session, user.org_id))
    note(request, **body.model_dump())
    return out


@router.delete("/org/environments/{name}/rule", status_code=204)
async def delete_rule(
    name: ENV, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> Response:
    """Remove an environment's rule: releasing there goes back to publishing directly."""
    await ReleaseService(session).delete_rule(user.org_id, name)
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------- requests ----
@router.get("/release-requests", response_model=list[ReleaseRequestOut])
async def list_release_requests(
    request: Request,
    response: Response,
    status: Literal["pending", "approved", "rejected", "withdrawn", "expired"] | None = Query(None),
    workflow_id: str | None = Query(None),
    limit: int | None = Query(None, ge=1, le=500, description="at most this many (default: all of them)"),
    cursor: str | None = paging.cursor_query(),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> list[ReleaseRequestOut]:
    """Release requests in the projects the caller sees, newest first; each says whether the caller may approve it.
    The Inbox shows the pending ones. A page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`)."""
    access = await project_access(request, session, user)
    every = await ReleaseService(session).requests(
        user.org_id, access.project_filter(), status=status, workflow_id=workflow_id
    )
    found, next_cursor = paging.window(every, limit, cursor, lambda found: found[0].id)
    paging.next_link(request, response, next_cursor)
    people = {r.requested_by or "" for r, *_ in found} | {str(a.get("user_id")) for r, *_ in found for a in r.approvals}
    known = await releases.emails(session, people)
    out = []
    for r, w, p, v in found:
        role = access.role_in(p.id)
        approves = granted(role, access.permissions_in(p.id))
        out.append(await releases.request_out(session, r, w, v, user.id, role, p, known, approves=approves))
    return out


def granted(role: str | None, perms: frozenset[str] | None) -> bool:
    """A custom role that approves releases beyond its base role (SEC-4): it counts as one of the approvers."""
    return bool(role) and "deployment.approve" in (perms or frozenset()) - permissions.builtin(role or "")


async def _view(session: AsyncSession, req: ReleaseRequest, user: CurrentUser) -> ReleaseRequestOut:
    wf = await session.get(WorkflowRow, req.workflow_id)
    version = await session.get(WorkflowVersion, req.version_id)
    if wf is None or version is None:
        raise NotFound(f"release request '{req.id}' not found")
    project = await session.get(Project, wf.project_id)
    return await releases.request_out(
        session, req, wf, version, user.id, user.role, project, approves=granted(user.role, user.permissions)
    )


@router.get("/release-requests/{req_id}", response_model=ReleaseRequestOut)
async def get_release_request(
    req_id: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> ReleaseRequestOut:
    return await _view(session, await ReleaseService(session).get(req_id), user)


@router.post("/release-requests/{req_id}/approve", response_model=ApproveOut)
async def approve_release(
    req_id: str,
    request: Request,
    body: DecisionIn | None = None,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> ApproveOut:
    """Approve a release (admins, or the roles the environment's rule names; not the requester unless the rule allows
    it). The last approval needed releases the pinned version, after the quick checks run once more."""
    refuse_token(user, "approve a release")
    rel = ReleaseService(session)
    found = await rel.get(req_id)
    view = await svc.get(found.workflow_id)

    async def recheck(req: ReleaseRequest, version: WorkflowVersion) -> releases.Checked:
        return await releases.check(
            session, checker(request, session, svc, req.workflow_id, view.row.project_id, user),
            wf_id=req.workflow_id, project_id=view.row.project_id, org_id=user.org_id,
            wf=Workflow.model_validate(version.ir), environment=req.environment, quick=True,
            version_id=version.id,
        )  # fmt: skip

    req, dep, key = await rel.approve(
        req_id, user.id, user.role, (body or DecisionIn()).comment, recheck, granted(user.role, user.permissions)
    )
    version = await session.get(WorkflowVersion, req.version_id)
    assert version is not None
    note(request, environment=req.environment, version=version.semver, workflow=req.workflow_id,
         released=dep is not None, deployment=dep.id if dep else None)  # fmt: skip
    out = ApproveOut(request=await _view(session, req, user), api_key=key)
    if dep is not None:
        prefix = (await DeploymentService(session).newest_prefixes([dep.id])).get(dep.id)
        out.deployment = _dep(dep, version, prefix)
        if req.action == "publish":
            await sync_after_version(request, session, req.workflow_id, version, "publish")  # never fails it
    return out


@router.post("/release-requests/{req_id}/reject", response_model=ReleaseRequestOut)
async def reject_release(
    req_id: str,
    request: Request,
    body: DecisionIn | None = None,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ReleaseRequestOut:
    """Turn a release down (its approvers): it does not go live."""
    req = await ReleaseService(session).reject(
        req_id, user.id, user.role, (body or DecisionIn()).comment, granted(user.role, user.permissions)
    )
    note(request, environment=req.environment, workflow=req.workflow_id)
    return await _view(session, req, user)


@router.post("/release-requests/{req_id}/withdraw", response_model=ReleaseRequestOut)
async def withdraw_release(
    req_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ReleaseRequestOut:
    """Take a release request back (the person who asked, or an admin)."""
    req = await ReleaseService(session).withdraw(req_id, user.id, user.role)
    note(request, environment=req.environment, workflow=req.workflow_id)
    return await _view(session, req, user)
