"""Offboarding (E-7, GDPR Art. 17 and 28(3)(g)): deleting an organisation with a grace period.

An admin's request suspends the organisation at once: every sign-in, API token, deployment key, share link, SCIM call
and run start is refused (`refusal`), and the kill switch stops what is running. During the grace period
(`AGENTCANVAS_ORG_DELETION_GRACE_DAYS`) an admin can still read the request, take it back and export the data.
After it, `OffboardingJob` deletes everything: conversations with their checkpoints, long-term memories, projects
with their workflows, files, knowledge, secrets, run-search vectors and workspaces, members' tokens and sign-ins,
policies, SCIM groups and the data key. People who belonged to no other organisation are pseudonymised. The
organisation's row stays as a tombstone with the audit entries of its deletion, so the deletion itself can be
proven.

A deletion can also come from Matura (`services/matura.py`): when it sends `tenant.deleting` (its grace period over;
`suspended` is only a suspension and deletes nothing) the organisation is marked for deletion with no further grace
period, the job deletes it as above, and afterwards the app tells Matura (`placements/{tid}:deleted`) and removes the
organisation's people from the `matura_*` contract tables. Matura waits for that call before it destroys the
organisation's keys.

A legal hold (`services/legal_holds.py`) comes first: an organisation with any hold on cannot be deleted (409), and
one whose deletion was already due waits, suspended, until its last hold is released (the job skips it and logs
`offboarding.held`), whether an admin or Matura asked for the deletion.

Every API replica runs the job. One replica at a time works on an organisation (a lease on its row, renewed while
it works); the steps can be repeated, so a replica that stops half-way leaves the rest to the next one.
"""

from __future__ import annotations

import asyncio
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import observability
from agentcanvas.adapters.spi import MemoryAbility, supports
from agentcanvas.db.models import (
    ApprovalNotice,
    AppUser,
    AuditAnchor,
    AuditCheckpoint,
    AuditLog,
    DigestNotice,
    GalleryItem,
    InterruptTask,
    LegalHold,
    LibraryVersion,
    Membership,
    OAuthClient,
    OAuthConnection,
    OAuthFlow,
    Organization,
    OrgConnector,
    OrgDataKey,
    OrgExport,
    OrgNotifier,
    OrgPolicy,
    PersonalToken,
    Project,
    Run,
    RunHold,
    RunSearch,
    ScimGroup,
    SpendCapAlert,
    Thread,
    WorkflowRow,
)
from agentcanvas.db.repositories import AuditRepo
from agentcanvas.errors import Conflict, Forbidden
from agentcanvas.log import get_logger
from agentcanvas.services import legal_holds, matura
from agentcanvas.workspace import remote

log = get_logger(__name__)

BATCH = 200  # conversations deleted per transaction
LEASE = timedelta(minutes=10)  # how long a replica's claim on an organisation lasts without being renewed
# audit entries an organisation's deletion keeps: the request and the job's record of what it deleted
KEPT_ACTIONS = ("delete_organization", "purge_organization")
TOMBSTONE_NAME = "Deleted organisation"
ERASED_NAME = "Erased person"


@dataclass(frozen=True)
class Closed:
    """An organisation that refuses access: being deleted (`delete_after` in the future) or deleted, closed by
    Matura (`by_matura`: "suspended" or "disabled", see `services/matura.py`), or suspended by the service's operator
    (`by_operator`: their reason, `services/operator.py`)."""

    org_id: str
    suspended_at: datetime | None
    delete_after: datetime | None
    deleted_at: datetime | None
    by_matura: str | None = None
    by_operator: str | None = None


async def closed(session: AsyncSession, org_id: str) -> Closed | None:
    """Why the organisation refuses access, or None when it is open."""
    return (await state(session, org_id))[1]


async def state(session: AsyncSession, org_id: str) -> tuple[dict[str, Any] | None, Closed | None]:
    """The organisation's settings and why it refuses access (None when open), in one read."""
    row = (
        await session.execute(
            select(
                Organization.suspended_at, Organization.delete_after, Organization.deleted_at, Organization.settings,
                Organization.operator_suspended_at, Organization.operator_suspend_reason,
            ).where(Organization.id == org_id)
        )
    ).first()  # fmt: skip
    if row is None:
        return None, None
    by_matura = matura.closed_reason(row.settings)
    by_operator = (row.operator_suspend_reason or "no reason given") if row.operator_suspended_at else None
    if row.suspended_at is None and row.deleted_at is None and by_matura is None and by_operator is None:
        return row.settings, None
    when = row.suspended_at or row.deleted_at or row.operator_suspended_at
    return row.settings, Closed(org_id, when, row.delete_after, row.deleted_at, by_matura, by_operator)


