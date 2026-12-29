"""The service operator's controls (OPS-7a): what every organisation on this server is, uses and may use.

Operators are the people whose verified email is in `AGENTCANVAS_OPERATOR_EMAILS`, signed in (an API token never
counts: a leaked one must not reach every organisation). They act across organisations, so their routes
(`api/v1/operator.py`) read with `rls.all_tenants`, and every call is recorded in the audit log of the organisation it
concerns (its own hash chain), so an organisation's admins see what the operator did and looked at:

- organisations: list, create (with a first admin invited), and one in detail (members, projects, runs in the last 30
  days, what runs now and waits, spending today and this month, bytes of attached files and exports, status);
- quotas: ceilings of the operator's own below the server's (`services/org_settings.py` applies the lower one);
- suspension: everything is refused as for an organisation being deleted (`services/offboarding.py`), its runs stop,
  and nothing is deleted; only an operator resumes it, also from inside it (`api/deps.py`). Apart from
  `suspended_at`, which an organisation's admin can take back;
- usage: runs and model calls outside runs, per organisation, project or day, as JSON or CSV (chargeback), counted as
  the spending report counts (`services/spending.py`: runs by the hour they started, deleted conversations from
  `spend_archive`);
- support access: a viewer seat for the operator in the organisation, ending by itself after at most three days;
  its admins see it among the members, with the reason, and may remove it sooner.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.adapters.langchain.actions import csv_safe
from agentcanvas.db import rls
from agentcanvas.db.models import (
    AppUser,
    AuditLog,
    Membership,
    ModelSpend,
    Organization,
    OrgExport,
    Project,
    Run,
    SpendArchive,
    StoredFile,
    Thread,
    WorkflowRow,
    new_org_notifier,
)
from agentcanvas.db.repositories import DEV_USER, AuditRepo, MemberRepo
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services import matura, org_settings
from agentcanvas.settings import Settings

DEV_EMAIL = "dev@localhost"  # the development admin's (dev sign-in): an operator when listed, for trying it out
MAX_SUPPORT_HOURS = 72
GROUPS = ("org", "project", "day")


# ------------------------------------------------------------------------------------------------- who ----
def email_of(settings: Settings, user: Any) -> str:
    if settings.auth_mode == "dev" and user.id == DEV_USER and not user.email:
        return DEV_EMAIL
    return user.email or ""


def operator_token(user: Any) -> bool:
    """A person's own API token made for the operator API alone (scope `operator`, SEC-5): never a service
    account's, never one that may also act in an organisation."""
    scopes = getattr(user, "scopes", None)
    return bool(user.token_id) and not getattr(user, "service_account_id", None) and scopes == {"operator"}


def is_operator(settings: Settings, user: Any) -> bool:
    """A signed-in person, or their operator token, whose email is among the operators' (checked at every request:
    taken off the list, their tokens stop too)."""
    if (user.token_id and not operator_token(user)) or not settings.operator_emails:
        return False
    email = email_of(settings, user).strip().lower()
    return bool(email) and email in {e.strip().lower() for e in settings.operator_emails}


def require(settings: Settings, user: Any) -> None:
    if user.token_id and not operator_token(user):
        raise Forbidden(
            "the operator API takes a sign-in, or an API token made for it alone (scope 'operator')",
            code="operator_only",
        )
    if not is_operator(settings, user):
        raise Forbidden("only the operators of this service (AGENTCANVAS_OPERATOR_EMAILS) may", code="operator_only")


