"""Metrics and traces (M8-T3).

- **Prometheus** at `GET /metrics` (`AGENTCANVAS_METRICS_ENABLED`, on by default): runs started and finished by
  status, run duration, tokens and cost, active runs, the run queue (runs waiting, how long they waited, runs that
  gave up), the wait for a free sandbox, open event streams, HTTP requests by route and status, and online evaluation
  (mean score per deployment and evaluator, open drift alerts).
  The web image's nginx does not proxy it; scrape the API pods directly.
- **OpenTelemetry** traces for FastAPI, SQLAlchemy and httpx when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (the
  standard OTel environment variables configure the exporter). Each request span carries the request id, and log
  lines inside a span carry `trace_id` / `span_id`, so logs, traces and metrics join up.
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import threading
import time
import traceback
from collections.abc import AsyncIterator, Iterator, MutableMapping
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

from agentcanvas.log import get_logger
from agentcanvas.version import COMMIT_LABEL, VERSION

if TYPE_CHECKING:
    from fastapi import FastAPI

    from agentcanvas.runtime.runner import RunHandle

log = get_logger(__name__)

RUNS_STARTED = Counter("agentcanvas_runs_started_total", "Runs started", ["origin"])
GUARD_CHECKS = Counter(
    "agentcanvas_guard_checks_total",
    "Guard decisions: organisation guards by stage, and safety blocks (stage block), by provider and outcome",
    ["stage", "provider", "outcome"],
)
RUNS_FINISHED = Counter("agentcanvas_runs_finished_total", "Runs finished", ["origin", "status"])
RUN_DURATION = Histogram(
    "agentcanvas_run_duration_seconds",
    "Run duration until it finishes or pauses, from when it took its slot in the run queue",
    ["status"],
    buckets=(0.1, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 900),
)
RUNS_ACTIVE = Gauge("agentcanvas_runs_active", "Runs in progress in this process (waiting in the run queue too)")
# the run queue (runtime/admission.py), per process: no organisation label, so the series stay few
RUNS_QUEUED = Gauge("agentcanvas_runs_queued", "Runs of this process waiting for a slot in the run queue")
OLDEST_RUN = Gauge(
    "agentcanvas_oldest_run_seconds", "How long the oldest running run of this process has run, from its slot (0: none)"
)
# the worker tier (services/dispatch.py): runs no server has begun yet, across every server and organisation (each
# worker reports the same figure; scale workers on its max), and the runs this process may still take on
RUN_QUEUE_DEPTH = Gauge(
    "agentcanvas_run_queue_depth",
    "Runs waiting for a worker or for a slot in the run queue, across every server (read by the workers)",
)
RUN_ROOM = Gauge(
    "agentcanvas_run_room", "Runs this process may still take on (AGENTCANVAS_MAX_RUNS_PER_SERVER; -1: no limit)"
)
RUNS_OVERDUE = Gauge(
    "agentcanvas_runs_overdue",
    "Runs of this process still going more than the close timeout and a minute past their time limit (stuck)",
)
RUN_QUEUE_WAIT = Histogram(
    "agentcanvas_run_queue_wait_seconds",
    "How long a run waited in the run queue before it took its slot",
    buckets=(0.5, 1, 5, 15, 30, 60, 120, 300, 600, 1800, 3600),
)
# the "time to first event" SLO (docs/user-guide/slo.md, infra/observability/slo-rules.yaml): from the run's slot
# to its workflow's first event, so what the platform adds before a step begins (the run queue has its own SLO);
# 2.5 s is a bucket edge the SLO counts against
RUN_FIRST_EVENT = Histogram(
    "agentcanvas_run_first_event_seconds",
    "How long a run took from its slot in the run queue to its workflow's first event",
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60),
)
RUN_QUEUE_TIMEOUTS = Counter(
    "agentcanvas_run_queue_timeouts_total", "Runs that gave up waiting for a slot (AGENTCANVAS_MAX_QUEUE_WAIT_S)"
)
# the sandbox service (AGENTCANVAS_SCRIPT_EXECUTION=remote, `sandbox.runners.until_free`): a busy replica answers at
# once and the call tries again; the sandbox replicas report their own slots (agentcanvas_sandbox_slots_busy)
SANDBOX_WAIT = Histogram(
    "agentcanvas_sandbox_wait_seconds",
    "How long a call of workspace code waited for a free sandbox (those that gave up too)",
    buckets=(0.05, 0.25, 1, 2.5, 5, 10, 30, 60, 120),
)
SANDBOX_WAITING = Gauge(
    "agentcanvas_sandbox_waiting", "Calls of workspace code waiting to try again for a free sandbox (all were busy)"
)
SANDBOX_GAVE_UP = Counter(
    "agentcanvas_sandbox_busy_total", "Calls of workspace code that gave up: every sandbox was busy (or unreachable)"
)
TOKENS = Counter("agentcanvas_tokens_total", "Model tokens", ["direction"])
COST = Counter("agentcanvas_cost_usd_total", "Model cost in US dollars (priced models only)")
MODEL_CACHE_HITS = Counter("agentcanvas_model_cache_hits_total", "Model answers taken from the answer cache")
MODEL_FALLBACKS = Counter("agentcanvas_model_fallbacks_total", "Model calls a backup model answered")
COST_ALERTS = Counter("agentcanvas_cost_alerts_total", "Workflow cost alerts raised", ["period"])
SPEND_CAP_ALERTS = Counter(
    "agentcanvas_spend_cap_alerts_total", "Spending cap alerts raised (organisation or project)", ["scope", "share"]
)
# the read-only copy of the database (db/replica.py); both 0 without one
READ_REPLICA_DOWN = Gauge(
    "agentcanvas_read_replica_down",
    "1 while AGENTCANVAS_DATABASE_READ_URL is set and not read: its reads go to the database",
)
READ_REPLICA_LAG = Gauge("agentcanvas_read_replica_lag_seconds", "How far the read replica is behind (NaN: not known)")
READ_FALLBACKS = Counter(
    "agentcanvas_read_replica_fallbacks_total", "Reads for the read replica that the database answered instead"
)
SSE_CLIENTS = Gauge("agentcanvas_sse_clients", "Open run event streams")
HTTP_REQUESTS = Counter("agentcanvas_http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_DURATION = Histogram(
    "agentcanvas_http_request_duration_seconds",
    "HTTP request duration (until the response starts, for streams)",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

# online evaluation (S13 FR-EVAL-06): per deployment and evaluator, so bounded by the number of deployments
ONLINE_SCORE = Gauge(
    "agentcanvas_online_score_mean", "Mean online score over the evaluator's alert window", ["deployment", "evaluator"]
)
EVAL_ALERT_OPEN = Gauge(
    "agentcanvas_eval_alert_open",
    "1 while an online evaluator's drift rule is broken",
    ["deployment", "evaluator", "kind"],
)
EVAL_ALERTS = Counter("agentcanvas_eval_alerts_total", "Drift alerts opened by online evaluators", ["kind"])
ONLINE_SCORING_DROPPED = Counter(
    "agentcanvas_online_scoring_dropped_total", "Deployment runs left unscored: the scoring backlog was full"
)
ONLINE_SCORING_BACKLOG = Gauge(
    "agentcanvas_online_scoring_backlog", "Finished deployment runs waiting to be scored by online evaluators"
)
ONLINE_SCORING_OLDEST = Gauge(
    "agentcanvas_online_scoring_oldest_seconds", "How long the oldest run waiting to be scored has waited (0: none)"
)

# background jobs (hand-over, cron, retention, ...): a round that raised is only logged by the job, so count it here
JOB_FAILURES = Counter("agentcanvas_job_failures_total", "Background job rounds that failed", ["job"])
JOB_LAST_SUCCESS = Gauge(
    "agentcanvas_job_last_success_timestamp_seconds",
    "Unix time the background job's last round finished (the pod's start until the first one does)",
    ["job"],
)
# audit forwarding to a SIEM (services/audit_sink.py): the outbox is counted in the database, the same on every pod
AUDIT_FORWARDED = Counter(
    "agentcanvas_audit_forwarded_total", "Audit entries delivered to a forwarding destination", ["destination"]
)
AUDIT_FORWARD_FAILED = Counter(
    "agentcanvas_audit_forward_failed_total", "Deliveries of audit entries that failed (retried later)", ["destination"]
)
AUDIT_FORWARD_DEAD = Counter(
    "agentcanvas_audit_forward_dead_total",
    "Audit entries given up on after the last attempt (kept as dead in the outbox)",
    ["destination"],
)
AUDIT_OUTBOX = Gauge(
    "agentcanvas_audit_outbox",
    "Audit entries waiting for delivery (pending) or given up on (dead), counted in the database",
    ["destination", "state"],
)
# checkpoints of the audit hash chain written to the Object Lock bucket (services/audit_checkpoint.py)
AUDIT_CHECKPOINTS = Counter(
    "agentcanvas_audit_checkpoints_total", "Audit chain checkpoints written to the bucket, or that failed", ["outcome"]
)
# what runs: which pods run which release, during an upgrade or after a rollback
# every warning and error the process logged, by the event's name: what went wrong lately, for whoever has the metrics
# and not the log (a support bundle)
LOG_EVENTS = Counter("agentcanvas_log_events_total", "Warnings and errors logged, by event", ["level", "event"])
_EVENT = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+")
BUILD_INFO = Gauge("agentcanvas_build_info", "The release and commit this process runs (1)", ["version", "commit"])
BUILD_INFO.labels(version=VERSION, commit=COMMIT_LABEL).set(1)


def run_started(h: RunHandle) -> None:
    RUNS_STARTED.labels(origin=h.origin).inc()
    RUNS_ACTIVE.inc()


def queue_left(waited_s: float, outcome: str) -> None:
    """Admission hook: a run left the run queue ("slot", "gave_up" or "stopped") after `waited_s`."""
    if outcome == "slot":
        RUN_QUEUE_WAIT.observe(waited_s)
    elif outcome == "gave_up":
        RUN_QUEUE_TIMEOUTS.inc()


def first_event(_h: RunHandle, seconds: float) -> None:
    """Runner hook: a run's workflow sent its first event `seconds` after the run took its slot."""
    RUN_FIRST_EVENT.observe(seconds)


