"""What is live in a project (read-only): every workflow's deployments, schedules, webhooks, share links and MCP/A2A
addresses, and its last run. The home page's workflow list and the Live page read it."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.deps import RANK, CurrentUser, current_user, get_session
from agentcanvas.api.urls import api_url
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.services import live

router = APIRouter(tags=["projects"])
ERROR_CHARS = 300  # a last run's error, cut: the run itself has all of it


class LastRunOut(BaseModel):
    status: str = Field(description="running, success, interrupted, error or cancelled")
    started_at: datetime
    ended_at: datetime | None = None
    error: str | None = Field(None, description="why it failed, cut to a few hundred characters")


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


class LiveTriggerOut(BaseModel):
    id: str
    kind: Literal["webhook", "cron"]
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
) -> list[WorkflowLiveOut]:
    """Every workflow of the project, newest change first, with its deployments (version, addresses, share link),
    triggers (next and last run of a schedule, a webhook's address) and last run. Reads no workflow definitions."""
    await ProjectRepo(session).require(project_id)
    builder = RANK.get(user.role, -1) >= RANK["builder"]  # a share link is a capability: builders hand it out
    out = []
    for w in await live.project_live(session, project_id):
        deps = [
            LiveDeploymentOut(
                id=d.id, environment=d.environment, semver=d.semver, active=d.active, created_at=d.created_at,
                draft_changed=d.ir_hash != w.ir_hash,
                api_url=api_url(request, "api_run_start", dep_id=d.id).removesuffix("/runs"),
                mcp_url=api_url(request, "mcp_endpoint", dep_id=d.id),
                a2a_url=api_url(request, "a2a_endpoint", dep_id=d.id),
                share_path=f"/s/{d.share_token}" if builder and d.share_enabled and d.share_token else None,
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
