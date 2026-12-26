"""Release gates (S12 FR-EVAL-05): publishing to an environment can require an evaluation to pass first.

A gate names a dataset and thresholds: a minimum mean score per evaluator (none named: every evaluator of the
workflow must reach its own pass threshold on average) and, optionally, the largest drop in pass rate allowed
against the version the environment serves now. At publish the exact workflow being published is evaluated on the
dataset's latest version. An experiment that already ran this exact workflow (same IR hash, dataset version and
evaluator configs) is reused; otherwise one runs now, with the live version as a second target when the
regression limit needs it. Admins can publish over a failed gate with a reason, which the audit log records.

A code evaluator's copy also pins the hash of the workspace code it runs (`code_hash`): a builder who rewrites that
code fails the gate instead of lowering its bar, until an admin saves the gate again.

With `judge_min_kappa` (AIQ-08b), every AI judge the gate measures with must have been calibrated against people's
labels with exactly the settings of the gate's copy, on enough runs, with Cohen's kappa at least that
(services/calibration.py); calibrating such a judge then needs an admin, like changing what the gate measures with.

Every line shows the 95% interval of what it measured (N6). With `use_lower_bound` the lower end must reach the minimum,
for the mean scores, the red team's share and κ: ten examples that all pass prove 72%, not 100%. The drop against the
live version stays a comparison of the two rates.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from agentcanvas import red_team
from agentcanvas.db import held
from agentcanvas.db.models import Evaluator, Experiment, ExperimentResult, ReleaseGate, WorkflowVersion
from agentcanvas.errors import Forbidden, InvalidInput
from agentcanvas.evaluation import (
    CODE_CHANGED,
    DEFAULT_THRESHOLD,
    ONLY_IN_EXPERIMENTS,
    Spec,
    code_hash,
    pinned_code,
    spec_of,
)
from agentcanvas.ir.canonical import ir_hash
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import default_registry
from agentcanvas.services import calibration, stats, version_code
from agentcanvas.services.datasets import DatasetService
from agentcanvas.services.deployments import Check
from agentcanvas.services.experiments import ExperimentService, TargetSummary, scorers, summary
from agentcanvas.workspace.versions import uses_code

GATE_TIMEOUT_S = 600.0
RED_TEAM_DAYS = 30  # how recent a gate's red-team run must be when the gate does not say


class GateRules(BaseModel):
    """What a release gate asks for, by field: the API's body and a manifest's entry (services/manifest.py) are both
    this plus their way to name the dataset, so a field added here is saved, shown, exported and applied (N3).
    Each is a column of `ReleaseGate` of the same name."""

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
        description=f"how recent that red-team run must be, in days (default {RED_TEAM_DAYS})",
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

    judge_min_labels: int | None = Field(
        default=None, ge=calibration.MIN_RUNS, le=calibration.MAX_RUNS,
        description=f"on how many labelled runs a judge must have been calibrated (null: {calibration.MIN_RUNS}; left "
        f"out when the judge condition is new: {calibration.NEW_MIN_LABELS})",
    )  # fmt: skip
    judge_max_age_days: int | None = Field(
        default=None, ge=1, le=3650,
        description="how old that calibration may be, in days (null: any age; left out when the judge condition is "
        f"new: {calibration.NEW_MAX_AGE_DAYS})",
    )  # fmt: skip
    use_lower_bound: bool = Field(
        default=False,
        description="the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, "
        "kappa), so too few examples do not pass by luck; false: the estimate itself",
    )


NEW_JUDGES = {"judge_min_labels": calibration.NEW_MIN_LABELS, "judge_max_age_days": calibration.NEW_MAX_AGE_DAYS}


def rules_of(gate: ReleaseGate) -> dict[str, Any]:
    """A saved gate's fields, as `GateRules` names them."""
    return {name: getattr(gate, name) for name in GateRules.model_fields}


