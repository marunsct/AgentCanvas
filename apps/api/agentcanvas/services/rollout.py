"""Staged rollouts (AIQ-03): try a candidate version on part of a deployment's traffic before it serves everyone.

A rollout names a deployment, a **candidate** version and a mode:

- **canary**: `percent` of the deployment's *new conversations* run the candidate, the rest the live version. The
  deployment keeps serving its live version (`deployment.version_id` does not change) until the rollout completes,
  so stopping it needs no repointing: new conversations simply stop going to the candidate. Who gets the candidate is
  decided by a stable hash of the end user (when the caller names one) or of the new conversation, so one person keeps
  getting the same version while the percentage holds, and someone in at 5% is still in at 25%. A conversation stays
  on the version it started on while the rollout lasts (`redeploy.thread_version`).
- **shadow**: `percent` of the live version's runs that start a conversation are run again on the candidate, with
  the same input and context, as **dry runs** (tools that change things are recorded, not called) that nobody sees:
  `origin="shadow"`, a conversation of their own, never returned to a caller, no webhooks, no result messages, no
  Inbox items. Their cost is counted like any run's; their online scores are kept apart from the deployment's own.

`steps` are the percentages a canary moves through (`advance` goes to the next; at the last one it **completes**: the
candidate is released to the deployment like a promotion). A shadow rollout has one step; advancing it completes it.

**Rules.** A controller (`RolloutJob`, on the servers that run runs, one at a time per rollout under a lease in the
database) compares the candidate with the live version every `INTERVAL_S`: error rate, the share of runs an
organisation guard or a safety block stopped, the online evaluators' mean score and, when asked, what a successful
run costs and how long it takes; for a canary also each online
evaluator's own alert rules, on the candidate's scores alone (N6: a drift alert of the deployment mixes both versions,
so one that live caused rolled the candidate back). Once the candidate has `min_runs` finished runs,
breaking a rule **rolls the rollout back** on its own: no more traffic to the candidate, an audit entry, the
`rollout.rolled_back` event for the organisation's webhooks, and for a high-risk system a drafted AI incident. With
`advance_after_minutes` a healthy canary moves on to its next step by itself; it never completes by itself (a person
releases it).

**The same hours on both sides.** The live side is the live version's runs since the rollout began, like the
candidate's: how busy the hour is slows both. Until live has `min_runs` of them (or `min_scores` scores), its error and
guard rates (or scores) are taken from `BASELINE_DAYS` before the rollout began, so those rules protect from the start.
What a run costs and how long it takes is never judged against another time: those two rules wait for live's runs. Only
a canary at 100%, where live gets no new conversations, is compared with the days before.

**Costs that are not known.** A model without a price is not free (`_Side.unpriced`): while either side used one, the
cost rule judges nothing, `waiting_for` says which price is missing, and a canary does not move on by itself.

**Approvals.** Starting a rollout is a release: the environment's rule must allow promoting the candidate, and the
pre-release checklist (validation, policies, secrets, tests, the release gate) must pass. In an environment whose
rule asks for approvals the rollout waits (`pending`) behind a release request with action `rollout`; approving it
starts the rollout, and completing it later releases the version with those approvals. A request turned down,
withdrawn or expired cancels the rollout.

A deployment published, promoted or rolled back while a rollout is active ends it (`aborted`): what it compared
against is gone.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import socket
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Annotated, Any, Literal

from prometheus_client import Counter
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import Text, and_, case, cast, extract, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import observability
from agentcanvas.db.models import (
    AuditLog,
    Deployment,
    DeploymentRollout,
    Evaluator,
    GuardEvent,
    InterruptTask,
    OnlineEvaluator,
    ReleaseRequest,
    Run,
    RunScore,
    Thread,
    WorkflowVersion,
)
from agentcanvas.db.repositories import AuditRepo, ScopeRepo
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.registry import ModelOverlay
from agentcanvas.runtime.runner import price
from agentcanvas.services import incidents, org_models, outbound
from agentcanvas.services import stats as intervals
from agentcanvas.services.online import sampled

log = get_logger(__name__)

SHADOW = "shadow"  # the runner origin of a shadow run
DEFAULT_STEPS = [5, 25, 50, 100]
INTERVAL_S = 30.0  # how often each server's controller looks at the active rollouts
LEASE_S = 120.0  # a rollout being checked is not checked by another server for this long
BASELINE_DAYS = 7  # the live side counts the live version's runs from this long before the rollout began
ROLLING = ("pending", "active")
ENDED = ("completed", "aborted", "rolled_back", "cancelled")
SHADOWS_AT_ONCE = 8  # shadow runs starting at once per server: never more than the traffic it mirrors can afford

ROLLOUTS_ENDED = Counter("agentcanvas_rollouts_ended_total", "Staged rollouts that ended, by how", ["outcome"])
SHADOW_RUNS = Counter("agentcanvas_shadow_runs_total", "Shadow runs of a rollout's candidate, by what came of them",
                      ["outcome"])  # fmt: skip


class RolloutRules(BaseModel):
    """When the controller rolls a rollout back on its own, and when a healthy canary moves on."""

    min_runs: int = Field(default=20, ge=1, le=100_000, description="finished candidate runs before any rule is judged")
    max_error_rate_increase: float | None = Field(
        default=0.05,
        ge=0,
        le=1,
        description="roll back when the candidate's error rate is this much above live's (null: off)",
    )
    max_guard_block_rate_increase: float | None = Field(
        default=0.05, ge=0, le=1,
        description="roll back when the share of runs a guard stopped is this much above live's (null: off)",
    )  # fmt: skip
    max_score_drop: float | None = Field(
        default=0.1,
        ge=0,
        le=1,
        description="roll back when the online evaluators' mean is this much below live's (null: off)",
    )
    max_cost_increase: float | None = Field(
        default=None, ge=0, le=100,
        description="roll back when a successful run's mean cost is this share above live's (0.5: half as much "
        "again), with `min_runs` of them on each side (null: off)",
    )  # fmt: skip
    max_latency_increase: float | None = Field(
        default=None, ge=0, le=100,
        description="roll back when a successful run takes this share longer than live's on average (1: twice as "
        "long), with `min_runs` of them on each side (null: off)",
    )  # fmt: skip
    min_scores: int = Field(
        default=10, ge=1, le=100_000, description="online scores each side needs before scores count"
    )
    abort_on_eval_alert: bool = Field(
        default=True,
        description="canary: roll back when the candidate's own scores break an online evaluator's alert rules "
        "(below its floor while live is not, or further below live than it allows), with `min_scores` of them",
    )
    advance_after_minutes: int | None = Field(
        default=None, ge=1, le=10_080,
        description="canary: move on to the next step after this long when healthy (not past the last; null: by hand)",
    )  # fmt: skip


# why an admin releases over a failed gate, as the audit log keeps it: blanks alone are no reason
OverrideReason = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None, AfterValidator(lambda v: v or None)
]


class RolloutIn(BaseModel):
    version: str = Field(min_length=1, max_length=40, description="the candidate, by version id or semver")
    mode: Literal["canary", "shadow"] = "canary"
    steps: list[int] | None = Field(
        default=None, min_length=1, max_length=10,
        description="canary: the percentages of new conversations it moves through, rising (default 5, 25, 50, 100)",
    )  # fmt: skip
    percent: int | None = Field(default=None, ge=1, le=100, description="shadow: the share of live runs mirrored (100)")
    rules: RolloutRules = Field(default_factory=RolloutRules)
    message: str = Field("", max_length=500)
    override_reason: OverrideReason = Field(
        default=None, description="admins: start although the release gate fails (audited)"
    )

    @field_validator("steps")
    @classmethod
    def _rising(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        if any(p < 1 or p > 100 for p in v):
            raise ValueError("each step is a percentage from 1 to 100")
        if any(b <= a for a, b in pairwise(v)):
            raise ValueError("steps rise: each is larger than the one before")
        return v

    def plan(self) -> tuple[list[int], int]:
        """The steps and the starting percentage."""
        if self.mode == "shadow":
            if self.steps is not None:
                raise InvalidInput("a shadow rollout has no steps: give `percent`, the share of live runs mirrored")
            p = self.percent or 100
            return [p], p
        if self.percent is not None:
            raise InvalidInput("a canary moves through `steps`; `percent` is for shadow rollouts")
        steps = self.steps or list(DEFAULT_STEPS)
        return steps, steps[0]


class ArmStats(BaseModel):
    runs: int = Field(description="finished runs (success or error)")
    errors: int
    error_rate: float | None
    error_interval: list[float] | None = Field(default=None, description="the 95% interval of `error_rate`")
    guard_blocked: int = Field(description="runs a guard or safety block stopped")
    guard_block_rate: float | None
    guard_block_interval: list[float] | None = Field(default=None, description="the interval of `guard_block_rate`")
    succeeded: int = Field(
        default=0,
        description="the successful runs that time and cost are taken from (live: since the rollout began, unless a "
        "canary gives it no new conversations)",
    )
    mean_cost_usd: float | None = Field(
        default=None, description="mean cost of a successful run, in USD (null: not known, see `unpriced`)"
    )
    costed: int = Field(default=0, description="how many of `succeeded` have a known cost: what the mean is of")
    unpriced: list[str] = Field(
        default_factory=list,
        description="models without a price that answered these runs: what they cost is not known, so the cost rule "
        "is not judged",
    )
    mean_seconds: float | None = Field(
        default=None, description="mean time of a successful run from its start to its end, in seconds"
    )
    scored: int = Field(description="online scores")
    mean_score: float | None


class Comparison(BaseModel):
    live: ArmStats
    candidate: ArmStats
    breach: str | None = Field(None, description="the rule the candidate breaks (none: healthy, or too early)")
    judged: bool = Field(description="the candidate has enough runs for the rules to be judged")
    waiting_for: str | None = Field(
        default=None,
        description="too little data: what is still missing before every rule can be judged (null: nothing). A canary "
        "does not move on by itself until then",
    )
    live_since: datetime | None = Field(
        default=None,
        description="from when the live version's runs, errors and guard rates count: the rollout's start once it has "
        "`min_runs` since then, else a week before",
    )
    at: datetime


class RolloutOut(BaseModel):
    id: str
    deployment_id: str
    environment: str
    candidate_version_id: str
    candidate_semver: str
    live_version_id: str
    live_semver: str | None
    mode: Literal["canary", "shadow"]
    status: Literal["pending", "active", "completed", "aborted", "rolled_back", "cancelled"]
    percent: int = Field(
        description="canary: the share of new conversations on the candidate; shadow: of runs mirrored"
    )
    steps: list[int]
    step: int = Field(description="where it is in `steps` (from 0)")
    rules: RolloutRules
    reason: str | None = Field(description="why it ended")
    release_request_id: str | None = Field(description="the release request its approvers decide (pending)")
    message: str
    started_by: str | None
    started_at: datetime | None
    step_started_at: datetime | None
    ended_by: str | None = Field(description="who ended it (none: the controller, by a rule)")
    ended_at: datetime | None
    created_at: datetime
    comparison: Comparison | None = Field(None, description="the candidate against the live version, now")


# ------------------------------------------------------------------------------------------------ routing ----
_PARSED: OrderedDict[str, Workflow] = OrderedDict()  # published versions never change: parsed once


async def _workflow(s: AsyncSession, version_id: str) -> Workflow | None:
    found = _PARSED.get(version_id)
    if found is not None:
        _PARSED.move_to_end(version_id)
        return found
    ver = await s.get(WorkflowVersion, version_id)
    if ver is None:
        return None
    wf = Workflow.model_validate(ver.ir)
    _PARSED[version_id] = wf
    while len(_PARSED) > 64:
        _PARSED.popitem(last=False)
    return wf


async def active(s: AsyncSession, dep_id: str) -> DeploymentRollout | None:
    """The deployment's active rollout (None: it serves its live version to everyone)."""
    return await s.scalar(
        select(DeploymentRollout).where(DeploymentRollout.deployment_id == dep_id, DeploymentRollout.status == "active")
    )


