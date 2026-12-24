"""Legal holds (SEC-6a): data kept, whatever would delete it otherwise, while a legal matter is open.

A hold names the whole organisation, one project, workflow or deployment, one member (`user`, by user id; a member
who has left can be held too) or one deployment end user (`end_user`, the `user_id` the deployment's caller names,
in every deployment of the organisation), and a reason. People with the `legal.hold` permission (admins, or a
custom role given it) place and release holds; a hold is never deleted, so the list also shows what was held when,
and both are audited. While a hold is on:

- **retention** (`services/retention.py`) leaves what it covers: the conversations (with their runs, decisions and
  checkpoints) of a held project, workflow or deployment, started by a held member or of a held end user; the files
  of a held project or member (with an end user held, every file given to a deployment); the event log of a held
  project; guard decisions of a held project, workflow or deployment; long-term memories in a namespace that names a
  held member or end user The organisation's audit log is not expired at all while any hold is on, and an
  organisation-wide hold stops every deletion retention would make in it;
- **data-subject erasure** (`services/data_subjects.py`) of a held member or end user, or in a held organisation, is
  refused (409 `legal-hold`); erasing someone else keeps their conversations and files a hold covers, and says how
  many were kept;
- **deleting** a held project, workflow or conversation (or one in a held scope), or held memories in the memory
  inspector (`api/v1/memory.py`), is refused (409), and so is deleting the organisation while any hold is on; a
  deletion already scheduled waits (`services/offboarding.py` skips the organisation) until the last hold is
  released.

Holds change no access and stop no runs: new data keeps arriving and is held too.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import LegalHold, Thread, WorkflowRow
from agentcanvas.errors import Conflict, NotFound
from agentcanvas.ids import new_id

Scope = Literal["org", "project", "workflow", "deployment", "user", "end_user"]
SCOPES: tuple[str, ...] = ("org", "project", "workflow", "deployment", "user", "end_user")


class LegalHoldConflict(Conflict):
    """What was asked would delete data a legal hold keeps."""

    title, type_ = "Kept by a legal hold", "https://agentcanvas.dev/errors/legal-hold"


def _like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _is_end_user(label: Any, user_id: str) -> bool:
    """`label` (`api:<deployment>:<user_id>`) names the end user `user_id` of any deployment."""
    if not isinstance(label, str):
        return False
    parts = label.split(":", 2)
    return len(parts) == 3 and parts[0] == "api" and parts[2] == user_id


@dataclass(frozen=True)
class Held:
    """What an organisation's holds in force cover, by scope."""

    org_id: str
    holds: tuple[LegalHold, ...] = ()
    org: bool = False
    projects: frozenset[str] = field(default_factory=frozenset)
    workflows: frozenset[str] = field(default_factory=frozenset)
    deployments: frozenset[str] = field(default_factory=frozenset)
    users: frozenset[str] = field(default_factory=frozenset)
    end_users: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def of(cls, org_id: str, rows: list[LegalHold]) -> Held:
        by: dict[str, set[str]] = {s: set() for s in SCOPES}
        for r in rows:
            if r.target_id is not None:
                by[r.scope].add(r.target_id)
        return cls(
            org_id, tuple(rows), any(r.scope == "org" for r in rows), frozenset(by["project"]),
            frozenset(by["workflow"]), frozenset(by["deployment"]), frozenset(by["user"]), frozenset(by["end_user"]),
        )  # fmt: skip

    @property
    def any(self) -> bool:
        return bool(self.holds)

    def first(self, *scopes: str) -> LegalHold | None:
        return next((h for h in self.holds if h.scope in scopes), None)

    # ------------------------------------------------------------------------------- what retention may delete ----
    def free_threads(self) -> list[Any]:
        """Conditions true of the conversations no hold covers (add them to a query on `Thread`). Not for an
        organisation-wide hold: nothing is free then (check `org` first)."""
        out: list[Any] = []
        if self.projects:
            held = select(WorkflowRow.id).where(WorkflowRow.project_id.in_(sorted(self.projects)))
            out.append(Thread.workflow_id.not_in(held))
        if self.workflows:
            out.append(Thread.workflow_id.not_in(sorted(self.workflows)))
        if self.deployments:
            out.append(or_(Thread.deployment_id.is_(None), Thread.deployment_id.not_in(sorted(self.deployments))))
        if self.users:
            out.append(or_(Thread.created_by.is_(None), Thread.created_by.not_in(sorted(self.users))))
        if self.end_users:
            named = [Thread.end_user.like(f"api:%:{_like(u)}", escape="\\") for u in sorted(self.end_users)]
            out.append(or_(Thread.end_user.is_(None), ~or_(*named)))
        return out

    def free_files(self, table: Any, *, whose_known: bool = False) -> list[Any]:
        """Conditions true of the stored files no hold covers (`table`: StoredFile). An end user's files are known
        only through their runs: while one is held, no file given to a deployment is free, unless the caller already
        knows whose the files are (`whose_known`: an erasure, refused for a held person)."""
        out: list[Any] = []
        if self.projects:
            out.append(table.project_id.not_in(sorted(self.projects)))
        if self.deployments:
            out.append(or_(table.deployment_id.is_(None), table.deployment_id.not_in(sorted(self.deployments))))
        if self.end_users and not whose_known:
            out.append(table.deployment_id.is_(None))
        if self.users:
            out.append(or_(table.created_by.is_(None), table.created_by.not_in(sorted(self.users))))
        return out

    def free_guard_events(self, table: Any) -> list[Any]:
        """Conditions true of the guard decisions no project, workflow or deployment hold covers."""
        out: list[Any] = []
        for column, ids in ((table.project_id, self.projects), (table.workflow_id, self.workflows),
                            (table.deployment_id, self.deployments)):  # fmt: skip
            if ids:
                out.append(or_(column.is_(None), column.not_in(sorted(ids))))
        return out

    def holds_namespace(self, namespace: tuple[str, ...]) -> bool:
        """A long-term memory namespace that names a held member or end user."""
        labels = namespace[1:]
        return any(u in labels for u in self.users) or any(_is_end_user(lb, u) for lb in labels for u in self.end_users)

    def covering_namespace(self, namespace: tuple[str, ...]) -> LegalHold | None:
        """The first hold that keeps the memories of `namespace` (with the organisation's root), or None."""
        if self.org:
            return self.first("org")
        labels = namespace[1:]
        return next(
            (h for h in self.holds if h.target_id is not None and (
                (h.scope == "user" and h.target_id in labels)
                or (h.scope == "end_user" and any(_is_end_user(lb, h.target_id) for lb in labels)))),
            None,
        )  # fmt: skip

    # ----------------------------------------------------------------------------------------- what is refused ----
    def refuse(self, what: str, hold: LegalHold | None) -> None:
        if hold is not None:
            raise LegalHoldConflict(
                f"{what}: a legal hold keeps it ({describe(hold)}, hold {hold.id}): release the hold first",
                hold_id=hold.id, scope=hold.scope,
            )  # fmt: skip

    def refuse_org(self, what: str) -> None:
        """Refused while the organisation is held (an organisation-wide hold)."""
        self.refuse(what, self.first("org"))

    def refuse_any(self, what: str) -> None:
        """Refused while any hold is on in the organisation (deleting all of it)."""
        self.refuse(what, self.first("org") or (self.holds[0] if self.holds else None))

    def refuse_member(self, what: str, user_id: str) -> None:
        self.refuse_org(what)
        self.refuse(what, next((h for h in self.holds if h.scope == "user" and h.target_id == user_id), None))

    def refuse_end_user(self, what: str, user_id: str) -> None:
        self.refuse_org(what)
        self.refuse(what, next((h for h in self.holds if h.scope == "end_user" and h.target_id == user_id), None))

    def refuse_project(self, what: str, project_id: str) -> None:
        self.refuse_org(what)
        self.refuse(what, next((h for h in self.holds if h.scope == "project" and h.target_id == project_id), None))

    def refuse_workflow(self, what: str, workflow_id: str, project_id: str | None) -> None:
        self.refuse_org(what)
        found = next((h for h in self.holds if (h.scope, h.target_id) in
                      (("workflow", workflow_id), ("project", project_id))), None)  # fmt: skip
        self.refuse(what, found)

    async def covering_thread(self, session: AsyncSession, thread_id: str) -> LegalHold | None:
        """The first hold that keeps the conversation `thread_id`, or None."""
        if not self.any:
            return None
        if self.org:
            return self.first("org")
        q = (
            select(Thread.workflow_id, WorkflowRow.project_id, Thread.deployment_id, Thread.created_by, Thread.end_user)
            .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
            .where(Thread.id == thread_id)
        )
        row = (await session.execute(q)).first()
        if row is None:
            return None
        found = {"workflow": row.workflow_id, "project": row.project_id, "deployment": row.deployment_id,
                 "user": row.created_by}  # fmt: skip
        return next(
            (h for h in self.holds if (h.scope in found and found[h.scope] == h.target_id)
             or (h.scope == "end_user" and h.target_id is not None and _is_end_user(row.end_user, h.target_id))),
            None,
        )  # fmt: skip

    async def held_threads(self, session: AsyncSession, thread_ids: list[str]) -> set[str]:
        """Which of `thread_ids` a hold covers."""
        if not thread_ids or not self.any:
            return set()
        if self.org:
            return set(thread_ids)
        free = self.free_threads()
        held: set[str] = set()
        for i in range(0, len(thread_ids), 500):
            page = thread_ids[i : i + 500]
            kept = set((await session.scalars(select(Thread.id).where(Thread.id.in_(page), and_(*free)))).all())
            held |= set(page) - kept
        return held