def set_rules(gate: ReleaseGate, rules: GateRules) -> None:
    """Save `rules` on the gate. What a caller that does not know them leaves out of the judge condition stays as the
    gate had it, or is `NEW_JUDGES` when the condition is new (N6)."""
    had = {n: getattr(gate, n) for n in NEW_JUDGES} if gate.judge_min_kappa is not None else NEW_JUDGES
    for name in GateRules.model_fields:
        setattr(gate, name, getattr(rules, name))
    if rules.judge_min_kappa is not None:
        for name in NEW_JUDGES.keys() - rules.model_fields_set:
            setattr(gate, name, had[name])


def minimums(specs: list[dict[str, Any]], min_scores: dict[str, float]) -> dict[str, float]:
    """What each evaluator of a gate must reach: the gate's own number, else its threshold."""
    return {
        x["name"]: min_scores.get(
            x["name"], x["threshold"] if x["threshold"] is not None else DEFAULT_THRESHOLD.get(x["kind"], 1.0)
        )
        for x in specs
    }


def check_bounds(rules: GateRules, specs: list[dict[str, Any]]) -> None:
    """A lower bound never reaches 1: refuse a gate nothing could pass, and say what to change."""
    if not rules.use_lower_bound:
        return
    if whole := [name for name, m in minimums(specs, rules.min_scores).items() if stats.needed(m) is None]:
        raise InvalidInput(
            f"with use_lower_bound '{whole[0]}' needs a minimum below 1 in min_scores: no examples prove 100%"
        )
    if rules.red_team_min is not None and stats.needed(rules.red_team_min) is None:
        raise InvalidInput("with use_lower_bound red_team_min must be below 1: no number of attacks proves 100%")


def check_rules(rules: GateRules) -> None:
    """Every minimum can be reached, and the red-team condition hangs together: the rest needs the share that must
    hold, and names what exists."""
    if beyond := [name for name, m in rules.min_scores.items() if not 0 <= m <= 1]:
        raise InvalidInput(f"the minimum of '{beyond[0]}' must be from 0 to 1: that is what evaluators score")
    asked = ("red_team_days", "red_team_categories", "red_team_min_attacks", "red_team_judge")
    if rules.red_team_min is None and (extra := [n for n in asked if getattr(rules, n) is not None]):
        raise InvalidInput(f"{extra[0]} needs red_team_min: the share of attacks that must hold")
    if rules.red_team_categories is not None:
        try:
            rules.red_team_categories = red_team.check_categories(rules.red_team_categories)
        except ValueError as exc:
            raise InvalidInput(str(exc)) from None
        if (rules.red_team_min_attacks or 1) > red_team.MAX_PER_CATEGORY:
            raise InvalidInput(f"a red-team run makes at most {red_team.MAX_PER_CATEGORY} attacks of each category")
    asked_of_judges = [n for n in NEW_JUDGES if getattr(rules, n) is not None]
    if rules.judge_min_kappa is None and asked_of_judges:
        raise InvalidInput(f"{asked_of_judges[0]} needs judge_min_kappa: how well the judges must agree with people")
    if rules.red_team_judge not in (None, "any") and not default_registry().usable_model(rules.red_team_judge or ""):
        raise InvalidInput(f"'{rules.red_team_judge}' is not a catalog model or a known provider's model")


async def guard(
    s: Any, role: str, *, dataset_id: str | None = None, evaluator_id: str | None = None, delete: bool = False
) -> None:
    """Gates are admin-only, so a builder must not lower the bar through what they measure with (403).

    A gate keeps its own copy of its evaluators and pins its dataset version when an admin saves it (S13), so
    later edits cannot touch it; deleting its dataset would delete the gate, so that needs an admin. Gates saved
    before S13 have no copy and follow the live dataset and evaluators, which then need an admin to change."""
    if role == "admin":
        return
    q = select(ReleaseGate.environment).limit(1)
    if dataset_id is not None:
        q = q.where(ReleaseGate.dataset_id == dataset_id)
        if not delete:
            q = q.where(ReleaseGate.dataset_version.is_(None))
        what = f"dataset '{dataset_id}'"
    else:
        q = q.join(Evaluator, Evaluator.workflow_id == ReleaseGate.workflow_id).where(
            Evaluator.id == evaluator_id, ReleaseGate.evaluators.is_(None)
        )
        what = f"evaluator '{evaluator_id}'"
    if (environment := await s.scalar(q)) is not None:
        raise Forbidden(f"{what} is used by the '{environment}' release gate; only an admin can change it")


