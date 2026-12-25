"""COMP-6: a knowledge base kept in step with a Google Drive folder (with the folders inside it) or an S3 bucket
prefix. A sync adds new files, replaces changed ones (a new revision with the same text embeds nothing), removes
deleted ones, skips what it cannot read, keeps to its caps, resumes after a crash, and reads with the organisation's
service connection only. Google Drive is a fake provider (OAuth and its API); the S3 bucket is a mock transport that
checks each request's Signature Version 4."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from connector_kit import ALICE, BOB, cclient, connect, enable, settings  # noqa: F401 - fixtures
from fake_provider import FakeProvider
from sqlalchemy import select

from agentcanvas import connectors
from agentcanvas.connectors import executor
from agentcanvas.connectors.manifest import builtin
from agentcanvas.db.models import KnowledgeDocument
from agentcanvas.services import knowledge as kn
from agentcanvas.services import knowledge_sync as ksync
from agentcanvas.services import oauth

P = "/v1/projects/prj_default"
FOLDER = "application/vnd.google-apps.folder"
DOC = "application/vnd.google-apps.document"


class FakeDrive(FakeProvider):
    """Google's sign-in (the fake provider's) and a small Drive: files in folders, listed a page at a time,
    downloaded (alt=media) or exported (Google Docs)."""

    def __init__(self) -> None:
        super().__init__(builtin()["google_drive"])
        self.files: dict[str, dict] = {}
        self.page_size = 2
        self.downloads: list[str] = []
        self.tokens_seen: list[str] = []

    def add(self, fid: str, name: str, parent: str, text: str = "", mime: str = "text/plain", size: int | None = None):
        body = text.encode()
        self.files[fid] = {"id": fid, "name": name, "mimeType": mime, "parents": [parent], "version": "1",
                           "content": body, "size": size if size is not None else len(body)}  # fmt: skip

    def edit(self, fid: str, text: str | None = None) -> None:
        f = self.files[fid]
        f["version"] = str(int(f["version"]) + 1)
        if text is not None:
            f["content"] = text.encode()
            f["size"] = len(f["content"])

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "www.googleapis.com":
            return super().handle(request)
        self.requests.append(request)
        if not self._authorised(request):
            return httpx.Response(401, json={"error": {"message": "Invalid Credentials"}})
        self.tokens_seen.append(request.headers["authorization"])
        path = request.url.path.removeprefix("/drive/v3")
        q = dict(request.url.params)
        if path == "/files":
            return self._list(q)
        m = re.fullmatch(r"/files/([A-Za-z0-9_-]+)(/export)?", path)
        assert m, path
        f = self.files.get(m.group(1))
        if f is None:
            return httpx.Response(404, json={"error": {"message": "File not found"}})
        self.downloads.append(f["id"])
        if m.group(2):  # a Google Doc, exported
            assert f["mimeType"] == DOC and q == {"mimeType": "text/markdown"}, q
            return httpx.Response(200, content=f["content"], headers={"content-type": "text/markdown"})
        assert q == {"alt": "media", "supportsAllDrives": "true"}, q
        return httpx.Response(200, content=f["content"], headers={"content-type": f["mimeType"]})

    def _list(self, q: dict[str, str]) -> httpx.Response:
        parent = re.match(r"'([^']+)' in parents", q["q"]).group(1)  # type: ignore[union-attr]
        found = [f for f in sorted(self.files.values(), key=lambda f: f["id"]) if parent in f["parents"]]
        if "mimeType = 'application/vnd.google-apps.folder'" in q["q"]:  # browsing
            return httpx.Response(200, json={"files": [{"id": f["id"], "name": f["name"]} for f in found
                                                       if f["mimeType"] == FOLDER]})  # fmt: skip
        start = int(q.get("pageToken") or 0)
        page = found[start : start + self.page_size]
        files = []
        for f in page:
            out = {k: f[k] for k in ("id", "name", "mimeType", "version")}
            out["webViewLink"] = f"https://drive.google.com/file/d/{f['id']}/view"
            if f["mimeType"] not in (FOLDER, DOC):
                out["size"] = str(f["size"])  # Drive sends sizes as strings, and none for its own formats
            files.append(out)
        body: dict = {"files": files}
        if start + self.page_size < len(found):
            body["nextPageToken"] = str(start + self.page_size)
        return httpx.Response(200, json=body)


@pytest.fixture
async def drive(app, cclient, monkeypatch):  # noqa: F811
    fake = FakeDrive()
    monkeypatch.setattr(oauth, "client_factory", fake.client)
    monkeypatch.setattr(executor, "client_factory", fake.client)
    await enable(cclient, "google_drive")
    fake.add("f-hand", "Handbook", "top", "# Leave\n\nEveryone gets twenty-five vacation days a year.", DOC)
    fake.add("f-exp", "expenses.md", "top", "# Expenses\n\nTaxis are reimbursed with a receipt.", "text/markdown")
    fake.add("f-sub", "Policies", "top", mime=FOLDER)
    fake.add("f-sec", "security.txt", "f-sub", "Laptops lock after five idle minutes.")
    fake.add("f-vid", "welcome.mp4", "top", "binary", "video/mp4")
    fake.add("f-big", "archive.txt", "top", "x", size=30 * 2**20)
    return fake


async def drive_kb(c: httpx.AsyncClient, fake: FakeDrive, *, service: bool = True) -> tuple[str, str]:
    if service:
        await connect(c, fake, "google_drive", service=True)
    r = await c.post(f"{P}/knowledge", json={"name": "drive"}, headers=ALICE)
    assert r.status_code == 201, r.text
    kb_id = r.json()["id"]
    r = await c.post(f"/v1/knowledge/{kb_id}/sources", headers=ALICE,
                     json={"connector": "google_drive", "name": "Team", "config": {"folder_id": "top"}})  # fmt: skip
    assert r.status_code == 201, r.text
    return kb_id, r.json()["id"]


async def sync(c: httpx.AsyncClient, kb_id: str, source_id: str, headers=ALICE) -> dict:
    r = await c.post(f"/v1/knowledge/{kb_id}/sources/{source_id}/sync", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def docs(c: httpx.AsyncClient, kb_id: str) -> dict[str, dict]:
    return {d["name"]: d for d in (await c.get(f"/v1/knowledge/{kb_id}/documents", headers=ALICE)).json()}


async def found(c: httpx.AsyncClient, kb_id: str, query: str) -> list[str]:
    r = await c.post(f"/v1/knowledge/{kb_id}/search", json={"query": query, "mode": "keyword"}, headers=ALICE)
    return [x["title"] for x in r.json()["results"]]


def counts(done: dict) -> tuple[int, int, int, int, int]:
    return done["added"], done["updated"], done["removed"], done["unchanged"], done["skipped"]


# --- Google Drive ---------------------------------------------------------------------------------------------------


async def test_a_drive_folder_is_added_updated_and_removed_as_its_files_are(app, cclient, drive):  # noqa: F811
    kb_id, source_id = await drive_kb(cclient, drive)
    done = await sync(cclient, kb_id, source_id)
    # the Doc (exported as Markdown), the Markdown file and the file in the folder inside; a video skipped
    assert counts(done) == (3, 0, 0, 0, 1) and done["error"] is None and not done["more"], done["failed"]
    assert [f["name"] for f in done["failed"]] == ["archive.txt"] and "not fetched" in done["failed"][0]["error"]
    assert "f-big" not in drive.downloads and "f-vid" not in drive.downloads  # neither was fetched at all
    have = await docs(cclient, kb_id)
    assert set(have) == {"Handbook", "expenses.md", "security.txt"}
    assert have["Handbook"]["url"] == "https://drive.google.com/file/d/f-hand/view"  # results cite the Drive file
    assert have["Handbook"]["source"] == "synced" and have["Handbook"]["source_id"] == source_id
    assert await found(cclient, kb_id, "vacation days") == ["Leave"]  # its first heading, as for uploads
    assert await found(cclient, kb_id, "laptops idle") == ["security"]

    drive.downloads.clear()
    again = await sync(cclient, kb_id, source_id)
    assert counts(again) == (0, 0, 0, 3, 1) and drive.downloads == []  # nothing changed: nothing fetched

    drive.edit("f-hand", "# Leave\n\nEveryone gets thirty vacation days a year.")
    drive.edit("f-exp")  # a new revision with the same text (renamed, shared...): nothing to embed again
    del drive.files["f-sec"]  # deleted in Drive
    version = (await cclient.get(f"/v1/knowledge/{kb_id}", headers=ALICE)).json()["version"]
    done = await sync(cclient, kb_id, source_id)
    assert counts(done) == (0, 1, 1, 1, 1), done
    assert sorted(drive.downloads) == ["f-exp", "f-hand"]
    have = await docs(cclient, kb_id)
    assert set(have) == {"Handbook", "expenses.md"}
    assert (
        "thirty"
        in (
            await cclient.post(
                f"/v1/knowledge/{kb_id}/search", headers=ALICE, json={"query": "vacation", "mode": "keyword"}
            )
        ).json()["results"][0]["text"]
    )
    assert (await cclient.get(f"/v1/knowledge/{kb_id}", headers=ALICE)).json()["version"] > version
    async with app.state.db.sessionmaker() as s:
        rows = (await s.scalars(select(KnowledgeDocument).where(KnowledgeDocument.source_id == source_id))).all()
        assert {(d.external_id, d.external_rev) for d in rows} == {("f-hand", "2"), ("f-exp", "2")}

    listed = (await cclient.get(f"/v1/knowledge/{kb_id}/sources", headers=ALICE)).json()
    assert [(x["name"], x["documents"], x["running"], x["last"]["updated"]) for x in listed] == [("Team", 2, False, 1)]


async def test_a_synced_document_is_removed_with_its_source_not_by_hand(cclient, drive):  # noqa: F811
    kb_id, source_id = await drive_kb(cclient, drive)
    await sync(cclient, kb_id, source_id)
    handbook = (await docs(cclient, kb_id))["Handbook"]
    r = await cclient.delete(f"/v1/knowledge/{kb_id}/documents/{handbook['id']}", headers=ALICE)
    assert r.status_code == 409 and "remove it there" in r.json()["detail"]
    r = await cclient.post(f"/v1/knowledge/{kb_id}/documents/text", json={"title": "Mine", "text": "kept"},
                           headers=ALICE)  # fmt: skip
    assert r.status_code == 201
    assert (await cclient.delete(f"/v1/knowledge/{kb_id}/sources/{source_id}", headers=ALICE)).status_code == 204
    assert set(await docs(cclient, kb_id)) == {"Mine"}  # the source's documents went with it, the rest stayed
    assert (await cclient.get(f"/v1/knowledge/{kb_id}/sources", headers=ALICE)).json() == []


async def test_a_sync_reads_with_the_service_connection_only(cclient, drive):  # noqa: F811
    """Bob (a builder) connected his own Drive; the source still needs the organisation's service connection, and
    adding one (or browsing its folders) is an admin's."""
    await connect(cclient, drive, "google_drive", headers=BOB)
    bob_tokens = set(drive.access)
    kb_id, _ = await drive_kb(cclient, drive, service=False)
    r = await cclient.post(f"/v1/knowledge/{kb_id}/sources", headers=BOB,
                           json={"connector": "google_drive", "config": {"folder_id": "top"}})  # fmt: skip
    assert r.status_code == 403 and "admin" in r.json()["detail"]
    source_id = (await cclient.get(f"/v1/knowledge/{kb_id}/sources", headers=ALICE)).json()[0]["id"]
    done = await sync(cclient, kb_id, source_id, headers=BOB)  # a builder may sync what an admin set up
    assert done["error"] and "connect" in done["error"].lower() and done["added"] == 0
    assert drive.tokens_seen == []  # Bob's own connection was never used
    await connect(cclient, drive, "google_drive", service=True)
    done = await sync(cclient, kb_id, source_id, headers=BOB)
    assert done["added"] == 3 and done["error"] is None
    assert not {t.removeprefix("Bearer ") for t in drive.tokens_seen} & bob_tokens


