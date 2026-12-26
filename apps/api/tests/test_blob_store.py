"""OPS-5a: the blob store. Attached files and export archives can keep their bytes in a folder or an S3-compatible
bucket instead of the database; rows keep the key, the bytes come back the same, deleted rows' blobs go, and the
bytes already in the database move across and back."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fake_s3 import ACCESS_KEY, SECRET_KEY, TEMP_ACCESS_KEY, TEMP_TOKEN, FakeS3
from sqlalchemy import select, update
from test_files import PNG, P, upload

from agentcanvas import doctor
from agentcanvas.api.ready import ReadyChecks
from agentcanvas.db.models import OrgExport, OrgExportPart, StoredFile
from agentcanvas.services.files import FileStore
from agentcanvas.settings import Settings
from agentcanvas.storage import blob, migrate, rows, sigv4


@pytest.fixture
def fs_settings(settings, tmp_path):
    return settings.model_copy(update={"blob_store": "fs", "blob_fs_dir": str(tmp_path / "blobs")})


@pytest.fixture
async def fs_app(fs_settings):
    from agentcanvas.api.main import create_app

    application = create_app(fs_settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def fs_client(fs_app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=fs_app), base_url="http://test") as c:
        yield c


def s3_store(fake: FakeS3, **kw) -> blob.S3BlobStore:
    creds = kw.pop("credentials", None) or blob.CredentialChain("eu-west-1", ACCESS_KEY, SECRET_KEY)
    return blob.S3BlobStore(
        "http://minio.local:9000", fake.bucket, "eu-west-1", kw.pop("prefix", "ac"), creds,
        transport=fake.transport(), **kw,
    )  # fmt: skip


# --------------------------------------------------------------------------------------------- signing ----
def test_signature_v4_matches_the_aws_documentation_example():
    """The GET Object example of the S3 API reference (header-based authentication, sig-v4-header-based-auth)."""
    creds = sigv4.Credentials("AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
    headers = sigv4.sign(
        "GET", "examplebucket.s3.amazonaws.com", "/test.txt", {}, b"", creds, "us-east-1",
        now=datetime(2013, 5, 24, tzinfo=UTC), extra_headers={"range": "bytes=0-9"},
    )  # fmt: skip
    assert headers["authorization"] == (
        "AWS4-HMAC-SHA256 Credential=AKIAIOSFODNN7EXAMPLE/20130524/us-east-1/s3/aws4_request, "
        "SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, "
        "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    )
    assert "wJalr" not in repr(creds)


def test_keys_are_the_servers_own_shape():
    for bad in ("", "/abs", "a/../b", "a//b", "a/./b", "a/", "a\\b", "a b", "x" * 600, "files/%2e%2e"):
        with pytest.raises(ValueError):
            blob.check_key(bad)
    assert blob.check_key("files/prj_1/fil_01ABC") == "files/prj_1/fil_01ABC"


# ---------------------------------------------------------------------------------------------- folder ----
async def test_a_folder_keeps_blobs_and_lists_them(tmp_path):
    store = blob.FsBlobStore(tmp_path / "b")
    await store.put("files/p/a", b"one")
    await store.put("files/p/b", b"two")
    await store.put("exports/e/000000", b"zip")
    assert await store.get("files/p/a") == b"one"
    assert [(b.key, b.size) for b in [x async for x in store.list("files/")]] == [("files/p/a", 3), ("files/p/b", 3)]
    await store.delete("files/p/a")
    await store.delete("files/p/a")  # twice: nothing happens
    with pytest.raises(blob.BlobMissing):
        await store.get("files/p/a")
    with pytest.raises(ValueError):
        await store.get("../outside")
    assert await store.check() == "ok"
    assert not [p for p in (tmp_path / "b").rglob("*") if p.name.startswith((".tmp-", ".probe"))]


# ---------------------------------------------------------------------------------------------- bucket ----
@pytest.mark.parametrize("virtual_hosted", [False, True])
async def test_a_bucket_keeps_blobs_with_signed_requests(virtual_hosted):
    fake = FakeS3(page_size=2)
    store = s3_store(fake, virtual_hosted=virtual_hosted)
    try:
        for i in range(5):
            await store.put(f"files/p/f{i}", f"bytes {i}".encode())
        assert set(fake.objects) == {f"ac/files/p/f{i}" for i in range(5)}  # under the prefix
        assert await store.get("files/p/f3") == b"bytes 3"
        listed = [b.key async for b in store.list("files/")]
        assert listed == [f"files/p/f{i}" for i in range(5)]  # three pages of two
        assert sum(1 for r in fake.requests if "list-type" in str(r.url)) == 3
        await store.delete("files/p/f3")
        with pytest.raises(blob.BlobMissing):
            await store.get("files/p/f3")
        assert await store.check() == "ok"
        host = fake.requests[0].url.host
        assert host == ("blobs.minio.local" if virtual_hosted else "minio.local")
    finally:
        await store.aclose()


async def test_a_wrong_secret_is_refused_and_the_error_names_no_secret():
    fake = FakeS3()
    store = s3_store(fake, credentials=blob.CredentialChain("eu-west-1", ACCESS_KEY, "not-the-secret"))
    with pytest.raises(blob.BlobError) as err:
        await store.put("files/p/x", b"data")
    assert "SignatureDoesNotMatch" in str(err.value) and "not-the-secret" not in str(err.value)
    assert fake.objects == {}
    fake.down = True
    with pytest.raises(blob.BlobError, match="503 SlowDown"):
        await s3_store(fake).check()
    await store.aclose()


async def test_credentials_come_from_the_environment_or_a_web_identity(tmp_path):
    chain = blob.CredentialChain("eu-west-1", environ={"AWS_ACCESS_KEY_ID": ACCESS_KEY, "AWS_SECRET_ACCESS_KEY": "s"})
    assert chain.source == "access key"
    assert blob.CredentialChain("eu-west-1", environ={}).source == "none"
    with pytest.raises(blob.BlobError, match="no credentials"):
        await blob.CredentialChain("eu-west-1", environ={})(httpx.AsyncClient())

    token = tmp_path / "token"
    token.write_text("k8s-token\n")
    env = {"AWS_ROLE_ARN": "arn:aws:iam::1:role/agentcanvas", "AWS_WEB_IDENTITY_TOKEN_FILE": str(token)}
    fake = FakeS3()
    chain = blob.CredentialChain("eu-west-1", environ=env)
    assert chain.source == "web identity"
    store = s3_store(fake, credentials=chain)
    try:
        await store.put("files/p/a", b"1")
        await store.put("files/p/b", b"2")
        assert len(fake.sts_calls) == 1  # kept, not fetched for every request
        assert fake.sts_calls[0]["RoleArn"] == env["AWS_ROLE_ARN"]
        signed = fake.requests[-1]
        assert TEMP_ACCESS_KEY in signed.headers["authorization"]
        assert signed.headers["x-amz-security-token"] == TEMP_TOKEN
        fake.sts_expires_in = timedelta(minutes=3)  # the next ones expire soon: fetched again each time
        chain._temporary = None
        await store.get("files/p/a")
        await store.get("files/p/a")
        assert len(fake.sts_calls) == 3
    finally:
        await store.aclose()
    token.write_text("someone-else")
    chain = blob.CredentialChain("eu-west-1", environ=env)
    with pytest.raises(blob.BlobError, match="STS refused"):
        await s3_store(fake, credentials=chain).get("files/p/a")


def test_the_settings_name_the_store():
    assert blob.from_settings(Settings()) is None
    assert isinstance(blob.from_settings(Settings(blob_store="fs", blob_fs_dir="/tmp/x")), blob.FsBlobStore)
    with pytest.raises(ValueError, match="AGENTCANVAS_BLOB_S3_BUCKET"):
        blob.from_settings(Settings(blob_store="s3", blob_s3_endpoint="https://s3.amazonaws.com"))
    with pytest.raises(ValueError, match="http"):
        blob.from_settings(Settings(blob_store="s3", blob_s3_endpoint="ftp://x", blob_s3_bucket="b"))
    store = blob.from_settings(
        Settings(blob_store="s3", blob_s3_endpoint="https://s3.eu-west-1.amazonaws.com", blob_s3_bucket="b",
                 blob_s3_region="eu-west-1", blob_s3_access_key_id="AK", blob_s3_secret_access_key="SK"),
    )  # fmt: skip
    assert isinstance(store, blob.S3BlobStore)
    assert store.describe() == "S3 bucket https://s3.eu-west-1.amazonaws.com/b (eu-west-1, access key)"


# --------------------------------------------------------------------------------------- files, exports ----
async def test_uploads_keep_their_bytes_in_the_store_and_come_back_the_same(fs_app, fs_client, fs_settings, tmp_path):
    r = await upload(fs_client, "me.png", PNG)
    assert r.status_code == 201, r.text
    ref = r.json()
    async with fs_app.state.db.sessionmaker() as s:
        row = (await s.execute(select(StoredFile.data, StoredFile.blob_key).where(StoredFile.id == ref["id"]))).one()
    assert row.data is None and row.blob_key == f"files/prj_default/{ref['id']}"
    assert (tmp_path / "blobs" / "files" / "prj_default" / ref["id"]).read_bytes() == PNG
    got = await fs_client.get(f"{P}/uploads/{ref['id']}")
    assert got.status_code == 200 and got.content == PNG
    assert await FileStore(fs_app.state.db).for_project("prj_default")(ref) == (PNG, "image/png", "me.png")

    # retention deletes the row, then its blob
    async with fs_app.state.db.sessionmaker() as s:
        old = datetime.now(UTC) - timedelta(days=91)
        await s.execute(update(StoredFile).where(StoredFile.id == ref["id"]).values(last_used_at=old))
        await s.commit()
    await fs_app.state.retention.tick(datetime.now(UTC))
    assert not (tmp_path / "blobs" / "files" / "prj_default" / ref["id"]).exists()
    assert (await fs_client.get(f"{P}/uploads/{ref['id']}")).status_code == 404


async def test_a_lost_blob_reads_as_a_file_no_longer_kept(fs_app, fs_client, tmp_path):
    ref = (await upload(fs_client, "me.png", PNG)).json()
    (tmp_path / "blobs" / "files" / "prj_default" / ref["id"]).unlink()
    assert (await fs_client.get(f"{P}/uploads/{ref['id']}")).status_code == 404
    with pytest.raises(ValueError, match="no longer kept"):
        await FileStore(fs_app.state.db).for_project("prj_default")(ref)


async def test_export_archives_keep_their_parts_in_the_store(fs_app, fs_client, tmp_path):
    from test_org_export import built

    ref = (await upload(fs_client, "in-export.png", PNG)).json()
    done = await built(fs_app, fs_client)
    async with fs_app.state.db.sessionmaker() as s:
        parts = (await s.execute(select(OrgExportPart.data, OrgExportPart.blob_key))).all()
    assert parts and all(p.data is None and p.blob_key.startswith(f"exports/{done['id']}/") for p in parts)
    link = (await fs_client.post(f"/v1/org/export/{done['id']}/link")).json()["path"]
    r = await fs_client.get(link)
    assert r.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    assert zf.read(f"files/{ref['id']}/in-export.png") == PNG
    assert not list((tmp_path / "blobs" / "exports").rglob("0*"))  # downloaded: its parts' blobs are gone


async def test_bytes_move_from_the_database_to_the_store_and_back(app, api_client, tmp_path):
    ref = (await upload(api_client, "kept.png", PNG)).json()  # the default store: in the database
    async with app.state.db.sessionmaker() as s:
        s.add(OrgExport(id="oex_x", org_id="org_default", status="ready"))
        await s.flush()
        s.add(OrgExportPart(export_id="oex_x", seq=0, data=b"part-0"))
        s.add(StoredFile(id="fil_bad", project_id="prj_default", name="b.txt", media_type="text/plain", size=1,
                         sha256="0" * 64, data=b"x"))  # fmt: skip
        await s.commit()
    store = blob.FsBlobStore(tmp_path / "moved")
    assert (await rows.where_bytes_are(app.state.db))["files_in_database"] == 2
    moved = await rows.to_store(app.state.db, store, batch=1)
    assert (moved.files, moved.parts) == (1, 1)
    assert moved.problems == ["file fil_bad: its bytes do not match its sha256; left in the database"]
    assert await store.get(f"files/prj_default/{ref['id']}") == PNG
    assert await store.get("exports/oex_x/000000") == b"part-0"
    state = await rows.where_bytes_are(app.state.db)
    assert (state["files_in_store"], state["files_in_database"], state["export_parts_in_store"]) == (1, 1, 1)
    blob.install(store)
    try:
        assert (await api_client.get(f"{P}/uploads/{ref['id']}")).content == PNG  # read from the store now
        again = await rows.to_store(app.state.db, store)  # repeating it moves nothing more
        assert (again.files, again.parts) == (0, 0)
        back = await rows.to_db(app.state.db, store)
        assert (back.files, back.parts, back.problems) == (1, 1, [])
    finally:
        blob.install(None)
    async with app.state.db.sessionmaker() as s:
        assert (await s.scalars(select(StoredFile.blob_key))).all() == [None, None]
    assert (await api_client.get(f"{P}/uploads/{ref['id']}")).content == PNG  # from the database again


async def test_the_sweep_deletes_blobs_no_row_names_after_a_grace_period(fs_app, fs_client, tmp_path):
    ref = (await upload(fs_client, "kept.png", PNG)).json()
    store = fs_app.state.blobs
    await store.put("files/prj_gone/fil_orphan", b"left behind")
    await store.put("files/prj_gone/fil_young", b"its row is being committed")
    await store.put("exports/exp_gone/000000", b"old export")
    await store.put("gallery/org_gone/gal_gone", b"a pack of a gallery entry removed (COMP-10)")
    import os

    old = (datetime.now(UTC) - timedelta(days=1)).timestamp()
    for key in ("files/prj_gone/fil_orphan", "exports/exp_gone/000000", f"files/prj_default/{ref['id']}",
                "gallery/org_gone/gal_gone"):  # fmt: skip
        os.utime(tmp_path / "blobs" / key, (old, old))
    swept = await rows.sweep_orphans(fs_app.state.db, store)
    assert swept == {"files": 1, "exports": 1, "gallery": 1, "runs": 0, "workspaces": 0}
    left = {b.key async for b in store.list("")}
    assert left == {f"files/prj_default/{ref['id']}", "files/prj_gone/fil_young"}
    # the retention job sweeps once a day
    swept = await fs_app.state.retention.sweep_blobs(datetime.now(UTC))
    assert swept == {"files": 0, "exports": 0, "gallery": 0, "runs": 0, "workspaces": 0}
    assert await fs_app.state.retention.sweep_blobs(datetime.now(UTC)) == {}


async def test_the_sweep_works_against_a_bucket(app):
    fake = FakeS3(page_size=3)
    store = s3_store(fake)
    async with app.state.db.sessionmaker() as s:
        s.add(StoredFile(id="fil_k", project_id="prj_default", name="k", media_type="text/plain", size=1, sha256="x",
                         blob_key="files/prj_default/fil_k"))  # fmt: skip
        await s.commit()
    for key in ("files/prj_default/fil_k", *(f"files/prj_x/fil_{i}" for i in range(4))):
        await store.put(key, b"x")
        fake.age("ac/" + key, timedelta(days=1))
    assert (await rows.sweep_orphans(app.state.db, store))["files"] == 4
    assert set(fake.objects) == {"ac/files/prj_default/fil_k"}
    await store.aclose()


# ------------------------------------------------------------------------------------------ readiness ----
async def test_readyz_reports_a_store_that_does_not_answer_without_going_unready(fs_app, fs_client, fs_settings):
    r = await fs_client.get("/readyz", params={"verbose": 1})
    assert r.json()["checks"]["blobs"] == "ok"
    fake = FakeS3()
    fake.down = True
    blob.install(s3_store(fake))
    fs_app.state.ready_checks = ReadyChecks(fs_settings)
    try:
        r = await fs_client.get("/readyz", params={"verbose": 1})
    finally:
        blob.install(fs_app.state.blobs)
    assert r.status_code == 200
    assert r.json()["degraded"] == ["blobs"] and r.json()["checks"]["blobs"] == "failed: BlobError"


async def test_the_doctor_writes_reads_and_deletes_a_probe(tmp_path):
    assert (await doctor.check_blobs(Settings())).status == "skip"
    ok = await doctor.check_blobs(Settings(blob_store="fs", blob_fs_dir=str(tmp_path / "d")))
    assert ok.status == "ok" and "takes, gives back and deletes" in ok.detail
    assert not [p for p in (tmp_path / "d").rglob("*") if p.is_file()]
    fake = FakeS3()
    s3 = Settings(blob_store="s3", blob_s3_endpoint="http://minio.local:9000", blob_s3_bucket="blobs",
                  blob_s3_access_key_id=ACCESS_KEY, blob_s3_secret_access_key=SECRET_KEY)  # fmt: skip
    assert (await doctor.check_blobs(s3, fake.transport())).status == "ok"
    assert fake.objects == {}
    wrong = s3.model_copy(update={"blob_s3_secret_access_key": "wrong"})
    bad = await doctor.check_blobs(wrong, fake.transport())
    assert bad.status == "error" and "SignatureDoesNotMatch" in bad.detail and "wrong" not in bad.detail
    missing = await doctor.check_blobs(Settings(blob_store="s3"))
    assert missing.status == "error" and "AGENTCANVAS_BLOB_S3_ENDPOINT" in missing.detail


def test_an_answer_with_a_document_type_is_not_parsed():
    """An S3 knowledge source's bucket is the organisation's, so its answers are untrusted: no DTD, so no XML bomb."""
    from agentcanvas.storage.blob import _error_code, _xml

    assert _error_code(b"<Error><Code>NoSuchKey</Code></Error>") == "NoSuchKey"
    bomb = b'<?xml version="1.0"?><!DOCTYPE e [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]><Error>&b;</Error>'
    assert _xml(bomb) is None and _error_code(bomb) == ""
    assert _xml(b'<!DOCTYPE x SYSTEM "file:///etc/passwd"><x/>') is None


async def test_the_move_command_says_where_the_bytes_are_and_moves_them_back(fs_app, fs_client, fs_settings):
    """python -m agentcanvas.storage.migrate: --status changes nothing, --to-db undoes the move."""
    fid = (await upload(fs_client, "a.png", PNG)).json()["id"]
    in_db = fs_settings.model_copy(update={"blob_store": "db"})
    with pytest.raises(SystemExit, match="AGENTCANVAS_BLOB_STORE is db"):
        await migrate.run(in_db, status=False, to_db=False, batch=50)
    before = await migrate.run(fs_settings, status=True, to_db=True, batch=50)
    assert await migrate.run(fs_settings, status=True, to_db=False, batch=50) == before  # it only counts
    back = await migrate.run(fs_settings, status=False, to_db=True, batch=1)
    assert (back["direction"], back["files"], back["bytes"], back["problems"]) == ("to database", 1, len(PNG), [])
    async with fs_app.state.db.sessionmaker() as s:
        assert await s.scalar(select(StoredFile.data).where(StoredFile.id == fid)) == PNG
    again = await migrate.run(fs_settings, status=False, to_db=False, batch=1)
    assert again["files"] == 1 and "database" not in again["direction"]
    assert (await fs_client.get(f"{P}/uploads/{fid}")).content == PNG
