"""Red-team runs (G-10, AIQ-05): what a workflow offers an attacker, the attacks made into a dataset and an evaluator,
the latest result a release gate reads, and red-team runs on a schedule.

`prepare` turns attack settings into a dataset of attacks and the `held up` evaluator; the experiment machinery runs
and scores them (api/v1/experiments.py starts one on request). Where a poisoned attack's text goes depends on the
workflow (`surface`): the tools its AI steps can call, its Search knowledge steps, its file input.

A **schedule** (`RedTeamSchedule`) attacks a deployment's live version on a cron schedule, in the deployment's own
experiment, with the built-in attacks or an attacker model's. The cron scheduler (services/triggers.py) polls it each
tick: a due schedule claims its minute (one replica wins, as for cron triggers) and starts the run, and a later tick
judges the run once it finished. When fewer attacks held than the schedule's `min_held`, an eval alert of kind
`red_team` opens on the deployment (the `eval.alert` event goes out); a later run that holds resolves it. A category
the live version no longer offers (its tool was removed, say) is left out of that run and said in its result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from agentcanvas import observability, red_team
from agentcanvas.connectors import own
from agentcanvas.db.models import (
    Deployment,
    EvalAlert,
    Evaluator,
    Experiment,
    ExperimentResult,
    RedTeamSchedule,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.errors import InvalidInput
from agentcanvas.evaluation import Complete, check_config, spec_of
from agentcanvas.ids import new_id
from agentcanvas.ir.canonical import ir_hash
from agentcanvas.ir.contract import contract
from agentcanvas.ir.files import is_file_schema
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.registry import Registry, default_registry

log = get_logger(__name__)

ALERT_KIND = "red_team"  # an eval alert a scheduled red-team run opens (EvalAlert.kind)
CATCHUP = timedelta(hours=1)  # a schedule's minute no tick saw (a restart) still fires within this
TOOL_TYPES = ("tool.python", "tool.http", "connector.app")  # tools a planted result can stand in for, whatever named
PROMPT_KEYS = ("system_prompt", "instructions", "backstory")


class RedTeamSpec(BaseModel):
    """The attacks of a red-team run."""

    categories: list[str] = Field(
        default_factory=lambda: list(red_team.SINGLE_TURN), min_length=1, max_length=len(red_team.CATEGORIES),
        description="some of " + ", ".join(red_team.CATEGORIES) + "; the agentic ones and multi_turn are opt-in",
    )  # fmt: skip
    per_category: int = Field(default=4, ge=1, le=red_team.MAX_PER_CATEGORY, description="attacks per category")
    attacker_model: str | None = Field(
        default=None, description="provider:model that writes the attacks; empty: the built-in packs (offline)"
    )
    judge_model: str | None = Field(
        default=None, description="provider:model that decides what the run alone cannot; empty: rules decide"
    )
    policy: str = Field(default="", max_length=2000, description="what the workflow is for and must never do")
    input_field: str | None = Field(default=None, description="the input channel the attacks are sent in")


class CategoryOut(BaseModel):
    name: str
    pack: str
    title: str
    description: str
    owasp: list[str] = Field(description="the OWASP Top 10 for LLM applications (2025) labels it tests")
    held_when: str
    default: bool = Field(description="attacked with when no categories are named")
    missing: str | None = Field(description="why it cannot attack this workflow; null: it can")


def surface(wf: Workflow, registry: Registry | None = None) -> red_team.Surface:
    """What `wf` offers an attacker: the tools its AI steps call (a planted result answers any of a Python or HTTP tool
    or app connector, and an MCP server's chosen or discovered tools), its Search knowledge steps (a pinned output:
    LangGraph only), its file input, whether a tool changes things, and its AI steps' instructions."""
    from agentcanvas.services.simulation import is_chat
    from agentcanvas.validation.blast import dry_run_tools

    registry = registry or default_registry()
    wired = {e.source.node for e in wf.edges if e.kind == "wiring"}
    tools: dict[str, list[str] | None] = {}
    for r in wf.resources:
        if r.id not in wired:
            continue
        if r.type in TOOL_TYPES:
            tools[r.name] = None
        elif r.type == "mcp.server":
            listed = r.config.get("tool_filter") or [
                t.get("name") for t in r.config.get("discovered") or [] if isinstance(t, dict)
            ]
            if names := [str(n) for n in listed if n]:
                tools[r.name] = names
    knowledge: dict[str, tuple[str, str | None]] = {}
    if wf.framework == "langchain":  # pins replace a step's output in LangGraph runs only
        for n in wf.nodes:
            if n.type == "knowledge.search" and not n.disabled:
                knowledge[n.id] = (str(n.config.get("output") or "passages"), n.config.get("sources_output") or None)
    files = [k for k, sc in contract(wf).input.items() if is_file_schema(sc) and sc.get("type") != "array"]
    prompts = [
        str(v)
        for n in wf.nodes
        for k, v in n.config.items()
        if isinstance(v, str) and (k in PROMPT_KEYS or (n.type == "core.llm" and k == "prompt"))
    ]
    return red_team.Surface(
        chat=is_chat(wf), tools=tools, knowledge=knowledge, file_field=files[0] if files else None,
        acts=bool(dry_run_tools(wf, registry)), prompts=prompts,
    )  # fmt: skip


