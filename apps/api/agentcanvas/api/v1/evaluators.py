"""/v1 evaluators (FR-EVAL-03): how a workflow's runs are scored in experiments and at the release gate."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import AnnotationQueue, Evaluator, ReleaseGate, WorkflowRow
from agentcanvas.db.repositories import ProjectRepo, WorkflowRepo
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound
from agentcanvas.evaluation import (
    DEFAULT_THRESHOLD,
    JUDGES,
    KINDS,
    ONLY_IN_EXPERIMENTS,
    Kind,
    Observation,
    Score,
    check_config,
    kind_schema,
    score,
    spec_of,
)
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.services import calibration, gates, model_defaults
from agentcanvas.services.experiments import scorers
from agentcanvas.services.projects import PROJECT_OF


async def gated(
    request: Request, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> None:
    """Editing or deleting an evaluator of a gated workflow needs an admin: it can lower the gate's bar."""
    if request.method in ("PATCH", "DELETE") and (evaluator_id := request.path_params.get("evaluator_id")):
        await gates.guard(session, user.role, evaluator_id=evaluator_id)


router = APIRouter(tags=["evaluators"], dependencies=[Depends(gated)])


class EvaluatorIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Kind
    config: dict[str, Any] = Field(default_factory=dict)
    threshold: float | None = Field(default=None, ge=0, le=1, description="passes at score >= threshold")


class EvaluatorPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    config: dict[str, Any] | None = None
    threshold: float | None = Field(default=None, ge=0, le=1)


class Confusion(BaseModel):
    both_pass: int
    judge_only: int = Field(description="the evaluator passed, people failed")
    people_only: int = Field(description="people passed, the evaluator failed")
    both_fail: int


class Disagreement(BaseModel):
    run_id: str
    thread_id: str
    judge: float = Field(description="the evaluator's score")
    people: float = Field(description="people's mean score, 0-1")


class EarlierCalibration(BaseModel):
    at: datetime | None = None
    kappa: float | None = None
    runs: int | None = None


class CalibrationOut(BaseModel):
    """How often the evaluator agreed with people on the same runs (AIQ-08b)."""

    runs: int = Field(description="labelled runs both scored")
    agreement: float | None = Field(description="share of runs with the same verdict, 0-1")
    kappa: float | None = Field(description="Cohen's kappa: agreement beyond chance (null: one verdict only)")
    kappa_interval: list[float] | None = Field(
        default=None, description="its 95% interval: what so many runs can show (null: kappa undefined)"
    )
    mean_error: float | None = Field(description="mean absolute difference of the scores, 0-1")
    confusion: Confusion
    unscored: int = Field(description="labelled runs the evaluator could not score")
    split: int = Field(default=0, description="runs left out because the reviewers split evenly")
    labels: Literal["annotation", "feedback"]
    queue_id: str | None = None
    queue: str | None = None
    criterion: str | None = None
    model: str | None = Field(default=None, description="the judge's model when it was calibrated")
    judge_tokens: int = 0
    judge_cost_usd: float = 0.0
    disagreements: list[Disagreement] = Field(default_factory=list, description="where they disagreed most")
    at: datetime
    by: str | None = None
    earlier: list[EarlierCalibration] = Field(
        default_factory=list, description="the calibrations before it with the same settings, newest first"
    )
    level: Literal["good", "fair", "poor", "one_sided", "too_few"] = Field(
        description=f"good: kappa >= {calibration.GOOD}; fair: >= {calibration.FAIR}; one_sided: kappa undefined; "
        f"too_few: under {calibration.MIN_RUNS} runs"
    )
    stale: str | None = Field(
        description="why it no longer describes the evaluator (its settings, or the instructions AgentCanvas gives "
        "judges, changed); null: fresh"
    )
    min_runs: int = calibration.MIN_RUNS


class EvaluatorOut(EvaluatorIn):
    id: str
    workflow_id: str
    effective_threshold: float
    created_at: datetime
    calibration: CalibrationOut | None = Field(default=None, description="its last calibration against people")


