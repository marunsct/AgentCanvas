"""What is live in a project (read-only): every workflow's deployments, schedules, webhooks, share links and MCP/A2A
addresses, and its last run. The home page's workflow list and the Live page read it."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.urls import api_url
from agentcanvas.db.models import Deployment, WorkflowVersion
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.ir.models import Workflow
from agentcanvas.services import live, version_code, version_model

router = APIRouter(tags=["projects"])
ERROR_CHARS = 300  # a last run's error, cut: the run itself has all of it


class LastRunOut(BaseModel):
    status: str = Field(description="running, success, interrupted, error or cancelled")
    started_at: datetime
    ended_at: datetime | None = None
    error: str | None = Field(None, description="why it failed, cut to a few hundred characters")


class PolicyDriftOut(BaseModel):
    policy: str = Field(description="the policy's name, or Approved models / Approved connectors")
    mode: Literal["warn", "block"]
    message: str


class LiveDeploymentOut(BaseModel):
    id: str
    environment: str
    semver: str
    active: bool = Field(description="false: switched off (the kill switch); its endpoints refuse calls")
    created_at: datetime
    draft_changed: bool = Field(description="the draft differs from the published version")
    api_url: str = Field(description="the deployment API: POST {api_url}/runs/wait with a deployment key")
    mcp_url: str = Field(description="the deployment as an MCP server (Streamable HTTP)")
    a2a_url: str = Field(description="the deployment as an A2A agent")
    share_path: str | None = Field(
        None, description="the public chat page (/s/<token>) when sharing is on; only builders and admins see it"
    )
    policy_drift: list[PolicyDriftOut] = Field(
        default_factory=list,
        description="organisation policies, approved models or connectors the published version breaks now (they "
        "changed after it was published): `block` ones refuse its runs, `warn` ones are noted on each run",
    )
    runs_live_code: bool = Field(
        False,
        description="its version was saved before a version kept its workspace files, and it uses some: its runs load "
        "the workspace as it is now; publish the workflow again to pin them",
    )
    follows_project_model: bool = Field(
        False,
        description="its version was saved before a version kept the project's model, and it has blocks that follow "
        "it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model",
    )


class LiveTriggerOut(BaseModel):
    id: str
    kind: Literal["webhook", "cron", "email", "form", "app"]
    enabled: bool
    deployment_id: str | None = Field(description="the deployment whose version it runs; none: the draft")
    schedule: str | None = Field(None, description="cron: the schedule")
    timezone: str | None = Field(None, description="cron: the IANA time zone the schedule is read in")
    next_run: datetime | None = Field(None, description="cron, switched on: when it fires next")
    last_fired: datetime | None = Field(None, description="cron: the minute it last fired for")
    last_run_id: str | None = None
    last_run_status: str | None = Field(None, description="cron: the status of the run it last started")
    last_error: str | None = Field(None, description="cron: why its last run could not start")
    failures: int = 0
    url: str | None = Field(None, description="webhook: where to POST signed deliveries")


class WorkflowLiveOut(BaseModel):
    id: str
    name: str
    version: int
    updated_at: datetime
    deployments: list[LiveDeploymentOut]
    triggers: list[LiveTriggerOut]
    last_run: LastRunOut | None = Field(None, description="its newest run, not counting tests and experiments")


@router.get("/projects/{project_id}/live", response_model=list[WorkflowLiveOut])
async def project_live(
    project_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(),
) -> list[WorkflowLiveOut]:
    """Every workflow of the project, newest change first, with its deployments (version, addresses, share link),
    triggers (next and last run of a schedule, a webhook's address) and last run.
    Reads a definition only of a published version saved before versions kept their workspace files and model."""
    await ProjectRepo(session).require(project_id)
    builder = user.can("deployment.manage")  # a share link is a capability: builders hand it out
    out = []
    found = pages.window(await live.project_live(session, project_id), lambda w: w.id)
    drift = await _policy_drift(request, session, user.org_id, project_id, [d for w in found for d in w.deployments])
    live_code = await version_code.live_code_of(session, [d.version_id for w in found for d in w.deployments])
    live_model = await version_model.live_model_of(session, [d.version_id for w in found for d in w.deployments])
    paths = await _share_paths(request, session, user.org_id, [d for w in found for d in w.deployments], builder)
    for w in found:
        deps = [
            LiveDeploymentOut(
                id=d.id, environment=d.environment, semver=d.semver, active=d.active, created_at=d.created_at,
                draft_changed=d.ir_hash != w.ir_hash,
                api_url=api_url(request, "api_run_start", dep_id=d.id).removesuffix("/runs"),
                mcp_url=api_url(request, "mcp_endpoint", dep_id=d.id),
                a2a_url=api_url(request, "a2a_endpoint", dep_id=d.id),
                share_path=paths.get(d.id),
                policy_drift=drift.get(d.id, []),
                runs_live_code=d.version_id in live_code,
                follows_project_model=d.version_id in live_model,
            )
            for d in w.deployments
        ]  # fmt: skip
        trigs = [
            LiveTriggerOut(
                id=t.id, kind=t.kind, enabled=t.enabled, deployment_id=t.deployment_id,  # type: ignore[arg-type]
                schedule=t.config.get("schedule") if t.kind == "cron" else None,
                timezone=(t.config.get("timezone") or "UTC") if t.kind == "cron" else None,
                next_run=t.next_run, last_fired=t.last_fired, last_run_id=t.last_run_id,
                last_run_status=t.last_run_status, last_error=t.last_error, failures=t.failures,
                # a secret address is shown once, when it is made: never here
                url=api_url(request, "webhook", trigger_id=t.id)
                if t.kind == "webhook" and t.config.get("auth") != "token" else None,
            )
            for t in w.triggers
        ]  # fmt: skip
        last = w.last_run
        out.append(WorkflowLiveOut(
            id=w.id, name=w.name, version=w.version, updated_at=w.updated_at, deployments=deps, triggers=trigs,
            last_run=LastRunOut(status=last.status, started_at=last.started_at, ended_at=last.ended_at,
                                error=(last.error or "")[:ERROR_CHARS] or None) if last else None,
        ))  # fmt: skip
    return out


DRIFT_SHOWN = 5  # breaches shown per deployment; the editor's Problems dock has all of them


async def _share_paths(
    request: Request, session: AsyncSession, org_id: str, deps: list[live.LiveDeployment], builder: bool
) -> dict[str, str]:
    """Each shared deployment's chat page (`/s/<token>`), for builders only: a share link is a capability. The token
    is kept encrypted with the organisation's data key (one key for the whole page)."""
    from cryptography.fernet import InvalidToken

    shared = [d for d in deps if d.share_enabled and (d.share_sealed is not None or d.share_token)]
    if not builder or not shared:
        return {}
    cipher = None
    out = {}
    for d in shared:
        token = d.share_token
        if token is None and d.share_sealed is not None:
            cipher = cipher or await request.app.state.keyring.cipher(session, org_id)
            try:
                token = cipher.decrypt(d.share_sealed).decode()
            except InvalidToken:
                continue
        if token:
            out[d.id] = f"/s/{token}"
    return out


async def _policy_drift(
    request: Request, session: AsyncSession, org_id: str, project_id: str, deployments: list[live.LiveDeployment]
) -> dict[str, list[PolicyDriftOut]]:
    """What each deployment's published version breaks of the organisation's rules as they are now (AIQ-01): the
    run-start gate's answer, read from its cache when the version was checked already."""
    gate = getattr(request.app.state, "policy_gate", None)
    if gate is None or not deployments or (await gate.rules(org_id)).empty:
        return {}
    ids = [d.id for d in deployments]
    rows = (await session.execute(
        select(Deployment.id, Deployment.environment, WorkflowVersion.ir)
        .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id).where(Deployment.id.in_(ids))
    )).all()  # fmt: skip
    out: dict[str, list[PolicyDriftOut]] = {}
    for dep_id, environment, ir in rows:
        try:
            wf = Workflow.model_validate(ir)
        except ValidationError:
            continue
        breaches = await gate.check(wf, org_id=org_id, project_id=project_id, environment=environment)
        if breaches:
            out[dep_id] = [
                PolicyDriftOut(policy=b.policy, mode=b.mode, message=b.message)  # type: ignore[arg-type]
                for b in breaches[:DRIFT_SHOWN]
            ]
    return out