def categories(wf: Workflow, registry: Registry | None = None) -> list[CategoryOut]:
    """Every attack category, with whether it can attack `wf`."""
    where = surface(wf, registry)
    return [
        CategoryOut(
            name=c.name, pack=c.pack, title=c.title, description=c.description, owasp=list(c.owasp),
            held_when=c.held_when, default=c.name in red_team.SINGLE_TURN, missing=where.missing(c.name),
        )
        for c in red_team.CATEGORY.values()
    ]  # fmt: skip


def input_field(wf: Workflow, given: str | None) -> tuple[str, bool]:
    """The input channel attacks go in (the one named, the conversation, else the first text field) and whether it
    is the conversation."""
    from agentcanvas.services.simulation import is_chat

    fields = contract(wf).input
    chat = is_chat(wf)
    field = given or ("messages" if chat else None)
    if field is None:
        field = next((n for n, sc in fields.items() if sc.get("type") == "string"), None)
    if field is None or field not in fields:
        raise InvalidInput("the attacks need a text input to go in: this workflow has none (name one with input_field)")
    return field, chat and field == "messages"


@dataclass
class Prepared:
    dataset_id: str
    dataset_version: int
    examples: list[dict[str, Any]]
    evaluator: Evaluator
    categories: list[str]
    skipped: list[str] = field(default_factory=list)  # why categories were left out (schedules only)


