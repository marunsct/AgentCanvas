"""/v1 release gates (FR-EVAL-05): what an environment requires of an evaluation before a publish."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.workspace import _off_loop
from agentcanvas.db.models import Dataset, Evaluator, ReleaseGate
from agentcanvas.db.repositories import WorkflowRepo
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services import gates
from agentcanvas.services.datasets import DatasetService

router = APIRouter(tags=["release gates"])
ENVIRONMENT = r"^[a-z][a-z0-9-]{0,30}$"


class GateIn(gates.GateRules):
    dataset_id: str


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
        evaluators=None if g.evaluators is None else [x["name"] for x in g.evaluators], updated_at=g.updated_at,
        **gates.rules_of(g),
    )  # fmt: skip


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
    against people's labels at least that well (POST /evaluators/{id}/calibrate). With `use_lower_bound` the lower end
    of each number's 95% interval must reach its minimum, so a handful of examples does not pass by luck."""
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
    version = await DatasetService(session).version(ds.id, body.dataset_version)
    number, examples = version.number, version.examples
    if not body.min_scores and not gates.fitting(evaluators, examples):
        raise InvalidInput("add an evaluator to the workflow before gating a release on it")
    gates.check_rules(body)
    ws = request.app.state.projects.workspace((await WorkflowRepo(session).require(wf_id)).project_id)
    # the code pins read the workspace in turn with saves, off the event loop; nothing is changed before, so the
    # wait for the workspace holds no connection (db/held.py)
    pinned = await _off_loop(ws, lambda: gates.snapshot(evaluators, body.min_scores, ws.root, examples))
    gates.check_bounds(body, pinned)
    gate = await gate_for(session, wf_id, environment)
    if gate is None:
        gate = ReleaseGate(id=new_id("gate"), workflow_id=wf_id, environment=environment)
        session.add(gate)
    gates.set_rules(gate, body)
    gate.dataset_id, gate.dataset_version, gate.evaluators = body.dataset_id, number, pinned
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
