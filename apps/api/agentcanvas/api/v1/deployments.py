"""Publish (M6-T4): deployments of a pinned version, their API keys, and the public run endpoints.

Public endpoints authenticate with `Authorization: Bearer <deployment key>` and always run the deployment's
version — editing the draft never changes what callers get.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Header, Request, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import idempotency, paging
from agentcanvas.api.audit import note, payload_hash
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import CurrentUser, current_user, get_session, get_settings_dep
from agentcanvas.api.urls import api_url
from agentcanvas.api.v1.files import FileOut, file_out, file_service, read_upload
from agentcanvas.api.v1.gitsync import GitSyncOut, sync_after_version
from agentcanvas.api.v1.org import ErasedEndUserOut, end_user_ref
from agentcanvas.api.v1.prompts import sync_draft
from agentcanvas.api.v1.runs import SSE_HEADERS, _context, _sse, stop_run
from agentcanvas.api.v1.tools import refresh_pins
from agentcanvas.api.v1.versions import workspace_commit
from agentcanvas.api.v1.workflows import service
from agentcanvas.db import held
from agentcanvas.db.models import (
    Deployment,
    DeploymentKey,
    Organization,
    Project,
    Run,
    RunCallback,
    RunScore,
    Thread,
    WorkflowVersion,
)
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound, Unauthorized
from agentcanvas.ids import new_id
from agentcanvas.ir.commands import UpdateResource
from agentcanvas.ir.models import Workflow
from agentcanvas.project_secrets import unread
from agentcanvas.runtime import nesting, streaming
from agentcanvas.runtime.runner import RunHandle
from agentcanvas.runtime.types import ResumeSpec
from agentcanvas.services import (
    annotation,
    approvers,
    callbacks,
    deployment_oauth,
    enduser_limits,
    gates,
    networks,
    outbound,
    releases,
    rollout,
    version_code,
    version_model,
)
from agentcanvas.services.data_subjects import end_user_label
from agentcanvas.services.deployments import KEY_PREFIX, Check, DeploymentService
from agentcanvas.services.disclosure import AI_HEADER, GeneratedBy, marked
from agentcanvas.services.projects import PROJECT_OF
from agentcanvas.services.redeploy import thread_version
from agentcanvas.services.rollout import OverrideReason
from agentcanvas.services.run_results import ResultRepo, RunResult, from_handle
from agentcanvas.services.share import visitor_hash
from agentcanvas.services.testcases import TestCaseService
from agentcanvas.services.versions import VersionService
from agentcanvas.services.workflows import WorkflowService, project_default_model
from agentcanvas.settings import Settings

router = APIRouter(tags=["deployments"])
public_router = APIRouter(tags=["deployments"])  # deployment API keys, not user sign-in
WAIT_TIMEOUT_S = 300.0


class PublishIn(BaseModel):
    environment: str = Field("prod", pattern=r"^[a-z][a-z0-9-]{0,30}$")
    message: str = Field("", max_length=500)
    override_reason: OverrideReason = Field(
        None, description="admins: publish although the release gate fails (audited)"
    )


class DeploymentOut(BaseModel):
    id: str
    environment: str
    version_id: str
    semver: str
    key_prefix: str | None
    active: bool
    created_at: datetime
    endpoint: str
    tool_drift: dict[str, Any] | None = Field(
        None,
        description="app connector -> the tools its runs leave out because the server changed them since publishing "
        "(added, changed, outcome); cleared when the workflow is published again",
    )
    oauth: bool = Field(False, description="people may also sign in to its endpoints and API with OAuth")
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


class PublishOut(BaseModel):
    deployment: DeploymentOut
    api_key: str | None = Field(
        None, description="shown once: when the deployment is created, or published again after an unpublish"
    )
    checklist: list[Check]
    git: GitSyncOut | None = Field(
        default=None, description="the pull request opened or updated for this version (G-14)"
    )


class DeploymentKeyOut(BaseModel):
    id: str
    name: str
    prefix: str = Field(description="the key's first characters, to tell it from the others")
    created_by: str | None = Field(  # E-8 gave deployments several keys
        description="who made it (none: the single key the deployment had before it could have several)"
    )
    created_at: datetime
    expires_at: datetime | None = Field(description="none: never expires")
    last_used_at: datetime | None = Field(description="the last call made with it, to the minute")
    revoked_at: datetime | None
    active: bool = Field(description="works now: neither revoked nor expired")


class KeyIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    expires_in_days: int | None = Field(None, ge=1, le=3650, description="null: never expires")


class KeyCreated(DeploymentKeyOut):
    api_key: str = Field(description="the key itself: shown this once")


class RotateIn(BaseModel):
    overlap_hours: int = Field(
        0, ge=0, le=720, description="how long the old keys keep working, so callers can move over (0: they stop now)"
    )


class KeyOut(BaseModel):
    api_key: str = Field(description="the new key: shown this once")
    key: DeploymentKeyOut | None = Field(None, description="the new key's details")


def _dep(d: Deployment, v: WorkflowVersion, key_prefix: str | None) -> DeploymentOut:
    return DeploymentOut(
        id=d.id, environment=d.environment, version_id=v.id, semver=v.semver, key_prefix=key_prefix,
        active=d.active, created_at=d.created_at, endpoint=f"/v1/deployments/{d.id}/runs/wait",
        tool_drift=d.tool_drift, oauth=d.oauth is not None, runs_live_code=version_code.runs_live_code(v),
        follows_project_model=version_model.runs_live_model(v),
    )  # fmt: skip


def _key(k: DeploymentKey) -> DeploymentKeyOut:
    now = datetime.now(UTC)
    return DeploymentKeyOut(
        id=k.id, name=k.name, prefix=k.prefix, created_by=k.created_by, created_at=k.created_at,
        expires_at=k.expires_at, last_used_at=k.last_used_at, revoked_at=k.revoked_at,
        active=k.revoked_at is None and (k.expires_at is None or k.expires_at > now),
    )  # fmt: skip


def checker(request: Request, session: AsyncSession, svc: WorkflowService, wf_id: str, project_id: str,
            user: CurrentUser) -> releases.Checker:  # fmt: skip
    """What the release checklist needs from this server: the project's secrets, its test cases run as `user` (not
    behind every person's run in the run queue: someone waits to publish), and the release gate's evaluation."""
    projects = request.app.state.projects
    tests = TestCaseService(session)
    codes = request.app.state.version_code

    async def run_tests(wf: Workflow) -> list[Any]:
        cases = await tests.list(wf_id)
        return await tests.run(
            request.app.state.runner,
            wf,
            cases,
            lambda g: _context(wf, g, user),
            user_id=user.id,
            priority="normal",
            unattended=True,
            code_commit=version_code.current_commit(),  # what the release will run, not the live workspace
        )

    async def evaluate(gate: Any, wf: Workflow, live: Any, commit: str | None) -> Check:
        state = request.app.state
        return await gates.evaluate(state.db, state.experiments, gate, wf, live, user.id, commit)

    return releases.Checker(
        workflows=svc, secrets=lambda env: set(projects.secrets_for(project_id, env)),
        unread=lambda env: unread(projects.secrets_for(project_id, env)),
        variables=lambda env: set(projects.variables_for(project_id, env)), demo=projects.resources_class is not None,
        run_tests=run_tests, evaluate=evaluate, code=lambda wf, vid, commit: codes.using(wf, project_id, vid, commit),
        compare=lambda live, version: codes.changes(project_id, live, version),
    )  # fmt: skip


async def check_environment(session: AsyncSession, org_id: str, environment: str) -> None:
    """The environment is one of the organisation's, when it keeps a list."""
    org = await session.get(Organization, org_id)
    if org is not None and org.environments and environment not in org.environments:
        raise InvalidInput(
            f"'{environment}' is not one of this organisation's environments ({', '.join(org.environments)}); "
            "an admin adds it in Settings > Organisation"
        )


