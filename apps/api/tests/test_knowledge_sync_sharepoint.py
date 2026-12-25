"""COMP-7: a knowledge base kept in step with a SharePoint (or OneDrive) document library, or one folder in it.

A whole library is listed with Microsoft Graph's delta query, a page at a time (the page token, never the address
Graph gives, is sent back); a folder with its children, the folders inside it in turn. A file's content is Graph's
`/content`, which answers with a redirect to a pre-signed address on SharePoint: it is followed once, without the
token. Graph and SharePoint are a fake here (Microsoft's sign-in is the fake provider's)."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from connector_kit import ALICE, cclient, connect, enable, settings  # noqa: F401 - fixtures
from fake_provider import FakeProvider
from test_knowledge_sync import counts, docs, found, sync

from agentcanvas.connectors import executor
from agentcanvas.connectors.hooks import sharepoint
from agentcanvas.connectors.manifest import builtin
from agentcanvas.services import oauth

P = "/v1/projects/prj_default"
TENANT = {"tenant": "contoso.onmicrosoft.com"}
SITE = "contoso.sharepoint.com,2c712604-1370-44e7-a1f5-426573fda80a,2d2244c3-251a-49ea-93a8-39e1c3a060fe"
LIB = "b!lib-HR_1"
G = "/v1.0"


class FakeGraph(FakeProvider):
    """Microsoft's sign-in (the fake provider's), and one site with one document library on Graph; downloads come
    from the site's SharePoint host with a pre-signed address that needs no token."""

    def __init__(self) -> None:
        super().__init__(builtin()["sharepoint"], TENANT)
        self.items: dict[str, dict] = {"01ROOT": {"id": "01ROOT", "name": "root", "root": {}, "folder": {}}}
        self.page_size = 2
        self.downloads: list[str] = []
        self.listed: list[str] = []  # the Graph paths asked for
        self.bare: list[httpx.Request] = []  # requests to SharePoint's download host

    def add(self, iid: str, name: str, parent: str = "01ROOT", text: str | None = None, mime: str = "text/plain"):
        item: dict = {"id": iid, "name": name, "eTag": f'"{{{iid}}},1"', "parent": parent,
                      "webUrl": f"https://contoso.sharepoint.com/sites/hr/Shared Documents/{name}",
                      "parentReference": {"driveId": LIB, "id": parent}}  # fmt: skip
        if text is None:
            item["folder"] = {"childCount": 0}
        else:
            item |= {"file": {"mimeType": mime}, "content": text.encode(), "size": len(text.encode())}
        self.items[iid] = item

    def edit(self, iid: str, text: str) -> None:
        item = self.items[iid]
        n = int(item["eTag"].rsplit(",", 1)[1].rstrip('"')) + 1
        item |= {"eTag": f'"{{{iid}}},{n}"', "content": text.encode(), "size": len(text.encode())}

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "contoso.sharepoint.com":
            self.bare.append(request)
            iid = parse_qs(request.url.query.decode())["UniqueId"][0]
            assert parse_qs(request.url.query.decode())["tempauth"] == ["signed"]
            self.downloads.append(iid)
            return httpx.Response(200, content=self.items[iid]["content"],
                                  headers={"content-type": "application/octet-stream"})  # fmt: skip
        if request.url.host != "graph.microsoft.com":
            return super().handle(request)
        self.requests.append(request)
        if not self._authorised(request):
            return httpx.Response(401, json={"error": {"code": "InvalidAuthenticationToken", "message": "expired"}})
        path, q = request.url.path, dict(request.url.params)
        self.listed.append(path)
        if path == f"{G}/sites":
            return httpx.Response(200, json={"value": [{"id": SITE, "displayName": "Human Resources", "name": "hr"}]})
        if path == f"{G}/sites/{SITE}/drives":
            drives = [{"id": LIB, "name": "Documents", "driveType": "documentLibrary"}]
            return httpx.Response(200, json={"value": drives})
        if path == f"{G}/drives/{LIB}/root/delta":
            return self._page(list(self.items.values()), int(q.get("token") or 0), "token", "root/delta")
        m = re.fullmatch(rf"{G}/drives/{re.escape(LIB)}/items/([A-Za-z0-9_]+)/(children|content)", path)
        assert m, path
        iid = "01ROOT" if m.group(1) == "root" else m.group(1)
        if m.group(2) == "content":
            assert self.items[iid].get("file"), iid
            where = f"https://contoso.sharepoint.com/sites/hr/_layouts/15/download.aspx?UniqueId={iid}&tempauth=signed"
            return httpx.Response(302, headers={"location": where})
        children = [i for i in self.items.values() if i.get("parent") == iid]
        return self._page(children, int(q.get("$skiptoken") or 0), "$skiptoken", f"items/{iid}/children")

    def _page(self, found: list[dict], start: int, param: str, where: str) -> httpx.Response:
        page = found[start : start + self.page_size]
        hidden = ("content", "parent")
        body: dict = {"value": [{k: v for k, v in i.items() if k not in hidden} for i in page]}
        link = f"https://graph.microsoft.com/v1.0/drives/{LIB}/{where}?{param}={start + self.page_size}"
        if start + self.page_size < len(found):
            body["@odata.nextLink"] = link
        elif param == "token":
            body["@odata.deltaLink"] = link
        return httpx.Response(200, json=body)