async def run_finished(h: RunHandle, status: str, _error: str | None, _interrupts: list[dict[str, Any]]) -> None:
    """Runner finish hook."""
    RUNS_ACTIVE.dec()
    RUNS_FINISHED.labels(origin=h.origin, status=status).inc()
    # from when it took its slot: time waiting in the run queue is not the run's (it never began: 0)
    RUN_DURATION.labels(status=status).observe(time.perf_counter() - (h.admitted_at or time.perf_counter()))
    TOKENS.labels(direction="input").inc(h.usage.get("input_tokens", 0))
    TOKENS.labels(direction="output").inc(h.usage.get("output_tokens", 0))
    COST.inc(h.usage.get("cost_usd", 0.0))
    MODEL_CACHE_HITS.inc(h.usage.get("cache_hits", 0))
    MODEL_FALLBACKS.inc(h.usage.get("fallbacks", 0))


def cost_alert(alert: Any) -> None:
    COST_ALERTS.labels(period=alert.period).inc()


def spend_cap_alert(alert: Any) -> None:
    scope = "project" if alert.scope else "organisation"
    SPEND_CAP_ALERTS.labels(scope=scope, share="reached" if alert.share >= 1 else "warning").inc()


KEEPALIVE_S = 15.0  # an SSE comment after this long without a chunk, so proxies keep the stream open (R-9)


