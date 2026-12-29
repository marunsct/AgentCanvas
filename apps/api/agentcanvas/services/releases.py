"""Releases (DEV-1, AIQ-04): promote a tested version between environments, roll back by repointing, the release
history, and the rules that say what it takes to release into an environment.

A deployment serves one pinned version per (workflow, environment). It changes in three ways, each one row of its
history (`DeploymentRelease`):

- **publish**: the draft is checked, pinned as a version and served (`api/v1/deployments.publish`);
- **promote**: a version another environment serves (or any version, by id or semver) is checked against the target
  environment and served there unchanged: the same version id, so what staging tested is exactly what prod runs;
- **rollback**: the deployment goes back to a version it served before (by default the release before the current
  one, skipping versions that were rolled back from). It needs no new approval: the version was released there
  before. Only the quick checks run (validation, policies, secrets): a rollback is for when something is wrong now.
  Where a rule or a release gate protects the environment it reaches only a version served there lately (N8:
  `ROLLBACK_VERSIONS`, `ROLLBACK_DAYS`); an older one is promoted, past the gate and the approvers.

An organisation's admin may set a rule per environment (`EnvironmentRule`, Settings > Organisation > Environments):

- `required_approvals`: people other than the requester who must approve a publish or promotion first. The release
  then waits as a `ReleaseRequest` that pins the version and keeps the evidence the approvers decide on (what changed
  against the live version, the checklist, the release gate's result, the latest red-team run, any override), taken
  when it was asked. Approving it enough times releases exactly that version; the quick checks run again first, and
  an environment whose live version changed meanwhile closes the request (ask again: its evidence is stale);
- `approver_roles`: project roles that may approve besides admins (organisation or project admins always may);
- `allow_self`: whether the requester counts as an approver (off: four eyes);
- `must_come_from`: versions come only by promotion from that environment (publishing the draft is refused);
- `direct_publish`: off: the draft is never published there, only promoted, and only a version that some environment
  of the workflow has served (N8: saving the draft as a version and promoting it by number was a way around);
- `request_ttl_hours`: a request nobody decides in time expires.

No rule (the default) keeps publishing exactly as before. A request keeps the rule as it was when it was asked.
Approving needs a real sign-in (not an API token), so a leaked token cannot approve its own release.

Service API: `check()` (the checklist against any workflow IR and environment), `ReleaseService.require()` (the rule
allows this kind of release), `request()`, `approve()`, `reject()`, `withdraw()`, `promote()`, `rollback()`,
`history()`. Later work (staged rollout, custom roles' `deployment.approve`) builds on these.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import (
    AppUser,
    Deployment,
    DeploymentRelease,
    DeploymentRollout,
    EnvironmentRule,
    Organization,
    Project,
    ReleaseGate,
    ReleaseRequest,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.ir.contract import breaking_changes, contract
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.services import incidents, outbound, system_record, version_model
from agentcanvas.services.deployments import Check, DeploymentService
from agentcanvas.services.rollout import RolloutRules
from agentcanvas.services.system_record import ExperimentEvidence
from agentcanvas.services.triggers import sign
from agentcanvas.services.versions import VersionService
from agentcanvas.services.workflows import project_default_model
from agentcanvas.validation.policies import CODES as POLICY_CODES
from agentcanvas.workspace.changes import CodeChanges

log = get_logger(__name__)
COMPLETE = "complete_high_risk_records"  # the organisation setting `record_check` reads

ROLES = ("reviewer", "builder", "admin")  # who a rule may name as approvers (admins always approve)
DEFAULT_TTL_HOURS = 168
HISTORY = 50  # releases a history shows
# how far back a rollback goes where a rule or a gate protects the environment: the versions it served last, and any
# it stopped serving within so many days
ROLLBACK_VERSIONS = 5
ROLLBACK_DAYS = 30
ENV_PATTERN = r"^[a-z][a-z0-9-]{0,30}$"


# --------------------------------------------------------------------------------------------- the rules ----
class ReleaseRule(BaseModel):
    """What it takes to release into an environment. The defaults are what an environment without a rule does."""

    environment: str = Field(pattern=ENV_PATTERN)
    required_approvals: int = Field(
        default=0, ge=0, le=5, description="people other than the requester who must approve a release (0: none)"
    )
    approver_roles: list[Literal["reviewer", "builder", "admin"]] = Field(
        default_factory=list, description="project roles that may approve besides admins, who always may"
    )
    allow_self: bool = Field(default=False, description="the requester may approve their own release")
    must_come_from: str | None = Field(default=None, pattern=ENV_PATTERN,
        description="versions come only by promotion from this environment; publishing the draft is refused",
    )  # fmt: skip
    direct_publish: bool = Field(
        default=True,
        description="false: the draft is never published here, only promoted, and only a version that an environment "
        "of the workflow has served",
    )
    request_ttl_hours: int = Field(default=DEFAULT_TTL_HOURS, ge=1, le=720, description="a request expires after this")
    configured: bool = Field(default=False, description="an admin set this rule (false: the defaults)")
    updated_by: str | None = None
    updated_at: datetime | None = None

    @property
    def needs_approval(self) -> bool:
        return self.required_approvals > 0

    @property
    def takes_draft(self) -> bool:
        return self.direct_publish and self.must_come_from is None

    def approvers_text(self) -> str:
        roles = [r for r in ROLES if r == "admin" or r in self.approver_roles]
        return ", ".join(f"{r}s" for r in roles)


def _rule(row: EnvironmentRule | None, environment: str) -> ReleaseRule:
    if row is None:
        return ReleaseRule(environment=environment)
    return ReleaseRule(
        environment=row.environment, required_approvals=row.required_approvals,
        approver_roles=[r for r in row.approver_roles or [] if r in ROLES], allow_self=row.allow_self,
        must_come_from=row.must_come_from, direct_publish=row.direct_publish, request_ttl_hours=row.request_ttl_hours,
        configured=True, updated_by=row.updated_by, updated_at=row.updated_at,
    )  # fmt: skip


# ----------------------------------------------------------------------------------------- the checklist ----
@dataclass
class Checker:
    """What the checklist needs from the running server; the API builds it (api/v1/deployments.checker)."""

    workflows: Any  # WorkflowService: validation with the organisation's policies for an environment
    secrets: Callable[[str], set[str]]  # environment -> the project's secret names there (every environment's too)
    demo: bool  # every model answers on this server: none needs a key
    run_tests: Callable[[Workflow], Awaitable[list[Any]]]  # the workflow's test cases against an IR
    evaluate: Callable[[ReleaseGate, Workflow, tuple[Workflow, str, str] | None, str | None], Awaitable[Check]]
    # environment -> the names of `secrets` missing there because they are set but cannot be read just now
    unread: Callable[[str], frozenset[str]] = lambda _environment: frozenset()
    # environment -> the project's variable names there (DEV-2); None: no variables
    variables: Callable[[str], set[str]] | None = None
    # (workflow, version id, commit) -> a block in which everything loads that version's workspace files (or the
    # commit's, for a version not saved yet); None: the live ones (services/version_code.py)
    code: Callable[[Workflow, str | None, str | None], AbstractAsyncContextManager[None]] | None = None
    # (the live version, the version to release) -> the workspace files that differ (services/version_code.py)
    compare: Callable[[WorkflowVersion, WorkflowVersion], Awaitable[CodeChanges | None]] | None = None


@dataclass
class Checked:
    checks: list[Check]
    overridden: dict[str, Any] | None = None  # an admin released over a failed release gate: the audit's details
    evaluated: bool = False  # the release gate ran (it held no database connection meanwhile)
    gate_id: str | None = None  # the release gate that ran
    compare: Callable[[WorkflowVersion, WorkflowVersion], Awaitable[CodeChanges | None]] | None = None  # `Checker`'s

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    @property
    def gate(self) -> Check | None:
        return next((c for c in self.checks if c.name == "evaluation"), None)

    def refuse_if_failed(self, verb: str) -> None:
        failed = [c for c in self.checks if not c.ok]
        if failed:
            raise InvalidInput(
                f"{verb} refused: " + "; ".join(f"{c.name}: {c.detail}" for c in failed),
                checklist=[c.model_dump() for c in self.checks],
            )


async def live_of(s: AsyncSession, wf_id: str, environment: str) -> tuple[Deployment | None, WorkflowVersion | None]:
    """The environment's deployment, and the version it serves now (None while unpublished or before any)."""
    dep = await s.scalar(
        select(Deployment).where(Deployment.workflow_id == wf_id, Deployment.environment == environment)
    )
    live = await s.get(WorkflowVersion, dep.version_id) if dep is not None and dep.active else None
    return dep, live