async def test_admins_browse_the_service_connection_s_folders(cclient, drive):  # noqa: F811
    await connect(cclient, drive, "google_drive", service=True)
    drive.add("f-root", "Shared", "root", mime=FOLDER)
    r = await cclient.get("/v1/connectors/google_drive/browse", headers=ALICE)
    assert r.status_code == 200 and r.json() == [{"id": "f-root", "name": "Shared"}], r.text
    r = await cclient.get("/v1/connectors/google_drive/browse", params={"path": "top"}, headers=ALICE)
    assert r.json() == [{"id": "f-sub", "name": "Policies"}]
    r = await cclient.get("/v1/connectors/google_drive/browse", params={"path": "x' or name contains '"},
                          headers=ALICE)  # fmt: skip
    assert r.status_code == 422  # a folder id, never a piece of Drive's query
    assert (await cclient.get("/v1/connectors/google_drive/browse", headers=BOB)).status_code == 403
    assert (await cclient.get("/v1/connectors/slack/browse", headers=ALICE)).status_code in (404, 409)


async def test_a_source_s_settings_are_checked(cclient, drive):  # noqa: F811
    r = await cclient.post(f"{P}/knowledge", json={"name": "checks"}, headers=ALICE)
    kb_id = r.json()["id"]
    bad = [
        {"connector": "google_drive", "config": {"folder_id": "a/../b"}},
        {"connector": "google_drive", "config": {"folder_id": "top", "extra": 1}},
        {"connector": "google_drive", "config": {"folder_id": "top"}, "every_hours": 0},
        {"connector": "slack", "config": {}},  # switched off, and no knowledge source anyway
        {"connector": "nothing_here", "config": {}},
    ]
    for body in bad:
        r = await cclient.post(f"/v1/knowledge/{kb_id}/sources", json=body, headers=ALICE)
        assert r.status_code in (404, 409, 422), (body, r.status_code, r.text)
    assert (await cclient.get(f"/v1/knowledge/{kb_id}/sources", headers=ALICE)).json() == []


