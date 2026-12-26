"""Who may decide an Inbox item (E-6): the `approvers` a step names (Ask for approval, Ask a person, and the tool
approvals of AI Agent and Deep Agent blocks).

A step that names nobody keeps the old behaviour: anyone who may answer the Inbox decides (the reviewer role and
above, minus the person who started the run when the organisation forbids approving your own runs), and on a
published workflow so may its caller (the deployment key, an MCP or A2A client, a share visitor's question, an event
handler). A step that names roles, SCIM groups or people sends the decision to them only, and the caller may answer
only when the step also allows `caller`. `not_initiator` keeps the person who started the run from deciding it:
`starters` says who that is, also for a run that came from a chat app, an e-mail or the published API, where the person
is not signed in here.

The step's setting is copied onto the Inbox item when the run pauses (`InterruptTask.approvers`), so a later edit of
the workflow does not change who decides a pause that is already waiting. An escalated item (`assignee_role`) may also
be decided by members with that role.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.db.models import AppUser, InterruptTask, Run, ScimGroup, ScimGroupMember, Thread
from agentcanvas.errors import Conflict, Forbidden, NotFound
from agentcanvas.ir.models import Workflow

ROLES = ("reviewer", "builder", "admin")
RUN_ONLY = "user"  # runs the apps shared with them; decides only what names them (`entitled`)


class Approvers(BaseModel):
    """A step's `approvers` setting (the node manifests hold its JSON Schema)."""

    model_config = ConfigDict(extra="ignore")
    roles: list[str] = Field(default_factory=list)
    groups: list[str] = Field(default_factory=list)
    people: list[str] = Field(default_factory=list)
    caller: bool = False
    not_initiator: bool = False
    escalate_to: str | None = None
    escalate_after_hours: int | None = None

    @classmethod
    def of(cls, stored: Any) -> Approvers:
        """The setting as stored on an Inbox item; anything unreadable counts as naming nobody."""
        try:
            return cls.model_validate(stored) if isinstance(stored, dict) else cls()
        except ValueError:
            return cls()

    @property
    def named(self) -> bool:
        """Names who may decide (rather than leaving it to anyone who answers the Inbox)."""
        return bool(self.roles or self.groups or self.people)

    @property
    def routed(self) -> bool:
        """Changes who may decide at all: then the caller of a published workflow answers only if allowed."""
        return self.named or self.not_initiator

    def summary(self, assignee_role: str | None = None, locale: str = "en") -> str:
        """Who may decide, in words: for an error message, a notification or the Inbox (in `locale`, HELP-12)."""
        roles: list[str] = list(dict.fromkeys([*self.roles, *([assignee_role] if assignee_role else [])]))
        parts = [i18n.t("deciders.roles", locale, roles=", ".join(roles), n=len(roles)) if roles else ""]
        parts += [i18n.t("deciders.groups", locale, groups=", ".join(self.groups)) if self.groups else ""]
        parts += [", ".join(self.people)]
        return "; ".join(p for p in parts if p) or i18n.t("deciders.anyone", locale)


def node_approvers(wf: Workflow) -> dict[str, dict[str, Any]]:
    """Each step's `approvers` (canvas node id -> setting), inside embedded subgraphs too: an interrupt names the
    step that asked, also when it sits in a subgraph."""
    out: dict[str, dict[str, Any]] = {}

    def walk(nodes: Iterable[Any]) -> None:
        for n in nodes:
            node_id, ntype, config = (
                (n.get("id"), n.get("type"), n.get("config") or {})
                if isinstance(n, dict)
                else (n.id, n.type, n.config or {})
            )
            if isinstance(config.get("approvers"), dict) and config["approvers"]:
                out[str(node_id)] = config["approvers"]
            inner = config.get("workflow") if ntype == "core.subgraph" else None
            if isinstance(inner, dict):
                walk(inner.get("nodes") or [])

    walk(wf.nodes)
    return out


