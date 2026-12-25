"""Idempotency-Key on the requests that start or release something (DEV-3, api/idempotency.py)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from test_publish import bearer, make_greeter
from test_triggers import signed

from agentcanvas.api import idempotency
from agentcanvas.db.models import IdempotencyKey, Run, Thread
from agentcanvas.errors import Conflict

P = "/v1/projects/prj_default"


async def runs_of(app, dep_id: str) -> int:
    async with app.state.db.sessionmaker() as s:
        q = select(func.count()).select_from(Run).join(Thread, Thread.id == Run.thread_id)
        return await s.scalar(q.where(Thread.deployment_id == dep_id)) or 0


async def published(api_client) -> tuple[str, dict[str, str]]:
    wf = await make_greeter(api_client)
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    return pub["deployment"]["id"], bearer(pub["api_key"])


async def test_a_retried_run_is_started_once_and_answers_the_first_answer(app, api_client):
    dep, key = await published(api_client)
    call, body = f"/v1/deployments/{dep}/runs/wait", {"input": {"who": "Ada"}}
    first = await api_client.post(call, json=body, headers={**key, "Idempotency-Key": "k-1"})
    assert first.status_code == 200 and "idempotency-replayed" not in first.headers
    again = await api_client.post(call, json=body, headers={**key, "Idempotency-Key": "k-1"})
    assert again.status_code == 200 and again.headers["idempotency-replayed"] == "true"
    assert again.json() == first.json()
    assert again.headers["x-ai-generated"] == "true"  # the answer's own headers come back too
    assert await runs_of(app, dep) == 1

    # the same key with another request is a mistake, not a replay
    other = await api_client.post(call, json={"input": {"who": "Bo"}}, headers={**key, "Idempotency-Key": "k-1"})
    assert other.status_code == 422 and other.json()["type"].endswith("/errors/idempotency-key-reused")
    # without a key, every call runs
    for _ in range(2):
        assert (await api_client.post(call, json=body, headers=key)).status_code == 200
    assert await runs_of(app, dep) == 3


async def test_the_start_endpoint_replays_its_location(app, api_client):
    dep, key = await published(api_client)
    call = f"/v1/deployments/{dep}/runs"
    headers = {**key, "Idempotency-Key": "start-1"}
    first = await api_client.post(call, json={"input": {"who": "Ada"}}, headers=headers)
    again = await api_client.post(call, json={"input": {"who": "Ada"}}, headers=headers)
    assert first.status_code == again.status_code == 202
    assert again.json()["run_id"] == first.json()["run_id"]
    assert again.headers["location"] == first.headers["location"]
    assert await runs_of(app, dep) == 1


async def test_keys_belong_to_their_caller(app, api_client):
    """Another deployment's key holders using the same key start their own run: keys never cross callers."""
    (dep_a, key_a), (dep_b, key_b) = await published(api_client), await published(api_client)
    body = {"input": {"who": "Ada"}}
    a = await api_client.post(
        f"/v1/deployments/{dep_a}/runs/wait", json=body, headers={**key_a, "Idempotency-Key": "x"}
    )
    b = await api_client.post(
        f"/v1/deployments/{dep_b}/runs/wait", json=body, headers={**key_b, "Idempotency-Key": "x"}
    )
    assert a.status_code == b.status_code == 200 and "idempotency-replayed" not in b.headers
    assert a.json()["run_id"] != b.json()["run_id"]


