"""Signed checkpoints of the audit hash chain in an Object Lock bucket (SEC-6b): written hourly per organisation whose
chain moved, locked, and compared by verifying, which then finds what the chain alone cannot: a chain rewritten from
an entry on, and entries cut off its end."""

import base64
import json
from datetime import UTC, datetime, timedelta

import pytest
from fake_s3 import ACCESS_KEY, SECRET_KEY, FakeS3
from owner import owner_session
from sqlalchemy import delete, select, update

from agentcanvas import audit as audit_cli
from agentcanvas.db.models import AuditCheckpoint, AuditLog
from agentcanvas.services import audit_chain, audit_checkpoint
from agentcanvas.services.audit_checkpoint import CheckpointJob, Keys, Store
from agentcanvas.settings import Settings
from agentcanvas.storage.blob import BlobError, CredentialChain, S3BlobStore

HMAC_KEY = "checkpoint-hmac-key-0123456789abcdef"
SEED = bytes(range(32))


def ed25519_pair() -> tuple[str, str]:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = Ed25519PrivateKey.from_private_bytes(SEED)
    public = audit_checkpoint._raw_public(private.public_key())
    return base64.b64encode(SEED).decode(), base64.b64encode(public).decode()


@pytest.fixture
def bucket() -> FakeS3:
    fake = FakeS3("checkpoints")
    fake.object_lock = True
    return fake


@pytest.fixture
def settings(settings):
    private, _ = ed25519_pair()
    return settings.model_copy(
        update={
            "audit_checkpoint_s3_bucket": "checkpoints", "audit_checkpoint_hmac_key": HMAC_KEY,
            "audit_checkpoint_ed25519_key": private, "blob_s3_endpoint": "https://s3.example.com",
            "blob_s3_region": "eu-west-1", "blob_s3_access_key_id": ACCESS_KEY,
            "blob_s3_secret_access_key": SECRET_KEY,
        }
    )  # fmt: skip


@pytest.fixture
def job(app, bucket) -> CheckpointJob:
    """The app's own job (made from the settings at start-up), its bucket the fake one."""
    found: CheckpointJob = app.state.audit_checkpoints
    creds = CredentialChain("eu-west-1", ACCESS_KEY, SECRET_KEY, environ={})
    found.store.s3 = S3BlobStore("https://s3.example.com", "checkpoints", "eu-west-1", "audit-checkpoints", creds,
                                 transport=bucket.transport())  # fmt: skip
    return found


async def changes(api, n: int, prefix: str = "W") -> None:
    for i in range(n):
        assert (await api.post("/v1/projects/prj_default/workflows", json={"name": f"{prefix}{i}"})).status_code == 201


async def entries(app, org_id: str = "org_default") -> list[AuditLog]:
    async with app.state.db.sessionmaker() as s:
        return list((await s.scalars(select(AuditLog).where(AuditLog.org_id == org_id).order_by(AuditLog.id))).all())


async def check(app, job: CheckpointJob, keys: Keys | None = None) -> audit_chain.Report:
    [report] = await audit_cli.verify(app.state.db, "org_default", job.store, keys or job.keys)
    return report


def kinds(report: audit_chain.Report) -> list[tuple[int, str]]:
    return [(p["id"], p["kind"]) for p in report.problems]


async def test_a_checkpoint_is_written_signed_and_locked_when_the_chain_moved_and_is_due(app, api_client, job, bucket):
    await changes(api_client, 3)
    now = datetime.now(UTC)
    assert await job.tick(now) == 1
    last = (await entries(app))[-1]
    key = f"audit-checkpoints/org_default/{last.id:016d}.json"
    assert list(bucket.objects) == [key]
    mode, until = bucket.locks[key]  # nobody can change or delete it for 400 days, the bucket's owner neither
    assert mode == "COMPLIANCE" and timedelta(days=399) < until - now <= timedelta(days=400)
    doc = json.loads(bucket.objects[key][0])
    body = doc["checkpoint"]
    assert body["kind"] == "agentcanvas.audit.checkpoint" and body["org_id"] == "org_default"
    assert (body["through_id"], body["head_hash"], body["entries"]) == (last.id, last.row_hash, 3)
    assert body["anchor"] is None and audit_checkpoint.parse(key, bucket.objects[key][0], job.keys).problem is None
    assert set(doc["signatures"]) == {"hmac_sha256", "hmac_key", "ed25519", "ed25519_key"}
    async with app.state.db.sessionmaker() as s:
        row = await s.get(AuditCheckpoint, "org_default")
    assert row is not None and (row.through_id, row.object_key) == (last.id, key.removeprefix("audit-checkpoints/"))

    await changes(api_client, 1, prefix="later")
    assert await job.tick(now + timedelta(minutes=10)) == 0  # moved, but its last checkpoint is not an hour old
    assert await job.tick(now + timedelta(hours=1, minutes=1)) == 1
    assert len(bucket.objects) == 2
    assert await job.tick(now + timedelta(hours=3)) == 0  # due, but nothing happened since
    await changes(api_client, 1, prefix="forced")
    assert await job.tick(now + timedelta(hours=3), force=True) == 1  # `python -m agentcanvas.audit checkpoint --all`


