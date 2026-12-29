"""The Go-live checklist (HELP-8): what is left before a workflow does its job on its own, each item with why and a
fix, at the top of the Publish drawer and for the Copilot (`go_live_check`).

Each check is `ok`, `todo` (in the way of going live), `warn` (worth a look) or `skip` (does not apply). A fix is one
of three kinds:

- `action`: the server does it in one click (`POST /v1/workflows/{id}/go-live/{check}/fix`): turn on the triggers
  (pointed at the published version), send failure alerts to me, save the last good run as a test, tell the people who
  approve (services/approver_notices.py);
- `edit`: a change of the workflow the editor makes as an ordinary edit (undo works), e.g. a daily spending limit;
- `open`: where to do it: an app page (`/settings/models`), a tab of the Publish drawer (`publish:<tab>`, with the
  section to open in it: `publish:share:website`), the Run tab
  (`run`), the saved tests (`tests`) or a step (`node:<id>`).

Nothing here starts a run or sends anything; the model check asks whether the model answers as the Run tab does
(a cached look at the provider's key or the model server, never a model call).

Its words are messages (`golive.*` in agentcanvas/i18n/messages), in the reader's language. What it quotes stays as
it was written: a run's error, a step's or connection's name, why an app trigger stopped.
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

from agentcanvas import i18n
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
SWITCHED_OFF = "switched off:"  # how services/app_triggers.py marks a trigger it stopped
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


class Say:
    """The checklist's words in one language: the messages `golive.*` (agentcanvas/i18n)."""

    def __init__(self, locale: str = "en"):
        self.locale = locale

    def __call__(self, key: str, /, **values: Any) -> str:
        told = {k: i18n.tell(v, self.locale) if isinstance(v, str) else v for k, v in values.items()}
        return i18n.t(f"golive.{key}", self.locale, **told)

    def check(
        self, id: str, status: Status, reason: str, fix: GoLiveFix | None = None, /, **values: Any
    ) -> GoLiveCheck:
        """A check: its title is `golive.<id>.title`, its reason the message `golive.<id>.<reason>`."""
        title = self(f"{id}.title", **values)
        return GoLiveCheck(id=id, title=title, status=status, why=self(f"{id}.{reason}", **values), fix=fix)

    def open(self, label: str, to: str) -> GoLiveFix:
        return GoLiveFix(kind="open", label=self(f"fix.{label}"), to=to)

    def every(self, names: list[str]) -> str:
        """Names in a sentence: "a", "a and b", "a, b and c"."""
        names = list(dict.fromkeys(names))
        return names[0] if len(names) == 1 else self("and", some=", ".join(names[:-1]), last=names[-1])

    def quoted(self, names: list[str]) -> str:
        return self.every([self("quoted", name=n) for n in dict.fromkeys(names)])


# ------------------------------------------------------------------------------------------------- checks ---
async def _model(say: Say, doc: dict[str, Any], default: dict[str, Any] | None, health: Health) -> GoLiveCheck:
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
        return say.check("model", "skip", "none")
    bad, unsure = [], []
    for (model, base), own in seen.items():
        h = await health(model, base, own)
        if h.status == "ready":
            continue
        (unsure if h.status == "unknown" else bad).append((model, h))
    if bad:
        to = "/settings/secrets" if any("Secrets" in h.detail for _, h in bad) else "/settings/models"
        return say.check("model", "todo", "found", say.open("model", to), what=_health_words(say, bad))
    if unsure:
        return say.check("model", "warn", "found", say.open("modelCheck", "/settings/models"),
                         what=_health_words(say, unsure))  # fmt: skip
    return say.check("model", "ok", "ok", n=len(seen))


def _health_words(say: Say, found: list[tuple[str, Any]]) -> str:
    return "; ".join(f"{model}: {i18n.tell(h.detail, say.locale)}" for model, h in found)


