"""Metrics and traces (S11 M8-T3)."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi import FastAPI
from prometheus_client.parser import text_string_to_metric_families
from test_publish import make_greeter

from agentcanvas import observability
from agentcanvas.runtime import masking


def sample(text: str, name: str, **labels: str) -> float:
    for family in text_string_to_metric_families(text):
        for s in family.samples:
            if s.name == name and all(s.labels.get(k) == v for k, v in labels.items()):
                return s.value
    return 0.0


async def scrape(api) -> str:
    r = await api.get("/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    return r.text


async def test_metrics_count_runs_streams_and_requests(api_client):
    wf = await make_greeter(api_client)
    before = await scrape(api_client)
    run = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
    assert run.status_code == 200 and "RUN_FINISHED" in run.text
    after = await scrape(api_client)

    def delta(name: str, **labels: str) -> float:
        return sample(after, name, **labels) - sample(before, name, **labels)

    assert delta("agentcanvas_runs_started_total", origin="user") == 1
    assert delta("agentcanvas_runs_finished_total", origin="user", status="success") == 1
    assert delta("agentcanvas_run_duration_seconds_count", status="success") == 1
    assert sample(after, "agentcanvas_runs_active") == 0
    assert sample(after, "agentcanvas_sse_clients") == 0  # the stream closed
    route = "/v1/workflows/{wf_id}/runs/stream"  # the route template, never the id: bounded label values
    assert delta("agentcanvas_http_requests_total", method="POST", route=route, status="200") == 1


async def test_metrics_can_be_switched_off(settings):
    from agentcanvas.api.main import create_app

    app = create_app(settings.model_copy(update={"metrics_enabled": False}))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/metrics")).status_code == 404


async def test_requests_are_traced_with_their_request_id_and_logs_carry_the_trace(request):
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    # tracing stays on for the process: left open, this kept every later test's spans, 6 GB by the end of the suite
    request.addfinalizer(lambda: (exporter.shutdown(), exporter.clear()))
    app = FastAPI()
    seen: dict = {}

    @app.middleware("http")
    async def rid(request, call_next):
        observability.tag_current_span(**{"request.id": "req_t"})
        return await call_next(request)

    @app.get("/hello")
    def hello() -> dict:
        seen.update(observability.add_trace_ids(None, "info", {}))
        return {}

    assert observability.setup_tracing(app, exporter=exporter)
    masking.provider = lambda: ["s3cret-token-value"]
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            assert (await c.get("/hello?token=s3cret-token-value")).status_code == 200
    finally:
        masking.provider = lambda: ()
    exported = json.dumps([dict(s.attributes or {}) for s in exporter.get_finished_spans()])
    assert "s3cret-token-value" not in exported and "token=***" in exported  # S12: secrets never leave in a span
    [server] = [s for s in exporter.get_finished_spans() if s.kind.name == "SERVER"]
    assert server.attributes["request.id"] == "req_t"
    assert server.attributes["http.route"] == "/hello"
    assert seen["trace_id"] == format(server.context.trace_id, "032x")

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    observability.trace_engine(engine)  # SQLAlchemy 2.1 is newer than the instrumentation declares
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    await engine.dispose()
    assert any(s.attributes.get("db.system") == "sqlite" for s in exporter.get_finished_spans())


def test_route_labels_hide_ids():
    scope = {
        "route": object(),
        "path": "/v1/threads/th_1/runs/run_2",
        "path_params": {"thread_id": "th_1", "run_id": "run_2"},
    }
    assert observability.route_label(scope) == "/v1/threads/{thread_id}/runs/{run_id}"
    assert observability.route_label({"path": "/v1/nope/123"}) == "unmatched"


async def test_a_quiet_stream_says_it_is_alive():
    """R-9: a long step sent nothing for minutes and a proxy with a 60 s read timeout cut the stream; a comment
    line (which SSE readers ignore) now goes out when nothing else did, and every event still arrives in order."""
    import asyncio

    from agentcanvas.observability import counted_stream

    async def slow():
        yield "data: 1\n\n"
        await asyncio.sleep(0.25)
        yield "data: 2\n\n"

    got = [chunk async for chunk in counted_stream(slow(), keepalive_s=0.05)]
    assert got[0] == "data: 1\n\n" and got[-1] == "data: 2\n\n"
    assert got.count(": keepalive\n\n") >= 3 and len(got) == got.count(": keepalive\n\n") + 2


async def test_a_crash_is_counted_logged_with_its_request_id_and_masked(app, api_client, monkeypatch):
    """A route that raised went past the request middleware: no 500 in the error-rate metric (so the alert never
    fired), no x-request-id header, and the traceback reached the log as plain text, without the request id and with
    secrets in clear. It is now answered, counted and logged like every other request."""
    from structlog.contextvars import merge_contextvars
    from structlog.processors import format_exc_info
    from structlog.testing import capture_logs

    from agentcanvas.api import main
    from agentcanvas.log import get_logger, hide_secret_values

    app.state.projects.secrets["p_crash"] = {"API_KEY": "sk-crash-secret-value"}

    async def crash():
        raise RuntimeError("upstream refused key sk-crash-secret-value")

    app.add_api_route("/v1/_test/crash", crash)
    before = await scrape(api_client)
    with capture_logs(processors=[merge_contextvars, format_exc_info, hide_secret_values]) as logs:
        monkeypatch.setattr(main, "log", get_logger("test"))  # the module's logger is cached on the earlier config
        # the default transport re-raises what the app lets escape: the crash no longer escapes it
        r = await api_client.get("/v1/_test/crash", headers={"x-request-id": "req_crash_1"})
    assert r.status_code == 500 and r.headers["content-type"] == "application/problem+json"
    assert r.headers["x-request-id"] == "req_crash_1" == r.json()["request_id"]
    assert "sk-crash-secret-value" not in r.text
    after = await scrape(api_client)
    route, labels = "/v1/_test/crash", {"method": "GET", "status": "500"}
    counted = sample(after, "agentcanvas_http_requests_total", route=route, **labels)
    assert counted - sample(before, "agentcanvas_http_requests_total", route=route, **labels) == 1
    crashed = [e for e in logs if e["event"] == "http.unhandled"]
    assert len(crashed) == 1 and crashed[0]["request_id"] == "req_crash_1" and crashed[0]["route"] == route
    assert "RuntimeError" in crashed[0]["exception"] and "sk-crash-secret-value" not in crashed[0]["exception"]


def test_a_readable_traceback_shows_no_local_values_and_masks_secrets(capsys, monkeypatch):
    """The console renderer's own traceback (rich) printed every frame's local variables: keys and people's data on
    the terminal, and minutes of formatting on the event loop when one was a large object."""
    from agentcanvas.log import configure_logging, get_logger
    from agentcanvas.services import projects

    monkeypatch.setattr(projects, "CURRENT", type("R", (), {"secrets": {"p": {"API_KEY": "sk-console-secret"}}})())
    formatted = []

    class Local:
        def __repr__(self) -> str:
            formatted.append(1)
            return "a-local-value"

    def fails() -> None:
        password, large = "local-" + "password", Local()  # noqa: F841 - what a frame may hold
        raise RuntimeError("refused sk-console-secret")

    configure_logging(json=False)
    try:
        fails()
    except RuntimeError:
        get_logger("test_console").exception("it.failed", step="x")
    out = capsys.readouterr().out
    assert "it.failed" in out and "Traceback (most recent call last)" in out and "in fails" in out
    assert "RuntimeError: refused ***" in out and "sk-console-secret" not in out
    assert "local-password" not in out and "a-local-value" not in out and not formatted


def test_library_and_server_logs_are_json_lines_too(capsys, monkeypatch):
    """With JSON logs on (the images), only the app's own lines were JSON: uvicorn's access and error lines and every
    library's warnings went out as plain text, without the request id, and a traceback there kept secrets in clear."""
    import logging

    from structlog.contextvars import bind_contextvars, clear_contextvars

    from agentcanvas.log import configure_logging
    from agentcanvas.services import projects

    root = logging.getLogger()
    saved = {n: (lg.handlers[:], lg.propagate, lg.level) for n in ("", "uvicorn", "uvicorn.error", "uvicorn.access")
             for lg in [logging.getLogger(n or None)]}  # fmt: skip
    registry = type("R", (), {"secrets": {"p": {"API_KEY": "sk-library-secret"}}})()
    monkeypatch.setattr(projects, "CURRENT", registry)
    try:
        access = logging.getLogger("uvicorn.access")  # as uvicorn's own configuration leaves it
        access.handlers, access.propagate = [logging.StreamHandler()], False
        access.setLevel(logging.INFO)  # not `.level =`: a server an earlier test ran may have left it cached as off
        configure_logging(json=True)
        bind_contextvars(request_id="req_lib_1")
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "10.0.0.1", "GET", "/healthz", "1.1", 200)
        try:
            raise RuntimeError("refused sk-library-secret")
        except RuntimeError:
            logging.getLogger("uvicorn.error").exception("Exception in ASGI application")
        logging.getLogger("httpx").info("HTTP Request: GET https://example.test")  # library chatter stays out
        logging.getLogger("some.library").warning("deprecated option")
    finally:
        clear_contextvars()
        for name, (handlers, propagate, level) in saved.items():
            lg = logging.getLogger(name or None)
            lg.handlers, lg.propagate = handlers, propagate
            lg.setLevel(level)
        configure_logging()
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    events = {e["event"]: e for e in lines}
    assert set(events) == {
        '10.0.0.1 - "GET /healthz HTTP/1.1" 200',
        "Exception in ASGI application",
        "deprecated option",
    }
    crash = events["Exception in ASGI application"]
    assert crash["level"] == "error" and crash["request_id"] == "req_lib_1" and crash["logger"] == "uvicorn.error"
    assert "RuntimeError" in crash["exception"] and "sk-library-secret" not in crash["exception"]
    assert events["deprecated option"]["level"] == "warning" and root.handlers == saved[""][0]
    assert all("timestamp" in e for e in lines)


