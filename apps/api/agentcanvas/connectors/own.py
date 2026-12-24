"""An organisation's own connectors (made from an OpenAPI document, `org_connector.manifest`) as canvas blocks.

What reads a business app block (the validator, blast radius, the runtime, exports) is synchronous and is handed no
organisation, so whoever knows the organisation reads its manifests first and names them for a stretch of work:

    mine = await own.of_project(session, project_id, wf)   # one organisation's, for the connectors `wf` names
    with own.using(mine):
        ...                                                # `blocks.manifest_of` finds them here, and only here

Tenants stay apart because nothing is looked up by connector id alone: outside `using` no organisation's own connector
resolves, and inside it only those of the organisation it was read for (a context variable: the request's or run's own
task and what it starts). Every read asks the database for that organisation's rows, so a connector switched off,
replaced or removed on any server counts from the next request or run start, with nothing to invalidate. Only the
parsing is kept between reads, under the organisation, the connector and a hash of the manifest itself.
A workflow that names no such connector costs no query.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
from collections import OrderedDict
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.connectors.manifest import Manifest, builtin, parse
from agentcanvas.db.models import OrgConnector, Project, WorkflowRow
from agentcanvas.errors import InvalidInput, WorkflowHasErrors
from agentcanvas.ir.models import Workflow

BLOCKS = ("connector.app", "connector.action")
PARSED_KEPT = 256


@dataclass(frozen=True)
class Own:
    """One organisation's own connectors, as read for one workflow."""

    org_id: str | None = None
    manifests: dict[str, Manifest] = field(default_factory=dict)  # those that are switched on
    why_not: dict[str, str] = field(default_factory=dict)  # connector id -> why a block cannot use it
    hashes: dict[str, str] = field(default_factory=dict)  # of `manifests`, by connector id


CURRENT: ContextVar[Own | None] = ContextVar("agentcanvas_own_connectors", default=None)
# (organisation, connector, hash of the manifest) -> the manifest; None: this version cannot use it
_parsed: OrderedDict[tuple[str, str, str], Manifest | None] = OrderedDict()


@contextlib.contextmanager
def using(mine: Own | None) -> Iterator[None]:
    """Business app blocks find this organisation's own connectors inside the block (None: no organisation's)."""
    token = CURRENT.set(mine)
    try:
        yield
    finally:
        CURRENT.reset(token)


def find(connector_id: str) -> Manifest | None:
    mine = CURRENT.get()
    return mine.manifests.get(connector_id) if mine is not None else None


def why_not(connector_id: Any, mine: Own | None = None) -> str:
    """Why a block's connector does not resolve, to follow "'<block>': "."""
    mine = mine or CURRENT.get()
    said = mine.why_not.get(str(connector_id)) if mine is not None else None
    return said or f"this server has no business app '{connector_id}'"


# ---------------------------------------------------------------------------------------- what a workflow names ----
def _named(wf: Any, *, active: bool = False) -> list[tuple[str | None, str, str]]:
    """(block id, block name, connector id) of each business app block whose connector AgentCanvas does not ship, in
    a workflow or its document, groups of steps included. `active`: those of steps that are not switched off."""
    if isinstance(wf, Workflow):
        found = [(e.id, e.name, e.type, e.config, False) for e in wf.resources]
        found += [(n.id, n.name, n.type, n.config, bool(n.disabled)) for n in wf.nodes]
    elif isinstance(wf, dict):
        items = [e for key in ("resources", "nodes") for e in wf.get(key) or [] if isinstance(e, dict)]
        found = [
            (e.get("id"), str(e.get("name") or ""), str(e.get("type")), e.get("config"), bool(e.get("disabled")))
            for e in items
        ]
    else:
        return []
    out: list[tuple[str | None, str, str]] = []
    for id_, name, type_, config, off in found:
        if not isinstance(config, dict) or (active and off):
            continue
        connector = config.get("connector")
        if type_ in BLOCKS and isinstance(connector, str) and connector and connector not in builtin():
            out.append((id_, name, connector))
        elif type_ == "core.subgraph":  # the step on this canvas stands for what is inside it
            out += [(id_, f"{name}/{n}", c) for _, n, c in _named(config.get("workflow"), active=active)]
    return out