async def keep_one(session: AsyncSession, settings: Settings, org_id: str, user_id: str | None = None) -> None:
    """Refuse (409) what would leave the service without an operator who can sign in: deleting the only open
    organisation its operators work in, or (`user_id`) taking the last of them out of it. Nobody could then reach
    the operator API to put it right. Nothing to keep when no operator is a member anywhere (the list names people
    who never signed in), in development (the built-in admin always signs in) or with Matura (it manages members)."""
    emails = {e.strip().lower() for e in settings.operator_emails} - {""}
    if not emails or settings.auth_mode in ("dev", "matura"):
        return
    q = (
        select(Membership.org_id, Membership.user_id)
        .join(AppUser, AppUser.id == Membership.user_id)
        .join(Organization, Organization.id == Membership.org_id)
        .where(func.lower(AppUser.email).in_(emails), ~AppUser.oidc_subject.startswith("pending:"))
        .where(Membership.accepted.is_(True), Membership.suspended.is_(False), Membership.support_until.is_(None))
        # one an operator suspended counts: they can still work from it (`api/deps.py`). One being deleted does not
        .where(Organization.suspended_at.is_(None), Organization.deleted_at.is_(None))
    )
    async with rls.all_tenants(session, "whether another operator works in another organisation"):
        seats = [(o, u) for o, u in (await session.execute(q)).all()]
    leaving = [s for s in seats if s[0] == org_id and user_id in (None, s[1])]
    if leaving and len(leaving) == len(seats):
        what = "deleting this organisation" if user_id is None else "removing this person"
        raise Conflict(
            f"{what} would leave nobody who can operate this service (AGENTCANVAS_OPERATOR_EMAILS): add another "
            "operator, or give this one a seat in another organisation, first",
            code="last_operator",
        )


async def record(
    db: Any, org_id: str, actor_id: str, action: str, target: str, detail: dict[str, Any], ip: str | None
) -> None:
    """An operator's read, in the audit log of the organisation it concerns (written before the answer is sent: no
    entry, no answer)."""
    async with db.sessionmaker() as s:
        async with rls.all_tenants(s, "an operator's read is recorded in the organisation it concerns"):
            await AuditRepo(s).add(
                AuditLog(org_id=org_id, actor_id=actor_id, action=action, target=target,
                         detail={"caller": "operator", **detail}, ip=ip)
            )  # fmt: skip


# ------------------------------------------------------------------------------------------ organisations ----
def status_of(org: Organization) -> str:
    if org.deleted_at is not None:
        return "deleted"
    if org.operator_suspended_at is not None:
        return "suspended"
    if org.suspended_at is not None:
        return "deleting"
    if matura.closed_reason(org.settings):
        return "closed_in_matura"
    return "active"


async def _counts(session: AsyncSession, org_ids: list[str]) -> tuple[dict[str, int], dict[str, int]]:
    members = dict(
        (await session.execute(
            select(Membership.org_id, func.count()).where(Membership.org_id.in_(org_ids)).group_by(Membership.org_id)
        )).all()
    )  # fmt: skip
    projects = dict(
        (await session.execute(
            select(Project.org_id, func.count()).where(Project.org_id.in_(org_ids)).group_by(Project.org_id)
        )).all()
    )  # fmt: skip
    return members, projects


def _summary(org: Organization, members: int, projects: int) -> dict[str, Any]:
    return {"id": org.id, "name": org.name, "status": status_of(org), "created_at": org.created_at,
            "members": members, "projects": projects}  # fmt: skip


async def list_orgs(session: AsyncSession, query: str | None, limit: int, offset: int) -> list[dict[str, Any]]:
    q = select(Organization).order_by(Organization.created_at, Organization.id)
    if query:
        like = f"%{query.lower().replace('%', '').replace('_', '')}%"
        q = q.where(func.lower(Organization.name).like(like) | func.lower(Organization.id).like(like))
    orgs = list((await session.scalars(q.offset(offset).limit(limit))).all())
    members, projects = await _counts(session, [o.id for o in orgs])
    return [_summary(o, members.get(o.id, 0), projects.get(o.id, 0)) for o in orgs]


async def create_org(session: AsyncSession, name: str, admin_email: str | None) -> dict[str, Any]:
    """A new organisation with a default project, and its first admin invited by email (they join at their first
    verified sign-in). Commits."""
    name = name.strip()
    if not name:
        raise InvalidInput("an organisation needs a name")
    org = Organization(id=new_id("org"), name=name)
    session.add(org)
    await session.flush()
    session.add(Project(id=new_id("prj"), org_id=org.id, name="Default project"))
    session.add(new_org_notifier(org.id))
    if admin_email:
        await MemberRepo(session).set_role(org.id, admin_email, "admin")
    await session.commit()
    return _summary(org, 1 if admin_email else 0, 1)


async def get_org(session: AsyncSession, org_id: str, *, lock: bool = False) -> Organization:
    org = await session.get(Organization, org_id, with_for_update=lock, populate_existing=lock)
    if org is None:
        raise NotFound(f"organisation '{org_id}' not found")
    return org