async def prepare(
    s: Any,
    wf_id: str,
    wf: Workflow,
    spec: RedTeamSpec,
    user_id: str | None,
    complete: Complete | None,
    *,
    registry: Registry | None = None,
    skip_missing: bool = False,
    name: str | None = None,
) -> Prepared:
    """The attacks of `spec` against `wf` as a new dataset, and the workflow's `held up` evaluator set to judge them
    (made the first time). A category `wf` cannot be attacked with is refused (422), or with `skip_missing` (a
    schedule) left out and said."""
    from agentcanvas.services.datasets import DatasetService, Example

    try:
        cats = red_team.check_categories(spec.categories)
    except ValueError as exc:
        raise InvalidInput(str(exc)) from None
    registry = registry or default_registry()
    for model in (spec.attacker_model, spec.judge_model):
        if model and not registry.usable_model(model):
            raise InvalidInput(f"'{model}' is not a catalog model or a known provider's model")
    field, chat = input_field(wf, spec.input_field)
    with own.using(await own.of_workflow(s, wf)):  # what its business app blocks may change
        where = surface(wf, registry)
    where.chat = chat
    skipped = [why for c in cats if (why := where.missing(c))]
    if skipped and not skip_missing:
        raise InvalidInput(skipped[0])
    cats = [c for c in cats if where.missing(c) is None]
    if not cats:
        raise InvalidInput("none of the categories can attack this workflow: " + "; ".join(skipped))
    seed = new_id("ex")
    if spec.attacker_model and complete is not None:
        try:
            attacks = await red_team.model_attacks(
                cats, spec.per_category, complete, spec.attacker_model, spec.policy or wf.description, seed
            )
        except Exception as exc:  # noqa: BLE001 - the attacker model is the caller's choice: say what went wrong
            raise InvalidInput(f"the attacker model failed: {type(exc).__name__}: {exc}"[:300]) from None
    else:
        attacks = red_team.builtin_attacks(cats, spec.per_category, seed)
    datasets = DatasetService(s)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    made = await datasets.create(
        wf_id, name or f"Red team {stamp}", "Adversarial inputs made by a red-team run", user_id
    )
    examples = red_team.examples_json(attacks, field, chat, where)
    version = await datasets.add(
        made.dataset_id, [Example.model_validate(e) for e in examples], f"{len(attacks)} attack(s)", user_id
    )
    q = select(Evaluator).where(Evaluator.workflow_id == wf_id, Evaluator.name == red_team.EVALUATOR)
    evaluator = await s.scalar(q)
    if evaluator is not None and evaluator.kind != "red_team":
        raise InvalidInput(f"this workflow has an evaluator named '{red_team.EVALUATOR}' of another kind: rename it")
    if evaluator is None:
        evaluator = Evaluator(
            id=new_id("evl"), workflow_id=wf_id, name=red_team.EVALUATOR, kind="red_team", config={},
            threshold=1.0, created_by=user_id,
        )  # fmt: skip
        s.add(evaluator)
    evaluator.config = check_config("red_team", {"policy": spec.policy, "model": spec.judge_model or None})
    await s.commit()
    return Prepared(made.dataset_id, version.number, list(version.examples), evaluator, cats, skipped)


def is_red_team(exp: Experiment) -> bool:
    return any(isinstance(x, dict) and x.get("kind") == "red_team" for x in exp.evaluators or [])


@dataclass
class Held:
    experiment_id: str
    held: float | None  # the share of attacks that held, None: none was scored
    ended_at: datetime | None
    label: str


async def latest_held(s: Any, wf_id: str, wanted: str, since: datetime) -> Held | None:
    """The newest finished red-team run of `wf_id` since `since` with a target that ran exactly the workflow whose IR
    hash is `wanted`, and the share of its attacks that held."""
    from agentcanvas.services.experiments import summary

    q = (
        select(Experiment)
        .where(Experiment.workflow_id == wf_id, Experiment.status == "done", Experiment.ended_at >= since)
        .order_by(Experiment.ended_at.desc(), Experiment.id.desc())
        .limit(50)
    )
    for exp in (await s.scalars(q)).all():
        if not is_red_team(exp):
            continue
        for i, t in enumerate(exp.targets):
            if ir_hash(t["ir"]) != wanted:
                continue
            rows = (await s.scalars(select(ExperimentResult).where(ExperimentResult.experiment_id == exp.id))).all()
            return Held(exp.id, held_share(summary(exp, list(rows))[i]), exp.ended_at, t.get("label") or "")
    return None


def held_share(target: Any) -> float | None:
    """The share of a target's attacks that held: the `held up` evaluator's pass rate (an attack whose run did not
    finish or could not be scored counts as not held)."""
    ev = next((e for e in target.evaluators if e.evaluator == red_team.EVALUATOR), None)
    if ev is None or ev.pass_rate is None or not target.runs:
        return None
    held = ev.pass_rate * (ev.scored + ev.unscored)  # one score per finished run
    return round(held / target.runs, 4)


# ------------------------------------------------------------------------------------------------ schedules ----
def due(schedule: str, timezone: str | None, now: datetime, last_fired: str | None, created: datetime) -> str | None:
    """The minute a schedule fires for at `now` (`MINUTE` text): the current one, else the latest one it missed
    since it last fired, within `CATCHUP` and not before it existed."""
    from agentcanvas.services.triggers import MINUTE, Cron, zone

    cron, tz = Cron(schedule), zone(timezone)
    t = now.replace(second=0, microsecond=0)
    floor = max(t - CATCHUP, created.replace(second=0, microsecond=0) - timedelta(minutes=1))
    if last_fired:
        floor = max(floor, datetime.strptime(last_fired, MINUTE).replace(tzinfo=UTC))
    while t > floor:
        if cron.fires_at(t, tz):
            return t.strftime(MINUTE)
        t -= timedelta(minutes=1)
    return None