async def test_verifying_with_checkpoints_passes_on_an_untouched_log(app, api_client, job):
    await changes(api_client, 2)
    now = datetime.now(UTC)
    await job.tick(now)
    await changes(api_client, 2, prefix="more")
    await job.tick(now + timedelta(hours=2))
    report = await check(app, job)
    assert report.ok and report.checkpoints == 2, report.problems
    assert report.last_checkpoint and report.last_checkpoint["through_id"] == (await entries(app))[-1].id


async def test_a_chain_rewritten_from_an_entry_on_passes_alone_but_not_against_its_checkpoint(app, api_client, job):
    await changes(api_client, 3)
    await job.tick(datetime.now(UTC))
    # someone with the database's owner role edits an entry and recomputes every hash after it
    rows = await entries(app)
    async with owner_session(app.state.settings) as s:
        prev = rows[0].row_hash
        for r in rows[1:]:
            target = "name=innocent" if r.id == rows[1].id else r.target
            fake = AuditLog(org_id=r.org_id, actor_id=r.actor_id, action=r.action, target=target, detail=r.detail,
                            ip=r.ip, created_at=r.created_at, prev_hash=prev)  # fmt: skip
            prev = audit_chain.row_hash(fake)
            values = {"target": target, "prev_hash": fake.prev_hash, "row_hash": prev}
            await s.execute(update(AuditLog).where(AuditLog.id == r.id).values(**values))
        await s.commit()
    async with app.state.db.sessionmaker() as s:
        assert (await audit_chain.verify(s, "org_default")).ok  # the chain alone cannot tell
    report = await check(app, job)
    assert not report.ok and kinds(report) == [(rows[-1].id, "checkpoint_changed")]


async def test_entries_cut_off_the_end_are_found(app, api_client, job):
    await changes(api_client, 4)
    await job.tick(datetime.now(UTC))
    rows = await entries(app)
    async with owner_session(app.state.settings) as s:  # the newest two go: the rest still links up
        await s.execute(delete(AuditLog).where(AuditLog.id.in_([rows[-1].id, rows[-2].id])))
        await s.commit()
    async with app.state.db.sessionmaker() as s:
        assert (await audit_chain.verify(s, "org_default")).ok
    report = await check(app, job)
    assert kinds(report) == [(rows[-1].id, "checkpoint_missing")]


async def test_a_forged_or_foreign_checkpoint_is_not_trusted(app, api_client, job, bucket):
    await changes(api_client, 2)
    await job.tick(datetime.now(UTC))
    [key] = bucket.objects
    doc = json.loads(bucket.objects[key][0])
    doc["checkpoint"]["entries"] = 99  # changed without the keys: its signatures no longer match
    forged = f"audit-checkpoints/org_default/{9:016d}.json"
    bucket.objects[forged] = (json.dumps(doc).encode(), datetime.now(UTC))
    report = await check(app, job)
    assert kinds(report) == [(doc["checkpoint"]["through_id"], "checkpoint_forged")]
    assert "HMAC does not match" in report.problems[0]["message"]

    # checked with the Ed25519 public key alone (an auditor without the HMAC key): the same
    _, public = ed25519_pair()
    public_only = Keys.from_settings(Settings(audit_checkpoint_ed25519_public_key=public))
    report = await check(app, job, public_only)
    assert kinds(report) == [(doc["checkpoint"]["through_id"], "checkpoint_forged")]
    assert "Ed25519 signature does not match" in report.problems[0]["message"]
    del bucket.objects[forged]
    assert (await check(app, job, public_only)).ok

    # a genuine checkpoint of another organisation, put among this one's
    other = dict(doc["checkpoint"], entries=2, org_id="org_other")
    bucket.objects[forged] = (audit_checkpoint.document(other, job.keys), datetime.now(UTC))
    assert [p["kind"] for p in (await check(app, job)).problems] == ["checkpoint_forged"]


