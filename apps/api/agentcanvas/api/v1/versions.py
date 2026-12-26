"""Workflow versions and saved test cases (M6-T1, M6-T9): snapshot, list, diff, restore; save and run test cases."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.adapters import framework_adapter
from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, attachment, current_user, get_session, if_match
from agentcanvas.api.v1.runs import _context
from agentcanvas.api.v1.workflows import WorkflowOut, _out, service
from agentcanvas.api.v1.workspace import _off_loop
from agentcanvas.db.models import TestCase, Thread, WorkflowVersion
from agentcanvas.db.repositories import RECORDED_RUN, WorkflowRepo
from agentcanvas.errors import Conflict, InvalidInput, NotFound, Unavailable, WorkflowHasErrors
from agentcanvas.ir.contract import Contract, ContractChange, breaking_changes, contract
from agentcanvas.ir.diff import WorkflowDiff
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime.types import REPLAYABLE
from agentcanvas.services import knowledge, run_archive, version_code, version_model
from agentcanvas.services.projects import PROJECT_OF
from agentcanvas.services.testcases import CaseResult, Expect, TestCaseService
from agentcanvas.services.versions import Bump, VersionService
from agentcanvas.services.workflows import WorkflowService
from agentcanvas.validation.policies import CODES as POLICY_CODES
from agentcanvas.workspace import remote, versions
from agentcanvas.workspace.changes import CodeChanges, CodeFileDiff

router = APIRouter(tags=["versions"])


# ------------------------------------------------------------------------------------------------ versions ----
class VersionIn(BaseModel):
    message: str = Field("", max_length=500)
    bump: Bump = "minor"


class CopilotChange(BaseModel):
    summary: str
    accepted_by: str
    accepted_by_email: str | None = None
    accepted_at: datetime
    changes: int = Field(description="how many of the proposal's changes were kept")


class VersionOut(BaseModel):
    id: str
    semver: str
    message: str
    ir_hash: str
    workspace_commit: str | None
    code_pinned: bool = Field(
        False,
        description="its runs load the workspace code it was made with (`workspace_commit`); false for versions saved "
        "before that existed: they run the project's code as it is now, until the workflow is published again",
    )
    model_pinned: bool = Field(
        False,
        description="its blocks that follow the project's model keep the one it had when the version was saved; false "
        "for versions saved before that existed: such blocks use the project's model as it is now, until the workflow "
        "is published again",
    )
    project_model: str | None = Field(
        None, description="the model those blocks kept; none: no block of it followed the project's model"
    )
    created_by: str | None
    created_at: datetime
    copilot_changes: list[CopilotChange] = Field(
        default_factory=list, description="the Copilot proposals accepted since the version before, and by whom"
    )


class VersionDetail(VersionOut):
    ir: dict[str, Any]
    layout: dict[str, Any]


class DiffOut(WorkflowDiff):
    a: str
    b: str
    summary: str
    code: CodeChanges | None = Field(
        default=None,
        description="the workspace files that differ between what the two run; none: neither uses workspace code",
    )


def _version(v: WorkflowVersion) -> VersionOut:
    return VersionOut.model_validate(_fields(v, VersionOut))


def _fields(v: WorkflowVersion, out: type[VersionOut]) -> dict[str, Any]:
    """The version's columns, its kept model by name (the column also holds the blocks as the draft had them)."""
    row = {k: getattr(v, k) for k in out.model_fields}
    return {**row, "project_model": version_model.model_kept(v.project_model)}


async def workspace_commit(request: Request, session: AsyncSession, wf_id: str) -> str | None:
    """The commit that holds the project's code as it is now, for a version to keep: its runs load that code. None
    only for a workflow that uses none, on a server where the workspace has no history (no git)."""
    row = await WorkflowRepo(session).require(wf_id)
    ws = request.app.state.projects.workspace(row.project_id)
    commit = await _off_loop(ws, ws.snapshot, first=True)  # in turn with saves: never a commit half made
    if commit is None and versions.uses_code(row.draft_ir):
        raise Unavailable(
            "the workspace's code could not be saved with this version, so its runs could not load it: check that git "
            "is installed on the server and the workspaces folder can be written"
        )
    return commit


