"""The organisation's policies at run start (AIQ-01).

The editor shows policies and publishing enforces them; this gate checks them again whenever a run starts, whatever
started it (the editor, a test, a schedule, a webhook, an event, a deployment's API, MCP, A2A or AG-UI endpoint, a
share link), against the workflow as that run executes it. So a policy added after a version was published, or a draft
a schedule runs, cannot get around them.

What is checked:

- each enabled policy whose `runtime` is not `off`, for the run's environment: a deployment's own (`prod`,
  `staging`...), or "" for drafts, where the policies without environments and those for `draft` apply;
- the organisation's approved models and connectors (validation/allow_lists.py), in their own `mode`.

What happens: a `block` policy broken at `error` severity (or one that cannot be checked: fail closed) refuses the run
with 422 `policy-refused`, naming the policies. Anything else broken (a `warn` policy, a `warning` severity) lets the
run go on, and the run's first events include one `ac.policy` event that names each breach. Business connectors are
checked where they are called (`connectors.setup`), since workflows reach them by id.

Results are kept per (rules revision, workflow content, environment, workspace code, the organisation's own connectors
it uses), so a published version called
many times is checked once per server until a policy or list changes; the rules are read at most every `ttl` seconds.
A run handed over from a stopped server is not checked again: it was admitted when it started.

Policies from before this gate warn since the upgrade that brought it, and nothing makes them block but an admin.
`preview` tells them what that would change: the drafts and live deployments whose next run each would refuse.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy import literal, select

from agentcanvas.connectors import own
from agentcanvas.db.models import Deployment, Organization, OrgPolicy, Project, WorkflowRow, WorkflowVersion
from agentcanvas.errors import WorkflowHasErrors
from agentcanvas.ir.canonical import ir_hash
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.registry import ModelOverlay
from agentcanvas.services import outbound
from agentcanvas.validation import allow_lists
from agentcanvas.validation.allow_lists import AllowLists
from agentcanvas.validation.policies import UNEVALUABLE, Policy, breaches

log = get_logger(__name__)

EVENT = "ac.policy"
CACHE_SIZE = 1024
PREVIEW_MOST = 1000  # the most drafts, and the most deployments, a preview reads
PAGE = 50  # workflow documents in memory at a time
MODELS, CONNECTORS = "Approved models", "Approved connectors"


class PolicyRefused(WorkflowHasErrors):
    """A run broke an organisation policy set to block runs."""

    title, type_ = "Refused by policy", "https://agentcanvas.dev/errors/policy-refused"


@dataclass(frozen=True)
class Breach:
    policy: str  # the policy's name, or "Approved models" / "Approved connectors"
    policy_id: str | None
    mode: str  # "warn" | "block": what the breach does to the run
    code: str
    message: str
    node_id: str | None = None


@dataclass(frozen=True)
class Rules:
    revision: str  # changes whenever a policy, a list or the organisation's model registry does
    policies: list[Policy]
    lists: AllowLists
    models: ModelOverlay | None = None  # the organisation's model registry (what policies read of a model)

    @property
    def empty(self) -> bool:
        return not self.policies and self.lists.empty


@dataclass(frozen=True)
class WouldRefuse:
    """A draft or a deployment whose next run a policy would refuse if it blocked."""

    workflow_id: str
    workflow_name: str
    project_id: str
    project_name: str
    environment: str | None  # None: the draft
    message: str  # the first thing that breaks the policy


@dataclass
class Preview:
    refused: dict[str, list[WouldRefuse]]  # policy id -> what it would refuse
    checked: int = 0  # drafts and deployments
    complete: bool = True  # False: there are more than PREVIEW_MOST of a kind, or some could not be read


def evaluate(wf: Workflow, rules: Rules, registry: Any, environment: str) -> list[Breach]:
    """Every breach of the rules by `wf` in `environment` ("" for drafts)."""
    out: list[Breach] = []
    for p, d in breaches(wf, rules.policies, registry, environment=environment):
        blocks = p.runtime == "block" and (d.severity == "error" or d.code == UNEVALUABLE)
        out.append(Breach(p.name, p.id or None, "block" if blocks else "warn", d.code, d.message, d.node_id))
    for d in allow_lists.check_lists(wf, rules.lists):
        name = MODELS if d.code.endswith("098") else CONNECTORS
        out.append(Breach(name, None, rules.lists.mode, d.code, d.message, d.node_id))
    return out


def refusal(found: list[Breach]) -> PolicyRefused:
    blocking = [b for b in found if b.mode == "block"]
    names = list(dict.fromkeys(b.policy for b in blocking))
    quoted = ", ".join(f"'{n}'" for n in names)
    first = blocking[0].message
    more = f" (and {len(blocking) - 1} more)" if len(blocking) > 1 else ""
    return PolicyRefused(
        f"refused by your organisation's polic{'ies' if len(names) > 1 else 'y'} {quoted}: {first}{more}",
        policies=names, errors=[{"code": b.code, "message": b.message, "node_id": b.node_id} for b in blocking],
    )  # fmt: skip


class PolicyGate:
    """A runner start check (runtime/runner.py `start_checks`): refuses a run that breaks a blocking policy, and
    notes the rest in the run's `ac.policy` event."""

    def __init__(
        self,
        db: Any,
        registry: Callable[[str], Any] | None = None,
        revision: Callable[[str], str] | None = None,
        ttl: float = 5.0,
    ):
        self.db, self.ttl = db, ttl
        self.registry = registry  # project id -> its registry (built-ins + workspace custom nodes)
        # organisation id -> its model registry and lists (services/org_models.py): policies read a model's region
        # and retention from it
        self.models: Callable[[str], Awaitable[tuple[ModelOverlay, Any]]] | None = None
        self.revision = revision  # project id -> its workspace code revision
        self._rules: dict[str, tuple[float, Rules]] = {}
        self._environments: OrderedDict[str, str] = OrderedDict()
        self._results: OrderedDict[str, list[Breach]] = OrderedDict()

    def forget(self, org_id: str | None = None) -> None:
        """Read the rules again at the next run start (a policy or list changed on this server)."""
        if org_id is None:
            self._rules.clear()
        else:
            self._rules.pop(org_id, None)

    async def rules(self, org_id: str) -> Rules:
        now = time.monotonic()
        hit = self._rules.get(org_id)
        if hit is not None and hit[0] >= now:
            return hit[1]
        async with self.db.sessionmaker() as s:
            rows = (await s.scalars(
                select(OrgPolicy).where(OrgPolicy.org_id == org_id, OrgPolicy.enabled, OrgPolicy.runtime != "off")
                .order_by(OrgPolicy.name)
            )).all()  # fmt: skip
            own = await s.scalar(select(Organization.settings).where(Organization.id == org_id))
        policies = [Policy.model_validate(r, from_attributes=True) for r in rows]
        lists = allow_lists.of(own)
        models = (await self.models(org_id))[0] if self.models is not None else None
        dump = json.dumps(
            [[p.model_dump() for p in policies], lists.model_dump(), models.revision if models else ""],
            sort_keys=True, default=str,
        )  # fmt: skip
        rules = Rules(hashlib.sha256(dump.encode()).hexdigest()[:16], policies, lists, models)
        self._rules[org_id] = (now + self.ttl, rules)
        if len(self._rules) > 1000:
            self._rules = {k: v for k, v in self._rules.items() if v[0] >= now}
        return rules

    async def environment(self, deployment_id: str | None) -> str:
        """A deployment's environment ("" for drafts). An id names one environment for good: kept."""
        if not deployment_id:
            return ""
        if deployment_id not in self._environments:
            async with self.db.sessionmaker() as s:
                env = await s.scalar(select(Deployment.environment).where(Deployment.id == deployment_id))
            if env is None:
                return ""
            self._environments[deployment_id] = env
            while len(self._environments) > CACHE_SIZE:
                self._environments.popitem(last=False)
        return self._environments[deployment_id]

    async def check(
        self, wf: Workflow, *, org_id: str | None, project_id: str | None, environment: str
    ) -> list[Breach]:
        """Every breach of the organisation's rules by `wf` in `environment`; [] when it has no rules."""
        if not org_id:
            return []
        rules = await self.rules(org_id)
        if rules.empty:
            return []
        code = ""
        if self.revision is not None and project_id is not None:
            code = await asyncio.to_thread(self.revision, project_id)
        async with self.db.sessionmaker() as s:  # what a block of the organisation's own connector may do
            mine = await own.load(s, org_id, wf)
        with own.using(mine):
            return await self._check(wf, rules, org_id, project_id, environment, code)

    async def _check(
        self, wf: Workflow, rules: Rules, org_id: str, project_id: str | None, environment: str, code: str
    ) -> list[Breach]:
        key = f"{org_id}:{rules.revision}:{ir_hash(wf)}:{environment}:{code}:{own.stamp(wf)}"
        if key in self._results:
            self._results.move_to_end(key)
            return self._results[key]
        found = evaluate(wf, rules, await self._registry(rules, project_id), environment)
        self._results[key] = found
        while len(self._results) > CACHE_SIZE:
            self._results.popitem(last=False)
        return found

    async def preview(self, org_id: str) -> Preview:
        """What each policy that only warns would refuse if it blocked, as drafts, live deployments and policies are
        now. Nothing is changed, and nothing kept: a run start checks for itself."""
        async with self.db.sessionmaker() as s:
            rows = (await s.scalars(select(OrgPolicy).where(
                OrgPolicy.org_id == org_id, OrgPolicy.enabled, OrgPolicy.runtime == "warn"
            ))).all()  # fmt: skip
        policies = [
            Policy.model_validate(r, from_attributes=True).model_copy(update={"runtime": "block"}) for r in rows
        ]
        out = Preview({p.id: [] for p in policies})
        if not policies:
            return out
        models = (await self.models(org_id))[0] if self.models is not None else None
        rules = Rules("", policies, AllowLists(), models)
        registries: dict[str, Any] = {}
        for live in (True, False):
            after, read = "", 0
            while page := await self._preview_page(org_id, live, after):
                for _, wf_id, name, project_id, project, environment, ir in page:
                    try:
                        wf = Workflow.model_validate(ir)
                    except ValidationError:
                        out.complete = False
                        continue
                    if project_id not in registries:
                        registries[project_id] = await self._registry(rules, project_id)
                    async with self.db.sessionmaker() as s:
                        mine = await own.load(s, org_id, wf)
                    with own.using(mine):
                        found = evaluate(wf, rules, registries[project_id], environment)
                    out.checked += 1
                    first = {b.policy_id: b.message for b in reversed(found) if b.mode == "block" and b.policy_id}
                    for policy_id, message in first.items():
                        at = WouldRefuse(wf_id, name, project_id, project, environment or None, message)
                        out.refused[policy_id].append(at)
                after, read = page[-1][0], read + len(page)
                if read >= PREVIEW_MOST:
                    out.complete = out.complete and not await self._preview_page(org_id, live, after, 1)
                    break
        return out

    async def _preview_page(self, org_id: str, live: bool, after: str, limit: int | None = None) -> list[Any]:
        """(key, workflow id, name, project id, project name, environment, document) of the deployments that are on
        (`live`), or of the drafts, after `after`."""
        key = Deployment.id if live else WorkflowRow.id
        about = (WorkflowRow.id, WorkflowRow.name, Project.id, Project.name)
        if live:
            q = (
                select(key, *about, Deployment.environment, WorkflowVersion.ir)
                .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
                .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
                .where(Deployment.active)
            )
        else:
            q = select(key, *about, literal(""), WorkflowRow.draft_ir)
        q = q.join(Project, Project.id == WorkflowRow.project_id).where(Project.org_id == org_id, key > after)
        async with self.db.sessionmaker() as s:
            return list((await s.execute(q.order_by(key).limit(limit or PAGE))).all())

    async def _registry(self, rules: Rules, project_id: str | None) -> Any:
        """What a project's workflows are read with: its custom steps, and the organisation's models."""
        registry = None
        if self.registry is not None and project_id is not None:
            registry = await asyncio.to_thread(self.registry, project_id)
        if rules.models is not None and rules.models.models:
            registry = rules.models.registry(registry)
        return registry

    async def __call__(self, start: Any) -> list[dict[str, Any]]:
        if start.handed_over and not getattr(start, "readmitted", False):  # admitted when it started
            return []
        environment = await self.environment(start.deployment_id)
        found = await self.check(
            start.workflow, org_id=start.org_id, project_id=start.project_id, environment=environment
        )
        if not found:
            return []
        if any(b.mode == "block" for b in found):
            log.info("policy.refused", workflow_id=start.workflow.id, deployment_id=start.deployment_id,
                     origin=start.origin)  # fmt: skip
            names = sorted({b.policy for b in found if b.mode == "block"})
            data = {"workflow_id": start.workflow.id, "deployment_id": start.deployment_id, "origin": start.origin,
                    "policies": names}  # fmt: skip
            await outbound.emit_detached(self.db, start.org_id, start.project_id, "run.refused", data)
            raise refusal(found)
        value = {"environment": environment or None, "breaches": [asdict(b) for b in found]}
        return [{"type": "CUSTOM", "name": EVENT, "value": value}]
