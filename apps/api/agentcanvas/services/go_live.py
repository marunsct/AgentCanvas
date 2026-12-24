"""The Go-live checklist (HELP-8): what is left before a workflow does its job on its own, each item with why and a
fix, at the top of the Publish drawer and for the Copilot (`go_live_check`).

Each check is `ok`, `todo` (in the way of going live), `warn` (worth a look) or `skip` (does not apply). A fix is one
of three kinds:

- `action`: the server does it in one click (`POST /v1/workflows/{id}/go-live/{check}/fix`): turn on the triggers
  (pointed at the published version), send failure alerts to me, save the last good run as a test, tell the people who
  approve (services/approver_notices.py);
- `edit`: a change of the workflow the editor makes as an ordinary edit (undo works), e.g. a daily spending limit;
- `open`: where to do it: an app page (`/settings/models`), a tab of the Publish drawer (`publish:<tab>`), the Run tab
  (`run`), the saved tests (`tests`) or a step (`node:<id>`).

Nothing here starts a run or sends anything; the model check asks whether the model answers as the Run tab does
(a cached look at the provider's key or the model server, never a model call).
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from agentcanvas.connectors import blocks
from agentcanvas.db.models import (
    ChannelBinding,
    Connection,
    Deployment,
    DeploymentApp,
    DeploymentShare,
    Organization,
    Project,
    Run,
    RunNotifyRule,
    TestCase,
    Thread,
    Trigger,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow
from agentcanvas.services import (
    app_states,
    approver_notices,
    draft_triggers,
    notifier,
    org_settings,
    spend_caps,
    version_code,
    version_model,
)
from agentcanvas.services.org_models import usd_budget
from agentcanvas.services.workflows import PROJECT_MODEL, model_blocks
from agentcanvas.settings import Settings
from agentcanvas.validation import Diagnostic

Status = Literal["ok", "todo", "warn", "skip"]
DAILY_LIMIT_USD = 10.0  # the one-click spending limit
ACTIONS = ("trigger", "alerts", "tests", approver_notices.CHECK)  # the checks whose fix the server does
GOOD_RUN = ("success", "interrupted")  # a run that paused for a person worked too
ACTING = ("action.email", "action.message", "action.http", "action.add_row", "connector.action")
APP_BLOCKS = (blocks.STEP, "connector.app")  # a step in a business app, and an app an agent is given


class GoLiveFix(BaseModel):
    kind: Literal["action", "edit", "open"]
    label: str = Field(description="the button's words")
    to: str | None = Field(default=None, description="open: where (see the module's docstring)")
    edit: dict[str, Any] | None = Field(
        default=None, description="edit: the editor command to apply, or {commands: [...]}, undone together"
    )


class GoLiveCheck(BaseModel):
    id: str
    title: str
    status: Status
    why: str = Field(description="what was found, in a sentence or two")
    fix: GoLiveFix | None = None


class GoLiveOut(BaseModel):
    workflow_id: str
    ready: bool = Field(description="nothing in the way (no check is todo)")
    done: int = Field(description="checks that are ok")
    total: int = Field(description="checks that apply")
    checks: list[GoLiveCheck]


Health = Callable[[str, str | None, bool], Awaitable[Any]]  # (model, base_url, own key) -> ModelHealth


def _walk(doc: Any) -> list[dict[str, Any]]:
    """Every step of a workflow document, those in groups of steps (subgraphs) included."""
    if isinstance(doc, list):
        return [n for x in doc for n in _walk(x)]
    if not isinstance(doc, dict):
        return []
    found = [doc] if isinstance(doc.get("type"), str) and isinstance(doc.get("config"), dict) else []
    return found + [n for v in doc.values() if isinstance(v, dict | list) for n in _walk(v)]


def _label(node: dict[str, Any]) -> str:
    return str(node.get("label") or node.get("name") or node.get("id"))


def _acts(node: dict[str, Any]) -> bool:
    """Whether a step sends or changes something outside: a business app step only when its action does."""
    return node["type"] in ACTING and (node["type"] != blocks.STEP or blocks.writes(node["config"]))


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


# ------------------------------------------------------------------------------------------------- checks ---
async def _model(doc: dict[str, Any], default: dict[str, Any] | None, health: Health) -> GoLiveCheck:
    title = "The AI model answers"
    seen: dict[tuple[str, str | None], bool] = {}
    for b in model_blocks(doc):
        cfg = b["config"]
        follows = bool(cfg.get(PROJECT_MODEL)) and default is not None
        model = str((default or {}).get("model") if follows else cfg.get("model") or "")
        if ":" not in model:
            continue
        base = (default or {}).get("base_url") if follows else cfg.get("base_url")
        seen.setdefault((model, base or None), bool(cfg.get("api_key")) and not follows)
    if not seen:
        return GoLiveCheck(id="model", title=title, status="skip", why="It has no AI step.")
    bad, unsure = [], []
    for (model, base), own in seen.items():
        h = await health(model, base, own)
        if h.status == "ready":
            continue
        (unsure if h.status == "unknown" else bad).append(f"{model}: {h.detail}")
    if bad:
        to = "/settings/secrets" if any("Secrets" in b for b in bad) else "/settings/models"
        return GoLiveCheck(
            id="model",
            title=title,
            status="todo",
            why="; ".join(bad),
            fix=GoLiveFix(kind="open", label="Set up the model", to=to),
        )
    if unsure:
        return GoLiveCheck(
            id="model",
            title=title,
            status="warn",
            why="; ".join(unsure),
            fix=GoLiveFix(kind="open", label="Check the model", to="/settings/models"),
        )
    return GoLiveCheck(id="model", title=title, status="ok", why=f"{_plural(len(seen), 'model')} ready to answer.")


async def _connections(
    s: AsyncSession, row: WorkflowRow, doc: dict[str, Any], triggers: list[Trigger], settings: Settings
) -> GoLiveCheck:
    title = "Its connections work"
    names = {
        str(n["config"]["connection"])
        for n in _walk(doc.get("nodes"))
        if str(n["type"]).startswith("action.") and n["config"].get("connection")
    }
    mails = [n for n in _walk(doc.get("nodes")) if n["type"] == "action.email" and not n["config"].get("connection")]
    ids = {str(t.config["connection_id"]) for t in triggers if t.kind == "email" and t.config.get("connection_id")}
    if not names and not ids and not mails:
        return GoLiveCheck(
            id="connections", title=title, status="skip", why="It uses none of the project's connections."
        )
    rows = (await s.scalars(select(Connection).where(Connection.project_id == row.project_id))).all()
    by_name: dict[str, list[Connection]] = {}
    for c in rows:
        by_name.setdefault(c.name, []).append(c)
    used = [c for n in names for c in by_name.get(n, [])] + [c for c in rows if c.id in ids]
    missing = sorted(n for n in names if n not in by_name) + (
        ["the e-mail trigger's mailbox"] if ids - {c.id for c in rows} else []
    )
    open_ = GoLiveFix(kind="open", label="Open Connections", to="/settings/action-connections")
    if missing:
        return GoLiveCheck(
            id="connections",
            title=title,
            status="todo",
            why=f"Not in Settings > Mailboxes and webhooks: {', '.join(missing)}.",
            fix=open_,
        )
    if mails and not notifier.smtp_ready(settings):
        return GoLiveCheck(
            id="connections",
            title=title,
            status="todo",
            why=f"“{_label(mails[0])}” sends through this server's mail server, and it has none: pick an "
            "e-mail connection on the step.",
            fix=GoLiveFix(kind="open", label="Open the step", to=f"node:{mails[0]['id']}"),
        )
    failed = [c.name for c in used if c.status == "failed"]
    if failed:
        return GoLiveCheck(
            id="connections",
            title=title,
            status="todo",
            why=f"The last test failed: {', '.join(sorted(set(failed)))}.",
            fix=open_,
        )
    untested = sorted({c.name for c in used if c.status != "ok"})
    if untested:
        return GoLiveCheck(
            id="connections",
            title=title,
            status="warn",
            why=f"Not tested yet: {', '.join(untested)}. Test signs in without sending anything.",
            fix=open_,
        )
    n = len({c.id for c in used})
    why = (
        f"{_plural(n, 'connection')} tested and working." if n else "It sends e-mail through this server's mail server."
    )
    return GoLiveCheck(id="connections", title=title, status="ok", why=why)


def _in_words(names: list[str]) -> str:
    quoted = [f"“{n}”" for n in dict.fromkeys(names)]
    return quoted[0] if len(quoted) == 1 else f"{', '.join(quoted[:-1])} and {quoted[-1]}"


def _app_blocks(doc: dict[str, Any], top: Workflow) -> list[tuple[dict[str, Any], str | None]]:
    """Every business app block switched on, with the editor command that lets it choose its account by itself (None
    for one inside a group of steps: it is changed there)."""
    ids = {n.id for n in top.nodes} | {r.id for r in top.resources}
    found = [n for n in _walk([doc.get("nodes"), doc.get("resources")]) if n["type"] in APP_BLOCKS]
    return [(n, n["id"] if n["id"] in ids else None) for n in found if not n.get("disabled")]


async def _apps(
    s: AsyncSession, project: Project, wf: Workflow, doc: dict[str, Any], triggers: list[Trigger],
    deps: list[Deployment],
) -> GoLiveCheck | None:  # fmt: skip
    """The business apps it uses: with whose account each block acts when nobody starts the run (a schedule, a
    trigger, a published workflow called by another program), and whether that account is there. None: it uses none."""
    used = _app_blocks(doc, wf)
    reads = [t for t in triggers if t.kind == "app"]
    if not used and not reads:
        return None
    title = "Its apps work without you"

    def app(node: dict[str, Any]) -> str:
        return str(node["config"].get("connector") or "")

    org_id = project.org_id
    named_by: dict[str, list[str | None]] = {}  # the connections its steps and triggers name, by app
    for cid, config in [*((app(n), n["config"]) for n, _ in used),
                        *((str(t.config.get("connector") or ""), t.config) for t in reads)]:  # fmt: skip
        if cid:
            named_by.setdefault(cid, []).append(blocks.connection_of(config))
    states = await app_states.states(s, org_id, named_by, project_id=project.id, names=named_by)

    def check(status: Status, why: str, fix: GoLiveFix | None = None) -> GoLiveCheck:
        return GoLiveCheck(id="apps", title=title, status=status, why=why, fix=fix)

    personal = [(n, top) for n, top in used if blocks.unattended_problem(n["config"], "active") == "starter"]
    if personal:
        n = personal[0][0]
        apps = list(dict.fromkeys(states[app(x)].title if app(x) in states else app(x) for x, _ in personal))
        why = (
            f"{_in_words([_label(x) for x, _ in personal])} act{'s' if len(personal) == 1 else ''} in "
            f"{' and '.join(apps)} with the account of the person who starts the run. "
            + ("Its triggers start runs with no such person, so " if triggers
               else "A schedule, a trigger or a published workflow has no such person, so ")
            + ("this step would fail." if len(personal) == 1 else "these would fail.")
        )  # fmt: skip
        if any(where is None for _, where in personal):
            fix = GoLiveFix(kind="open", label="Open the step", to=f"node:{n['id']}")
        else:
            edits = [
                {"op": "UpdateNode" if x["type"] == blocks.STEP else "UpdateResource", "id": where,
                 "patch": {"config": {"identity": "auto"}}}
                for x, where in personal
            ]  # fmt: skip
            fix = GoLiveFix(
                kind="edit", label="Use the organisation's account on its own",
                edit=edits[0] if len(edits) == 1 else {"commands": edits},
            )  # fmt: skip
        return check("todo" if triggers or deps else "warn", why, fix)
    broken = [a for a in states.values() if a.problem is not None]
    if broken:
        ask = app_states.asking(await app_states.who_to_ask(s, org_id))
        gone = broken[0].problem == "gone"
        return check(
            "todo", " ".join(a.why for a in broken) + (" Choose another app." if gone else f" {ask}"),
            GoLiveFix(kind="open", label="Open Connectors", to="/settings/connectors"),
        )  # fmt: skip
    asleep = [t for t in reads if not t.enabled and (t.last_error or "").startswith("switched off:")]
    if asleep:  # its connection failed and works again: the trigger waits for a person
        return check("warn", f"The app trigger was {asleep[0].last_error}",
                     GoLiveFix(kind="open", label="Open the triggers", to="publish:triggers"))  # fmt: skip
    names = [a.title for a in states.values()]
    mine = [_label(n) for n, _ in used if blocks.identity_of(n["config"]) == "auto"]
    why = f"On its own it uses your organisation's account in {' and '.join(names)}."
    if mine:
        why += " When you try the draft, it uses yours."
    return check("ok", why)


async def _last_runs(s: AsyncSession, wf_id: str, limit: int = 1) -> list[Run]:
    """The workflow's newest finished runs, without what they recorded (their events and recording are big)."""
    q = (
        select(Run)
        .join(Thread, Thread.id == Run.thread_id)
        .where(Thread.workflow_id == wf_id, Run.status != "running")
        .options(load_only(Run.id, Run.status, Run.error, Run.started_at))
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(limit)
    )
    return list((await s.scalars(q)).all())


