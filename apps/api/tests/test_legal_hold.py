"""Legal holds (SEC-6a): what a hold covers is kept from retention, data-subject erasure and deletion until released."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from test_data_subjects import ANA, ORG, ana_with_data, published, talk
from test_org_scope import PROJECT_B, act_as_b, org_b  # noqa: F401 - a fixture
from test_publish import make_greeter
from test_retention import age, converse

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db.models import AppUser, AuditLog, LegalHold, Membership, Organization, StoredFile, Thread
from agentcanvas.services.legal_holds import Held

HOLDS = "/v1/org/legal-holds"


async def hold(api, scope: str, target_id: str | None = None, reason: str = "Matter 2026-17") -> dict:
    r = await api.post(HOLDS, json={"scope": scope, "target_id": target_id, "reason": reason})
    assert r.status_code == 201, r.text
    return r.json()


async def release(api, hold_id: str) -> dict:
    r = await api.post(f"{HOLDS}/{hold_id}/release", json={"reason": "matter closed"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def act_as(app):
    def act(role: str, custom_role: str | None = None):
        app.dependency_overrides[current_user] = lambda: CurrentUser(
            id="usr_dev", org_id=ORG, role=role, memberships={ORG: role}, custom_role=custom_role
        )

    yield act
    app.dependency_overrides.pop(current_user, None)


async def test_holds_are_placed_listed_and_released_by_whoever_has_the_permission(app, api_client, act_as):
    wf = await make_greeter(api_client)
    first = await hold(api_client, "workflow", wf)
    org = await hold(api_client, "org")
    assert org["target_id"] is None and first["created_by"] == "usr_dev" and first["released_at"] is None
    page = (await api_client.get(HOLDS, params={"limit": 1})).json()
    assert [h["id"] for h in page["items"]] == [org["id"]] and page["next_cursor"] == org["id"]
    rest = (await api_client.get(HOLDS, params={"cursor": page["next_cursor"]})).json()
    assert [h["id"] for h in rest["items"]] == [first["id"]] and rest["next_cursor"] is None

    done = await release(api_client, org["id"])
    assert done["released_at"] and done["released_by"] == "usr_dev" and done["release_reason"] == "matter closed"
    assert [h["id"] for h in (await api_client.get(HOLDS)).json()["items"]] == [first["id"]]
    both = (await api_client.get(HOLDS, params={"released": "true"})).json()["items"]
    assert {h["id"] for h in both} == {first["id"], org["id"]}
    assert (await release(api_client, org["id"]))["released_at"] == done["released_at"]  # once is enough

    async with app.state.db.sessionmaker() as s:
        entries = (await s.scalars(select(AuditLog).where(AuditLog.action.like("%legal_hold")))).all()
    assert [(e.action, e.target, e.detail["reason"]) for e in entries] == [
        ("create_legal_hold", f"workflow={wf}", "Matter 2026-17"),
        ("create_legal_hold", f"org_id={ORG}", "Matter 2026-17"),
        ("release_legal_hold", f"legal_hold_id={org['id']}", "matter closed"),
        ("release_legal_hold", f"legal_hold_id={org['id']}", "matter closed"),
    ]

    act_as("builder")  # a builder may not, even to read the list
    assert (await api_client.get(HOLDS)).status_code == 403
    assert (await api_client.post(HOLDS, json={"scope": "org", "reason": "x"})).status_code == 403
    act_as("viewer", "auditor")  # nor an auditor, unless a custom role grants it
    assert (await api_client.get(HOLDS)).status_code == 403
    app.dependency_overrides.pop(current_user, None)
    r = await api_client.post(
        "/v1/org/roles", json={"key": "legal", "name": "Legal", "base": "viewer", "grants": ["legal.hold"]}
    )
    assert r.status_code == 201, r.text
    act_as("viewer", "legal")
    assert (await api_client.get(HOLDS)).status_code == 200
    assert (await api_client.post(HOLDS, json={"scope": "org", "reason": "x"})).status_code == 201


async def test_a_hold_names_what_is_the_organisations(app, api_client, org_b):  # noqa: F811
    for body in (
        {"scope": "project", "target_id": PROJECT_B},  # another organisation's
        {"scope": "workflow", "target_id": "wf_missing"},
        {"scope": "deployment", "target_id": "dep_missing"},
        {"scope": "user", "target_id": "usr_b"},  # a member elsewhere only
    ):
        r = await api_client.post(HOLDS, json={**body, "reason": "x"})
        assert r.status_code == 404, (body, r.text)
    for body in ({"scope": "org", "target_id": "org_default"}, {"scope": "project"}, {"scope": "org"}):
        assert (await api_client.post(HOLDS, json=body)).status_code == 422, body
    end_user = await hold(api_client, "end_user", "bob@example.com")
    assert end_user["target_id"] == "bob@example.com"
    async with app.state.db.sessionmaker() as s:
        entry = await s.scalar(select(AuditLog).where(AuditLog.action == "create_legal_hold"))
    assert entry is not None and entry.target.startswith("end_user_sha256=") and "bob" not in entry.target
    act_as_b(app)
    try:  # another organisation sees none of these, and cannot release them
        assert (await api_client.get(HOLDS)).json()["items"] == []
        assert (await api_client.post(f"{HOLDS}/{end_user['id']}/release", json={"reason": "x"})).status_code == 404
    finally:
        app.dependency_overrides.pop(current_user, None)


async def test_retention_keeps_what_a_hold_covers_until_it_is_released(app, api_client):
    wf_held, wf_free = await make_greeter(api_client), await make_greeter(api_client)
    await converse(api_client, wf_held, "th_held")
    await converse(api_client, wf_free, "th_free")
    for t in ("th_held", "th_free"):
        await age(app, t, 91)
    h = await hold(api_client, "workflow", wf_held)
    assert await app.state.retention.tick(datetime.now(UTC)) == ["th_free"]
    assert (await api_client.get("/v1/threads/th_held")).status_code == 200
    await release(api_client, h["id"])
    assert await app.state.retention.tick(datetime.now(UTC)) == ["th_held"]


async def test_each_scope_keeps_its_conversations_and_an_organisation_hold_keeps_everything(app, api_client):
    wf, dep, key = await published(api_client)
    other = await make_greeter(api_client)

    async def round_(n: int) -> dict[str, str]:
        made = {"bob": await talk(api_client, dep, key, "bob"), "carol": await talk(api_client, dep, key, "carol")}
        made["mine"], made["nobody"] = f"th_mine{n}", f"th_nobody{n}"
        await converse(api_client, wf, made["mine"])  # started by the dev admin
        await converse(api_client, other, made["nobody"])
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(Thread).where(Thread.id == made["nobody"]).values(created_by=None))
            await s.commit()
        for t in made.values():
            await age(app, t, 91)
        return made

    cases = [
        ("end_user", "bob", {"bob"}), ("deployment", dep, {"bob", "carol"}), ("user", "usr_dev", {"mine"}),
        ("workflow", other, {"nobody"}), ("project", "prj_default", {"bob", "carol", "mine", "nobody"}),
        ("org", None, {"bob", "carol", "mine", "nobody"}),
    ]  # fmt: skip
    for n, (scope, target, kept) in enumerate(cases):
        made = await round_(n)
        h = await hold(api_client, scope, target)
        gone = set(await app.state.retention.tick(datetime.now(UTC)))
        assert gone == {t for k, t in made.items() if k not in kept}, scope
        await release(api_client, h["id"])
        assert set(await app.state.retention.tick(datetime.now(UTC))) == {made[k] for k in kept}, scope


async def test_files_events_audit_and_memories_of_what_is_held_stay(app, api_client):
    job, now = app.state.retention, datetime.now(UTC)
    old = now - timedelta(days=500)
    async with app.state.db.sessionmaker() as s:
        s.add(AuditLog(org_id=ORG, action="old", target="-", created_at=old))
        for fid, by in (("fil_held", "usr_ana"), ("fil_free", None)):
            s.add(StoredFile(id=fid, project_id="prj_default", name="f.txt", media_type="text/plain", size=1,
                             sha256="x", data=b"x", created_by=by, last_used_at=old))  # fmt: skip
        await s.commit()
    store = app.state.runner.adapter.store
    await store.aput((f"org:{ORG}", "prefs", "user", ANA), "tea", {"value": "green"})
    await store.aput((f"org:{ORG}", "prefs", "user", "usr_dev"), "tea", {"value": "black"})
    async with app.state.db.sessionmaker() as s:
        s.add(AppUser(id=ANA, oidc_subject="oidc:ana", email="ana@example.com"))
        await s.flush()
        s.add(Membership(org_id=ORG, user_id=ANA, role="builder"))
        await s.commit()
    h = await hold(api_client, "user", ANA)
    job.memory_days = 7
    try:
        await job.tick(now)
        later = now + timedelta(days=30)
        assert await job.expire_memory(later, [ORG]) == 1  # the dev admin's, not Ana's
    finally:
        job.memory_days = 0
    assert await store.aget((f"org:{ORG}", "prefs", "user", ANA), "tea") is not None
    assert await store.aget((f"org:{ORG}", "prefs", "user", "usr_dev"), "tea") is None
    async with app.state.db.sessionmaker() as s:
        assert await s.get(StoredFile, "fil_held") is not None and await s.get(StoredFile, "fil_free") is None
        assert await s.scalar(select(AuditLog.id).where(AuditLog.action == "old")) is not None  # any hold keeps it
    await release(api_client, h["id"])
    await job.tick(now)
    async with app.state.db.sessionmaker() as s:
        assert await s.get(StoredFile, "fil_held") is None
        assert await s.scalar(select(AuditLog.id).where(AuditLog.action == "old")) is None


async def test_erasing_a_held_person_is_refused_and_held_conversations_stay(app, api_client):
    data = await ana_with_data(app, api_client)
    h = await hold(api_client, "user", ANA)
    r = await api_client.post(f"/v1/org/members/{ANA}/erase", json={"reason": "DSAR", "conversations": True})
    assert r.status_code == 409, r.text
    assert r.json()["type"].endswith("/legal-hold") and h["id"] in r.json()["detail"]
    async with app.state.db.sessionmaker() as s:
        assert await s.get(Thread, data["hers"]) is not None
    await release(api_client, h["id"])
    wf = await hold(api_client, "workflow", data["wf"])  # her conversation is in a held workflow: it stays
    r = await api_client.post(f"/v1/org/members/{ANA}/erase", json={"reason": "DSAR", "conversations": True})
    assert r.status_code == 200, r.text
    assert r.json()["conversations"] == 0 and r.json()["held"] == 1 and r.json()["account_erased"] is True
    async with app.state.db.sessionmaker() as s:
        assert await s.get(Thread, data["hers"]) is not None
    await release(api_client, wf["id"])


async def test_erasing_a_held_end_user_is_refused_and_others_keep_what_is_held(app, api_client):
    _, dep, key = await published(api_client)
    bob, carol = await talk(api_client, dep, key, "bob"), await talk(api_client, dep, key, "carol")
    h = await hold(api_client, "end_user", "bob")
    for call in (
        api_client.post(f"/v1/deployments/{dep}/end-users/erase", json={"user_id": "bob"},
                        headers={"Authorization": f"Bearer {key}"}),
        api_client.post("/v1/org/end-users/erase", json={"user_id": "bob", "reason": "DSAR"}),
    ):  # fmt: skip
        r = await call
        assert r.status_code == 409, r.text
    await hold(api_client, "deployment", dep)
    r = await api_client.post("/v1/org/end-users/erase", json={"user_id": "carol", "reason": "DSAR"})
    assert r.status_code == 200 and r.json()["conversations"] == 0 and r.json()["held"] == 1, r.text
    async with app.state.db.sessionmaker() as s:
        assert await s.get(Thread, bob) is not None and await s.get(Thread, carol) is not None
    await release(api_client, h["id"])


async def test_held_conversations_projects_and_workflows_are_not_deleted(app, api_client):
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_a")
    other = await api_client.post("/v1/projects", json={"name": "Other"})
    assert other.status_code == 201, other.text
    project = other.json()["id"]
    h = await hold(api_client, "workflow", wf)
    assert (await api_client.delete("/v1/threads/th_a")).status_code == 409
    assert (await api_client.delete(f"/v1/workflows/{wf}")).status_code == 409
    p = await hold(api_client, "project", project)
    assert (await api_client.delete(f"/v1/projects/{project}")).status_code == 409
    await release(api_client, p["id"])
    assert (await api_client.delete(f"/v1/projects/{project}")).status_code == 204
    await release(api_client, h["id"])
    assert (await api_client.delete("/v1/threads/th_a")).status_code == 204
    assert (await api_client.delete(f"/v1/workflows/{wf}")).status_code == 204


async def test_a_held_organisation_is_not_deleted_and_a_scheduled_deletion_waits(app, api_client):
    h = await hold(api_client, "project", "prj_default")
    r = await api_client.request("DELETE", "/v1/org", json={"confirm": "Default organisation", "reason": "ended"})
    assert r.status_code == 409 and "legal hold" in r.json()["detail"], r.text
    await release(api_client, h["id"])
    r = await api_client.request("DELETE", "/v1/org", json={"confirm": "Default organisation", "reason": "ended"})
    assert r.status_code == 202, r.text
    # in the grace period a hold can still be placed, and the deletion waits for it
    late = await hold(api_client, "org")
    due = datetime.now(UTC) + timedelta(days=30)
    assert await app.state.offboarding.tick(due) == []
    async with app.state.db.sessionmaker() as s:
        org = await s.get(Organization, ORG)
        assert org is not None and org.deleted_at is None and org.suspended_at is not None
    assert (await api_client.get(HOLDS)).status_code == 200
    await release(api_client, late["id"])  # the matter closed: the deletion goes ahead
    assert await app.state.offboarding.tick(due) == [ORG]


async def test_the_memory_inspector_does_not_delete_what_a_hold_keeps(app, api_client):
    """FIX-1: the memory inspector's erase and delete routes were not hold-checked (sec6a follow-up)."""
    store = app.state.runner.adapter.store
    ana, bob, dev = ("memories", "user", ANA), ("memories", "user", "api:dep_x:bob"), ("memories", "user", "usr_dev")
    for ns in (ana, bob, dev):
        await store.aput((f"org:{ORG}", *ns), "tea", {"value": "green"})
    async with app.state.db.sessionmaker() as s:
        s.add(AppUser(id=ANA, oidc_subject="oidc:ana", email="ana@example.com"))
        await s.flush()
        s.add(Membership(org_id=ORG, user_id=ANA, role="builder"))
        await s.commit()

    async def erase(ns: tuple[str, ...]):
        return await api_client.delete("/v1/memory/namespaces", params={"namespace": "/".join(ns)})

    h = await hold(api_client, "user", ANA)
    e = await hold(api_client, "end_user", "bob")
    for ns in (ana, bob, ("memories",)):  # the held one, or a prefix over it
        r = await erase(ns)
        assert r.status_code == 409, r.text
        assert r.json()["type"].endswith("/legal-hold")
    r = await api_client.delete("/v1/memory/items", params={"namespace": "/".join(ana), "key": "tea"})
    assert r.status_code == 409 and h["id"] in r.json()["detail"], r.text
    assert await store.aget((f"org:{ORG}", *ana), "tea") is not None
    assert await store.aget((f"org:{ORG}", *bob), "tea") is not None
    assert (await erase(dev)).json() == {"deleted": 1}  # nobody holds the dev admin's
    o = await hold(api_client, "org")
    await store.aput((f"org:{ORG}", *dev), "tea", {"value": "black"})
    assert (await erase(dev)).status_code == 409  # an organisation hold keeps every memory
    for x in (h, e, o):
        await release(api_client, x["id"])
    assert (await erase(("memories",))).json() == {"deleted": 3}