JOBS = [  # app.state attribute, its round, the job label
    ("handover", "tick", "handover"),
    ("cron", "tick", "cron"),
    ("retention", "tick", "retention"),
    ("crawl", "tick", "knowledge_crawl"),
    ("knowledge_sync", "tick", "knowledge_sync"),
    ("experiments", "tick", "experiments"),
    ("batches", "tick", "batch_runs"),
    ("online", "report", "online_metrics"),
    ("incidents", "tick", "incidents"),
    ("secrets", "sync", "secrets"),
    ("notifier", "tick", "notifier"),
    ("digests", "tick", "run_digest"),
    ("matura_feed", "tick", "matura_feed"),  # only with Matura sign-in: made here
]


@pytest.mark.parametrize(("attr", "method", "job"), JOBS)
async def test_background_jobs_count_failed_rounds_and_keep_their_last_success(app, monkeypatch, attr, method, job):
    """A background job whose round raised was only logged: hand-over or cron could fail on every replica (orphaned
    runs pile up, triggers stop) with nothing to alert on."""
    import asyncio

    from prometheus_client import REGISTRY

    def value(name: str) -> float | None:
        return REGISTRY.get_sample_value(name, {"job": job})

    target = getattr(app.state, attr)
    if target is None:
        from types import SimpleNamespace

        from agentcanvas.services.matura import MaturaFeed

        class NoAPI:
            async def aclose(self):
                return None

        target = MaturaFeed(app.state.db, SimpleNamespace(matura_sync_interval_s=60), api=NoAPI())  # type: ignore[arg-type]
    target.start()
    await target.stop()
    started = value("agentcanvas_job_last_success_timestamp_seconds")
    failures = value("agentcanvas_job_failures_total")
    assert started is not None and failures is not None  # both there from the start, so alerts can see them
    observability.JOB_LAST_SUCCESS.labels(job=job).set(1.0)  # long ago: the round that finishes moves it
    seen: list[tuple[float | None, float | None]] = []

    async def round_(*_a, **_k):
        seen.append((value("agentcanvas_job_failures_total"), value("agentcanvas_job_last_success_timestamp_seconds")))
        if len(seen) == 1:
            raise RuntimeError("the database refused")
        if len(seen) == 3:
            raise asyncio.CancelledError  # stop the loop

    async def no_wait(_s):
        return None

    monkeypatch.setattr(target, method, round_)
    monkeypatch.setattr(asyncio, "sleep", no_wait)
    with pytest.raises(asyncio.CancelledError):
        await target._loop()
    assert seen[0] == (failures, 1.0)
    assert seen[1] == (failures + 1, 1.0)  # the failed round was counted and is not a success
    assert seen[2][0] == failures + 1 and (seen[2][1] or 0) >= started  # the next round finished
    assert value("agentcanvas_job_failures_total") == failures + 1


def test_an_environments_own_secret_values_are_masked_in_log_lines(monkeypatch):
    """DEV-2: a value set for one environment only is masked like a project secret."""
    from agentcanvas.log import hide_secret_values
    from agentcanvas.services import projects

    registry = type("R", (), {"secrets": {}, "environment_secrets": {"p": {"staging": {"KEY": "sk-staging-only"}}}})()
    monkeypatch.setattr(projects, "CURRENT", registry)
    out = hide_secret_values(None, "info", {"event": "called with sk-staging-only"})
    assert "sk-staging-only" not in out["event"], out


def test_a_logger_already_used_follows_a_new_logging_configuration():
    """Loggers are cached on first use with the processors of that moment: after a second `configure_logging` (another
    app in the process) they went on with the old ones, and `capture_logs` saw nothing of what they logged."""
    from structlog.testing import capture_logs

    from agentcanvas.log import configure_logging, get_logger

    log = get_logger("used")
    configure_logging()
    log = log.bind()  # what the first call of a cached logger keeps
    log.warning("before")
    configure_logging()
    with capture_logs() as logs:
        log.warning("after")
    assert [e["event"] for e in logs] == ["after"]
