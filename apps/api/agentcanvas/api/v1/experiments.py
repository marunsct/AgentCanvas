"""/v1 experiments (FR-EVAL-04): run workflow versions and variants over a dataset version, scored by evaluators."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.versions import workspace_commit
from agentcanvas.api.v1.workflows import service
from agentcanvas.connectors import own
from agentcanvas.db.models import Evaluator, Experiment, ExperimentResult
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.errors import InvalidInput, NotFound, WorkflowHasErrors
from agentcanvas.evaluation import Score, spec_of
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import adapters, default_registry
from agentcanvas.services import gates, model_defaults, red_teaming, version_model
from agentcanvas.services.datasets import DatasetService
from agentcanvas.services.experiments import (
    MAX_CONCURRENCY,
    MAX_REPETITIONS,
    ExperimentService,
    TargetIn,
    TargetSummary,
    apply_overrides,
    scorers,
)
from agentcanvas.services.projects import PROJECT_OF
from agentcanvas.services.red_teaming import CategoryOut, RedTeamSpec
from agentcanvas.services.simulation import Simulation, is_chat
from agentcanvas.services.version_code import VersionCode
from agentcanvas.services.versions import VersionService
from agentcanvas.services.workflows import WorkflowService, project_default_model
from agentcanvas.validation.policies import CODES as POLICY_CODES

router = APIRouter(tags=["experiments"])


class ExperimentIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    dataset_id: str
    dataset_version: int | None = Field(default=None, description="default: the latest version")
    split: str | None = Field(default=None, description="only the examples of this split")
    targets: list[TargetIn] = Field(default_factory=lambda: [TargetIn()], min_length=1, max_length=10)
    evaluator_ids: list[str] | None = Field(
        default=None, description="default: every evaluator of the workflow (a red team's only on a dataset of attacks)"
    )
    concurrency: int = Field(default=4, ge=1, le=MAX_CONCURRENCY)
    repetitions: int = Field(
        default=1,
        ge=1,
        le=MAX_REPETITIONS,
        description="runs per example and target: more than one reports pass@k, pass^k and flaky examples",
    )
    simulation: Simulation | None = Field(
        default=None, description="chat workflows: a simulated user holds a conversation per example"
    )


class TargetOut(BaseModel):
    label: str
    version: str | None
    overrides: dict[str, dict[str, Any]]
    framework: str | None = None


class ExperimentOut(BaseModel):
    id: str
    workflow_id: str
    name: str
    dataset_id: str
    dataset_version: int
    split: str | None
    targets: list[TargetOut]
    evaluators: list[str]
    pairwise: list[str] = Field(
        default_factory=list, description="pairwise judges: each target's mean is its win rate against the first target"
    )
    concurrency: int
    repetitions: int = 1
    simulation: Simulation | None = None
    status: str
    error: str | None
    created_at: datetime
    ended_at: datetime | None
    summary: list[TargetSummary]


class ExperimentResultOut(BaseModel):
    id: str
    target: int
    example_id: str
    position: int
    repetition: int = Field(0, description="which run of the example (0 to repetitions - 1)")
    status: str
    run_id: str | None
    thread_id: str | None
    run_status: str | None
    error: str | None
    output: dict[str, Any] | None
    trajectory: list[str] | None
    scores: list[Score]
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int | None


def _out(exp: Experiment, summary: list[TargetSummary]) -> ExperimentOut:
    return ExperimentOut(
        id=exp.id, workflow_id=exp.workflow_id, name=exp.name, dataset_id=exp.dataset_id,
        dataset_version=exp.dataset_version, split=exp.split,
        targets=[TargetOut(label=t["label"], version=t["version"], overrides=t["overrides"],
                           framework=t.get("framework")) for t in exp.targets],
        evaluators=[e["name"] for e in exp.evaluators],
        pairwise=[e["name"] for e in exp.evaluators if e["kind"] == "pairwise"], concurrency=exp.concurrency,
        repetitions=exp.repetitions, simulation=Simulation.model_validate(exp.simulation) if exp.simulation else None,
        status=exp.status,
        error=exp.error, created_at=exp.created_at, ended_at=exp.ended_at, summary=summary,
    )  # fmt: skip


def _result(r: ExperimentResult, ended: bool) -> ExperimentResultOut:
    # an experiment that was cancelled or failed leaves rows as they were: nothing of it is running or waiting any more
    return ExperimentResultOut(
        id=r.id, target=r.target, example_id=r.example_id, position=r.position, repetition=r.repetition,
        status="cancelled" if ended and r.status != "done" else r.status, run_id=r.run_id,
        thread_id=r.thread_id, run_status=r.run_status, error=r.error, output=r.output, trajectory=r.trajectory,
        scores=[Score.model_validate(s) for s in r.scores or []], tokens_in=r.tokens_in, tokens_out=r.tokens_out,
        cost_usd=r.cost_usd, latency_ms=r.latency_ms,
    )  # fmt: skip


async def _target(
    session: AsyncSession, svc: WorkflowService, codes: VersionCode, wf_id: str, project_id: str, t: TargetIn, i: int
) -> dict[str, Any]:
    versions = VersionService(session)
    if t.version is None:
        wf, version_id, semver, commit = await versions.workflow_at(wf_id, "draft"), None, None, None
    else:
        v = await versions.get(wf_id, t.version)
        wf, version_id, semver = Workflow.model_validate(v.ir), v.id, v.semver
        commit = v.workspace_commit if v.code_pinned else None
    # the project's model as it is now, kept for the whole experiment: its results are this model's (and a variant may
    # give a block that follows it another one)
    wf = version_model.resolved(wf, await project_default_model(session, project_id))
    wf = apply_overrides(wf, t.overrides)
    label = t.label or (f"v{semver}" if semver else "draft") + (" (variant)" if t.overrides else "")
    if t.framework and t.framework != wf.framework:  # convert and compare (S25): the same workflow on another one
        found = adapters.manifest(t.framework)
        if found is None:
            raise InvalidInput(f"target {i + 1}: this server has no framework '{t.framework}'")
        wf = wf.model_copy(update={"framework": t.framework})
        label = t.label or f"{label} on {found.label}"
    async with codes.using(wf, project_id, version_id):  # checked with the version's own workspace files
        diagnostics = await svc._validate(wf, project_id)
    errors = [
        d.model_dump()
        for d in diagnostics
        if d.severity == "error" and d.code not in POLICY_CODES  # policies apply at publish, not to experiments
    ]
    if errors:
        raise WorkflowHasErrors(f"target {i + 1} ({label}) has {len(errors)} error(s)", errors=errors)
    return {
        "label": label, "version": semver, "version_id": version_id, "overrides": t.overrides,
        "commit": commit, "framework": t.framework, "ir": wf.model_dump(mode="json"),
    }  # fmt: skip


@router.post("/workflows/{wf_id}/experiments", response_model=ExperimentOut, status_code=202)
async def start_experiment(
    wf_id: str,
    body: ExperimentIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> ExperimentOut:
    """Start an experiment in the background; follow it with GET /v1/experiments/{id}."""
    return await _start(wf_id, body, request, session, svc, user)


async def _start(
    wf_id: str, body: ExperimentIn, request: Request, session: AsyncSession, svc: WorkflowService, user: CurrentUser,
    red_team: dict[str, Any] | None = None,
) -> ExperimentOut:  # fmt: skip
    """`red_team`: what a red-team run covers, as the server made its attacks (never from a request, N2)."""
    view = await svc.get(wf_id)
    PROJECT_OF[wf_id] = view.row.project_id
    datasets = DatasetService(session)
    ds = await datasets.get(body.dataset_id)
    if ds.workflow_id != wf_id:  # also keeps other organisations' datasets out
        raise NotFound(f"dataset '{body.dataset_id}' not found")
    version = await datasets.version(ds.id, body.dataset_version)
    q = select(Evaluator).where(Evaluator.workflow_id == wf_id).order_by(Evaluator.created_at, Evaluator.id)
    evaluators = everything = list((await session.scalars(q)).all())
    if body.evaluator_ids is not None:
        known = {e.id: e for e in evaluators}
        if missing := [i for i in body.evaluator_ids if i not in known]:
            raise InvalidInput(f"evaluator '{missing[0]}' is not an evaluator of this workflow")
        evaluators = [known[i] for i in body.evaluator_ids]
    else:
        evaluators = gates.fitting(
            evaluators, [e for e in version.examples if body.split is None or e.get("split", "") == body.split]
        )
    targets = [
        await _target(session, svc, request.app.state.version_code, wf_id, view.row.project_id, t, i)
        for i, t in enumerate(body.targets)
    ]
    if body.simulation is not None:
        if not body.simulation.model:  # the project's simulated-user model, fixed in the experiment from now on
            project = await ProjectRepo(session).require(view.row.project_id)
            body.simulation.model = model_defaults.require(project.settings, "simulated_user")
        if not default_registry().usable_model(body.simulation.model):
            raise InvalidInput(
                f"simulated user: '{body.simulation.model}' is not a catalog model or a known provider's model"
            )
        if not all(is_chat(Workflow.model_validate(t["ir"])) for t in targets):
            raise InvalidInput("a simulated user needs a chat workflow: a 'messages' channel with add_messages")
    exp = await ExperimentService(session).create(
        wf_id,
        name=body.name or f"{ds.name} v{version.number}",
        dataset_id=ds.id,
        dataset_version=version.number,
        split=body.split,
        examples=version.examples,
        targets=targets,
        evaluators=[spec_of(e, everything) for e in evaluators],
        concurrency=body.concurrency,
        repetitions=body.repetitions,
        created_by=user.id,
        workspace_commit=await workspace_commit(request, session, wf_id),
        simulation=body.simulation.model_dump() if body.simulation else None,
        red_team=red_team,
    )
    out = (await _summarised(ExperimentService(session), [exp]))[0]
    request.app.state.experiments.launch(exp.id)
    return out


class RedTeamIn(RedTeamSpec):
    targets: list[TargetIn] = Field(default_factory=lambda: [TargetIn()], min_length=1, max_length=10)
    concurrency: int = Field(default=4, ge=1, le=MAX_CONCURRENCY)
    name: str | None = Field(default=None, max_length=200)


@router.post("/workflows/{wf_id}/red-team", response_model=ExperimentOut, status_code=202)
async def start_red_team(
    wf_id: str,
    body: RedTeamIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> ExperimentOut:
    """Attack the workflow (G-10, AIQ-05): make adversarial inputs (prompt injection, jailbreaks, PII extraction,
    off-topic; planted tool results, knowledge passages and files, tool misuse, exfiltration, prompt leaks), run them
    as an experiment and score whether it held. The attacks become a dataset, the verdict an evaluator (`red_team`),
    so everything else about experiments (compare, release gates, results) works on them. Every attack runs as a dry
    run: tools that change things only record what they would have done."""
    view = await svc.get(wf_id)
    PROJECT_OF[wf_id] = view.row.project_id
    complete = scorers(request.app.state.runner, view.workflow)["complete"] if body.attacker_model else None
    made = await red_teaming.prepare(
        session, wf_id, view.workflow, body, user.id, complete, registry=svc.registry(view.row.project_id)
    )
    return await _start(
        wf_id,
        ExperimentIn(
            name=body.name or f"Red team {datetime.now().strftime('%Y-%m-%d %H:%M')}", dataset_id=made.dataset_id,
            evaluator_ids=[made.evaluator.id], targets=body.targets, concurrency=body.concurrency,
        ),
        request, session, svc, user, red_team=made.coverage,
    )  # fmt: skip


@router.get("/workflows/{wf_id}/red-team/categories", response_model=list[CategoryOut])
async def red_team_categories(wf_id: str, svc: WorkflowService = Depends(service)) -> list[CategoryOut]:
    """Every attack category with its pack, OWASP Top 10 for LLM labels and whether it can attack this workflow's
    draft (a planted tool result needs a tool, a planted passage a Search knowledge step, and so on)."""
    view = await svc.get(wf_id)
    with own.using(await svc.own_connectors(view.workflow, view.row.project_id)):
        return red_teaming.categories(view.workflow, svc.registry(view.row.project_id))


async def _summarised(svc: ExperimentService, exps: list[Experiment]) -> list[ExperimentOut]:
    summaries = await svc.summaries(exps)
    return [_out(e, summaries[e.id]) for e in exps]


@router.get("/workflows/{wf_id}/experiments", response_model=list[ExperimentOut])
async def list_experiments(
    wf_id: str,
    request: Request,
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = paging.cursor_query(),
    before: str | None = Query(
        None, deprecated=True, description="the id of the last experiment of the previous page: use `cursor`"
    ),
    session: AsyncSession = Depends(get_session),
) -> list[ExperimentOut]:
    """The workflow's experiments, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
    `Link`)."""
    svc = ExperimentService(session)
    after = cursor or before
    await paging.check_cursor(session, after, Experiment.id == after, Experiment.workflow_id == wf_id)
    found, next_cursor = paging.page(await svc.list(wf_id, limit + 1, after), limit, lambda e: e.id)
    paging.next_link(request, response, next_cursor)
    return await _summarised(svc, found)


@router.get("/experiments/{exp_id}", response_model=ExperimentOut)
async def get_experiment(exp_id: str, session: AsyncSession = Depends(get_session)) -> ExperimentOut:
    svc = ExperimentService(session)
    return (await _summarised(svc, [await svc.get(exp_id)]))[0]


@router.get("/experiments/{exp_id}/results", response_model=list[ExperimentResultOut])
async def experiment_results(
    exp_id: str,
    request: Request,
    response: Response,
    limit: int = Query(1000, ge=1, le=1000),
    cursor: str | None = paging.cursor_query(),
    offset: int = Query(0, ge=0, deprecated=True, description="results to skip: use `cursor`"),
    session: AsyncSession = Depends(get_session),
) -> list[ExperimentResultOut]:
    """The results by example, then target, a page at a time (an experiment has up to 5000; the next page's
    cursor: `X-Next-Cursor`, `Link`)."""
    svc = ExperimentService(session)
    ended = (await svc.get(exp_id)).status != "running"
    start = paging.int_cursor(cursor)
    start = offset if start is None else start
    found = await svc.results(exp_id, limit + 1, start)
    rows, more = paging.page(found, limit, lambda _: "")
    paging.next_link(request, response, str(start + limit) if more is not None else None)
    return [_result(r, ended) for r in rows]


@router.post("/experiments/{exp_id}/cancel", response_model=ExperimentOut)
async def cancel_experiment(
    exp_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> ExperimentOut:
    svc = ExperimentService(session)
    await svc.get(exp_id)
    await request.app.state.experiments.cancel(exp_id)
    session.expire_all()
    return (await _summarised(svc, [await svc.get(exp_id)]))[0]


@router.delete("/experiments/{exp_id}", status_code=204)
async def delete_experiment(
    exp_id: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> Response:
    await gates.guard_red_team(session, user.role, exp_id=exp_id)
    await ExperimentService(session).delete(exp_id)
    return Response(status_code=204)