def test_a_held_persons_memories_are_kept_and_nobody_elses():
    """The namespaces retention and the memory inspector ask about: the organisation first, then the labels."""
    held = Held.of(ORG, [
        LegalHold(id="hold_u", org_id=ORG, scope="user", target_id="usr_1", reason="r"),
        LegalHold(id="hold_e", org_id=ORG, scope="end_user", target_id="ana:1", reason="r"),
    ])  # fmt: skip
    for labels, by in [
        (("usr_1",), "hold_u"),
        (("notes", "usr_1"), "hold_u"),
        (("api:dep_1:ana:1", "notes"), "hold_e"),  # of any deployment; the id itself may hold a colon
        (("usr_10",), None),
        (("api:dep_1:ana",), None),
        (("api:dep_1:ana:10",), None),
        (("web:dep_1:ana:1",), None),
        (("ana:1",), None),  # not a label an API caller's memories get
        ((), None),
    ]:
        found = held.covering_namespace((ORG, *labels))
        assert (found.id if found else None) == by, labels
        assert held.holds_namespace((ORG, *labels)) == (by is not None), labels
    assert not held.holds_namespace(("usr_1", "notes"))  # the first is the organisation's own


async def test_which_files_each_scope_keeps(app, api_client):
    """An end user's files are known only through their runs: while one is held, no deployment's file is free."""
    other = (await api_client.post("/v1/projects", json={"name": "Other"})).json()["id"]
    _, dep, _ = await published(api_client)
    _, second, _ = await published(api_client)
    old = datetime.now(UTC) - timedelta(days=500)
    files = {
        "ours": ("prj_default", None, None), "theirs": (other, None, None), "sent": ("prj_default", dep, None),
        "sent2": ("prj_default", second, None), "bys": ("prj_default", None, "usr_1"),
    }  # fmt: skip
    async with app.state.db.sessionmaker() as s:
        for name, (project, deployment, by) in files.items():
            s.add(StoredFile(id=f"fil_{name}", project_id=project, name=name, media_type="text/plain", size=1,
                             sha256="x", data=b"x", deployment_id=deployment, created_by=by,
                             last_used_at=old))  # fmt: skip
        await s.commit()
    for scope, target, kept in [
        ("project", "prj_default", {"ours", "sent", "sent2", "bys"}),
        ("deployment", dep, {"sent"}),
        ("user", "usr_1", {"bys"}),
        ("end_user", "bob", {"sent", "sent2"}),
        ("workflow", "wf_1", set()),
    ]:
        held = Held.of(ORG, [LegalHold(id="h", org_id=ORG, scope=scope, target_id=target, reason="r")])
        async with app.state.db.sessionmaker() as s:
            free = set(await s.scalars(select(StoredFile.name).where(*held.free_files(StoredFile))))
            assert free == set(files) - kept, scope
            if scope == "end_user":  # the caller knows whose the files are
                assert not held.free_files(StoredFile, whose_known=True)
