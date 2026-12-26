"""Repositories: the only code that issues SQL. No business logic here (build-guide/05 §1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from sqlalchemy.orm.exc import StaleDataError

from agentcanvas.db.models import (
    AnnotationItem,
    AnnotationQueue,
    ApprovalNotice,
    AppUser,
    AuditLog,
    AuditOutbox,
    BatchRun,
    Dataset,
    Deployment,
    Evaluator,
    Experiment,
    InterruptTask,
    KnowledgeBase,
    Membership,
    OAuthConnection,
    OnlineEvaluator,
    Organization,
    OrgPolicy,
    PersonalToken,
    Project,
    ProjectMember,
    ReleaseRequest,
    Run,
    RunSearch,
    ScimGroup,
    SpendArchive,
    Thread,
    Trigger,
    WorkflowRow,
    new_org_notifier,
)
from agentcanvas.errors import Conflict, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services import audit_chain, audit_sink

DEV_ORG, DEV_USER, DEV_PROJECT = "org_default", "usr_dev", "prj_default"
USED_EVERY = timedelta(minutes=1)  # how often choosing an organisation is written down (`UserRepo.used`)


async def seed_dev(session: AsyncSession) -> None:
    """Create the default organisation, user and project used before authentication exists (M7). Servers that start
    together on a new database all try: the ones that come second find it done."""
    if await session.get(Organization, DEV_ORG) is not None:
        return
    try:
        session.add(Organization(id=DEV_ORG, name="Default organisation"))
        session.add(AppUser(id=DEV_USER, oidc_subject="dev", email="dev@localhost", display_name="Developer"))
        await session.flush()
        session.add(Membership(org_id=DEV_ORG, user_id=DEV_USER, role="admin"))
        session.add(Project(id=DEV_PROJECT, org_id=DEV_ORG, name="Default project"))
        session.add(new_org_notifier(DEV_ORG))
        await session.commit()
    except IntegrityError:
        await session.rollback()
        if await session.get(Organization, DEV_ORG) is None:
            raise


class UserRepo:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def by_subject(self, subject: str) -> AppUser | None:
        return await self.s.scalar(select(AppUser).where(AppUser.oidc_subject == subject))

    async def provision(
        self, subject: str, email: str, name: str | None, email_verified: bool = False, kind: str = "oidc"
    ) -> tuple[AppUser, bool]:
        """The user of an identity provider's subject and whether this sign-in is its first with a verified email (it
        created the user, or the user had none stored: only verified emails are). Email and name follow the latest
        token.

        Provider subjects are stored as `oidc:<sub>` (SAML: `saml:<NameID>`, `kind`), apart from the seeded `dev`
        user and `pending:<email>` invitations, so no token can take over either, nor a SAML NameID an OIDC subject.
        A verified email claims the invitation an admin made for it (see `MemberRepo.set_role`): a first sign-in takes
        over the placeholder, a returning user (who signed in before being invited) gets its memberships moved over.
        """
        stored = provider_subject(kind, subject)
        user = await self.by_subject(stored)
        pending = await self.by_subject(pending_subject(email)) if email and email_verified else None
        created = False
        if user is None and pending is not None:
            pending.oidc_subject, user, created = stored, pending, True
            await self.s.commit()
        elif user is not None and pending is not None:
            await self._merge_invitation(pending, user)
        if user is None:
            user = AppUser(id=new_id("usr"), oidc_subject=stored, email=email, display_name=name)
            self.s.add(user)
            try:
                await self.s.commit()
                created = True
            except IntegrityError:  # a parallel first request created it
                await self.s.rollback()
                user = await self.by_subject(stored)
                assert user is not None
        first_verified = created or (not user.email and bool(email) and email_verified)
        if (email and user.email != email) or (name and user.display_name != name):
            user.email, user.display_name = email or user.email, name or user.display_name
            await self.s.commit()
        return user, first_verified

    async def _merge_invitation(self, pending: AppUser, user: AppUser) -> None:
        """Move an invitation's memberships to the user who claimed it (existing memberships win), then drop it.
        Two first requests in parallel may both try: the loser finds the work done and lets it be."""
        try:
            mine = await self.memberships(user.id, accepted_only=False)
            for m in (await self.s.scalars(select(Membership).where(Membership.user_id == pending.id))).all():
                if m.org_id not in mine:  # someone who already belongs somewhere accepts it first
                    self.s.add(Membership(org_id=m.org_id, user_id=user.id, role=m.role, accepted=not mine))
                await self.s.delete(m)
            # and the projects the invitation was added to (bindings the user has already win)
            theirs = select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)
            await self.s.execute(
                update(ProjectMember)
                .where(ProjectMember.user_id == pending.id, ProjectMember.project_id.not_in(theirs))
                .values(user_id=user.id)
            )
            await self.s.flush()
            await self.s.delete(pending)
            await self.s.commit()
        except (IntegrityError, StaleDataError):
            await self.s.rollback()

    async def memberships(self, user_id: str, accepted_only: bool = True) -> dict[str, str]:
        """org id -> role; the default organisation (the one used last) first."""
        q = select(Membership.org_id, Membership.role).where(Membership.user_id == user_id)
        q = q.where(Membership.suspended.is_(False))  # SCIM `active: false`: not there until reactivated
        # the operator's support access (OPS-7a) ends at its time, whether or not the retention job deleted it yet
        q = q.where(or_(Membership.support_until.is_(None), Membership.support_until > datetime.now(UTC)))
        if accepted_only:
            q = q.where(Membership.accepted.is_(True))
        q = q.order_by(Membership.last_used_at.desc().nulls_last(), Membership.org_id)
        return {org: role for org, role in (await self.s.execute(q)).all()}

    async def custom_role(self, user_id: str, org_id: str) -> str | None:
        """The custom (or ready-made) role a member has in the organisation on top of their built-in one (SEC-4)."""
        return await self.s.scalar(
            select(Membership.custom_role).where(Membership.user_id == user_id, Membership.org_id == org_id)
        )

    async def used(self, user_id: str, org_id: str) -> None:
        """Remember the organisation a user just chose: it is their default from now on. At most once a minute
        per organisation: two clients (or tabs) acting in different organisations would otherwise write on every
        request; the default is then the one chosen last, to within the minute."""
        now = datetime.now(UTC)
        last = await self.s.scalar(
            select(Membership.last_used_at).where(Membership.user_id == user_id, Membership.org_id == org_id)
        )
        if last is not None and last > now - USED_EVERY:
            return
        await self.s.execute(
            update(Membership)
            .where(Membership.user_id == user_id, Membership.org_id == org_id)
            .values(last_used_at=now)
        )
        await self.s.commit()

    async def invitations(self, user_id: str) -> list[tuple[Organization, str]]:
        q = (
            select(Organization, Membership.role)
            .join(Membership, Membership.org_id == Organization.id)
            .where(Membership.user_id == user_id, Membership.accepted.is_(False))
            .order_by(Organization.name)
        )
        return [(o, role) for o, role in (await self.s.execute(q)).all()]

    async def answer(self, user_id: str, org_id: str, accept: bool) -> None:
        m = await self.s.get(Membership, (org_id, user_id))
        if m is None or m.accepted:
            raise NotFound(f"no invitation to organisation '{org_id}'")
        if accept:
            m.accepted, m.last_used_at = True, datetime.now(UTC)  # land in the organisation just joined
        else:
            await self.s.delete(m)
            await drop_project_bindings(self.s, org_id, user_id)
        await self.s.commit()

    async def bootstrap_admin(self, user_id: str, org_id: str) -> dict[str, str]:
        try:  # a parallel bootstrap may create the organisation or the membership first
            if await self.s.get(Organization, org_id) is None:
                self.s.add(Organization(id=org_id, name="Default organisation"))
                await self.s.flush()
                self.s.add(new_org_notifier(org_id))
            self.s.add(Membership(org_id=org_id, user_id=user_id, role="admin"))
            await self.s.commit()
        except IntegrityError:
            await self.s.rollback()
        return await self.memberships(user_id)


PROVIDER_KINDS = ("oidc", "saml")


def provider_subject(kind: str, sub: str) -> str:
    """How an identity provider's subject is stored: `oidc:<sub>`, or `saml:<NameID>` for a SAML sign-in (apart from
    `dev` and `pending:` placeholders). Each kind has its own prefix, so one cannot name a person of the other."""
    if kind not in PROVIDER_KINDS:
        raise ValueError(f"unknown kind of identity provider {kind!r}")
    return f"{kind}:{sub}"


def oidc_subject(sub: str) -> str:
    """How an OpenID Connect provider's subject is stored."""
    return provider_subject("oidc", sub)