def pending_response(req: Any, out: releases.ReleaseRequestOut, checks: list[Check]) -> JSONResponse:
    """202: the release waits for the environment's approvers (the request, with its evidence)."""
    body = releases.ReleasePendingOut(request=out, checklist=checks)
    return JSONResponse(status_code=202, content=body.model_dump(mode="json"))


async def gate_failed(
    request: Request, checked: releases.Checked, wf_id: str, project_id: str, environment: str, user: CurrentUser
) -> None:
    """`gate.failed` when the release gate stopped this release (committed on its own: the release is refused)."""
    gate = checked.gate
    if gate is None or gate.ok or checked.gate_id is None:
        return
    data = {"workflow_id": wf_id, "environment": environment, "gate_id": checked.gate_id, "requested_by": user.id}
    await outbound.emit_detached(request.app.state.db, user.org_id, project_id, "gate.failed", data)


PENDING = {202: {"model": releases.ReleasePendingOut, "description": "the environment needs approval: it waits"}}


@router.post(
    "/workflows/{wf_id}/publish",
    response_model=PublishOut,
    responses=PENDING,  # type: ignore[arg-type]
    dependencies=[Depends(idempotency.for_user)],
)
async def publish(
    wf_id: str,
    body: PublishIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> Any:
    """Pre-publish checklist (validation, policies, secrets, test cases), then pin the draft as a version behind a
    key. When the environment's rule asks for approvals, the version is pinned and waits for them (202)."""
    view = await svc.get(wf_id)
    project_id = view.row.project_id
    may_change(user, body.environment)  # a token confined to some environments (SEC-5)
    await check_environment(session, user.org_id, body.environment)
    rel = releases.ReleaseService(session)
    rule = await rel.require(user.org_id, wf_id, body.environment, "publish")  # before anything is checked or pinned
    # connectors browsed before tool fingerprints were recorded get them now, so the version pins its tools (E-4)
    if refreshed := await refresh_pins(request, view.workflow, project_id):
        fill = [UpdateResource(id=rid, patch={"config": {"discovered": tools}}) for rid, tools in refreshed.items()]
        view, _ = await svc.apply_commands(wf_id, list(fill), view.row.version)
        note(request, pinned_tools_of=sorted(r.name for r in view.workflow.resources if r.id in refreshed))
    # blocks that take a saved prompt get the text its label points at now, so what is checked is what is pinned
    view, synced = await sync_draft(svc, session, wf_id)
    if synced:
        note(request, prompts_synced=synced)
    # and blocks that follow the project's model get the one it has now, which the version keeps
    project_model = await project_default_model(session, project_id)
    wf = version_model.resolved(view.workflow, project_model)
    commit = await workspace_commit(request, session, wf_id)
    evaluated = view.row.ir_hash
    checked = await releases.check(
        session, checker(request, session, svc, wf_id, project_id, user), wf_id=wf_id, project_id=project_id,
        org_id=user.org_id, wf=wf, environment=body.environment, commit=commit, user_id=user.id,
        override_reason=body.override_reason, may_override=user.role == "admin",
    )  # fmt: skip
    if checked.evaluated:
        # what gets pinned must be exactly what was evaluated: the draft or workspace may have moved meanwhile
        await session.refresh(view.row)
        if view.row.ir_hash != evaluated or await workspace_commit(request, session, wf_id) != commit:
            raise Conflict("the workflow changed while it was being evaluated; publish again")
    if checked.overridden:
        note(request, **checked.overridden)
    await gate_failed(request, checked, wf_id, project_id, body.environment, user)
    checked.refuse_if_failed("publish")
    checks = checked.checks
    version, _ = await VersionService(session).create(
        wf_id, message=body.message or f"published to {body.environment}", workspace_commit=commit,
        created_by=user.id, reuse_unchanged=True, project_model=project_model,
    )  # fmt: skip
    if rule.needs_approval:
        req = await rel.request(
            view.row, version, body.environment, rule, user.id, action="publish", checked=checked,
            message=body.message, override_reason=body.override_reason,
        )  # fmt: skip
        note(request, environment=body.environment, version=version.semver, release_request=req.id)
        out = await releases.request_out(session, req, view.row, version, user.id, user.role)
        return pending_response(req, out, checks)
    dep, key = await rel.release(view.row, body.environment, version, user.id, action="publish", message=body.message)
    note(request, environment=body.environment, version=version.semver, deployment=dep.id)  # the record's history
    prefix = (await DeploymentService(session).newest_prefixes([dep.id])).get(dep.id)
    out = PublishOut(deployment=_dep(dep, version, prefix), api_key=key, checklist=checks)
    out.git = await sync_after_version(request, session, wf_id, version, "publish")  # G-14: never fails the publish
    return out


@router.get("/workflows/{wf_id}/deployments", response_model=list[DeploymentOut])
async def list_deployments(wf_id: str, session: AsyncSession = Depends(get_session)) -> list[DeploymentOut]:
    svc = DeploymentService(session)
    found = await svc.list(wf_id)
    prefixes = await svc.newest_prefixes([d.id for d, _ in found])
    return [_dep(d, v, prefixes.get(d.id)) for d, v in found]


@router.get("/deployments/{dep_id}/keys", response_model=list[DeploymentKeyOut])
async def list_deployment_keys(
    dep_id: str, session: AsyncSession = Depends(get_session), pages: paging.Pager = paging.pager()
) -> list[DeploymentKeyOut]:
    """The deployment's API keys, newest first, with revoked and expired ones (builders)."""
    svc = DeploymentService(session)
    await svc.require(dep_id)
    return [_key(k) for k in pages.window(await svc.keys(dep_id), lambda k: k.id)]


@router.post("/deployments/{dep_id}/keys", response_model=KeyCreated, status_code=201)
async def create_deployment_key(
    dep_id: str,
    body: KeyIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> KeyCreated:
    """Another key for the deployment, next to the ones that work already (shown once). To replace a key without
    downtime: make a new one, move the callers to it, then revoke the old one."""
    row, value = await DeploymentService(session).add_key(dep_id, body.name, user.id, body.expires_in_days)
    note(request, key=row.id, prefix=row.prefix, name=row.name, expires_at=row.expires_at)
    return KeyCreated(**_key(row).model_dump(), api_key=value)


@router.delete("/deployments/{dep_id}/keys/{key_id}", status_code=204)
async def revoke_deployment_key(
    dep_id: str, key_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> Response:
    """Revoke a key: calls with it are refused at once, on every server."""
    row = await DeploymentService(session).revoke_key(dep_id, key_id)
    note(request, key=row.id, prefix=row.prefix, name=row.name)
    return Response(status_code=204)


@router.post("/deployments/{dep_id}/rotate-key", response_model=KeyOut)
async def rotate_key(
    dep_id: str,
    request: Request,
    body: RotateIn | None = None,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> KeyOut:
    """A new key; the deployment's other keys stop working at once, or after `overlap_hours`."""
    overlap = body.overlap_hours if body else 0
    row, value = await DeploymentService(session).rotate(dep_id, user.id, overlap)
    note(request, key=row.id, prefix=row.prefix, overlap_hours=overlap)
    return KeyOut(api_key=value, key=_key(row))


class CallbackSecretOut(BaseModel):
    callback_secret: str = Field(description="shown once: the receiver checks each callback's signature with it")


@router.post("/deployments/{dep_id}/callback-secret", response_model=CallbackSecretOut)
async def rotate_callback_secret(
    dep_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> CallbackSecretOut:
    """Create the secret that signs this deployment's run callbacks, or replace it (the old one stops signing at
    once, also for callbacks still waiting to be delivered). Runs can ask for a callback once it exists."""
    dep = await DeploymentService(session).require(dep_id)
    return CallbackSecretOut(callback_secret=await callbacks.set_secret(session, request.app.state.keyring, dep))


SCOPE = Annotated[str, StringConstraints(pattern=r"^[\x21\x23-\x5b\x5d-\x7e]{1,200}$")]  # RFC 6749 scope-token


class OAuthIn(BaseModel):
    enabled: bool = Field(
        description="people may sign in to the MCP, A2A and AG-UI endpoints and the deployment API; keys keep working"
    )
    issuer: str | None = Field(
        None, max_length=2000, description="the authorization server (its `iss`); none: the one people sign in with"
    )
    audience: str | None = Field(
        None, max_length=2000,
        description="also accepted as the token's audience besides the endpoint's own address (an identity provider "
        "that cannot issue tokens for an address, e.g. api://agentcanvas)",
    )  # fmt: skip
    scopes: list[SCOPE] = Field(
        default_factory=lambda: [deployment_oauth.DEFAULT_SCOPE], max_length=20,
        description="the scopes a token must have, every one (empty: none)",
    )  # fmt: skip


class OAuthOut(BaseModel):
    enabled: bool
    issuer: str | None = Field(description="the issuer set for this deployment (none: the server's)")
    authorization_server: str | None = Field(description="the issuer tokens must come from")
    audience: str | None
    scopes: list[str]
    mcp_resource: str = Field(description="the MCP endpoint's resource identifier: its tokens' audience")
    a2a_resource: str = Field(description="the A2A endpoint's resource identifier: its tokens' audience")
    ag_ui_resource: str = Field(description="the AG-UI endpoint's resource identifier: its tokens' audience")
    api_resource: str = Field(
        description="the deployment API's resource identifier (runs/wait and the others): its tokens' audience"
    )
    mcp_metadata: str = Field(description="the MCP endpoint's protected resource metadata (RFC 9728)")
    a2a_metadata: str = Field(description="the A2A endpoint's protected resource metadata")
    ag_ui_metadata: str = Field(description="the AG-UI endpoint's protected resource metadata")
    api_metadata: str = Field(description="the deployment API's protected resource metadata")


API = "deployment_api"  # the deployment API's routes (runs/wait, runs/{run_id}, …): one resource for all of them


def _address(request: Request, route: str, dep_id: str) -> str:
    """The public address of a deployment's endpoint; the deployment API's is the deployment's own, under which all
    its routes are (a resource identifier names the API, not one of its runs)."""
    if route == API:
        return api_url(request, "api_run_start", dep_id=dep_id).removesuffix("/runs")
    return api_url(request, route, dep_id=dep_id)


def oauth_resource(request: Request, route: str, dep_id: str) -> str:
    """The resource identifier of a deployment's endpoint (MCP, A2A, AG-UI, or `API`): its public address. Tokens
    are bound to it, so in production it must not come from the request's Host header (a token issued for another
    server, replayed with that server's name as Host, would match): AGENTCANVAS_PUBLIC_URL is required there."""
    s: Settings = request.app.state.settings
    if not s.public_url and (s.env in ("staging", "prod") or s.edition == "hosted"):
        raise Conflict("OAuth sign-in needs AGENTCANVAS_PUBLIC_URL: access tokens are bound to the public address")
    return _address(request, route, dep_id)


def oauth_scopes(cfg: deployment_oauth.OAuthConfig, route: str) -> list[str]:
    """The scopes an endpoint's tokens may carry (its metadata's `scopes_supported`): the deployment's, and for the
    deployment API the one that only reads."""
    extra = [deployment_oauth.READ_SCOPE] if route == API else []
    return list(dict.fromkeys([*cfg.scopes, *extra]))


def _oauth_out(request: Request, dep: Deployment) -> OAuthOut:
    cfg = deployment_oauth.config(dep.oauth)
    mcp, a2a = _address(request, "mcp_endpoint", dep.id), _address(request, "a2a_endpoint", dep.id)
    ag_ui, rest = _address(request, "api_ag_ui", dep.id), _address(request, API, dep.id)
    settings = request.app.state.settings
    issuer = deployment_oauth.issuer_of(cfg, settings) if cfg else settings.oidc_issuer
    meta = deployment_oauth.metadata_url
    return OAuthOut(
        enabled=cfg is not None, issuer=cfg.issuer if cfg else None, authorization_server=issuer,
        audience=cfg.audience if cfg else None, scopes=cfg.scopes if cfg else [deployment_oauth.DEFAULT_SCOPE],
        mcp_resource=mcp, a2a_resource=a2a, ag_ui_resource=ag_ui, api_resource=rest,
        mcp_metadata=meta(mcp), a2a_metadata=meta(a2a), ag_ui_metadata=meta(ag_ui), api_metadata=meta(rest),
    )  # fmt: skip


def access_tokens(request: Request) -> deployment_oauth.AccessTokens:
    tokens = getattr(request.app.state, "access_tokens", None)
    if tokens is None:
        tokens = request.app.state.access_tokens = deployment_oauth.AccessTokens(request.app.state.settings)
    return tokens


@router.get("/deployments/{dep_id}/oauth", response_model=OAuthOut)
async def get_deployment_oauth(dep_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> OAuthOut:
    """Whether people may sign in to the deployment's endpoints and API with OAuth, and the addresses a client and
    the identity provider need."""
    return _oauth_out(request, await DeploymentService(session).require(dep_id))


@router.put("/deployments/{dep_id}/oauth", response_model=OAuthOut)
async def put_deployment_oauth(
    dep_id: str,
    body: OAuthIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> OAuthOut:
    """Let people sign in to the deployment's MCP, A2A and AG-UI endpoints and its API with an access token from the
    identity provider (OAuth 2.1, the MCP authorization spec), or stop it. The keys keep working either way. Turning it
    on checks that the issuer's signing keys can be loaded (502 otherwise)."""
    svc = DeploymentService(session)
    await svc.require(dep_id)
    if not body.enabled:
        dep = await svc.set_oauth(dep_id, None)
        note(request, enabled=False)
        return _oauth_out(request, dep)
    issuer = deployment_oauth.check_issuer_url(body.issuer) if body.issuer and body.issuer.strip() else None
    effective = issuer or settings.oidc_issuer
    if not effective:
        raise InvalidInput("name the issuer: this server has no sign-in issuer (AGENTCANVAS_OIDC_ISSUER) to use")
    if "offline_access" in body.scopes:  # a client asks for refresh tokens itself; it is not the resource's to require
        raise InvalidInput("offline_access is not a scope a deployment can require")
    oauth_resource(request, "mcp_endpoint", dep_id)  # refused in production without a public address
    await access_tokens(request).check(effective)
    audience = body.audience.strip() if body.audience and body.audience.strip() else None
    cfg = deployment_oauth.OAuthConfig(issuer=issuer, audience=audience, scopes=list(dict.fromkeys(body.scopes)))
    dep = await svc.set_oauth(dep_id, cfg.model_dump())
    note(request, enabled=True, issuer=effective, audience=audience, scopes=cfg.scopes)
    return _oauth_out(request, dep)


@router.get("/deployments/{dep_id}/limits", response_model=enduser_limits.EndUserLimits)
async def get_deployment_limits(dep_id: str, session: AsyncSession = Depends(get_session)) -> Any:
    """The deployment's limits for each of its end users (null: none): API callers by the `user_id` they pass or the
    person signed in with OAuth, and share link visitors."""
    return enduser_limits.of(await DeploymentService(session).require(dep_id))


@router.put("/deployments/{dep_id}/limits", response_model=enduser_limits.EndUserLimits)
async def put_deployment_limits(
    dep_id: str, body: enduser_limits.EndUserLimits, request: Request, session: AsyncSession = Depends(get_session)
) -> Any:
    """Set the deployment's limits for each end user (every field; null: no limit). A call over one answers 429 with
    `Retry-After` before its run starts."""
    dep = await DeploymentService(session).require(dep_id)
    dep.limits = None if body.empty else body.model_dump(exclude_none=True)
    await session.commit()
    note(request, **body.model_dump())
    return body


@router.delete("/deployments/{dep_id}", status_code=204)
async def unpublish(dep_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    await DeploymentService(session).unpublish(dep_id)
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------ public API ----
CALLBACK_HELP = (
    "an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret"
)


class ApiRunIn(BaseModel):
    input: dict[str, Any] = Field(default_factory=dict)
    thread_id: str | None = Field(None, description="continue a conversation this deployment started")
    context: dict[str, Any] = Field(default_factory=dict)
    user_id: str | None = Field(
        None, description="your end user's id; context fields with source 'user' get api:<deployment>:<user_id>"
    )
    metadata: dict[str, Annotated[str, StringConstraints(max_length=200)]] = Field(
        default_factory=dict, max_length=20, description="labels for this run; online evaluators can filter on them"
    )
    callback_url: str | None = Field(default=None, max_length=2000, description=CALLBACK_HELP)


class ApiResumeIn(BaseModel):
    value: Any = None
    interrupt_id: str | None = Field(
        None,
        max_length=200,
        description="the pause this answers (an id from the run's interrupts); may be left out only while one waits",
    )
    callback_url: str | None = Field(default=None, max_length=2000, description=CALLBACK_HELP)


class ApiResult(BaseModel):
    run_id: str
    thread_id: str
    status: Literal["success", "interrupted", "error", "cancelled", "running"]
    output: dict[str, Any] | None = None
    interrupts: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None
    continued_as: str | None = Field(
        default=None,
        description="for a paused run whose pause was answered since: the id of the run that went on from it (the "
        "newest, when it paused again), which GET answers too",
    )
    continued_status: Literal["success", "interrupted", "error", "cancelled", "running"] | None = Field(
        default=None, description="how the run named in `continued_as` is"
    )
    generated_by: GeneratedBy = Field(
        default_factory=GeneratedBy, description="marks the output as AI-generated (AI Act Art. 50)"
    )


async def _caller(
    request: Request,
    session: AsyncSession,
    dep_id: str,
    authorization: str | None,
    oauth: str | None = API,
    reading: bool = False,
) -> tuple[Deployment, Workflow]:
    """The key's deployment and workflow, after counting the request against the deployment's and the project's
    rate limits (429 when over). The organisation's IP allow-list comes first, so a caller outside it cannot even
    learn whether a key is valid. `oauth`: the endpoint (MCP, A2A, AG-UI or the deployment API) whose callers may
    also sign in with an access token when the deployment allows it (E-11); `reading`: the call only reads, so the
    read scope is enough."""
    await networks.check_deployment(request, session, dep_id, "deployment key")
    svc = DeploymentService(session)
    dep = await session.get(Deployment, dep_id) if oauth else None
    cfg = deployment_oauth.config(dep.oauth) if dep is not None and dep.active else None
    if oauth and dep is not None and cfg is not None:
        dep, wf = await _signed_in(request, svc, dep, cfg, oauth, authorization, reading)
    else:
        dep, wf = await svc.authenticate(dep_id, authorization)
    await count_call(request, session, dep, wf)
    return dep, wf


async def _signed_in(
    request: Request,
    svc: DeploymentService,
    dep: Deployment,
    cfg: deployment_oauth.OAuthConfig,
    route: str,
    authorization: str | None,
    reading: bool = False,
) -> tuple[Deployment, Workflow]:
    """A call of an endpoint that takes OAuth: a deployment key as always, else an access token for this endpoint.
    Every refusal names where to sign in (`WWW-Authenticate`, RFC 9728), so a client can find it on its own."""
    scheme, _, token = (authorization or "").partition(" ")
    token = token.strip() if scheme.lower() == "bearer" else ""
    try:
        resource = oauth_resource(request, route, dep.id)
    except Conflict as exc:  # the public address was unset since: keys still work, access tokens cannot be checked
        if token.startswith(KEY_PREFIX):
            return await svc.authenticate(dep.id, authorization)
        raise Unauthorized(exc.detail) from None
    meta = deployment_oauth.metadata_url(resource)
    ask = deployment_oauth.challenge(meta, cfg.scopes)
    if not token:
        raise Unauthorized("sign in: send Authorization: Bearer <access token or deployment key>", challenge=ask)
    if token.startswith(KEY_PREFIX):
        try:
            return await svc.authenticate(dep.id, authorization)
        except Unauthorized as exc:
            raise Unauthorized(exc.detail, challenge=ask) from None
    issuer = deployment_oauth.issuer_of(cfg, request.app.state.settings)
    if issuer is None:
        raise Unauthorized("this deployment's sign-in has no issuer: set one in its OAuth settings", challenge=ask)
    audiences = [resource, *([cfg.audience] if cfg.audience else [])]
    enough = deployment_oauth.READ_SCOPE if reading else None
    try:
        who = await access_tokens(request).verify(
            token, issuer=issuer, audiences=audiences, scopes=cfg.scopes, enough=enough
        )
    except deployment_oauth.InvalidToken as exc:
        bad = deployment_oauth.challenge(meta, cfg.scopes, "invalid_token", exc.detail)
        raise Unauthorized(exc.detail, challenge=bad) from None
    except deployment_oauth.InsufficientScope as exc:
        bad = deployment_oauth.challenge(meta, cfg.scopes, "insufficient_scope", exc.detail)
        raise Forbidden(exc.detail, challenge=bad) from None
    wf = await svc.pinned(dep)
    request.state.signed_in = who  # the audit entry names them (api/audit.py)
    return dep, wf


def signed_in(request: Request) -> deployment_oauth.SignedIn | None:
    """The person who signed in with OAuth to call the deployment (E-11); None for a key holder."""
    return getattr(request.state, "signed_in", None)


def bound_end_user(request: Request, dep: Deployment) -> str | None:
    """The end user a signed-in caller is: they may continue only their own conversations. None for a key holder,
    who acts for the deployment's owner and may continue any of its conversations."""
    who = signed_in(request)
    return end_user_label(dep.id, who.user_id) if who else None


def own_files(request: Request) -> str | None:
    """The mark on a signed-in person's uploads: their runs may use those (and the ones uploaded with a key), never
    another person's. Like a share link visitor's, which can never be the same (a visitor's secret has no ':')."""
    who = signed_in(request)
    return visitor_hash(f"oauth:{who.user_id}") if who else None


async def count_call(
    request: Request, session: AsyncSession, dep: Deployment, wf: Workflow, *extra: tuple[str, int]
) -> None:
    """Count a call of the deployment (by key, MCP, A2A or share link) against its and its project's rate limits,
    and any `extra` (key, limit) buckets, e.g. a share link's per-client one (429 when over)."""
    from agentcanvas.db.models import WorkflowRow

    row = await session.get(WorkflowRow, dep.workflow_id)
    if row is not None:
        PROJECT_OF[wf.id] = row.project_id
    settings = await request.app.state.org_settings.for_project(
        request.app.state.settings, row.project_id if row else None
    )
    per_key = settings.rate_limit_by_environment.get(dep.environment, settings.rate_limit_per_deployment)
    await request.app.state.ratelimit.hit(
        (f"deployment:{dep.id}", per_key),
        (f"project:{row.project_id if row else dep.workflow_id}", settings.rate_limit_per_project),
        *extra,
    )


async def keyed_call(request: Request, session: AsyncSession, dep: Deployment) -> None:
    """Claim the request's `Idempotency-Key` for its caller: the deployment's key holders, or one person signed in
    to it (api/idempotency.py)."""
    from agentcanvas.db.repositories import ScopeRepo

    who = signed_in(request)
    scope = f"deployment:{dep.id}:{f'user:{who.user_id}' if who else 'key'}"
    await idempotency.begin(request, lambda: ScopeRepo(session).org_of("deployment", dep.id), scope)


async def _api_context(session: AsyncSession, dep: Deployment, wf: Workflow, body: ApiRunIn) -> dict[str, Any]:
    """Identity fields come from the key's deployment (tenant) and the caller's `user_id`, never from `context`.
    The caller's end users live under the deployment ("api:<deployment>:<user_id>"), so a key holder cannot
    pass an organisation member's id and reach that member's memories."""
    from agentcanvas.db.models import WorkflowRow

    row = await session.get(WorkflowRow, dep.workflow_id)
    project = await session.get(Project, row.project_id) if row else None
    end_user = end_user_label(dep.id, body.user_id) if body.user_id else f"api:{dep.id}"
    user = CurrentUser(id=end_user, org_id=project.org_id if project else "", role="api")
    return _context(wf, body.context, user)


async def _start(
    request: Request,
    session: AsyncSession,
    dep_id: str,
    body: ApiRunIn,
    auth: str | None,
    caller: tuple[Deployment, Workflow] | None = None,
    labels: dict[str, str] | None = None,
    keyed: bool = False,
) -> RunHandle:
    """Start a run of the deployment. `caller`: the deployment and workflow its key already unlocked (and counted
    against the rate limits) in this request. `keyed`: the request may carry an `Idempotency-Key` (not a stream)."""
    dep, wf = caller or await _caller(request, session, dep_id, auth)
    if keyed:
        await keyed_call(request, session, dep)
    if (who := signed_in(request)) is not None:  # a signed-in person is the run's end user, whatever the body says
        body = body.model_copy(update={"user_id": who.user_id})
    version_id = dep.version_id
    callback = await _callback_url(request, session, dep, body.callback_url)
    who = end_user_label(dep.id, body.user_id) if body.user_id else None
    if body.thread_id:
        thread = await own_thread(session, dep, body.thread_id, bound_end_user(request, dep))
        who = who or thread.end_user
        wf, version_id = await _continue_on(session, dep, wf, body.thread_id)
    else:  # a new conversation: a canary's share of them runs its candidate (AIQ-03)
        wf, version_id = await rollout.serve(session, dep, wf, who)
    await enduser_limits.check(request, session, dep, who)  # AIQ-09: each end user's share of the deployment
    h = await request.app.state.runner.start(
        wf, thread_id=body.thread_id, input=body.input, context=await _api_context(session, dep, wf, body),
        deployment_id=dep.id, version_id=version_id, labels={**body.metadata, **(labels or {})},
        caller_run_id=nesting.caller(request.headers.get(nesting.HEADER)),
        end_user=end_user_label(dep.id, body.user_id) if body.user_id else None, visitor_hash=own_files(request),
    )  # fmt: skip
    await _add_callback(session, dep, h, callback)
    return h


async def _callback_url(request: Request, session: AsyncSession, dep: Deployment, url: str | None) -> str | None:
    """The run's callback address, checked before the run starts (422 when it may not be used). Only for key holders:
    a callback is signed with the deployment's secret, which the deployment's own systems trust, so a signed-in
    person may not have one sent where they choose (they read their result with `GET .../runs/{run_id}`)."""
    if url is None:
        return None
    if signed_in(request) is not None:
        raise InvalidInput("callback_url needs a deployment key; read the result with GET …/runs/{run_id}")
    await callbacks.require_secret(session, dep)
    return await callbacks.check_url(url, request.app.state.settings.edition == "hosted")


async def _add_callback(session: AsyncSession, dep: Deployment, h: RunHandle, url: str | None) -> None:
    if url is not None:
        session.add(RunCallback(run_id=h.run_id, deployment_id=dep.id, url=url))
        await session.commit()


async def own_run(session: AsyncSession, dep: Deployment, run_id: str, end_user: str | None) -> str:
    """The conversation of a run of this deployment (its thread id). Another deployment's run, and for a signed-in
    caller (`end_user`) another person's, is the same 404 as an unknown one."""
    q = select(Thread.id, Thread.end_user).join(Run, Run.thread_id == Thread.id)
    row = (await session.execute(q.where(Run.id == run_id, Thread.deployment_id == dep.id))).first()
    if row is None or (end_user is not None and row.end_user != end_user):
        raise NotFound(f"run '{run_id}' not found")
    return row.id


async def own_thread(session: AsyncSession, dep: Deployment, thread_id: str, end_user: str | None = None) -> Thread:
    """A conversation this deployment started. Any other (unknown, another deployment's, another organisation's)
    is the same 404, so a key holder cannot learn which thread ids exist elsewhere (S-6). `end_user`: a signed-in
    caller's, who may continue only the conversations they started (another person's is the same 404)."""
    t = await session.scalar(select(Thread).where(Thread.id == thread_id, Thread.deployment_id == dep.id))
    if t is None or (end_user is not None and t.end_user != end_user):
        raise NotFound(f"thread '{thread_id}' not found for this deployment")
    return t


async def _continue_on(session: AsyncSession, dep: Deployment, wf: Workflow, thread_id: str) -> tuple[Workflow, str]:
    """A conversation continues on the deployment's version only if that version can resume it (FR-X-10)."""
    current = await session.get(WorkflowVersion, dep.version_id)
    ver = await thread_version(session, thread_id, current) if current else None
    if ver is None or ver.id == dep.version_id:
        return wf, dep.version_id
    return Workflow.model_validate(ver.ir), ver.id


async def _result(h: RunHandle) -> ApiResult:
    await held.release("waiting for a run")  # which needs connections itself to end
    try:
        await asyncio.wait_for(h.done.wait(), WAIT_TIMEOUT_S)
    except TimeoutError:
        return ApiResult(run_id=h.run_id, thread_id=h.thread_id, status="running")
    return api_result(from_handle(h))


def api_result(res: RunResult) -> ApiResult:
    return ApiResult(**asdict(res))


@public_router.post(
    "/deployments/{dep_id}/runs/wait", response_model=ApiResult, dependencies=[Depends(idempotency.accepts_key)]
)
async def api_run_wait(
    dep_id: str,
    body: ApiRunIn,
    request: Request,
    response: Response,
    authorization: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
) -> ApiResult:
    """Run the published version and return its final state (or its pending interrupts). After 5 minutes it answers
    `status: running`; the result is then read with `GET .../runs/{run_id}`."""
    h = await _start(request, session, dep_id, body, authorization, keyed=True)
    response.headers.update(AI_HEADER)
    await session.close()  # no connection held while the run works
    return await _result(h)


Caller = tuple[Deployment, Workflow]


def deployment_caller(route: str = API, *, reading: bool = False) -> Callable[..., Awaitable[Caller]]:
    """A dependency: the deployment and workflow of the request's key or access token (for `route`; `reading`: the
    read scope is enough), checked before the body is read, so a request without them is refused (401) first."""

    async def caller(
        dep_id: str,
        request: Request,
        authorization: str | None = Header(None),
        session: AsyncSession = Depends(get_session),
    ) -> Caller:
        return await _caller(request, session, dep_id, authorization, route, reading)

    return caller


api_caller, api_reader = deployment_caller(), deployment_caller(reading=True)


@public_router.post("/deployments/{dep_id}/files", response_model=FileOut, status_code=201)
async def api_upload(
    request: Request,
    file: Annotated[UploadFile, File(description="an image, PDF, .docx or text file")],
    caller: Caller = Depends(api_caller),
    session: AsyncSession = Depends(get_session),
) -> FileOut:
    """Upload a file for the workflow's file input, with the deployment's key (N-4): the answer is the reference to
    put in the run's input, instead of sending the bytes inline as base64. Its media types and the size limit are the
    ones of the file input; only a workflow that has one takes files."""
    from agentcanvas.db.models import WorkflowRow
    from agentcanvas.services.share import attach_shape

    dep, wf = caller
    shape = attach_shape(wf)
    if shape is None:
        raise InvalidInput("this deployment's workflow has no file input")
    row = await session.get(WorkflowRow, dep.workflow_id)
    if row is None:
        raise NotFound("this deployment's workflow no longer exists")
    files = file_service(request, session)
    stored = await files.add(
        row.project_id, file.filename, await read_upload(file, files), source="api", deployment_id=dep.id,
        visitor_hash=own_files(request), accept=shape.accept,
    )  # fmt: skip
    note(request, file=stored.id, media_type=stored.media_type, size=stored.size)
    return file_out(stored)


@public_router.post("/deployments/{dep_id}/runs/stream")
async def api_run_stream(
    dep_id: str,
    body: ApiRunIn,
    request: Request,
    authorization: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Run the published version, streaming canonical events (SSE); RUN_FINISHED carries `generated_by`. When a
    safety block or an organisation output guard checks the answer, only the steps and the checked outcome stream
    (no text, state or tool calls written before the check)."""
    h = await _start(request, session, dep_id, body, authorization)
    # a safety check covers the answer: what is written before it is checked does not leave (AIQ-02b)
    guarded = h.workflow is not None and streaming.guarded(h.workflow, h)
    events = streaming.public_events(
        request.app.state.runner.subscribe(h.run_id), guarded=guarded, checked=streaming.output_guarded(h)
    )
    return StreamingResponse(
        _sse(marked(events)),
        media_type="text/event-stream",
        headers={**SSE_HEADERS, "x-run-id": h.run_id, "x-thread-id": h.thread_id, **AI_HEADER},
    )


class FeedbackIn(BaseModel):
    rating: Literal["up", "down"]
    comment: str = Field(default="", max_length=2000)


@public_router.post(
    "/deployments/{dep_id}/runs",
    response_model=ApiResult,
    status_code=202,
    dependencies=[Depends(idempotency.accepts_key)],
)
async def api_run_start(
    dep_id: str,
    body: ApiRunIn,
    request: Request,
    response: Response,
    authorization: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
) -> ApiResult:
    """Start a run of the published version and answer at once (202, `status: running`): read its result later with
    `GET .../runs/{run_id}` (its address is in `Location`), from any server."""
    h = await _start(request, session, dep_id, body, authorization, keyed=True)
    response.headers["Location"] = api_url(request, "api_run_get", dep_id=dep_id, run_id=h.run_id)
    return ApiResult(run_id=h.run_id, thread_id=h.thread_id, status="running")


@public_router.get("/deployments/{dep_id}/runs/{run_id}", response_model=ApiResult, name="api_run_get")
async def api_run_get(
    run_id: str,
    request: Request,
    caller: Caller = Depends(api_reader),
    session: AsyncSession = Depends(get_session),
) -> ApiResult:
    """A run of this deployment: `running` while it works (or waits for a run slot), then its output, the pauses it
    waits for, or its error. A paused run stays `interrupted`; once its pause is answered, `continued_as` names the
    run that went on: read that one for the final output. Any server answers; a run another deployment made (or,
    signed in, another person) is not found."""
    dep = caller[0]
    if (mine := bound_end_user(request, dep)) is not None:  # polled often: a key holder's needs no extra query
        await own_run(session, dep, run_id, mine)
    found = await ResultRepo(session, request.app.state.runner).of(run_id, dep.id)
    if found is None:
        raise NotFound(f"run '{run_id}' not found")
    return api_result(found)


class CancelOut(BaseModel):
    cancelled: bool = Field(description="the run was stopped, or will be")
    pending: bool = Field(description="it runs on another server, which stops it within a few seconds")


@public_router.post("/deployments/{dep_id}/runs/{run_id}/cancel", response_model=CancelOut, status_code=202)
async def api_run_cancel(
    run_id: str,
    request: Request,
    caller: Caller = Depends(api_caller),
    session: AsyncSession = Depends(get_session),
) -> CancelOut:
    """Stop a run of this deployment, wherever it runs. A run that already ended answers `cancelled: false`."""
    dep = caller[0]
    if (mine := bound_end_user(request, dep)) is not None:  # polled often: a key holder's needs no extra query
        await own_run(session, dep, run_id, mine)
    found = await ResultRepo(session, request.app.state.runner).of(run_id, dep.id)
    if found is None:
        raise NotFound(f"run '{run_id}' not found")
    # a run a restart stopped continues as another run: that one is stopped
    return CancelOut(**await stop_run(session, request.app.state.runner, found.run_id))


@public_router.post("/deployments/{dep_id}/runs/{run_id}/feedback", status_code=204)
async def api_feedback(
    run_id: str,
    body: FeedbackIn,
    request: Request,
    caller: Caller = Depends(api_caller),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Your end user's thumbs up or down on a run's answer (a later rating replaces the earlier one). A thumbs-down
    puts the run in the annotation queues that ask for them."""
    dep = caller[0]
    thread_id = await own_run(session, dep, run_id, bound_end_user(request, dep))
    await session.execute(delete(RunScore).where(RunScore.run_id == run_id, RunScore.source == "feedback"))
    down = body.rating == "down"
    session.add(
        RunScore(
            id=new_id("rsc"),
            run_id=run_id,
            thread_id=thread_id,
            workflow_id=dep.workflow_id,
            deployment_id=dep.id,
            evaluator="user feedback",
            source="feedback",
            score=0.0 if down else 1.0,
            passed=not down,
            comment=body.comment,
            created_by="api",
        )
    )
    await session.commit()
    if down:
        await annotation.route(session, dep.workflow_id, run_id, thread_id, thumbs_down=True)
    return Response(status_code=204)


class ApiEndUserIn(BaseModel):
    user_id: str | None = Field(
        None, min_length=1, max_length=500,
        description="the `user_id` you sent with their runs; left out by a person signed in with OAuth (their own)",
    )  # fmt: skip


def _data_subject(request: Request, body: ApiEndUserIn) -> str:
    """Whose data an erase or export is for: the `user_id` a key holder names, or the signed-in person's own (they
    may name no one else)."""
    who = signed_in(request)
    if who is not None:
        if body.user_id is not None and body.user_id != who.user_id:
            raise Forbidden("a person signed in with OAuth can export or erase only their own data")
        return who.user_id
    if body.user_id is None:
        raise InvalidInput("user_id is required: the id you sent with that end user's runs")
    return body.user_id


@public_router.post("/deployments/{dep_id}/end-users/erase", response_model=ErasedEndUserOut)
async def api_erase_end_user(
    body: ApiEndUserIn,
    request: Request,
    caller: Caller = Depends(api_caller),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    """Erase one of your end users (GDPR Art. 17), by the `user_id` you sent with their runs: their conversations on
    this deployment (with feedback), long-term memories and the files their runs used. Answers the counts; an
    end user with nothing left answers zeros. A person signed in with OAuth erases their own."""
    from agentcanvas.db.repositories import ScopeRepo
    from agentcanvas.services.data_subjects import erase_end_user

    dep, user_id = caller[0], _data_subject(request, body)
    org_id = await ScopeRepo(session).org_of("deployment", dep.id) or ""
    counts = await erase_end_user(session, request.app.state.runner, org_id, user_id, dep.id)
    note(request, target=end_user_ref(user_id), **counts)
    return counts


@public_router.post("/deployments/{dep_id}/end-users/export")
async def api_export_end_user(
    body: ApiEndUserIn,
    request: Request,
    caller: Caller = Depends(api_reader),
    session: AsyncSession = Depends(get_session),
) -> JSONResponse:
    """One of your end users' data as JSON (GDPR Art. 15 and 20), by the `user_id` you sent with their runs: their
    conversations on this deployment with each run's input, answer and steps, long-term memories and the files their
    runs used (names and sizes). A person signed in with OAuth exports their own."""
    from agentcanvas.api.v1.org import download
    from agentcanvas.db.repositories import ScopeRepo
    from agentcanvas.services.data_subjects import export_end_user

    dep, user_id = caller[0], _data_subject(request, body)
    org_id = await ScopeRepo(session).org_of("deployment", dep.id) or ""
    data = await export_end_user(session, request.app.state.runner, org_id, user_id, dep.id)
    note(request, target=end_user_ref(user_id), conversations=len(data["conversations"]))
    return download(data, "agentcanvas-end-user.json")


@public_router.post(
    "/deployments/{dep_id}/threads/{thread_id}/resume",
    response_model=ApiResult,
    dependencies=[Depends(idempotency.accepts_key)],
)
async def api_resume(
    dep_id: str,
    thread_id: str,
    body: ApiResumeIn,
    request: Request,
    response: Response,
    authorization: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
) -> ApiResult:
    """Answer a pending interrupt (approval, input) of a conversation this deployment started (signed in: one of
    your own)."""
    dep, wf = await _caller(request, session, dep_id, authorization)
    await keyed_call(request, session, dep)
    response.headers.update(AI_HEADER)
    thread = await own_thread(session, dep, thread_id, bound_end_user(request, dep))
    await enduser_limits.check(request, session, dep, thread.end_user)
    note(request, interrupt_id=body.interrupt_id, payload_sha256=payload_hash(body.value))
    iid = await approvers.check_pending(session, thread_id, body.interrupt_id, approvers.CALLER)
    note(request, interrupt_id=iid)  # the pause it answers, also when the caller named none
    callback = await _callback_url(request, session, dep, body.callback_url)
    wf, version_id = await _continue_on(session, dep, wf, thread_id)
    h = await request.app.state.runner.start(
        wf, thread_id=thread_id, resume=ResumeSpec(body.value, iid),
        deployment_id=dep.id, version_id=version_id, caller_run_id=nesting.caller(request.headers.get(nesting.HEADER)),
        keep_callback=False,
    )  # fmt: skip
    await _add_callback(session, dep, h, callback)
    await session.close()
    return await _result(h)