async def test_caps_one_sync_fetches_a_hundred_files_and_a_huge_listing_removes_nothing(cclient, drive, monkeypatch):  # noqa: F811
    kb_id, source_id = await drive_kb(cclient, drive)
    monkeypatch.setattr(ksync, "MAX_SYNC_FILES", 2)
    done = await sync(cclient, kb_id, source_id)
    assert done["added"] == 2 and done["more"], done
    done = await sync(cclient, kb_id, source_id)
    assert done["added"] == 1 and not done["more"], done

    monkeypatch.setattr(ksync, "MAX_LISTED", 3)
    del drive.files["f-exp"]
    done = await sync(cclient, kb_id, source_id)
    assert "more than 3 files" in done["error"] and done["removed"] == 0
    assert len(await docs(cclient, kb_id)) == 3  # a listing cut short never reads as deletions


async def test_a_sync_that_stopped_half_way_is_taken_up_again(app, cclient, drive, monkeypatch):  # noqa: F811
    """The server stops during a sync: what it added stays, the claim blocks another sync until its lease runs out,
    and the next sync fetches only what is left."""
    kb_id, source_id = await drive_kb(cclient, drive)

    class Crash(BaseException):  # the process going away: nothing catches it
        pass

    real = connectors.fetch_item
    calls: list[str] = []

    async def crashing(connector_id, config, item, **kw):
        calls.append(item["id"])
        if len(calls) == 2:
            raise Crash
        return await real(connector_id, config, item, **kw)

    monkeypatch.setattr(connectors, "fetch_item", crashing)
    async with app.state.db.sessionmaker() as s:
        with pytest.raises(Crash):
            await ksync.KnowledgeSync(s, kn.KnowledgeService(s)).run(kb_id, source_id)
    assert len(await docs(cclient, kb_id)) == 1
    r = await cclient.post(f"/v1/knowledge/{kb_id}/sources/{source_id}/sync", headers=ALICE)
    assert r.status_code == 409  # its claim is still there
    listed = (await cclient.get(f"/v1/knowledge/{kb_id}/sources", headers=ALICE)).json()[0]
    assert listed["running"] is True

    monkeypatch.setattr(connectors, "fetch_item", real)
    later = datetime.now(UTC) + ksync.LEASE + timedelta(minutes=1)
    async with app.state.db.sessionmaker() as s:
        svc = ksync.KnowledgeSync(s, kn.KnowledgeService(s), max_bytes=20 * 2**20)
        drive.downloads.clear()
        done = await svc.run(kb_id, source_id, now=later)
    assert done["added"] == 2 and done["unchanged"] == 1, done
    assert len(drive.downloads) == 2 and calls[0] not in drive.downloads  # the first file was not fetched again
    assert len(await docs(cclient, kb_id)) == 3