async def closed_among(session: AsyncSession, org_ids: list[str]) -> set[str]:
    """Which of `org_ids` refuse access."""
    if not org_ids:
        return set()
    q = select(
        Organization.id, Organization.suspended_at, Organization.deleted_at, Organization.settings,
        Organization.operator_suspended_at,
    ).where(Organization.id.in_(org_ids))  # fmt: skip
    return {
        r.id
        for r in (await session.execute(q)).all()
        if r.suspended_at is not None
        or r.deleted_at is not None
        or r.operator_suspended_at is not None
        or matura.closed_reason(r.settings)
    }


class OrganisationClosed(Forbidden):
    """The organisation is suspended, being deleted or deleted. Its members are told which, why and what to do."""

    outside = "outside.closed"


def refusal(state: Closed) -> OrganisationClosed:
    if state.deleted_at is not None:
        return OrganisationClosed(f"organisation '{state.org_id}' was deleted", code="organisation_deleted")
    if state.by_operator is not None:
        return OrganisationClosed(
            f"organisation '{state.org_id}' is suspended by the operator of this service: {state.by_operator}",
            code="organisation_suspended_by_operator",
        )
    if state.by_matura == "suspended":
        return OrganisationClosed(
            f"organisation '{state.org_id}' is suspended in Matura", code="organisation_suspended"
        )
    if state.by_matura == "disabled" and state.suspended_at is None:
        return OrganisationClosed(
            f"organisation '{state.org_id}' has switched AgentCanvas off; its admin can enable it again in Matura",
            code="app_disabled",
        )
    when = state.delete_after.date().isoformat() if state.delete_after else "soon"
    return OrganisationClosed(
        f"organisation '{state.org_id}' is suspended: it will be deleted on {when}. Until then an admin can take the "
        "deletion back in Settings > Organisation",
        code="organisation_deleting",
        delete_after=state.delete_after.isoformat() if state.delete_after else None,
    )


async def refuse_if_closed(session: AsyncSession, org_id: str | None) -> None:
    """Raise the refusal when `org_id` is being deleted or was deleted."""
    if org_id and (state := await closed(session, org_id)) is not None:
        raise refusal(state)


async def request_deletion(session: AsyncSession, org_id: str, user_id: str, grace_days: int) -> Organization:
    """Suspend the organisation now and set when it is deleted. Commits."""
    org = await session.get(Organization, org_id, with_for_update=True, populate_existing=True)
    if org is None or org.deleted_at is not None:
        raise Conflict(f"organisation '{org_id}' was deleted")
    if org.suspended_at is not None:
        raise Conflict(f"organisation '{org_id}' is already being deleted, on {org.delete_after}")
    (await legal_holds.held(session, org_id)).refuse_any("the organisation cannot be deleted")
    now = datetime.now(UTC)
    org.suspended_at, org.delete_after = now, now + timedelta(days=grace_days)
    org.deletion_requested_by = user_id
    await session.commit()
    return org


async def cancel_deletion(session: AsyncSession, org_id: str) -> None:
    """Take a deletion back while its grace period lasts (409 once the job has started on it). Commits."""
    org = await session.get(Organization, org_id, with_for_update=True, populate_existing=True)
    if org is None or org.deleted_at is not None:
        raise Conflict(f"organisation '{org_id}' was deleted")
    if org.suspended_at is None:
        raise Conflict("this organisation is not being deleted")
    now = datetime.now(UTC)
    if org.purge_lease_until is not None or (org.delete_after is not None and org.delete_after <= now):
        raise Conflict("the deletion has already started and cannot be taken back")
    org.suspended_at = org.delete_after = org.deletion_requested_by = None
    await session.commit()


async def erase_profile(session: AsyncSession, user_id: str) -> bool:
    """Pseudonymise a person's account: email, name and preferences go, and their sign-in subject no longer matches
    their identity provider's (a later sign-in makes a new account). The id stays, so audit entries and history still
    point at someone. Does not commit; False when there is no such person."""
    res = await session.execute(
        update(AppUser)
        .where(AppUser.id == user_id)
        .values(email="", display_name=ERASED_NAME, preferences=None, oidc_subject=f"erased:{user_id}")
    )
    return bool(res.rowcount)  # type: ignore[attr-defined]


def _projects(org_id: str) -> Any:
    return select(Project.id).where(Project.org_id == org_id)