async def test_publish_is_done_once_and_its_key_is_kept_encrypted(app, api_client):
    wf = await make_greeter(api_client)
    headers = {"Idempotency-Key": "publish-1"}
    first = await api_client.post(f"/v1/workflows/{wf}/publish", json={}, headers=headers)
    again = await api_client.post(f"/v1/workflows/{wf}/publish", json={}, headers=headers)
    assert first.status_code == again.status_code == 200, first.text
    assert again.headers["idempotency-replayed"] == "true"
    assert again.json()["deployment"]["version_id"] == first.json()["deployment"]["version_id"]
    assert again.json()["api_key"] == first.json()["api_key"]  # the caller lost the first answer: it gets it again
    versions = (await api_client.get(f"/v1/workflows/{wf}/versions")).json()
    assert len(versions) == 1
    async with app.state.db.sessionmaker() as s:
        row = await s.scalar(select(IdempotencyKey).where(IdempotencyKey.key == "publish-1"))
    assert row is not None and row.state == "done" and row.scope.startswith("user:")
    assert first.json()["api_key"].encode() not in (row.body_enc or b"")  # never kept in clear


async def test_an_error_is_not_kept_and_the_retry_runs_again(app, api_client):
    headers = {"Idempotency-Key": "event-1"}
    bad = await api_client.post(f"{P}/events", json={"type": "Not An Event"}, headers=headers)
    assert bad.status_code == 422
    good = await api_client.post(f"{P}/events", json={"type": "crm.lead.created"}, headers=headers)
    assert good.status_code == 200 and "idempotency-replayed" not in good.headers
    again = await api_client.post(f"{P}/events", json={"type": "crm.lead.created"}, headers=headers)
    assert again.headers["idempotency-replayed"] == "true" and again.json() == good.json()
    log = (await api_client.get(f"{P}/events")).json()
    assert [e["type"] for e in log] == ["crm.lead.created"]  # delivered once


async def test_a_key_must_be_printable_and_short(api_client):
    for bad in ("x" * 256, "naïve".encode("latin-1")):
        r = await api_client.post(f"{P}/events", json={"type": "crm.lead.created"}, headers={"Idempotency-Key": bad})
        assert r.status_code == 422, bad