def _org_runs(org_id: str) -> Any:
    return (
        select(Run)
        .join(Thread, Thread.id == Run.thread_id)
        .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Project.org_id == org_id)
    )


async def org_detail(session: AsyncSession, server: Settings, org_id: str, now: datetime) -> dict[str, Any]:
    from agentcanvas.services.spending import spending

    org = await get_org(session, org_id)
    members = [
        {"user_id": u.id, "email": u.email, "role": m.role, "custom_role": m.custom_role, "accepted": m.accepted,
         "deactivated": m.suspended, "support_until": m.support_until}
        for u, m in await MemberRepo(session).list(org_id)
    ]  # fmt: skip
    projects = [
        {"id": p.id, "name": p.name, "created_at": p.created_at}
        for p in (await session.scalars(select(Project).where(Project.org_id == org_id).order_by(Project.name))).all()
    ]
    runs = _org_runs(org_id).subquery()
    runs_30d = await session.scalar(
        select(func.count()).select_from(runs).where(runs.c.started_at >= now - timedelta(days=30))
    )
    live = dict(
        (await session.execute(
            select(runs.c.queued, func.count()).where(runs.c.status == "running").group_by(runs.c.queued)
        )).all()
    )  # fmt: skip
    oldest = await session.scalar(
        select(func.min(runs.c.started_at)).where(runs.c.status == "running", runs.c.queued.is_(True))
    )
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    spent = {}
    for period, since in (("today", day), ("month", day.replace(day=1))):
        report = await spending(session, org_id, since, now, limit=1)
        spent[period] = round(report["total"]["cost_usd"] + sum(o["cost_usd"] for o in report["outside_runs"]), 6)
    files = await session.scalar(
        select(func.coalesce(func.sum(StoredFile.size), 0))
        .join(Project, Project.id == StoredFile.project_id)
        .where(Project.org_id == org_id)
    )
    exports = await session.scalar(
        select(func.coalesce(func.sum(OrgExport.size), 0)).where(
            OrgExport.org_id == org_id, OrgExport.status == "ready"
        )
    )
    effective = org_settings.effective(server, org.settings)
    return {
        **_summary(org, len(members), len(projects)),
        "members_list": members,
        "projects_list": projects,
        "runs_30d": int(runs_30d or 0),
        "running": int(live.get(False, 0)),  # SQLite answers 0 and 1, which are the same keys
        "queued": int(live.get(True, 0)),
        "oldest_queued_seconds": round((now - oldest).total_seconds()) if oldest else None,
        "spend_today_usd": spent["today"],
        "spend_month_usd": spent["month"],
        "storage_bytes": {"files": int(files or 0), "exports": int(exports or 0)},
        "quotas": org_settings.operator_ceilings(org.settings),
        "limits": {k: effective[k] for k in org_settings.CEILINGS},
        "suspended": None if org.operator_suspended_at is None else {
            "at": org.operator_suspended_at, "by": org.operator_suspended_by, "reason": org.operator_suspend_reason,
        },
        "delete_after": org.delete_after,
    }  # fmt: skip


async def set_quotas(session: AsyncSession, org_id: str, ceilings: dict[str, float | None]) -> dict[str, float]:
    """Replace the operator's ceilings for the organisation (a missing or null field: none). Commits."""
    org = await get_org(session, org_id, lock=True)
    own = dict(org.settings or {})
    kept = {k: v for k, v in ceilings.items() if v is not None and k in org_settings.CEILINGS}
    operator = {**(own.get(org_settings.OPERATOR) or {}), "ceilings": kept}
    if not kept:
        operator.pop("ceilings")
    if operator:
        own[org_settings.OPERATOR] = operator
    else:
        own.pop(org_settings.OPERATOR, None)
    org.settings = own or None
    await session.commit()
    return org_settings.operator_ceilings(org.settings)


async def suspend(session: AsyncSession, runner: Any, org_id: str, reason: str, by: str) -> int:
    """Suspend the organisation and stop its runs; returns how many were in flight. Commits."""
    from agentcanvas.services.kill_switch import stop_runs

    org = await get_org(session, org_id, lock=True)
    if org.deleted_at is not None:
        raise Conflict(f"organisation '{org_id}' was deleted")
    if org.operator_suspended_at is not None:
        raise Conflict(f"organisation '{org_id}' is already suspended, since {org.operator_suspended_at.isoformat()}")
    org.operator_suspended_at, org.operator_suspended_by = datetime.now(UTC), by
    org.operator_suspend_reason = reason.strip()[:500] or None
    await session.commit()
    done = await stop_runs(session, runner, org_id)
    return len(done.running) + len(done.handed_over) + len(done.waiting)


