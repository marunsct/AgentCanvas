"""A run's summary page and the links to it (HELP-7): `/r/<token>` shows what a run was given, its result, the steps
it took in words (Explain, `services/explain.py`) and its approvals, for a colleague or a manager who has no access to
the workflow, in a page that prints well.

Links are made for one run by a builder (Runs) or by the member who ran an app (their own run). A link names who may
open it: `org`, any member of the run's organisation, signed in (the default, and the only choice for a member who ran
an app); `anyone`, whoever has the link, which only those who manage the project's deployments may make, and nobody
when the organisation (or the server) forbids it (`public_run_summaries`): those made before then stop opening. Each
link ends: at its expiry (30 days unless its maker said otherwise, at most a year), when it is revoked, or with its run
(a run deleted by the retention period takes its links with it). The token is kept as its SHA-256 only and shown once.

What the page never shows: the fields its maker hid, any field the workflow keeps out of traces (Workflow settings),
a project secret's value anywhere (masked as in the run's own views), who decided an approval (to anyone outside the
organisation), comments given with decisions, and anything of the workflow beyond its steps' names.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.adapters.spi import ThreadStateAbility, require
from agentcanvas.connectors import own
from agentcanvas.db.models import (
    AppUser,
    DeploymentApp,
    InterruptTask,
    Run,
    RunSummaryLink,
    Thread,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.errors import DomainError, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.ir.contract import contract, output_names
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.security import token_hash
from agentcanvas.services.apps import ResultItem, result_of
from agentcanvas.services.explain import explain
from agentcanvas.services.secrets import hide_secrets, to_hide

log = get_logger(__name__)

TOKEN_PREFIX = "rsum_"
MAX_HIDDEN = 50
MAX_STEPS = 200
AI_NOTICE = "Made with an AI assistant: check the result before you rely on it."
Audience = Literal["org", "anyone"]


class SummaryLinkIn(BaseModel):
    audience: Audience = Field(
        "org", description="org: members of the organisation, signed in; anyone: whoever has the link"
    )
    hidden: list[str] = Field(default_factory=list, max_length=MAX_HIDDEN, description="fields the page leaves out")
    show_steps: bool = Field(True, description="show the steps the run took, in words")
    expires_in_days: int = Field(30, ge=1, le=365)


class SummaryLinkOut(BaseModel):
    id: str
    run_id: str
    audience: Audience
    hidden: list[str]
    show_steps: bool
    created_by: str | None = None
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    active: bool = Field(
        description="it still opens: not revoked, not expired, and not a link for anyone where those are forbidden"
    )


class SummaryLinkMade(SummaryLinkOut):
    token: str = Field(description="shown once: the page is at /r/<token> of the web app")
    path: str = Field(description="the page, relative to the web app")


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def link_out(row: RunSummaryLink, public: bool = True) -> SummaryLinkOut:
    """`public`: whether links for anyone may open (`public_run_summaries`)."""
    now = datetime.now(UTC)
    return SummaryLinkOut(
        id=row.id, run_id=row.run_id, audience=row.audience, hidden=list(row.hidden or []),  # type: ignore[arg-type]
        show_steps=bool(row.show_steps), created_by=row.created_by, created_at=row.created_at,
        expires_at=row.expires_at, revoked_at=row.revoked_at,
        active=row.revoked_at is None and _aware(row.expires_at) > now and (public or row.audience != "anyone"),
    )  # fmt: skip


async def workflow_of(s: AsyncSession, run: Run, thread: Thread) -> Workflow:
    """The workflow version the run ran on (the draft, for a draft run whose version is gone)."""
    ir = None
    if run.workflow_version_id:
        version = await s.get(WorkflowVersion, run.workflow_version_id)
        ir = version.ir if version else None
    if ir is None:
        row = await s.get(WorkflowRow, thread.workflow_id)
        if row is None:
            raise NotFound(f"run '{run.id}' not found")
        ir = row.draft_ir
    return Workflow.model_validate(ir)


async def create(s: AsyncSession, run_id: str, body: SummaryLinkIn, user_id: str) -> tuple[RunSummaryLink, str]:
    """A new link to the run's summary (committed), and its token (shown once)."""
    run = await s.get(Run, run_id)
    if run is None:
        raise NotFound(f"run '{run_id}' not found")
    thread = await s.get(Thread, run.thread_id)
    wf = await workflow_of(s, run, thread)  # type: ignore[arg-type]
    known = {c.name for c in wf.state.channels}
    if bad := sorted(set(body.hidden) - known):
        raise InvalidInput(f"not a field of this workflow: {', '.join(bad)}")
    token = token_hash.new_token(TOKEN_PREFIX, 24)
    row = RunSummaryLink(
        id=new_id("rsl"), run_id=run_id, token_hash=token_hash.hash_token(token), audience=body.audience,
        hidden=sorted(set(body.hidden)), show_steps=body.show_steps, created_by=user_id,
        expires_at=datetime.now(UTC) + timedelta(days=body.expires_in_days),
    )  # fmt: skip
    s.add(row)
    await s.commit()
    await s.refresh(row)
    return row, token