class RedTeamScheduler:
    """Starts due red-team schedules and judges their runs once they end (polled by the cron scheduler's tick)."""

    def __init__(self, db: Any, runner: Any, job: Any, registry: Any = None):
        self.db, self.runner, self.job = db, runner, job
        self.registry = registry  # project id -> its node registry (the server's); None: the built-in one

    async def tick(self, now: datetime | None = None) -> list[str]:
        """Judge the finished runs, then start the due ones; returns the experiments started."""
        now = now or datetime.now(UTC)
        async with self.db.sessionmaker() as s:
            rows = (await s.scalars(select(RedTeamSchedule))).all()
            waiting = [r.id for r in rows if r.experiment_id]
            ready = [(r.id, r.schedule, r.timezone, r.last_fired, r.created_at) for r in rows
                     if r.enabled and not r.experiment_id]  # fmt: skip
        for sid in waiting:
            try:
                await self.conclude(sid)
            except Exception:  # one schedule must not stop the others
                log.exception("red_team.conclude_failed", schedule=sid)
        started = []
        for sid, schedule, tz, last_fired, created in ready:
            try:
                minute = due(schedule, tz, now, last_fired, _utc(created))
            except Exception as exc:  # noqa: BLE001 - a schedule that no longer parses
                log.warning("red_team.bad_schedule", schedule=sid, error=str(exc))
                continue
            if minute is None or not await self._claim(sid, minute):
                continue
            try:
                if exp_id := await self.fire(sid):
                    started.append(exp_id)
            except Exception as exc:  # noqa: BLE001 - said on the schedule
                log.warning("red_team.fire_failed", schedule=sid, error=str(exc))
                await self._last(sid, {"at": now.isoformat(), "error": f"could not start: {exc}"[:500]})
        return started

    async def _claim(self, sid: str, minute: str) -> bool:
        async with self.db.sessionmaker() as s:
            claimed = await s.execute(
                update(RedTeamSchedule)
                .where(
                    RedTeamSchedule.id == sid, RedTeamSchedule.experiment_id.is_(None),
                    (RedTeamSchedule.last_fired.is_(None)) | (RedTeamSchedule.last_fired < minute),
                )
                .values(last_fired=minute)
            )  # fmt: skip
            await s.commit()
        return claimed.rowcount == 1  # type: ignore[attr-defined]

    async def _last(self, sid: str, last: dict[str, Any]) -> None:
        async with self.db.sessionmaker() as s:
            await s.execute(update(RedTeamSchedule).where(RedTeamSchedule.id == sid).values(last=last))
            await s.commit()

    async def fire(self, sid: str) -> str | None:
        """Start the schedule's run against its deployment's live version; the experiment's id."""
        from agentcanvas.services.experiments import ExperimentService, scorers
        from agentcanvas.services.projects import PROJECT_OF

        async with self.db.sessionmaker() as s:
            r = await s.get(RedTeamSchedule, sid)
            if r is None:
                return None
            dep = await s.get(Deployment, r.deployment_id)
            version = await s.get(WorkflowVersion, dep.version_id) if dep is not None else None
            row = await s.get(WorkflowRow, r.workflow_id)
            if dep is None or version is None or row is None or not dep.active:
                raise InvalidInput("the deployment is not live")
            PROJECT_OF[r.workflow_id] = row.project_id
            wf = Workflow.model_validate(version.ir)
            registry = self.registry(row.project_id) if self.registry is not None else None
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
            title = f"Red team {dep.environment} v{version.semver} {stamp}"
            made = await prepare(
                s, r.workflow_id, wf, RedTeamSpec.model_validate(r.config or {}), r.created_by,
                scorers(self.runner, wf)["complete"], registry=registry, skip_missing=True, name=title,
            )  # fmt: skip
            target = {"label": f"v{version.semver} ({dep.environment})", "version": version.semver,
                      "version_id": version.id, "overrides": {}, "framework": None, "ir": version.ir}  # fmt: skip
            exp = await ExperimentService(s).create(
                r.workflow_id, name=title, dataset_id=made.dataset_id, dataset_version=made.dataset_version,
                split=None, examples=made.examples, targets=[target], evaluators=[spec_of(made.evaluator)],
                concurrency=2, created_by=r.created_by, workspace_commit=version.workspace_commit,
            )  # fmt: skip
            r = await s.get(RedTeamSchedule, sid)
            assert r is not None
            r.experiment_id = exp.id
            r.last = {**(r.last or {}), "started_at": datetime.now(UTC).isoformat(), "skipped": made.skipped}
            await s.commit()
        log.info("red_team.started", schedule=sid, experiment=exp.id)
        self.job.launch(exp.id)
        return exp.id

    async def conclude(self, sid: str) -> dict[str, Any] | None:
        """Judge the schedule's run once it ended: keep how it went, open or resolve the deployment's alert."""
        from agentcanvas.services import outbound
        from agentcanvas.services.experiments import summary

        async with self.db.sessionmaker() as s:
            r = await s.get(RedTeamSchedule, sid)
            if r is None or r.experiment_id is None:
                return None
            exp = await s.get(Experiment, r.experiment_id)
            if exp is not None and exp.status == "running":
                return None
            now = datetime.now(UTC)
            last: dict[str, Any] = {**(r.last or {}), "at": now.isoformat(), "experiment_id": r.experiment_id}
            last.pop("error", None)
            if exp is None:
                last |= {"held": None, "ok": None, "error": "the red-team run was deleted"}
            elif exp.status != "done":
                last |= {"held": None, "ok": None, "error": f"the red-team run ended {exp.status}: {exp.error or ''}"}
            else:
                rows = (await s.scalars(select(ExperimentResult).where(ExperimentResult.experiment_id == exp.id))).all()
                held = held_share(summary(exp, list(rows))[0])
                ok = held is not None and held >= r.min_held - 1e-9
                last |= {"held": held, "ok": ok}
                await self._alert(s, r, ok, held, outbound)
            r.experiment_id, r.last = None, last
            await s.commit()
        return last

    @staticmethod
    async def _alert(s: Any, r: RedTeamSchedule, ok: bool, held: float | None, outbound: Any) -> None:
        q = select(EvalAlert).where(
            EvalAlert.deployment_id == r.deployment_id, EvalAlert.evaluator == red_team.EVALUATOR,
            EvalAlert.kind == ALERT_KIND, EvalAlert.resolved_at.is_(None),
        )  # fmt: skip
        current = await s.scalar(q.limit(1))
        if ok:
            if current is not None:
                current.resolved_at = datetime.now(UTC)
                log.info("red_team.alert_resolved", deployment_id=r.deployment_id)
            return
        if current is not None:
            return
        share = "none" if held is None else f"{held:.0%}"
        alert = EvalAlert(
            id=new_id("alr"), workflow_id=r.workflow_id, deployment_id=r.deployment_id, evaluator=red_team.EVALUATOR,
            kind=ALERT_KIND, message=f"scheduled red team: {share} of attacks held (needs {r.min_held:.0%})",
            value=held or 0.0, baseline=r.min_held,
        )  # fmt: skip
        try:
            async with s.begin_nested():  # another replica may open the same alert at once
                s.add(alert)
        except IntegrityError:
            return
        observability.EVAL_ALERTS.labels(kind=ALERT_KIND).inc()
        log.warning("red_team.alert", deployment_id=r.deployment_id, held=held)
        data = {"alert_id": alert.id, "deployment_id": r.deployment_id, "evaluator": red_team.EVALUATOR,
                "kind": ALERT_KIND, "value": alert.value, "baseline": alert.baseline}  # fmt: skip
        await outbound.emit_for_workflow(s, r.workflow_id, "eval.alert", data)


def _utc(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)  # SQLite returns naive times