async def test_scheduled_sources_sync_once_per_interval_across_replicas(app, cclient, drive):  # noqa: F811
    kb_id, source_id = await drive_kb(cclient, drive)
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"every_hours": 6}, headers=ALICE)
    assert r.status_code == 200 and r.json()["every_hours"] == 6
    one = ksync.SyncJob(app.state.db, kn.builtin_only, lambda _: {})
    two = ksync.SyncJob(app.state.db, kn.builtin_only, lambda _: {})
    now = datetime.now(UTC)
    assert await one.tick(now) == [source_id]
    assert await two.tick(now) == []  # claimed (and done) by the other replica
    assert await two.tick(now + timedelta(hours=1)) == []  # not due yet
    assert await two.tick(now + timedelta(hours=6, minutes=1)) == [source_id]
    assert len(await docs(cclient, kb_id)) == 3
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", json={"every_hours": None}, headers=ALICE)
    assert r.json()["every_hours"] is None
    assert await one.tick(now + timedelta(days=30)) == []  # by hand only now


async def test_following_another_folder_replaces_the_documents_at_the_next_sync(cclient, drive):  # noqa: F811
    kb_id, source_id = await drive_kb(cclient, drive)
    await sync(cclient, kb_id, source_id)
    r = await cclient.patch(f"/v1/knowledge/{kb_id}/sources/{source_id}", headers=ALICE,
                            json={"config": {"folder_id": "f-sub"}, "name": "Policies"})  # fmt: skip
    assert r.status_code == 200 and r.json()["name"] == "Policies"
    done = await sync(cclient, kb_id, source_id)
    assert (done["added"], done["removed"], done["unchanged"]) == (0, 2, 1), done
    assert set(await docs(cclient, kb_id)) == {"security.txt"}


