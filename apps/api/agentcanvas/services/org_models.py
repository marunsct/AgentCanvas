"""The organisation's model registry (AIQ-06a): Settings > Models.

The model catalogue (registry/models.json) says what the server knows of each model. An organisation's admin adds to
it and corrects it, for the organisation only (`org_model`):

- **its own models**: a fine-tune, a model behind its own gateway, a model on its own servers, with what it can do;
- **its own prices** for any model: a negotiated price, or 0 for a model on its own hardware, so a USD budget and the
  spending caps count every call;
- **when it stops using a model** and what to move to (the editor warns from that day, W023, and names the
  replacement), **where a model serves requests** and **whether the provider keeps prompts** (policies read both:
  `resource.model.region`, `resource.model.zero_retention`).

Approving and blocking models is done here too, but the list is the organisation's one list of approved models
(`Organization.settings["run_policy"]`, validation/allow_lists.py), which Settings > Policies shows as text: one
list, two ways to change it, never two lists that disagree.

**Models without a price** (`Organization.settings["model_registry"]["unpriced"]`):

- `ignore` (the default, as before): their calls cost nothing as far as budgets and caps can tell;
- `price`: they are charged `unpriced_price` (USD per million input and output tokens);
- `refuse`: a run under a USD limit (a workflow's cost budget, the organisation's or the project's spending cap) that
  may call one is refused when it starts (422 `policy-refused`, code E100), and so are a Copilot answer and an AI
  judge under a spending cap.

A server in the enterprise profile (security/profile.py) counts every call somewhere: where the organisation chose no
price, a model without one is refused as with `refuse`, and `ignore` cannot be chosen.

What is read: the organisation's rows and settings, at most every `ttl` seconds per organisation (a change on this
server is seen at once; on the others within `ttl`). Pricing reads the result (`registry.ModelOverlay`) through the
run's task (`registry.MODEL_OVERLAY`), so every place a model call is priced uses the organisation's prices
(tests/test_org_models.py lists them).
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Organization, OrgModel, Project
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import ModelInfo, ModelOverlay, Unpriced, default_registry, model_info
from agentcanvas.validation import allow_lists
from agentcanvas.validation.allow_lists import AllowLists

KEY = "model_registry"  # Organization.settings: how models without a price are counted
UNPRICED_CODE = "E100"
UNPRICED_POLICY = "Models without a price"
FIELDS = (
    "label", "price_in_per_mtok", "price_out_per_mtok", "price_cache_read_per_mtok", "price_cache_write_per_mtok",
    "context_window", "vision", "tools", "reasoning", "retires", "replacement", "region", "zero_retention",
)  # fmt: skip


class RegistrySettings(BaseModel):
    unpriced: Unpriced = Field(
        default="ignore",
        description="a model without a price: ignore (its calls count nothing, as before), price (charge "
        "unpriced_price), refuse (a run under a USD limit that may call it is refused)",
    )
    unpriced_price: tuple[float, float] | None = Field(
        default=None, description="[input, output] USD per million tokens, charged for a model without a price (price)"
    )


def settings_of(org_settings: dict[str, Any] | None) -> RegistrySettings:
    """What an organisation's settings say (nothing, or a damaged value: the defaults, as before)."""
    raw = (org_settings or {}).get(KEY)
    if not isinstance(raw, dict):
        return RegistrySettings()
    try:
        return RegistrySettings.model_validate(raw)
    except ValidationError:
        return RegistrySettings()


def ignore_allowed() -> bool:
    """Whether calls of a model without a price may go uncounted here: not in the enterprise profile."""
    from agentcanvas.security import profile
    from agentcanvas.services import projects

    server = getattr(projects.CURRENT, "settings", None)
    return server is None or not profile.enforced(server)


def in_force(org_settings: dict[str, Any] | None) -> RegistrySettings:
    """An organisation's settings as this server applies them."""
    own = settings_of(org_settings)
    counted = own.unpriced == "refuse" or (own.unpriced == "price" and own.unpriced_price is not None)
    return own if counted or ignore_allowed() else own.model_copy(update={"unpriced": "refuse"})


def provider_of(model_id: str) -> str:
    return model_id.partition(":")[0]


def info_of(row: OrgModel) -> ModelInfo:
    """A row as the catalogue entry it makes: the catalogue's entry with the row's values in place (a field the row
    leaves empty keeps the catalogue's), or, for a model of the organisation's own, the row alone."""
    base = default_registry().model(row.model_id)
    given = {f: getattr(row, f) for f in FIELDS if getattr(row, f) is not None}
    if base is not None:
        return base.model_copy(update=given)
    given.setdefault("label", row.model_id.partition(":")[2] or row.model_id)
    return ModelInfo(id=row.model_id, provider=provider_of(row.model_id), **given)


def overlay_of(rows: list[OrgModel], org_settings: dict[str, Any] | None) -> ModelOverlay:
    own = in_force(org_settings)
    models = {r.model_id: info_of(r) for r in rows}
    dump = json.dumps(
        [[m.model_dump(mode="json") for m in models.values()], own.model_dump(mode="json")], sort_keys=True
    )
    return ModelOverlay(
        models=models, unpriced=own.unpriced, fallback=own.unpriced_price,
        revision=hashlib.sha256(dump.encode()).hexdigest()[:16],
    )  # fmt: skip


async def load(session: AsyncSession, org_id: str) -> tuple[ModelOverlay, AllowLists]:
    """The organisation's registry and approved lists, read now."""
    rows = list((await session.scalars(select(OrgModel).where(OrgModel.org_id == org_id))).all())
    own = await session.scalar(select(Organization.settings).where(Organization.id == org_id))
    return overlay_of(rows, own), allow_lists.of(own)