async def resume(session: AsyncSession, org_id: str) -> None:
    org = await get_org(session, org_id, lock=True)
    if org.operator_suspended_at is None:
        raise Conflict(f"organisation '{org_id}' is not suspended by an operator")
    org.operator_suspended_at = org.operator_suspended_by = org.operator_suspend_reason = None
    await session.commit()


# ---------------------------------------------------------------------------------------------- support ----
async def grant_support(
    session: AsyncSession, org_id: str, user_id: str, hours: float, reason: str, now: datetime
) -> datetime:
    """The operator's viewer seat in the organisation until `now + hours`. A person who already belongs to it keeps
    their own membership (409). Commits."""
    org = await get_org(session, org_id)
    if org.deleted_at is not None:
        raise Conflict(f"organisation '{org_id}' was deleted")
    if not 0 < hours <= MAX_SUPPORT_HOURS:
        raise InvalidInput(f"support access lasts at most {MAX_SUPPORT_HOURS} hours")
    member = await session.get(Membership, (org_id, user_id), with_for_update=True)
    until = now + timedelta(hours=hours)
    if member is not None and member.support_until is None:
        raise Conflict("you are a member of this organisation already: support access would replace your own role")
    if member is None:
        session.add(Membership(org_id=org_id, user_id=user_id, role="viewer", accepted=True, support_until=until,
                               support_reason=reason.strip()[:500]))  # fmt: skip
    else:  # extended (or renewed after it ended, before the retention job deleted it)
        member.support_until, member.support_reason, member.role = until, reason.strip()[:500], "viewer"
    await session.commit()
    return until


async def end_support(session: AsyncSession, org_id: str, user_id: str) -> None:
    res = await session.execute(
        delete(Membership).where(
            Membership.org_id == org_id, Membership.user_id == user_id, Membership.support_until.is_not(None)
        )
    )
    if not res.rowcount:  # type: ignore[attr-defined]
        raise NotFound("you have no support access to this organisation")
    await session.commit()


async def expire_support(db: Any, now: datetime) -> list[tuple[str, str]]:
    """Delete support seats whose time is over (the retention job), each recorded in its organisation's log."""
    async with db.sessionmaker() as s:
        gone = list(
            (await s.execute(
                delete(Membership)
                .where(Membership.support_until.is_not(None), Membership.support_until <= now)
                .returning(Membership.org_id, Membership.user_id)
            )).all()
        )  # fmt: skip
        for org_id, user_id in gone:
            await AuditRepo(s).add(
                AuditLog(org_id=org_id, actor_id=None, action="support_access_ended", target=f"user_id={user_id}",
                         detail={"caller": "retention", "reason": "its time was over"}),
                commit=False,
            )  # fmt: skip
        await s.commit()
    return [(o, u) for o, u in gone]


# ------------------------------------------------------------------------------------------------ usage ----
def _day(session: AsyncSession, column: Any) -> Any:
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        return func.to_char(func.timezone("UTC", column), "YYYY-MM-DD")
    return func.strftime("%Y-%m-%d", column)