@pytest.fixture
async def graph(app, cclient, monkeypatch):  # noqa: F811
    fake = FakeGraph()
    monkeypatch.setattr(oauth, "client_factory", fake.client)
    monkeypatch.setattr(executor, "client_factory", fake.client)
    await enable(cclient, "sharepoint", TENANT)
    await connect(cclient, fake, "sharepoint", service=True)
    fake.add("01POL", "Policies")
    fake.add("01SEC", "security.txt", "01POL", "Laptops lock after five idle minutes.")
    fake.add("01SUB", "Old", "01POL")
    fake.add("01OLD", "travel.md", "01SUB", "# Travel\n\nTrains under four hours are booked in second class.")
    fake.add("01EXP", "expenses.md", text="# Expenses\n\nTaxis are reimbursed with a receipt.", mime="text/markdown")
    fake.add("01VID", "welcome.mp4", text="binary", mime="video/mp4")
    return fake


async def library_kb(c: httpx.AsyncClient, config: dict) -> tuple[str, str]:
    r = await c.post(f"{P}/knowledge", json={"name": "hr"}, headers=ALICE)
    assert r.status_code == 201, r.text
    kb_id = r.json()["id"]
    r = await c.post(f"/v1/knowledge/{kb_id}/sources", headers=ALICE,
                     json={"connector": "sharepoint", "name": "HR", "config": config})  # fmt: skip
    assert r.status_code == 201, r.text
    return kb_id, r.json()["id"]


async def test_a_whole_library_is_listed_with_delta_and_kept_in_step(cclient, graph):  # noqa: F811
    kb_id, source_id = await library_kb(cclient, {"drive_id": LIB})
    done = await sync(cclient, kb_id, source_id)
    # every file at any depth; the video is skipped; folders are neither documents nor listed in turn
    assert counts(done) == (3, 0, 0, 0, 1) and done["error"] is None and not done["more"], done
    assert set(await docs(cclient, kb_id)) == {"security.txt", "travel.md", "expenses.md"}
    assert all(p == f"{G}/drives/{LIB}/root/delta" for p in graph.listed if "/content" not in p)
    assert graph.listed.count(f"{G}/drives/{LIB}/root/delta") == 4  # 7 items, 2 a page; the token sent back
    tokens = [r.url.params.get("token") for r in graph.requests if r.url.path.endswith("/root/delta")]
    assert tokens == [None, "2", "4", "6"]
    # each file came from its pre-signed address, which got no token
    assert sorted(graph.downloads) == ["01EXP", "01OLD", "01SEC"]
    assert graph.bare and all("authorization" not in r.headers for r in graph.bare)
    have = await docs(cclient, kb_id)
    assert have["expenses.md"]["url"] == "https://contoso.sharepoint.com/sites/hr/Shared Documents/expenses.md"
    assert await found(cclient, kb_id, "laptops idle") == ["security"]

    graph.downloads.clear()
    assert counts(await sync(cclient, kb_id, source_id)) == (0, 0, 0, 3, 1) and graph.downloads == []

    graph.edit("01EXP", "# Expenses\n\nTaxis and trains are reimbursed with a receipt.")
    del graph.items["01OLD"]
    done = await sync(cclient, kb_id, source_id)
    assert counts(done) == (0, 1, 1, 1, 1), done
    assert graph.downloads == ["01EXP"] and set(await docs(cclient, kb_id)) == {"security.txt", "expenses.md"}