async def contract_check(s: AsyncSession, wf_id: str, environment: str, wf: Workflow) -> Check:
    """Breaking contract changes against what this environment serves now (FR-X-14): `items`. A warning, never a
    refusal: the editor asks before it releases them, the API and the command line say them and go ahead."""
    _, live = await live_of(s, wf_id, environment)
    if live is None:
        return Check(name="contract", ok=True, detail="first publish of this environment")
    breaking = [
        c
        for c in breaking_changes(contract(Workflow.model_validate(live.ir)), contract(wf))
        if c.severity == "breaking"
    ]
    detail = f"{len(breaking)} breaking change(s) vs v{live.semver}" if breaking else f"compatible with v{live.semver}"
    return Check(name="contract", ok=True, detail=detail, items=[c.message for c in breaking])


async def complete_records(s: AsyncSession, org_id: str) -> bool:
    """Whether the organisation (or the server) refuses high-risk releases with an incomplete record (N4)."""
    from agentcanvas.services import org_settings, projects

    server = getattr(projects.CURRENT, "settings", None)
    own = await s.scalar(select(Organization.settings).where(Organization.id == org_id))
    return bool(getattr(server, COMPLETE, False)) or org_settings.stored(own).get(COMPLETE) is True


async def record_check(
    s: AsyncSession, wf_id: str, environment: str, wf: Workflow, org_id: str, quick: bool = False
) -> Check | None:
    """The reminders of the environment's AI-system record, once someone has filled it in (E-13: a high-risk system
    without evaluation evidence or an approval step, an owner who left, a review date passed). They stop nothing, unless
    the organisation refuses high-risk releases with an incomplete record (N4); a rollback and an approval's last look
    (`quick`) go ahead then too."""
    dep, _ = await live_of(s, wf_id, environment)
    if not quick and await complete_records(s, org_id):
        lacks = await system_record.missing_for_high_risk(s, wf_id, dep, wf, org_id)
        if lacks:
            detail = f"marked high risk, and its AI-system record lacks {len(lacks)} thing(s) you must add"
            return Check(name="system record", ok=False, detail=detail, items=lacks)
    if dep is None or not dep.system_record:
        return None
    notes = await system_record.notes_at_publish(s, dep, wf, org_id)
    detail = f"{len(notes)} note(s); publishing goes ahead" if notes else "nothing to note"
    return Check(name="system record", ok=True, detail=detail, items=notes)


async def check(
    s: AsyncSession,
    checker: Checker,
    *,
    wf_id: str,
    project_id: str,
    org_id: str,
    wf: Workflow,
    environment: str,
    commit: str | None = None,
    user_id: str | None = None,
    override_reason: str | None = None,
    may_override: bool = False,
    quick: bool = False,
    version_id: str | None = None,
) -> Checked:
    """`checklist` with the workspace files the release will run: those of the version `version_id`, or, for a version
    about to be saved, those of `commit`. A version from before versions kept the project's model is checked with the
    model its runs use now."""
    wf = version_model.resolved(wf, await project_default_model(s, project_id))
    code = checker.code(wf, version_id, None if version_id else commit) if checker.code else contextlib.nullcontext()
    async with code:
        out = await checklist(
            s, checker, wf_id=wf_id, project_id=project_id, org_id=org_id, wf=wf, environment=environment,
            commit=commit, user_id=user_id, override_reason=override_reason, may_override=may_override, quick=quick,
        )  # fmt: skip
    out.compare = checker.compare
    return out