def escalate_at(stored: Any, now: datetime | None = None) -> datetime | None:
    """When an item paused now escalates by its step's own "escalate after" (None: at the approval expiry, or never
    when the step does not escalate)."""
    policy = Approvers.of(stored)
    if not policy.escalate_to or not policy.escalate_after_hours:
        return None
    return (now or datetime.now(UTC)) + timedelta(hours=policy.escalate_after_hours)


@dataclass(frozen=True)
class Decider:
    """Who is answering: a member of the organisation (a user id and their role there), or, with no user, the caller
    of a published workflow."""

    user_id: str | None = None
    role: str | None = None
    org_id: str | None = None


CALLER = Decider()


@dataclass
class Member:
    """What a member's right to decide depends on, looked up once for any number of items."""

    user_id: str
    role: str
    email: str = ""
    groups: set[str] = field(default_factory=set)


async def member(session: AsyncSession, who: Decider) -> Member:
    assert who.user_id is not None and who.role is not None
    email = await session.scalar(select(AppUser.email).where(AppUser.id == who.user_id))
    groups = await session.scalars(
        select(ScimGroup.display_name)
        .join(ScimGroupMember, ScimGroupMember.group_id == ScimGroup.id)
        .where(ScimGroupMember.user_id == who.user_id, ScimGroup.org_id == who.org_id)
    )
    return Member(who.user_id, who.role, (email or "").strip().lower(), {g.casefold() for g in groups.all()})


def entitled(policy: Approvers, role: str | None, perms: Iterable[str]) -> bool:
    """Whether someone with this role and these permissions in the item's project may decide at all (whether they may
    decide this item is `refusal`'s to say): those with `inbox.decide`, and a person who only runs apps when the step
    names people or groups. A viewer was given a role that reads and does not decide, so naming one is not enough."""
    held = set(perms)
    return "inbox.decide" in held or (role == RUN_ONLY and "apps.use" in held and bool(policy.people or policy.groups))


# run labels that say who asked, for a run nobody signed in here started; a run that answers its pause keeps them
STARTED_BY = "agentcanvas_started_by"  # the member (a user id) whose address the person has, or `UNKNOWN`
STARTED_BY_CHAT = "agentcanvas_started_by_chat"  # the person, as their chat app names them
UNKNOWN = "?"  # a person started it and the chat app did not say who: nobody here can be told apart from them


async def asked_labels(session: AsyncSession, ids: Collection[str]) -> dict[str, str]:
    """What the runs these items paused say about who asked (the runs that go on from them say it too)."""
    out: dict[str, str] = {}
    q = select(Run.labels).join(InterruptTask, InterruptTask.run_id == Run.id).where(InterruptTask.id.in_(list(ids)))
    for labels in (await session.scalars(q)).all():
        out |= {k: v for k, v in (labels or {}).items() if k in (STARTED_BY, STARTED_BY_CHAT)}
    return out


async def member_with(session: AsyncSession, email: str | None) -> str | None:
    """The user id of the person with this e-mail address, if there is one."""
    if not email or not email.strip():
        return None
    q = select(AppUser.id).where(func.lower(AppUser.email) == email.strip().lower())
    return await session.scalar(q.limit(1))


