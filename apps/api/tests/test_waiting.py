"""P4: someone who only runs apps (the `user` role) decides what a step names them for, and nothing else. The page
opens decisions to people who had no access before, so what matters most here is what they do not see and cannot do."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select, update
from test_approval_links import _emailed, _status, smtp  # noqa: F401 - fixture
from test_approvers import APPROVE, _member, _waiting
from test_runs_v1 import triage_api  # noqa: F401 - fixture
from test_versions import edit_node

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db.models import AuditLog, InterruptTask, Membership, Organization, ProjectMember
from agentcanvas.services import approver_notices


@pytest.fixture
def acting(app):
    """Act as someone: `acting("usr_lee", "user")`; `acting(None)`: the admin again."""

    def act(user_id: str | None, role: str = "user", **more) -> None:
        app.dependency_overrides.pop(current_user, None)
        if user_id:
            app.dependency_overrides[current_user] = lambda: CurrentUser(
                id=user_id, org_id="org_default", role=role, memberships={"org_default": role}, **more
            )

    yield act
    app.dependency_overrides.pop(current_user, None)


async def _named(app, api, thread: str = "th_wait", **policy) -> dict:
    """An item that waits for whom `policy` names; two more people run apps, and one of them is Lee."""
    await _member(app, "usr_lee", "lee@example.com", "user")
    await _member(app, "usr_mo", "mo@example.com", "user", ("Finance",))
    await edit_node(api, api.wf_id, "n_ag", approvers=policy or {"people": ["Lee@Example.com"]})
    return await _waiting(api, api.wf_id, thread)


async def _list(api) -> list[dict]:
    r = await api.get("/v1/waiting")
    assert r.status_code == 200, r.text
    return r.json()


def _decide(api, item: dict, body: dict = APPROVE):
    return api.post(f"/v1/waiting/{item['id']}/decision", json=body)


async def test_a_person_who_only_runs_apps_decides_what_names_them(app, triage_api, acting):  # noqa: F811
    item = await _named(app, triage_api)
    acting("usr_lee")
    [mine] = await _list(triage_api)
    assert mine["id"] == item["id"] and mine["title"] == "Support triage" and mine["kind"] == "tool_approval"
    assert mine["payload"]["action_requests"] == item["payload"]["action_requests"]  # what is decided is shown
    r = await _decide(triage_api, mine)
    assert r.status_code == 200 and r.json() == {"decided": True}, r.text
    assert not {"x-run-id", "x-thread-id"} & set(r.headers)
    assert await _status(app, item["id"]) == ("decided", "usr_lee")
    assert await _list(triage_api) == [] and (await _decide(triage_api, mine)).status_code == 404  # once
    async with app.state.db.sessionmaker() as s:
        [entry] = (await s.scalars(select(AuditLog).where(AuditLog.action == "decide_mine"))).all()
    assert (
        entry.actor_id == "usr_lee"
        and entry.target == f"interrupt_id={item['id']}"
       
    assert "Invoice" not in str(entry.detail)
    )


async def test_they_see_nothing_of_the_run_behind_it_nor_of_the_workspace(app, triage_api, acting):  # noqa: F811
    item = await _named(app, triage_api)
    acting("usr_lee")
    [mine] = await _list(triage_api)
    assert set(mine) == {"id", "kind", "title", "step", "payload", "created_at", "preview"}
    text = json.dumps(mine)
    for hidden in ("run_id", "thread_id", "workflow_id", "project", "deciders", "canvas_node_id", item["run_id"],
                   item["thread_id"], item["workflow_id"], item["canvas_node_id"]):  # fmt: skip
        assert hidden not in text, hidden
    # the Inbox and everything around it stay closed, the item's own run and conversation too
    for path in ("/inbox", "/inbox/notices", f"/runs/{item['run_id']}", f"/threads/{item['thread_id']}",
                 f"/workflows/{item['workflow_id']}", "/projects"):  # fmt: skip
        assert (await triage_api.get(f"/v1{path}")).status_code == 403, path
    assert (await triage_api.post(f"/v1/inbox/{item['id']}/decision", json=APPROVE)).status_code == 403
    assert (await triage_api.post(f"/v1/threads/{item['thread_id']}/resume", json=APPROVE)).status_code == 403
    assert (await _status(app, item["id"]))[0] == "pending"


async def test_what_is_not_theirs_is_not_found(app, triage_api, acting):  # noqa: F811
    """Another person's item, one that names a role, and one that names nobody: not listed, not decided, and not
    told apart from an id that does not exist."""
    item = await _named(app, triage_api)
    missing = {"id": "int_nothing"}

    async def closed(who: str, role: str = "user", **more) -> None:
        acting(who, role, **more)
        assert await _list(triage_api) == [], who
        r = await _decide(triage_api, item)
        gone = await _decide(triage_api, missing)
        assert r.status_code == gone.status_code == 404 and r.json()["detail"] == gone.json()["detail"], r.text
        assert "Support triage" not in r.text and "lee" not in r.text.lower()
        assert (await _status(app, item["id"]))[0] == "pending"

    await closed("usr_mo")
    for policy in ({"roles": ["reviewer"]}, {"groups": ["Legal"]}, {"not_initiator": True}, {}, None):
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(InterruptTask).values(approvers=policy))
            await s.commit()
        await closed("usr_lee")
    async with app.state.db.sessionmaker() as s:  # escalated: to a role, which running apps is not
        await s.execute(update(InterruptTask).values(approvers={"people": ["x@y.zz"]}, assignee_role="reviewer"))
        await s.commit()
    await closed("usr_lee")


async def test_a_group_names_its_members(app, triage_api, acting):  # noqa: F811
    item = await _named(app, triage_api, groups=["finance"])
    acting("usr_lee")
    assert await _list(triage_api) == []
    acting("usr_mo")
    assert [i["id"] for i in await _list(triage_api)] == [item["id"]]


async def test_the_inboxs_own_rules_hold(app, triage_api, acting):  # noqa: F811
    """Four eyes, a step that keeps its starter out, a viewer's role, a private project, a token for running apps."""
    item = await _named(app, triage_api)

    async def stored(model, **values) -> None:
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(model).values(**values))
            await s.commit()

    async def closed() -> None:
        assert await _list(triage_api) == [] and (await _decide(triage_api, item)).status_code == 404

    acting("usr_lee")
    assert len(await _list(triage_api)) == 1
    await stored(
        InterruptTask, requested_by="usr_lee", approvers={"people": ["lee@example.com"], "not_initiator": True}
    )
    await closed()
    await stored(InterruptTask, approvers={"people": ["lee@example.com"]})
    assert len(await _list(triage_api)) == 1
    acting(None)
    r = await triage_api.put("/v1/org/settings", json={"limits": {"approve_own_runs": False}})
    assert r.status_code == 200, r.text
    acting("usr_lee")
    await closed()
    await stored(InterruptTask, requested_by="usr_dev")
    assert len(await _list(triage_api)) == 1
    # a viewer named on the step is refused as in the Inbox; so is a token made for running apps, whoever owns it
    acting("usr_lee", "viewer")
    await closed()
    for role in ("user", "reviewer", "admin"):  # a narrowed token must not be judged by what its owner may do
        acting("usr_lee", role, token_id="pat_1")
        await closed()
    # a project that is private and not theirs
    acting("usr_lee")
    async with app.state.db.sessionmaker() as s:
        org = await s.get(Organization, "org_default")
        org.settings = {**(org.settings or {}), "private_projects": True}
        await s.commit()
    await closed()
    async with app.state.db.sessionmaker() as s:
        s.add(ProjectMember(id="pmb_lee", project_id="prj_default", user_id="usr_lee", role="user"))
        await s.commit()
    assert len(await _list(triage_api)) == 1


