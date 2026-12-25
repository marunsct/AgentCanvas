"""Which model a version runs where its blocks follow the project's model: the one the project had when it was saved.

A draft follows the project (`use_project_model`, services/workflows.py): each of its runs takes the project's model as
it is then. A version is what was tested, gated and approved, so it keeps the model instead: saving one writes the
project's model into those blocks (model, address, the name of the key's secret) and drops the flag. Whatever runs,
evaluates, gates or exports the version's workflow then finds a plain model block, and changing the project's model
changes nothing that is live. `WorkflowVersion.project_model` says which model was kept and holds the blocks as the
draft had them, so restoring the version gives back a draft that follows the project.

What is evaluated before a version exists (a publish's tests and gate, an experiment on the draft, a red-team run) is
resolved the same way first (`resolved`), so its hash names the model: evidence made with another model does not count.

Versions saved before this keep the flag: they go on following the project's model until the workflow is published
again (`WorkflowVersion.model_pinned` false and a block that follows: `runs_live_model`).
"""

from __future__ import annotations

import copy
from collections import OrderedDict
from collections.abc import Iterable, Iterator
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Deployment, WorkflowRow, WorkflowVersion
from agentcanvas.ir.models import Workflow
from agentcanvas.services.workflows import (
    PROJECT_MODEL,
    PROJECT_MODEL_KEYS,
    follows_project_model,
    project_default_model,
    with_project_model,
)

PAGE = 100  # drafts read at a time


