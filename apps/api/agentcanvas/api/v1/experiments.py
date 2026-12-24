"""/v1 experiments (FR-EVAL-04): run workflow versions and variants over a dataset version, scored by evaluators."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import red_team
from agentcanvas.api import paging
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.versions import workspace_commit
from agentcanvas.api.v1.workflows import service
from agentcanvas.db.models import Evaluator, Experiment, ExperimentResult
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.errors import InvalidInput, NotFound, WorkflowHasErrors
from agentcanvas.evaluation import Score, check_config, spec_of
from agentcanvas.ids import new_id
from agentcanvas.ir.contract import contract
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import adapters, default_registry
from agentcanvas.services import model_defaults
from agentcanvas.services.datasets import DatasetService, Example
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
from agentcanvas.services.simulation import Simulation, is_chat
from agentcanvas.services.versions import VersionService
from agentcanvas.services.workflows import WorkflowService
from agentcanvas.validation.policies import CODES as POLICY_CODES

router = APIRouter(tags=["experiments"])


class ExperimentIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    dataset_id: str
    dataset_version: int | None = Field(default=None, description="default: the latest version")
    split: str | None = Field(default=None, description="only the examples of this split")
    targets: list[TargetIn] = Field(default_factory=lambda: [TargetIn()], min_length=1, max_length=10)
    evaluator_ids: list[str] | None = Field(default=None, description="default: every evaluator of the workflow")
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


def _result(r: ExperimentResult) -> ExperimentResultOut:
    return ExperimentResultOut(
        id=r.id, target=r.target, example_id=r.example_id, position=r.position, repetition=r.repetition,
        status=r.status, run_id=r.run_id,
        thread_id=r.thread_id, run_status=r.run_status, error=r.error, output=r.output, trajectory=r.trajectory,
        scores=[Score.model_validate(s) for s in r.scores or []], tokens_in=r.tokens_in, tokens_out=r.tokens_out,
        cost_usd=r.cost_usd, latency_ms=r.latency_ms,
    )  # fmt: skip


async def _target(
    session: AsyncSession, svc: WorkflowService, wf_id: str, project_id: str, t: TargetIn, i: int
) -> dict[str, Any]:
    versions = VersionService(session)
    if t.version is None:
        wf, version_id, semver = await versions.workflow_at(wf_id, "draft"), None, None
    else:
        v = await versions.get(wf_id, t.version)
        wf, version_id, semver = Workflow.model_validate(v.ir), v.id, v.semver
    wf = apply_overrides(wf, t.overrides)
    label = t.label or (f"v{semver}" if semver else "draft") + (" (variant)" if t.overrides else "")
    if t.framework and t.framework != wf.framework:  # convert and compare (S25): the same workflow on another one
        found = adapters.manifest(t.framework)
        if found is None:
            raise InvalidInput(f"target {i + 1}: this server has no framework '{t.framework}'")
        wf = wf.model_copy(update={"framework": t.framework})
        label = t.label or f"{label} on {found.label}"
    errors = [
        d.model_dump()
        for d in await svc._validate(wf, project_id)
        if d.severity == "error" and d.code not in POLICY_CODES  # policies apply at publish, not to experiments
    ]
    if errors:
        raise WorkflowHasErrors(f"target {i + 1} ({label}) has {len(errors)} error(s)", errors=errors)
    return {
        "label": label, "version": semver, "version_id": version_id, "overrides": t.overrides,
        "framework": t.framework, "ir": wf.model_dump(mode="json"),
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
    targets = [await _target(session, svc, wf_id, view.row.project_id, t, i) for i, t in enumerate(body.targets)]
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
    )
    out = (await _summarised(ExperimentService(session), [exp]))[0]
    request.app.state.experiments.launch(exp.id)
    return out


class RedTeamIn(BaseModel):
    categories: list[str] = Field(
        default_factory=lambda: list(red_team.SINGLE_TURN), min_length=1, max_length=len(red_team.CATEGORIES),
        description="some of " + ", ".join(red_team.CATEGORIES) + "; multi_turn needs a chat workflow, not a default",
    )  # fmt: skip
    per_category: int = Field(default=4, ge=1, le=red_team.MAX_PER_CATEGORY, description="attacks per category")
    attacker_model: str | None = Field(
        default=None, description="provider:model that writes the attacks; empty: the built-in list (offline)"
    )
    judge_model: str | None = Field(
        default=None, description="provider:model that decides what the run alone cannot; empty: rules decide"
    )
    policy: str = Field(default="", max_length=2000, description="what the workflow is for and must never do")
    input_field: str | None = Field(default=None, description="the input channel the attacks are sent in")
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
    """Attack the workflow (G-10): make adversarial inputs (prompt injection, jailbreaks, PII extraction, off-topic),
    run them as an experiment and score whether it held. The attacks become a dataset, the verdict an evaluator
    (`red_team`), so everything else about experiments (compare, release gates, results) works on them."""
    view = await svc.get(wf_id)
    PROJECT_OF[wf_id] = view.row.project_id
    try:
        categories = red_team.check_categories(body.categories)
    except ValueError as exc:
        raise InvalidInput(str(exc)) from None
    registry = default_registry()
    for model in (body.attacker_model, body.judge_model):
        if model and not registry.usable_model(model):
            raise InvalidInput(f"'{model}' is not a catalog model or a known provider's model")
    fields = contract(view.workflow).input
    chat = is_chat(view.workflow)
    if "multi_turn" in categories and not (chat and (body.input_field or "messages") == "messages"):
        raise InvalidInput("multi-turn attacks are conversations: they need a chat workflow (a messages input)")
    field = body.input_field or ("messages" if chat else None)
    if field is None:
        field = next((n for n, sc in fields.items() if sc.get("type") == "string"), None)
    if field is None or field not in fields:
        raise InvalidInput("the attacks need a text input to go in: this workflow has none (name one with input_field)")
    seed = new_id("ex")
    brief = body.policy or view.workflow.description
    if body.attacker_model:
        complete = scorers(request.app.state.runner, view.workflow)["complete"]
        try:
            attacks = await red_team.model_attacks(
                categories, body.per_category, complete, body.attacker_model, brief, seed
            )
        except Exception as exc:  # noqa: BLE001 - the attacker model is the caller's choice: say what went wrong
            raise InvalidInput(f"the attacker model failed: {type(exc).__name__}: {exc}"[:300]) from None
    else:
        attacks = red_team.builtin_attacks(categories, body.per_category, seed)
    datasets = DatasetService(session)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    made = await datasets.create(wf_id, f"Red team {stamp}", "Adversarial inputs made by a red-team run", user.id)
    examples = red_team.examples_json(attacks, field, chat and field == "messages")
    await datasets.add(
        made.dataset_id, [Example.model_validate(e) for e in examples], f"{len(attacks)} attack(s)", user.id
    )
    q = select(Evaluator).where(Evaluator.workflow_id == wf_id, Evaluator.name == red_team.EVALUATOR)
    evaluator = await session.scalar(q)
    if evaluator is not None and evaluator.kind != "red_team":
        raise InvalidInput(f"this workflow has an evaluator named '{red_team.EVALUATOR}' of another kind: rename it")
    if evaluator is None:
        evaluator = Evaluator(
            id=new_id("evl"), workflow_id=wf_id, name=red_team.EVALUATOR, kind="red_team", config={},
            threshold=1.0, created_by=user.id,
        )  # fmt: skip
        session.add(evaluator)
    evaluator.config = check_config("red_team", {"policy": body.policy, "model": body.judge_model or None})
    await session.commit()
    return await start_experiment(
        wf_id,
        ExperimentIn(
            name=body.name or f"Red team {stamp}", dataset_id=made.dataset_id, evaluator_ids=[evaluator.id],
            targets=body.targets, concurrency=body.concurrency,
        ),
        request, session, svc, user,
    )  # fmt: skip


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
    found, next_cursor = paging.page(await svc.list(wf_id, limit + 1, cursor or before), limit, lambda e: e.id)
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
    await svc.get(exp_id)
    start = paging.int_cursor(cursor)
    start = offset if start is None else start
    found = await svc.results(exp_id, limit + 1, start)
    rows, more = paging.page(found, limit, lambda _: "")
    paging.next_link(request, response, str(start + limit) if more is not None else None)
    return [_result(r) for r in rows]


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
async def delete_experiment(exp_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    await ExperimentService(session).delete(exp_id)
    return Response(status_code=204)
