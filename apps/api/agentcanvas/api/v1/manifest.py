"""/v1 projects as code (DEV-5, `services/manifest.py`): a project's manifest (download), a plan of what applying
files would change (reads only), apply (exactly a reviewed plan, 409 when the project moved since) and a new project
from a manifest. Secrets' values, trigger secrets, tokens and addresses are never in any of them."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import idempotency
from agentcanvas.api.audit import note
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

router = APIRouter(tags=["projects as code"])


class DiffOut(BaseModel):
    path: str = Field(description="what changes, as a dotted path (nodes.<id>.config.prompt, value, …)")
    before: Any = None
    after: Any = None


class ItemOut(BaseModel):
    kind: str = Field(description="variable, secret, workflow, evaluator, dataset, test_case, trigger, gate, "
                      "online_evaluator, deployment or policy")  # fmt: skip
    name: str = Field(description="its name: a workflow's folder, then the item's own (support-bot/exact-answer)")
    action: Literal["create", "update", "delete", "none"]
    diff: list[DiffOut] = Field(default_factory=list)
    skipped: str | None = Field(None, description="why apply leaves it as it is (a secret's value, a release, …)")
    note: str | None = Field(None, description="what to know about it, e.g. 'needs secret'")


class PlanOut(BaseModel):
    plan_hash: str = Field(description="send it to apply: apply refuses (409) when the plan is no longer this one")
    prune: bool
    items: list[ItemOut]
    summary: dict[str, int] = Field(description="items to create, update, delete, unchanged (none) and skipped")
    warnings: list[str] = Field(default_factory=list)


class ManifestIn(BaseModel):
    files: dict[str, str] | None = Field(None, description="path -> text, as in the downloaded manifest")
    archive: str | None = Field(None, description="or the manifest's zip, base64")


class PlanIn(ManifestIn):
    prune: bool = Field(False, description="also delete what the files leave out (secrets never)")


class ApplyIn(PlanIn):
    plan_hash: str = Field(min_length=64, max_length=64, description="the hash of the plan that was reviewed")


class ApplyOut(BaseModel):
    plan_hash: str
    applied: list[ItemOut]
    skipped: list[ItemOut] = Field(description="what the plan said apply leaves, and why")


class ImportIn(ManifestIn):
    name: str | None = Field(None, min_length=1, max_length=100, description="default: the manifest's project name")


class ImportOut(ApplyOut):
    project_id: str
    name: str


class FilesOut(BaseModel):
    files: dict[str, str]


async def _ctx(
    request: Request, session: AsyncSession, user: CurrentUser, project_id: str, *, in_org: bool = False
) -> manifest.Ctx:
    org_perms = await org_permissions(request, session, user)
    confined = user.token_projects is not None  # a token confined to projects never changes the organisation's

    def org_can(perm: str) -> bool:
        return not confined and perm in org_perms

    settings = request.app.state.settings

    async def snapshot(evaluators: list[Evaluator], min_scores: dict[str, float]) -> list[dict[str, Any]]:
        ws = request.app.state.projects.workspace(project_id)
        return await _off_loop(ws, lambda: gates.snapshot(evaluators, min_scores, ws.root))

    async def forget(wf_id: str) -> None:
        await request.app.state.runner.forget_conversations(session, Thread.workflow_id == wf_id)

    async def secrets_changed() -> None:
        await request.app.state.secrets.refresh(project_id)

    def rules_changed() -> None:
        from agentcanvas.api.v1.org import _rules_changed

        _rules_changed(request, user.org_id)

    hooks = manifest.Hooks(
        workflows=lambda: WorkflowService(session, settings, request.app.state.projects.registry),
        keyring=request.app.state.keyring,
        snapshot_gate=snapshot,
        forget_conversations=forget,
        secrets_changed=secrets_changed,
        rules_changed=rules_changed,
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
    )
    return await manifest.load(ctx)


def _plan_out(p: manifest.Plan) -> PlanOut:
    return PlanOut(
        plan_hash=p.hash, prune=p.prune, items=[ItemOut.model_validate(i.public()) for i in p.items],
        summary=p.summary(), warnings=p.warnings,
    )  # fmt: skip


def _skipped(p: manifest.Plan) -> list[ItemOut]:
    return [ItemOut.model_validate(i.public()) for i in p.items if i.skipped and i.action != "none"]


@router.get(
    "/projects/{project_id}/manifest",
    response_model=None,
    responses={200: {"content": {"application/zip": {}, "application/json": {"schema": FilesOut.model_json_schema()}},
                     "description": "the manifest: a zip, or with ?format=json its files as path -> text"}},
)  # fmt: skip
async def get_manifest(
    project_id: str,
    request: Request,
    format: Literal["zip", "json"] = Query("zip", description="zip (a download) or json ({files: {path: text}})"),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Any:
    """The project as files: agentcanvas.yaml (variables, secret names, deployment pins), and per workflow its
    draft, layout, tests, triggers, gates, datasets, evaluators and online evaluators; the organisation's policies
    for those who manage them. Never a secret's value, a trigger's secret, token or address."""
    project = await ProjectRepo(session).require(project_id)
    files = await manifest.export(await _ctx(request, session, user, project_id))
    if format == "json":
        return FilesOut(files=files)
    return Response(
        manifest.to_zip(files), media_type="application/zip",
        headers=attachment(f"{slug(project.name) or 'project'}-manifest.zip"),
    )  # fmt: skip


@router.post("/projects/{project_id}/manifest/plan", response_model=PlanOut)
async def plan_manifest(
    project_id: str,
    body: PlanIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> PlanOut:
    """What applying these files would change, item by item, with what apply would leave and why. Changes nothing:
    anyone who may read the project may plan."""
    await ProjectRepo(session).require(project_id)
    files = manifest.from_upload(body.files, body.archive)
    return _plan_out(await manifest.plan(await _ctx(request, session, user, project_id), files, body.prune))


@router.post(
    "/projects/{project_id}/manifest/apply", response_model=ApplyOut, dependencies=[Depends(idempotency.for_user)]
)
async def apply_manifest(
    project_id: str,
    body: ApplyIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ApplyOut:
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
    return ApplyOut(plan_hash=p.hash, applied=[ItemOut.model_validate(i.public()) for i in done], skipped=_skipped(p))


@router.post(
    "/projects/import", response_model=ImportOut, status_code=201, dependencies=[Depends(idempotency.for_user)]
)
async def import_project(
    body: ImportIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    settings: Settings = Depends(get_settings_dep),
) -> ImportOut:
    """A new project made from a manifest (409 when its name is taken). Everything apply would create is created;
    what apply leaves (secrets' values, releases) is listed in `skipped`. When something fails, the new project is
    deleted again and the error says what."""
    files = manifest.from_upload(body.files, body.archive)
    probe = manifest.Ctx(session, user.org_id, "", user.id, user.org_role, lambda _: False, lambda _: False)
    name = (body.name or (await manifest.plan(await manifest.load(probe), files)).project_name or "").strip()
    if not name:
        raise InvalidInput(f"name the project: `name`, or project.name in {manifest.ROOT}")
    project = await ProjectRepo(session).create(user.org_id, name[:100])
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
        await session.execute(delete(Project).where(Project.id == project.id))
        await session.commit()
        if (projects := getattr(request.app.state, "projects", None)) is not None:
            await projects.forget(project.id)
        await asyncio.to_thread(shutil.rmtree, Path(settings.workspaces_dir) / project.id, ignore_errors=True)
        raise
    note(request, target=f"project_id={project.id}", applied=len(done))
    response.headers["Location"] = f"/v1/projects/{project.id}"
    return ImportOut(
        project_id=project.id, name=project.name, plan_hash=p.hash,
        applied=[ItemOut.model_validate(i.public()) for i in done], skipped=_skipped(p),
    )  # fmt: skip