async def _recorded(s: AsyncSession, wf_id: str) -> str | None:
    """The newest of the workflow's last few runs that worked and was recorded whole: what a test is saved from."""
    q = (
        select(Run)
        .join(Thread, Thread.id == Run.thread_id)
        .where(Thread.workflow_id == wf_id, Run.status.in_(GOOD_RUN), Run.recording.is_not(None))
        .options(load_only(Run.id, Run.recording))
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(5)
    )
    for r in (await s.scalars(q)).all():
        rec = r.recording or {}
        if rec.get("status") in GOOD_RUN and not rec.get("truncated"):
            return r.id
    return None


def _sample(runs: list[Run]) -> GoLiveCheck:
    title = "A sample run worked"
    run_it = GoLiveFix(kind="open", label="Run the sample", to="run")
    if not runs:
        return GoLiveCheck(
            id="sample_run", title=title, status="todo", why="It has not run yet: try it once.", fix=run_it
        )
    last = runs[0]
    when = f"{last.started_at:%d %b %H:%M}" if isinstance(last.started_at, datetime) else "recently"
    if last.status in GOOD_RUN:
        paused = " (it paused for a person, as it should)" if last.status == "interrupted" else ""
        return GoLiveCheck(id="sample_run", title=title, status="ok", why=f"The last run worked{paused}: {when}.")
    error = re.sub(r"\s+", " ", last.error or last.status)[:200]
    return GoLiveCheck(
        id="sample_run", title=title, status="todo", why=f"The last run ({when}) failed: {error}", fix=run_it
    )