async def of_run(s: AsyncSession, run_id: str) -> list[RunSummaryLink]:
    q = select(RunSummaryLink).where(RunSummaryLink.run_id == run_id).order_by(RunSummaryLink.id.desc())
    return list((await s.scalars(q)).all())


async def revoke(s: AsyncSession, run_id: str, link_id: str) -> None:
    row = await s.get(RunSummaryLink, link_id)
    if row is None or row.run_id != run_id:
        raise NotFound(f"summary link '{link_id}' not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        await s.commit()


async def find(s: AsyncSession, token: str) -> RunSummaryLink | None:
    """The link a token opens, while it is neither revoked nor expired; else None (one answer for all of those)."""
    if not token or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        return None
    row = await s.scalar(select(RunSummaryLink).where(RunSummaryLink.token_hash == token_hash.hash_token(token)))
    if row is None or not token_hash.matches(row.token_hash, token):
        return None
    if row.revoked_at is not None or _aware(row.expires_at) <= datetime.now(UTC):
        return None
    return row


async def org_of(s: AsyncSession, run_id: str) -> str | None:
    from agentcanvas.db.repositories import ScopeRepo

    return await ScopeRepo(s).org_of("run", run_id)


# ----------------------------------------------------------------------------------- the page ----
class SummaryField(BaseModel):
    field: str
    label: str
    value: Any = None


class SummaryStep(BaseModel):
    step: int
    text: str


class SummaryApproval(BaseModel):
    step: str = Field(description="the step that asked")
    kind: str = Field(description="approval or tool_approval")
    outcome: str = Field(description="approved, rejected, answered, waiting, expired or cancelled")
    decided_at: datetime | None = None
    decided_by: str | None = Field(default=None, description="who decided: only on links for the organisation")


class RunSummaryOut(BaseModel):
    title: str = Field(description="the app's or the workflow's name")
    status: str = Field(description="running, success, interrupted (waiting), error or cancelled")
    started_at: datetime
    ended_at: datetime | None = None
    input: list[SummaryField]
    result: list[ResultItem]
    steps: list[SummaryStep] = Field(default_factory=list, description="what ran, in words (empty when not shown)")
    approvals: list[SummaryApproval] = Field(default_factory=list)
    hidden: int = Field(description="how many fields the page leaves out")
    error: str | None = Field(default=None, description="a failed run: that it failed, in a sentence")
    ai_notice: str = AI_NOTICE
    expires_at: datetime
    locale: str = Field(default="en", description="the page's language (HELP-12)")


def outcome(task: InterruptTask) -> str:
    if task.status == "pending":
        return "waiting"
    if task.status != "decided":
        return task.status
    d = task.decision or {}
    decisions = d.get("decisions")  # a tool approval: one decision a tool call
    if isinstance(decisions, list) and decisions:
        kinds = {str(x.get("type")) for x in decisions if isinstance(x, dict)}
        return "rejected" if "reject" in kinds else "approved" if kinds == {"approve"} else "answered"
    for key in ("approved", "approve"):
        if isinstance(d.get(key), bool):
            return "approved" if d[key] else "rejected"
    action = str(d.get("action") or d.get("decision") or "").lower()
    if action in ("approve", "approved", "accept"):
        return "approved"
    if action in ("reject", "rejected", "deny", "denied"):
        return "rejected"
    return "answered"


async def _state_output(s: AsyncSession, runner: Any, wf: Workflow, run: Run) -> dict[str, Any] | None:
    """The output fields of the conversation's saved state, when `run` is its latest run (else that state is a later
    run's)."""
    latest = await s.scalar(select(func.max(Run.id)).where(Run.thread_id == run.thread_id))
    if latest != run.id:
        return None
    try:
        async with runner.with_code(wf, run.workflow_version_id):
            res = runner.resources(run.thread_id, wf)
            with own.using(await own.of_workflow(s, wf)):
                state = await require(runner.adapter_for(wf), "time_travel", ThreadStateAbility).get_state(
                    wf, run.thread_id, res
                )
    except DomainError:
        return None
    values = state.values or {}
    return {n: values[n] for n in output_names(wf) if n in values}


async def output_of(s: AsyncSession, runner: Any, wf: Workflow, run: Run) -> Any:
    """What a run returned, wherever it was kept."""
    output = await s.scalar(select(Run.output).where(Run.id == run.id))
    if output is None and isinstance(run.recording, dict):
        output = run.recording.get("output")
    if output is None and run.status == "success":  # a draft run's resume keeps neither: its saved state does
        output = await _state_output(s, runner, wf, run)
    return output


async def summary(
    s: AsyncSession, runner: Any, link: RunSummaryLink, *, inside: bool, locale: str = "en"
) -> RunSummaryOut:
    """The page a link shows (`inside`: to a signed-in member of the run's organisation), its own wording in
    `locale`."""
    run = await s.get(Run, link.run_id)
    thread = await s.get(Thread, run.thread_id) if run else None
    if run is None or thread is None:
        raise NotFound("this link does not open any more")
    wf = await workflow_of(s, run, thread)
    hidden = set(link.hidden or []) | set(wf.settings.trace_redact)
    shown_run = run
    if run.status == "interrupted":  # it paused: what continued it (an approval decided, a restart) is its outcome
        later = await s.scalar(
            select(Run).where(Run.thread_id == run.thread_id, Run.id > run.id).order_by(Run.id.desc()).limit(1)
        )
        shown_run = later or run
    output = await output_of(s, runner, wf, shown_run)
    first = await s.scalar(
        select(Run.recording).where(Run.thread_id == run.thread_id, Run.id <= run.id, Run.recording.is_not(None))
        .order_by(Run.id.desc()).limit(1)
    )  # fmt: skip
    given = (first or {}).get("input") if isinstance(first, dict) else None
    names = list(contract(wf).input)
    by_name = {c.name: c for c in wf.state.channels}
    inputs = [
        SummaryField(field=n, label=(by_name[n].description or n) if n in by_name else n, value=(given or {})[n])
        for n in names
        if isinstance(given, dict) and n in given and n not in hidden
    ]
    layout = None
    title = wf.name
    if thread.deployment_id:
        app = await s.get(DeploymentApp, thread.deployment_id)
        if app is not None:
            layout, title = app.output_layout, app.title or wf.name
    result = (
        [i for i in result_of(wf, layout, output) if i.field not in hidden]
        if shown_run.status == "success" and isinstance(output, dict)
        else []
    )
    steps: list[SummaryStep] = []
    if link.show_steps:
        try:
            async with runner.with_code(wf, run.workflow_version_id):
                res = runner.resources(thread.id, wf)
                history = await require(runner.adapter_for(wf), "time_travel", ThreadStateAbility).history(
                    wf, thread.id, res, MAX_STEPS, include_values=True
                )
            steps = [SummaryStep(step=x["step"], text=x["text"]) for x in explain(wf, history)]
        except DomainError:  # its framework keeps no history: no steps to tell
            steps = []
    tasks = (
        await s.scalars(
            select(InterruptTask)
            .where(InterruptTask.thread_id == thread.id, InterruptTask.kind.in_(("approval", "tool_approval")))
            .order_by(InterruptTask.created_at)
        )
    ).all()
    deciders: dict[str, str] = {}
    if inside:
        ids = {t.decided_by for t in tasks if t.decided_by}
        if ids:
            for u in (await s.scalars(select(AppUser).where(AppUser.id.in_(ids)))).all():
                deciders[u.id] = u.display_name or u.email
    approvals = []
    for t in tasks:
        if t.status == "withdrawn":
            continue
        node = wf.node(t.canvas_node_id)
        approvals.append(
            SummaryApproval(
                step=(node.label or node.name) if node else i18n.t("summary.approval", locale),
                kind=t.kind,
                outcome=outcome(t),
                decided_at=t.decided_at,
                decided_by=deciders.get(t.decided_by or "") if inside else None,
            )
        )
    out = RunSummaryOut(
        title=title, status=shown_run.status, started_at=run.started_at, ended_at=shown_run.ended_at, input=inputs,
        result=result, steps=steps, approvals=approvals, hidden=len(hidden & set(by_name)),
        error=i18n.t("summary.failed", locale) if shown_run.status == "error" else None,
        expires_at=link.expires_at, ai_notice=i18n.t("summary.aiNotice", locale), locale=locale,
    )  # fmt: skip
    try:
        secrets = to_hide(runner.resources(thread.id, wf))
    except Exception:  # noqa: BLE001 - no resolver: nothing more to mask than the fields above
        secrets = {}
    return RunSummaryOut.model_validate(hide_secrets(out.model_dump(mode="json"), secrets))