async def _connections(
    s: AsyncSession, say: Say, row: WorkflowRow, doc: dict[str, Any], triggers: list[Trigger], settings: Settings
) -> GoLiveCheck:
    names = {
        str(n["config"]["connection"])
        for n in _walk(doc.get("nodes"))
        if str(n["type"]).startswith("action.") and n["config"].get("connection")
    }
    mails = [n for n in _walk(doc.get("nodes")) if n["type"] == "action.email" and not n["config"].get("connection")]
    ids = {str(t.config["connection_id"]) for t in triggers if t.kind == "email" and t.config.get("connection_id")}
    if not names and not ids and not mails:
        return say.check("connections", "skip", "none")
    rows = (await s.scalars(select(Connection).where(Connection.project_id == row.project_id))).all()
    by_name: dict[str, list[Connection]] = {}
    for c in rows:
        by_name.setdefault(c.name, []).append(c)
    used = [c for n in names for c in by_name.get(n, [])] + [c for c in rows if c.id in ids]
    missing = sorted(n for n in names if n not in by_name) + (
        [say("connections.mailbox")] if ids - {c.id for c in rows} else []
    )
    open_ = say.open("connections", "/settings/action-connections")
    if missing:
        return say.check("connections", "todo", "missing", open_, names=", ".join(missing))
    if mails and not notifier.smtp_ready(settings):
        step = say.open("step", f"node:{mails[0]['id']}")
        return say.check("connections", "todo", "noMail", step, step=_label(mails[0]))
    failed = [c.name for c in used if c.status == "failed"]
    if failed:
        return say.check("connections", "todo", "failed", open_, names=", ".join(sorted(set(failed))))
    untested = sorted({c.name for c in used if c.status != "ok"})
    if untested:
        return say.check("connections", "warn", "untested", open_, names=", ".join(untested))
    n = len({c.id for c in used})
    return say.check("connections", "ok", "ok", n=n) if n else say.check("connections", "ok", "serverMail")


def _app_blocks(doc: dict[str, Any], top: Workflow) -> list[tuple[dict[str, Any], str | None]]:
    """Every business app block switched on, with the editor command that lets it choose its account by itself (None
    for one inside a group of steps: it is changed there)."""
    ids = {n.id for n in top.nodes} | {r.id for r in top.resources}
    found = [n for n in _walk([doc.get("nodes"), doc.get("resources")]) if n["type"] in APP_BLOCKS]
    return [(n, n["id"] if n["id"] in ids else None) for n in found if not n.get("disabled")]


async def _apps(
    s: AsyncSession, say: Say, project: Project, wf: Workflow, doc: dict[str, Any], triggers: list[Trigger],
    deps: list[Deployment],
) -> GoLiveCheck | None:  # fmt: skip
    """The business apps it uses: with whose account each block acts when nobody starts the run (a schedule, a
    trigger, a published workflow called by another program), and whether that account is there. None: it uses none."""
    used = _app_blocks(doc, wf)
    reads = [t for t in triggers if t.kind == "app"]
    if not used and not reads:
        return None

    def app(node: dict[str, Any]) -> str:
        return str(node["config"].get("connector") or "")

    org_id = project.org_id
    named_by: dict[str, list[str | None]] = {}  # the connections its steps and triggers name, by app
    for cid, config in [*((app(n), n["config"]) for n, _ in used),
                        *((str(t.config.get("connector") or ""), t.config) for t in reads)]:  # fmt: skip
        if cid:
            named_by.setdefault(cid, []).append(blocks.connection_of(config))
    states = await app_states.states(s, org_id, named_by, project_id=project.id, names=named_by)

    personal = [(n, top) for n, top in used if blocks.unattended_problem(n["config"], "active") == "starter"]
    if personal:
        n = personal[0][0]
        apps = list(dict.fromkeys(states[app(x)].title if app(x) in states else app(x) for x, _ in personal))
        if any(where is None for _, where in personal):
            fix = say.open("step", f"node:{n['id']}")
        else:
            edits = [
                {"op": "UpdateNode" if x["type"] == blocks.STEP else "UpdateResource", "id": where,
                 "patch": {"config": {"identity": "auto"}}}
                for x, where in personal
            ]  # fmt: skip
            fix = GoLiveFix(
                kind="edit", label=say("fix.useOrg"),
                edit=edits[0] if len(edits) == 1 else {"commands": edits},
            )  # fmt: skip
        return say.check(
            "apps", "todo" if triggers or deps else "warn", "starter", fix, n=len(personal),
            steps=say.quoted([_label(x) for x, _ in personal]), apps=say.every(apps),
            triggers="yes" if triggers else "no",
        )  # fmt: skip
    broken = [a for a in states.values() if a.problem is not None]
    if broken:
        ask = app_states.asking(await app_states.who_to_ask(s, org_id))
        why = " ".join(i18n.tell(a.why, say.locale) for a in broken)
        then = say("apps.another") if broken[0].problem == "gone" else ask
        return say.check("apps", "todo", "broken", say.open("connectors", "/settings/connectors"), why=why, then=then)
    asleep = [t for t in reads if not t.enabled and (t.last_error or "").startswith(SWITCHED_OFF)]
    if asleep:  # its connection failed and works again: the trigger waits for a person
        said = (asleep[0].last_error or "").removeprefix(SWITCHED_OFF).strip()
        return say.check("apps", "warn", "asleep", say.open("triggers", "publish:triggers"), why=said)
    mine = any(blocks.identity_of(n["config"]) == "auto" for n, _ in used)
    return say.check("apps", "ok", "okYours" if mine else "ok", apps=say.every([a.title for a in states.values()]))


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


