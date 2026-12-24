"""Whether a business app works for runs no person starts, and who can set it up (FIX-10): the wizards say it when a job
is made, the Go-live checklist before it starts by itself, the Copilot when it proposes a step.

An app needs two things an admin does in Settings > Connectors: switching it on for the organisation, and connecting
the organisation's service connection, which schedules, triggers and published workflows use."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import connectors
from agentcanvas.connectors import auth
from agentcanvas.db.models import AppUser, Membership, OAuthConnection, OrgConnector
from agentcanvas.errors import DomainError
from agentcanvas.services import oauth

Problem = Literal["gone", "off", "missing", "reconnect"]
ASK = 3  # admins named at most


@dataclass(frozen=True)
class AppState:
    connector: str
    title: str
    problem: Problem | None = None  # None: it is on, and the organisation is connected

    @property
    def why(self) -> str:
        """What is in the way, in a sentence."""
        if self.problem == "gone":
            return f"There is no app '{self.title}' any more."
        if self.problem == "off":
            return f"{self.title} is not switched on for your organisation."
        if self.problem == "missing":
            return f"{self.title} is not connected for your organisation."
        if self.problem == "reconnect":
            return f"Your organisation's connection to {self.title} has expired: it must be connected again."
        return f"{self.title} is connected for your organisation."


async def states(s: AsyncSession, org_id: str, ids: Iterable[str]) -> dict[str, AppState]:
    """Each of these apps' state for the organisation."""
    wanted = list(dict.fromkeys(ids))
    if not wanted:
        return {}
    rows = {r.connector_id: r for r in await s.scalars(select(OrgConnector).where(OrgConnector.org_id == org_id))}
    found = await s.execute(
        select(OAuthConnection.resource, OAuthConnection.status).where(
            OAuthConnection.org_id == org_id, OAuthConnection.owner == oauth.SERVICE,
            OAuthConnection.resource.in_([auth.resource_for(c) for c in wanted]),
        )
    )  # fmt: skip
    service = {resource: status for resource, status in found.all()}
    out: dict[str, AppState] = {}
    for cid in wanted:
        row = rows.get(cid)
        try:
            title = connectors.manifest_for(cid, row).title
        except DomainError:
            out[cid] = AppState(cid, cid, "gone")
            continue
        status = service.get(auth.resource_for(cid))
        problem: Problem | None = (
            "off" if row is None or not row.enabled
            else "missing" if status is None else None if status == "active" else "reconnect"
        )  # fmt: skip
        out[cid] = AppState(cid, title, problem)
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
        return "An admin does it in Settings > Connectors."
    names = admins[0] if len(admins) == 1 else f"{', '.join(admins[:-1])} or {admins[-1]}"
    return f"An admin ({names}) does it in Settings > Connectors."