async def _tests(s: AsyncSession, wf_id: str) -> GoLiveCheck:
    title = "It has a saved test"
    cases = (await s.scalars(select(TestCase).where(TestCase.workflow_id == wf_id))).all()
    if not cases:
        fix = (
            GoLiveFix(kind="action", label="Save the last good run as a test")
            if await _recorded(s, wf_id)
            else GoLiveFix(kind="open", label="Open the tests", to="tests")
        )
        return GoLiveCheck(
            id="tests", title=title, status="todo", why="A saved test shows at once when a change breaks it.", fix=fix
        )
    failed = [c.name for c in cases if (c.last_result or {}).get("passed") is False]
    if failed:
        return GoLiveCheck(
            id="tests",
            title=title,
            status="warn",
            why=f"Failed last time: {', '.join(failed[:3])}.",
            fix=GoLiveFix(kind="open", label="Open the tests", to="tests"),
        )
    return GoLiveCheck(id="tests", title=title, status="ok", why=f"{_plural(len(cases), 'saved test')}.")


def _unread(wf: Workflow, doc: dict[str, Any]) -> dict[str, Any] | None:
    """A business app step that sends out what an AI wrote with no approval before it (W130 looks at the other steps
    that act). A note only colleagues see (`public` false) and a step that asks a person first are fine."""
    from agentcanvas.registry import default_registry
    from agentcanvas.validation.engine import ValidationContext
    from agentcanvas.validation.rules import actions

    by_id = {n["id"]: n for n in doc.get("nodes") or []}
    steps = [
        n for n in by_id.values()
        if n["type"] == blocks.STEP and not n.get("disabled") and _acts(n) and not n["config"].get("approve")
        and str((n["config"].get("arguments") or {}).get("public")).lower() != "false"
    ]  # fmt: skip
    if not steps:
        return None
    ctx = ValidationContext(wf, default_registry())
    writers = actions.ai_writers(ctx)
    for n in steps:
        used = ctx.reads.get(n["id"], set())
        if any(chans & used and actions.reaches_ungated(ctx, w, n["id"]) for w, chans in writers.items()):
            return n
    return None