def _sample(say: Say, runs: list[Run]) -> GoLiveCheck:
    run_it = say.open("run", "run")
    if not runs:
        return say.check("sample_run", "todo", "never", run_it)
    last = runs[0]
    when = i18n.when(last.started_at, say.locale) if isinstance(last.started_at, datetime) else say("recently")
    if last.status in GOOD_RUN:
        return say.check("sample_run", "ok", "paused" if last.status == "interrupted" else "ok", when=when)
    error = re.sub(r"\s+", " ", last.error or last.status)[:200]
    return say.check("sample_run", "todo", "failed", run_it, when=when, error=error)


async def _tests(s: AsyncSession, say: Say, wf_id: str) -> GoLiveCheck:
    cases = (await s.scalars(select(TestCase).where(TestCase.workflow_id == wf_id))).all()
    if not cases:
        save = await _recorded(s, wf_id)
        fix = GoLiveFix(kind="action", label=say("fix.saveTest")) if save else say.open("tests", "tests")
        return say.check("tests", "todo", "none", fix)
    failed = [c.name for c in cases if (c.last_result or {}).get("passed") is False]
    if failed:
        return say.check("tests", "warn", "failed", say.open("tests", "tests"), names=", ".join(failed[:3]))
    return say.check("tests", "ok", "ok", n=len(cases))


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


def _approvals(say: Say, wf: Workflow, doc: dict[str, Any], diagnostics: list[Diagnostic]) -> GoLiveCheck:
    acting = [n for n in _walk(doc.get("nodes")) if _acts(n)]
    if not acting:
        return say.check("approvals", "skip", "none")
    ignored = next((d for d in diagnostics if d.code == "E135"), None)
    if ignored and (node := next((n for n in acting if n.get("id") == ignored.node_id), None)):
        return say.check("approvals", "todo", "ignored", say.open("step", f"node:{node['id']}"), step=_label(node))
    w130 = [d for d in diagnostics if d.code == "W130"]
    if w130:
        node = next((n for n in acting if n.get("id") == w130[0].node_id), None)
        if node is None:
            return say.check("approvals", "todo", "somewhere")
        return say.check("approvals", "todo", "unread", say.open("step", f"node:{node['id']}"), step=_label(node))
    if unread := _unread(wf, doc):
        step, app = say.open("step", f"node:{unread['id']}"), str(unread["config"].get("connector"))
        return say.check("approvals", "warn", "unreadApp", step, step=_label(unread), app=app)
    return say.check("approvals", "ok", "ok", n=len(acting))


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