async def retire_dev_user(session: AsyncSession) -> None:
    """With OIDC on, the seeded development user keeps no memberships: nobody can sign in as it, and it must not
    count as an organisation's admin."""
    await session.execute(delete(Membership).where(Membership.user_id == DEV_USER))
    await session.commit()


def pending_subject(email: str) -> str:
    """The placeholder subject of an invited user who has not signed in yet."""
    return f"pending:{email.strip().lower()}"


def has_signed_in() -> ColumnElement[bool]:
    """Whether an `AppUser` is a person who has signed in, not an invitation: until then nobody has shown that the
    address is theirs, so nothing waits for them and nothing is decided in their name."""
    return ~AppUser.oidc_subject.startswith("pending:")


class MemberRepo:
    """Members of an organisation and their roles (M7-T3)."""

    def __init__(self, s: AsyncSession):
        self.s = s

    async def list(self, org_id: str) -> list[tuple[AppUser, Membership]]:
        q = (
            select(AppUser, Membership)
            .join(Membership, Membership.user_id == AppUser.id)
            .where(Membership.org_id == org_id)
            .order_by(AppUser.email)
        )
        return [(u, m) for u, m in (await self.s.execute(q)).all()]

    async def set_role(
        self, org_id: str, email: str, role: str, *, custom_role: str | None = None, retry: bool = True
    ) -> tuple[AppUser, str]:
        """Add the person with this email to the organisation, or change their role (`role` the built-in one,
        `custom_role` a custom or ready-made role on it, SEC-4). Someone who has never signed in gets a placeholder
        user that their first verified sign-in claims."""
        email = email.strip().lower()
        await self._lock(org_id)
        user = await self.s.scalar(select(AppUser).where(func.lower(AppUser.email) == email).order_by(AppUser.id))
        if user is None:
            user = AppUser(id=new_id("usr"), oidc_subject=pending_subject(email), email=email)
            self.s.add(user)
            try:
                await self.s.flush()
            except IntegrityError:  # another organisation invited the same new email at the same moment
                await self.s.rollback()
                if not retry:
                    raise
                return await self.set_role(org_id, email, role, custom_role=custom_role, retry=False)
        m = await self.s.get(Membership, (org_id, user.id))
        if m is None:
            elsewhere = await self.s.scalar(
                select(func.count())
                .select_from(Membership)
                .where(Membership.user_id == user.id, Membership.org_id != org_id, Membership.accepted.is_(True))
            )
            # someone who already belongs to another organisation decides whether to join (S11)
            self.s.add(
                Membership(org_id=org_id, user_id=user.id, role=role, custom_role=custom_role, accepted=not elsewhere)
            )
        else:
            m.role, m.custom_role = role, custom_role
            await self._keep_an_admin(org_id)
        await self.s.commit()
        return user, role

    async def assign(self, org_id: str, user_id: str, role: str) -> str | None:
        """Give an existing user this role in the organisation (joining it if need be, without an invitation to
        accept: an identity provider's group put them there). Returns the role they had, None when they were not a
        member. Raises `Conflict` rather than leave the organisation without a signed-in admin."""
        await self._lock(org_id)
        m = await self.s.get(Membership, (org_id, user_id))
        before = m.role if m is not None and m.accepted else None
        if m is None:
            self.s.add(Membership(org_id=org_id, user_id=user_id, role=role, accepted=True))
        elif m.role != role or not m.accepted:
            if m.role != role:  # a custom role on another base no longer applies (SEC-4)
                m.custom_role = None
            m.role, m.accepted = role, True
        else:
            await self.s.commit()  # nothing to change: release the lock
            return before
        await self._keep_an_admin(org_id)
        await self.s.commit()
        return before

    async def change_role(self, org_id: str, user_id: str, role: str) -> None:
        """Change an existing member's role, whatever else is true of the membership. `Conflict` rather than leave
        the organisation without a signed-in admin."""
        await self._lock(org_id)
        m = await self.s.get(Membership, (org_id, user_id))
        if m is None:
            raise NotFound(f"user '{user_id}' is not a member")
        if m.role != role:  # a custom role on another base no longer applies (SEC-4)
            m.custom_role = None
        m.role = role
        await self._keep_an_admin(org_id)
        await self.s.commit()

    async def set_suspended(self, org_id: str, user_id: str, suspended: bool) -> None:
        """Suspend or reactivate a membership (SCIM `active`). `Conflict` rather than suspend the last admin."""
        await self._lock(org_id)
        m = await self.s.get(Membership, (org_id, user_id))
        if m is None:
            raise NotFound(f"user '{user_id}' is not a member")
        m.suspended = suspended
        await self._keep_an_admin(org_id)
        await self.s.commit()

    async def remove(self, org_id: str, user_id: str) -> None:
        """Remove a membership with what the person kept in this organisation: their API tokens and their app connector
        sign-ins (suspending keeps them: a suspended member's tokens and runs are refused until reactivated)."""
        await self._lock(org_id)
        m = await self.s.get(Membership, (org_id, user_id))
        if m is None:
            raise NotFound(f"user '{user_id}' is not a member")
        await self.s.delete(m)
        await self.s.execute(
            delete(PersonalToken).where(PersonalToken.org_id == org_id, PersonalToken.user_id == user_id)
        )
        await self.s.execute(
            delete(OAuthConnection).where(OAuthConnection.org_id == org_id, OAuthConnection.owner == user_id)
        )
        await drop_project_bindings(self.s, org_id, user_id)
        await self._keep_an_admin(org_id)
        await self.s.commit()

    async def _lock(self, org_id: str) -> None:
        """Serialise membership changes of one organisation until commit (row lock on Postgres; SQLite allows one
        writer at a time), so two admins demoting each other cannot both pass the last-admin check."""
        await self.s.execute(select(Organization.id).where(Organization.id == org_id).with_for_update())

    async def _keep_an_admin(self, org_id: str) -> None:
        """After the change, inside its transaction: someone who can sign in must still be admin, or nothing is
        committed. Checking after the write also holds on SQLite, where the row lock is a no-op: the write takes the
        database's write lock, so a parallel change is either seen here or waits for this one. Invitations nobody
        has claimed yet do not count: they may never sign in."""
        await self.s.flush()
        q = (
            select(func.count())
            .select_from(Membership)
            .join(AppUser, AppUser.id == Membership.user_id)
            .where(Membership.org_id == org_id, Membership.role == "admin", Membership.accepted.is_(True))
            .where(Membership.suspended.is_(False))
            .where(has_signed_in())
        )
        if not await self.s.scalar(q):
            await self.s.rollback()
            raise Conflict("an organisation needs at least one admin who has signed in; make someone else admin first")