async def starters(session: AsyncSession, ids: Collection[str]) -> dict[str, frozenset[str]]:
    """Who started the run behind each of these Inbox items, as user ids: the person whose run asked, else who
    started the conversation; the person a chat message or an e-mail came from (`STARTED_BY`); and the end user the
    published API was called for, when that is a member's id, address or sign-in. Only ever used to refuse: an address
    nobody vouched for can keep a person from deciding, never let them."""
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(InterruptTask.id, InterruptTask.requested_by, Thread.created_by, Thread.end_user, Run.labels)
            .join(Thread, Thread.id == InterruptTask.thread_id)
            .outerjoin(Run, Run.id == InterruptTask.run_id)
            .where(InterruptTask.id.in_(list(ids)))
        )
    ).all()
    out: dict[str, set[str]] = {}
    named: dict[str, str] = {}  # item -> whom the API's caller said it called for
    for iid, requested_by, created_by, end_user, labels in rows:
        out[iid] = {u for u in (requested_by or created_by, (labels or {}).get(STARTED_BY)) if u}
        parts = (end_user or "").split(":", 2)  # data_subjects.end_user_label
        if len(parts) == 3 and parts[0] == "api":
            named[iid] = parts[2].strip().lower()
    if named:
        who = set(named.values())
        email, subject = func.lower(AppUser.email), func.lower(AppUser.oidc_subject)
        q = select(AppUser.id, email, subject).where(
            or_(func.lower(AppUser.id).in_(who), email.in_(who), subject.in_(who))
        )
        people = (await session.execute(q)).all()
        for iid, name in named.items():
            out[iid] |= {p[0] for p in people if name in (p[0].lower(), p[1], p[2])}
    return {iid: frozenset(found) for iid, found in out.items()}


def own_run(user_id: str, started: Collection[str]) -> str | None:
    """The key of why a rule against deciding one's own run refuses this person; None when it does not."""
    if user_id in started:
        return "deciders.ownRun"
    return "deciders.starterUnknown" if UNKNOWN in started else None


def refusal(
    policy: Approvers, assignee_role: str | None, m: Member, started: Collection[str], locale: str = "en"
) -> str | None:
    """Why `m` may not decide an item with this setting (in `locale`), or None when they may. `started`: who started
    its run (`starters`)."""
    if policy.not_initiator and (why := own_run(m.user_id, started)):
        return i18n.t("deciders.notStarter" if why == "deciders.ownRun" else why, locale)
    if not policy.named:
        return None
    if m.role in policy.roles or (assignee_role and m.role == assignee_role):
        return None
    if m.email and m.email in {p.strip().lower() for p in policy.people}:
        return None
    if m.groups & {g.casefold() for g in policy.groups}:
        return None
    return i18n.t("deciders.only", locale, who=policy.summary(assignee_role, locale))


def caller_refusal(policy: Approvers) -> str | None:
    if policy.routed and not policy.caller:
        return (
            "this step is decided by the people its workflow names, in the AgentCanvas Inbox; the caller of the "
            "published workflow cannot answer it"
        )
    return None


async def check(
    session: AsyncSession,
    tasks: Iterable[InterruptTask],
    who: Decider,
    locale: str = "en",
) -> None:
    """Refuse (403, in `locale`) unless `who` may decide every one of `tasks`."""
    tasks = list(tasks)
    m: Member | None = None
    started = await starters(session, [t.id for t in tasks]) if who.user_id is not None else {}
    for task in tasks:
        policy = Approvers.of(task.approvers)
        if who.user_id is None:
            why = caller_refusal(policy)
        else:
            if m is None:
                m = await member(session, who)
            why = refusal(policy, task.assignee_role, m, started.get(task.id, frozenset({UNKNOWN})), locale)
        if why:
            raise Forbidden(why)


# refusals that know their key: the web app's reader gets them in their language (i18n.tell)
EXPIRED = i18n.said("decide.expired")
WITHDRAWN = i18n.said("decide.withdrawn")


def over(interrupt_id: str, status: str) -> i18n.Said:
    """What someone hears who answers an item that is not waiting any more."""
    if status == "withdrawn":
        return WITHDRAWN
    key = status if status in ("expired", "cancelled") else "decided"
    return i18n.said(f"decide.over.{key}", id=interrupt_id)