async def serve(s: AsyncSession, dep: Deployment, wf: Workflow, sticky: str | None = None) -> tuple[Workflow, str]:
    """The workflow and version a *new* conversation of `dep` runs: the canary's candidate for its share of them, else
    the live version (`wf`). `sticky`: the end user, when known, so they keep getting the same version; else each new
    conversation is drawn afresh (and stays where it was drawn: `redeploy.thread_version`)."""
    ro = await active(s, dep.id)
    if ro is None or ro.mode != "canary" or ro.live_version_id != dep.version_id or ro.percent <= 0:
        return wf, dep.version_id
    if not sampled(sticky or secrets.token_hex(8), ro.id, ro.percent / 100):
        return wf, dep.version_id
    candidate = await _workflow(s, ro.candidate_version_id)
    if candidate is None:
        return wf, dep.version_id
    return candidate, ro.candidate_version_id


async def stays_on(s: AsyncSession, thread_id: str, pinned_id: str, current_id: str) -> bool:
    """Whether a conversation that started on `pinned_id` stays there although its deployment serves `current_id`: it
    is the candidate of the deployment's active canary, which compares against `current_id`."""
    dep_id = select(Thread.deployment_id).where(Thread.id == thread_id).scalar_subquery()
    found = await s.scalar(
        select(DeploymentRollout.id).where(
            DeploymentRollout.deployment_id == dep_id, DeploymentRollout.status == "active",
            DeploymentRollout.mode == "canary", DeploymentRollout.candidate_version_id == pinned_id,
            DeploymentRollout.live_version_id == current_id,
        )
    )  # fmt: skip
    return found is not None