async def _spending(s: AsyncSession, say: Say, wf: Workflow, row: WorkflowRow, settings: Settings) -> GoLiveCheck:
    if usd_budget(wf):
        return say.check("spend_cap", "ok", "own")
    project = await s.get(Project, row.project_id)
    if spend_caps.project_caps(project.settings if project else None):
        return say.check("spend_cap", "ok", "project")
    org = await s.get(Organization, project.org_id) if project else None
    eff = org_settings.effective(settings, org.settings if org else None)
    if any(float(eff.get(k) or 0) > 0 for k in spend_caps.CAP_FIELDS):
        return say.check("spend_cap", "ok", "org")
    b = wf.settings.budget.model_dump(exclude_none=True) if wf.settings.budget else {}
    edit = {"op": "UpdateSettings", "patch": {"budget": {**b, "daily_max_cost_usd": DAILY_LIMIT_USD}}}
    fix = GoLiveFix(kind="edit", label=say("fix.limit", usd=f"{DAILY_LIMIT_USD:g}"), edit=edit)
    return say.check("spend_cap", "todo", "none", fix)


async def _alerts(s: AsyncSession, say: Say, wf_id: str, settings: Settings, email: str | None) -> GoLiveCheck:
    rules = (await s.scalars(select(RunNotifyRule).where(RunNotifyRule.workflow_id == wf_id))).all()
    on = [r for r in rules if r.enabled and "failure" in (r.events or [])]
    if on:
        return say.check("alerts", "ok", "ok", to=on[0].target_hint or on[0].channel)
    if notifier.smtp_ready(settings) and email:
        fix = GoLiveFix(kind="action", label=say("fix.alertMe", email=email))
    else:
        fix = say.open("alert", "publish:notify")
    return say.check("alerts", "todo", "none", fix)


async def _deployments(s: AsyncSession, wf_id: str) -> list[Deployment]:
    q = select(Deployment).where(Deployment.workflow_id == wf_id, Deployment.active.is_(True))
    return list((await s.scalars(q.order_by(Deployment.created_at.desc()))).all())


async def _published(
    s: AsyncSession, say: Say, row: WorkflowRow, deps: list[Deployment], default: dict[str, Any] | None = None
) -> GoLiveCheck:
    """`default`: the project's model."""
    open_ = say.open("publish", "publish:api")
    if not deps:
        return say.check("published", "todo", "none", open_)
    ver = await s.get(WorkflowVersion, deps[0].version_id)
    live_code = await version_code.live_code_of(s, [d.version_id for d in deps])
    where = ", ".join(sorted({d.environment for d in deps}))
    if ver is not None and ver.ir_hash != row.ir_hash:
        return say.check("published", "warn", "changed", open_, where=where, version=ver.semver)
    again = say.open("publishAgain", "publish:api")
    live_model = await version_model.live_model_of(s, [d.version_id for d in deps])
    if live_model:
        unpinned = ", ".join(sorted({d.environment for d in deps if d.version_id in live_model}))
        reason = "liveBoth" if live_code else "liveModel"
        return say.check("published", "warn", reason, again, where=where, unpinned=unpinned)
    if live_code:
        unpinned = ", ".join(sorted({d.environment for d in deps if d.version_id in live_code}))
        return say.check("published", "warn", "liveCode", again, where=where, unpinned=unpinned)
    kept = version_model.other_model(ver, default)
    if ver is not None and kept is not None:
        return say.check("published", "warn", "otherModel", again, where=where, version=ver.semver, model=kept)
    return say.check("published", "ok", "ok", where=where)


SHARES = ("website", "slack", "teams", "app")  # golive.share.title.* and golive.share.thing.*


async def _reach(s: AsyncSession, deps: list[Deployment]) -> dict[str, bool]:
    ids = [d.id for d in deps]
    if not ids:
        return {k: False for k in SHARES}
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