class OffboardingJob:
    """Deletes organisations whose grace period is over. `projects` is the app's ProjectRegistry (caches and the
    workspaces directory)."""

    def __init__(
        self,
        db: Any,
        runner: Any,
        projects: Any,
        workspaces_dir: str,
        interval_s: float = 60.0,
        export_keep_hours: int = 24,
    ):
        from agentcanvas.services.org_export import ExportBuilder

        self.db, self.runner, self.projects = db, runner, projects
        self.exports = ExportBuilder(db, runner, workspaces_dir, export_keep_hours)
        self.workspaces_dir, self.interval_s = Path(workspaces_dir), interval_s
        # in Matura mode (set at start-up): where the organisations Matura deletes are told it is done
        self.matura_api: Any = None
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()

    def start(self) -> None:
        observability.job_started("offboarding")
        self._task = asyncio.create_task(self._loop(), name="offboarding")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    def wake(self) -> None:
        """Look now instead of at the next interval (new work was queued on this replica)."""
        self._wake.set()

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("offboarding"):
                    await self.tick(datetime.now(UTC))
            except Exception:
                log.exception("offboarding.tick_failed")
            try:
                await asyncio.wait_for(self._wake.wait(), self.interval_s)
            except TimeoutError:
                pass
            self._wake.clear()

    async def tick(self, now: datetime) -> list[str]:
        """Build the exports asked for (they come first: an admin may be exporting during the grace period), then
        delete the organisations due by `now`; returns the organisation ids this replica finished."""
        await self.exports.tick(now)
        if self.matura_api is not None:
            await self._matura_step("mark", lambda: matura.mark_deleting(self.db, now))
        async with self.db.sessionmaker() as s:
            due = list(
                (
                    await s.scalars(
                        select(Organization.id).where(
                            Organization.suspended_at.is_not(None),
                            Organization.deleted_at.is_(None),
                            Organization.delete_after <= now,
                        )
                    )
                ).all()
            )
        done = []
        for org_id in due:
            if await self.purge(org_id, now) is not None:
                done.append(org_id)
        if self.matura_api is not None:  # after the purge: Matura is told only about data that is gone
            await self._matura_step("confirm", lambda: matura.confirm_deletions(self.db, self.matura_api))
        return done

    async def _matura_step(self, what: str, step: Any) -> None:
        """One part of following Matura's deletions; a failure is logged and tried again at the next round."""
        try:
            await step()
        except Exception:
            log.exception("offboarding.matura_failed", step=what)

    async def _claim(self, org_id: str, now: datetime) -> bool:
        """Hold the organisation for this replica (or renew the hold); False when another replica holds it."""
        async with self.db.sessionmaker() as s:
            res = await s.execute(
                update(Organization)
                .where(
                    Organization.id == org_id,
                    Organization.suspended_at.is_not(None),
                    Organization.deleted_at.is_(None),
                    Organization.delete_after <= now,
                    or_(Organization.purge_lease_until.is_(None), Organization.purge_lease_until < now),
                )
                .values(purge_lease_until=now + LEASE)
            )
            await s.commit()
        return res.rowcount == 1  # type: ignore[attr-defined]

    async def _renew(self, org_id: str) -> None:
        async with self.db.sessionmaker() as s:
            await s.execute(
                update(Organization)
                .where(Organization.id == org_id)
                .values(purge_lease_until=datetime.now(UTC) + LEASE)
            )
            await s.commit()

    async def purge(self, org_id: str, now: datetime) -> dict[str, int] | None:
        """Delete everything the organisation holds; None when it is not due, a legal hold keeps it, or another
        replica is on it."""
        async with self.db.sessionmaker() as s:
            held = await legal_holds.held(s, org_id)
        if held.any:
            log.info("offboarding.held", org_id=org_id, holds=[h.id for h in held.holds])
            return None
        if not await self._claim(org_id, now):
            return None
        log.info("offboarding.purge_started", org_id=org_id)
        await self._record_request(org_id)
        from agentcanvas.services.kill_switch import stop_runs

        async with self.db.sessionmaker() as s:  # anything started before the suspension took effect everywhere
            await stop_runs(s, self.runner, org_id)
        counts = {"conversations": await self._conversations(org_id)}
        counts["memories"] = await self._memories(org_id)
        counts["projects"] = await self._delete_projects(org_id)
        counts["people_erased"], counts["members"] = await self._people(org_id)
        await self._org_rows(org_id, counts)
        log.info("offboarding.purged", org_id=org_id, **counts)
        return counts

    async def _record_request(self, org_id: str) -> None:
        """A deletion Matura asked for has no admin's request in the audit log: add it (once; it is one of the
        entries that stay), naming Matura as the source."""
        async with self.db.sessionmaker() as s:
            by = await s.scalar(select(Organization.deletion_requested_by).where(Organization.id == org_id))
            if by != matura.REQUESTER:
                return
            have = await s.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.org_id == org_id, AuditLog.action == "delete_organization")
            )
            if not have:
                await AuditRepo(s).add(
                    AuditLog(
                        org_id=org_id, actor_id=None, action="delete_organization", target=f"org_id={org_id}",
                        detail={"source": "matura", "reason": "the organisation was deleted in Matura"},
                    )
                )  # fmt: skip

    async def _conversations(self, org_id: str) -> int:
        """Every conversation: its saved state first (the rows are the only index of it), then its rows."""
        gone = 0
        while True:
            async with self.db.sessionmaker() as s:
                ids = list(
                    (
                        await s.scalars(
                            select(Thread.id)
                            .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
                            .where(WorkflowRow.project_id.in_(_projects(org_id)))
                            .order_by(Thread.id)
                            .limit(BATCH)
                        )
                    ).all()
                )
            if not ids:
                return gone
            await self.runner.forget_threads(ids)
            async with self.db.sessionmaker() as s:
                for table in (InterruptTask, RunSearch, Run):
                    await s.execute(delete(table).where(table.thread_id.in_(ids)))
                await s.execute(delete(Thread).where(Thread.id.in_(ids)))
                await s.commit()
            gone += len(ids)
            await self._renew(org_id)

    async def _memories(self, org_id: str) -> int:
        if not supports(self.runner.adapter, "memory_store"):
            return 0
        return await cast(MemoryAbility, self.runner.adapter).memory_erase((f"org:{org_id}",))

    async def _delete_projects(self, org_id: str) -> int:
        """Each project with what is left in it (workflows, deployments, files, knowledge, secrets, datasets...: the
        database deletes those with it) and its workspace on disk."""
        async with self.db.sessionmaker() as s:
            ids = list((await s.scalars(_projects(org_id))).all())
        for project_id in ids:
            async with self.db.sessionmaker() as s:
                await s.execute(delete(Project).where(Project.id == project_id))
                await s.commit()
            if self.projects is not None:
                await self.projects.forget(project_id)
            await asyncio.to_thread(shutil.rmtree, self.workspaces_dir / project_id, ignore_errors=True)
            await remote.forget(project_id)
            await self._renew(org_id)
        return len(ids)

    async def _people(self, org_id: str) -> tuple[int, int]:
        """Pseudonymise the members who belong to no other organisation; returns (erased, members)."""
        async with self.db.sessionmaker() as s:
            members = list((await s.scalars(select(Membership.user_id).where(Membership.org_id == org_id))).all())
            conn = await s.connection()
            # people Matura still lists in the organisation, whose membership here is gone (the app was switched off)
            members += [u for u in await matura.members_of(conn, org_id) if u not in members]
            elsewhere = set(
                (
                    await s.scalars(
                        select(Membership.user_id).where(Membership.user_id.in_(members), Membership.org_id != org_id)
                    )
                ).all()
            ) | await matura.other_members_of(conn, org_id, members)
            erased = 0
            for user_id in members:
                if user_id not in elsewhere and await erase_profile(s, user_id):
                    erased += 1
            await s.commit()
        return erased, len(members)

    async def _org_rows(self, org_id: str, counts: dict[str, int]) -> None:
        """The organisation's own rows, its audit log but for the deletion's entries, and the tombstone."""
        async with self.db.sessionmaker() as s:
            for table in (PersonalToken, OAuthConnection, OAuthFlow, OAuthClient, OrgConnector, OrgPolicy, ScimGroup,
                          OrgDataKey, OrgExport, SpendCapAlert, OrgNotifier, ApprovalNotice, DigestNotice,
                          RunHold, LegalHold, AuditCheckpoint, GalleryItem, LibraryVersion, Membership):  # fmt: skip
                await s.execute(delete(table).where(table.org_id == org_id))
            now = datetime.now(UTC)
            await s.execute(
                update(Organization)
                .where(Organization.id == org_id)
                .values(
                    name=TOMBSTONE_NAME, retention_days=None, environments=None, settings=None, sso_groups=None,
                    scim_token_hash=None, scim_token_prefix=None, scim_token_created_at=None, deleted_at=now,
                    purge_lease_until=None,
                )
            )  # fmt: skip
            if self.db.is_postgres:  # the API's role may not delete audit rows: the owner's function does
                counts["audit_entries"] = await s.scalar(text("SELECT audit_purge_org(:org)"), {"org": org_id}) or 0
            else:
                res = await s.execute(
                    delete(AuditLog).where(AuditLog.org_id == org_id, AuditLog.action.not_in(KEPT_ACTIONS))
                )
                counts["audit_entries"] = res.rowcount or 0  # type: ignore[attr-defined]
                await s.execute(delete(AuditAnchor).where(AuditAnchor.org_id == org_id))
            await AuditRepo(s).add(
                AuditLog(
                    org_id=org_id, actor_id=None, action="purge_organization", target=f"org_id={org_id}",
                    detail={"counts": counts},
                )
            )  # fmt: skip