async def test_the_drive_manifest_s_knowledge_section_lists_exports_and_downloads(cclient, drive):  # noqa: F811
    """The conformance case for a knowledge section: the requests it makes, as Drive's API takes them."""
    await connect(cclient, drive, "google_drive", service=True)
    with connectors.acting_as("org_default", None):
        items, nxt = await connectors.knowledge_list("google_drive", {"folder_id": "top"})
        assert nxt == "2" and [i["id"] for i in items] == ["f-big", "f-exp"]
        assert items[0]["size"] == 30 * 2**20 and items[1]["mime"] == "text/markdown"
        items, nxt = await connectors.knowledge_list("google_drive", {"folder_id": "top"}, nxt)
        doc = next(i for i in items if i["id"] == "f-hand")
        assert doc["data"]["export"] == "text/markdown" and doc["size"] is None
        content, ctype, _ = await connectors.fetch_item("google_drive", {"folder_id": "top"}, doc)
        assert content.startswith(b"# Leave") and ctype == "text/markdown"
        with pytest.raises(connectors.ConnectorError, match="more than"):
            await connectors.fetch_item("google_drive", {"folder_id": "top"}, items[0], max_bytes=3)
    listing = next(r for r in drive.requests if r.url.path == "/drive/v3/files")
    assert dict(listing.url.params) == {
        "q": "'top' in parents and trashed = false", "pageSize": "1000",
        "fields": "nextPageToken,files(id,name,mimeType,version,modifiedTime,size,webViewLink)",
        "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
    }  # fmt: skip
