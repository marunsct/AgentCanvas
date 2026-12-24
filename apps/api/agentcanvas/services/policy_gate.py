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

from sqlalchemy import select

from agentcanvas.connectors import own
from agentcanvas.db.models import Deployment, Organization, OrgPolicy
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
        registry = None
        if self.registry is not None and project_id is not None:
            registry = await asyncio.to_thread(self.registry, project_id)
        if rules.models is not None and rules.models.models:
            registry = rules.models.registry(registry)
        found = evaluate(wf, rules, registry, environment)
        self._results[key] = found
        while len(self._results) > CACHE_SIZE:
            self._results.popitem(last=False)
        return found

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