@router.post("/workflows/{wf_id}/versions", response_model=VersionOut, status_code=201)
async def create_version(
    wf_id: str,
    body: VersionIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> VersionOut:
    """Snapshot the draft IR, layout and workspace commit as the next semver (409 when nothing changed). Blocks that
    take a saved prompt get the text its label points at now first (AIQ-10), so the version holds it."""
    from agentcanvas.api.v1.prompts import sync_draft

    _, synced = await sync_draft(svc, session, wf_id)
    if synced:
        note(request, prompts_synced=synced)
    commit = await workspace_commit(request, session, wf_id)
    v, _ = await VersionService(session).create(
        wf_id, message=body.message, bump=body.bump, workspace_commit=commit, created_by=user.id
    )
    out = _version(v)
    from agentcanvas.api.v1.gitsync import sync_after_version

    await sync_after_version(request, session, wf_id, v, "version")  # G-14: a pull request, when the link asks for one
    return out


@router.get("/workflows/{wf_id}/versions", response_model=list[VersionOut])
async def list_versions(
    wf_id: str,
    request: Request,
    response: Response,
    limit: int | None = Query(None, ge=1, le=500, description="at most this many (default: every version)"),
    cursor: str | None = paging.cursor_query(),
    before: str | None = Query(
        None, deprecated=True, description="the id of the last version of the previous page: use `cursor`"
    ),
    session: AsyncSession = Depends(get_session),
) -> list[VersionOut]:
    """The workflow's versions, newest first; a page at a time with `limit` and `cursor` (the next page's cursor:
    `X-Next-Cursor`, `Link`)."""
    after = cursor or before
    await paging.check_cursor(session, after, WorkflowVersion.id == after, WorkflowVersion.workflow_id == wf_id)
    found = await VersionService(session).list(wf_id, limit + 1 if limit else None, after)
    rows, next_cursor = paging.page(found, limit, lambda v: v.id)
    paging.next_link(request, response, next_cursor)
    return [_version(v) for v in rows]


@router.get("/workflows/{wf_id}/versions/{ref}", response_model=VersionDetail)
async def get_version(wf_id: str, ref: str, session: AsyncSession = Depends(get_session)) -> VersionDetail:
    return VersionDetail.model_validate(_fields(await VersionService(session).get(wf_id, ref), VersionDetail))


@router.get("/workflows/{wf_id}/versions/{a}/diff/{b}", response_model=DiffOut)
async def diff_versions(
    wf_id: str, a: str, b: str, request: Request, session: AsyncSession = Depends(get_session)
) -> DiffOut:
    """What changed from `a` to `b` (version id, semver or `draft`): elements added/removed/changed, per field, and
    the workspace files that differ between them."""
    diff = await VersionService(session).diff(wf_id, a, b)
    row, before, after = await _pair(session, wf_id, a, b)
    code = await request.app.state.version_code.changes(row.project_id, before, after, row.draft_ir)
    return DiffOut(**diff.model_dump(), a=a, b=b, summary=diff.describe(), code=code)


async def _pair(session: AsyncSession, wf_id: str, a: str, b: str) -> tuple[Any, Any, Any]:
    row = await WorkflowRepo(session).require(wf_id)
    svc = VersionService(session)
    before, after = [None if ref == "draft" else await svc.get(wf_id, ref) for ref in (a, b)]
    return row, before, after


@router.get("/workflows/{wf_id}/versions/{a}/diff/{b}/files/{path:path}", response_model=CodeFileDiff)
async def diff_version_file(
    wf_id: str, a: str, b: str, path: str, request: Request, session: AsyncSession = Depends(get_session)
) -> CodeFileDiff:
    """One workspace file as `a` runs it and as `b` does (see the diff's `code`)."""
    row, before, after = await _pair(session, wf_id, a, b)
    found = await request.app.state.version_code.file(row.project_id, before, after, path)
    if found is None:
        raise NotFound(f"neither version has a file '{path}'")
    return found


@router.post("/workflows/{wf_id}/versions/{ref}/restore", response_model=WorkflowOut)
async def restore_version(
    wf_id: str,
    ref: str,
    response: Response,
    version: int = Depends(if_match),
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
) -> WorkflowOut:
    """Replace the draft by a version (an ordinary edit: the version itself never changes). Blocks that followed the
    project's model in the draft it was saved from follow it again."""
    v = await VersionService(session).get(wf_id, ref)
    draft = {**version_model.as_draft(v), "id": wf_id}
    await svc.replace(wf_id, draft, version, layout=v.layout or {})  # one write: both or neither
    return _out(await svc.get(wf_id), response)


ExportTarget = Literal["local", "server", "kubernetes", "cloudrun", "aws", "azure"]


async def _export_source(
    session: AsyncSession, svc: WorkflowService, wf_id: str, version: str | None
) -> tuple[Any, Workflow, str]:
    view = await svc.get(wf_id)
    if version is None:
        return view, await svc.for_export(view.workflow, view.row.project_id), "0.0.0"
    v = await VersionService(session).get(wf_id, version)
    # a block that follows the project's model names the model the version kept (one saved before versions kept it: the
    # project's as it is now)
    return view, await svc.for_export(Workflow.model_validate(v.ir), view.row.project_id), v.semver


class ExportTargetOut(BaseModel):
    id: str
    label: str
    summary: str


class ExportPlanOut(BaseModel):
    targets: list[ExportTargetOut]
    prerequisites: dict[str, Any] = Field(description="what the chosen target needs: tools, keys, hosts, database")


@router.get("/workflows/{wf_id}/export/plan", response_model=ExportPlanOut)
async def export_plan(
    wf_id: str,
    target: ExportTarget = "local",
    version: str | None = None,
    framework: str | None = Query(None, description="another installed framework to export the workflow for"),
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
) -> ExportPlanOut:
    """What deploying the export to `target` will need, for any framework, before downloading it (S16, DEV-11)."""
    from agentcanvas.adapters import deploykit

    view, wf, semver = await _export_source(session, svc, wf_id, version)
    if framework and framework != wf.framework:
        wf = wf.model_copy(update={"framework": framework})
    stack = deploykit.stack_for(wf)  # InvalidInput (P009): a model the framework's export cannot reach
    if stack is None:  # the Echo demo engine, or an adapter without a deploy kit: its export is a plain project
        raise Conflict(
            f"a {framework_adapter(wf.framework).manifest.label} workflow downloads as a plain export, without the "
            "deploy kit"
        )
    facts = deploykit.facts(wf, "workflow", semver, stack=stack)
    prerequisites = deploykit.prerequisites(facts, deploykit.TARGETS[target])
    if used := knowledge.used_knowledge_bases(wf.model_dump(mode="json")):
        ks = knowledge.KnowledgeService(
            session
        )  # the export ships each base this project has; one it lacks is left out
        prerequisites["knowledge"] = [
            {"name": name, "found": await ks.find(view.row.project_id, name) is not None} for name in sorted(used)
        ]
    return ExportPlanOut(
        targets=[ExportTargetOut(id=t.id, label=t.label, summary=t.summary) for t in deploykit.TARGETS.values()],
        prerequisites=prerequisites,
    )


@router.get("/workflows/{wf_id}/export.zip", response_class=Response)
async def export_zip(
    wf_id: str,
    request: Request,
    version: str | None = None,
    target: ExportTarget = "local",
    framework: str | None = Query(None, description="another installed framework to export the workflow for"),
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
) -> Response:
    """The workflow (draft, or `?version=`) as a deployable project of its framework (or `?framework=`), with the
    deploy kit for `target`, for every framework but the Echo demo engine (M6-T2/T3, S16, DEV-11)."""
    _, name, data = await _export(request, session, svc, wf_id, version, target, framework)
    return Response(data, media_type="application/zip", headers=attachment(name))


async def _export(
    request: Request,
    session: AsyncSession,
    svc: WorkflowService,
    wf_id: str,
    version: str | None,
    target: str,
    framework: str | None = None,
) -> tuple[Any, str, bytes]:
    view, wf, semver = await _export_source(session, svc, wf_id, version)
    if framework and framework != wf.framework:  # the same workflow written for another framework (as the Code tab)
        wf = wf.model_copy(update={"framework": framework})
    cases = [
        {"name": c.name, "input": c.input, "context": c.context, "mocks": c.mocks, "pins": c.pins, "expect": c.expect}
        for c in await TestCaseService(session).list(wf_id)
    ]
    await remote.fresh(view.row.project_id)
    projects = request.app.state.projects
    of = (await VersionService(session).get(wf_id, version)).id if version else None
    async with request.app.state.version_code.using(wf, view.row.project_id, of):  # a version's own files
        code = version_code.current(view.row.project_id)
        name, data = framework_adapter(wf.framework).package(
            wf,
            svc.registry(view.row.project_id),
            workspace=code.root if code is not None else projects.workspace(view.row.project_id).root,
            test_cases=cases,
            version=semver,
            target=target,
        )
    if used := knowledge.used_knowledge_bases(wf.model_dump(mode="json")):  # S24: ship the knowledge bases it searches
        ks = knowledge.KnowledgeService(session)
        files = {}
        for kb_name in sorted(used):  # one the project lacks is left out: the export's search says it is missing
            if (kb := await ks.find(view.row.project_id, kb_name)) is not None:
                files[kb_name] = await ks.export(kb)
        data = knowledge.bundle(data, files) if files else data
    return view, name, data


class GitHubPushIn(BaseModel):
    provider: Literal["github", "gitlab", "bitbucket", "azure"] = Field("github", description="the Git host (DEV-8)")
    host: str = Field("", max_length=300, description="a self-managed server's https address ('' = the cloud)")
    repo: str = Field(description="owner/name of the repository", max_length=300)
    branch: str = Field(min_length=1, max_length=200, description="created from the default branch if it is new")
    folder: str = Field("", max_length=200, description="where the export goes in the repository ('' = the root)")
    message: str | None = Field(None, max_length=2000, description="the commit message")
    token_secret: str | None = Field(
        None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
        description="project secret (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN)",
    )  # fmt: skip
    version: str | None = None
    target: ExportTarget = "local"


class GitHubPushOut(BaseModel):
    commit: str
    url: str
    branch: str
    created_branch: bool
    files: int


@router.post("/workflows/{wf_id}/github", response_model=GitHubPushOut)
async def push_to_github(
    wf_id: str,
    body: GitHubPushIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
) -> GitHubPushOut:
    """Push the export (as `export.zip` would download it) to a Git repository as one commit: any Git host, GitHub
    by default (S31, DEV-8)."""
    from agentcanvas.services import git_hosts

    public_only = request.app.state.settings.edition == "hosted"
    folder = body.folder.strip("/")
    git_hosts.check(body.provider, body.repo, body.branch, folder)
    remote = git_hosts.Remote(body.provider, body.repo, git_hosts.normalise_host(body.provider, body.host,
                                                                                 public_only=public_only))  # fmt: skip
    secret = body.token_secret or git_hosts.DEFAULT_SECRET[body.provider]
    view, _, data = await _export(request, session, svc, wf_id, body.version, body.target)
    token = request.app.state.projects.secrets.get(view.row.project_id, {}).get(secret)
    if not token:
        raise InvalidInput(
            f"add a project secret named {secret} holding a token for {remote.label} that can write to the repository"
            + (" (Contents read and write)" if body.provider == "github" else "")
        )
    label = f"version {body.version}" if body.version else "the draft"
    state = request.app.state
    transport = getattr(state, "git_transport", None) or getattr(state, "github_transport", None)
    async with git_hosts.connect(remote, token, transport=transport, public_only=public_only) as host:
        pushed = await host.push(
            git_hosts.files_of(data), branch=body.branch, folder=folder,
            message=body.message or f"{view.row.name}: export of {label} from AgentCanvas",
        )  # fmt: skip
    return GitHubPushOut(commit=pushed.commit, url=pushed.url, branch=pushed.branch,
                         created_branch=pushed.created_branch, files=pushed.files)  # fmt: skip


# ---------------------------------------------------------------------------------------------- test cases ----
class TestCaseIn(BaseModel):
    __test__ = False
    name: str = Field(min_length=1, max_length=200)
    input: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] | None = None
    mocks: dict[str, list[Any]] = Field(default_factory=dict, description="model resource name -> replies")
    pins: dict[str, dict[str, Any]] = Field(default_factory=dict, description="node id -> pinned output")
    expect: Expect = Field(default_factory=Expect)