def stamp(wf: Any) -> str:
    """Which of the organisation's own connectors `wf` was read with here: part of the key of whatever is kept that
    was built from them ('' when it uses none)."""
    ids = sorted({c for _, _, c in _named(wf)})
    if not ids:
        return ""
    mine = CURRENT.get() or Own()
    return json.dumps([mine.org_id, [[c, mine.hashes.get(c)] for c in ids]])


# ------------------------------------------------------------------------------------------------------- reading ----
def _read(org_id: str, connector_id: str, data: dict[str, Any]) -> tuple[Manifest | None, str]:
    """The manifest (None: this version cannot use it) and its hash."""
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    key = (org_id, connector_id, digest)
    if key not in _parsed:
        try:
            m: Manifest | None = parse(data)
            if m is not None and (m.id != connector_id or m.hooks):  # only AgentCanvas's own connectors run code
                m = None
        except (InvalidInput, ValidationError, ValueError):
            m = None
        _parsed[key] = m
        while len(_parsed) > PARSED_KEPT:
            _parsed.popitem(last=False)
    _parsed.move_to_end(key)
    return _parsed[key], digest


async def load(session: AsyncSession, org_id: str | None, wf: Any) -> Own:
    """The organisation's own connectors that `wf` (a workflow or its document) names, as they are now."""
    ids = sorted({c for _, _, c in _named(wf)})
    if not ids or org_id is None:
        return Own(org_id)
    mine = Own(org_id)
    rows = await session.execute(  # columns, not rows kept in the session: always what the database holds now
        select(OrgConnector.connector_id, OrgConnector.enabled, OrgConnector.manifest).where(
            OrgConnector.org_id == org_id, OrgConnector.connector_id.in_(ids)
        )
    )
    held = {cid: (on, data) for cid, on, data in rows.all() if data}
    for cid in ids:
        if cid not in held:
            mine.why_not[cid] = (
                f"this server has no business app '{cid}', and your organisation has no connector of its own by that id"
            )
            continue
        on, data = held[cid]
        title = str(data.get("title") or cid)[:100] if isinstance(data, dict) else cid
        if not on:
            mine.why_not[cid] = (
                f"your organisation's own connector '{title}' is switched off (an admin switches it on in Settings > "
                "Connectors)"
            )
            continue
        m, digest = _read(org_id, cid, data)
        if m is None:
            mine.why_not[cid] = (
                f"your organisation's own connector '{title}' cannot be read by this version of AgentCanvas (an admin "
                "imports it again in Settings > Connectors)"
            )
            continue
        mine.manifests[cid], mine.hashes[cid] = m, digest
    return mine


async def of_project(session: AsyncSession, project_id: str | None, wf: Any) -> Own:
    if not project_id or not _named(wf):
        return Own()
    return await load(session, await session.scalar(select(Project.org_id).where(Project.id == project_id)), wf)


async def of_workflow(session: AsyncSession, wf: Workflow) -> Own:
    """As `of_project`, for the project the saved workflow is in."""
    if not _named(wf):
        return Own()
    return await of_project(
        session, await session.scalar(select(WorkflowRow.project_id).where(WorkflowRow.id == wf.id)), wf
    )


def refuse(mine: Own, wf: Workflow) -> None:
    """Refuse to run `wf` when a block that would run names a connector that does not resolve for its organisation."""
    errors = [
        {"code": "E060", "message": f"'{name}': {why_not(cid, mine)}", "node_id": id_}
        for id_, name, cid in _named(wf, active=True)
        if cid not in mine.manifests
    ]
    if errors:
        raise WorkflowHasErrors(f"this workflow cannot run: {errors[0]['message']}", errors=errors)
