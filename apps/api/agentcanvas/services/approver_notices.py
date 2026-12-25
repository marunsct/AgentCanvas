"""Whether the people who must approve hear that something waits (N5): a check of the Go-live checklist
(services/go_live.py) and what the Inbox says about it (`GET /v1/inbox/notices`).

A workflow with an approval in it goes live and pauses in the Inbox; unless the organisation tells its reviewers
(Settings > Organisation > Notifications) or a decider asked to be told (Settings > You > My notices), the request sits
there unseen. Each step that waits for a person needs somebody who may decide it, and at least one of them told.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.db.models import OrgNotifier
from agentcanvas.services import notifier, project_access
from agentcanvas.services.approvers import ROLES, RUN_ONLY, Approvers

CHECK = "approver_notices"
ASKING = ("core.approval", "core.human_input")
OPEN_ORG = "/settings/notifications"


@dataclass(frozen=True)
class Caller:
    """Who looks at the checklist: the fix offered is one they may do."""

    user_id: str
    may_set_org: bool = False  # may change the organisation's settings
    locale: str = "en"


@dataclass(frozen=True)
class Finding:
    status: Literal["ok", "todo", "warn", "skip"]
    title: str
    why: str
    fix: tuple[Literal["action", "open"], str, str | None] | None = None  # kind, label, where


def asks_a_person(node: dict[str, Any]) -> bool:
    """Whether a step waits for a person: an approval, a question, a tool or an action someone approves first."""
    cfg = node.get("config") or {}
    return node.get("type") in ASKING or bool(cfg.get("approve_tools")) or cfg.get("approve") is True


async def may_decide(s: AsyncSession, org_id: str, project_id: str, node: dict[str, Any]) -> list[str]:
    """The members who may decide what `node` asks: those it names, with a role that decides at all."""
    policy = Approvers.of((node.get("config") or {}).get("approvers"))
    roles = await project_access.member_roles(s, org_id, project_id)
    found = await notifier.deciders_of(s, org_id, policy, None, None, project_id)
    named = (*ROLES, RUN_ONLY) if policy.people or policy.groups else ROLES  # a person who only runs apps, by name
    return [uid for uid in found if roles.get(uid) in named]


async def check(
    s: AsyncSession, smtp: bool, org_id: str, project_id: str, nodes: Iterable[dict[str, Any]], caller: Caller | None
) -> Finding:
    """Whether every step of `nodes` that waits for a person has somebody who hears of it."""
    loc = caller.locale if caller else "en"

    def t(key: str, **values: Any) -> str:
        return i18n.t(f"golive.approvers.{key}", loc, **values)

    title = t("title")
    asking = [n for n in nodes if asks_a_person(n)]
    if not asking:
        return Finding("skip", title, t("none"))
    row = await s.get(OrgNotifier, org_id)
    channels = notifier.channels_on(row, smtp) if row else []
    told: set[str] = set()
    quiet: list[tuple[str, list[str]]] = []
    for n in asking:
        label = str(n.get("label") or n.get("name") or n.get("id"))
        people = await may_decide(s, org_id, project_id, n)
        if not people:
            who = Approvers.of((n.get("config") or {}).get("approvers")).summary(None, loc)
            return Finding("todo", title, t("nobody", step=label, who=who), ("open", t("fixStep"), f"node:{n['id']}"))
        asked = await notifier.asked_to_be_told(s, people) if smtp else set()
        told |= asked
        if not asked:
            quiet.append((label, people))
    if channels:
        names = ", ".join(t(f"channel.{c}") for c in channels)
        return Finding("ok", title, t("ok", channels=names))
    if not quiet:
        return Finding("ok", title, t("okPersonal", n=len(told)))
    label, people = quiet[0]
    mine = caller is not None and all(caller.user_id in p for _, p in quiet)
    only_you = mine and all(len(p) == 1 for _, p in quiet)
    why = t("onlyYou", step=label) if only_you else t("quiet", step=label, n=len(people))
    status: Literal["todo", "warn"] = "warn" if only_you else "todo"
    if caller is not None and smtp and caller.may_set_org and not only_you:
        return Finding(status, title, why, ("action", t("fixOrg"), None))
    if smtp and mine:
        return Finding(status, title, why, ("action", t("fixMe"), None))
    if not smtp:
        why = f"{why} {t('noMail')}"
    if caller is None or caller.may_set_org:
        return Finding(status, title, why, ("open", t("fixOpen"), OPEN_ORG))
    return Finding(status, title, f"{why} {t('askAdmin')}")