async def drop_project_bindings(session: AsyncSession, org_id: str, user_id: str) -> None:
    """Someone leaving an organisation leaves its projects too: rejoining later must not bring back their access."""
    projects = select(Project.id).where(Project.org_id == org_id)
    await session.execute(
        delete(ProjectMember).where(ProjectMember.user_id == user_id, ProjectMember.project_id.in_(projects))
    )


class ProjectMemberRepo:
    """Who works in a project, and with what role (E-10; services/project_access.py says what that gives)."""

    def __init__(self, s: AsyncSession):
        self.s = s

    async def list(self, project_id: str) -> list[tuple[ProjectMember, AppUser | None, ScimGroup | None]]:
        q = (
            select(ProjectMember, AppUser, ScimGroup)
            .outerjoin(AppUser, AppUser.id == ProjectMember.user_id)
            .outerjoin(ScimGroup, ScimGroup.id == ProjectMember.group_id)
            .where(ProjectMember.project_id == project_id)
            .order_by(ScimGroup.display_name.nulls_first(), AppUser.email, ProjectMember.id)
        )
        return [(b, u, g) for b, u, g in (await self.s.execute(q)).all()]

    async def bind(
        self,
        project_id: str,
        role: str,
        *,
        user_id: str | None = None,
        group_id: str | None = None,
        by: str | None,
        custom_role: str | None = None,
    ) -> tuple[ProjectMember, str | None]:
        """Give one person or one group this role in the project (the binding, and the role it had before; with a
        custom role, `role` is its base)."""
        assert (user_id is None) != (group_id is None)
        q = select(ProjectMember).where(ProjectMember.project_id == project_id)
        q = q.where(ProjectMember.user_id == user_id if user_id else ProjectMember.group_id == group_id)
        row = await self.s.scalar(q.with_for_update())
        before = (row.custom_role or row.role) if row is not None else None
        if row is None:
            row = ProjectMember(
                id=new_id("pmb"), project_id=project_id, user_id=user_id, group_id=group_id, role=role, created_by=by
            )
            self.s.add(row)
        row.role, row.custom_role = role, custom_role
        try:
            await self.s.commit()
        except IntegrityError:  # the same binding made at the same moment: theirs stands, with this role
            await self.s.rollback()
            row = await self.s.scalar(q)
            if row is None:
                raise
            before, row.role, row.custom_role = row.custom_role or row.role, role, custom_role
            await self.s.commit()
        await self.s.refresh(row)
        return row, before

    async def require(self, project_id: str, member_id: str) -> ProjectMember:
        row = await self.s.get(ProjectMember, member_id)
        if row is None or row.project_id != project_id:
            raise NotFound(f"project member '{member_id}' not found")
        return row

    async def remove(self, project_id: str, member_id: str) -> ProjectMember:
        row = await self.require(project_id, member_id)
        await self.s.delete(row)
        await self.s.commit()
        return row