async def checklist(
    s: AsyncSession,
    checker: Checker,
    *,
    wf_id: str,
    project_id: str,
    org_id: str,
    wf: Workflow,
    environment: str,
    commit: str | None,
    user_id: str | None,
    override_reason: str | None,
    may_override: bool,
    quick: bool,
) -> Checked:
    """The pre-release checklist of `wf` (the draft, or a pinned version's IR) for `environment`: validation and the
    organisation's policies as they apply there, secrets, model keys, test cases, the contract and the AI-system
    record against what the environment serves, then its release gate (only when nothing else failed: an evaluation
    is costly). `quick`: validation, policies and secrets only, no tests and no gate (a rollback, an approval's last
    look). The gate's evaluation commits the session first (it can take minutes: no connection is held meanwhile)."""
    diagnostics = await checker.workflows._validate(wf, project_id, environment=environment)
    errors = [f"{d.code} {d.message}" for d in diagnostics if d.severity == "error" and d.code not in POLICY_CODES]
    broken = [f"{d.code} {d.message}" for d in diagnostics if d.severity == "error" and d.code in POLICY_CODES]

    async def tests() -> list[Any]:
        return await checker.run_tests(wf)

    checks = await DeploymentService(s).checklist(
        wf, errors, checker.secrets(environment), None if quick else tests, policies=broken, demo=checker.demo,
        project_variables=checker.variables(environment) if checker.variables else set(), environment=environment,
        unread_secrets=checker.unread(environment),
    )  # fmt: skip
    checks.append(await contract_check(s, wf_id, environment, wf))
    if (record := await record_check(s, wf_id, environment, wf, org_id, quick)) is not None:
        checks.append(record)
    out = Checked(checks)
    if quick:
        return out
    gate = await s.scalar(
        select(ReleaseGate).where(ReleaseGate.workflow_id == wf_id, ReleaseGate.environment == environment)
    )
    if gate is not None and out.ok:
        _, live_version = await live_of(s, wf_id, environment)
        live = None
        if live_version is not None:
            served = Workflow.model_validate(live_version.ir)
            served = version_model.resolved(served, await project_default_model(s, project_id))
            live = (served, live_version.id, live_version.semver)
        await s.commit()  # an evaluation can take minutes: hold no connection meanwhile
        evaluation = await checker.evaluate(gate, wf, live, commit)
        if not evaluation.ok and override_reason:
            if not may_override:
                raise Forbidden("only an admin can publish over a failed release gate")
            evaluation.ok = True
            evaluation.detail = f"overridden by {user_id}: {override_reason} ({evaluation.detail})"
            out.overridden = {"gate_override": override_reason, "gate_failures": evaluation.items}
        checks.append(evaluation)
        out.evaluated, out.gate_id = True, gate.id
    return out


# ------------------------------------------------------------------------------------------ the evidence ----
class VersionRef(BaseModel):
    id: str | None
    semver: str
    message: str = ""
    created_by: str | None = None
    created_at: datetime | None = None


class DiffEvidence(BaseModel):
    previous: str | None = Field(description="the live version's semver; none: the environment's first release")
    summary: str
    added: list[str] = Field(default_factory=list, description="steps and resources added, by name")
    removed: list[str] = Field(default_factory=list)
    changed: list[str] = Field(default_factory=list)
    copilot: list[str] = Field(default_factory=list, description="Copilot proposals accepted for this version")
    breaking: list[str] = Field(default_factory=list, description="breaking changes of its contract (input/output)")
    code: CodeChanges | None = Field(
        default=None,
        description="the workspace files that differ between the live version and this one; none: nothing is live, or "
        "neither uses workspace code",
    )


class Evidence(BaseModel):
    """What the approvers decide on, as it was when the release was asked for."""

    taken_at: datetime
    version: VersionRef
    live: VersionRef | None = Field(description="what the environment served when it was asked (none: nothing)")
    diff: DiffEvidence
    checklist: list[Check]
    gate: Check | None = Field(description="the release gate's result (none: the environment has no gate)")
    red_team: ExperimentEvidence | None = Field(description="the workflow's latest finished red-team run")
    override_reason: str | None = Field(default=None, description="an admin released over a failed release gate: why")
    gate_failures: list[str] = Field(default_factory=list)


async def evidence(
    s: AsyncSession, wf_id: str, version: WorkflowVersion, environment: str, checked: Checked
) -> tuple[Evidence, str | None]:
    """The evidence for releasing `version` to `environment`, and the id of the version it serves now."""
    _, live = await live_of(s, wf_id, environment)
    changes = system_record.changes_between(version, live)
    if live is not None and live.id == version.id:
        changes = system_record.Changes(previous=live.semver, summary="the same version")
    same = live is None or live.id == version.id
    code = None if same or checked.compare is None else await checked.compare(live, version)  # type: ignore[arg-type]
    contract_item = next((c for c in checked.checks if c.name == "contract"), None)
    _, red_team = await system_record.latest_experiments(s, wf_id, version.id)
    over = checked.overridden or {}
    found = Evidence(
        taken_at=datetime.now(UTC),
        version=VersionRef(id=version.id, semver=version.semver, message=version.message,
                           created_by=version.created_by, created_at=version.created_at),
        live=VersionRef(id=live.id, semver=live.semver, message=live.message, created_at=live.created_at)
        if live else None,
        diff=DiffEvidence(**changes.model_dump(), breaking=list(contract_item.items) if contract_item else [],
                          code=code),
        checklist=checked.checks, gate=checked.gate, red_team=red_team,
        override_reason=over.get("gate_override"), gate_failures=list(over.get("gate_failures") or []),
    )  # fmt: skip
    return found, live.id if live else None