# --------------------------------------------------------------------------------------------- comparison ----
def _rate(n: int, of: int) -> float | None:
    return round(n / of, 4) if of else None


def _seconds(s: AsyncSession) -> Any:
    """How long a run took, in SQL."""
    if s.bind is not None and s.bind.dialect.name == "postgresql":
        return extract("epoch", Run.ended_at - Run.started_at)
    return (func.julianday(Run.ended_at) - func.julianday(Run.started_at)) * 86_400


def _interval(n: int, of: int) -> list[float] | None:
    found = intervals.wilson(n, of)
    return None if found is None else [round(found[0], 4), round(found[1], 4)]


@dataclass
class _Side:
    """What one side's runs since some moment add up to."""

    runs: int = 0
    errors: int = 0
    blocked: int = 0
    succeeded: int = 0
    seconds: float | None = None  # a successful run's mean time
    costed: int = 0  # successful runs whose cost is known ...
    cost: float = 0.0  # ... and what they cost together
    unpriced: set[str] = field(default_factory=set)  # models without a price that answered successful runs
    scores: dict[str, tuple[int, float]] = field(default_factory=dict)  # by evaluator: how many, their mean

    @property
    def scored(self) -> int:
        return sum(n for n, _ in self.scores.values())


async def _sides(
    s: AsyncSession, ro: DeploymentRollout, began: datetime, since: datetime, overlay: ModelOverlay
) -> tuple[_Side, _Side]:
    """The live version's runs since `since`, and the candidate's since the rollout `began`."""
    shadow = Run.origin == SHADOW
    not_shadow = or_(Run.origin.is_(None), Run.origin != SHADOW)
    cand_side = and_(
        Run.workflow_version_id == ro.candidate_version_id, Run.started_at >= began,
        shadow if ro.mode == "shadow" else not_shadow,
    )  # fmt: skip
    live_side = and_(Run.workflow_version_id == ro.live_version_id, Run.started_at >= since, not_shadow)
    arm = case((cand_side, "candidate"), (live_side, "live"), else_=None).label("arm")
    of_dep = (Thread.deployment_id == ro.deployment_id, or_(cand_side, live_side))
    finished = Run.status.in_(("success", "error"))
    succeeded = (Run.status == "success", Run.ended_at.is_not(None))
    sides = {"live": _Side(), "candidate": _Side()}
    q = (
        select(arm, func.count(), func.sum(case((Run.status == "error", 1), else_=0)))
        .join(Thread, Thread.id == Run.thread_id)
        .where(*of_dep, finished)
        .group_by(arm)
    )
    for a, n, errors in (await s.execute(q)).all():
        if a in sides:
            sides[a].runs, sides[a].errors = int(n or 0), int(errors or 0)
            sides[a].succeeded = sides[a].runs - sides[a].errors
    q = (
        select(arm, func.avg(_seconds(s)))
        .join(Thread, Thread.id == Run.thread_id)
        .where(*of_dep, *succeeded)
        .group_by(arm)
    )
    for a, took in (await s.execute(q)).all():
        if a in sides:
            sides[a].seconds = max(0.0, float(took or 0))
    models = cast(Run.models, Text).label("answered_by")
    free = case((and_(Run.cost_usd == 0, Run.tokens_in + Run.tokens_out > 0), 1), else_=0).label("uncharged")
    q = (
        select(arm, models, free, func.count(), func.sum(Run.cost_usd))
        .join(Thread, Thread.id == Run.thread_id)
        .where(*of_dep, *succeeded)
        .group_by(arm, models, free)
    )
    for a, named, uncharged, n, cost in (await s.execute(q)).all():
        if a not in sides:
            continue
        used = [str(m) for m in (json.loads(named) if named else None) or []]
        if missing := {m for m in used if price(m, 1_000_000, 1_000_000, overlay=overlay) is None}:
            sides[a].unpriced |= missing
        elif uncharged and (not used or any(price(m, 1_000_000, 1_000_000, overlay=overlay) for m in used)):
            continue  # called before its model had a price: what it cost was never counted
        else:
            sides[a].costed += int(n or 0)
            sides[a].cost += float(cost or 0)
    q = (
        select(arm, func.count(func.distinct(GuardEvent.run_id)))
        .join(Run, Run.id == GuardEvent.run_id)
        .join(Thread, Thread.id == Run.thread_id)
        .where(GuardEvent.deployment_id == ro.deployment_id, GuardEvent.outcome == "blocked",
               GuardEvent.created_at >= since, *of_dep, finished)
        .group_by(arm)
    )  # fmt: skip
    for a, n in (await s.execute(q)).all():
        if a in sides:
            sides[a].blocked = int(n or 0)
    q = (
        select(arm, RunScore.evaluator, func.count(RunScore.score), func.avg(RunScore.score))
        .join(Run, Run.id == RunScore.run_id)
        .join(Thread, Thread.id == Run.thread_id)
        .where(RunScore.source == "online", RunScore.score.is_not(None), RunScore.created_at >= since, *of_dep)
        .group_by(arm, RunScore.evaluator)
    )
    for a, name, n, mean in (await s.execute(q)).all():
        if a in sides and n:
            sides[a].scores[name] = (int(n), float(mean))
    return sides["live"], sides["candidate"]


