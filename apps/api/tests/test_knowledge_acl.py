"""COMP-8: permission mirroring for knowledge sources. A source that mirrors permissions reads, at every sync, who may
read each file in the app (Google Drive, SharePoint) and keeps it on the file's document; a run a person started then
finds only what that person may open there (by their verified address, its domain and their SCIM groups), and a run
no person started finds the files everyone may read, or all of them where the source allows it. A step's cache is
kept per person, so one person's passages never answer another. Google Drive and Microsoft Graph are fakes."""

from __future__ import annotations

import re
from typing import Any

import httpx
import pytest
from connector_kit import ALICE, BOB, ORG, cclient, connect, enable, settings  # noqa: F401 - fixtures
from langgraph.cache.memory import InMemoryCache
from langgraph.graph import START, StateGraph
from langgraph.types import CachePolicy
from sqlalchemy import delete, select
from test_knowledge_sync import FakeDrive, drive_kb, sync
from test_knowledge_sync_sharepoint import LIB, TENANT, FakeGraph, library_kb
from typing_extensions import TypedDict

from agentcanvas import connectors
from agentcanvas import knowledge_search as ks
from agentcanvas.adapters.langchain import interpreter
from agentcanvas.connectors import executor
from agentcanvas.connectors.hooks import google_drive, sharepoint
from agentcanvas.db.models import AppUser, KnowledgeDocument, ScimGroup, ScimGroupMember
from agentcanvas.runtime.identity import CURRENT, RunIdentity
from agentcanvas.services import knowledge as kn
from agentcanvas.services import knowledge_acl, oauth

PUBLIC = {"type": "anyone", "allowFileDiscovery": True}


class SharedDrive(FakeDrive):
    """The fake Drive, with each file's permissions (`/files/<id>/permissions`)."""

    def __init__(self) -> None:
        super().__init__()
        self.perms: dict[str, list[dict[str, Any]]] = {}
        self.broken: set[str] = set()  # files whose permissions Drive will not give
        self.asked: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        m = re.fullmatch(r"/drive/v3/files/([A-Za-z0-9_-]+)/permissions", request.url.path)
        if request.url.host != "www.googleapis.com" or m is None:
            return super().handle(request)
        self.requests.append(request)
        if not self._authorised(request):
            return httpx.Response(401, json={"error": {"message": "Invalid Credentials"}})
        assert request.url.params["supportsAllDrives"] == "true" and "permissions(" in request.url.params["fields"]
        self.asked.append(m.group(1))
        if m.group(1) in self.broken:
            return httpx.Response(500, json={"error": {"message": "Backend Error"}})
        return httpx.Response(200, json={"permissions": self.perms.get(m.group(1), [])})


@pytest.fixture
async def drive(app, cclient, monkeypatch):  # noqa: F811
    fake = SharedDrive()
    monkeypatch.setattr(oauth, "client_factory", fake.client)
    monkeypatch.setattr(executor, "client_factory", fake.client)
    await enable(cclient, "google_drive")
    fake.add("f-hand", "Handbook", "top", "# Leave\n\nEveryone gets twenty-five vacation days a year.", "text/plain")
    fake.add("f-exp", "expenses.md", "top", "# Expenses\n\nTaxis are reimbursed with a receipt.", "text/markdown")
    fake.add("f-sub", "Policies", "top", mime="application/vnd.google-apps.folder")
    fake.add("f-sec", "security.txt", "f-sub", "Laptops lock after five idle minutes.")
    fake.add("f-ben", "benefits.md", "top", "# Benefits\n\nDental care is covered for the whole family.")
    fake.perms = {
        "f-hand": [PUBLIC],  # public on the web: everyone, runs no person started too
        "f-exp": [  # Alice's (the address as Drive writes it); a link anyone may use grants no one here
            {"type": "user", "emailAddress": "Alice@Example.com", "role": "writer"},
            {"type": "anyone", "allowFileDiscovery": False},
        ],
        "f-sec": [  # a group's; "anyone at example.com with the link" grants no one here
            {"type": "group", "emailAddress": "sales@example.com"},
            {"type": "domain", "domain": "example.com", "allowFileDiscovery": False},
        ],
        "f-ben": [{"type": "domain", "domain": "example.com", "allowFileDiscovery": True}],  # anyone at example.com
    }
    return fake