def describe(h: LegalHold) -> str:
    if h.scope == "org":
        return "the whole organisation"
    noun = {"user": "member", "end_user": "end user"}.get(h.scope, h.scope)
    return f"{noun} {h.target_id}"


def _active() -> Any:
    return LegalHold.released_at.is_(None)


async def held(session: AsyncSession, org_id: str) -> Held:
    """The organisation's holds in force."""
    rows = list((await session.scalars(select(LegalHold).where(LegalHold.org_id == org_id, _active()))).all())
    return Held.of(org_id, rows)


async def list_holds(
    session: AsyncSession, org_id: str, *, released: bool, after: str | None, limit: int
) -> list[LegalHold]:
    """The organisation's holds, newest first (by id), a page at a time; with `released`, released ones too."""
    q = select(LegalHold).where(LegalHold.org_id == org_id)
    if not released:
        q = q.where(_active())
    if after:
        q = q.where(LegalHold.id < after)
    return list((await session.scalars(q.order_by(LegalHold.id.desc()).limit(limit))).all())


async def place(
    session: AsyncSession, org_id: str, scope: Scope, target_id: str | None, reason: str, by: str | None
) -> LegalHold:
    """Place a hold (committed). The same thing held twice gets a second hold: each is released on its own."""
    row = LegalHold(
        id=new_id("lgh"), org_id=org_id, scope=scope, target_id=None if scope == "org" else target_id,
        reason=reason, created_by=by,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def release(session: AsyncSession, org_id: str, hold_id: str, by: str | None, reason: str | None) -> LegalHold:
    """Release a hold (committed): retention and deletions apply again to what only it kept."""
    row = await session.get(LegalHold, hold_id)
    if row is None or row.org_id != org_id:
        raise NotFound(f"legal hold '{hold_id}' not found")
    if row.released_at is None:
        await session.execute(
            update(LegalHold)
            .where(LegalHold.id == hold_id, _active())
            .values(released_at=datetime.now(UTC), released_by=by, release_reason=reason)
        )
        await session.commit()
        await session.refresh(row)
    return row
