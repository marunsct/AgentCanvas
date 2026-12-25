"""GET /readyz: besides the database and the run store, the workspaces folder (a full or read-only volume fails every
save), the sandbox service and the blob store (reported, but not a reason to take the replica out of the load
balancer; the blob store's own tests are in test_blob_store.py)."""

import httpx

from agentcanvas.api.ready import ReadyChecks


async def test_verbose_lists_every_check(api_client):
    r = await api_client.get("/readyz", params={"verbose": 1})
    assert r.status_code == 200
    assert r.json() == {
        "status": "ready",
        "checks": {"database": "ok", "store": "ok", "workspaces": "ok", "sandbox": "skipped", "blobs": "skipped"},
    }
    assert (await api_client.get("/readyz")).json() == {"status": "ready"}  # the short answer is unchanged


async def test_a_workspaces_folder_that_takes_no_file_makes_the_server_unready(app, api_client, settings, tmp_path):
    blocked = tmp_path / "a-file"
    blocked.write_text("")
    app.state.ready_checks = ReadyChecks(settings.model_copy(update={"workspaces_dir": str(blocked / "ws")}))
    r = await api_client.get("/readyz", params={"verbose": "true"})
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "unavailable" and body["failed"] == ["workspaces"]
    assert body["checks"]["workspaces"].startswith("failed: ")  # the error's class only, no path


async def test_a_sandbox_that_does_not_answer_is_reported_but_the_server_stays_ready(app, api_client, settings):
    calls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        raise httpx.ConnectError("connection refused", request=request)

    remote = settings.model_copy(update={"script_execution": "remote", "sandbox_url": "http://sandbox:8090/"})
    app.state.ready_checks = ReadyChecks(remote, transport=httpx.MockTransport(answer))
    r = await api_client.get("/readyz", params={"verbose": 1})
    assert r.status_code == 200
    assert r.json() == {
        "status": "ready",
        "degraded": ["sandbox"],
        "checks": {
            "database": "ok",
            "store": "ok",
            "workspaces": "ok",
            "sandbox": "failed: ConnectError",
            "blobs": "skipped",
        },
    }
    assert (await api_client.get("/readyz")).json() == {"status": "ready", "degraded": ["sandbox"]}
    assert calls == ["http://sandbox:8090/healthz"]  # the second probe used the answer kept for a few seconds


async def test_a_sandbox_that_answers_is_ok(app, api_client, settings):
    remote = settings.model_copy(update={"script_execution": "remote", "sandbox_url": "http://sandbox:8090"})
    ok = httpx.MockTransport(lambda request: httpx.Response(200, json={"status": "ok"}))
    app.state.ready_checks = ReadyChecks(remote, transport=ok)
    r = await api_client.get("/readyz", params={"verbose": 1})
    assert r.json()["checks"]["sandbox"] == "ok" and "degraded" not in r.json()