async def test_a_folder_is_listed_with_its_children_and_the_folders_inside_it(cclient, graph):  # noqa: F811
    graph.add("01X", "a.txt", "01POL", "Alpha.")
    graph.add("01Y", "b.txt", "01POL", "Bravo.")  # Policies now holds four items: two pages
    kb_id, source_id = await library_kb(cclient, {"drive_id": LIB, "folder_id": "01POL"})
    done = await sync(cclient, kb_id, source_id)
    assert counts(done) == (4, 0, 0, 0, 0), done
    assert set(await docs(cclient, kb_id)) == {"security.txt", "travel.md", "a.txt", "b.txt"}  # not expenses.md
    assert f"{G}/drives/{LIB}/root/delta" not in graph.listed
    skips = [r.url.params.get("$skiptoken") for r in graph.requests if r.url.path.endswith("/01POL/children")]
    assert skips == [None, "2"]
    assert f"{G}/drives/{LIB}/items/01SUB/children" in graph.listed


async def test_admins_browse_sites_then_libraries_then_folders(cclient, graph):  # noqa: F811
    async def browse(path: str | None = None) -> list[dict]:
        r = await cclient.get("/v1/connectors/sharepoint/browse", params={"path": path} if path else {}, headers=ALICE)
        assert r.status_code == 200, r.text
        return r.json()

    assert await browse() == [{"id": SITE, "name": "Human Resources"}]
    assert await browse(SITE) == [{"id": LIB, "name": "Documents"}]
    assert await browse(LIB) == [{"id": f"{LIB}~01POL", "name": "Policies"}]  # files are not offered
    assert await browse(f"{LIB}~01POL") == [{"id": f"{LIB}~01SUB", "name": "Old"}]
    assert graph.listed[-1] == f"{G}/drives/{LIB}/items/01POL/children"
    r = await cclient.get("/v1/connectors/sharepoint/browse", params={"path": "../me"}, headers=ALICE)
    assert r.status_code == 422


def test_the_page_token_is_read_from_every_form_of_next_link():
    assert sharepoint.next_token("https://graph.microsoft.com/v1.0/drives/b!x/root/delta?token=abc%3D") == "abc="
    assert sharepoint.next_token("https://graph.microsoft.com/v1.0/drives/b!x/items/1/children?$skiptoken=s1") == "s1"
    assert sharepoint.next_token("https://graph.microsoft.com/v1.0/me/drive/root/delta(token='t-9')") == "t-9"
    assert sharepoint.next_token(None) is None and sharepoint.next_token("https://x/y") is None


def test_delta_pages_drop_folders_and_children_pages_mark_them():
    folder, file = {"id": "1", "folder": {}}, {"id": "2", "file": {}}
    delta = sharepoint.shape("knowledge", "changes", {"value": [dict(folder), dict(file)], "@odata.deltaLink": "x"})
    assert delta["value"] == [file] and delta["next"] is None
    nxt = "https://g/items/1/children?$skiptoken=n"
    kids = sharepoint.shape("knowledge", "changes", {"value": [dict(folder), dict(file)], "@odata.nextLink": nxt})
    assert kids["value"] == [{**folder, "kind": "folder"}, file] and kids["next"] == "n"
    k = builtin()["sharepoint"].knowledge
    assert k is not None and k.fetch.follow_redirect and urlsplit(k.fetch.request.path or "").path.endswith("/content")
