"""Judge calibration (AIQ-08b): how often an evaluator agrees with people on the same runs.

An evaluator (usually an AI judge) is calibrated against human labels of the workflow's runs: the reviews of one rubric
criterion of an annotation queue, or the thumbs up and down end users sent. Each labelled run is scored now by the
evaluator as it is saved (the observation online scoring uses: the run's input, answer and tool calls, read through
the ORM so sealed run content is decrypted), and its pass or fail is compared with the people's:

- **people's verdict**: a reviewer passes a run when their points, normalised to 0-1, reach the criterion's *pass at*;
  the run's verdict is the reviewers' majority (a tie is left out, counted as *split*); a thumbs-up passes;
- **agreement**: the share of runs where both say the same;
- **Cohen's κ**: agreement beyond what chance would give with the same pass rates, (p_o - p_e) / (1 - p_e). 1 is
  perfect, 0 is chance. None when both always gave the one verdict (p_e = 1): such labels cannot tell a judge from
  a coin;
- **confusion**: both pass, only the judge passes, only people pass, both fail;
- **mean error**: the mean absolute difference of the judge's score and the people's mean normalised score.

The result is stored on the evaluator with a fingerprint of what scored (kind, settings with the judge's model,
pass threshold): when any of that changes the calibration is **stale** and no longer counts. A release gate can require
every AI judge it measures with to be calibrated, fresh, on at least `MIN_RUNS` runs, with κ at least its minimum.
Runs of a rollout's shadow (AIQ-03) are left out: nobody saw their answers.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import undefer

from agentcanvas.db.models import Annotation, AnnotationItem, AnnotationQueue, Evaluator, Run, RunScore, Thread
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.evaluation import DEFAULT_THRESHOLD, ONLY_IN_EXPERIMENTS, Observation, Score, spec_of
from agentcanvas.services.annotation import normalised

MIN_RUNS = 20  # a calibration on fewer runs says too little to count at a release gate
MAX_RUNS = 200  # runs one calibration scores (each is a judge call)
DEFAULT_RUNS = 50
CONCURRENCY = 4  # judge calls at once
GOOD, FAIR = 0.6, 0.4  # κ bands for the badge: substantial and moderate agreement (Landis and Koch)
CALIBRATED_KINDS = ("llm_judge", "classifier")  # the AI judges a gate can require calibrated (not pairwise: it
# compares two versions, which per-run labels cannot)
DISAGREEMENTS = 10  # runs kept where the judge and people disagreed most, to look at


def fingerprint(spec: dict[str, Any]) -> str:
    """What scored, as a hash: kind, settings (with the judge's model) and the effective pass threshold. Not the
    name: renaming an evaluator keeps its calibration."""
    threshold = spec.get("threshold")
    if threshold is None:
        threshold = DEFAULT_THRESHOLD.get(spec["kind"], 1.0)
    config = {k: v for k, v in (spec.get("config") or {}).items() if k != "pinned"}
    if parts := config.get("parts"):  # a composite's parts as fingerprints, so a part's name does not count
        config["parts"] = [fingerprint(p) for p in parts]
    raw = json.dumps({"kind": spec["kind"], "config": config, "threshold": float(threshold)}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def fingerprint_of(e: Evaluator, siblings: Iterable[Evaluator] = ()) -> str:
    return fingerprint(spec_of(e, list(siblings)).model_dump())


@dataclass(frozen=True)
class Pair:
    """One run, as the judge and as people saw it."""

    run_id: str
    thread_id: str
    judge_passed: bool
    judge_score: float
    people_passed: bool
    people_score: float


def measure(pairs: list[Pair]) -> dict[str, Any]:
    """Agreement, Cohen's κ, the confusion counts and the mean error of the pairs."""
    n = len(pairs)
    both = sum(1 for p in pairs if p.judge_passed and p.people_passed)
    judge_only = sum(1 for p in pairs if p.judge_passed and not p.people_passed)
    people_only = sum(1 for p in pairs if p.people_passed and not p.judge_passed)
    neither = n - both - judge_only - people_only
    confusion = {"both_pass": both, "judge_only": judge_only, "people_only": people_only, "both_fail": neither}
    if not n:
        return {"runs": 0, "agreement": None, "kappa": None, "mean_error": None, "confusion": confusion}
    observed = (both + neither) / n
    judge_pass, people_pass = (both + judge_only) / n, (both + people_only) / n
    chance = judge_pass * people_pass + (1 - judge_pass) * (1 - people_pass)
    kappa = None if chance >= 1 - 1e-12 else (observed - chance) / (1 - chance)
    error = sum(abs(p.judge_score - p.people_score) for p in pairs) / n
    return {
        "runs": n,
        "agreement": round(observed, 4),
        "kappa": None if kappa is None else round(kappa, 4),
        "mean_error": round(error, 4),
        "confusion": confusion,
    }


def level(calibration: dict[str, Any] | None) -> str | None:
    """The badge: good | fair | poor (κ bands), one_sided (κ undefined), too_few (under MIN_RUNS); None: never
    calibrated. Staleness is apart (`stale`)."""
    if not calibration:
        return None
    if (calibration.get("runs") or 0) < MIN_RUNS:
        return "too_few"
    kappa = calibration.get("kappa")
    if kappa is None:
        return "one_sided"
    return "good" if kappa >= GOOD else "fair" if kappa >= FAIR else "poor"


def stale(calibration: dict[str, Any] | None, spec: dict[str, Any]) -> str | None:
    """Why a calibration no longer describes the evaluator `spec`; None: it still does (or there is none)."""
    if not calibration or calibration.get("fingerprint") == fingerprint(spec):
        return None
    if spec["kind"] in (*CALIBRATED_KINDS, *ONLY_IN_EXPERIMENTS) and calibration.get("model") != (
        spec.get("config") or {}
    ).get("model"):
        return "the judge's model changed since it was calibrated"
    return "its settings changed since it was calibrated"


# ------------------------------------------------------------------------------------------------ labels ----
@dataclass(frozen=True)
class Label:
    run_id: str
    thread_id: str
    passed: bool
    score: float


async def annotation_labels(
    s: Any, workflow_id: str, queue_id: str, criterion: str, since: datetime, limit: int
) -> tuple[list[Label], int, str]:
    """People's verdicts on one criterion of a queue, newest runs first: the labels, how many runs the reviewers split
    on (left out) and the queue's name."""
    queue = await s.get(AnnotationQueue, queue_id)
    if queue is None or queue.workflow_id != workflow_id:
        raise NotFound(f"annotation queue '{queue_id}' not found")
    rubric = {c["name"]: c for c in queue.rubric}
    if criterion not in rubric:
        raise InvalidInput(f"'{criterion}' is not a criterion of the queue '{queue.name}'")
    scale, pass_at = int(rubric[criterion]["scale"]), float(rubric[criterion].get("pass_at", 0.5))
    rows = (
        await s.execute(
            select(AnnotationItem.run_id, AnnotationItem.thread_id, Annotation.scores, Annotation.created_at)
            .join(Annotation, Annotation.item_id == AnnotationItem.id)
            .where(AnnotationItem.queue_id == queue_id, Annotation.created_at >= since)
            .order_by(Annotation.created_at.desc(), Annotation.id)
        )
    ).all()
    by_run: dict[str, tuple[str, list[float]]] = {}
    for run_id, thread_id, scores, _ in rows:
        points = (scores or {}).get(criterion)
        if isinstance(points, int | float) and not isinstance(points, bool):
            by_run.setdefault(run_id, (thread_id, []))[1].append(normalised(points, scale))
    labels, split = [], 0
    for run_id, (thread_id, values) in by_run.items():
        passes = sum(1 for v in values if v >= pass_at)
        if passes * 2 == len(values):
            split += 1
            continue
        labels.append(Label(run_id, thread_id, passes * 2 > len(values), sum(values) / len(values)))
        if len(labels) >= limit:
            break
    return labels, split, queue.name


async def feedback_labels(s: Any, workflow_id: str, since: datetime, limit: int) -> list[Label]:
    """End users' thumbs up (pass) and down (fail) on the workflow's runs, newest first."""
    rows = (
        await s.execute(
            select(RunScore.run_id, RunScore.thread_id, RunScore.passed, RunScore.score)
            .where(RunScore.workflow_id == workflow_id, RunScore.source == "feedback", RunScore.created_at >= since)
            .order_by(RunScore.created_at.desc(), RunScore.id)
            .limit(limit)
        )
    ).all()
    seen: dict[str, Label] = {}
    for run_id, thread_id, passed, value in rows:
        score = float(value) if value is not None else 1.0 if passed else 0.0
        seen.setdefault(run_id, Label(run_id, thread_id, bool(passed), score))
    return list(seen.values())


async def observations(s: Any, workflow_id: str, labels: list[Label]) -> dict[str, Observation]:
    """What each labelled run is scored on, read from its row (as online scoring reads it); runs deleted, of another
    workflow or of a shadow rollout are left out."""
    from agentcanvas.services.online import _first_of_thread, observation_of

    if not labels:
        return {}
    runs = (
        await s.scalars(
            select(Run)
            .options(undefer(Run.output))
            .join(Thread, Thread.id == Run.thread_id)
            .where(Run.id.in_([lb.run_id for lb in labels]), Thread.workflow_id == workflow_id)
        )
    ).all()
    out: dict[str, Observation] = {}
    for run in runs:
        if run.origin == "shadow":
            continue
        input = (run.recording or {}).get("input")
        if input is None:  # a resume or hand-over: the conversation's fresh run's input
            input = (await _first_of_thread(s, run.thread_id, run.id))[0]
        out[run.id] = observation_of(run, input or {})
    return out


async def judge_all(
    labels: list[Label], obs: dict[str, Observation], scorer: Callable[[Observation], Awaitable[Score]]
) -> tuple[list[Pair], int]:
    """Score every labelled run (`CONCURRENCY` at a time): the pairs, and how many the evaluator could not score."""
    gate = asyncio.Semaphore(CONCURRENCY)

    async def one(lb: Label) -> Pair | None:
        async with gate:
            sc = await scorer(obs[lb.run_id])
        if sc.score is None:
            return None
        return Pair(lb.run_id, lb.thread_id, sc.passed, sc.score, lb.passed, lb.score)

    todo = [lb for lb in labels if lb.run_id in obs]
    got = await asyncio.gather(*(one(lb) for lb in todo))
    pairs = [p for p in got if p is not None]
    return pairs, len(todo) - len(pairs)


def result(
    spec: dict[str, Any],
    pairs: list[Pair],
    *,
    unscored: int,
    split: int,
    source: dict[str, Any],
    by: str | None,
    judge_tokens: int,
    judge_cost_usd: float,
) -> dict[str, Any]:
    """The calibration stored on the evaluator."""
    worst = sorted(
        (p for p in pairs if p.judge_passed != p.people_passed), key=lambda p: -abs(p.judge_score - p.people_score)
    )[:DISAGREEMENTS]
    return {
        **measure(pairs),
        "unscored": unscored,
        "split": split,
        **source,
        "fingerprint": fingerprint(spec),
        "model": (spec.get("config") or {}).get("model"),
        "judge_tokens": judge_tokens,
        "judge_cost_usd": judge_cost_usd,
        "disagreements": [
            {
                "run_id": p.run_id,
                "thread_id": p.thread_id,
                "judge": round(p.judge_score, 4),
                "people": round(p.people_score, 4),
            }
            for p in worst
        ],
        "at": datetime.now(UTC).isoformat(),
        "by": by,
    }


def since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


# ------------------------------------------------------------------------------------------- release gate ----
def judges_of(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The AI judges among a gate's evaluator specs, a composite's parts included, once each by name."""
    out: dict[str, dict[str, Any]] = {}
    for x in specs:
        for part in (x, *((x.get("config") or {}).get("parts") or [])):
            if part.get("kind") in CALIBRATED_KINDS:
                out.setdefault(part["name"], part)
    return list(out.values())


async def gate_condition(
    s: Any, workflow_id: str, specs: list[dict[str, Any]], minimum: float
) -> list[tuple[bool, str]]:
    """For each AI judge a gate measures with (`specs`, the gate's copy): whether it is calibrated with these very
    settings, on at least MIN_RUNS runs, with kappa at least `minimum`, and the checklist's line."""
    judges = judges_of(specs)
    if not judges:
        return [(True, "judge calibration: the gate measures with no AI judge")]
    live = {e.name: e for e in (await s.scalars(select(Evaluator).where(Evaluator.workflow_id == workflow_id))).all()}
    out = []
    for spec in judges:
        name = spec["name"]
        cal = live[name].calibration if name in live else None
        if not cal:
            out.append((False, f"judge {name}: not calibrated against people's labels (needs κ ≥ {minimum:g})"))
            continue
        if cal.get("fingerprint") != fingerprint(spec):
            out.append((False, f"judge {name}: calibrated with other settings than the gate measures with; calibrate "
                               "it again (an admin saves the gate again if the judge changed since)"))  # fmt: skip
            continue
        runs, kappa = int(cal.get("runs") or 0), cal.get("kappa")
        shown = "κ undefined (one verdict only)" if kappa is None else f"κ {kappa:.2f}"
        ok = runs >= MIN_RUNS and kappa is not None and kappa >= minimum - 1e-9
        out.append((ok, f"judge {name}: {shown} on {runs} run(s) (needs κ ≥ {minimum:g} on ≥ {MIN_RUNS})"))
    return out