def _calibration_out(e: Evaluator, others: list[Evaluator]) -> CalibrationOut | None:
    cal = e.calibration
    if not cal:
        return None
    spec = spec_of(e, others).model_dump()
    return CalibrationOut.model_validate(
        {
            **cal,
            "kappa_interval": calibration.interval_of(cal),
            "level": calibration.level(cal),
            "stale": calibration.stale(cal, spec),
        }
    )


def _out(e: Evaluator, others: list[Evaluator] | None = None) -> EvaluatorOut:
    return EvaluatorOut(
        id=e.id, workflow_id=e.workflow_id, name=e.name, kind=e.kind, config=e.config, threshold=e.threshold,  # type: ignore[arg-type]
        effective_threshold=e.threshold if e.threshold is not None else DEFAULT_THRESHOLD.get(e.kind, 1.0),
        created_at=e.created_at, calibration=_calibration_out(e, others or []),
    )  # fmt: skip


async def siblings(session: AsyncSession, wf_id: str) -> list[Evaluator]:
    q = select(Evaluator).where(Evaluator.workflow_id == wf_id).order_by(Evaluator.created_at, Evaluator.id)
    return list((await session.scalars(q)).all())


async def _check_parts(session: AsyncSession, wf_id: str, name: str, kind: str, config: dict[str, Any]) -> None:
    """A composite combines other plain evaluators of the same workflow."""
    if kind != "composite":
        return
    by_name = {e.name: e for e in await siblings(session, wf_id)}
    for part in config["evaluators"]:
        e = by_name.get(part)
        if part == name or e is None:
            raise InvalidInput(f"composite evaluator: '{part}' is not another evaluator of this workflow")
        if e.kind in ("composite", "pairwise"):
            raise InvalidInput(f"composite evaluator: '{part}' is a {e.kind} evaluator; combine plain ones")


def _composites_of(name: str, evaluators: list[Evaluator]) -> list[Evaluator]:
    return [x for x in evaluators if x.kind == "composite" and name in x.config.get("evaluators", [])]


async def _rename(session: AsyncSession, e: Evaluator, name: str) -> None:
    """The new name, also where the workflow refers to the old one: its composites and its queues' rules. (A release
    gate measures with its own copy, under the name it was saved with.)"""
    old = e.name
    composites = _composites_of(old, await siblings(session, e.workflow_id))
    queues = (await session.scalars(select(AnnotationQueue).where(AnnotationQueue.workflow_id == e.workflow_id))).all()
    e.name = name

    def renamed(by_name: dict[str, Any]) -> dict[str, Any]:
        return {name if k == old else k: v for k, v in by_name.items()}

    for c in composites:
        parts = [name if n == old else n for n in c.config["evaluators"]]
        c.config = {**c.config, "evaluators": parts, "weights": renamed(c.config.get("weights") or {})}
    for q in queues:
        if old in (below := q.rules.get("scores_below") or {}):
            q.rules = {**q.rules, "scores_below": renamed(below)}


async def _checked(session: AsyncSession, wf_id: str, kind: str, config: dict[str, Any]) -> dict[str, Any]:
    """The config, valid for its kind in the workflow's project (422 otherwise). A judge saved without a model gets
    the project's judge model now (Settings > Models), so its scores keep saying which model gave them."""
    row = await WorkflowRepo(session).require(wf_id)
    settings = (await ProjectRepo(session).require(row.project_id)).settings
    if kind in JUDGES and not config.get("model"):
        config = {**config, "model": model_defaults.require(settings, "judge")}
    return check_config(kind, config, lambda model: model_defaults.problem(settings, model))


async def _get(session: AsyncSession, evaluator_id: str) -> Evaluator:
    e = await session.get(Evaluator, evaluator_id)
    if e is None:
        raise NotFound(f"evaluator '{evaluator_id}' not found")
    return e


async def _commit(session: AsyncSession, name: str) -> None:
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise Conflict(f"this workflow already has an evaluator named '{name}'") from None