def _blocks(doc: Any, path: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    """Every model block with the ids that lead to it (a group of steps' own, then the block's)."""
    if isinstance(doc, list):
        for x in doc:
            yield from _blocks(x, path)
    elif isinstance(doc, dict):
        here = f"{path}/{doc['id']}" if path and isinstance(doc.get("id"), str) else str(doc.get("id") or path)
        if doc.get("type") == "model.chat" and isinstance(doc.get("config"), dict):
            yield here, doc
        for v in doc.values():
            yield from _blocks(v, here)


def resolved(wf: Workflow, default: dict[str, Any] | None) -> Workflow:
    """`wf` as a version of it runs: the blocks that follow the project's model name it (`default`; None: the copy
    each keeps). Unchanged when none follows it."""
    return with_project_model(wf, default, export=True)


def pin(doc: dict[str, Any], default: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The draft `doc` as a version keeps it, and what `WorkflowVersion.project_model` says of it (None: no block
    follows the project's model)."""
    if not follows_project_model(doc):
        return doc, None
    before = {path: copy.deepcopy(b["config"]) for path, b in _blocks(doc) if b["config"].get(PROJECT_MODEL)}
    kept = {k: v for k, v in (default or {}).items() if k in PROJECT_MODEL_KEYS}
    out = resolved(Workflow.model_validate(doc), default).model_dump(mode="json")
    return out, {**kept, "blocks": before}


def as_draft(v: WorkflowVersion) -> dict[str, Any]:
    """The version's workflow as the draft it was saved from had it: its blocks follow the project's model again."""
    before = (v.project_model or {}).get("blocks") or {}
    if not before:
        return v.ir
    doc = copy.deepcopy(v.ir)
    for path, block in _blocks(doc):
        if path in before:
            block["config"] = copy.deepcopy(before[path])
    return doc


def model_kept(kept: dict[str, Any] | None) -> str | None:
    """The model a version's blocks kept in place of the project's, from its `project_model`; of a project that had
    none, the copies the blocks held."""
    if not kept:
        return None
    if model := kept.get("model"):
        return str(model)
    return ", ".join(sorted({str(c["model"]) for c in (kept.get("blocks") or {}).values() if c.get("model")})) or None


# ------------------------------------------------------------------------------------- versions from before ----
_FOLLOWS: OrderedDict[str, bool] = OrderedDict()  # version id -> whether a block follows (a version never changes)


def runs_live_model(v: WorkflowVersion) -> bool:
    """A version saved before versions kept the project's model, with a block that follows it: its runs use the
    project's model as it is now, until the workflow is published again."""
    if v.model_pinned:
        return False
    if v.id not in _FOLLOWS:
        _FOLLOWS[v.id] = follows_project_model(v.ir)
        while len(_FOLLOWS) > 5000:
            _FOLLOWS.popitem(last=False)
    return _FOLLOWS[v.id]


async def live_model_of(s: AsyncSession, version_ids: Iterable[str]) -> set[str]:
    """Of these versions, those `runs_live_model` is true of. Reads the workflow only of unpinned ones."""
    ids = set(version_ids)
    if not ids:
        return set()
    q = select(WorkflowVersion.id).where(WorkflowVersion.id.in_(ids), WorkflowVersion.model_pinned.is_(False))
    unpinned = list((await s.scalars(q)).all())
    found = {i for i in unpinned if _FOLLOWS.get(i)}
    if unknown := [i for i in unpinned if i not in _FOLLOWS]:
        for v in (await s.scalars(select(WorkflowVersion).where(WorkflowVersion.id.in_(unknown)))).all():
            if runs_live_model(v):
                found.add(v.id)
    return found


# --------------------------------------------------------------------------- what a change of the model reaches ----
class ModelFollower(BaseModel):
    """One live deployment whose version has blocks that were made to follow the project's model."""

    workflow_id: str
    workflow_name: str
    deployment_id: str
    environment: str
    semver: str
    model: str | None = Field(description="the model its version kept; none: it follows the project's model")
    follows: bool = Field(
        description="its version was saved before versions kept the project's model: a change reaches it at once, "
        "until the workflow is published again"
    )
    current: bool = Field(description="it runs the project's model as it is now")


class ModelReach(BaseModel):
    model: str | None = Field(description="the project's model now")
    drafts: int = Field(
        description="workflows whose draft follows the project's model: a change reaches their next run"
    )
    deployments: list[ModelFollower] = Field(
        description="live deployments with blocks made to follow the project's model"
    )


def _same(kept: dict[str, Any] | None, default: dict[str, Any] | None) -> bool:
    """The model and its address: a version that kept another one of either runs something else."""
    return all(((kept or {}).get(k) or None) == ((default or {}).get(k) or None) for k in ("model", "base_url"))


def other_model(v: WorkflowVersion | None, default: dict[str, Any] | None) -> str | None:
    """The model the version kept, when the project has another one (or another address for it) now."""
    if v is None or not v.project_model or default is None or _same(v.project_model, default):
        return None
    return model_kept(v.project_model)


async def reach(s: AsyncSession, project_id: str) -> ModelReach:
    """What follows the project's model, and which live versions kept which model of it."""
    default = await project_default_model(s, project_id)
    drafts, after = 0, ""
    while True:  # a page at a time: a draft is a whole document
        q = select(WorkflowRow.id, WorkflowRow.draft_ir).where(
            WorkflowRow.project_id == project_id, WorkflowRow.id > after
        )
        page = (await s.execute(q.order_by(WorkflowRow.id).limit(PAGE))).all()
        drafts += sum(follows_project_model(ir) for _, ir in page)
        if len(page) < PAGE:
            break
        after = page[-1][0]
    q2 = (
        select(Deployment.id, Deployment.environment, WorkflowRow.id, WorkflowRow.name, WorkflowVersion.id,
               WorkflowVersion.semver, WorkflowVersion.project_model)
        .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
        .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
        .where(WorkflowRow.project_id == project_id, Deployment.active.is_(True))
        .order_by(WorkflowRow.name, WorkflowRow.id, Deployment.environment)
    )  # fmt: skip
    rows = (await s.execute(q2)).all()
    live = await live_model_of(s, [r[4] for r in rows])
    out = []
    for dep_id, environment, wf_id, name, version_id, semver, kept in rows:
        follows = version_id in live
        if not kept and not follows:
            continue  # its blocks name their own models
        out.append(ModelFollower(
            workflow_id=wf_id, workflow_name=name, deployment_id=dep_id, environment=environment, semver=semver,
            model=None if follows else model_kept(kept), follows=follows,
            current=follows or default is None or _same(kept, default),
        ))  # fmt: skip
    return ModelReach(model=(default or {}).get("model"), drafts=drafts, deployments=out)