async def load_for_project(session: AsyncSession, project_id: str) -> tuple[ModelOverlay, AllowLists]:
    org_id = await session.scalar(select(Project.org_id).where(Project.id == project_id))
    if org_id is None:
        return ModelOverlay(), AllowLists()
    return await load(session, org_id)


def priced(info: ModelInfo | None) -> bool:
    return info is not None and info.price_in_per_mtok is not None and info.price_out_per_mtok is not None


def unpriced(model: str, overlay: ModelOverlay) -> bool:
    """Whether a call to `model` counts nothing in USD here: no price, and no fallback price charged."""
    if overlay.unpriced == "price" and overlay.fallback is not None:
        return False
    return not priced(model_info(model, overlay))


def models_of(wf: Workflow, path: str = "") -> Iterator[tuple[str, str]]:
    """(the block's name, the model) of every model a run of `wf` may call: each AI model block's model and backup
    models, subgraphs included (a routed block's chosen model is its `model` by then)."""
    for r in wf.resources:
        if not r.type.startswith("model."):
            continue
        for model in [r.config.get("model"), *(r.config.get("fallbacks") or [])]:
            if model:
                yield path + r.name, str(model)
    for n in wf.nodes:
        if n.type != "core.subgraph" or n.disabled:
            continue
        try:
            inner = wf.subworkflow(n)
        except ValidationError:
            continue
        yield from models_of(inner, f"{path}{n.name}/")


def usd_budget(wf: Workflow) -> bool:
    b = wf.settings.budget
    return b is not None and any(
        v is not None for v in (b.max_cost_usd, b.thread_max_cost_usd, b.daily_max_cost_usd, b.monthly_max_cost_usd)
    )


def unpriced_refusal(found: list[tuple[str, str]], why: str) -> Any:
    from agentcanvas.services.policy_gate import PolicyRefused

    names = ", ".join(dict.fromkeys(m for _, m in found))
    first_block = found[0][0]
    return PolicyRefused(
        f"refused by your organisation's policy '{UNPRICED_POLICY}': '{first_block}' may call {names}, which has no "
        f"price, and {why}; an admin sets its price in Settings > Models",
        policies=[UNPRICED_POLICY],
        errors=[{"code": UNPRICED_CODE, "message": f"'{b}' may call {m}, which has no price", "node_id": None}
                for b, m in found],
    )  # fmt: skip


@dataclass
class Cached:
    until: float
    overlay: ModelOverlay
    lists: AllowLists


class OrgModels:
    """The organisations' model registries on this server, each read at most every `ttl` seconds; and a runner
    start check (runtime/runner.py `start_checks`) that gives each run its organisation's registry (its prices) and,
    when the organisation refuses models without a price, refuses a run under a USD limit that may call one."""

    def __init__(self, db: Any, caps: Any = None, ttl: float = 5.0):
        self.db, self.caps, self.ttl = db, caps, ttl
        self._orgs: dict[str, Cached] = {}
        self._projects: dict[str, str] = {}  # project id -> its organisation's (a project never moves)

    def forget(self, org_id: str | None = None) -> None:
        if org_id is None:
            self._orgs.clear()
        else:
            self._orgs.pop(org_id, None)

    async def of_org(self, org_id: str | None) -> tuple[ModelOverlay, AllowLists]:
        if not org_id:
            return ModelOverlay(), AllowLists()
        now = time.monotonic()
        hit = self._orgs.get(org_id)
        if hit is not None and hit.until >= now:
            return hit.overlay, hit.lists
        async with self.db.sessionmaker() as s:
            overlay, lists = await load(s, org_id)
        self._orgs[org_id] = Cached(now + self.ttl, overlay, lists)
        if len(self._orgs) > 1000:
            self._orgs = {k: v for k, v in self._orgs.items() if v.until >= now}
        return overlay, lists

    async def org_of(self, project_id: str | None) -> str | None:
        if not project_id:
            return None
        if project_id not in self._projects:
            async with self.db.sessionmaker() as s:
                org_id = await s.scalar(select(Project.org_id).where(Project.id == project_id))
            if org_id is None:
                return None
            if len(self._projects) > 10_000:
                self._projects.clear()
            self._projects[project_id] = org_id
        return self._projects[project_id]

    async def of_project(self, project_id: str | None) -> tuple[ModelOverlay, AllowLists]:
        return await self.of_org(await self.org_of(project_id))

    async def capped(self, project_id: str | None) -> bool:
        """Whether a spending cap (the organisation's or the project's) binds this project's spending."""
        return self.caps is not None and await self.caps.config(project_id) is not None

    async def refuse_unpriced(self, project_id: str | None, model: str, overlay: ModelOverlay) -> None:
        """For a model call outside a run (a Copilot answer, an AI judge): refused when the organisation refuses
        models without a price, `model` has none and a spending cap binds the project."""
        if overlay.unpriced == "refuse" and unpriced(model, overlay) and await self.capped(project_id):
            raise unpriced_refusal([("this call", model)], "a spending cap counts what is spent here")

    async def __call__(self, start: Any) -> list[dict[str, Any]]:
        overlay, _ = await self.of_org(start.org_id)
        start.changes["models"] = overlay
        if overlay.unpriced != "refuse" or start.handed_over:
            return []
        found = [(b, m) for b, m in models_of(start.workflow) if unpriced(m, overlay)]
        if not found:
            return []
        if usd_budget(start.workflow):
            raise unpriced_refusal(found, "the workflow's cost budget counts USD")
        if await self.capped(start.project_id):
            raise unpriced_refusal(found, "a spending cap counts what runs here spend")
        return []