QUERIES = {"Leave": "vacation days", "Expenses": "taxis receipt", "security": "laptops idle", "Benefits": "dental care"}


async def seen(c: httpx.AsyncClient, kb_id: str, headers: dict[str, str]) -> set[str]:
    """What a person's search on the knowledge base's page finds, of the four files."""
    out = set()
    for title, query in QUERIES.items():
        r = await c.post(f"/v1/knowledge/{kb_id}/search", json={"query": query, "mode": "keyword"}, headers=headers)
        assert r.status_code == 200, r.text
        out |= {x["title"] for x in r.json()["results"]} & {title}
    return out


async def run_sees(app, user_id: str | None, name: str = "drive") -> set[str]:
    """What a Search knowledge block finds in a run acting for `user_id` (None: no person started it)."""
    search = kn.Searcher(app.state.db, kn.builtin_only, lambda _: {}).for_project("prj_default")
    token = CURRENT.set(RunIdentity(ORG, user_id, service_ok=True, run_id=None))
    try:
        out = set()
        for title, query in QUERIES.items():
            out |= {x["title"] for x in await search(name, query, mode="keyword")} & {title}
        return out
    finally:
        CURRENT.reset(token)


async def user_id(app, email: str) -> str:
    async with app.state.db.sessionmaker() as s:
        return (await s.scalar(select(AppUser.id).where(AppUser.email == email))) or ""


async def join(app, email: str, group: str, external_id: str | None = None) -> None:
    uid = await user_id(app, email)
    async with app.state.db.sessionmaker() as s:
        gid = f"grp_{abs(hash(group)) % 10**8}"
        if await s.get(ScimGroup, gid) is None:
            s.add(ScimGroup(id=gid, org_id=ORG, display_name=group, external_id=external_id))
            await s.flush()
        s.add(ScimGroupMember(group_id=gid, user_id=uid))
        await s.commit()


async def leave(app, email: str) -> None:
    uid = await user_id(app, email)
    async with app.state.db.sessionmaker() as s:
        await s.execute(delete(ScimGroupMember).where(ScimGroupMember.user_id == uid))
        await s.commit()


async def mirrored_kb(c: httpx.AsyncClient, fake: SharedDrive, **extra: Any) -> tuple[str, str]:
    kb_id, source_id = await drive_kb(c, fake)
    r = await c.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"mirror_permissions": True, **extra},
                      headers=ALICE)  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["mirror_permissions"] is True
    return kb_id, source_id


# --- two people, one knowledge base -----------------------------------------------------------------------------------


async def test_two_people_find_what_each_may_open_in_drive(app, cclient, drive):  # noqa: F811
    kb_id, source_id = await mirrored_kb(cclient, drive)
    done = await sync(cclient, kb_id, source_id)
    assert done["added"] == 4 and done["error"] is None and done["failed"] == [], done
    assert sorted(drive.asked) == ["f-ben", "f-exp", "f-hand", "f-sec"]  # each file's permissions, no folder's
    async with app.state.db.sessionmaker() as s:
        acls = {d.name: d.acl for d in (await s.scalars(select(KnowledgeDocument))).all()}
    assert acls == {
        "Handbook": ["anyone"], "expenses.md": ["user:alice@example.com"], "security.txt": ["group:sales@example.com"],
        "benefits.md": ["domain:example.com"],
    }  # fmt: skip

    assert await seen(cclient, kb_id, ALICE) == {"Leave", "Expenses", "Benefits"}
    assert await seen(cclient, kb_id, BOB) == {"Leave", "Benefits"}
    alice, bob = await user_id(app, "alice@example.com"), await user_id(app, "bob@example.com")
    assert await run_sees(app, alice) == {"Leave", "Expenses", "Benefits"}  # a run Alice started, likewise
    assert await run_sees(app, bob) == {"Leave", "Benefits"}
    assert await run_sees(app, None) == {"Leave"}  # a schedule: only what everyone may read


