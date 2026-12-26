"""/v1 projects as code (DEV-5, `services/manifest.py`): a project's manifest (download), a plan of what applying
files would change (reads only), apply (exactly a reviewed plan, 409 when the project moved since) and a new project
from a manifest. Secrets' values, trigger secrets, tokens and addresses are never in any of them."""

from __future__ import annotations

import asyncio
import shutil
from functools import partial
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import idempotency
from agentcanvas.api.audit import note
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import (
    CurrentUser,
    attachment,
    current_user,
    get_session,
    get_settings_dep,
    org_permissions,
    project_access,
)
from agentcanvas.api.v1.workspace import _off_loop
from agentcanvas.db.models import Evaluator, Project, Thread
from agentcanvas.db.repositories import ProjectMemberRepo, ProjectRepo
from agentcanvas.errors import Conflict, InvalidInput
from agentcanvas.security import permissions
from agentcanvas.services import gates, manifest
from agentcanvas.services.gitsync import slug
from agentcanvas.services.workflows import WorkflowService
from agentcanvas.settings import Settings
from agentcanvas.workspace import remote

router = APIRouter(tags=["projects as code"])


class ManifestDiffOut(BaseModel):
    path: str = Field(description="what changes, as a dotted path (nodes.<id>.config.prompt, value, …)")
    before: Any = None
    after: Any = None


class ManifestItemOut(BaseModel):
    kind: str = Field(description="variable, secret, connection, prompt, library, knowledge_base, knowledge_source, "
                      "workflow, code, evaluator, dataset, test_case, trigger, gate, online_evaluator, deployment or "
                      "policy")  # fmt: skip
    name: str = Field(description="its name: a workflow's folder, then the item's own (support-bot/exact-answer)")
    action: Literal["create", "update", "delete", "none"]
    diff: list[ManifestDiffOut] = Field(default_factory=list)
    skipped: str | None = Field(None, description="why apply leaves it as it is (a secret's value, a release, …)")
    note: str | None = Field(None, description="what to know about it, e.g. 'needs secret'")


class ManifestPlanOut(BaseModel):
    plan_hash: str = Field(description="send it to apply: apply refuses (409) when the plan is no longer this one")
    prune: bool
    items: list[ManifestItemOut]
    summary: dict[str, int] = Field(description="items to create, update, delete, unchanged (none) and skipped")
    warnings: list[str] = Field(default_factory=list)


class ManifestFilesIn(BaseModel):
    files: dict[str, str] | None = Field(None, description="path -> text, as in the downloaded manifest")
    archive: str | None = Field(None, description="or the manifest's zip, base64")


class ManifestPlanIn(ManifestFilesIn):
    prune: bool = Field(False, description="also delete what the files leave out (secrets never)")


class ManifestApplyIn(ManifestPlanIn):
    plan_hash: str = Field(min_length=64, max_length=64, description="the hash of the plan that was reviewed")


class ManifestApplyOut(BaseModel):
    plan_hash: str
    applied: list[ManifestItemOut]
    skipped: list[ManifestItemOut] = Field(description="what the plan said apply leaves, and why")


class ManifestImportIn(ManifestFilesIn):
    name: str | None = Field(None, min_length=1, max_length=100, description="default: the manifest's project name")


class ManifestImportOut(ManifestApplyOut):
    project_id: str
    name: str


class ManifestImportPlanOut(ManifestPlanOut):
    name: str | None = Field(None, description="the manifest's project name, what import uses when it is given none")


class ManifestFilesOut(BaseModel):
    files: dict[str, str]


