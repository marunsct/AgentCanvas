"""Triggers that run the draft (N1 of the 2026-12-25 re-review): past every gate, approval and environment policy.

A trigger bound to an environment runs what was released there. One bound to nothing runs the draft: whatever a
builder saved last, against the real connectors, with no version, release gate, approval or rollout, and with the
policies and guards of an environment left out. So:

- **a new trigger names an environment** where the project has release rules: an environment rule that asks for
  approvals or for promoted versions, or a release gate on one of its workflows. Switching on a trigger that is off
  counts as new;
- an organisation may go further with `draft_triggers` (services/org_settings.py): `no_new` asks it of every new
  trigger, `never` also stops the ones that run the draft already (their runs are refused, and say why);
- triggers that ran the draft before a rule existed keep running it (unless `never`) and are shown as such: in the
  workflow's triggers, on the Go-live list and on the Policies page (`listed`), each with one click to bind it.

A trigger switched off may be made without an environment (a wizard's, a template's): the Go-live list binds it to the
published version when it switches it on.

An event handler's `start_workflow` (services/events.py) takes an `environment` too, and without one follows the same
rules. A handler is code, not a row that is made once: one that started a draft before a rule asked for an
environment is kept by the hash of its file (`Project.draft_handlers`), so it goes on until someone changes it; a new
or changed one is refused, and the event's log says why.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.db.models import (
    Deployment,
    EnvironmentRule,
    Organization,
    Project,
    ReleaseGate,
    Trigger,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.errors import InvalidInput
from agentcanvas.services import org_settings

SETTING = "draft_triggers"
UNLESS_RULES, NO_NEW, NEVER = org_settings.FLOORS[SETTING]


@dataclass(frozen=True)
class Served:
    environment: str
    deployment_id: str
    semver: str


@dataclass(frozen=True)
class DraftRule:
    """Whether a trigger of a workflow may run its draft, and what it can be bound to."""

    level: str = UNLESS_RULES  # the organisation's `draft_triggers`, as it applies
    reasons: list[str] = field(default_factory=list)  # why a new trigger must name an environment ([]: it need not)
    environments: list[Served] = field(default_factory=list)  # the environments that serve the workflow now

    @property
    def needs_environment(self) -> bool:
        return bool(self.reasons)

    @property
    def why(self) -> str | None:
        """The reasons in one line (`i18n.tell` says it in another language)."""
        both: str | None = None
        for r in self.reasons:
            both = r if both is None else i18n.said("draftRule.and", a=both, b=r)
        return both

    def refusal(self) -> InvalidInput:
        served = [e.environment for e in self.environments]
        why = self.why or ""
        if served:
            return InvalidInput(i18n.said("draftRule.refused", why=why, served=", ".join(served)), environments=served)
        return InvalidInput(i18n.said("draftRule.refusedUnpublished", why=why), environments=served)


def level_of(own: dict[str, Any] | None) -> str:
    """The organisation's `draft_triggers`, never below the server's."""
    from agentcanvas.services import projects

    server = getattr(projects.CURRENT, "settings", None)
    if server is None:  # no server around (a script, a unit test): the organisation's own choice
        mine = (own or {}).get(SETTING)
        return mine if mine in org_settings.FLOORS[SETTING] else UNLESS_RULES
    return org_settings.floor_level(server, SETTING, own)


async def served(s: AsyncSession, wf_id: str) -> list[Served]:
    """The environments that serve a workflow now, prod first."""
    q = (
        select(Deployment.environment, Deployment.id, WorkflowVersion.semver)
        .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
        .where(Deployment.workflow_id == wf_id, Deployment.active)
        .order_by(Deployment.environment)
    )
    found = [Served(e, d, v) for e, d, v in (await s.execute(q)).all()]
    return sorted(found, key=lambda x: (x.environment != "prod", x.environment))


async def level_for(s: AsyncSession, project_id: str) -> str:
    own = await s.scalar(
        select(Organization.settings).join(Project, Project.org_id == Organization.id).where(Project.id == project_id)
    )
    return level_of(own)


async def rule(s: AsyncSession, project_id: str, wf_id: str | None = None) -> DraftRule:
    """What holds for the triggers of the project (and of its workflow `wf_id`, for the environments it has)."""
    level = await level_for(s, project_id)
    reasons = {
        UNLESS_RULES: [],
        NO_NEW: [i18n.said("draftRule.noNew")],
        NEVER: [i18n.said("draftRule.never")],
    }[level]
    rules = await s.scalars(
        select(EnvironmentRule)
        .join(Project, Project.org_id == EnvironmentRule.org_id)
        .where(
            Project.id == project_id,
            or_(
                EnvironmentRule.required_approvals > 0, EnvironmentRule.must_come_from.is_not(None),
                EnvironmentRule.direct_publish.is_(False),
            ),
        )
        .order_by(EnvironmentRule.environment)
    )  # fmt: skip
    for r in rules.all():
        key = "draftRule.approval" if r.required_approvals else "draftRule.promoted"
        reasons.append(i18n.said(key, environment=r.environment))
    gated = await s.scalars(
        select(ReleaseGate.environment)
        .join(WorkflowRow, WorkflowRow.id == ReleaseGate.workflow_id)
        .where(WorkflowRow.project_id == project_id)
        .distinct()
        .order_by(ReleaseGate.environment)
    )
    reasons += [i18n.said("draftRule.gate", environment=env) for env in gated.all()]
    return DraftRule(level, reasons, await served(s, wf_id) if wf_id else [])


async def refuse_new(s: AsyncSession, project_id: str, wf_id: str) -> None:
    """Refuse a trigger that would start running the draft where it must name an environment (422)."""
    found = await rule(s, project_id, wf_id)
    if found.needs_environment:
        raise found.refusal()


async def note_handlers(s: AsyncSession, project_id: str, handlers: dict[str, str]) -> None:
    """Note a project's handlers ({handler: hash of its file}) as they are, once: those of a project from before
    `draft_handlers` was kept go on starting drafts."""
    p = await s.get(Project, project_id, with_for_update=True)
    if p is not None and p.draft_handlers is None:
        p.draft_handlers = handlers
        await s.commit()


async def refuse_handler(
    s: AsyncSession, project_id: str, wf_id: str, name: str, handler: str | None, digest: str | None
) -> None:
    """Refuse an event handler's run of the draft of `wf_id` where a trigger would have to name an environment (422),
    unless the handler, as its file reads now, started drafts before that was asked."""
    what = f"start_workflow('{name}')"
    await refuse_run(s, project_id, what)
    p = await s.get(Project, project_id)
    kept = p is not None and handler and digest and (p.draft_handlers or {}).get(handler) == digest
    found = await rule(s, project_id, wf_id)
    if found.needs_environment and not kept:
        served = [e.environment for e in found.environments]
        then = f'add environment="{served[0]}"' if served else "publish the workflow first, then name where it runs"
        raise InvalidInput(f"{what} names the environment it runs here ({found.why}): {then}", environments=served)
    if not found.needs_environment and not kept and handler and digest:
        p = await s.get(Project, project_id, with_for_update=True, populate_existing=True)
        if p is not None:
            p.draft_handlers = {**(p.draft_handlers or {}), handler: digest}
            await s.commit()


async def refuse_run(s: AsyncSession, project_id: str, what: str = "this trigger") -> None:
    """Refuse a run of the draft nobody at a screen started, where the organisation allows none (422)."""
    if await level_for(s, project_id) == NEVER:
        raise InvalidInput(f"your organisation lets no trigger run a draft: {what} names no environment")


async def bind(s: AsyncSession, wf_id: str, environment: str) -> Deployment:
    """The deployment a trigger that names `environment` runs."""
    dep = await s.scalar(
        select(Deployment).where(
            Deployment.workflow_id == wf_id, Deployment.environment == environment, Deployment.active
        )
    )
    if dep is None:
        raise InvalidInput(i18n.said("draftRule.notServed", environment=environment))
    return dep


@dataclass(frozen=True)
class Listed:
    trigger: Trigger
    workflow_id: str
    workflow_name: str
    project_id: str
    project_name: str
    environments: list[Served]


async def listed(s: AsyncSession, org_id: str, project_filter: Any, limit: int = 500) -> list[Listed]:
    """The organisation's triggers that run a draft, in the projects the caller sees: those switched on first."""
    q = (
        select(Trigger, WorkflowRow.id, WorkflowRow.name, Project.id, Project.name)
        .join(WorkflowRow, WorkflowRow.id == Trigger.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Project.org_id == org_id, project_filter, Trigger.deployment_id.is_(None))
        .order_by(Trigger.enabled.desc(), Project.name, WorkflowRow.name, Trigger.id)
        .limit(limit)
    )
    rows = (await s.execute(q)).all()
    where = {wf_id: await served(s, wf_id) for wf_id in {r[1] for r in rows}}
    return [Listed(t, wf_id, name, pid, pname, where[wf_id]) for t, wf_id, name, pid, pname in rows]