async def usage(
    session: AsyncSession, since: datetime, until: datetime, group_by: str, org_id: str | None = None
) -> list[dict[str, Any]]:
    """What runs (and model calls outside runs) cost in [since, until), per organisation, per project, or per
    organisation and UTC day; biggest first (days in order). Counted as the spending report counts."""
    if group_by not in GROUPS:
        raise InvalidInput(f"group_by is one of {', '.join(GROUPS)}")
    run_project = (
        select(Project.org_id, Project.id.label("project_id"), Run.started_at.label("at"), Run.tokens_in,
               Run.tokens_out, Run.cost_usd, literal(1).label("runs"))
        .join(WorkflowRow, WorkflowRow.project_id == Project.id)
        .join(Thread, Thread.workflow_id == WorkflowRow.id)
        .join(Run, Run.thread_id == Thread.id)
        .where(Run.started_at >= since, Run.started_at < until)
    )  # fmt: skip
    a = SpendArchive
    archived = (
        select(Project.org_id, Project.id.label("project_id"), a.hour.label("at"), a.tokens_in, a.tokens_out,
               a.cost_usd, a.runs)
        .join(WorkflowRow, WorkflowRow.project_id == Project.id)
        .join(a, a.workflow_id == WorkflowRow.id)
        .where(a.hour >= since, a.hour < until)
    )  # fmt: skip
    m = ModelSpend
    outside = (
        select(Project.org_id, Project.id.label("project_id"), m.hour.label("at"), m.tokens_in, m.tokens_out,
               m.cost_usd, m.calls.label("runs"))
        .join(m, m.project_id == Project.id)
        .where(m.hour >= since, m.hour < until)
    )  # fmt: skip
    if org_id:
        run_project, archived, outside = (q.where(Project.org_id == org_id) for q in (run_project, archived, outside))

    def grouped(q: Any) -> Any:
        sub = q.subquery()
        key = {"org": [sub.c.org_id], "project": [sub.c.org_id, sub.c.project_id],
               "day": [sub.c.org_id, _day(session, sub.c.at).label("day")]}[group_by]  # fmt: skip
        return select(
            *key, func.sum(sub.c.runs), func.coalesce(func.sum(sub.c.tokens_in), 0),
            func.coalesce(func.sum(sub.c.tokens_out), 0), func.coalesce(func.sum(sub.c.cost_usd), 0),
        ).group_by(*key)  # fmt: skip

    width = 2 if group_by != "org" else 1
    rows: dict[tuple[str, ...], dict[str, Any]] = defaultdict(
        lambda: {"runs": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "other_calls": 0, "other_tokens_in": 0,
                 "other_tokens_out": 0, "other_cost_usd": 0.0}
    )  # fmt: skip
    for q, prefix in ((run_project, ""), (archived, ""), (outside, "other_")):
        for found in (await session.execute(grouped(q))).all():
            key, (n, tin, tout, cost) = tuple(str(k) for k in found[:width]), found[width:]
            row = rows[key]
            row["other_calls" if prefix else "runs"] += int(n or 0)
            row[f"{prefix}tokens_in"] += int(tin)
            row[f"{prefix}tokens_out"] += int(tout)
            row[f"{prefix}cost_usd"] += float(cost)
    orgs = dict((await session.execute(select(Organization.id, Organization.name))).all()) if rows else {}
    projects: dict[str, str] = {}
    if group_by == "project" and rows:
        ids = list({k[1] for k in rows})
        projects = dict((await session.execute(select(Project.id, Project.name).where(Project.id.in_(ids)))).all())
    out = []
    for key, row in rows.items():
        entry: dict[str, Any] = {"org_id": key[0], "org_name": orgs.get(key[0], "")}
        if group_by == "project":
            entry |= {"project_id": key[1], "project_name": projects.get(key[1], "")}
        if group_by == "day":
            entry["day"] = key[1]
        row["cost_usd"], row["other_cost_usd"] = round(row["cost_usd"], 6), round(row["other_cost_usd"], 6)
        out.append(entry | row | {"total_cost_usd": round(row["cost_usd"] + row["other_cost_usd"], 6)})
    if group_by == "day":
        return sorted(out, key=lambda r: (r["day"], r["org_id"]))
    return sorted(out, key=lambda r: (-r["total_cost_usd"], -r["runs"], r["org_id"], r.get("project_id", "")))


def usage_csv(rows: list[dict[str, Any]], group_by: str) -> str:
    """The rows as CSV (UTF-8 with a BOM, so spreadsheets read it), names defused against formulas."""
    head = ["org_id", "org_name"] + {"org": [], "project": ["project_id", "project_name"], "day": ["day"]}[group_by]
    head += ["runs", "tokens_in", "tokens_out", "cost_usd", "other_calls", "other_tokens_in", "other_tokens_out",
             "other_cost_usd", "total_cost_usd"]  # fmt: skip
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(head)
    for r in rows:
        writer.writerow([csv_safe(str(r.get(c, ""))) if isinstance(r.get(c), str) else r.get(c, "") for c in head])
    return "\ufeff" + buf.getvalue()