# ------------------------------------------------------------------------------------------- the service ----
class ReleaseService:
    def __init__(self, session: AsyncSession):
        self.s = session
        self.deployments = DeploymentService(session)

    # ---------------------------------------------------------------------------------------------- rules ----
    async def rule(self, org_id: str, environment: str) -> ReleaseRule:
        return _rule(await self.s.get(EnvironmentRule, (org_id, environment)), environment)

    async def rules(self, org_id: str) -> list[ReleaseRule]:
        q = select(EnvironmentRule).where(EnvironmentRule.org_id == org_id).order_by(EnvironmentRule.environment)
        return [_rule(r, r.environment) for r in (await self.s.scalars(q)).all()]

    async def set_rule(self, org_id: str, rule: ReleaseRule, by: str, environments: list[str] | None) -> ReleaseRule:
        """Keep an environment's rule. `environments`: the organisation's list, when it has one."""
        env = rule.environment
        if environments and env not in environments:
            raise InvalidInput(f"'{env}' is not one of this organisation's environments ({', '.join(environments)})")
        source = rule.must_come_from
        if source is not None:
            if source == env:
                raise InvalidInput("an environment cannot take its versions from itself")
            if environments and source not in environments:
                raise InvalidInput(f"'{source}' is not one of this organisation's environments")
            seen, at = {env}, source
            while at is not None:  # prod from staging, staging from prod: neither could ever be released
                if at in seen:
                    raise InvalidInput(f"'{env}' and '{source}' would each wait for the other: no version could arrive")
                seen.add(at)
                upstream = await self.s.get(EnvironmentRule, (org_id, at))
                at = upstream.must_come_from if upstream is not None else None
        row = await self.s.get(EnvironmentRule, (org_id, env))
        if row is None:
            row = EnvironmentRule(org_id=org_id, environment=env)
            self.s.add(row)
        row.required_approvals = rule.required_approvals
        row.approver_roles = sorted(set(rule.approver_roles), key=ROLES.index)
        row.allow_self = rule.allow_self
        row.must_come_from = source
        row.direct_publish = rule.direct_publish and source is None  # versions from elsewhere: never the draft
        row.request_ttl_hours = rule.request_ttl_hours
        row.updated_by, row.updated_at = by, datetime.now(UTC)
        await self.s.commit()
        await self.s.refresh(row)
        return _rule(row, env)

    async def check_removal(self, org_id: str, environments: list[str]) -> None:
        """Refuse a new list of environments ([]: no list, any name) that leaves one taking its versions from an
        environment no longer on it: nothing could be released there any more."""
        for rule in await self.rules(org_id) if environments else []:
            source = rule.must_come_from
            if rule.environment in environments and source is not None and source not in environments:
                raise Conflict(
                    f"'{source}' cannot be removed: {rule.environment} takes its versions from it. Change or remove "
                    f"the release rule of {rule.environment} first"
                )

    async def delete_rule(self, org_id: str, environment: str) -> None:
        row = await self.s.get(EnvironmentRule, (org_id, environment))
        if row is not None:
            await self.s.delete(row)
            await self.s.commit()

    async def require(
        self,
        org_id: str,
        wf_id: str,
        environment: str,
        action: Literal["publish", "promote"],
        *,
        version: WorkflowVersion | None = None,
        from_environment: str | None = None,
    ) -> ReleaseRule:
        """The environment's rule, once it allows this release (403 otherwise): the draft only where the rule takes
        it, a promotion only of a version its `must_come_from` environment (without one, where the draft is not
        taken: any environment) has served."""
        rule = await self.rule(org_id, environment)
        if action == "publish" and not rule.takes_draft:
            how = f"publish to {rule.must_come_from}, then promote" if rule.must_come_from else "promote a version"
            raise Forbidden(f"{environment} does not take the draft: {how}")
        if action == "promote" and rule.must_come_from and version is not None:
            if not await self.served_in(wf_id, rule.must_come_from, version.id):
                raise Forbidden(
                    f"{environment} takes versions from {rule.must_come_from}: v{version.semver} has not been released "
                    f"to {rule.must_come_from}"
                )
        elif action == "promote" and not rule.takes_draft and version is not None:
            org = await self.s.get(Organization, org_id)
            elsewhere = org is None or not org.environments or set(org.environments) - {environment}
            if elsewhere and not await self.served_anywhere(wf_id, version.id):
                raise Forbidden(
                    f"{environment} takes only promoted versions: v{version.semver} has not been released to any "
                    "environment yet. Publish it to another one first, then promote it"
                )
        return rule

    async def served_in(self, wf_id: str, environment: str, version_id: str) -> bool:
        """Whether `environment` serves the version now, or released it before."""
        dep, live = await live_of(self.s, wf_id, environment)
        if dep is None:
            return False
        if live is not None and live.id == version_id:
            return True
        found = await self.s.scalar(
            select(DeploymentRelease.id)
            .where(DeploymentRelease.deployment_id == dep.id, DeploymentRelease.version_id == version_id)
            .limit(1)
        )
        return found is not None

    async def served_anywhere(self, wf_id: str, version_id: str) -> bool:
        """Whether any environment of the workflow serves the version, or released it before."""
        released = (
            select(DeploymentRelease.id)
            .join(Deployment, Deployment.id == DeploymentRelease.deployment_id)
            .where(Deployment.workflow_id == wf_id, DeploymentRelease.version_id == version_id)
        )
        serving = select(Deployment.id).where(
            Deployment.workflow_id == wf_id, Deployment.version_id == version_id, Deployment.active
        )
        return any([await self.s.scalar(q.limit(1)) is not None for q in (released, serving)])

    # ------------------------------------------------------------------------------------------ promotion ----
    async def promote(
        self, wf_id: str, *, version: str | None, from_environment: str | None, to_environment: str
    ) -> tuple[WorkflowVersion, str | None]:
        """The version a promotion releases and the environment it comes from: what `from_environment` serves, or
        `version` (an id or semver; its environment is named when one serves it)."""
        if (version is None) == (from_environment is None):
            raise InvalidInput("name either the environment to promote from or the version")
        if from_environment is not None:
            if from_environment == to_environment:
                raise InvalidInput("promote to another environment than the one it comes from")
            _, live = await live_of(self.s, wf_id, from_environment)
            if live is None:
                raise Conflict(f"{from_environment} serves no version of this workflow: publish it there first")
            return live, from_environment
        assert version is not None
        found = await VersionService(self.s).get(wf_id, version)
        return found, None

    async def release(
        self,
        row: WorkflowRow,
        environment: str,
        version: WorkflowVersion,
        by: str | None,
        *,
        action: Literal["publish", "promote", "rollback"],
        from_environment: str | None = None,
        approved_by: list[str] | None = None,
        request_id: str | None = None,
        message: str = "",
    ) -> tuple[Deployment, str | None]:
        """Serve `version` in `environment` (one release of the deployment's history); returns the deployment and its
        new key, when it got one (a first release, or one after an unpublish)."""
        return await self.deployments.publish(
            row, environment, version, by, action=action, from_environment=from_environment,
            approved_by=approved_by, request_id=request_id, message=message,
        )  # fmt: skip

    # ------------------------------------------------------------------------------------------- rollback ----
    async def history(self, dep_id: str, limit: int = HISTORY) -> list[DeploymentRelease]:
        q = (
            select(DeploymentRelease)
            .where(DeploymentRelease.deployment_id == dep_id)
            .order_by(DeploymentRelease.created_at.desc(), DeploymentRelease.id.desc())
            .limit(limit)
        )
        return list((await self.s.scalars(q)).all())

    async def _protected(self, org_id: str, dep: Deployment) -> bool:
        """Whether a release into the deployment's environment has to pass anything: a rule, or a release gate."""
        rule = await self.rule(org_id, dep.environment)
        if rule.needs_approval or not rule.takes_draft:
            return True
        gate = select(ReleaseGate.id).where(
            ReleaseGate.workflow_id == dep.workflow_id, ReleaseGate.environment == dep.environment
        )
        return await self.s.scalar(gate.limit(1)) is not None

    async def _within_reach(
        self, org_id: str, dep: Deployment, version: WorkflowVersion, history: list[DeploymentRelease]
    ) -> None:
        """Refuse a rollback to a version a protected environment stopped serving long ago (409, naming the way)."""
        if not await self._protected(org_id, dep):
            return
        since = datetime.now(UTC) - timedelta(days=ROLLBACK_DAYS)
        lately: list[str] = []
        until: datetime | None = None  # when the release looked at stopped being served (None: it still is)
        for r in history:  # newest first
            if r.version_id and r.version_id not in lately:
                recent = until is None or until.replace(tzinfo=until.tzinfo or UTC) >= since
                if recent or len(lately) < ROLLBACK_VERSIONS:
                    lately.append(r.version_id)
            until = r.created_at
        if version.id not in lately:
            raise Conflict(
                f"v{version.semver} is not among the last {ROLLBACK_VERSIONS} versions {dep.environment} served, nor "
                f"was it served in the last {ROLLBACK_DAYS} days: promote it instead (the environment's checks apply)"
            )

    async def rollback_target(self, dep: Deployment, ref: str | None, org_id: str) -> WorkflowVersion:
        """The version a rollback goes back to: `ref` (an id or semver) when given, which must have been released
        here before; else the newest earlier release, skipping versions that were rolled back from. Where a rule or
        a gate protects the environment, only one it served lately."""
        history = await self.history(dep.id, limit=500)
        if ref:
            version = await VersionService(self.s).get(dep.workflow_id, ref)
            if version.id == dep.version_id:
                raise Conflict(f"{dep.environment} serves v{version.semver} already")
            if not any(r.version_id == version.id for r in history):
                raise Conflict(
                    f"{dep.environment} never served v{version.semver}: promote it instead (its rule applies)"
                )
            await self._within_reach(org_id, dep, version, history)
            return version
        abandoned: set[str] = set()
        for r in history:  # newest first
            if r.action == "rollback" and r.previous_version_id:
                abandoned.add(r.previous_version_id)
            if r.version_id and r.version_id != dep.version_id and r.version_id not in abandoned:
                found = await self.s.get(WorkflowVersion, r.version_id)
                if found is not None:
                    await self._within_reach(org_id, dep, found, history)
                    return found
        raise Conflict(f"{dep.environment} has no earlier release to go back to")

    async def rollback(
        self, dep: Deployment, version: WorkflowVersion, by: str | None, message: str = ""
    ) -> tuple[Deployment, DeploymentRelease]:
        """Point the deployment back at `version` (see `rollback_target`); its keys and links stay."""
        if not dep.active:
            raise Conflict("this deployment is unpublished: publish it again instead")
        row = await self.s.get(WorkflowRow, dep.workflow_id)
        if row is None:
            raise NotFound(f"workflow '{dep.workflow_id}' not found")
        text = message or f"rolled back to v{version.semver}"
        was = dep.version_id
        dep, _ = await self.release(row, dep.environment, version, by, action="rollback", message=text)
        release = (await self.history(dep.id, limit=1))[0]
        # a high-risk system's rollback is an AI incident until someone says it is not (AIQ-11)
        before = await self.s.get(WorkflowVersion, was) if was else None
        undone = f"v{before.semver}" if before else "the version it served"
        drafted = await incidents.draft(
            self.s, dep, "rollback", f"rollback:{release.id}", f"{dep.environment} rolled back from {undone}",
            f"{dep.environment} was rolled back from {undone} to v{version.semver}"
            + (f": {message}" if message else "") + ". Say what went wrong, or dismiss this draft if nothing did.",
        )  # fmt: skip
        if drafted is not None:
            await self.s.commit()
        return dep, release

    # ------------------------------------------------------------------------------------------- requests ----
    async def expire(self, now: datetime | None = None) -> int:
        """Requests nobody decided in time expire (checked whenever requests are read or decided)."""
        now = now or datetime.now(UTC)
        res = await self.s.execute(
            update(ReleaseRequest)
            .where(ReleaseRequest.status == "pending", ReleaseRequest.expires_at <= now)
            .values(status="expired", decided_at=now, decision_comment="nobody decided it in time")
        )
        n = int(res.rowcount or 0)  # type: ignore[attr-defined]
        if n:
            await self.s.commit()
        return n

    async def request(
        self,
        row: WorkflowRow,
        version: WorkflowVersion,
        environment: str,
        rule: ReleaseRule,
        by: str,
        *,
        action: Literal["publish", "promote", "rollout"],
        checked: Checked,
        from_environment: str | None = None,
        message: str = "",
        override_reason: str | None = None,
    ) -> ReleaseRequest:
        """Ask the environment's approvers to release `version` there; the version is pinned and the evidence taken
        now. One request waits per workflow and environment."""
        await self.expire()
        found, live_id = await evidence(self.s, row.id, version, environment, checked)
        waiting = await self.s.scalar(
            select(ReleaseRequest.id).where(
                ReleaseRequest.workflow_id == row.id, ReleaseRequest.environment == environment,
                ReleaseRequest.status == "pending",
            )
        )  # fmt: skip
        if waiting is not None:
            raise Conflict(
                f"a release to {environment} is already waiting for approval: it is decided or withdrawn first",
                request_id=waiting,
            )
        now = datetime.now(UTC)
        req = ReleaseRequest(
            id=new_id("rrq"), workflow_id=row.id, version_id=version.id, environment=environment, action=action,
            from_environment=from_environment, status="pending", requested_by=by, message=message[:500],
            override_reason=override_reason if checked.overridden else None,
            required_approvals=rule.required_approvals, approver_roles=list(rule.approver_roles),
            allow_self=rule.allow_self, approvals=[], evidence=found.model_dump(mode="json"),
            live_version_id=live_id, expires_at=now + timedelta(hours=rule.request_ttl_hours), created_at=now,
        )  # fmt: skip
        try:
            async with self.s.begin_nested():
                self.s.add(req)
                await self.s.flush()
        except IntegrityError:  # another request for the same environment, at the same moment
            raise Conflict(f"a release to {environment} is already waiting for approval") from None
        await outbound.emit_for_workflow(self.s, row.id, "release.requested", _ids(req))
        await self.s.commit()
        await self.s.refresh(req)
        return req

    async def get(self, req_id: str) -> ReleaseRequest:
        await self.expire()
        req = await self.s.get(ReleaseRequest, req_id, populate_existing=True)
        if req is None:
            raise NotFound(f"release request '{req_id}' not found")
        return req

    async def _pending(self, req_id: str) -> ReleaseRequest:
        """The request, locked until the commit (two approvals at once take turns), if it still waits."""
        await self.expire()
        req = await self.s.get(ReleaseRequest, req_id, with_for_update=True, populate_existing=True)
        if req is None:
            raise NotFound(f"release request '{req_id}' not found")
        if req.status != "pending":
            raise Conflict(f"this release request is {req.status} already")
        return req

    @staticmethod
    def why_not(req: ReleaseRequest, user_id: str, role: str | None, approves: bool = False) -> str | None:
        """Why `user_id` (with `role` in the project) may not approve `req`, or None when they may. `approves`: their
        custom role grants `deployment.approve` beyond its base (SEC-4), which counts like a role the rule names."""
        if req.status != "pending":
            return f"it is {req.status}"
        roles = ("admin", *req.approver_roles)
        if role not in roles and not approves:
            return "only " + ", ".join(f"{r}s" for r in ROLES if r in roles) + " approve releases to " + req.environment
        if user_id == req.requested_by and not req.allow_self:
            return "you asked for this release: someone else approves it"
        if any(a.get("user_id") == user_id for a in req.approvals or []):
            return "you approved it already"
        return None

    async def approve(
        self,
        req_id: str,
        user_id: str,
        role: str | None,
        comment: str = "",
        recheck: Callable[[ReleaseRequest, WorkflowVersion], Awaitable[Checked]] | None = None,
        approves: bool = False,
    ) -> tuple[ReleaseRequest, Deployment | None, str | None]:
        """Add `user_id`'s approval; the last one needed releases the pinned version (after `recheck`, the quick
        checks). Returns the request, and the deployment and its new key once released."""
        req = await self._pending(req_id)
        if (why := self.why_not(req, user_id, role, approves)) is not None:
            raise Forbidden(f"you cannot approve this release: {why}")
        _, live = await live_of(self.s, req.workflow_id, req.environment)
        if (live.id if live else None) != req.live_version_id:
            req.status, req.decided_at = "expired", datetime.now(UTC)
            req.decision_comment = f"{req.environment} changed since it was asked: its evidence is stale"
            await self.s.commit()
            raise Conflict(f"{req.environment} changed since this release was asked for: ask again")
        approvals = [*(req.approvals or []), {"user_id": user_id, "at": datetime.now(UTC).isoformat(),
                                               "comment": comment[:500]}]  # fmt: skip
        if len(approvals) < req.required_approvals:
            req.approvals = approvals
            await self.s.commit()
            await self.s.refresh(req)
            return req, None, None
        version = await self.s.get(WorkflowVersion, req.version_id)
        row = await self.s.get(WorkflowRow, req.workflow_id)
        if version is None or row is None:
            raise NotFound("the version this request pins is gone")
        if recheck is not None:
            checked = await recheck(req, version)
            checked.refuse_if_failed("release")
        req.approvals = approvals
        req.status, req.decided_by, req.decided_at = "approved", user_id, datetime.now(UTC)
        if req.action == "rollout":  # the approvals start a staged rollout; completing it releases (AIQ-03)
            from agentcanvas.services import rollout

            await rollout.approved(self.s, req)
            await outbound.emit_for_workflow(self.s, req.workflow_id, "release.approved", _ids(req))
            await self.s.commit()
            await self.s.refresh(req)
            return req, None, None
        dep, key = await self.release(
            row, req.environment, version, req.requested_by, action=req.action,  # type: ignore[arg-type]
            from_environment=req.from_environment, approved_by=[a["user_id"] for a in approvals], request_id=req.id,
            message=req.message,
        )  # fmt: skip
        req.deployment_id = dep.id
        await outbound.emit_for_workflow(self.s, req.workflow_id, "release.approved", _ids(req))
        await self.s.commit()
        await self.s.refresh(req)
        return req, dep, key

    async def reject(
        self, req_id: str, user_id: str, role: str | None, comment: str = "", approves: bool = False
    ) -> ReleaseRequest:
        """An approver turns the release down: it does not go live."""
        req = await self._pending(req_id)
        if role not in ("admin", *req.approver_roles) and not approves:
            raise Forbidden("you cannot reject this release: you are not one of its approvers")
        req.status, req.decided_by, req.decided_at, req.decision_comment = (
            "rejected", user_id, datetime.now(UTC), comment[:500] or None,
        )  # fmt: skip
        await self.s.commit()
        await self.s.refresh(req)
        return req

    async def withdraw(self, req_id: str, user_id: str, role: str | None) -> ReleaseRequest:
        """The requester (or an admin) takes the request back."""
        req = await self._pending(req_id)
        if user_id != req.requested_by and role != "admin":
            raise Forbidden("only the person who asked for this release, or an admin, withdraws it")
        req.status, req.decided_by, req.decided_at = "withdrawn", user_id, datetime.now(UTC)
        await self.s.commit()
        await self.s.refresh(req)
        return req

    async def requests(
        self,
        org_id: str,
        project_filter: Any,
        *,
        status: str | None = None,
        workflow_id: str | None = None,
        limit: int = 100,
    ) -> list[tuple[ReleaseRequest, WorkflowRow, Project, WorkflowVersion]]:
        """The organisation's release requests in the projects the caller sees, newest first."""
        await self.expire()
        q = (
            select(ReleaseRequest, WorkflowRow, Project, WorkflowVersion)
            .join(WorkflowRow, WorkflowRow.id == ReleaseRequest.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .join(WorkflowVersion, WorkflowVersion.id == ReleaseRequest.version_id)
            .where(Project.org_id == org_id, project_filter)
        )
        if status is not None:
            q = q.where(ReleaseRequest.status == status)
        if workflow_id is not None:
            q = q.where(ReleaseRequest.workflow_id == workflow_id)
        q = q.order_by(ReleaseRequest.created_at.desc(), ReleaseRequest.id.desc()).limit(limit)
        return [(r, w, p, v) for r, w, p, v in (await self.s.execute(q)).all()]


# ------------------------------------------------------------------------------------------------ views ----
class ApprovalOut(BaseModel):
    user_id: str
    email: str | None
    at: datetime
    comment: str = ""


class RolloutPlan(BaseModel):
    """What approving a rollout request starts (AIQ-03), for its approvers."""

    id: str
    mode: Literal["canary", "shadow"]
    steps: list[int] = Field(description="canary: the shares of new conversations it moves through")
    percent: int = Field(description="canary: the share it starts at; shadow: the share of live runs mirrored")
    rules: RolloutRules = Field(description="when it is rolled back on its own")
    status: str = Field(description="the rollout's own status (pending until the request is approved)")


class ReleaseRequestOut(BaseModel):
    id: str
    workflow_id: str
    workflow_name: str
    project_id: str
    project_name: str
    version_id: str
    semver: str
    environment: str
    action: Literal["publish", "promote", "rollout"] = Field(
        description="rollout: approving starts a staged rollout of the version (AIQ-03) rather than releasing it"
    )
    from_environment: str | None
    status: Literal["pending", "approved", "rejected", "withdrawn", "expired"]
    requested_by: str | None
    requested_by_email: str | None
    message: str
    override_reason: str | None = Field(description="an admin asked to release over a failed release gate: why")
    required_approvals: int
    approver_roles: list[str] = Field(description="project roles that may approve besides admins")
    allow_self: bool
    approvals: list[ApprovalOut]
    evidence: Evidence
    decided_by: str | None
    decided_at: datetime | None
    decision_comment: str | None
    deployment_id: str | None = Field(description="the deployment it released, once approved")
    expires_at: datetime
    created_at: datetime
    may_approve: bool = Field(description="the caller may approve it now")
    why_not: str | None = Field(description="why the caller may not approve it (none: they may)")
    may_reject: bool = Field(description="the caller is one of its approvers and it still waits")
    may_withdraw: bool = Field(description="the caller asked for it (or is an admin) and it still waits")
    rollout: RolloutPlan | None = Field(None, description="action rollout: the staged rollout approving it starts")


class ReleasePendingOut(BaseModel):
    request: ReleaseRequestOut = Field(description="the release, waiting for the environment's approvers")
    checklist: list[Check]


async def request_out(
    s: AsyncSession,
    req: ReleaseRequest,
    wf: WorkflowRow,
    version: WorkflowVersion,
    user_id: str,
    role: str | None,
    project: Project | None = None,
    known: dict[str, str] | None = None,
    approves: bool = False,
) -> ReleaseRequestOut:
    """`req` as the caller (`user_id`, with `role` in its project) sees it; `known`: emails looked up already;
    `approves`: their custom role grants approving (`ReleaseService.why_not`)."""
    project = project or await s.get(Project, wf.project_id)
    approvals = list(req.approvals or [])
    people = {req.requested_by or "", *(str(a.get("user_id")) for a in approvals)}
    found = known if known is not None and people <= set(known) else await emails(s, people)
    why = ReleaseService.why_not(req, user_id, role, approves)
    plan = None
    if req.action == "rollout":  # by its candidate (indexed), then the request
        ro = await s.scalar(
            select(DeploymentRollout)
            .where(DeploymentRollout.candidate_version_id == req.version_id, DeploymentRollout.request_id == req.id)
            .order_by(DeploymentRollout.created_at.desc())
            .limit(1)
        )
        if ro is not None:
            plan = RolloutPlan(
                id=ro.id, mode=ro.mode, steps=[int(p) for p in ro.steps or []],  # type: ignore[arg-type]
                percent=ro.percent, rules=RolloutRules.model_validate(ro.rules or {}), status=ro.status,
            )  # fmt: skip
    return ReleaseRequestOut(
        id=req.id, workflow_id=wf.id, workflow_name=wf.name, project_id=wf.project_id,
        project_name=project.name if project else "", version_id=version.id, semver=version.semver,
        environment=req.environment, action=req.action, from_environment=req.from_environment,  # type: ignore[arg-type]
        status=req.status, requested_by=req.requested_by,  # type: ignore[arg-type]
        requested_by_email=found.get(req.requested_by or ""), message=req.message,
        override_reason=req.override_reason, required_approvals=req.required_approvals,
        approver_roles=list(req.approver_roles or []), allow_self=req.allow_self,
        approvals=[ApprovalOut(user_id=str(a.get("user_id")), email=found.get(str(a.get("user_id"))), at=a["at"],
                               comment=str(a.get("comment") or "")) for a in approvals],
        evidence=Evidence.model_validate(req.evidence), decided_by=req.decided_by, decided_at=req.decided_at,
        decision_comment=req.decision_comment, deployment_id=req.deployment_id, expires_at=req.expires_at,
        created_at=req.created_at, may_approve=why is None, why_not=why,
        may_reject=req.status == "pending" and (approves or role in ("admin", *(req.approver_roles or []))),
        may_withdraw=req.status == "pending" and (user_id == req.requested_by or role == "admin"), rollout=plan,
    )  # fmt: skip


async def emails(s: AsyncSession, user_ids: set[str]) -> dict[str, str]:
    ids = {u for u in user_ids if u}
    if not ids:
        return {}
    return dict((await s.execute(select(AppUser.id, AppUser.email).where(AppUser.id.in_(ids)))).tuples().all())


# --------------------------------------------------------------------------------------- notifications ----
@dataclass
class Announcement:
    """What a notification says about one new release request: never its evidence (it can name people and data)."""

    req: ReleaseRequest
    org_id: str
    project_id: str
    project_name: str
    workflow_name: str
    semver: str
    requester: str
    link: str

    @property
    def subject(self) -> str:
        return " ".join(
            f"Release waiting for approval: {self.workflow_name} v{self.semver} to {self.req.environment}".split()
        )[:250]

    @property
    def text(self) -> str:
        r = self.req
        source = f", promoted from {r.from_environment}" if r.from_environment else ""
        if r.action == "rollout":
            source += ", as a staged rollout (part of its traffic first)"
        return (
            f"{self.requester} asks to release {self.workflow_name} (project {self.project_name}) v{self.semver} to "
            f"{r.environment}{source}.\n"
            f"It needs {r.required_approvals} approval(s), from {_rule_text(r)}.\n"
            f"It expires on {r.expires_at:%Y-%m-%d %H:%M} UTC unless someone decides it.\n"
            f"See what changed and the checks, then decide in the Inbox: {self.link}\n"
        )

    def payload(self) -> dict[str, Any]:
        r = self.req
        return {
            "type": "release.waiting", "id": r.id, "organisation_id": self.org_id,
            "project": {"id": self.project_id, "name": self.project_name},
            "workflow": {"id": r.workflow_id, "name": self.workflow_name}, "environment": r.environment,
            "version": self.semver, "action": r.action, "from_environment": r.from_environment,
            "required_approvals": r.required_approvals, "expires_at": r.expires_at.isoformat(), "url": self.link,
        }  # fmt: skip

    def slack(self) -> dict[str, Any]:
        from agentcanvas.services.notifier import slack_escape

        lines = "\n".join(slack_escape(x) for x in self.text.strip().splitlines()[:-1])
        head = f"*{slack_escape(self.subject)}*\n{lines}"
        return {"text": slack_escape(self.subject), "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": head}},
            {"type": "section", "text": {"type": "mrkdwn", "text": f"<{self.link}|Open it in the Inbox>"}},
        ]}  # fmt: skip