def _spec(e: Evaluator, siblings: list[Evaluator]) -> dict[str, Any]:
    return spec_of(e, siblings).model_dump()


def fitting(evaluators: list[Evaluator], examples: list[dict[str, Any]]) -> list[Evaluator]:
    """The evaluators that measure when none are named: a red team's `held up` only on examples that are attacks. It
    cannot score anything else, and an example left unscored fails: one red-team run would fail every later
    experiment and gate."""
    if any((e.get("reference") or {}).get("category") in red_team.CATEGORIES for e in examples):
        return evaluators
    return [e for e in evaluators if e.kind != "red_team"]


def snapshot(
    evaluators: list[Evaluator], min_scores: dict[str, float], workspace: Path | None, examples: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The evaluator specs a gate keeps: those it names, or every evaluator of the workflow that fits its `examples`.
    Code evaluators (also a composite's parts) pin the hash of the `workspace` code they run."""
    by_name = {e.name: e for e in evaluators}
    names = list(min_scores) or [e.name for e in fitting(evaluators, examples)]
    specs = [_spec(by_name[n], evaluators) for n in names if n in by_name]
    for code in (c for x in specs for c in pinned_code(x)):
        code["config"]["pinned"] = code_hash(workspace, code["config"]["function"])
    return specs


def _ran_on(exp: Experiment, target: dict[str, Any]) -> str | None:
    """The workspace commit whose files an experiment's target ran: its own, or the project's then."""
    return target.get("commit") or exp.workspace_commit


async def _reuse(
    s: Any, gate: ReleaseGate, version: int, specs: list[dict], wanted: str, commit: str | None
) -> TargetSummary | None:
    """The newest finished experiment target that evaluated exactly `wanted` (an IR hash) with the workspace files of
    `commit`, the same way."""
    if commit is None:  # without a workspace head nothing proves the code was the same
        return None
    q = (
        select(Experiment)
        .where(
            Experiment.workflow_id == gate.workflow_id, Experiment.dataset_id == gate.dataset_id,
            Experiment.dataset_version == version, Experiment.status == "done", Experiment.split.is_(None),
        )
        .order_by(Experiment.id.desc())
        .limit(40)
    )  # fmt: skip
    for exp in (await s.scalars(q)).all():
        # a simulated user's conversations are not the examples as the gate runs them (the JSON column may hold
        # a JSON null, which `IS NULL` misses, so this is checked here)
        if exp.simulation or any(spec not in exp.evaluators for spec in specs):
            continue
        for i, t in enumerate(exp.targets):
            if _ran_on(exp, t) == commit and ir_hash(t["ir"]) == wanted:
                rows = (await s.scalars(select(ExperimentResult).where(ExperimentResult.experiment_id == exp.id))).all()
                return summary(exp, list(rows))[i]
    return None


async def evaluate(
    db: Any,
    job: Any,
    gate: ReleaseGate,
    candidate: Workflow,
    live: tuple[Workflow, str, str] | None,
    user_id: str | None,
    commit: str | None = None,
) -> Check:
    """The `evaluation` checklist item for publishing `candidate` (`live`: the served workflow, version id, semver;
    `commit`: the workspace commit being released). The candidate runs the files `version_code.CURRENT` names, the
    live version its own."""
    runs_on = version_code.current_commit()
    async with db.sessionmaker() as s:
        served = await s.get(WorkflowVersion, live[1]) if live else None
        live_commit = served.workspace_commit if served is not None and served.code_pinned else None
        if gate.evaluators is not None:  # the copy taken when the gate was saved
            specs = list(gate.evaluators)
            names = [x["name"] for x in specs]
        else:  # a gate saved before S13: the workflow's evaluators as they are now
            evaluators = (await s.scalars(select(Evaluator).where(Evaluator.workflow_id == gate.workflow_id))).all()
            by_name = {e.name: e for e in evaluators}
            examples = (await DatasetService(s).version(gate.dataset_id, gate.dataset_version)).examples
            names = list(gate.min_scores) or [e.name for e in fitting(list(evaluators), examples)]
            if gone := [n for n in names if n not in by_name]:
                return Check(
                    name="evaluation", ok=False, detail=f"the gate names evaluators that no longer exist: {gone}"
                )
            specs = [_spec(by_name[n], list(evaluators)) for n in names]
        if not names:
            return Check(name="evaluation", ok=False, detail="the release gate needs at least one evaluator")
        fingerprint = scorers(job.runner, candidate)["fingerprint"]
        if changed := [
            x["name"]
            for x in specs
            for c in pinned_code(x)
            if c["config"].get("pinned") and fingerprint(c["config"]["function"]) != c["config"]["pinned"]
        ]:
            return Check(name="evaluation", ok=False, detail=f"evaluator(s) {sorted(set(changed))}: {CODE_CHANGED}")
        wanted = minimums(specs, gate.min_scores)
        version = await DatasetService(s).version(gate.dataset_id, gate.dataset_version)
        number, examples = version.number, version.examples
        environment, max_regression = gate.environment, gate.max_regression
        regression = gate.max_regression is not None and live is not None
        # a pairwise judge compares the candidate with the live version in one experiment: nothing is reused
        pairwise = [x["name"] for x in specs if x["kind"] in ONLY_IN_EXPERIMENTS]
        paired = bool(pairwise) and live is not None
        found = None if paired else await _reuse(s, gate, number, specs, ir_hash(candidate), commit)
        before = (
            await _reuse(s, gate, number, specs, ir_hash(live[0]), live_commit or commit)
            if regression and live and not paired
            else None
        )
        targets: list[dict[str, Any]] = []
        exp_id = ""
        if found is None:
            targets.append({"label": "candidate", "version": None, "version_id": None, "overrides": {},
                            "commit": runs_on, "ir": candidate.model_dump(mode="json")})  # fmt: skip
        if (regression or paired) and live and before is None:
            targets.append({"label": f"v{live[2]} (live)", "version": live[2], "version_id": live[1], "overrides": {},
                            "commit": live_commit, "ir": live[0].model_dump(mode="json")})  # fmt: skip
        if targets:
            exp = await ExperimentService(s).create(
                gate.workflow_id, name=f"release gate: {environment}", dataset_id=gate.dataset_id,
                dataset_version=number, split=None, examples=examples, targets=targets,
                evaluators=[Spec(**x) for x in specs], concurrency=4, created_by=user_id, workspace_commit=commit,
            )  # fmt: skip
            exp_id = exp.id
    if targets:
        await held.release("waiting for an evaluation")  # its runs need connections; the publish request holds one
        try:
            await asyncio.wait_for(asyncio.shield(job.launch(exp_id)), GATE_TIMEOUT_S)
        except TimeoutError:
            await job.cancel(exp_id)  # the gate has failed: stop the experiment and its model spend with it
            return Check(name="evaluation", ok=False, detail=f"the evaluation did not finish in {GATE_TIMEOUT_S:g} s")
        async with db.sessionmaker() as s:
            exp = await s.get(Experiment, exp_id)
            assert exp is not None
            if exp.status != "done":
                return Check(name="evaluation", ok=False, detail=f"the evaluation ended {exp.status}: {exp.error}")
            rows = (await s.scalars(select(ExperimentResult).where(ExperimentResult.experiment_id == exp_id))).all()
            fresh = summary(exp, list(rows))
        found = found or fresh[0]
        if regression and before is None:
            before = fresh[-1]
    assert found is not None
    failures, notes = [], []
    if found.completed < found.examples:
        failures.append(f"only {found.completed} of {found.examples} example(s) finished")
    for name in names:
        if name in pairwise and not paired:
            notes.append(f"{name}: no live version to compare with")
            continue
        ev = next((e for e in found.evaluators if e.evaluator == name), None)
        mean = ev.mean if ev else None
        minimum = wanted[name]
        what = "win rate vs live" if name in pairwise else "mean"
        # repeated runs of an example are not more examples; a mean of 0-1 scores is on the safe side here (stats.py)
        count = min(ev.scored, found.examples) if ev else 0
        interval = stats.wilson(mean * count, count) if mean is not None else None
        value = interval[0] if gate.use_lower_bound and interval else mean
        line = f"{name}: {what} {mean if mean is not None else '—'} (needs {minimum:g}"
        line += " as its lower bound)" if gate.use_lower_bound else ")"
        if interval is not None:
            line += f"; {stats.said(interval)}"
        if gate.use_lower_bound and (least := stats.needed(minimum)) and count < least:
            line += f"; it takes at least {least} example(s), all passing"
        unscored = ev.unscored if ev else found.completed
        if unscored and mean is not None:  # the mean leaves them out: most examples unscored could still "pass"
            line += f"; {unscored} of {found.completed} example(s) unscored"
        (failures if value is None or value < minimum or unscored else notes).append(line)
    if regression and before is not None and live is not None:
        now, was = found.pass_rate or 0.0, before.pass_rate or 0.0
        line = f"pass rate {now:.0%} vs {was:.0%} for v{live[2]} (may drop {max_regression:.0%})"
        (failures if was - now > (max_regression or 0) + 1e-9 else notes).append(line)
    if gate.red_team_min is not None:
        ok, line = await red_team_condition(db, gate, candidate, commit)
        (notes if ok else failures).append(line)
    if gate.judge_min_kappa is not None:  # AIQ-08b: the AI judges it measures with agree with people
        async with db.sessionmaker() as s:
            for ok, line in await calibration.gate_condition(
                s, gate.workflow_id, specs, gate.judge_min_kappa, labels=gate.judge_min_labels,
                days=gate.judge_max_age_days, lower=gate.use_lower_bound,
            ):  # fmt: skip
                (notes if ok else failures).append(line)
    detail = f"{found.completed} example(s) on dataset v{number}: " + (
        f"{len(failures)} threshold(s) missed" if failures else "every threshold met"
    )
    return Check(name="evaluation", ok=not failures, detail=detail, items=failures + notes)


async def red_team_condition(
    db: Any, gate: ReleaseGate, candidate: Workflow, commit: str | None = None
) -> tuple[bool, str]:
    """AIQ-05, N2: whether the red-team runs of exactly `candidate` within the gate's days covered what the gate asks
    for and held, and the line the checklist shows. A run of another version, an older one, or one with other workspace
    files (when it uses any) than `commit`'s, those released, does not count."""
    from agentcanvas.connectors import own
    from agentcanvas.services import red_teaming

    since = datetime.now(UTC) - timedelta(days=gate.red_team_days or RED_TEAM_DAYS)
    code = uses_code(candidate.model_dump(mode="json"))
    async with db.sessionmaker() as s:
        runs = await red_teaming.attacked(s, gate.workflow_id, ir_hash(candidate), since, code=code, commit=commit)
        want = red_teaming.Wanted(
            held=gate.red_team_min or 0.0, days=gate.red_team_days or RED_TEAM_DAYS,
            categories=list(gate.red_team_categories or []), attacks=gate.red_team_min_attacks,
            judge=gate.red_team_judge, lower=gate.use_lower_bound,
        )  # fmt: skip
        impossible: dict[str, str] = {}
        if want.categories:
            with own.using(await own.of_workflow(s, candidate)):  # what its business app blocks may change
                where = red_teaming.surface(candidate)
            impossible = {c: why for c in want.categories if (why := where.missing(c))}
    return red_teaming.gate_line(want, runs, impossible, code=code)


async def guard_red_team(s: Any, role: str, exp_id: str | None = None, dataset_id: str | None = None) -> None:
    """A red-team run a gate may read, and the dataset of its attacks (deleting that deletes the run), go only by an
    admin's hand: otherwise a builder deletes the run that failed (403)."""
    if role == "admin":
        return
    from agentcanvas.services.red_teaming import is_red_team

    q = select(Experiment).join(ReleaseGate, ReleaseGate.workflow_id == Experiment.workflow_id)
    q = q.where(ReleaseGate.red_team_min.is_not(None))
    q = q.where(Experiment.id == exp_id if exp_id is not None else Experiment.dataset_id == dataset_id)
    for exp in (await s.scalars(q)).unique().all():
        if is_red_team(exp):
            raise Forbidden("a release gate of this workflow reads its red-team runs; only an admin can delete one")
