"""Whether a business app works for runs no person starts, and who can set it up (FIX-10): the wizards say it when a job
is made, the Go-live checklist before it starts by itself, the Copilot when it proposes a step.

An app needs two things an admin does in Settings > Connectors: switching it on for the organisation, and connecting
the organisation's service connection, which schedules, triggers and published workflows use. When the organisation
keeps a list of approved connectors (Settings > Policies) that refuses the others, it must be on it too."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import connectors
from agentcanvas.connectors import named
from agentcanvas.db.models import AppUser, Membership, Organization, OrgConnector
from agentcanvas.errors import DomainError
from agentcanvas.i18n import said
from agentcanvas.validation import allow_lists

Problem = Literal["gone", "off", "unapproved", "missing", "reconnect", "choose"]
ASK = 3  # admins named at most


@dataclass(frozen=True)
class AppState:
    connector: str
    title: str
    problem: Problem | None = None  # None: it is on, and the organisation is connected
    detail: str = ""  # `choose`: why none of the organisation's connections to it can be used here

    @property
    def why(self) -> str:
        """What is in the way, in a sentence (`i18n.tell` says it in another language)."""
        if self.problem == "choose":
            return said("appstate.choose", app=self.title, detail=self.detail)
        return said(f"appstate.{self.problem or 'ok'}", app=self.title)


async def states(
    s: AsyncSession, org_id: str, ids: Iterable[str], *, project_id: str | None = None,
    names: Mapping[str, Iterable[str | None]] | None = None,
) -> dict[str, AppState]:  # fmt: skip
    """Each of these apps' state for the organisation, and for this project: whether the connections its steps would use
    (`names`, by app; None in it, or an app left out: the default one) are there and work."""
    wanted = list(dict.fromkeys(ids))
    if not wanted:
        return {}
    rows = {r.connector_id: r for r in await s.scalars(select(OrgConnector).where(OrgConnector.org_id == org_id))}
    lists = allow_lists.of(await s.scalar(select(Organization.settings).where(Organization.id == org_id)))
    service = await named.load(s, org_id, wanted)
    out: dict[str, AppState] = {}
    for cid in wanted:
        row = rows.get(cid)
        try:
            title = connectors.manifest_for(cid, row).title
        except DomainError:
            out[cid] = AppState(cid, cid, "gone")
            continue
        if row is None or not row.enabled:
            out[cid] = AppState(cid, title, "off")
            continue
        if lists.mode == "block" and not allow_lists.app_approved(cid, lists):
            out[cid] = AppState(cid, title, "unapproved")
            continue
        mine = [c for c in service if c.connector == cid]
        picked = [
            named.choose(mine, title, name, project_id=project_id, environment=None, any_environment=True)
            for name in dict.fromkeys((names or {}).get(cid) or [None])
        ]
        wrong = next((p for p in picked if isinstance(p, named.Problem)), None)
        if wrong is not None:
            out[cid] = AppState(cid, title, "missing" if wrong.kind == "missing" else "choose", wrong.text)
        elif any(isinstance(p, named.Found) and p.status != "active" for p in picked):
            out[cid] = AppState(cid, title, "reconnect")
        else:
            out[cid] = AppState(cid, title)
    return out


async def who_to_ask(s: AsyncSession, org_id: str) -> list[str]:
    """The first few of the organisation's admins, by name (or address): who switches apps on and connects them."""
    rows = await s.execute(
        select(AppUser.display_name, AppUser.email)
        .join(Membership, Membership.user_id == AppUser.id)
        .where(
            Membership.org_id == org_id, Membership.role == "admin", Membership.accepted.is_(True),
            Membership.suspended.is_(False), Membership.support_until.is_(None),
        )
        .order_by(AppUser.created_at, AppUser.id)
        .limit(ASK)
    )  # fmt: skip
    return [who for name, email in rows.all() if (who := (name or email or "").strip())]


def asking(admins: list[str]) -> str:
    """Whom to turn to, for the end of a sentence about an app."""
    if not admins:
        return said("appstate.askAnAdmin")
    if len(admins) == 1:
        return said("appstate.ask", who=admins[0])
    return said("appstate.ask", who=said("appstate.or", some=", ".join(admins[:-1]), last=admins[-1]))
