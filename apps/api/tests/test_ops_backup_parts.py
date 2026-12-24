"""Backups larger than one bucket upload takes (`storage/s3_files.py`): sent in parts, checked, put together, and no
part of a failed one left; fetched in parts too. With small parts, against the bucket the other tests use."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fake_s3 import FakeS3, _error
from test_ops_backup import args, s3_settings, seed, server

from agentcanvas.ops import archive, backup, restore
from agentcanvas.storage import blob, s3_files

PART = 1000


@pytest.fixture
def fake() -> FakeS3:
    f = FakeS3()
    f.min_part, f.max_put = PART, 2 * PART  # as S3's 5 MiB and 5 GiB
    return f


@pytest.fixture
def store(settings, fake) -> blob.S3BlobStore:
    return archive.target_from(s3_settings(settings, fake), "s3", fake.transport()).bucket


def file_of(tmp_path, size: int):
    path = tmp_path / "db.dump"
    path.write_bytes(os.urandom(size))
    return path


@pytest.mark.parametrize("size", [0, 1, PART, PART + 1, 3 * PART, 7 * PART + 3])
async def test_a_file_of_any_size_goes_there_and_back(store, fake, tmp_path, size):
    path, back = file_of(tmp_path, size), tmp_path / "back"
    await s3_files.upload(store, "a.dump", path, PART)
    assert fake.objects["dr/a.dump"][0] == path.read_bytes() and fake.uploads == {}
    assert max(len(r.content) for r in fake.requests) <= PART  # one part in memory at a time
    await s3_files.download(store, "a.dump", back, PART)
    assert back.read_bytes() == path.read_bytes()


async def test_a_part_that_fails_is_sent_again(store, fake, tmp_path):
    path, asked = file_of(tmp_path, 3 * PART), []

    def trouble(r: httpx.Request) -> httpx.Response | None:
        asked.append((r.method, r.url.params.get("partNumber")))
        if asked.count(("PUT", "2")) == 1 and asked[-1] == ("PUT", "2"):
            raise httpx.ConnectError("reset", request=r)
        if asked.count(("GET", None)) == 1 and r.method == "GET":
            return _error(503, "SlowDown")
        return None

    fake.trouble = trouble
    await s3_files.upload(store, "a.dump", path, PART, wait_s=0)
    await s3_files.download(store, "a.dump", tmp_path / "back", PART, wait_s=0)
    assert (tmp_path / "back").read_bytes() == path.read_bytes() == fake.objects["dr/a.dump"][0]
    assert asked.count(("PUT", "2")) == 2 and asked.count(("PUT", "1")) == 1


@pytest.mark.parametrize("status", [403, 503])
async def test_an_upload_that_fails_leaves_no_part_behind(store, fake, tmp_path, status):
    fake.trouble = lambda r: _error(status, "No") if r.url.params.get("partNumber") == "3" else None
    with pytest.raises(blob.BlobError, match=f"HTTP {status}"):
        await s3_files.upload(store, "a.dump", file_of(tmp_path, 4 * PART), PART, wait_s=0)
    assert fake.uploads == {} and fake.objects == {}
    sent = [r for r in fake.requests if r.url.params.get("partNumber") == "3"]
    assert len(sent) == (1 if status == 403 else s3_files.ATTEMPTS)  # refused: asking again changes nothing


async def test_an_error_inside_a_200_answer_is_an_error(store, fake, tmp_path):
    """S3 answers 200 while it puts the parts together, and says in the body when it could not."""
    fake.trouble = lambda r: _error(200, "InternalError") if r.method == "POST" and "uploadId" in r.url.params else None
    with pytest.raises(blob.BlobError, match="InternalError"):
        await s3_files.upload(store, "a.dump", file_of(tmp_path, 3 * PART), PART, wait_s=0)
    assert fake.uploads == {} and fake.objects == {}


async def test_a_finished_upload_whose_answer_was_lost_is_not_a_failure(store, fake, tmp_path):
    path, first = file_of(tmp_path, 3 * PART), [True]

    def trouble(r: httpx.Request) -> httpx.Response | None:
        if r.method == "POST" and "uploadId" in r.url.params and first:
            first.clear()
            fake._multipart(r, "dr/a.dump")
            raise httpx.ReadTimeout("no answer", request=r)
        return None

    fake.trouble = trouble
    await s3_files.upload(store, "a.dump", path, PART, wait_s=0)
    assert fake.objects["dr/a.dump"][0] == path.read_bytes()


async def test_the_parts_of_a_killed_backup_are_removed_and_no_others(settings, store, fake, tmp_path):
    for key in ("dr/old.dump", "dr/going.dump", "somebody-elses/old"):
        fake.uploads[key] = (key, datetime.now(UTC) - timedelta(days=0 if "going" in key else 2), {1: b"x"})
    assert await s3_files.abort_stale(store) == 1
    assert set(fake.uploads) == {"dr/going.dump", "somebody-elses/old"}

    def refuse(request: httpx.Request) -> httpx.Response:  # credentials that may not list them
        return _error(403, "AccessDenied")

    other = archive.target_from(s3_settings(settings, fake), "s3", httpx.MockTransport(refuse))
    assert await other.abort_stale() == 0


async def test_a_backup_larger_than_one_upload_takes_goes_to_the_bucket_and_comes_back(settings, fake, monkeypatch):
    """The dump of a real server, in parts: before, a dump over 5 GiB failed the backup and with it the upgrade."""
    part = 64 * 1024
    fake.min_part, fake.max_put = part, part
    monkeypatch.setattr(archive.Target.__init__, "__defaults__", (part,))
    cfg = s3_settings(settings, fake)
    async with server(settings) as (_, c):
        await seed(c, "A = 1\n")
    out = await backup.run(cfg, transport=fake.transport())
    dump = fake.objects[f"dr/{out['backup']}.dump"][0]
    assert len(dump) > 2 * part and fake.uploads == {}
    checked = await restore.command(cfg, args("check"), fake.transport())
    assert checked["ok"] is True and f"{out['backup']}.dump" in checked["checked"]


def test_a_dump_made_already_is_not_copied(tmp_path):
    dump = file_of(tmp_path, 10)
    backup._link_or_copy(dump, tmp_path / "named.dump")
    assert os.path.samefile(dump, tmp_path / "named.dump")