class EvaluatorKindOut(BaseModel):
    kind: str
    label: str
    description: str
    config_schema: dict[str, Any] = Field(description="JSON Schema of the kind's config, for a form")
    default_threshold: float
    experiments_only: bool


@router.get("/evaluator-kinds", response_model=list[EvaluatorKindOut])
async def evaluator_kinds() -> list[EvaluatorKindOut]:
    """Every kind of evaluator with its form: label, what it checks, the schema of its config, its pass mark."""
    return [
        EvaluatorKindOut(
            kind=k,
            label=label,
            description=what,
            config_schema=kind_schema(k),
            default_threshold=DEFAULT_THRESHOLD.get(k, 1.0),
            experiments_only=k in ONLY_IN_EXPERIMENTS,
        )
        for k, (label, what) in KINDS.items()
    ]


@router.get("/workflows/{wf_id}/evaluators", response_model=list[EvaluatorOut])
async def list_evaluators(
    wf_id: str, session: AsyncSession = Depends(get_session), pages: paging.Pager = paging.pager()
) -> list[EvaluatorOut]:
    found = await siblings(session, wf_id)
    return [_out(e, found) for e in pages.window(found, lambda e: e.id)]


@router.post("/workflows/{wf_id}/evaluators", response_model=EvaluatorOut, status_code=201)
async def create_evaluator(
    wf_id: str,
    body: EvaluatorIn,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> EvaluatorOut:
    config = await _checked(session, wf_id, body.kind, body.config)
    await _check_parts(session, wf_id, body.name, body.kind, config)
    e = Evaluator(
        id=new_id("evl"), workflow_id=wf_id, name=body.name, kind=body.kind, config=config,
        threshold=body.threshold, created_by=user.id,
    )  # fmt: skip
    session.add(e)
    await _commit(session, body.name)
    return _out(e)


@router.patch("/evaluators/{evaluator_id}", response_model=EvaluatorOut)
async def update_evaluator(
    evaluator_id: str, body: EvaluatorPatch, session: AsyncSession = Depends(get_session)
) -> EvaluatorOut:
    e = await _get(session, evaluator_id)
    name = e.name if body.name is None else body.name
    if body.config is not None:
        config = await _checked(session, e.workflow_id, e.kind, body.config)
        await _check_parts(session, e.workflow_id, name, e.kind, config)
        e.config = config
    if name != e.name:
        await _rename(session, e, name)
    if "threshold" in body.model_fields_set:
        e.threshold = body.threshold
    await _commit(session, e.name)
    return _out(e, await siblings(session, e.workflow_id))


@router.delete("/evaluators/{evaluator_id}", status_code=204)
async def delete_evaluator(evaluator_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    e = await _get(session, evaluator_id)
    if used := [x.name for x in _composites_of(e.name, await siblings(session, e.workflow_id))]:
        raise Conflict(f"'{e.name}' is part of the composite evaluator '{used[0]}': take it out of that one first")
    await session.delete(e)
    await session.commit()
    return Response(status_code=204)


@router.post("/evaluators/{evaluator_id}/try", response_model=Score)
async def try_evaluator(
    evaluator_id: str, body: Observation, request: Request, session: AsyncSession = Depends(get_session)
) -> Score:
    """Score a hand-written observation (input, output, reference, trajectory) without running anything."""
    e = await _get(session, evaluator_id)
    resolved = spec_of(e, await siblings(session, e.workflow_id))
    row = await session.get(WorkflowRow, e.workflow_id)
    assert row is not None
    wf = Workflow.model_validate(row.draft_ir)
    PROJECT_OF[wf.id] = row.project_id  # the judge's keys and workspace code come from this workflow's project
    await session.close()  # no connection held while a judge model answers
    return await score(resolved, body, **scorers(request.app.state.runner, wf))


class CalibrateIn(BaseModel):
    labels: Literal["annotation", "feedback"] = Field(
        default="annotation",
        description="annotation: reviewers' points on one criterion of a queue; feedback: end users' thumbs up/down",
    )
    queue_id: str | None = Field(default=None, description="the annotation queue (labels: annotation)")
    criterion: str | None = Field(default=None, description="its rubric criterion that matches this evaluator")
    runs: int = Field(
        default=calibration.DEFAULT_RUNS, ge=1, le=calibration.MAX_RUNS,
        description="the newest labelled runs to score (each is one judge call)",
    )  # fmt: skip
    days: int = Field(default=90, ge=1, le=365, description="labels given in the last this many days")


async def _may_calibrate(session: AsyncSession, role: str, e: Evaluator) -> None:
    """A release gate that requires calibrated judges measures with this calibration: like the gate's dataset and
    evaluators, only an admin may change it, so a builder cannot pick labels that flatter the judge (403)."""
    if role == "admin":
        return
    q = select(ReleaseGate).where(ReleaseGate.workflow_id == e.workflow_id, ReleaseGate.judge_min_kappa.is_not(None))
    for gate in (await session.scalars(q)).all():
        if gate.evaluators is None or e.name in {x["name"] for x in calibration.judges_of(list(gate.evaluators))}:
            raise Forbidden(
                f"the '{gate.environment}' release gate requires '{e.name}' calibrated; only an admin can calibrate it"
            )


@router.post("/evaluators/{evaluator_id}/calibrate", response_model=EvaluatorOut)
async def calibrate_evaluator(
    evaluator_id: str,
    body: CalibrateIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> EvaluatorOut:
    """Calibrate the evaluator against people (AIQ-08b): score the newest runs people labelled (a queue's criterion,
    or end users' thumbs) with the evaluator as it is saved, and compare the verdicts: agreement, Cohen's kappa, the
    confusion counts and the runs they disagreed on most. The result is kept on the evaluator until its settings
    change (then it is stale). Each run is one judge call, counted against the spending caps."""
    from agentcanvas.services.online import judge_cost
    from agentcanvas.services.projects import PROJECT_OF

    e = await _get(session, evaluator_id)
    if e.kind in ONLY_IN_EXPERIMENTS:
        raise InvalidInput(f"a {e.kind} evaluator compares two versions; people's labels of single runs cannot test it")
    await _may_calibrate(session, user.role, e)
    others = await siblings(session, e.workflow_id)
    spec = spec_of(e, others)
    since = calibration.since(body.days)
    if body.labels == "annotation":
        if not body.queue_id or not body.criterion:
            raise InvalidInput("name the annotation queue and its criterion to compare with")
        labels, split, queue = await calibration.annotation_labels(
            session, e.workflow_id, body.queue_id, body.criterion, since, body.runs
        )
        source: dict[str, Any] = {
            "labels": "annotation", "queue_id": body.queue_id, "queue": queue, "criterion": body.criterion,
        }  # fmt: skip
    else:
        labels, split = await calibration.feedback_labels(session, e.workflow_id, since, body.runs), 0
        source = {"labels": "feedback"}
    obs = await calibration.observations(session, e.workflow_id, labels)
    if not obs:
        raise InvalidInput(
            "no labelled runs to compare with: review runs in the queue, or collect end users' feedback, first"
            + (f" ({split} run(s) had reviewers split evenly)" if split else "")
        )
    row = await session.get(WorkflowRow, e.workflow_id)
    assert row is not None
    wf = Workflow.model_validate(row.draft_ir)
    PROJECT_OF[wf.id] = row.project_id  # the judge's keys and spending caps are this workflow's project's
    await session.close()  # no connection held while the judge answers
    usage: dict[str, dict[str, int]] = {}
    kit = scorers(request.app.state.runner, wf, usage)
    pairs, unscored = await calibration.judge_all(labels, obs, lambda o: score(spec, o, **kit))
    tokens, cost = judge_cost(usage)
    found = calibration.result(
        spec.model_dump(), pairs, unscored=unscored, split=split, source=source, by=user.id,
        judge_tokens=tokens, judge_cost_usd=cost,
    )  # fmt: skip
    e = await _get(session, evaluator_id)  # deleted meanwhile: 404
    e.calibration = calibration.with_earlier(found, e.calibration)
    await session.commit()
    return _out(e, await siblings(session, e.workflow_id))