async def _ctx(
    request: Request, session: AsyncSession, user: CurrentUser, project_id: str, *, in_org: bool = False
) -> manifest.Ctx:
    org_perms = await org_permissions(request, session, user)
    confined = user.token_projects is not None  # a token confined to projects never changes the organisation's

    def org_can(perm: str) -> bool:
        return not confined and perm in org_perms

    settings = request.app.state.settings

    async def snapshot(
        evaluators: list[Evaluator], min_scores: dict[str, float], examples: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        ws = request.app.state.projects.workspace(project_id)
        return await _off_loop(ws, lambda: gates.snapshot(evaluators, min_scores, ws.root, examples))

    async def forget(wf_id: str) -> None:
        await request.app.state.runner.forget_conversations(session, Thread.workflow_id == wf_id)

    async def secrets_changed() -> None:
        await request.app.state.secrets.refresh(project_id)

    def rules_changed() -> None:
        from agentcanvas.api.v1.org import _rules_changed

        _rules_changed(request, user.org_id)

    await remote.fresh(project_id)  # the workspace's org/block.yaml says the library version it pins
    ws = request.app.state.projects.workspace(project_id)

    async def pin_library(tag: str | None) -> None:
        from agentcanvas.api.v1.library import pin_version

        await pin_version(session, user.org_id, ws, tag)

    def knowledge() -> tuple[Any, Any]:
        from agentcanvas.api.v1.knowledge import svc, sync_svc

        service = svc(request, session)
        return service, sync_svc(request, service)

    async def write_code(files: dict[str, str | None], workflows: list[str]) -> None:
        def write() -> None:
            for wf_id in workflows:
                ws.ensure_workflow(wf_id)
            ws.write_many(files, f"apply the project's manifest: {len(files)} file{'s' * (len(files) != 1)}")

        await _off_loop(ws, write)

    hooks = manifest.Hooks(
        workflows=lambda: WorkflowService(session, settings, request.app.state.projects.registry),
        keyring=request.app.state.keyring,
        snapshot_gate=snapshot,
        forget_conversations=forget,
        secrets_changed=secrets_changed,
        rules_changed=rules_changed,
        pin_library=pin_library,
        knowledge=knowledge,
        write_code=write_code,
    )
    ctx = manifest.Ctx(
        session=session,
        org_id=user.org_id,
        project_id=project_id,
        user_id=user.id,
        role=permissions.within(user.org_role, user.scopes) if in_org else user.role,
        can=(lambda p: p in org_perms) if in_org else user.can,
        org_can=org_can,
        hooks=hooks,
        workspace=ws,
        may_change=partial(may_change, user),
        new_project=in_org,
        org_admin=user.org_role == "admin",
    )
    return await manifest.load(ctx)


def _plan_out(p: manifest.Plan) -> ManifestPlanOut:
    return ManifestPlanOut(
        plan_hash=p.hash, prune=p.prune, items=[ManifestItemOut.model_validate(i.public()) for i in p.items],
        summary=p.summary(), warnings=p.warnings,
    )  # fmt: skip


def _skipped(p: manifest.Plan) -> list[ManifestItemOut]:
    return [ManifestItemOut.model_validate(i.public()) for i in p.items if i.skipped and i.action != "none"]


@router.get(
    "/projects/{project_id}/manifest",
    response_model=None,
    responses={200: {"content": {"application/zip": {},
                                 "application/json": {"schema": ManifestFilesOut.model_json_schema()}},
                     "description": "the manifest: a zip, or with ?format=json its files as path -> text"}},
)  # fmt: skip
async def get_manifest(
    project_id: str,
    request: Request,
    format: Literal["zip", "json"] = Query("zip", description="zip (a download) or json ({files: {path: text}})"),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Any:
    """The project as files: agentcanvas.yaml (variables, secret names, connections, deployment pins, the organisation
    library version it pins), per workflow its draft, layout, tests, triggers, gates, datasets, evaluators and online
    evaluators, its prompts, knowledge bases (settings and sources, not documents) and workspace code; the
    organisation's policies for those who manage them. Never a secret's value, a connection's or a trigger's secret,
    token or address."""
    project = await ProjectRepo(session).require(project_id)
    files = await manifest.export(await _ctx(request, session, user, project_id))
    if format == "json":
        return ManifestFilesOut(files=files)
    return Response(
        manifest.to_zip(files), media_type="application/zip",
        headers=attachment(f"{slug(project.name) or 'project'}-manifest.zip"),
    )  # fmt: skip


@router.post("/projects/{project_id}/manifest/plan", response_model=ManifestPlanOut)
async def plan_manifest(
    project_id: str,
    body: ManifestPlanIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ManifestPlanOut:
    """What applying these files would change, item by item, with what apply would leave and why. Changes nothing:
    anyone who may read the project may plan."""
    await ProjectRepo(session).require(project_id)
    files = manifest.from_upload(body.files, body.archive)
    return _plan_out(await manifest.plan(await _ctx(request, session, user, project_id), files, body.prune))


@router.post(
    "/projects/{project_id}/manifest/apply",
    response_model=ManifestApplyOut,
    dependencies=[Depends(idempotency.for_user)],
)
async def apply_manifest(
    project_id: str,
    body: ManifestApplyIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ManifestApplyOut:
    """Do what the plan with `plan_hash` said (409 when planning the same files now gives another plan: plan again
    and review it). Each change needs its own permission (gates and policies an admin's, datasets and evaluators
    evaluation's, …): 403 before anything changes. Stops at the first failure, saying what was already done."""
    await ProjectRepo(session).require(project_id)
    files = manifest.from_upload(body.files, body.archive)
    ctx = await _ctx(request, session, user, project_id)
    p = await manifest.plan(ctx, files, body.prune)
    if p.hash != body.plan_hash:
        raise Conflict("the project or the files changed since this plan: plan again and review it", plan_hash=p.hash)
    done = await manifest.apply(ctx, p)
    note(request, applied=len(done), prune=body.prune, kinds=sorted({i.kind for i in done}))
    applied = [ManifestItemOut.model_validate(i.public()) for i in done]
    return ManifestApplyOut(plan_hash=p.hash, applied=applied, skipped=_skipped(p))


async def _plan_new(request: Request, session: AsyncSession, user: CurrentUser, files: manifest.Files) -> manifest.Plan:
    """The files against a project that does not exist yet: it has nothing but the organisation's policies."""
    org_perms = await org_permissions(request, session, user)
    ctx = manifest.Ctx(
        session, user.org_id, "", user.id, permissions.within(user.org_role, user.scopes),
        can=lambda p: p in org_perms, org_can=lambda p: user.token_projects is None and p in org_perms,
        org_admin=user.org_role == "admin",
    )  # fmt: skip
    return await manifest.plan(await manifest.load(ctx), files)


@router.post("/projects/import/plan", response_model=ManifestImportPlanOut)
async def plan_import(
    body: ManifestFilesIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ManifestImportPlanOut:
    """What a new project made from these files would hold, item by item, with what import would leave and why (a
    secret's value, a release). Makes nothing."""
    p = await _plan_new(request, session, user, manifest.from_upload(body.files, body.archive))
    return ManifestImportPlanOut(**_plan_out(p).model_dump(), name=p.project_name)


@router.post("/projects/import", response_model=ManifestImportOut, status_code=201)
async def import_project(
    body: ManifestImportIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    settings: Settings = Depends(get_settings_dep),
) -> ManifestImportOut:
    """A new project made from a manifest (409 when its name is taken). Everything apply would create is created;
    what apply leaves (secrets' values, releases) is listed in `skipped`. When something fails, the new project is
    deleted again and the error says what."""
    files = manifest.from_upload(body.files, body.archive)
    name = (body.name or (await _plan_new(request, session, user, files)).project_name or "").strip()
    if not name:
        raise InvalidInput(f"name the project: `name`, or project.name in {manifest.ROOT}")
    project = await ProjectRepo(session).create(user.org_id, name[:100])
    project_id = project.id  # the rollback below empties `project`
    try:
        access = await project_access(request, session, user)
        if access.private and user.member_role != "admin":
            await ProjectMemberRepo(session).bind(project.id, "admin", user_id=user.id, by=user.id)
            access.bound[project.id] = "admin"
        ctx = await _ctx(request, session, user, project.id, in_org=True)
        p = await manifest.plan(ctx, files)
        done = await manifest.apply(ctx, p)
    except Exception:  # never half a project
        await session.rollback()
        await session.execute(delete(Project).where(Project.id == project_id))
        await session.commit()
        if (projects := getattr(request.app.state, "projects", None)) is not None:
            await projects.forget(project_id)
        await asyncio.to_thread(shutil.rmtree, Path(settings.workspaces_dir) / project_id, ignore_errors=True)
        raise
    note(request, target=f"project_id={project.id}", applied=len(done))
    response.headers["Location"] = f"/v1/projects/{project.id}"
    return ManifestImportOut(
        project_id=project.id, name=project.name, plan_hash=p.hash,
        applied=[ManifestItemOut.model_validate(i.public()) for i in done], skipped=_skipped(p),
    )  # fmt: skip