def _stats(rates: _Side, means: _Side, scores: _Side) -> ArmStats:
    """One side as shown and judged: its rates, its cost and time, and its scores, each from the runs given."""
    mean = sum(k * m for k, m in scores.scores.values()) / scores.scored if scores.scored else None
    known = means.costed and not means.unpriced
    return ArmStats(
        runs=rates.runs, errors=rates.errors, error_rate=_rate(rates.errors, rates.runs),
        error_interval=_interval(rates.errors, rates.runs), guard_blocked=rates.blocked,
        guard_block_rate=_rate(rates.blocked, rates.runs), guard_block_interval=_interval(rates.blocked, rates.runs),
        scored=scores.scored, mean_score=None if mean is None else round(mean, 4), succeeded=means.succeeded,
        mean_cost_usd=round(means.cost / means.costed, 6) if known else None, costed=means.costed,
        unpriced=sorted(means.unpriced), mean_seconds=None if means.seconds is None else round(means.seconds, 2),
    )  # fmt: skip


async def compare(s: AsyncSession, ro: DeploymentRollout, now: datetime | None = None) -> Comparison:
    """The candidate's runs since the rollout began against the live version's of the same time, or, where those are
    still too few for a rule that does not depend on the hour, from `BASELINE_DAYS` before (see the module's text)."""
    now = now or datetime.now(UTC)
    rules = RolloutRules.model_validate(ro.rules or {})
    # a second early: a run's `started_at` has second resolution on SQLite (R-11)
    began = (ro.started_at or ro.created_at).replace(microsecond=0) - timedelta(seconds=1)
    org_id = await ScopeRepo(s).org_of("deployment", ro.deployment_id)
    overlay = (await org_models.load(s, org_id))[0] if org_id else ModelOverlay()
    beside, tried = await _sides(s, ro, began, began, overlay)
    few_runs, few_scores = beside.runs < rules.min_runs, beside.scored < rules.min_scores
    before, since = beside, began - timedelta(days=BASELINE_DAYS)
    if few_runs or (few_scores and tried.scored):
        before, _ = await _sides(s, ro, began, since, overlay)
    alone = ro.mode == "canary" and ro.percent >= 100  # live gets no new conversations: only its past is left
    means = before if alone and beside.succeeded < rules.min_runs else beside
    live_scores = before if few_scores else beside
    live, cand = _stats(before if few_runs else beside, means, live_scores), _stats(tried, tried, tried)

    judged = cand.runs >= rules.min_runs
    q = (
        select(Evaluator.name, OnlineEvaluator)
        .join(Evaluator, Evaluator.id == OnlineEvaluator.evaluator_id)
        .where(OnlineEvaluator.deployment_id == ro.deployment_id, OnlineEvaluator.sampling > 0)
        .order_by(Evaluator.name)
    )
    onlines = [(name, online) for name, online in (await s.execute(q)).all()]
    own = ro.mode == "canary" and rules.abort_on_eval_alert
    breach = None
    if judged:
        breach = _breach(rules, live, cand)
        if breach is None and own:
            breach = _own_alert(rules, onlines, live_scores.scores, tried.scores)
    return Comparison(
        live=live, candidate=cand, breach=breach, judged=judged, live_since=since if few_runs else began, at=now,
        waiting_for=_waiting(rules, live, cand, bool(onlines) and (rules.max_score_drop is not None or own)),
    )  # fmt: skip


