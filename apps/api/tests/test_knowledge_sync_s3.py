"""COMP-6: a knowledge base kept in step with an S3 bucket prefix (tests/test_knowledge_sync.py has Google Drive). The
bucket is a mock transport that refuses any request not signed (Signature Version 4) with the keys in the project's
secrets; the server's own AWS keys are never used."""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import parse_qsl
from xml.sax.saxutils import escape

import httpx
import pytest

from agentcanvas.db.models import KnowledgeSource
from agentcanvas.services import knowledge_sync as ksync
from agentcanvas.storage import sigv4

P = "/v1/projects/prj_default"

KEY_ID, SECRET = "AKIDKNOWLEDGE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYKNOWLEDGE"


class Bucket:
    """An S3 bucket (virtual-hosted addresses, as AWS serves them) that refuses any request not signed with the
    project's keys."""

    def __init__(self, host: str = "handbook-docs.s3.eu-west-1.amazonaws.com") -> None:
        self.host = host
        self.objects: dict[str, tuple[bytes, str]] = {}  # key -> (bytes, last modified)
        self.gets: list[str] = []
        self.page = 2

    def put(self, key: str, text: str, when: str = "2026-12-01T09:00:00.000Z") -> None:
        self.objects[key] = (text.encode(), when)

    def verify(self, request: httpx.Request) -> None:
        assert request.url.host == self.host, request.url
        amz_date = request.headers["x-amz-date"]
        when = datetime.strptime(amz_date, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        path = request.url.raw_path.decode().split("?")[0]
        query = dict(parse_qsl(request.url.query.decode(), keep_blank_values=True))
        want = sigv4.sign(request.method, self.host, path, query, b"", sigv4.Credentials(KEY_ID, SECRET),
                          "eu-west-1", now=when)  # fmt: skip
        assert request.headers["authorization"] == want["authorization"]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.verify(request)
        q = dict(request.url.params)
        if request.url.path == "/" and q.get("list-type") == "2":
            keys = sorted(k for k in self.objects if k.startswith(q.get("prefix", "")))
            start = int(q.get("continuation-token") or 0)
            page = keys[start : start + self.page]
            items = "".join(
                f"<Contents><Key>{escape(k)}</Key><LastModified>{self.objects[k][1]}</LastModified>"
                f"<Size>{len(self.objects[k][0])}</Size></Contents>"
                for k in page
            )
            more = start + self.page < len(keys)
            tail = f"<NextContinuationToken>{start + self.page}</NextContinuationToken>" if more else ""
            truncated = "true" if more else "false"
            xml = (
                '<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                f"<IsTruncated>{truncated}</IsTruncated>{items}{tail}</ListBucketResult>"
            )
            return httpx.Response(200, text=xml, headers={"content-type": "application/xml"})
        key = request.url.path.lstrip("/")
        if key not in self.objects:
            return httpx.Response(404, text="<Error><Code>NoSuchKey</Code></Error>")
        self.gets.append(key)
        return httpx.Response(200, content=self.objects[key][0])


S3_CONFIG = {"bucket": "handbook-docs", "region": "eu-west-1", "prefix": "policies/",
             "access_key_id": {"$secret": "S3_KEY_ID"}, "secret_access_key": {"$secret": "S3_SECRET"}}  # fmt: skip


async def s3_kb(app, api_client, bucket: Bucket) -> tuple[str, str]:
    app.state.knowledge_sync_transport = httpx.MockTransport(bucket)
    for name, value in (("S3_KEY_ID", KEY_ID), ("S3_SECRET", SECRET)):
        assert (await api_client.put(f"{P}/secrets/{name}", json={"value": value})).status_code == 204
    kb_id = (await api_client.post(f"{P}/knowledge", json={"name": "bucket"})).json()["id"]
    r = await api_client.post(f"/v1/knowledge/{kb_id}/sources", json={"connector": "s3", "config": S3_CONFIG})
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "handbook-docs/policies"
    return kb_id, r.json()["id"]


async def test_an_s3_prefix_syncs_with_the_project_s_keys_signed_by_sigv4(app, api_client, monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIDSERVER")  # the server's own keys are never used for a source
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "server-secret")
    bucket = Bucket()
    bucket.put("policies/travel guide.md", "# Travel\n\nBook trains for trips under four hours.")
    bucket.put("policies/onboarding/laptops.txt", "New laptops arrive on the first day.")
    bucket.put("policies/photo.bin", "binary")
    bucket.put("policies/folder/", "")
    bucket.put("other/secret.txt", "Not under the prefix.")
    kb_id, source_id = await s3_kb(app, api_client, bucket)
    r = await api_client.post(f"/v1/knowledge/{kb_id}/sources/{source_id}/sync")
    done = r.json()
    assert r.status_code == 200 and (done["added"], done["skipped"], done["error"]) == (2, 1, None), done
    names = {d["name"]: d for d in (await api_client.get(f"/v1/knowledge/{kb_id}/documents")).json()}
    assert set(names) == {"travel guide.md", "laptops.txt"}
    assert names["travel guide.md"]["url"] == "s3://handbook-docs/policies/travel guide.md"
    assert "other/secret.txt" not in bucket.gets

    bucket.put("policies/travel guide.md", "# Travel\n\nBook trains for trips under five hours.", "2026-12-20T09:00Z")
    del bucket.objects["policies/onboarding/laptops.txt"]
    bucket.gets.clear()
    done = (await api_client.post(f"/v1/knowledge/{kb_id}/sources/{source_id}/sync")).json()
    assert (done["updated"], done["removed"], done["added"]) == (1, 1, 0), done
    assert bucket.gets == ["policies/travel guide.md"]
    hits = (await api_client.post(f"/v1/knowledge/{kb_id}/search", json={"query": "trains", "mode": "keyword"})).json()
    assert "five hours" in hits["results"][0]["text"]


async def test_an_s3_source_needs_its_secrets_and_refuses_odd_settings(app, api_client):
    kb_id = (await api_client.post(f"{P}/knowledge", json={"name": "bucket"})).json()["id"]
    r = await api_client.post(f"/v1/knowledge/{kb_id}/sources", json={"connector": "s3", "config": S3_CONFIG})
    assert r.status_code == 422 and "S3_KEY_ID" in r.json()["detail"]
    for change in ({"bucket": "Bad_Bucket"}, {"endpoint": "ftp://files.example"}, {"secret_access_key": "plain"},
                   {"endpoint": "https://user:pw@s3.example"}, {"unknown": 1}):  # fmt: skip
        r = await api_client.post(f"/v1/knowledge/{kb_id}/sources",
                                  json={"connector": "s3", "config": {**S3_CONFIG, **change}})  # fmt: skip
        assert r.status_code == 422, (change, r.text)


async def test_a_bucket_that_refuses_the_keys_is_the_sync_s_error(app, api_client):
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="<Error><Code>InvalidAccessKeyId</Code></Error>")

    kb_id, source_id = await s3_kb(app, api_client, Bucket())
    app.state.knowledge_sync_transport = httpx.MockTransport(refuse)
    done = (await api_client.post(f"/v1/knowledge/{kb_id}/sources/{source_id}/sync")).json()
    assert "InvalidAccessKeyId" in done["error"] and SECRET not in done["error"]
    async with app.state.db.sessionmaker() as s:
        src = await s.get(KnowledgeSource, source_id)
        assert src.last["error"] == done["error"] and src.synced_at is not None
        assert SECRET not in str(src.config)  # the source names the secrets, never holds them


def test_object_keys_that_climb_out_are_refused():
    import asyncio

    b = ksync._Bucket("https://s3.example.com", "b", credentials=lambda _c: None)  # type: ignore[arg-type]
    for key in ("../other/x.txt", "a/./b.txt", "bad\x00key.txt"):
        with pytest.raises(ksync.InvalidInput):
            asyncio.run(b.object(key))


async def test_a_source_at_a_refused_address_is_the_sync_s_error(app, api_client):
    """The real transport: an address no source may use (here this machine's metadata address)."""
    kb_id, source_id = await s3_kb(app, api_client, Bucket())
    app.state.knowledge_sync_transport = None
    async with app.state.db.sessionmaker() as s:
        src = await s.get(KnowledgeSource, source_id)
        src.config = {**src.config, "endpoint": "http://169.254.169.254", "path_style": True}
        await s.commit()
    r = await api_client.post(f"/v1/knowledge/{kb_id}/sources/{source_id}/sync")
    assert r.status_code == 200, r.text
    assert "metadata address" in r.json()["error"]