class AuditRepo:
    """The append-only audit log (M7-T4): rows are added, never changed or deleted by the application."""

    def __init__(self, s: AsyncSession):
        self.s = s

    async def add(self, row: AuditLog, *, commit: bool = True) -> None:
        """Every audit entry is written here, and commits (`commit=False`: the caller's transaction commits it with
        its own changes, the organisation's chain held until then). It joins its organisation's hash chain
        (services/audit_chain.py), and one that is forwarded (services/audit_sink.py) is queued for each destination
        in the same transaction, so a recorded entry always leaves the server too."""
        forwarding = audit_sink.forwarding()
        forwarded = forwarding.forwards(row.action)
        row.created_at = row.created_at or datetime.now(UTC)
        await audit_chain.link(self.s, row)
        self.s.add(row)
        if forwarded and forwarding.destinations:
            await self.s.flush()  # the row's id
            self.s.add_all(
                AuditOutbox(audit_id=row.id, org_id=row.org_id, destination=name, next_attempt_at=row.created_at)
                for name in forwarding.destinations
            )
        if commit:
            await self.s.commit()
        else:
            await self.s.flush()
        if forwarded:
            audit_sink.log_event(audit_sink.AuditEvent.of(row))

    async def list(
        self,
        org_id: str,
        *,
        action: str | None = None,
        actor_id: str | None = None,
        target: str | None = None,
        before: int | None = None,
        limit: int = 100,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[tuple[AuditLog, str | None]]:
        q = (
            select(AuditLog, AppUser.email)
            .outerjoin(AppUser, AppUser.id == AuditLog.actor_id)
            .where(AuditLog.org_id == org_id)
        )
        if action:
            q = q.where(AuditLog.action == action)
        if actor_id:
            q = q.where(AuditLog.actor_id == actor_id)
        if since is not None:
            q = q.where(AuditLog.created_at >= since)
        if until is not None:
            q = q.where(AuditLog.created_at < until)
        if target:
            q = q.where(AuditLog.target.contains(target, autoescape=True))  # `%` and `_` are characters here
        if before:
            q = q.where(AuditLog.id < before)
        rows = await self.s.execute(q.order_by(AuditLog.id.desc()).limit(limit))
        return [(row, email) for row, email in rows.all()]


class ScopeRepo:
    """Which organisation owns a resource (M7-T2): the API checks every id a request names against the caller's."""

    def __init__(self, s: AsyncSession):
        self.s = s

    async def org_of(self, kind: str, rid: str) -> str | None:
        """The owning organisation of `kind` ('project', 'workflow', 'thread', 'run', 'deployment', 'trigger',
        'interrupt') with id `rid`, or None when it does not exist."""
        owner = await self.owner(kind, rid)
        return owner[0] if owner else None

    async def owner(self, kind: str, rid: str) -> tuple[str, str] | None:
        """The organisation and the project `kind` with id `rid` belongs to, or None when it does not exist."""
        both = select(Project.org_id, Project.id)
        via_workflow = both.join(WorkflowRow, WorkflowRow.project_id == Project.id)
        via_thread = via_workflow.join(Thread, Thread.workflow_id == WorkflowRow.id)
        q = {
            "project": both.where(Project.id == rid),
            "workflow": via_workflow.where(WorkflowRow.id == rid),
            "thread": via_thread.where(Thread.id == rid),
            "run": via_thread.join(Run, Run.thread_id == Thread.id).where(Run.id == rid),
            "deployment": via_workflow.join(Deployment, Deployment.workflow_id == WorkflowRow.id).where(
                Deployment.id == rid
            ),
            "trigger": via_workflow.join(Trigger, Trigger.workflow_id == WorkflowRow.id).where(Trigger.id == rid),
            "dataset": via_workflow.join(Dataset, Dataset.workflow_id == WorkflowRow.id).where(Dataset.id == rid),
            "evaluator": via_workflow.join(Evaluator, Evaluator.workflow_id == WorkflowRow.id).where(
                Evaluator.id == rid
            ),
            "experiment": via_workflow.join(Experiment, Experiment.workflow_id == WorkflowRow.id).where(
                Experiment.id == rid
            ),
            "online_evaluator": via_workflow.join(Deployment, Deployment.workflow_id == WorkflowRow.id)
            .join(OnlineEvaluator, OnlineEvaluator.deployment_id == Deployment.id)
            .where(OnlineEvaluator.id == rid),
            "annotation_queue": via_workflow.join(AnnotationQueue, AnnotationQueue.workflow_id == WorkflowRow.id).where(
                AnnotationQueue.id == rid
            ),
            "annotation_item": via_workflow.join(AnnotationQueue, AnnotationQueue.workflow_id == WorkflowRow.id)
            .join(AnnotationItem, AnnotationItem.queue_id == AnnotationQueue.id)
            .where(AnnotationItem.id == rid),
            "knowledge_base": both.join(KnowledgeBase, KnowledgeBase.project_id == Project.id).where(
                KnowledgeBase.id == rid
            ),
            "interrupt": via_thread.join(InterruptTask, InterruptTask.thread_id == Thread.id).where(
                InterruptTask.id == rid
            ),
            "release_request": via_workflow.join(ReleaseRequest, ReleaseRequest.workflow_id == WorkflowRow.id).where(
                ReleaseRequest.id == rid
            ),
            "batch": via_workflow.join(Deployment, Deployment.workflow_id == WorkflowRow.id)
            .join(BatchRun, BatchRun.deployment_id == Deployment.id)
            .where(BatchRun.id == rid),
        }[kind]
        found = (await self.s.execute(q)).first()
        return (found[0], found[1]) if found else None

    async def member_ids(self, org_id: str) -> set[str]:
        return set((await self.s.scalars(select(Membership.user_id).where(Membership.org_id == org_id))).all())


class ProjectRepo:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def list(self, org_id: str, workspace_id: str | None = None) -> list[Project]:
        q = select(Project).where(Project.org_id == org_id)
        if workspace_id is not None:
            q = q.where(Project.workspace_id == workspace_id)
        return list((await self.s.scalars(q.order_by(Project.created_at, Project.id))).all())

    async def create(self, org_id: str, name: str, workspace_id: str | None = None) -> Project:
        p = Project(id=new_id("prj"), org_id=org_id, name=name, workspace_id=workspace_id)
        self.s.add(p)
        try:
            await self.s.commit()
        except IntegrityError:
            await self.s.rollback()
            raise Conflict(f"a project named '{name}' already exists") from None
        await self.s.refresh(p)
        return p

    async def require(self, project_id: str, *, lock: bool = False) -> Project:
        """The project (404 if missing). `lock`: read it afresh and hold its row until the commit (SELECT ... FOR
        UPDATE on Postgres), for a read-modify-write of `settings` that must not lose a concurrent one's change."""
        p = await self.s.get(Project, project_id, with_for_update=lock or None, populate_existing=lock)
        if p is None:
            raise NotFound(f"project '{project_id}' not found")
        return p


class PolicyRepo:
    """An organisation's workflow policies (FR-X-19)."""

    FIELDS = ("name", "description", "scope", "match", "require", "severity", "environments", "enabled", "runtime")

    def __init__(self, s: AsyncSession):
        self.s = s

    async def list(self, org_id: str) -> list[OrgPolicy]:
        q = select(OrgPolicy).where(OrgPolicy.org_id == org_id).order_by(OrgPolicy.name)
        return list((await self.s.scalars(q)).all())

    async def of_project(self, project_id: str) -> list[OrgPolicy]:
        """The policies that govern a project's workflows: its organisation's."""
        q = select(OrgPolicy).join(Project, Project.org_id == OrgPolicy.org_id).where(Project.id == project_id)
        return list((await self.s.scalars(q.order_by(OrgPolicy.name))).all())

    async def require(self, org_id: str, policy_id: str) -> OrgPolicy:
        p = await self.s.get(OrgPolicy, policy_id)
        if p is None or p.org_id != org_id:
            raise NotFound(f"policy '{policy_id}' not found")
        return p

    async def save(
        self, org_id: str, data: dict[str, Any], policy_id: str | None = None, created_by: str | None = None
    ) -> OrgPolicy:
        """Create a policy, or replace `policy_id`'s fields (409 when another policy has the name)."""
        if policy_id is None:
            p = OrgPolicy(id=new_id("pol"), org_id=org_id, created_by=created_by)
            self.s.add(p)
        else:
            p = await self.require(org_id, policy_id)
        if p.runtime != data["runtime"]:
            p.runtime_since = datetime.now(UTC)
        for k in self.FIELDS:
            setattr(p, k, data[k])
        try:
            await self.s.commit()
        except IntegrityError:
            await self.s.rollback()
            raise Conflict(f"a policy named '{data['name']}' already exists") from None
        await self.s.refresh(p)
        return p

    async def delete(self, org_id: str, policy_id: str) -> None:
        await self.s.delete(await self.require(org_id, policy_id))
        await self.s.commit()


class WorkflowRepo:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def require(self, wf_id: str) -> WorkflowRow:
        row = await self.s.get(WorkflowRow, wf_id)
        if row is None:
            raise NotFound(f"workflow '{wf_id}' not found")
        return row

    async def list(self, project_id: str, limit: int, cursor: str | None) -> list[WorkflowRow]:
        """A page of the project's workflows, without their documents and layouts (the list shows neither)."""
        q = select(WorkflowRow).options(defer(WorkflowRow.draft_ir), defer(WorkflowRow.layout))
        q = q.where(WorkflowRow.project_id == project_id)
        if cursor:
            q = q.where(WorkflowRow.id < cursor)
        q = q.order_by(WorkflowRow.id.desc()).limit(limit)
        return list((await self.s.scalars(q)).all())

    async def create(self, row: WorkflowRow) -> WorkflowRow:
        self.s.add(row)
        await self.s.commit()
        await self.s.refresh(row)
        return row

    async def save_ir(
        self,
        wf_id: str,
        ir: dict[str, Any],
        ir_hash: str,
        name: str,
        expected_version: int,
        layout: dict[str, Any] | None = None,
    ) -> int:
        """Optimistic locking: only the writer that saw `expected_version` wins (HTTP 409 otherwise). `layout`, when
        given, is written in the same statement (a restored version: never its IR without its layout)."""
        values: dict[str, Any] = {"draft_ir": ir, "ir_hash": ir_hash, "name": name, "version": WorkflowRow.version + 1}
        if layout is not None:
            values["layout"] = layout
        result = await self.s.execute(
            update(WorkflowRow)
            .where(WorkflowRow.id == wf_id, WorkflowRow.version == expected_version)
            .values(**values)
            .returning(WorkflowRow.version)
        )
        new_version = result.scalar_one_or_none()
        if new_version is None:
            await self.s.rollback()
            await self.require(wf_id)  # 404 if it vanished
            raise Conflict("workflow was modified by someone else; reload and retry", expected_version=expected_version)
        await self.s.commit()
        return new_version

    async def save_layout(self, wf_id: str, layout: dict[str, Any]) -> None:
        await self.s.execute(update(WorkflowRow).where(WorkflowRow.id == wf_id).values(layout=layout))
        await self.s.commit()

    async def delete(self, wf_id: str) -> None:
        await self.require(wf_id)
        await self.s.execute(delete(WorkflowRow).where(WorkflowRow.id == wf_id))
        await self.s.commit()


# a run as lists show it: without its recording (every model reply and tool output), context and events (F-2)
LIGHT_RUN = (defer(Run.recording), defer(Run.context), defer(Run.events))
# a run as replays and reviews read it: its recording and context, without its events (the Run panel's stream)
RECORDED_RUN = (defer(Run.events),)


async def delete_thread_rows(session: AsyncSession, thread_id: str) -> None:
    """A conversation's control rows: its decisions, runs and the thread itself. Explicit, because SQLite (the
    local edition) does not enforce the ON DELETE CASCADE the schema declares. What its runs spent is kept first
    (`archive_spend`): budgets and the spending report still count it."""
    await archive_spend(session, thread_id)
    asked = select(InterruptTask.id).where(InterruptTask.thread_id == thread_id)
    await session.execute(delete(ApprovalNotice).where(ApprovalNotice.interrupt_id.in_(asked)))
    await session.execute(delete(InterruptTask).where(InterruptTask.thread_id == thread_id))
    await session.execute(delete(RunSearch).where(RunSearch.thread_id == thread_id))
    archived = select(Run.archive_key).where(Run.thread_id == thread_id, Run.archive_key.is_not(None))
    if keys := [k for k in (await session.scalars(archived)).all() if k]:  # OPS-12: deleted after the commit
        from agentcanvas.services.files import DELETED_BLOBS

        session.info.setdefault(DELETED_BLOBS, []).extend(keys)
    await session.execute(delete(Run).where(Run.thread_id == thread_id))
    await session.execute(delete(Thread).where(Thread.id == thread_id))


async def archive_spend(session: AsyncSession, thread_id: str) -> None:
    """Add what a conversation's runs spent to `spend_archive`, by the hour each run started."""
    thread = await session.get(Thread, thread_id)
    if thread is None:
        return
    found = await session.execute(
        select(Run.started_at, Run.tokens_in, Run.tokens_out, Run.cost_usd, Run.cache_hits, Run.fallbacks).where(
            Run.thread_id == thread_id
        )
    )
    hours: dict[datetime, list[Any]] = {}
    for started, tin, tout, cost, hits, fallbacks in found.tuples():
        at = started.replace(tzinfo=UTC) if started.tzinfo is None else started.astimezone(UTC)
        add = hours.setdefault(at.replace(minute=0, second=0, microsecond=0), [0, 0, 0, Decimal(0), 0, 0])
        for i, v in enumerate((1, tin or 0, tout or 0, Decimal(cost or 0), hits or 0, fallbacks or 0)):
            add[i] += v
    if not hours:
        return
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    keys = {
        "workflow_id": thread.workflow_id,
        "deployment_id": thread.deployment_id or "",
        "person": thread.created_by or "",
    }
    counted = ("runs", "tokens_in", "tokens_out", "cost_usd", "cache_hits", "fallbacks")
    for hour, sums in hours.items():
        stmt = insert(SpendArchive).values(**keys, hour=hour, **dict(zip(counted, sums, strict=True)))
        add_up = {c: getattr(SpendArchive, c) + getattr(stmt.excluded, c) for c in counted}
        await session.execute(
            stmt.on_conflict_do_update(index_elements=["workflow_id", "hour", "deployment_id", "person"], set_=add_up)
        )