def _waiting(rules: RolloutRules, live: ArmStats, cand: ArmStats, by_score: bool) -> str | None:
    """What there is still too little of to judge every rule; None: there is enough."""
    missing = []
    if cand.runs < rules.min_runs:
        missing.append(f"{cand.runs} of {rules.min_runs} finished runs of the candidate")
    if rules.max_cost_increase is not None or rules.max_latency_increase is not None:
        for who, arm in (("the candidate", cand), ("the live version", live)):
            if arm.succeeded < rules.min_runs and not (arm is cand and cand.runs < rules.min_runs):
                missing.append(f"{arm.succeeded} of {rules.min_runs} successful runs of {who}")
    if rules.max_cost_increase is not None:
        for who, arm in (("the candidate", cand), ("the live version", live)):
            if arm.unpriced:
                missing.append(f"a price for {', '.join(arm.unpriced)} (Settings > Models): what a run of {who} costs "
                               "is not known")  # fmt: skip
            elif arm.costed < rules.min_runs <= arm.succeeded:
                missing.append(f"{arm.costed} of {rules.min_runs} successful runs of {who} with a known cost")
    if by_score:
        for who, arm in (("the candidate", cand), ("the live version", live)):
            if arm.scored < rules.min_scores:
                missing.append(f"{arm.scored} of {rules.min_scores} online scores of {who}")
    return "; ".join(missing) or None


def _own_alert(
    rules: RolloutRules, onlines: list[tuple[str, OnlineEvaluator]],
    live: dict[str, tuple[int, float]], cand: dict[str, tuple[int, float]],
) -> str | None:  # fmt: skip
    """The first online evaluator whose alert rules the candidate's own scores break. Not when live is below the same
    floor: that is the deployment's trouble, not the candidate's."""
    for name, online in onlines:
        n, mean = cand.get(name, (0, 0.0))
        ln, base = live.get(name, (0, 0.0))
        if n < rules.min_scores:
            continue
        known = ln >= rules.min_scores
        if online.alert_below is not None and mean < online.alert_below and not (known and base < online.alert_below):
            return f"online evaluator {name}: the candidate's own mean {mean:.2f} is below {online.alert_below:g}"
        if online.alert_drop is not None and known and base - mean > online.alert_drop + 1e-9:
            return (f"online evaluator {name}: the candidate's own mean {mean:.2f} against live's {base:.2f} "
                    f"(allowed {online.alert_drop:g} lower)")  # fmt: skip
    return None


def _breach(rules: RolloutRules, live: ArmStats, cand: ArmStats) -> str | None:
    """The first rule the candidate breaks, said in words; None when it breaks none."""
    if rules.max_error_rate_increase is not None and cand.error_rate is not None:
        base = live.error_rate or 0.0
        if cand.error_rate - base > rules.max_error_rate_increase + 1e-9:
            return (f"error rate {cand.error_rate:.0%} against live's {base:.0%} (allowed "
                    f"{rules.max_error_rate_increase:.0%} more)")  # fmt: skip
    if rules.max_guard_block_rate_increase is not None and cand.guard_block_rate is not None:
        base = live.guard_block_rate or 0.0
        if cand.guard_block_rate - base > rules.max_guard_block_rate_increase + 1e-9:
            return (f"guards stopped {cand.guard_block_rate:.0%} of runs against live's {base:.0%} (allowed "
                    f"{rules.max_guard_block_rate_increase:.0%} more)")  # fmt: skip
    if (
        rules.max_score_drop is not None and cand.mean_score is not None and live.mean_score is not None
        and cand.scored >= rules.min_scores and live.scored >= rules.min_scores
        and live.mean_score - cand.mean_score > rules.max_score_drop + 1e-9
    ):  # fmt: skip
        return (f"online score {cand.mean_score:.2f} against live's {live.mean_score:.2f} (allowed "
                f"{rules.max_score_drop:g} lower)")  # fmt: skip
    if min(cand.succeeded, live.succeeded) < rules.min_runs:
        return None  # what a run costs and takes says little yet
    costs_known = min(cand.costed, live.costed) >= rules.min_runs and not (cand.unpriced or live.unpriced)
    if costs_known and _above(cand.mean_cost_usd, live.mean_cost_usd, rules.max_cost_increase):
        return (f"a run costs ${cand.mean_cost_usd:.4f} against live's ${live.mean_cost_usd:.4f} (allowed "
                f"{rules.max_cost_increase:.0%} more)")  # fmt: skip
    if _above(cand.mean_seconds, live.mean_seconds, rules.max_latency_increase):
        return (f"a run takes {cand.mean_seconds:.1f} s against live's {live.mean_seconds:.1f} s (allowed "
                f"{rules.max_latency_increase:.0%} more)")  # fmt: skip
    return None


def _above(cand: float | None, live: float | None, allowed: float | None) -> bool:
    """Whether the candidate's mean is more than `allowed` (a share of live's) above live's."""
    return allowed is not None and cand is not None and live is not None and cand > live * (1 + allowed) + 1e-9