async def counted_stream(stream: AsyncIterator[str], keepalive_s: float | None = None) -> AsyncIterator[str]:
    """An SSE body that counts itself in `agentcanvas_sse_clients` while it is open, and sends a comment line (which
    readers ignore) when a long step leaves it quiet: a proxy with a 60 s read timeout would otherwise cut it."""
    SSE_CLIENTS.inc()
    it = aiter(stream)
    nxt: asyncio.Future[str] | None = None
    try:
        while True:
            nxt = nxt or asyncio.ensure_future(anext(it))
            done, _ = await asyncio.wait({nxt}, timeout=keepalive_s or KEEPALIVE_S)
            if not done:
                yield ": keepalive\n\n"
                continue
            try:
                chunk = nxt.result()
            except StopAsyncIteration:
                return
            nxt = None
            yield chunk
    finally:
        if nxt is not None and not nxt.done():
            nxt.cancel()
        SSE_CLIENTS.dec()


def route_label(scope: MutableMapping[str, Any]) -> str:
    """The request's route as a template ("/v1/workflows/{wf_id}"): bounded label values, never raw ids.
    Built from the path and its parameters because nested routers keep only their own part of the path."""
    if scope.get("route") is None:
        return "unmatched"
    path = scope.get("path", "")
    for name, value in (scope.get("path_params") or {}).items():
        path = path.replace(f"/{value}", f"/{{{name}}}")
    return path