def _approvals(wf: Workflow, doc: dict[str, Any], diagnostics: list[Diagnostic]) -> GoLiveCheck:
    title = "A person approves what the AI writes before it goes out"
    acting = [n for n in _walk(doc.get("nodes")) if _acts(n)]
    if not acting:
        return GoLiveCheck(id="approvals", title=title, status="skip", why="It sends nothing out.")
    w130 = [d for d in diagnostics if d.code == "W130"]
    if w130:
        node = w130[0].node_id
        fix = GoLiveFix(kind="open", label="Open the step", to=f"node:{node}") if node else None
        return GoLiveCheck(id="approvals", title=title, status="todo", why=w130[0].message, fix=fix)
    if unread := _unread(wf, doc):
        return GoLiveCheck(
            id="approvals", title=title, status="warn",
            why=f"“{_label(unread)}” puts text an AI wrote into "
            f"{unread['config'].get('connector')} with nobody approving it.",
            fix=GoLiveFix(kind="open", label="Open the step", to=f"node:{unread['id']}"),
        )  # fmt: skip
    return GoLiveCheck(
        id="approvals",
        title=title,
        status="ok",
        why=f"{_plural(len(acting), 'step')} that act{'s' if len(acting) == 1 else ''}: each comes after an "
        "approval, or sends text no AI wrote.",
    )


