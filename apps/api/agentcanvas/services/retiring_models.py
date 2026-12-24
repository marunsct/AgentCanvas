"""Which of an organisation's workflows use a retiring model, and replacing it in them (AIQ-06b, Settings > Models).

A model retires on the day the catalogue gives (the provider stops serving it) or the day the organisation set in its
model registry (services/org_models.py), which also names the model to move to. The editor warns about each block
that uses one (W023); this report looks across every project of the organisation at once:

- each **draft** whose AI model blocks use it: as their model, a backup model, or one to pick from;
- each **published version** (a deployment) that uses it: replacing it in the draft does not change what is live
  until the draft is published again;
- each **project whose model** it is (blocks that follow the project's model use whatever that is).

**Replace** saves each draft that uses the model as an edit (a new draft version, as any edit): the model becomes the
replacement wherever a block names it (a replacement from another provider uses that provider's own key and address,
as a backup model does: the block's own key and address are dropped, like a routed model's). Blocks that follow the
project's model are left alone (the project's model is changed in the project's Settings > Models), and nothing
published changes.
"""

from __future__ import annotations

import copy
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Deployment, Project, WorkflowRow, WorkflowVersion
from agentcanvas.registry import ModelInfo, ModelOverlay, default_registry
from agentcanvas.services import routing
from agentcanvas.services.workflows import PROJECT_MODEL, model_blocks

PAGE = 200  # workflows (and deployments) read at a time
LISTS = ("fallbacks", "cheapest_of")  # a block's other models: its backups and the ones it picks from
ROLES = {"model": "model", "fallbacks": "backup", "cheapest_of": "to pick from"}


def retiring(overlay: ModelOverlay) -> dict[str, ModelInfo]:
    """Every model with a retirement day: the catalogue's, as the organisation set them, and its own."""
    infos = {m.id: m for m in default_registry().models()} | overlay.models
    return {k: v for k, v in infos.items() if v.retires is not None}


def uses(doc: Any, models: set[str] | dict[str, Any]) -> Iterator[tuple[str, str, str, bool]]:
    """(block name, model, its role there, whether the block follows the project's model) for each place a model
    block of the workflow document (subgraphs included) names one of `models`."""
    for block in model_blocks(doc):
        config = block["config"]
        name = str(block.get("name") or block.get("id") or "")
        follows = bool(config.get(PROJECT_MODEL))
        if (model := config.get("model")) in models:
            yield name, str(model), "model", follows
        for key in LISTS:
            for m in config.get(key) or []:
                if m in models:
                    yield name, str(m), ROLES[key], False


def replaced(doc: dict[str, Any], model: str, replacement: str) -> tuple[dict[str, Any], int, int]:
    """The document with `model` replaced by `replacement` in every model block that names it, how many blocks
    changed, and how many were left because they follow the project's model."""
    out = copy.deepcopy(doc)
    changed = left = 0
    for block in model_blocks(out):
        config = block["config"]
        touched = False
        if config.get("model") == model:
            if config.get(PROJECT_MODEL):
                left += 1
            else:
                routing.switch(config, replacement)  # another provider's model: never the block's key or address
                touched = True
        for key in LISTS:
            listed = config.get(key)
            if not isinstance(listed, list) or model not in listed:
                continue
            config[key] = list(dict.fromkeys(replacement if m == model else m for m in listed))
            touched = True
        if touched and isinstance(config.get("fallbacks"), list):  # a model is never its own backup
            config["fallbacks"] = [m for m in config["fallbacks"] if m != config.get("model")]
        changed += touched
    return out, changed, left


@dataclass
class Use:
    workflow_id: str
    workflow_name: str
    project_id: str
    project_name: str
    blocks: list[str] = field(default_factory=list)  # "name (role)"
    follows_project_model: bool = False
    environments: list[str] = field(default_factory=list)  # deployments whose published version uses it


@dataclass
class Retiring:
    info: ModelInfo
    workflows: dict[str, Use] = field(default_factory=dict)
    projects: list[tuple[str, str]] = field(default_factory=list)  # (id, name) of projects whose model it is

    @property
    def retired(self) -> bool:
        return self.info.retires is not None and self.info.retires <= datetime.now(UTC).date()


async def _workflow_pages(session: AsyncSession, org_id: str) -> AsyncIterator[Sequence[Any]]:
    after = ""
    while True:
        q = (
            select(WorkflowRow.id, WorkflowRow.name, WorkflowRow.draft_ir, Project.id, Project.name)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(Project.org_id == org_id, WorkflowRow.id > after)
            .order_by(WorkflowRow.id)
            .limit(PAGE)
        )
        rows = (await session.execute(q)).all()
        if not rows:
            return
        yield rows
        if len(rows) < PAGE:
            return
        after = rows[-1][0]


async def report(session: AsyncSession, org_id: str, overlay: ModelOverlay) -> list[Retiring]:
    """The retiring models the organisation's workflows, deployments or projects use, soonest first."""
    found = {m: Retiring(info) for m, info in retiring(overlay).items()}
    if not found:
        return []
    names: dict[str, tuple[str, str, str]] = {}  # workflow id -> (name, project id, project name)
    async for rows in _workflow_pages(session, org_id):
        for wf_id, wf_name, draft, project_id, project_name in rows:
            names[wf_id] = (wf_name, project_id, project_name)
            for block, model, role, follows in uses(draft, found):
                use = found[model].workflows.setdefault(wf_id, Use(wf_id, wf_name, project_id, project_name))
                label = f"{block} ({role})" if role != "model" else block
                if label not in use.blocks:
                    use.blocks.append(label)
                use.follows_project_model |= follows
    after = ""
    while True:  # what is live: each deployment's published version
        q = (
            select(Deployment.id, Deployment.workflow_id, Deployment.environment, WorkflowVersion.ir)
            .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
            .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(Project.org_id == org_id, Deployment.id > after)
            .order_by(Deployment.id)
            .limit(PAGE)
        )
        rows = (await session.execute(q)).all()
        for _, wf_id, environment, ir in rows:
            if wf_id not in names:
                continue
            wf_name, project_id, project_name = names[wf_id]
            for model in {m for _, m, _, _ in uses(ir, found)}:
                use = found[model].workflows.setdefault(wf_id, Use(wf_id, wf_name, project_id, project_name))
                if environment not in use.environments:
                    use.environments.append(environment)
        if len(rows) < PAGE:
            break
        after = rows[-1][0]
    projects = await session.execute(select(Project.id, Project.name, Project.settings).where(Project.org_id == org_id))
    for project_id, project_name, settings in projects.all():
        default = ((settings or {}).get("default_model") or {}) if isinstance(settings, dict) else {}
        if isinstance(default, dict) and (model := default.get("model")) in found:
            found[model].projects.append((project_id, project_name))
    used = [r for r in found.values() if r.workflows or r.projects]
    return sorted(used, key=lambda r: (r.info.retires or date.max, r.info.id))


async def using(session: AsyncSession, org_id: str, model: str, only: set[str] | None = None) -> list[str]:
    """The ids of the organisation's workflows whose draft uses `model` (of `only`, when given)."""
    out: list[str] = []
    async for rows in _workflow_pages(session, org_id):
        out += [r[0] for r in rows if (only is None or r[0] in only) and any(True for _ in uses(r[2], {model}))]
    return out