class TestCaseOut(TestCaseIn):
    id: str
    last_result: CaseResult | None = None
    created_at: datetime


class TestRunIn(BaseModel):
    __test__ = False
    ids: list[str] | None = Field(default=None, description="run only these cases (default: all)")
    version: str | None = Field(default=None, description="run against a version instead of the draft")
    outcome: bool = Field(
        default=False,
        description="also go on past each approval, as if it was approved, and say what the case would send (`outcome` "
        "of its result). Nothing is sent, and pass or fail stays what the case expects",
    )


class TestRunOut(BaseModel):
    __test__ = False
    passed: int
    failed: int
    results: list[CaseResult]


def _case(c: TestCase) -> TestCaseOut:
    return TestCaseOut.model_validate(c, from_attributes=True)


@router.get("/workflows/{wf_id}/test-cases", response_model=list[TestCaseOut])
async def list_test_cases(
    wf_id: str,
    request: Request,
    response: Response,
    limit: int | None = Query(None, ge=1, le=500, description="at most this many (default: all of them)"),
    cursor: str | None = paging.cursor_query(),
    session: AsyncSession = Depends(get_session),
) -> list[TestCaseOut]:
    """The workflow's test cases; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`)."""
    found, next_cursor = paging.window(await TestCaseService(session).list(wf_id), limit, cursor, lambda c: c.id)
    paging.next_link(request, response, next_cursor)
    return [_case(c) for c in found]