async def _approvers_told(
    s: AsyncSession, project: Project | None, doc: dict[str, Any], settings: Settings,
    caller: approver_notices.Caller | None,
) -> GoLiveCheck:  # fmt: skip
    assert project is not None
    found = await approver_notices.check(
        s, notifier.smtp_ready(settings), project.org_id, project.id, _walk(doc.get("nodes")), caller
    )
    fix = GoLiveFix(kind=found.fix[0], label=found.fix[1], to=found.fix[2]) if found.fix else None
    return GoLiveCheck(id=approver_notices.CHECK, title=found.title, status=found.status, why=found.why, fix=fix)


async def _spending(s: AsyncSession, wf: Workflow, row: WorkflowRow, settings: Settings) -> GoLiveCheck:
    title = "Spending has a limit"
    if usd_budget(wf):
        return GoLiveCheck(
            id="spend_cap", title=title, status="ok", why="The workflow has a spending limit of its own."
        )
    project = await s.get(Project, row.project_id)
    if spend_caps.project_caps(project.settings if project else None):
        return GoLiveCheck(id="spend_cap", title=title, status="ok", why="The project has a spending cap.")
    org = await s.get(Organization, project.org_id) if project else None
    eff = org_settings.effective(settings, org.settings if org else None)
    if any(float(eff.get(k) or 0) > 0 for k in spend_caps.CAP_FIELDS):
        return GoLiveCheck(id="spend_cap", title=title, status="ok", why="The organisation has a spending cap.")
    b = wf.settings.budget.model_dump(exclude_none=True) if wf.settings.budget else {}
    edit = {"op": "UpdateSettings", "patch": {"budget": {**b, "daily_max_cost_usd": DAILY_LIMIT_USD}}}
    return GoLiveCheck(
        id="spend_cap",
        title=title,
        status="todo",
        why="Nothing stops its runs from spending on models: a loop or a flood of e-mails could cost a lot.",
        fix=GoLiveFix(kind="edit", label=f"Limit it to {DAILY_LIMIT_USD:g} USD a day", edit=edit),
    )


async def _alerts(s: AsyncSession, wf_id: str, settings: Settings, email: str | None) -> GoLiveCheck:
    title = "Someone hears when it fails"
    rules = (await s.scalars(select(RunNotifyRule).where(RunNotifyRule.workflow_id == wf_id))).all()
    on = [r for r in rules if r.enabled and "failure" in (r.events or [])]
    if on:
        return GoLiveCheck(
            id="alerts", title=title, status="ok", why=f"Failures go to {on[0].target_hint or on[0].channel}."
        )
    if notifier.smtp_ready(settings) and email:
        fix = GoLiveFix(kind="action", label=f"Send failures to {email}")
    else:
        fix = GoLiveFix(kind="open", label="Set up an alert", to="publish:notify")
    return GoLiveCheck(id="alerts", title=title, status="todo", why="Nobody is told when its runs fail.", fix=fix)