def observe_request(method: str, route: str, status: int, seconds: float) -> None:
    HTTP_REQUESTS.labels(method=method, route=route, status=str(status)).inc()
    HTTP_DURATION.labels(method=method, route=route).observe(seconds)


def job_started(job: str) -> None:
    """A background job's loop started: its series exist from now on (a job that never finishes a round still has
    a last-success time to grow old, and the first failure counts in `increase()`)."""
    JOB_FAILURES.labels(job=job).inc(0)
    JOB_LAST_SUCCESS.labels(job=job).set_to_current_time()


@contextmanager
def job_round(job: str) -> Iterator[None]:
    """One round of a background job: counted as a failure when it raises (the exception goes on to the job's own
    log line), its time kept when it finishes."""
    try:
        yield
    except Exception:
        JOB_FAILURES.labels(job=job).inc()
        raise
    JOB_LAST_SUCCESS.labels(job=job).set_to_current_time()


# ------------------------------------------------------------------------------------------ event loop ---
EVENT_LOOP_LAG = Gauge(
    "agentcanvas_event_loop_lag_seconds",
    "How late this process's event loop ran a timer at the last check; while it is late no request is answered",
)
LOOP_BLOCKED = Counter("agentcanvas_event_loop_blocked_total", "Times the event loop was blocked for 2 s or more")