# -------------------------------------------------------------------------------------------- the record ----
async def out(s: AsyncSession, ro: DeploymentRollout, with_comparison: bool = False) -> RolloutOut:
    dep = await s.get(Deployment, ro.deployment_id)
    cand = await s.get(WorkflowVersion, ro.candidate_version_id)
    live = await s.get(WorkflowVersion, ro.live_version_id)
    comparison = await compare(s, ro) if with_comparison and ro.status != "pending" else None
    return RolloutOut(
        id=ro.id, deployment_id=ro.deployment_id, environment=dep.environment if dep else "",
        candidate_version_id=ro.candidate_version_id, candidate_semver=cand.semver if cand else "",
        live_version_id=ro.live_version_id, live_semver=live.semver if live else None,
        mode=ro.mode, status=ro.status, percent=ro.percent, steps=list(ro.steps or []),  # type: ignore[arg-type]
        step=ro.step, rules=RolloutRules.model_validate(ro.rules or {}), reason=ro.reason,
        release_request_id=ro.request_id, message=ro.message, started_by=ro.started_by, started_at=ro.started_at,
        step_started_at=ro.step_started_at, ended_by=ro.ended_by, ended_at=ro.ended_at, created_at=ro.created_at,
        comparison=comparison,
    )  # fmt: skip


def _ids(ro: DeploymentRollout, dep: Deployment, **extra: Any) -> dict[str, Any]:
    return {
        "rollout_id": ro.id, "deployment_id": dep.id, "environment": dep.environment, "mode": ro.mode,
        "candidate_version_id": ro.candidate_version_id, "live_version_id": ro.live_version_id,
        "percent": ro.percent, "status": ro.status, **extra,
    }  # fmt: skip


async def _audit(s: AsyncSession, dep: Deployment, action: str, detail: dict[str, Any]) -> None:
    """An audit entry for what the controller did on its own (no request records it)."""
    org_id = await ScopeRepo(s).org_of("deployment", dep.id)
    if org_id is None:
        return
    row = AuditLog(org_id=org_id, actor_id=None, action=action, target=f"dep_id={dep.id}",
                   detail={"caller": "rollout controller", **detail})  # fmt: skip
    await AuditRepo(s).add(row, commit=False)


async def latest(s: AsyncSession, dep_id: str) -> DeploymentRollout | None:
    """The deployment's newest rollout, whatever its status; a pending one whose request was decided otherwise is
    cancelled first."""
    ro = await s.scalar(
        select(DeploymentRollout)
        .where(DeploymentRollout.deployment_id == dep_id)
        .order_by(DeploymentRollout.created_at.desc(), DeploymentRollout.id.desc())
        .limit(1)
    )
    if ro is not None:
        await _settle(s, ro)
    return ro


async def _settle(s: AsyncSession, ro: DeploymentRollout) -> None:
    """Bring a rollout up to date before it is shown or acted on: a pending one whose request was decided otherwise
    is cancelled, an active one whose deployment changed under it ends (the controller would, at its next look)."""
    if ro.status == "pending":
        await _settle_pending(s, ro)
    elif ro.status == "active" and await superseded(s, ro, await s.get(Deployment, ro.deployment_id)):
        await s.commit()


async def _settle_pending(s: AsyncSession, ro: DeploymentRollout) -> None:
    """A pending rollout whose release request was turned down, withdrawn or expired is cancelled."""
    from agentcanvas.services.releases import ReleaseService

    await ReleaseService(s).expire()
    req = await s.get(ReleaseRequest, ro.request_id) if ro.request_id else None
    if req is not None and req.status in ("pending", "approved"):
        return
    ro.status, ro.ended_at = "cancelled", datetime.now(UTC)
    ro.reason = f"its release request was {req.status}" if req is not None else "its release request is gone"
    await s.commit()
    ROLLOUTS_ENDED.labels(outcome="cancelled").inc()


async def rolling(s: AsyncSession, dep_id: str) -> DeploymentRollout | None:
    """The deployment's pending or active rollout (a pending one decided otherwise is cancelled first)."""
    ro = await s.scalar(
        select(DeploymentRollout).where(
            DeploymentRollout.deployment_id == dep_id, DeploymentRollout.status.in_(ROLLING)
        )
    )
    if ro is not None:
        await _settle(s, ro)
        if ro.status not in ROLLING:
            return None
    return ro


async def create(
    s: AsyncSession, dep: Deployment, candidate: WorkflowVersion, body: RolloutIn, by: str,
    request_id: str | None = None,
) -> DeploymentRollout:  # fmt: skip
    """Start the rollout now, or keep it pending behind `request_id` (the environment's approvers)."""
    if not dep.active:
        raise Conflict("this deployment is unpublished: publish it first")
    if candidate.id == dep.version_id:
        raise Conflict(f"{dep.environment} serves v{candidate.semver} already: roll out another version")
    if await rolling(s, dep.id) is not None:
        raise Conflict(f"{dep.environment} has a rollout already: advance or abort it first")
    steps, percent = body.plan()
    now = datetime.now(UTC)
    pending = request_id is not None
    ro = DeploymentRollout(
        id=new_id("rol"), deployment_id=dep.id, candidate_version_id=candidate.id, live_version_id=dep.version_id,
        mode=body.mode, percent=percent, steps=steps, step=0, rules=body.rules.model_dump(),
        status="pending" if pending else "active", request_id=request_id, message=body.message, started_by=by,
        started_at=None if pending else now, step_started_at=None if pending else now, created_at=now,
    )  # fmt: skip
    s.add(ro)
    try:
        await s.flush()
    except IntegrityError:  # the partial unique index: another rollout began at this moment
        await s.rollback()
        raise Conflict(f"{dep.environment} has a rollout already: advance or abort it first") from None
    if not pending:
        await outbound.emit_for_workflow(s, dep.workflow_id, "rollout.started", _ids(ro, dep))
    await s.commit()
    await s.refresh(ro)
    log.info("rollout.created", rollout_id=ro.id, deployment_id=dep.id, mode=ro.mode, status=ro.status)
    return ro