async def _deployments(s: AsyncSession, wf_id: str) -> list[Deployment]:
    q = select(Deployment).where(Deployment.workflow_id == wf_id, Deployment.active.is_(True))
    return list((await s.scalars(q.order_by(Deployment.created_at.desc()))).all())


async def _published(
    s: AsyncSession, row: WorkflowRow, deps: list[Deployment], default: dict[str, Any] | None = None
) -> GoLiveCheck:
    """`default`: the project's model."""
    title = "It is published"
    open_ = GoLiveFix(kind="open", label="Publish it", to="publish:api")
    if not deps:
        return GoLiveCheck(
            id="published",
            title=title,
            status="todo",
            why="Triggers, apps and channels run the published version: publish it first.",
            fix=open_,
        )
    ver = await s.get(WorkflowVersion, deps[0].version_id)
    live_code = await version_code.live_code_of(s, [d.version_id for d in deps])
    where = ", ".join(sorted({d.environment for d in deps}))
    if ver is not None and ver.ir_hash != row.ir_hash:
        return GoLiveCheck(
            id="published",
            title=title,
            status="warn",
            why=f"Published in {where} (v{ver.semver}); the draft has changes since.",
            fix=open_,
        )
    live_model = await version_model.live_model_of(s, [d.version_id for d in deps])
    if live_model:
        unpinned = ", ".join(sorted({d.environment for d in deps if d.version_id in live_model}))
        also = " and the Workspace's code" if live_code else ""
        return GoLiveCheck(
            id="published",
            title=title,
            status="warn",
            why=f"Published in {where}, but {unpinned} follows the project's model{also} as it is now: a change there "
            "reaches it at once. Its version was made before versions kept them; publish it again to keep what you "
            "tested.",
            fix=GoLiveFix(kind="open", label="Publish it again", to="publish:api"),
        )
    if live_code:
        unpinned = ", ".join(sorted({d.environment for d in deps if d.version_id in live_code}))
        return GoLiveCheck(
            id="published",
            title=title,
            status="warn",
            why=f"Published in {where}, but {unpinned} runs the Workspace's code as it is now: an edit there reaches "
            "it at once. Its version was made before versions kept their code; publish it again to pin the code.",
            fix=GoLiveFix(kind="open", label="Publish it again", to="publish:api"),
        )
    kept = version_model.other_model(ver, default)
    if kept is not None:
        return GoLiveCheck(
            id="published",
            title=title,
            status="warn",
            why=f"Published in {where} (v{ver.semver if ver else ''}) with {kept}, the project's model then; the "
            "project's model has changed since. Publish it again to use the new one.",
            fix=GoLiveFix(kind="open", label="Publish it again", to="publish:api"),
        )
    return GoLiveCheck(id="published", title=title, status="ok", why=f"Published in {where}.")


SHARE_TITLES = {
    "website": ("People can ask on your website", "share link"),
    "slack": ("People can ask in Slack", "Slack bot"),
    "teams": ("People can ask in Microsoft Teams", "Teams bot"),
    "app": ("Colleagues have the app", "app"),
}


async def _reach(s: AsyncSession, deps: list[Deployment]) -> dict[str, bool]:
    ids = [d.id for d in deps]
    if not ids:
        return {k: False for k in SHARE_TITLES}
    shares = await s.scalar(
        select(func.count())
        .select_from(DeploymentShare)
        .where(DeploymentShare.deployment_id.in_(ids), DeploymentShare.enabled.is_(True))
    )
    apps = await s.scalar(
        select(func.count())
        .select_from(DeploymentApp)
        .where(DeploymentApp.deployment_id.in_(ids), DeploymentApp.enabled.is_(True))
    )
    kinds = set(
        (
            await s.scalars(
                select(ChannelBinding.kind).where(
                    ChannelBinding.deployment_id.in_(ids), ChannelBinding.enabled.is_(True)
                )
            )
        ).all()
    )
    return {"website": bool(shares), "app": bool(apps), "slack": "slack" in kinds, "teams": "teams" in kinds}