async def test_a_webhook_delivery_with_a_key_starts_one_run(app, api_client):
    wf = await make_greeter(api_client)
    hook = (await api_client.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook", "config": {}})).json()
    body = json.dumps({"who": "Ada"}).encode()
    first = await api_client.post(
        hook["url"], content=body, headers={**signed(hook["secret"], body), "Idempotency-Key": "h"}
    )
    # a sender retrying signs again (a new timestamp): the same key and body answer the first run
    again = await api_client.post(
        hook["url"], content=body, headers={**signed(hook["secret"], body), "Idempotency-Key": "h"}
    )
    assert first.status_code == again.status_code == 202, first.text
    assert again.headers["idempotency-replayed"] == "true" and again.json()["run_id"] == first.json()["run_id"]
    unsigned = await api_client.post(hook["url"], content=body, headers={"Idempotency-Key": "h"})
    assert unsigned.status_code == 401  # the signature comes first: a key never answers a stranger


# ---------------------------------------------------------------------------------------------- the store ----
@pytest.fixture
def store(app) -> idempotency.IdempotencyStore:
    return idempotency.store_of(app)


async def test_a_request_still_being_done_answers_409_until_it_is_stale(store):
    now = datetime(2027, 1, 1, tzinfo=UTC)
    claim = await store.claim("org_default", "user:u", "k", "h1", now=now)
    with pytest.raises(idempotency.KeyInUse) as busy:
        await store.claim("org_default", "user:u", "k", "h1", now=now + timedelta(seconds=5))
    assert busy.value.status == 409 and busy.value.extra["retry_after"] == 1
    # its server stopped: after STALE a retry takes the request over
    taken = await store.claim("org_default", "user:u", "k", "h1", now=now + idempotency.STALE + timedelta(seconds=1))
    assert taken.row_id == claim.row_id


async def test_a_long_request_keeps_its_key_while_it_is_being_done(app, api_client, monkeypatch):
    """A publish whose test cases take longer than STALE: its server renews the claim, so no retry does it twice."""
    from agentcanvas.api.v1 import deployments

    dep, key = await published(api_client)
    store = idempotency.store_of(app)
    monkeypatch.setattr(idempotency, "RENEW_EVERY", timedelta(milliseconds=20))
    real, seen = deployments._result, []

    async def claimed_at():
        async with app.state.db.sessionmaker() as s:
            return await s.scalar(select(IdempotencyKey.started_at))

    async def slow(h):
        seen.append(await claimed_at())
        for _ in range(100):
            await asyncio.sleep(0.02)
            if await claimed_at() > seen[0]:
                break
        seen.append(await claimed_at())
        return await real(h)

    monkeypatch.setattr(deployments, "_result", slow)
    r = await api_client.post(f"/v1/deployments/{dep}/runs/wait", json={"input": {"who": "Ada"}},
                              headers={**key, "Idempotency-Key": "long"})  # fmt: skip
    assert r.status_code == 200 and seen[1] > seen[0]
    # renewed at minute 9, it is not taken over at minute 11
    now = datetime(2027, 1, 1, tzinfo=UTC)
    claim = await store.claim("org_default", "user:u", "k", "h1", now=now)
    await store.renew(claim, now + timedelta(minutes=9))
    with pytest.raises(idempotency.KeyInUse):
        await store.claim("org_default", "user:u", "k", "h1", now=now + timedelta(minutes=11))
    # answered requests leave nothing running
    assert not [t for t in asyncio.all_tasks() if "keep_claimed" in repr(t)]


async def test_a_kept_answer_expires_after_a_day(store):
    now = datetime(2027, 1, 1, tzinfo=UTC)
    claim = await store.claim("org_default", "user:u", "day", "h1", now=now)
    await store.finish(claim, 200, {"content-type": "application/json"}, b'{"ok": true}')
    with pytest.raises(idempotency.Replayed) as kept:
        await store.claim("org_default", "user:u", "day", "h1", now=now + timedelta(hours=23))
    assert kept.value.response.body == b'{"ok": true}'
    fresh = await store.claim("org_default", "user:u", "day", "h2", now=now + idempotency.KEEP_FOR)
    assert fresh.row_id != claim.row_id  # a new request with the key: it was forgotten


async def test_an_answer_too_large_to_keep_is_not_done_again(store):
    claim = await store.claim("org_default", "user:u", "big", "h1")
    await store.finish(claim, 200, {}, None)
    with pytest.raises(Conflict, match="too large"):
        await store.claim("org_default", "user:u", "big", "h1")


async def test_expired_keys_are_swept(app, store):
    now = datetime(2027, 1, 1, tzinfo=UTC)
    await store.claim("org_default", "user:u", "old", "h1", now=now)
    store._swept = None
    await store.sweep(now + idempotency.KEEP_FOR + timedelta(seconds=1))
    async with app.state.db.sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(IdempotencyKey)) == 0


# ------------------------------------------------------------------- everything signed in that creates something ----
async def _count(app, model) -> int:
    async with app.state.db.sessionmaker() as s:
        return await s.scalar(select(func.count()).select_from(model)) or 0


async def test_whatever_creates_something_is_done_once(app, api_client):
    """Routes that say nothing about keys themselves: a project, a workflow, a trigger, an example (200), a file."""
    wf = await make_greeter(api_client)
    ds = (await api_client.post(f"/v1/workflows/{wf}/datasets", json={"name": "d"})).json()["id"]
    kb = (await api_client.post(f"{P}/knowledge", json={"name": "k"})).json()["id"]
    calls = [
        ("/v1/projects", {"json": {"name": "Once"}}),
        (f"{P}/workflows", {"json": {"name": "Once"}}),
        (f"/v1/workflows/{wf}/triggers", {"json": {"kind": "webhook", "config": {}}}),
        (f"/v1/workflows/{wf}/versions", {"json": {"message": "one"}}),
        (f"/v1/datasets/{ds}/examples", {"json": {"examples": [{"input": {"who": "Ada"}}]}}),
        (f"/v1/knowledge/{kb}/documents", {"files": {"files": ("a.txt", b"Hello there", "text/plain")}}),
    ]
    for n, (url, sent) in enumerate(calls):
        key = {"Idempotency-Key": f"once-{n}"}
        first = await api_client.post(url, headers=key, **sent)
        assert first.status_code in (200, 201), (url, first.text)
        again = await api_client.post(url, headers=key, **sent)
        assert again.headers.get("idempotency-replayed") == "true", url
        assert (again.status_code, again.json()) == (first.status_code, first.json()), url
    names = [p["name"] for p in (await api_client.get("/v1/projects")).json()]
    assert names.count("Once") == 1
    assert len((await api_client.get(f"/v1/workflows/{wf}/triggers")).json()) == 1
    assert len((await api_client.get(f"/v1/knowledge/{kb}/documents")).json()) == 1