class LoopLagMonitor:
    """Watches the event loop: one call that does not yield (a blocking pipe write, a child process waited for, a
    file walk) holds every request of the process, and from outside that looks like the server stopped.

    A task wakes every `interval_s` and records how late it woke (`agentcanvas_event_loop_lag_seconds`). A thread
    watches that task's heartbeat: when the loop has not run it for `blocked_s`, it logs `loop.blocked` with every
    thread's stack *while the loop is still blocked*, so the line names the call that blocks it (at most once per
    `report_every_s`). When the loop runs again, `loop.unblocked` says how long it was stuck."""

    def __init__(self, interval_s: float = 0.5, blocked_s: float = 2.0, report_every_s: float = 60.0):
        self.interval_s, self.blocked_s, self.report_every_s = interval_s, blocked_s, report_every_s
        self._beat = time.monotonic()
        self._loop_thread: int | None = None
        self._reported_at = -float("inf")
        self._stalled = False  # the watching thread reported the current stall
        self._task: asyncio.Task[None] | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        self._loop_thread = threading.get_ident()
        self._beat = time.monotonic()
        self._stop = threading.Event()  # this start's watching thread's own
        self._task = asyncio.create_task(self._tick(), name="event-loop-lag")
        threading.Thread(target=self._watch, args=(self._stop,), daemon=True, name="event-loop-watch").start()

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _tick(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            before = loop.time()
            await asyncio.sleep(self.interval_s)
            lag = max(0.0, loop.time() - before - self.interval_s)
            self._beat = time.monotonic()
            EVENT_LOOP_LAG.set(lag)
            if lag >= self.blocked_s:
                LOOP_BLOCKED.inc()
                log.warning("loop.unblocked", seconds=round(lag, 2), reported=self._stalled)
            self._stalled = False

    def _watch(self, stop: threading.Event) -> None:
        while not stop.wait(min(self.interval_s, self.blocked_s / 4)):
            quiet = time.monotonic() - self._beat - self.interval_s
            now = time.monotonic()
            if quiet < self.blocked_s or self._stalled or now - self._reported_at < self.report_every_s:
                continue
            self._stalled, self._reported_at = True, now
            log.warning("loop.blocked", seconds=round(quiet, 2), stacks=thread_stacks(self._loop_thread))


def thread_stacks(loop_thread: int | None = None, limit: int = 40) -> str:
    """Every thread's current stack (innermost `limit` frames), the event loop's first."""
    names = {t.ident: t.name for t in threading.enumerate()}
    frames = sorted(sys._current_frames().items(), key=lambda item: item[0] != loop_thread)
    out = []
    for ident, frame in frames:
        label = " (the event loop)" if ident == loop_thread else ""
        out.append(f"--- thread {names.get(ident, ident)}{label}\n" + "".join(traceback.format_stack(frame)[-limit:]))
    return "\n".join(out)


def metrics_response() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST


# ---------------------------------------------------------------------------------------------- tracing ---


def tracing_enabled() -> bool:
    return bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"))


_tracing = {"ready": False}  # one tracer provider per process (tests build several apps)


def setup_tracing(app: FastAPI, exporter: Any = None) -> bool:
    """Install the tracer provider (once per process) and instrument the app and httpx; True when tracing is on.
    Call before the app starts; the control database engine is instrumented by `trace_engine` once it exists.
    `exporter` replaces the OTLP exporter (tests pass an in-memory one); it also turns tracing on."""
    if exporter is None and not tracing_enabled():
        return False
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

    if not _tracing["ready"]:
        resource = Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "agentcanvas-api")})
        provider = TracerProvider(resource=resource)
        from agentcanvas.runtime.masking import MaskingExporter

        provider.add_span_processor(  # secret values never leave in a span (S12)
            SimpleSpanProcessor(MaskingExporter(exporter))
            if exporter
            else BatchSpanProcessor(MaskingExporter(OTLPSpanExporter()))
        )
        trace.set_tracer_provider(provider)
        HTTPXClientInstrumentor().instrument()
        _tracing["ready"] = True
    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,readyz,metrics")
    log.info("tracing.enabled", endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"))
    return True


def trace_engine(engine: Any) -> None:
    """Spans for the control database's queries (an async SQLAlchemy engine); a no-op without tracing."""
    if not _tracing["ready"]:
        return
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine, skip_dep_check=True)  # SQLAlchemy 2.1 works


def tag_current_span(**attributes: Any) -> None:
    """Add attributes (e.g. the request id) to the active span; a no-op without tracing."""
    if not _tracing["ready"]:
        return
    from opentelemetry import trace

    span = trace.get_current_span()
    for key, value in attributes.items():
        span.set_attribute(key, value)


def count_log_event(_logger: Any, _method: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """structlog processor: counts a warning or an error by its event's name (a fixed word of the code)."""
    name = event.get("event")
    if event.get("level") in ("warning", "error", "critical") and isinstance(name, str) and _EVENT.fullmatch(name):
        LOG_EVENTS.labels(level=event["level"], event=name).inc()
    return event


def add_trace_ids(_logger: Any, _method: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """structlog processor: `trace_id` / `span_id` of the active span, so log lines link to their trace."""
    if not _tracing["ready"]:
        return event
    from opentelemetry import trace

    ctx = trace.get_current_span().get_span_context()
    if ctx.is_valid:
        event.setdefault("trace_id", format(ctx.trace_id, "032x"))
        event.setdefault("span_id", format(ctx.span_id, "016x"))
    return event