async def answered(session: AsyncSession, thread_id: str, interrupt_id: str | None) -> InterruptTask | None:
    """The Inbox item a resume of the conversation answers: the one it names, else the only one waiting. None when
    nothing waits (a debug breakpoint goes on). Two pauses can wait at once (approvals on parallel branches): an
    answer that names neither is refused rather than given to one of them, which could approve the wrong step."""
    q = select(InterruptTask).where(InterruptTask.thread_id == thread_id)
    if interrupt_id:
        row = await session.scalar(q.where(InterruptTask.id == interrupt_id))
        if row is None:
            raise NotFound(f"this conversation has no question '{interrupt_id}'")
        if row.status == "expired":  # retention.py cancelled its run: it must not go on
            raise Conflict(EXPIRED)
        if row.status == "withdrawn":
            raise Conflict(WITHDRAWN)
        if row.status != "pending":
            raise Conflict(over(interrupt_id, "decided"))
        return row
    waiting = list((await session.scalars(q.where(InterruptTask.status == "pending"))).all())
    if len(waiting) > 1:
        ids = sorted(t.id for t in waiting)
        raise Conflict(
            f"this conversation waits for {len(ids)} answers; name the one you answer with interrupt_id "
            f"({', '.join(ids)})",
            pending=ids,
        )
    if waiting:
        return waiting[0]
    # what the conversation's last run asked expired (not an older run's): its run was cancelled
    ended = select(Run.id).where(Run.thread_id == thread_id, Run.status != "running").order_by(Run.id.desc())
    gone = q.where(
        InterruptTask.status.in_(("expired", "cancelled", "withdrawn")),
        InterruptTask.run_id == ended.limit(1).scalar_subquery(),
    )
    row = await session.scalar(gone.limit(1))
    if row is not None:  # a Wait step that Stop or the kill switch ended is "cancelled": its run went with it
        # withdrawn: an answer naming nothing must not go to whatever the moved-on conversation asks next
        raise Conflict(
            {"cancelled": "this run's wait was cancelled, and the run with it", "withdrawn": WITHDRAWN}.get(
                row.status, EXPIRED
            )
        )
    return None


async def withdraw(
    session: AsyncSession, thread_id: str, held: Iterable[str], now: datetime, asked_before: datetime | None = None
) -> list[str]:
    """Withdraw the conversation's Inbox items its saved state no longer asks (`held`: the pauses it holds): a
    state edit, a replay from an earlier point or a new message moved it past them, and an answer would only be
    refused. A Wait step left behind is cancelled instead (nobody answers one). `asked_before`: only items asked
    before then (when the state was read), never one a run that started since has just asked. Returns the ids
    withdrawn; does not commit."""
    left = (InterruptTask.thread_id == thread_id, InterruptTask.status == "pending")
    stale = select(InterruptTask.id, InterruptTask.kind).where(*left, InterruptTask.id.not_in(list(held)))
    if asked_before is not None:
        stale = stale.where(InterruptTask.created_at <= asked_before)
    found = (await session.execute(stale)).all()
    people = [i for i, kind in found if kind != "timer"]
    timers = [i for i, kind in found if kind == "timer"]
    for ids, status in ((people, "withdrawn"), (timers, "cancelled")):
        if ids:
            await session.execute(
                update(InterruptTask)
                .where(InterruptTask.id.in_(ids), InterruptTask.status == "pending")
                .values(status=status, decided_at=now)
            )
    return people


async def still_waits(session: AsyncSession, thread_id: str) -> bool:
    """Whether anything of the conversation waits in the Inbox."""
    left = (InterruptTask.thread_id == thread_id, InterruptTask.status == "pending")
    return await session.scalar(select(InterruptTask.id).where(*left).limit(1)) is not None


async def check_pending(session: AsyncSession, thread_id: str, interrupt_id: str | None, who: Decider) -> str | None:
    """`check` for what a resume of the conversation answers (`answered`); returns that item's id, which the resume
    names, so the engine never has to guess."""
    task = await answered(session, thread_id, interrupt_id)
    await check(session, [task] if task else [], who)
    return task.id if task else None