def _share(where: str, reach: dict[str, bool]) -> GoLiveCheck | None:
    if where not in SHARE_TITLES:
        return None
    title, thing = SHARE_TITLES[where]
    if reach.get(where):
        return GoLiveCheck(id="share", title=title, status="ok", why=f"Its {thing} is on.")
    return GoLiveCheck(
        id="share",
        title=title,
        status="todo",
        why=f"Its {thing} is not set up yet (it needs a published version).",
        fix=GoLiveFix(kind="open", label=f"Set up the {thing}", to="publish:share"),
    )


def _ai_notice(
    doc: dict[str, Any], diagnostics: list[Diagnostic], reach: dict[str, bool], where: str | None
) -> GoLiveCheck:
    title = "People know an AI is involved"
    if any(d.code == "W130" for d in diagnostics):
        return GoLiveCheck(
            id="ai_notice",
            title=title,
            status="warn",
            why="Text an AI wrote goes out with nobody approving it: add an approval, or say in the "
            "message that an AI wrote it.",
        )
    if where in SHARE_TITLES or any(reach.values()):
        return GoLiveCheck(
            id="ai_notice",
            title=title,
            status="ok",
            why="Its chat page, app and Slack or Teams bot always tell people they are talking to an AI.",
        )
    if any(_acts(n) for n in _walk(doc.get("nodes"))):
        return GoLiveCheck(
            id="ai_notice",
            title=title,
            status="ok",
            why="A person approves what the AI writes before anyone outside sees it.",
        )
    return GoLiveCheck(id="ai_notice", title=title, status="skip", why="Nobody outside sees what the AI writes.")


TRIGGER_WORDS = {"email": "an e-mail", "form": "its form", "cron": "its schedule", "webhook": "its webhook",
                 "app": "new items in its app"}  # fmt: skip


async def _trigger(
    triggers: list[Trigger],
    deps: list[Deployment],
    where: str | None,
    warnings: Callable[[Trigger], Awaitable[list[str]]],
    rule: draft_triggers.DraftRule,
) -> GoLiveCheck:
    title = "Something starts it"
    if not triggers:
        if where in SHARE_TITLES:
            return GoLiveCheck(id="trigger", title=title, status="ok", why="People start it by asking.")
        return GoLiveCheck(
            id="trigger",
            title=title,
            status="warn",
            why="Only the editor and its API start it: add a schedule, a webhook, an e-mail or a form.",
            fix=GoLiveFix(kind="open", label="Add a trigger", to="publish:triggers"),
        )
    on = [t for t in triggers if t.enabled]
    problems = [w for t in on for w in await warnings(t)]
    if problems:
        return GoLiveCheck(
            id="trigger",
            title=title,
            status="todo",
            why=problems[0],
            fix=GoLiveFix(kind="open", label="Open the triggers", to="publish:triggers"),
        )
    if not on:
        fix_words = "Turn it on" if len(triggers) == 1 else "Turn them on"
        where_to = " (the published version)" if deps else " (the draft, until you publish)"
        return GoLiveCheck(
            id="trigger",
            title=title,
            status="todo",
            why=f"{_plural(len(triggers), 'trigger')}, switched off.",
            fix=GoLiveFix(kind="action", label=fix_words + where_to),
        )
    words = ", ".join(dict.fromkeys(TRIGGER_WORDS.get(t.kind, t.kind) for t in on))
    draft = [t for t in on if t.deployment_id is None]
    if draft and (deps or rule.needs_environment):
        past = f" That goes past your release rules ({rule.why})." if rule.needs_environment else ""
        target = next((d.environment for d in deps if d.environment == "prod"), deps[0].environment if deps else "")
        return GoLiveCheck(
            id="trigger",
            title=title,
            status="todo" if rule.needs_environment else "warn",
            why=f"Starts on {words}, but runs the draft, not the published version.{past}",
            fix=GoLiveFix(kind="action", label=f"Run what {target} serves")
            if deps
            else GoLiveFix(kind="open", label="Publish it", to="publish:api"),
        )
    return GoLiveCheck(id="trigger", title=title, status="ok", why=f"Starts on {words}.")


