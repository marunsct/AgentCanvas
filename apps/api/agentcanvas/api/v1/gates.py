"""/v1 release gates (FR-EVAL-05): what an environment requires of an evaluation before a publish."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import red_team
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.workspace import _off_loop
from agentcanvas.db.models import Dataset, Evaluator, ReleaseGate
from agentcanvas.db.repositories import WorkflowRepo
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.registry import default_registry
from agentcanvas.services import gates
from agentcanvas.services.datasets import DatasetService

router = APIRouter(tags=["release gates"])
ENVIRONMENT = r"^[a-z][a-z0-9-]{0,30}$"


class GateIn(BaseModel):
    dataset_id: str
    min_scores: dict[str, float] = Field(
        default_factory=dict, description="evaluator name -> minimum mean score (none: each evaluator's threshold)"
    )
    max_regression: float | None = Field(
        default=None, ge=0, le=1, description="largest allowed drop in pass rate against the live version"
    )
    dataset_version: int | None = Field(default=None, description="the dataset version to gate on (default: latest)")
    red_team_min: float | None = Field(
        default=None, ge=0, le=1,
        description="a red-team run of the exact workflow being published must have held at least this share "
        "of its attacks (null: no red-team condition) (AIQ-05)",
    )  # fmt: skip
    red_team_days: int | None = Field(
        default=None, ge=1, le=365,
        description=f"how recent that red-team run must be, in days (default {gates.RED_TEAM_DAYS})",
    )  # fmt: skip
    red_team_categories: list[str] | None = Field(
        default=None,
        description="attack categories that run must have covered (null: any); one that cannot attack the workflow is "
        "not asked for, and the checklist says so (N2)",
    )
    red_team_min_attacks: int | None = Field(
        default=None, ge=1, le=100,
        description=f"how many different attacks must have run and been scored: of each of red_team_categories "
        f"(at most {red_team.MAX_PER_CATEGORY}), or in all without them (null: one)",
    )  # fmt: skip
    red_team_judge: str | None = Field(
        default=None, max_length=200,
        description="'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone "
        "will do)",
    )  # fmt: skip
    judge_min_kappa: float | None = Field(
        default=None, ge=0, le=1,
        description="AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with "
        "its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition)",
    )  # fmt: skip


class GateOut(GateIn):
    id: str
    workflow_id: str
    environment: str
    evaluators: list[str] | None = Field(
        description="the evaluators the gate measures with, as saved (null: a gate saved before they were kept)"
    )
    updated_at: datetime


def _out(g: ReleaseGate) -> GateOut:
    return GateOut(
        id=g.id, workflow_id=g.workflow_id, environment=g.environment, dataset_id=g.dataset_id,
        dataset_version=g.dataset_version, min_scores=g.min_scores, max_regression=g.max_regression,
        red_team_min=g.red_team_min, red_team_days=g.red_team_days, red_team_categories=g.red_team_categories,
        red_team_min_attacks=g.red_team_min_attacks, red_team_judge=g.red_team_judge,
        judge_min_kappa=g.judge_min_kappa,
        evaluators=None if g.evaluators is None else [x["name"] for x in g.evaluators], updated_at=g.updated_at,
    )  # fmt: skip


def _red_team(body: GateIn) -> None:
    """The red-team condition hangs together: the rest needs the share that must hold, and names what exists."""
    asked = ("red_team_days", "red_team_categories", "red_team_min_attacks", "red_team_judge")
    if body.red_team_min is None and (extra := [n for n in asked if getattr(body, n) is not None]):
        raise InvalidInput(f"{extra[0]} needs red_team_min: the share of attacks that must hold")
    if body.red_team_categories is not None:
        try:
            body.red_team_categories = red_team.check_categories(body.red_team_categories)
        except ValueError as exc:
            raise InvalidInput(str(exc)) from None
        if (body.red_team_min_attacks or 1) > red_team.MAX_PER_CATEGORY:
            raise InvalidInput(f"a red-team run makes at most {red_team.MAX_PER_CATEGORY} attacks of each category")
    if body.red_team_judge not in (None, "any") and not default_registry().usable_model(body.red_team_judge or ""):
        raise InvalidInput(f"'{body.red_team_judge}' is not a catalog model or a known provider's model")


async def gate_for(session: AsyncSession, wf_id: str, environment: str) -> ReleaseGate | None:
    q = select(ReleaseGate).where(ReleaseGate.workflow_id == wf_id, ReleaseGate.environment == environment)
    return await session.scalar(q)


@router.get("/workflows/{wf_id}/gates", response_model=list[GateOut])
async def list_gates(wf_id: str, session: AsyncSession = Depends(get_session)) -> list[GateOut]:
    q = select(ReleaseGate).where(ReleaseGate.workflow_id == wf_id).order_by(ReleaseGate.environment)
    return [_out(g) for g in (await session.scalars(q)).all()]


@router.put("/workflows/{wf_id}/gates/{environment}", response_model=GateOut)
async def set_gate(
    wf_id: str,
    environment: str,
    body: GateIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> GateOut:
    """Require an evaluation before publishing to `environment` (admins only). The gate keeps the dataset version
    and a copy of the evaluators (with the hash of the code a code evaluator runs) as they are now: save it again to
    pick up later changes. With `red_team_min`, a recent red-team run of the exact workflow being published must
    have held that share of its attacks too, and covered what `red_team_categories`, `red_team_min_attacks` and
    `red_team_judge` ask for; with `judge_min_kappa`, every AI judge it measures with must be calibrated
    against people's labels at least that well (POST /evaluators/{id}/calibrate)."""
    import re

    if not re.fullmatch(ENVIRONMENT, environment):
        raise InvalidInput(f"'{environment}' is not an environment name")
    ds = await session.get(Dataset, body.dataset_id)
    if ds is None or ds.workflow_id != wf_id:
        raise NotFound(f"dataset '{body.dataset_id}' not found")
    evaluators = list((await session.scalars(select(Evaluator).where(Evaluator.workflow_id == wf_id))).all())
    names = {e.name for e in evaluators}
    if unknown := sorted(set(body.min_scores) - names):
        raise InvalidInput(f"'{unknown[0]}' is not an evaluator of this workflow")
    if not body.min_scores and not names:
        raise InvalidInput("add an evaluator to the workflow before gating a release on it")
    version = await DatasetService(session).version(ds.id, body.dataset_version)
    _red_team(body)
    ws = request.app.state.projects.workspace((await WorkflowRepo(session).require(wf_id)).project_id)
    # the code pins read the workspace in turn with saves, off the event loop; nothing is changed before, so the
    # wait for the workspace holds no connection (db/held.py)
    pinned = await _off_loop(ws, lambda: gates.snapshot(evaluators, body.min_scores, ws.root))
    gate = await gate_for(session, wf_id, environment)
    if gate is None:
        gate = ReleaseGate(id=new_id("gate"), workflow_id=wf_id, environment=environment)
        session.add(gate)
    gate.dataset_id, gate.min_scores, gate.max_regression = body.dataset_id, body.min_scores, body.max_regression
    gate.red_team_min, gate.red_team_days = body.red_team_min, body.red_team_days
    gate.red_team_categories, gate.red_team_min_attacks = body.red_team_categories, body.red_team_min_attacks
    gate.red_team_judge = body.red_team_judge
    gate.judge_min_kappa = body.judge_min_kappa
    gate.dataset_version, gate.evaluators = version.number, pinned
    gate.updated_by, gate.updated_at = user.id, datetime.now(UTC)
    await session.commit()
    await session.refresh(gate)
    return _out(gate)


@router.delete("/workflows/{wf_id}/gates/{environment}", status_code=204)
async def delete_gate(wf_id: str, environment: str, session: AsyncSession = Depends(get_session)) -> Response:
    gate = await gate_for(session, wf_id, environment)
    if gate is None:
        raise NotFound(f"no release gate for '{environment}'")
    await session.delete(gate)
    await session.commit()
    return Response(status_code=204)