def _share(say: Say, where: str, reach: dict[str, bool], published: bool) -> GoLiveCheck | None:
    if where not in SHARES:
        return None
    if reach.get(where):
        return say.check("share", "ok", "ok", where=where)
    fix = GoLiveFix(kind="open", label=say("fix.share", where=where), to=f"publish:share:{where}")
    return say.check("share", "todo", "none" if published else "unpublished", fix, where=where)


def _ai_notice(
    say: Say,
    wf: Workflow,
    doc: dict[str, Any],
    diagnostics: list[Diagnostic],
    reach: dict[str, bool],
    where: str | None,
) -> GoLiveCheck:
    if any(d.code in ("W130", "E135") for d in diagnostics) or _unread(wf, doc):
        return say.check("ai_notice", "warn", "unread")
    if where in SHARES or any(reach.values()):
        return say.check("ai_notice", "ok", "pages")
    steps = list(_walk(doc.get("nodes")))
    if any(_acts(n) for n in steps):
        asks = any(n.get("type") == "core.approval" or (n.get("config") or {}).get("approve") for n in steps)
        # beside "No step waits for a person", "a person approves" was said of a workflow that sends fixed text only
        return say.check("ai_notice", "ok", "approved" if asks else "fixed")
    return say.check("ai_notice", "skip", "none")


TRIGGER_KINDS = ("email", "form", "cron", "webhook", "app")  # golive.trigger.by.*


async def _trigger(
    say: Say,
    triggers: list[Trigger],
    deps: list[Deployment],
    where: str | None,
    warnings: Callable[[Trigger], Awaitable[list[str]]],
    rule: draft_triggers.DraftRule,
) -> GoLiveCheck:
    if not triggers:
        if where in SHARES:
            return say.check("trigger", "ok", "asking")
        return say.check("trigger", "warn", "none", say.open("addTrigger", "publish:triggers"))
    on = [t for t in triggers if t.enabled]
    problems = [w for t in on for w in await warnings(t)]
    if problems:
        return say.check("trigger", "todo", "problem", say.open("triggers", "publish:triggers"), why=problems[0])
    if not on:
        label = say("fix.turnOn", n=len(triggers), what="published" if deps else "draft")
        return say.check("trigger", "todo", "off", GoLiveFix(kind="action", label=label), n=len(triggers))
    kinds = dict.fromkeys(say(f"trigger.by.{t.kind}") if t.kind in TRIGGER_KINDS else t.kind for t in on)
    words = ", ".join(kinds)
    if any(t.deployment_id is None for t in on) and (deps or rule.needs_environment):
        target = next((d.environment for d in deps if d.environment == "prod"), deps[0].environment if deps else "")
        fix = (
            GoLiveFix(kind="action", label=say("fix.runServed", environment=target)) if deps
            else say.open("publish", "publish:api")
        )  # fmt: skip
        if rule.needs_environment:
            return say.check("trigger", "todo", "pastRules", fix, words=words, why=rule.why or "")
        return say.check("trigger", "warn", "draft", fix, words=words)
    return say.check("trigger", "ok", "ok", words=words)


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
    say = Say(caller.locale if caller else "en")
    apps = await _apps(s, say, project, wf, doc, triggers, deps) if project else None
    checks = [
        await _model(say, doc, default, health),
        await _connections(s, say, row, doc, triggers, settings),
        *([apps] if apps else []),
        _sample(say, runs),
        await _tests(s, say, row.id),
        _approvals(say, wf, doc, diagnostics),
        await _approvers_told(s, project, doc, settings, caller),
        _ai_notice(say, wf, doc, diagnostics, reach, where),
        await _spending(s, say, wf, row, settings),
        await _alerts(s, say, row.id, settings, email),
        await _published(s, say, row, deps, default),
    ]
    if where and (shared := _share(say, where, reach, bool(deps))) is not None:
        checks.append(shared)
    rule = await draft_triggers.rule(s, row.project_id, row.id)
    checks.append(await _trigger(say, triggers, deps, where, trigger_warnings, rule))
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
        raise InvalidInput(i18n.said("golive.refused.on"))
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
        raise InvalidInput(i18n.said("golive.refused.noRun"))
    return found