async def test_a_group_change_reaches_searches_at_once_and_a_revoked_permission_at_the_next_sync(
    app,
    cclient,  # noqa: F811
    drive,
):
    kb_id, source_id = await mirrored_kb(cclient, drive)
    await sync(cclient, kb_id, source_id)
    bob = await user_id(app, "bob@example.com")
    assert "security" not in await run_sees(app, bob)
    await join(app, "bob@example.com", "Sales@example.com")  # the identity provider adds Bob to the group (SCIM)
    assert "security" in await run_sees(app, bob)
    assert "security" in await seen(cclient, kb_id, BOB)
    await leave(app, "bob@example.com")
    assert "security" not in await run_sees(app, bob)

    drive.perms["f-exp"] = []  # Alice's access is taken away in Drive: searches follow at the next sync
    alice = await user_id(app, "alice@example.com")
    assert "Expenses" in await run_sees(app, alice)
    drive.downloads.clear()
    done = await sync(cclient, kb_id, source_id)
    assert done["unchanged"] == 4 and drive.downloads == []  # the permissions are read again, the files are not
    assert "Expenses" not in await run_sees(app, alice)


async def test_runs_no_person_started_find_everything_where_the_source_allows_it(app, cclient, drive):  # noqa: F811
    kb_id, source_id = await mirrored_kb(cclient, drive)
    await sync(cclient, kb_id, source_id)
    assert await run_sees(app, None) == {"Leave"}
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"service_access": "all"},
                            headers=ALICE)  # fmt: skip
    assert r.status_code == 200 and r.json()["service_access"] == "all"
    assert await run_sees(app, None) == set(QUERIES)  # at once, without a sync
    bob = await user_id(app, "bob@example.com")
    assert await run_sees(app, bob) == {"Leave", "Benefits"}  # people still find only their own
    await sync(cclient, kb_id, source_id)  # and a sync keeps it so
    assert await run_sees(app, None) == set(QUERIES)
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"service_access": "everyone"},
                            headers=ALICE)  # fmt: skip
    assert await run_sees(app, None) == {"Leave"}


async def test_switching_mirroring_on_hides_until_a_sync_and_off_shows_everything(app, cclient, drive):  # noqa: F811
    kb_id, source_id = await drive_kb(cclient, drive)
    await sync(cclient, kb_id, source_id)
    assert drive.asked == []  # no permissions read while it mirrors none
    assert await seen(cclient, kb_id, BOB) == set(QUERIES)
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"mirror_permissions": True},
                            headers=BOB)  # fmt: skip
    assert r.status_code == 403  # a builder cannot change who sees a source's documents
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"mirror_permissions": True},
                            headers=ALICE)  # fmt: skip
    assert r.status_code == 200, r.text
    assert await seen(cclient, kb_id, BOB) == set() and await run_sees(app, None) == set()  # until a sync reads them
    await sync(cclient, kb_id, source_id)
    assert await seen(cclient, kb_id, BOB) == {"Leave", "Benefits"}
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"mirror_permissions": False},
                            headers=ALICE)  # fmt: skip
    assert r.status_code == 200 and r.json()["mirror_permissions"] is False
    assert await seen(cclient, kb_id, BOB) == set(QUERIES)
    async with app.state.db.sessionmaker() as s:
        assert {d.acl for d in (await s.scalars(select(KnowledgeDocument))).all()} == {None}


async def test_a_file_whose_permissions_cannot_be_read_is_hidden_until_they_can(app, cclient, drive):  # noqa: F811
    kb_id, source_id = await mirrored_kb(cclient, drive)
    drive.broken = {"f-ben"}
    done = await sync(cclient, kb_id, source_id)
    assert done["added"] == 4 and [f["name"] for f in done["failed"]] == ["benefits.md"], done
    assert "who may open it" in done["failed"][0]["error"]
    assert await seen(cclient, kb_id, ALICE) == {"Leave", "Expenses"}  # fail closed
    drive.broken = set()
    await sync(cclient, kb_id, source_id)
    assert await seen(cclient, kb_id, ALICE) == {"Leave", "Expenses", "Benefits"}


async def test_an_export_leaves_out_what_runs_no_person_started_may_not_read(app, cclient, drive):  # noqa: F811
    kb_id, source_id = await mirrored_kb(cclient, drive)
    await sync(cclient, kb_id, source_id)
    async with app.state.db.sessionmaker() as s:
        svc = kn.KnowledgeService(s)
        _, chunks = ks.load_jsonl(await svc.export(await svc.get(kb_id)))
    assert {c["title"] for c in chunks} == {"Leave"}