async def approved(s: AsyncSession, req: ReleaseRequest) -> DeploymentRollout:
    """The last approval of a rollout's release request: the rollout starts (does not commit)."""
    ro = await s.scalar(
        select(DeploymentRollout).where(DeploymentRollout.request_id == req.id, DeploymentRollout.status == "pending")
    )
    if ro is None:
        raise Conflict("the rollout this request was for is no longer waiting")
    dep = await s.get(Deployment, ro.deployment_id)
    if dep is None or not dep.active or dep.version_id != ro.live_version_id:
        raise Conflict("the deployment changed since this rollout was asked for: ask again")
    now = datetime.now(UTC)
    ro.status, ro.started_at, ro.step_started_at = "active", now, now
    req.deployment_id = dep.id
    await outbound.emit_for_workflow(s, dep.workflow_id, "rollout.started", _ids(ro, dep))
    return ro


async def _end(
    s: AsyncSession, ro: DeploymentRollout, dep: Deployment, status: str, reason: str, by: str | None
) -> None:
    ro.status, ro.reason, ro.ended_by, ro.ended_at = status, reason[:500], by, datetime.now(UTC)
    ro.lease_until = None
    event = {"completed": "rollout.completed", "rolled_back": "rollout.rolled_back"}.get(status, "rollout.aborted")
    await outbound.emit_for_workflow(s, dep.workflow_id, event, _ids(ro, dep, reason=reason))
    ROLLOUTS_ENDED.labels(outcome=status).inc()


async def abort(s: AsyncSession, dep: Deployment, by: str, reason: str) -> DeploymentRollout:
    """A person stops the rollout: no more traffic goes to the candidate (the live version never stopped serving)."""
    ro = await rolling(s, dep.id)
    if ro is None:
        raise NotFound(f"{dep.environment} has no rollout in progress")
    if ro.status == "pending" and ro.request_id:  # its request goes with it
        req = await s.get(ReleaseRequest, ro.request_id)
        if req is not None and req.status == "pending":
            req.status, req.decided_by, req.decided_at = "withdrawn", by, datetime.now(UTC)
    await _end(s, ro, dep, "aborted", reason or "stopped by a person", by)
    await s.commit()
    await s.refresh(ro)
    return ro


async def roll_back(s: AsyncSession, ro: DeploymentRollout, dep: Deployment, breach: str) -> None:
    """A rule broke: stop the candidate's traffic, audit it, tell the webhooks, draft an AI incident (high-risk)."""
    await _end(s, ro, dep, "rolled_back", f"rolled back: {breach}", None)
    cand = await s.get(WorkflowVersion, ro.candidate_version_id)
    name = f"v{cand.semver}" if cand else "the candidate"
    await _audit(s, dep, "rollout_rolled_back", {"rollout_id": ro.id, "candidate_version_id": ro.candidate_version_id,
                                                 "mode": ro.mode, "percent": ro.percent, "breach": breach})  # fmt: skip
    await incidents.draft(
        s, dep, "rollback", f"rollout:{ro.id}", f"{dep.environment}: the rollout of {name} was rolled back",
        f"The {ro.mode} rollout of {name} on {dep.environment} broke a rule and was rolled back: {breach}. New "
        "conversations get the live version again. Say what went wrong, or dismiss this draft if nothing did.",
    )  # fmt: skip
    log.warning("rollout.rolled_back", rollout_id=ro.id, deployment_id=dep.id, breach=breach)


async def next_step(s: AsyncSession, ro: DeploymentRollout, dep: Deployment, by: str | None) -> None:
    """Move a canary to its next step (not past the last; does not commit)."""
    steps = list(ro.steps or [])
    if ro.step + 1 >= len(steps):
        raise Conflict("this is the rollout's last step: advancing now completes it")
    ro.step += 1
    ro.percent = int(steps[ro.step])
    ro.step_started_at = datetime.now(UTC)
    await outbound.emit_for_workflow(s, dep.workflow_id, "rollout.advanced", _ids(ro, dep, by=by))


async def completed(s: AsyncSession, ro: DeploymentRollout, dep: Deployment, by: str) -> None:
    """The candidate was released to the deployment (does not commit)."""
    cand = await s.get(WorkflowVersion, ro.candidate_version_id)
    await _end(s, ro, dep, "completed", f"v{cand.semver if cand else '?'} released to everyone", by)


async def superseded(s: AsyncSession, ro: DeploymentRollout, dep: Deployment | None) -> bool:
    """End a rollout whose deployment changed under it (published, promoted, rolled back or unpublished)."""
    if dep is not None and dep.active and dep.version_id == ro.live_version_id:
        return False
    if dep is None:
        ro.status, ro.reason, ro.ended_at = "aborted", "its deployment is gone", datetime.now(UTC)
        ROLLOUTS_ENDED.labels(outcome="aborted").inc()
        return True
    why = "the deployment was unpublished" if not dep.active else "the deployment serves another version now"
    await _end(s, ro, dep, "aborted", why, None)
    return True