async def test_another_file_with_the_same_key_is_another_request(api_client):
    kb = (await api_client.post(f"{P}/knowledge", json={"name": "k"})).json()["id"]
    url, key = f"/v1/knowledge/{kb}/documents", {"Idempotency-Key": "file-1"}
    one = await api_client.post(url, headers=key, files={"files": ("a.txt", b"Hello there", "text/plain")})
    assert one.status_code == 201, one.text
    for other in (("a.txt", b"Hello THERE", "text/plain"), ("b.txt", b"Hello there", "text/plain")):
        r = await api_client.post(url, headers=key, files={"files": other})
        assert r.status_code == 422 and r.json()["type"].endswith("/idempotency-key-reused"), r.text


async def test_a_secret_shown_once_is_kept_encrypted_and_its_replay_is_in_the_audit_log(app, api_client):
    dep, _ = await published(api_client)
    shown = [
        ("/v1/me/tokens", {"name": "ci", "role": "viewer"}, "token"),
        (f"/v1/deployments/{dep}/keys", {"name": "ci"}, "api_key"),
        ("/v1/org/webhooks", {"url": "https://hooks.example.com/x", "types": ["gate.failed"]}, "secret"),
    ]
    for url, body, field in shown:
        key = {"Idempotency-Key": f"secret-{field}"}
        first = await api_client.post(url, json=body, headers=key)
        assert first.status_code == 201, first.text
        again = await api_client.post(url, json=body, headers=key)
        assert again.json()[field] == first.json()[field]  # a lost answer is not a lost key
        async with app.state.db.sessionmaker() as s:
            row = await s.scalar(select(IdempotencyKey).where(IdempotencyKey.key == f"secret-{field}"))
            assert row is not None and first.json()[field].encode() not in row.body_enc
            assert first.json()[field] not in json.dumps(row.headers)
    log = (await api_client.get("/v1/org/audit")).json()
    replays = [e["action"] for e in log if e["detail"].get("replayed")]
    assert sorted(replays) == ["create_deployment_key", "create_token", "create_webhook"]


async def test_a_narrower_token_does_not_get_a_wider_ones_answer(api_client):
    """What a route refuses an API token (making another one), the kept answer of its owner does not give away."""
    body, key = {"name": "mine", "role": "builder"}, {"Idempotency-Key": "shared-uuid"}
    made = await api_client.post("/v1/me/tokens", json=body, headers=key)
    assert made.status_code == 201
    r = await api_client.post("/v1/me/tokens", json=body, headers={**bearer(made.json()["token"]), **key})
    assert r.status_code == 403 and "idempotency-replayed" not in r.headers


async def test_a_request_refused_by_its_role_claims_no_key(app, api_client):
    token = (await api_client.post("/v1/me/tokens", json={"name": "v", "role": "viewer"})).json()["token"]
    before = await _count(app, IdempotencyKey)
    headers = {**bearer(token), "Idempotency-Key": "no"}
    assert (await api_client.post("/v1/projects", json={"name": "x"}, headers=headers)).status_code == 403
    assert await _count(app, IdempotencyKey) == before