# ---------------------------------------------------------------------------------------------- the list ---
async def checklist(
    s: AsyncSession,
    settings: Settings,
    row: WorkflowRow,
    wf: Workflow,
    diagnostics: list[Diagnostic],
    health: Health,
    email: str | None,
    trigger_warnings: Callable[[Trigger], Awaitable[list[str]]],
    caller: approver_notices.Caller | None = None,
) -> GoLiveOut:
    """The checklist of the workflow's draft `wf` (its row `row`, validated: `diagnostics`)."""
    doc = wf.model_dump(mode="json")
    project = await s.get(Project, row.project_id)
    default = ((project.settings or {}) if project else {}).get("default_model")
    default = default if isinstance(default, dict) and default.get("model") else None
    triggers = list((await s.scalars(select(Trigger).where(Trigger.workflow_id == row.id))).all())
    runs = await _last_runs(s, row.id)
    deps = await _deployments(s, row.id)
    reach = await _reach(s, deps)
    where = ((wf.metadata or {}).get("recipe") or {}).get("share")
    where = where if isinstance(where, str) else None
    apps = await _apps(s, project, wf, doc, triggers, deps) if project else None
    checks = [
        await _model(doc, default, health),
        await _connections(s, row, doc, triggers, settings),
        *([apps] if apps else []),
        _sample(runs),
        await _tests(s, row.id),
        _approvals(wf, doc, diagnostics),
        await _approvers_told(s, project, doc, settings, caller),
        _ai_notice(doc, diagnostics, reach, where),
        await _spending(s, wf, row, settings),
        await _alerts(s, row.id, settings, email),
        await _published(s, row, deps, default),
    ]
    if where and (shared := _share(where, reach)) is not None:
        checks.append(shared)
    rule = await draft_triggers.rule(s, row.project_id, row.id)
    checks.append(await _trigger(triggers, deps, where, trigger_warnings, rule))
    applies = [c for c in checks if c.status != "skip"]
    return GoLiveOut(
        workflow_id=row.id,
        ready=not any(c.status == "todo" for c in checks),
        done=sum(c.status == "ok" for c in applies),
        total=len(applies),
        checks=checks,
    )


# ------------------------------------------------------------------------------------------------- fixes ---
async def turn_on_triggers(s: AsyncSession, wf_id: str, may_change: Callable[[str], None] | None = None) -> int:
    """The workflow's switched-off triggers on; those without a deployment run the newest published version from
    now on, when there is one (never the draft behind people's backs). While some that are on run the draft, those are
    bound to the published version instead, and the rest left as they are. `may_change` refuses an environment the
    caller's token is not for (api/confined.py), before anything changes."""
    deps = await _deployments(s, wf_id)
    target = next((d for d in deps if d.environment == "prod"), deps[0] if deps else None)
    every = (await s.scalars(select(Trigger).where(Trigger.workflow_id == wf_id))).all()
    # those on that run the draft are bound to the published version, and nothing else is switched on with them (N1)
    triggers = [t for t in every if t.enabled and t.deployment_id is None and target is not None]
    triggers = triggers or [t for t in every if not t.enabled]
    if not triggers:
        raise InvalidInput("its triggers are on already")
    if target is None and any(t.deployment_id is None for t in triggers):
        project_id = await s.scalar(select(WorkflowRow.project_id).where(WorkflowRow.id == wf_id))
        await draft_triggers.refuse_new(s, project_id or "", wf_id)
    if may_change is not None:
        runs = {t.deployment_id or (target.id if target else "") for t in triggers}
        for environment in (await s.scalars(select(Deployment.environment).where(Deployment.id.in_(runs)))).all():
            may_change(environment)
    for t in triggers:
        t.enabled = True
        if t.deployment_id is None and target is not None:
            t.deployment_id = target.id
    await s.commit()
    return len(triggers)


async def good_run(s: AsyncSession, wf_id: str) -> str:
    """The id of the newest recorded run that worked (what "save as a test" saves)."""
    found = await _recorded(s, wf_id)
    if found is None:
        raise InvalidInput("no recorded run worked yet: run the sample first")
    return found