async def test_s3_and_unknown_settings_cannot_mirror(app, cclient, drive):  # noqa: F811
    kb_id, source_id = await drive_kb(cclient, drive)
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"service_access": "some"},
                            headers=ALICE)  # fmt: skip
    assert r.status_code == 422
    async with app.state.db.sessionmaker() as s:
        sync_ = kn.KnowledgeService(s)
        from agentcanvas.services.knowledge_sync import KnowledgeSync

        with pytest.raises(kn.InvalidInput, match="S3 bucket"):
            await KnowledgeSync(s, sync_).can_mirror(kb_id, "s3")


# --- SharePoint -----------------------------------------------------------------------------------------------------


class SharedGraph(FakeGraph):
    def __init__(self) -> None:
        super().__init__()
        self.perms: dict[str, list[dict[str, Any]]] = {}

    def handle(self, request: httpx.Request) -> httpx.Response:
        m = re.fullmatch(rf"/v1.0/drives/{re.escape(LIB)}/items/([A-Za-z0-9_]+)/permissions", request.url.path)
        if request.url.host != "graph.microsoft.com" or m is None:
            return super().handle(request)
        self.requests.append(request)
        if not self._authorised(request):
            return httpx.Response(401, json={"error": {"code": "InvalidAuthenticationToken", "message": "expired"}})
        return httpx.Response(200, json={"value": self.perms.get(m.group(1), [])})


async def test_a_sharepoint_library_mirrors_people_and_entra_groups(app, cclient, monkeypatch):  # noqa: F811
    fake = SharedGraph()
    monkeypatch.setattr(oauth, "client_factory", fake.client)
    monkeypatch.setattr(executor, "client_factory", fake.client)
    await enable(cclient, "sharepoint", TENANT)
    await connect(cclient, fake, "sharepoint", service=True)
    fake.add("01SEC", "security.txt", text="Laptops lock after five idle minutes.")
    fake.add("01EXP", "expenses.md", text="# Expenses\n\nTaxis are reimbursed with a receipt.", mime="text/markdown")
    group = "8d3c1e2a-0b5f-4c11-9a2e-6f1b2c3d4e5f"
    fake.perms = {
        "01SEC": [{"id": "1", "roles": ["read"], "grantedToV2": {"group": {"id": group, "displayName": "Sales"}}},
                  {"id": "2", "roles": ["owner"], "grantedToV2": {"siteGroup": {"displayName": "HR Owners"}}}],
        "01EXP": [{"id": "3", "roles": ["write"],
                   "grantedToV2": {"siteUser": {"loginName": "i:0#.f|membership|alice@example.com"}}},
                  {"id": "4", "roles": ["read"], "link": {"scope": "organization", "type": "view"},
                   "grantedToV2": {"user": {"email": "bob@example.com"}}}],
    }  # fmt: skip
    kb_id, source_id = await library_kb(cclient, {"drive_id": LIB})
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"mirror_permissions": True},
                            headers=ALICE)  # fmt: skip
    assert r.status_code == 200, r.text
    done = await sync(cclient, kb_id, source_id)
    assert done["added"] == 2 and done["failed"] == [], done
    alice, bob = await user_id(app, "alice@example.com"), await user_id(app, "bob@example.com")
    assert await run_sees(app, alice, "hr") == {"Expenses"}
    assert await run_sees(app, bob, "hr") == set()  # an organisation-wide link grants no one here
    await join(app, "bob@example.com", "Sales", external_id=group.upper())  # SCIM names the Entra group by its id
    assert await run_sees(app, bob, "hr") == {"security"}


# --- the pieces -----------------------------------------------------------------------------------------------------


def test_principals_are_normalised_and_unknown_ones_dropped():
    found = knowledge_acl.normalise(
        ["user:Ana@Example.COM", "group: Sales Team ", "domain:@example.com", "ANYONE", "user:not-an-address",
         "domain:has space.com", "role:admin", 7, "group:", "service"]
    )  # fmt: skip
    assert found == ["anyone", "domain:example.com", "group:sales team", "user:ana@example.com"]
    assert knowledge_acl.normalise("anyone") == [] and knowledge_acl.normalise(None) == []
    assert knowledge_acl.with_service(["user:a@b.c", "service"], "everyone") == ["user:a@b.c"]
    assert knowledge_acl.with_service(["user:a@b.c"], "all") == ["service", "user:a@b.c"]
    assert not ks.readable([], frozenset({"anyone"})) and not ks.readable("anyone", frozenset({"anyone"}))
    assert ks.readable(None, frozenset()) and ks.readable(["x"], None)