@router.post("/workflows/{wf_id}/test-cases", response_model=TestCaseOut, status_code=201)
async def add_test_case(
    wf_id: str,
    body: TestCaseIn,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> TestCaseOut:
    """Save an input and what the run must produce (typically from a finished run: "Save as test case")."""
    row = await TestCaseService(session).add(
        wf_id,
        name=body.name,
        input=body.input,
        expect=body.expect,
        context=body.context,
        mocks=body.mocks,
        pins=body.pins,
        created_by=user.id,
    )
    return _case(row)


@router.delete("/workflows/{wf_id}/test-cases/{case_id}", status_code=204)
async def delete_test_case(wf_id: str, case_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    await TestCaseService(session).delete(wf_id, case_id)
    return Response(status_code=204)


@router.post("/workflows/{wf_id}/test-cases/run", response_model=TestRunOut)
async def run_test_cases(
    wf_id: str,
    body: TestRunIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> TestRunOut:
    """Run the saved cases against the draft (or a version) and report pass/fail per case."""
    view = await svc.get(wf_id)  # also registers the workflow's project for workspace code
    of = None if body.version is None else await VersionService(session).get(wf_id, body.version)
    wf = view.workflow if of is None else Workflow.model_validate(of.ir)
    PROJECT_OF[wf.id] = view.row.project_id
    async with request.app.state.version_code.using(wf, view.row.project_id, of.id if of else None):
        diagnostics = await svc._validate(wf, view.row.project_id)
    # organisation policies are enforced at publish, not when trying the workflow out
    errors = [d.model_dump() for d in diagnostics if d.severity == "error" and d.code not in POLICY_CODES]
    if errors:
        raise WorkflowHasErrors(f"workflow has {len(errors)} error(s); fix them before running tests", errors=errors)
    tests = TestCaseService(session)
    cases = await tests.list(wf_id)
    if body.ids is not None:
        cases = [c for c in cases if c.id in set(body.ids)]
    results = await tests.run(
        request.app.state.runner,
        wf,
        cases,
        lambda given: _context(wf, given, user),
        user_id=user.id,
        record=body.version is None,
        outcome=body.outcome,
        version_id=of.id if of else None,
    )
    passed = sum(r.passed for r in results)
    return TestRunOut(passed=passed, failed=len(results) - passed, results=results)


class FromRunIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    workflow_id: str | None = Field(
        default=None, description="the workflow the test case is meant for: a run of another one is refused"
    )


@router.post("/runs/{run_id}/test-case", response_model=TestCaseOut, status_code=201)
async def test_case_from_run(
    run_id: str,
    body: FromRunIn,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> TestCaseOut:
    """Record/replay (FR-X-13): a run (e.g. from production) becomes a regression test replaying its model replies."""
    run = await run_archive.get_run(session, run_id, RECORDED_RUN)
    if run is None:
        raise NotFound(f"run '{run_id}' not found")
    rec = run.recording
    if not rec or rec.get("status") not in REPLAYABLE:
        raise InvalidInput("this run has no recording (only fresh runs that succeeded or paused are recorded)")
    if rec.get("truncated"):
        raise InvalidInput(f"this run cannot become a test case: {rec['truncated']}")
    thread = await session.get(Thread, run.thread_id)
    assert thread is not None
    row = await WorkflowRepo(session).require(thread.workflow_id)
    if body.workflow_id not in (None, row.id):
        raise InvalidInput(f"run '{run_id}' is a run of another workflow, '{row.name}': record it there")
    chats = {c.name for c in Workflow.model_validate(row.draft_ir).state.channels if c.reducer == "add_messages"}
    expect = Expect(
        status=rec["status"],
        channels={k: v for k, v in (rec.get("output") or {}).items() if k not in chats},
        route=rec.get("route"),
    )
    case = await TestCaseService(session).add(
        row.id, name=body.name, input=rec["input"], expect=expect, mocks=rec.get("mocks") or {},
        context=run.context, created_by=user.id,
    )  # fmt: skip
    return _case(case)


# -------------------------------------------------------------------------------------- contract (FR-X-14) ----
class Surface(BaseModel):
    kind: str  # http | sse | webhook | cron | export
    detail: str


class ContractOut(Contract):
    surfaces: list[Surface] = Field(default_factory=list)


@router.get("/workflows/{wf_id}/contract", response_model=ContractOut)
async def get_contract(
    wf_id: str, version: str | None = None, session: AsyncSession = Depends(get_session)
) -> ContractOut:
    """What callers depend on: input/output fields, required context, pause points, and where it is exposed."""
    from agentcanvas.db.models import Deployment, Trigger

    wf = await VersionService(session).workflow_at(wf_id, version or "draft")
    out = ContractOut(**contract(wf).model_dump())
    deps = (
        select(Deployment.id, Deployment.environment, WorkflowVersion.semver)
        .outerjoin(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
        .where(Deployment.workflow_id == wf_id, Deployment.active)
        .order_by(Deployment.environment)
    )  # with their versions in one query
    for dep_id, environment, semver in (await session.execute(deps)).all():
        out.surfaces.append(Surface(kind="http", detail=f"{environment} v{semver or '?'}: "
                                    f"POST /v1/deployments/{dep_id}/runs/wait|stream (Bearer key)"))  # fmt: skip
    for t in (await session.scalars(select(Trigger).where(Trigger.workflow_id == wf_id, Trigger.enabled))).all():
        auth = t.config.get("auth", "agentcanvas")
        detail = (
            f"cron {t.config.get('schedule')}" if t.kind == "cron"
            else "a form's page, /f/<token>" if t.kind == "form"
            else f"e-mail from {t.config.get('source')}" if t.kind == "email" and not t.config.get("auth")
            else f"POST /v1/hooks/{t.id}/<token> (secret address)" if auth == "token"
            else f"POST /v1/hooks/{t.id} ({t.config.get('preset')} signature)" if auth == "preset"
            else f"POST /v1/hooks/{t.id} (HMAC signed)"
        )  # fmt: skip
        out.surfaces.append(Surface(kind=t.kind, detail=detail))
    out.surfaces.append(Surface(kind="export", detail=f"GET /v1/workflows/{wf_id}/export.zip (Python project)"))
    return out


@router.get("/workflows/{wf_id}/versions/{a}/contract-diff/{b}", response_model=list[ContractChange])
async def contract_diff(
    wf_id: str, a: str, b: str, session: AsyncSession = Depends(get_session)
) -> list[ContractChange]:
    """Contract changes from `a` to `b` (version or `draft`); `breaking` ones affect existing callers."""
    versions = VersionService(session)
    return breaking_changes(
        contract(await versions.workflow_at(wf_id, a)), contract(await versions.workflow_at(wf_id, b))
    )