async def test_another_organisations_items_are_not_found(app, triage_api, acting):  # noqa: F811
    item = await _named(app, triage_api)
    async with app.state.db.sessionmaker() as s:
        s.add(Organization(id="org_b", name="B"))
        await s.flush()
        s.add(Membership(org_id="org_b", user_id="usr_lee", role="user", accepted=True))
        await s.commit()
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        id="usr_lee", org_id="org_b", role="user", memberships={"org_b": "user"}
    )
    assert await _list(triage_api) == [] and (await _decide(triage_api, item)).status_code == 404


async def test_the_link_in_the_mail_decides_for_them_and_go_live_counts_them(app, triage_api, smtp):  # noqa: F811
    """They were sent Approve and Deny links that then refused them, and Go live said nobody may decide."""
    item, tokens, _ = await _emailed(app, triage_api, "th_mail")
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Membership).where(Membership.user_id == "usr_lee").values(role="user"))
        await s.commit()
        node = {"config": {"approvers": {"people": ["lee@example.com"]}}}
        assert await approver_notices.may_decide(s, "org_default", "prj_default", node) == ["usr_lee"]
        assert "usr_lee" not in await approver_notices.may_decide(s, "org_default", "prj_default", {"config": {}})
        # the same link, on a step that names a role only, does nothing for them
        await s.execute(update(InterruptTask).values(approvers={"roles": ["reviewer"]}))
        await s.commit()
    r = await triage_api.post("/v1/approval-links/decision", json={"token": tokens["Approve"]})
    assert r.status_code == 403, r.text
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(InterruptTask).values(approvers={"people": ["lee@example.com"]}))
        await s.commit()
    r = await triage_api.post("/v1/approval-links/decision", json={"token": tokens["Approve"]})
    assert r.status_code == 202, r.text
    assert await _status(app, item["id"]) == ("decided", "usr_lee")