class ReleaseAnnouncer:
    """A round of the approval notifier (services/notifier.py): each new release request is announced once on the
    organisation's channels (e-mail to the members who may approve it, Slack, the signed webhook), claimed with a
    conditional update so one server sends it. One attempt per channel: a failure is logged, and the request waits
    in the Inbox all the same."""

    BATCH = 50

    def __init__(self, job: Any):
        self.job = job  # the NotifierJob: its database, keyring, settings, mailer and HTTP transport

    async def __call__(self, now: datetime) -> int:
        from agentcanvas.services import notifier

        smtp = notifier.smtp_ready(self.job.settings)
        sent = 0
        async with self.job.db.sessionmaker() as s:
            for found in await self._claim(s, now):
                channels = await notifier.load(s, self.job.keyring, found.org_id)
                on = channels.enabled(smtp) if channels is not None else []
                to = await self._recipients(s, found) if "email" in on else []
                for channel in on:
                    assert channels is not None
                    try:
                        await self._send(channel, found, channels, to)
                        sent += 1
                    except Exception as exc:  # noqa: BLE001 - a channel's failure must not stop the others
                        log.warning("releases.notice_failed", request_id=found.req.id, channel=channel,
                                    error=type(exc).__name__)  # fmt: skip
        return sent

    async def _claim(self, s: AsyncSession, now: datetime) -> list[Announcement]:
        q = (
            select(ReleaseRequest, WorkflowRow.name, Project.id, Project.name, Project.org_id, WorkflowVersion.semver)
            .join(WorkflowRow, WorkflowRow.id == ReleaseRequest.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .join(WorkflowVersion, WorkflowVersion.id == ReleaseRequest.version_id)
            .where(ReleaseRequest.status == "pending", ReleaseRequest.noticed_at.is_(None))
            .order_by(ReleaseRequest.created_at, ReleaseRequest.id)
            .limit(self.BATCH)
        )
        out: list[Announcement] = []
        for req, wf_name, project_id, project_name, org_id, semver in (await s.execute(q)).all():
            claimed = await s.execute(
                update(ReleaseRequest)
                .where(ReleaseRequest.id == req.id, ReleaseRequest.noticed_at.is_(None))
                .values(noticed_at=now)
            )
            if claimed.rowcount != 1:  # type: ignore[attr-defined]
                continue  # another server announced it
            who = (await emails(s, {req.requested_by or ""})).get(req.requested_by or "", "someone")
            link = f"{self.job.base_url}/inbox?release={req.id}"
            out.append(Announcement(req, org_id, project_id, project_name, wf_name, semver, who, link))
        await s.commit()
        return out

    @staticmethod
    async def _recipients(s: AsyncSession, a: Announcement) -> list[str]:
        """The members who may approve it (not the requester unless the rule lets them), by e-mail."""
        from agentcanvas.services import notifier, project_access

        roles = await project_access.member_roles(s, a.org_id, a.project_id)
        approvers = {
            u for u, r in roles.items()
            if r in ("admin", *a.req.approver_roles) and (u != a.req.requested_by or a.req.allow_self)
        }  # fmt: skip
        return sorted(set((await emails(s, approvers)).values()))[: notifier.MAX_EMAIL_TO]

    async def _send(self, channel: str, a: Announcement, channels: Any, to: list[str]) -> None:
        from agentcanvas.services import notifier

        job = self.job
        if channel == "email":
            if to:
                await asyncio.to_thread(job.mailer, job.settings, to, a.subject, a.text)
        elif channel == "slack":
            body = json.dumps(a.slack()).encode()
            await notifier.post(channels.slack_url, body, {"Content-Type": "application/json"}, False, job.transport)
        else:
            raw = json.dumps(a.payload()).encode()
            stamp = str(int(time.time()))
            headers = {
                "Content-Type": "application/json", "User-Agent": "AgentCanvas-Notifier/1.0",
                "X-AgentCanvas-Event": "release.waiting", "X-AgentCanvas-Delivery": a.req.id,
                "X-AgentCanvas-Timestamp": stamp,
                "X-AgentCanvas-Signature": sign(channels.webhook_secret, raw, stamp),
            }  # fmt: skip
            await notifier.post(
                channels.webhook_url, raw, headers, notifier.private_allowed(job.settings), job.transport
            )


def _ids(req: ReleaseRequest) -> dict[str, Any]:
    """A release request's event data (DEV-4): its ids, never its evidence."""
    return {
        "release_request_id": req.id, "workflow_id": req.workflow_id, "version_id": req.version_id,
        "environment": req.environment, "action": req.action, "from_environment": req.from_environment,
        "requested_by": req.requested_by, "decided_by": req.decided_by, "deployment_id": req.deployment_id,
    }  # fmt: skip


def _rule_text(req: ReleaseRequest) -> str:
    roles = [r for r in ROLES if r == "admin" or r in (req.approver_roles or [])]
    who = ", ".join(f"{r}s" for r in roles)
    return who + ("" if req.allow_self else ", not the requester")