async def test_retention_deleting_the_entries_a_checkpoint_ends_at_is_no_problem(app, api_client, job):
    await changes(api_client, 2)
    now = datetime.now(UTC)
    await job.tick(now)
    async with owner_session(app.state.settings) as s:
        await s.execute(update(AuditLog).values(created_at=datetime.now(UTC) - timedelta(days=401)))
        await s.commit()
    await changes(api_client, 1, prefix="kept")
    assert await app.state.retention.expire_audit(datetime.now(UTC)) == 2
    await job.tick(now + timedelta(hours=2))
    report = await check(app, job)
    assert report.ok and report.checkpoints == 2, report.problems


async def test_a_failed_write_is_retried_next_round_and_fails_the_round(app, api_client, job, bucket):
    await changes(api_client, 1)
    bucket.down = True
    with pytest.raises(RuntimeError, match="could not be written"):
        await job.tick(datetime.now(UTC))
    async with app.state.db.sessionmaker() as s:
        assert await s.get(AuditCheckpoint, "org_default") is None  # still due
    bucket.down = False
    assert await job.tick(datetime.now(UTC)) == 1


async def test_without_object_lock_the_write_is_refused_and_the_bucket_is_named(app, api_client, job, bucket):
    bucket.object_lock = False
    assert await job.store.describe_lock() is None
    await changes(api_client, 1)
    with pytest.raises(RuntimeError):
        await job.tick(datetime.now(UTC))
    assert bucket.objects == {}
    with pytest.raises(BlobError, match="InvalidRequest"):  # S3 refuses a lock on a bucket without Object Lock
        await job.store.s3.put_locked("x.json", b"{}", "COMPLIANCE", datetime.now(UTC) + timedelta(days=1))
    plain = Store(job.store.s3, lock_mode=None)  # `bucket`: the bucket's own default retention applies
    await plain.write("org_default/1.json", b"{}", datetime.now(UTC))
    assert list(bucket.objects) == ["audit-checkpoints/org_default/1.json"]


def test_the_keys_and_the_bucket_are_checked_at_start():
    with pytest.raises(ValueError, match="HMAC_KEY"):
        CheckpointJob.from_settings(None, Settings(audit_checkpoint_s3_bucket="b", blob_s3_endpoint="https://s3.x"))
    with pytest.raises(ValueError, match="32 characters"):
        Keys.from_settings(Settings(audit_checkpoint_hmac_key="short"))
    private, public = ed25519_pair()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    other = base64.b64encode(audit_checkpoint._raw_public(Ed25519PrivateKey.generate().public_key())).decode()
    with pytest.raises(ValueError, match="not the public key"):
        Keys.from_settings(Settings(audit_checkpoint_ed25519_key=private, audit_checkpoint_ed25519_public_key=other))
    with pytest.raises(ValueError, match="not an Ed25519 private key"):
        Keys.from_settings(Settings(audit_checkpoint_ed25519_key="bm90IGEga2V5"))
    both = Settings(audit_checkpoint_ed25519_key=private, audit_checkpoint_ed25519_public_key=public)
    keys = Keys.from_settings(both)
    assert keys.ed25519_id and keys.hmac_id is None and keys.can_check
    with pytest.raises(ValueError, match="BLOB_S3_ENDPOINT"):
        CheckpointJob.from_settings(None, Settings(audit_checkpoint_s3_bucket="b", audit_checkpoint_hmac_key=HMAC_KEY))
    assert CheckpointJob.from_settings(None, Settings()) is None  # off by default


async def test_the_bucket_is_reached_through_the_pinned_transport():
    from agentcanvas.adapters.langchain.pinned import RefusedAddress

    store = Store.from_settings(Settings(
        audit_checkpoint_s3_bucket="b", blob_s3_endpoint="http://169.254.169.254", blob_s3_access_key_id="a",
        blob_s3_secret_access_key="b",
    ))  # fmt: skip
    try:
        with pytest.raises(RefusedAddress, match="metadata"):
            await store.s3.put("x.json", b"{}")
    finally:
        await store.aclose()


async def test_only_organisations_whose_chain_moved_are_due(app, api_client, job):
    """Organisations with nothing new are not due, so a round's limit is spent on those with something to fix."""
    now = datetime.now(UTC)
    assert await job.due(now) == []  # nothing recorded anywhere yet
    await changes(api_client, 1)
    assert await job.due(now) == ["org_default"]
    await job.tick(now)
    later = now + timedelta(hours=5)
    assert await job.due(later) == [] and await job.due(later, force=True) == []
    await changes(api_client, 1, prefix="again")
    assert await job.due(later) == ["org_default"]