def test_drive_and_graph_permissions_as_principals():
    assert google_drive.permissions({"permissions": [
        {"type": "user", "emailAddress": "a@x.com"}, {"type": "group", "emailAddress": "g@x.com"},
        {"type": "domain", "domain": "x.com", "allowFileDiscovery": True},
        {"type": "domain", "domain": "y.com", "allowFileDiscovery": False}, {"type": "anyone"},
        {"type": "user", "emailAddress": "gone@x.com", "deleted": True},
    ]}) == ["user:a@x.com", "group:g@x.com", "domain:x.com"]  # fmt: skip
    shared = [{"user": {"email": "b@x.com"}}, {"siteUser": {"loginName": "i:0#.f|membership|c@x.com"}}]
    assert sharepoint.permissions({"value": [
        {"grantedToV2": {"user": {"email": "a@x.com", "id": "u1"}}},
        {"grantedTo": {"user": {"email": "legacy@x.com"}}},
        {"grantedToV2": {"group": {"id": "g1", "email": "g@x.com"}}},
        {"grantedToV2": {"siteGroup": {"displayName": "Members"}}},
        {"link": {"scope": "anonymous"}, "grantedToV2": {"user": {"email": "creator@x.com"}}},
        {"link": {"scope": "users"}, "grantedToIdentitiesV2": shared},
    ]}) == [
        "user:a@x.com", "user:legacy@x.com", "group:g1", "group:g@x.com", "user:b@x.com", "user:c@x.com"
    ]  # fmt: skip


async def test_principals_of_a_person_and_of_a_run_no_one_started(app, cclient):  # noqa: F811
    await join(app, "bob@example.com", "Sales", external_id="EXT-1")
    async with app.state.db.sessionmaker() as s:
        bob = await s.scalar(select(AppUser.id).where(AppUser.email == "bob@example.com"))
        assert await knowledge_acl.principals(s, ORG, bob) == {
            "anyone", "user:bob@example.com", "domain:example.com", "group:sales", "group:ext-1"
        }  # fmt: skip
        assert await knowledge_acl.principals(s, "org_other", bob) == {
            "anyone", "user:bob@example.com", "domain:example.com"
        }  # another organisation's groups are not these  # fmt: skip
        assert await knowledge_acl.principals(s, ORG, None) == ks.UNATTENDED


class _S(TypedDict, total=False):
    q: str
    out: str


async def test_a_cached_step_is_kept_per_person():
    """One compiled graph serves every run of a workflow: a cached step's result must not answer another person."""
    calls: list[str | None] = []

    async def step(state: _S) -> _S:
        who = CURRENT.get()
        calls.append(who.user_id if who else None)
        return {"out": f"passages for {who.user_id if who else None}"}

    opts = interpreter._options({"policies": {"cache": {"ttl": 600}}})
    assert opts["cache_policy"].ttl == 600
    builder: Any = StateGraph(_S)
    builder.add_node("search", step, cache_policy=opts["cache_policy"])
    builder.add_edge(START, "search")
    graph = builder.compile(cache=InMemoryCache())

    async def run(user: str | None) -> str:
        token = CURRENT.set(RunIdentity(ORG, user))
        try:
            return (await graph.ainvoke({"q": "same question"}))["out"]
        finally:
            CURRENT.reset(token)

    assert await run("usr_alice") == "passages for usr_alice"
    assert await run("usr_bob") == "passages for usr_bob"  # not Alice's cached answer
    assert await run("usr_alice") == "passages for usr_alice"
    assert await run(None) == "passages for None"
    assert await run(None) == "passages for None"
    assert calls == ["usr_alice", "usr_bob", None]  # each caller's second run came from its own cache
    plain = CachePolicy()
    assert interpreter._per_caller(plain).key_func is not plain.key_func


async def test_connector_reads_permissions_with_one_connection(app, cclient, drive):  # noqa: F811
    await connect(cclient, drive, "google_drive", service=True)
    with connectors.acting_as(ORG, None, service_ok=True):
        found = await connectors.item_permissions(
            "google_drive", {"folder_id": "top"}, [{"id": "f-hand"}, {"id": "f-sec"}, {"id": "nope"}]
        )
    assert found == {"f-hand": ["anyone"], "f-sec": ["group:sales@example.com"], "nope": []}
