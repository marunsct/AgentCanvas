"""Waiting for me: the decisions a step names someone for, for people who otherwise only run apps (the `user` role).

The Inbox is a page for reviewers: it lists everything that waits in the projects they see, with links to runs and
workflows. A person who only runs apps may be named on a step too (a manager who approves one kind of request). They
get exactly those items here, and nothing around them: no run, conversation, workflow id, project or other decider.

Which items are theirs is decided by `_mine`, for the list and for a decision alike: the step names them (as a person
or through a group; roles are never enough below reviewer), they see its project, and every rule of the Inbox holds
(`approvers.refusal`, approving your own runs). An item that is not theirs is not found, whatever it is. An API token
gets nothing here, whoever made it: one for running apps must not become one that approves, and one that may decide has
the Inbox's routes.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.api import paging
from agentcanvas.api.audit import note, payload_hash
from agentcanvas.api.deps import CurrentUser, current_user, get_session, get_settings_dep, project_access
from agentcanvas.api.v1.runs import Decision, _decide, _decider, runner
from agentcanvas.db.models import InterruptTask, Project, Thread, WorkflowRow
from agentcanvas.errors import NotFound
from agentcanvas.runtime.runner import Runner
from agentcanvas.services import approvers, org_settings
from agentcanvas.services.project_access import Access
from agentcanvas.settings import Settings

router = APIRouter(tags=["inbox"])
SHOWN = ("kind", "value", "prompt", "question", "error", "response_schema", "action_requests")


class WaitingItem(BaseModel):
    """One decision that waits for you: what is asked and what it is about, nothing of the run behind it."""

    id: str
    kind: str = Field(description="approval, tool_approval (an AI asks to use a tool) or input (a question)")
    title: str = Field(description="the workflow's name")
    step: str | None = Field(description="the step that asks, by its label")
    payload: dict[str, Any] = Field(description="what is asked, as the Inbox shows it")
    created_at: datetime
    preview: bool = Field(description="a test: nothing it leads to is sent")


class WaitingPage(BaseModel):
    items: list[WaitingItem]
    next_cursor: str | None = Field(description="where the next page starts (none: this is the last)")


async def _mine(
    request: Request, session: AsyncSession, settings: Settings, user: CurrentUser, item: str | None = None
) -> dict[str, str]:
    """What waits for this person by name, newest first (or `item` alone, when it is theirs): its id, and their role in
    its project."""
    if user.token_id:
        return {}
    access: Access = await project_access(request, session, user)
    q = (
        select(InterruptTask.id, InterruptTask.approvers, InterruptTask.assignee_role, Project.id.label("project_id"))
        .join(Thread, Thread.id == InterruptTask.thread_id)
        .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Project.org_id == user.org_id, access.project_filter(), InterruptTask.status == "pending",
               InterruptTask.kind != "timer", InterruptTask.approvers.is_not(None))
        .order_by(InterruptTask.created_at.desc(), InterruptTask.id.desc())
    )  # fmt: skip
    rows = (await session.execute(q.where(InterruptTask.id == item) if item else q)).all()
    if not rows:
        return {}
    me = await approvers.member(session, _decider(user))
    own_ok = (await org_settings.of_org(session, settings, user.org_id)).approve_own_runs
    ruled = [x.id for x in rows if not own_ok or approvers.Approvers.of(x.approvers).not_initiator]
    by = await approvers.starters(session, ruled)
    out = {}
    for x in rows:
        policy, started = approvers.Approvers.of(x.approvers), by.get(x.id, frozenset())
        role, perms = access.role_in(x.project_id), access.permissions_in(x.project_id) or frozenset()
        if role is None or not policy.named:
            continue
        if not approvers.entitled(policy, role, perms) or (not own_ok and approvers.own_run(user.id, started)):
            continue
        if approvers.refusal(policy, x.assignee_role, replace(me, role=role), started) is None:
            out[x.id] = role
    return out


@router.get("/waiting", response_model=WaitingPage)
async def waiting(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
    limit: int = Query(100, ge=1, le=200),
    cursor: str | None = paging.cursor_query(),
) -> WaitingPage:
    """The decisions a workflow's step names you for, by your address or a group you are in, newest first. Only what
    you may decide now: what waits for others is not listed, nor how much of it there is."""
    mine = list(await _mine(request, session, settings, user))
    ids, after = paging.window(mine, limit, cursor, lambda i: i)
    q = (
        select(InterruptTask, WorkflowRow.name, WorkflowRow.draft_ir, Thread.preview)
        .join(Thread, Thread.id == InterruptTask.thread_id)
        .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .where(InterruptTask.id.in_(ids))
    )
    found = {x.id: _item(x, name, ir, preview) for x, name, ir, preview in (await session.execute(q)).all()}
    return WaitingPage(items=[found[i] for i in ids if i in found], next_cursor=after)


def _item(x: InterruptTask, name: str, ir: dict[str, Any] | None, preview: str | None) -> WaitingItem:
    node = next((n for n in (ir or {}).get("nodes", []) if n.get("id") == x.canvas_node_id), {})
    label = node.get("label") or str(node.get("name", "")).replace("_", " ").capitalize()
    asked = {k: v for k, v in (x.payload or {}).items() if k in SHOWN}
    return WaitingItem(id=x.id, kind=x.kind, title=name, step=label or None, payload=asked, created_at=x.created_at,
                       preview=bool(preview))  # fmt: skip


class Decided(BaseModel):
    decided: bool = Field(description="your answer was taken, and the run goes on")


@router.post("/waiting/{waiting_id}/decision", response_model=Decided)
async def decide_mine(
    waiting_id: str,
    body: Decision,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
) -> Decided:
    """Decide one of your items, as the Inbox does (`POST /inbox/{id}/decision`), without the run's id or result.
    One that is not yours, no longer waits or never existed is not found, in the same words."""
    # `waiting_id`, not `interrupt_id`: `org_scope` answers an unknown id in words of its own, which would tell it apart
    role = (await _mine(request, session, settings, user, waiting_id)).get(waiting_id)
    task = await session.get(InterruptTask, waiting_id) if role else None
    if task is None or role is None:
        raise NotFound(i18n.said("decide.notYours"))
    user.role = role  # in the item's project, as `org_scope` sets it for the Inbox
    note(request, target=f"interrupt_id={task.id}", kind=task.kind, payload_sha256=payload_hash(body.value))
    await _decide(session, settings, r, user, task, body.value, i18n.reader(request))
    return Decided(decided=True)