# ------------------------------------------------------------------------------------------ the controller ----
class RolloutJob:
    """Mirrors live runs onto a shadow rollout's candidate (a runner finish hook) and checks the active rollouts."""

    def __init__(self, db: Any, runner: Any, interval_s: float = INTERVAL_S):
        self.db, self.runner, self.interval_s = db, runner, interval_s
        self.me = f"{socket.gethostname()}:{os.getpid()}"
        self.tasks: set[asyncio.Task] = set()  # shadow runs being started
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        observability.job_started("rollout")
        self._task = asyncio.create_task(self._loop(), name="rollout")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self.drain()

    async def drain(self, timeout: float = 10.0) -> None:
        if self.tasks:
            await asyncio.wait(list(self.tasks), timeout=timeout)

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("rollout"):
                    await self.tick()
            except Exception:
                log.exception("rollout.tick_failed")
            await asyncio.sleep(self.interval_s)

    # -------------------------------------------------------------------------------------------- shadows ----
    async def on_run_finished(self, h: Any, status: str, _error: str | None, _interrupts: Any) -> None:
        """Runner finish hook: a live run that began a conversation is run again on a shadow rollout's candidate (in
        the background: its caller never waits for it)."""
        if h.deployment_id is None or h.origin in (SHADOW, "test", "eval") or h.drained or h.superseded:
            return
        if not h.fresh or h.input is None or status not in ("success", "error", "interrupted"):
            return
        async with self.db.sessionmaker() as s:
            ro = await active(s, h.deployment_id)
            if ro is None or ro.mode != "shadow" or h.version_id != ro.live_version_id:
                return
            if not sampled(h.run_id, ro.id, ro.percent / 100):
                return
            end_user = await s.scalar(select(Thread.end_user).where(Thread.id == h.thread_id))
            wf = await _workflow(s, ro.candidate_version_id)
        if wf is None or len(self.tasks) >= SHADOWS_AT_ONCE:
            SHADOW_RUNS.labels(outcome="skipped").inc()
            return
        task = asyncio.create_task(self._shadow(ro.id, ro.candidate_version_id, wf, h, end_user),
                                   name=f"shadow:{h.run_id}")  # fmt: skip
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _shadow(self, rollout_id: str, version_id: str, wf: Workflow, h: Any, end_user: str | None) -> None:
        try:
            await self.runner.start(
                wf, input=dict(h.input), context=None, context_from=h.thread_id, dry_run=True, origin=SHADOW,
                deployment_id=h.deployment_id, version_id=version_id, priority="low", end_user=end_user,
                labels={**dict(h.labels or {}), "rollout": rollout_id, "shadow_of": h.run_id},
            )  # fmt: skip
            SHADOW_RUNS.labels(outcome="started").inc()
        except Exception as exc:  # noqa: BLE001 - a shadow that cannot start costs the live run nothing
            SHADOW_RUNS.labels(outcome="refused").inc()
            log.info("rollout.shadow_refused", rollout_id=rollout_id, run_id=h.run_id, error=str(exc)[:300])

    async def after_run(self, h: Any, status: str, _error: str | None, _interrupts: Any) -> None:
        """Runner after hook: a shadow run never waits for a person (its pauses are withdrawn, nobody is asked)."""
        if h.origin != SHADOW or status != "interrupted":
            return
        async with self.db.sessionmaker() as s:
            await s.execute(
                update(InterruptTask)
                .where(InterruptTask.thread_id == h.thread_id, InterruptTask.status == "pending")
                .values(status="withdrawn", decided_at=datetime.now(UTC), noticed="quiet")
            )
            await s.commit()

    # ---------------------------------------------------------------------------------------------- checks ----
    async def tick(self, now: datetime | None = None) -> list[str]:
        """Check every active rollout this server can claim; returns what it did ("<id>:<status or step>")."""
        now = now or datetime.now(UTC)
        async with self.db.sessionmaker() as s:
            ids = list(
                (await s.scalars(select(DeploymentRollout.id).where(DeploymentRollout.status == "active"))).all()
            )
        done = []
        for rid in ids:
            if not await self._claim(rid, now):
                continue
            try:
                if (what := await self.check(rid, now)) is not None:
                    done.append(f"{rid}:{what}")
            except Exception:  # one rollout must not stop the others
                log.exception("rollout.check_failed", rollout_id=rid)
        return done

    async def _claim(self, rid: str, now: datetime) -> bool:
        free = or_(DeploymentRollout.lease_until.is_(None), DeploymentRollout.lease_until <= now)
        async with self.db.sessionmaker() as s:
            res = await s.execute(
                update(DeploymentRollout)
                .where(DeploymentRollout.id == rid, DeploymentRollout.status == "active", free)
                .values(lease_until=now + timedelta(seconds=LEASE_S))
            )
            await s.commit()
        return res.rowcount == 1  # type: ignore[attr-defined]

    async def check(self, rid: str, now: datetime | None = None) -> str | None:
        """Compare one claimed rollout's candidate with live; roll it back, move it on, or leave it."""
        now = now or datetime.now(UTC)
        async with self.db.sessionmaker() as s:
            ro = await s.get(DeploymentRollout, rid, with_for_update=True)
            if ro is None or ro.status != "active":
                return None
            dep = await s.get(Deployment, ro.deployment_id)
            if await superseded(s, ro, dep):
                await s.commit()
                return ro.status
            assert dep is not None
            found = await compare(s, ro, now)
            ro.stats, ro.checked_at, ro.lease_until = found.model_dump(mode="json"), now, None
            what: str | None = None
            if found.breach is not None:
                await roll_back(s, ro, dep, found.breach)
                what = "rolled_back"
            elif self._due(ro, found, now):
                await next_step(s, ro, dep, None)
                what = f"step {ro.step}"
            await s.commit()
            return what

    @staticmethod
    def _due(ro: DeploymentRollout, found: Comparison, now: datetime) -> bool:
        rules = RolloutRules.model_validate(ro.rules or {})
        if ro.mode != "canary" or rules.advance_after_minutes is None or not found.judged:
            return False
        if found.waiting_for is not None:
            return False  # nothing broke a rule only because there are no scores yet: a person may still move it on
        if ro.step + 1 >= len(ro.steps or []):
            return False  # the last step: a person completes it
        began = ro.step_started_at or ro.started_at or ro.created_at
        return now - began >= timedelta(minutes=rules.advance_after_minutes)
