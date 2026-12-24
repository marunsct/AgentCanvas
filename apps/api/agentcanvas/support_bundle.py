"""A support bundle: what somebody helping with this server needs to know, in one archive that is safe to send.

    python -m agentcanvas.support_bundle                    # writes agentcanvas-support-<time>.zip here
    python -m agentcanvas.support_bundle --out - > b.zip    # to the output: from a container (docs: Support bundle)
    python -m agentcanvas.support_bundle --logs api.log     # with the errors of a JSON log (`-`: from the input)

Run it where the API runs, with its settings. In the archive: the doctor's checks, the settings, the versions and the
database's revision, how many runs and deliveries are in which state, what went wrong lately, and the metrics.

It works by what may go in, not by what must stay out. A setting that is a number, a switch or one of a few fixed
words is shown; any other says only whether it is set, unless `SHOWN` names it. From the database come counts, never a
row's text. From a log or an error come the event's name, the class of an exception from a known package and the lines
of our own and those packages' files; never a message. From the metrics come the labels in `LABELS`. So a new setting,
metric or log line stays out until somebody decides otherwise. The doctor's sentences are the only free text: the
settings' values, addresses, hosts and URLs are taken out of them.

It changes nothing (the doctor's blob store probe is deleted at once) and sends nothing anywhere.
"""

from __future__ import annotations

import argparse
import asyncio
import builtins
import contextlib
import importlib
import io
import json
import os
import platform
import re
import sys
import types
import zipfile
from collections import Counter
from collections.abc import Awaitable, Iterable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from functools import cache
from importlib import metadata
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin
from urllib.parse import unquote, urlsplit

import httpx
from pydantic import ValidationError
from sqlalchemy import case, func, select, text

from agentcanvas import doctor, version
from agentcanvas.settings import Settings

SECTION_S = 60.0  # how long one part may take before the bundle goes on without it
STATEMENT_MS = 10_000
_STATEMENT_TIMEOUT = text("SELECT set_config('statement_timeout', :ms, true)").bindparams(ms=str(STATEMENT_MS))
METRICS_URL = "http://127.0.0.1:8000/metrics"
MAX_ERRORS = 5000  # runs whose error is classed
MAX_EVENTS = 200  # different kinds of log lines kept
MAX_FRAMES = 12

# text settings that say nothing about whose server it is
SHOWN = {"audit_datadog_site", "blob_s3_region", "ocr", "ocr_languages", "oidc_email_claim", "oidc_scopes"}
SCHEMES = {
    "postgresql", "postgres", "postgresql+psycopg", "sqlite", "sqlite+aiosqlite", "memory", "http", "https", "file",
    "aws", "gcp", "azure", "vault",
}  # fmt: skip
# metric labels with fixed values. `deployment` and `evaluator` are an organisation's own
LABELS = {
    "channel", "commit", "destination", "direction", "event", "job", "kind", "le", "level", "method", "origin",
    "outcome", "period", "provider", "reason", "route", "scope", "share", "source", "stage", "state", "status",
    "version", "what",
    "generation", "implementation", "major", "minor", "patchlevel",  # prometheus_client's own
}  # fmt: skip
FAMILIES = ("agentcanvas_", "process_", "python_")
# packages whose exception classes and files may be named; any other may be a customer's own code
PACKAGES = {
    "agentcanvas", "aiosqlite", "alembic", "anthropic", "anyio", "asyncio", "cryptography", "deepagents", "fastapi",
    "httpcore", "httpx", "jwt", "langchain", "langchain_core", "langgraph", "mcp", "openai", "psycopg", "psycopg_pool",
    "pydantic", "pydantic_core", "sqlalchemy", "sse_starlette", "ssl", "starlette", "uvicorn",
}  # fmt: skip
# where an exception named without its package is looked for
CLASSES = ("agentcanvas.errors", "sqlalchemy.exc", "psycopg.errors", "httpx", "langgraph.errors", "asyncio", "ssl")
VERSIONS = (
    "alembic", "anthropic", "deepagents", "fastapi", "httpx", "langchain", "langchain-core", "langgraph",
    "langgraph-checkpoint-postgres", "mcp", "openai", "psycopg", "pydantic", "sqlalchemy", "starlette", "uvicorn",
)  # fmt: skip
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|DSN|DATABASE_URL|PERSISTENCE_URL|HEADERS|AUTH", re.I)
EVENT = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+")
WORD = re.compile(r"[\w.:+/{}\- ]{0,120}")
COMMON = {"agentcanvas", "postgres", "localhost", "127.0.0.1", "true", "false"}  # hiding these would only garble

README = """AgentCanvas support bundle, {when}

doctor.json        what `python -m agentcanvas.doctor` and its --security checklist say
settings.json      the settings; the text ones only as set or not
versions.json      this release, Python, the main packages, the database's version and revision
state.json         runs, queue, workers and deliveries as counts; how large the tables are
errors.json        failed runs by day and kind of error; with --logs, the log's warnings and errors by event
metrics.txt        the API's metrics (without the series that name a deployment)

No content of runs, no names, e-mail addresses, hosts, keys or passwords were put in. It is plain text: look through
it before you send it.
"""


# ------------------------------------------------------------------------------------------- what may be shown ----
def _choices(annotation: Any) -> bool:
    """A number, a switch, one of a few fixed words, or a list of those."""
    origin = get_origin(annotation)
    if origin is Literal:
        return True
    if origin in (Union, types.UnionType, list):
        return all(a is type(None) or _choices(a) for a in get_args(annotation))
    return annotation in (bool, int, float)


def shown_settings(settings: Settings) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, field in type(settings).model_fields.items():
        value = getattr(settings, name)
        if name in SHOWN or _choices(field.annotation):
            out[name] = value
        elif value is None or value in ("", [], {}):
            out[name] = "(not set)"
        elif value == field.get_default(call_default_factory=True):
            out[name] = "(default)"
        elif isinstance(value, list | dict):
            out[name] = f"({len(value)} set, hidden)"
        else:
            scheme = str(value).split(":", 1)[0].lower() if ":" in str(value) else ""
            out[name] = f"({scheme}, hidden)" if scheme in SCHEMES else "(set, hidden)"
    return out


@cache
def known_class(name: str) -> str | None:
    """An exception's class when it is Python's, ours or a known package's: a class of workspace code can carry a
    customer's name."""
    if "." in name:
        return name if re.fullmatch(r"[\w.]+", name) and name.split(".", 1)[0] in PACKAGES else None
    found = getattr(builtins, name, None)
    for module in CLASSES if found is None else ():
        with contextlib.suppress(ImportError):
            found = found or getattr(importlib.import_module(module), name, None)
    return name if isinstance(found, type) and issubclass(found, BaseException) else None


def error_kind(message: str | None) -> str:
    """The class an error's text begins with (`ValueError: …`), when it is a known one."""
    named = re.match(r"\s*([\w.]+)\s*(?::|\(|$)", message or "")
    return (known_class(named[1]) if named else None) or "other"


class Scrub:
    """Takes the settings' values, and whatever looks like an address, out of a sentence."""

    ADDRESS = re.compile(r"[\w.+%-]+@[\w-]+(?:\.[\w-]+)*")
    URL = re.compile(r"\b([a-z][a-z0-9+.-]*)://[^\s\"'<>)]*[^\s\"'<>),.;:]", re.I)
    IP = re.compile(
        r"(?<![\w.:])(?:\d{1,3}(?:\.\d{1,3}){3}|(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}"
        r"|(?=[0-9a-f:]*::)(?=:*[0-9a-f])[0-9a-f:]{3,})(?![\w.])",
        re.I,
    )
    PATH = re.compile(r"(?<![\w.:/])/(?:[\w.+-]+/)*[\w.+-]+")
    HOST = re.compile(r"(?<![\w./-])([\w-]+)(?:\.[\w-]+)*\.[a-z]{2,}(?![\w-])", re.I)
    OPAQUE = re.compile(r"(?=[\w-]*\d)(?=[\w-]*[a-z])[\w-]{24,}", re.I)

    def __init__(self, settings: Settings | None, environ: Mapping[str, str]) -> None:
        values: dict[str, str] = {}

        def hide(value: str, label: str) -> None:
            for part in {value, *_url_parts(value)}:
                if len(part) >= 4 and part.lower() not in COMMON:
                    values.setdefault(part, f"<{label}>")

        for name, field in type(settings).model_fields.items() if settings is not None else ():
            value = getattr(settings, name)
            if name in SHOWN or _choices(field.annotation) or value == field.get_default(call_default_factory=True):
                continue
            for one in value if isinstance(value, list | dict) else [value]:
                if one is not None:
                    hide(str(one), name)
        ours = {f"AGENTCANVAS_{name.upper()}" for name in Settings.model_fields} if settings is not None else set()
        for name, value in environ.items():
            if SECRET_NAME.search(name) and name not in ours:
                hide(value, name if re.fullmatch(r"[A-Z0-9_]{1,60}", name) else "secret")
        # each value becomes a word first, so that an address or a host it is part of is still seen whole
        self._values = [
            (value, "zq" + "".join(chr(97 + int(d)) for d in f"{i:04d}") + "qz", label)
            for i, (value, label) in enumerate(sorted(values.items(), key=lambda kv: len(kv[0]), reverse=True))
        ]

    def __call__(self, sentence: str) -> str:
        for value, mark, _ in self._values:
            sentence = sentence.replace(value, mark)
        sentence = self.URL.sub(lambda m: f"{m[1] if m[1].lower() in SCHEMES else 'url'}://<hidden>", sentence)
        sentence = self.ADDRESS.sub("<address>", sentence)
        sentence = self.IP.sub("<ip>", sentence)
        sentence = self.PATH.sub("<path>", sentence)
        sentence = self.HOST.sub(lambda m: m[0] if m[1] in PACKAGES else "<host>", sentence)
        sentence = self.OPAQUE.sub(lambda m: m[0] if m[0].startswith("AGENTCANVAS_") else "<hidden>", sentence)
        for _, mark, label in self._values:
            sentence = sentence.replace(mark, label)
        return sentence


def _url_parts(value: str) -> list[str]:
    if "://" not in value:
        return []
    try:
        url = urlsplit(value)
        parts = [url.netloc, url.hostname, url.username, url.password]
        if url.scheme.startswith("postgres"):
            parts.append(url.path.strip("/"))  # `database "…" does not exist`
    except ValueError:
        return []
    return [p for part in parts if part for p in (part, unquote(part))]


# --------------------------------------------------------------------------------------------------- the parts ----
async def doctor_part(settings: Settings, environ: Mapping[str, str], scrub: Scrub) -> list[dict[str, str]]:
    checks = await doctor.run_checks(settings, environ) + doctor.security_checks(settings, environ)
    out = []
    for check in checks:
        name, detail = check.name, check.detail
        if name.startswith("model "):  # a project's model: its name can be a customer's own deployment
            provider, _, model = name.removeprefix("model ").partition(":")
            detail = detail.replace(model, "<model>") if model else detail
            name = f"model of {provider}" if re.fullmatch(r"[a-z0-9_]{1,40}", provider) else "model"
        out.append(asdict(doctor.Check(name, check.status, scrub(detail))))
    return out


def versions_part() -> dict[str, Any]:
    packages: dict[str, str] = {}
    for name in VERSIONS:
        with contextlib.suppress(metadata.PackageNotFoundError):
            packages[name] = metadata.version(name)
    return {
        "agentcanvas": version.VERSION,
        "commit": version.COMMIT,
        "python": platform.python_version(),
        "system": f"{platform.system()} {platform.machine()}",
        "cpus": os.cpu_count(),
        "packages": packages,
    }


async def database_part(db: Any) -> dict[str, Any]:
    from agentcanvas.db.rls import bypasses_policies, sees_no_rows

    current, heads = await db.revisions()
    out: dict[str, Any] = {
        "kind": db.engine.dialect.name,
        "revision": sorted(current),
        "revision_of_this_release": sorted(heads),
        "role_bypasses_row_level_security": await bypasses_policies(db.engine),
        "role_sees_no_rows": await sees_no_rows(db.engine),
    }
    async with db.engine.connect() as conn:
        if db.is_postgres:
            await conn.execute(_STATEMENT_TIMEOUT)
            row = (
                await conn.execute(
                    text(
                        "SELECT current_setting('server_version_num'), current_setting('max_connections'),"
                        " (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()),"
                        " pg_database_size(current_database()),"
                        " (SELECT extversion FROM pg_extension WHERE extname = 'vector')"
                    )
                )
            ).one()
            out |= {
                "server_version_num": int(row[0]), "max_connections": int(row[1]), "connections": row[2],
                "bytes": row[3], "pgvector": row[4],
            }  # fmt: skip
        else:
            out["server_version"] = await conn.scalar(text("SELECT sqlite_version()"))
    if db.replica is not None:
        await db.replica.check()
        out["read_replica"] = {"answers": db.replica.down is None, "lag_s": db.replica.lag_s}
    return out


async def state_part(db: Any) -> dict[str, Any]:
    from agentcanvas.db import models as m
    from agentcanvas.services.dispatch import unclaimed

    now = datetime.now(UTC)

    def age(at: datetime | None) -> float | None:
        return None if at is None else round((now - at).total_seconds(), 1)

    async with db.sessionmaker() as s:
        if db.is_postgres:
            await s.execute(_STATEMENT_TIMEOUT)
        going = m.Run.status == "running"

        def count(where: Any) -> Any:
            return func.coalesce(func.sum(case((where, 1), else_=0)), 0)

        q = select(
            func.count(), count(m.Run.queued.is_(True)), count(m.Run.handover.is_(True)),
            count(m.Run.stop_requested.is_(True)), count(m.Run.heartbeat_at < now - timedelta(minutes=2)),
            func.min(m.Run.started_at), func.max(m.Run.heartbeat_at),
        ).where(going)  # fmt: skip
        n, queued, handover, stopping, silent, oldest, beat = (await s.execute(q)).one()
        waiting, waiting_since = (
            await s.execute(select(func.count(), func.min(m.Run.started_at)).where(*unclaimed()))
        ).one()
        ended = await s.execute(
            select(m.Run.status, func.count()).where(m.Run.started_at > now - timedelta(days=1)).group_by(m.Run.status)
        )
        out: dict[str, Any] = {
            "runs_going": {
                "all": n, "waiting_for_a_slot": queued, "handed_over": handover, "asked_to_stop": stopping,
                "no_heartbeat_for_2_minutes": silent, "oldest_s": age(oldest), "last_heartbeat_s": age(beat),
            },
            "runs_waiting_for_a_worker": {"all": waiting, "oldest_s": age(waiting_since)},
            "runs_of_the_last_day": {status: n for status, n in ended.all()},
        }  # fmt: skip
        out["by_status"] = {}
        for table in (
            m.InterruptTask, m.RunCallback, m.EventDelivery, m.RunNotice, m.ApprovalNotice, m.DigestNotice,
            m.ChannelReply, m.OnlineJob, m.BatchRun, m.BatchItem, m.Experiment, m.KnowledgeDocument, m.Connection,
        ):  # fmt: skip
            counts = await s.execute(select(table.status, func.count()).group_by(table.status))
            out["by_status"][table.__tablename__] = {_word(status): n for status, n in counts.all()}
        counts = await s.execute(select(m.AuditOutbox.state, func.count()).group_by(m.AuditOutbox.state))
        out["by_status"]["audit_outbox"] = {_word(state): n for state, n in counts.all()}
        if db.is_postgres:  # Postgres's own estimate: counting a large table takes minutes
            ours = set(m.Base.metadata.tables)
            sizes = await s.execute(
                text(
                    "SELECT c.relname, c.reltuples::bigint, pg_total_relation_size(c.oid) FROM pg_class c"
                    " WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace"
                )
            )
            out["tables"] = {t: {"rows": max(n, 0), "bytes": b} for t, n, b in sorted(sizes.all()) if t in ours}
    return out


async def run_errors_part(db: Any) -> dict[str, Any]:
    from agentcanvas.db.models import Run

    since = datetime.now(UTC) - timedelta(days=7)
    async with db.sessionmaker() as s:
        if db.is_postgres:
            await s.execute(_STATEMENT_TIMEOUT)
        rows = await s.execute(
            select(Run.started_at, func.substr(Run.error, 1, 200))
            .where(Run.status == "error", Run.started_at > since)
            .order_by(Run.started_at.desc())
            .limit(MAX_ERRORS)
        )
        found = Counter((at.date().isoformat(), error_kind(error)) for at, error in rows.all())
    return {
        "failed_runs_of_the_last_week": [
            {"day": day, "error": kind, "runs": n} for (day, kind), n in sorted(found.items(), reverse=True)
        ],
        "newest_counted_at_most": MAX_ERRORS,
    }


def log_part(lines: Iterable[str]) -> list[dict[str, Any]]:
    """The warnings and errors of a JSON log (AGENTCANVAS_LOG_JSON), each kind once with how often and when."""
    kinds: dict[str, dict[str, Any]] = {}
    for line in lines:
        start = line.find("{")  # `kubectl logs --prefix` and `docker compose logs` put a name in front
        if start < 0:
            continue
        try:
            entry = json.loads(line[start:])
        except ValueError:
            continue
        if not isinstance(entry, dict) or (level := entry.get("level")) not in ("warning", "error", "critical"):
            continue
        event = entry.get("event")
        if "logger" in entry:  # a library's: its event is a sentence
            root = str(entry["logger"]).split(".", 1)[0]
            kind: dict[str, Any] = {"level": level, "event": f"(from {root if root in PACKAGES else 'a library'})"}
        else:
            named = isinstance(event, str) and EVENT.fullmatch(event)
            kind = {"level": level, "event": event if named else "(unnamed)"}
        for key in ("job", "dependency", "method", "route", "status"):
            value = entry.get(key)
            if isinstance(value, int) or (isinstance(value, str) and re.fullmatch(r"[\w/{}.:-]{1,100}", value)):
                if key in ("job", "dependency") and not re.fullmatch(r"[a-z_]{1,40}", str(value)):
                    continue
                kind[key] = value
        kind |= _traceback(str(entry.get("exception") or ""))
        at = entry.get("timestamp")
        at = at if isinstance(at, str) and re.fullmatch(r"[\dT:.+Z-]{10,40}", at) else None
        key = json.dumps(kind, sort_keys=True, default=str)
        if key not in kinds and len(kinds) >= MAX_EVENTS:
            continue
        seen = kinds.setdefault(key, {**kind, "times": 0, "first": at})
        seen["times"] += 1
        seen["last"] = at or seen.get("last")
    return sorted(kinds.values(), key=lambda k: -k["times"])


def _traceback(trace: str) -> dict[str, Any]:
    """The exception's class and the frames in files whose names are not somebody's own. No source line, no message."""
    if not trace:
        return {}
    frames = [
        f"{place}:{line} {function}"
        for file, line, function in re.findall(r'^\s*File "([^"\n]+)", line (\d+), in (\S+)', trace, re.M)
        if (place := _place(file))
    ]
    last = [line for line in trace.splitlines() if re.match(r"[\w.]+(?::|$)", line)]
    return {"exception": error_kind(last[-1]) if last else "other", "frames": frames[-MAX_FRAMES:]}


def _place(file: str) -> str | None:
    path = file.replace("\\", "/")
    if "/site-packages/" in path:
        inner = path.rsplit("/site-packages/", 1)[1]
        return inner if inner.split("/", 1)[0].removesuffix(".py") in PACKAGES else None
    if "/agentcanvas/" in path:  # a project's folder can be under a folder of that name: only files this release has
        for at in [i for i in range(len(path)) if path.startswith("/agentcanvas/", i)]:
            inner = path[at + len("/agentcanvas/") :]
            if ".." not in inner and (Path(__file__).parent / inner).is_file():
                return f"agentcanvas/{inner}"
    return None


async def metrics_part(url: str, transport: httpx.AsyncBaseTransport | None = None) -> str:
    async with httpx.AsyncClient(timeout=10, transport=transport, trust_env=False) as client:
        r = await client.get(url)
    r.raise_for_status()
    return shown_metrics(r.text)


def shown_metrics(exposition: str) -> str:
    from prometheus_client.parser import text_string_to_metric_families

    out = []
    for family in text_string_to_metric_families(exposition):
        if not family.name.startswith(FAMILIES):
            continue
        for sample in family.samples:
            if set(sample.labels) <= LABELS and all(WORD.fullmatch(v) for v in sample.labels.values()):
                labels = ",".join(f'{k}="{v}"' for k, v in sample.labels.items())
                out.append(
                    f"{sample.name}{{{labels}}} {sample.value:g}" if labels else f"{sample.name} {sample.value:g}"
                )
    return "\n".join(out) + "\n"


def _word(value: Any) -> str:
    return str(value) if WORD.fullmatch(str(value)) else "other"


# -------------------------------------------------------------------------------------------------- the archive ----
async def _part(work: Awaitable[Any]) -> Any:
    """A part, or the class of what stopped it: a server that is broken is what a bundle is for."""
    try:
        async with asyncio.timeout(SECTION_S):
            return await work
    except Exception as exc:  # noqa: BLE001 - said in the bundle
        return _failed(exc)


def _failed(exc: Exception) -> dict[str, str]:
    return {"not_available": error_kind(f"{type(exc).__module__}.{type(exc).__name__}".removeprefix("builtins."))}


async def collect(
    settings: Settings,
    environ: Mapping[str, str],
    *,
    logs: Iterable[str] | None = None,
    metrics_url: str = METRICS_URL,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, str]:
    """The bundle's files: name and text."""
    from agentcanvas.db.session import Database

    versions = versions_part()
    state: Any
    errors: dict[str, Any] = {}
    try:
        try:
            db = Database(settings.database_url, 2, 0, settings.database_read_url or None)
        except Exception as exc:  # noqa: BLE001 - the replica's URL is not one, or neither is
            versions["read_replica"] = _failed(exc)
            db = Database(settings.database_url, 2, 0)
    except Exception as exc:  # noqa: BLE001 - said in the bundle
        versions["database"] = state = errors["runs"] = _failed(exc)
    else:
        try:
            versions["database"] = await _part(database_part(db))
            state = await _part(state_part(db))
            errors["runs"] = await _part(run_errors_part(db))
        finally:
            await db.dispose()
    errors["log"] = log_part(logs) if logs is not None else "not given: see --logs"
    metrics = await _part(metrics_part(metrics_url, transport))
    return _files(
        {
            "doctor.json": await _part(doctor_part(settings, environ, Scrub(settings, environ))),
            "settings.json": shown_settings(settings),
            "versions.json": versions,
            "state.json": state,
            "errors.json": errors,
            "metrics.txt": metrics,
        }
    )


def _files(parts: dict[str, Any]) -> dict[str, str]:
    readme = README.format(when=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"))
    return {"README.txt": readme} | {
        name: part if isinstance(part, str) else json.dumps(part, indent=2, default=str) + "\n"
        for name, part in parts.items()
    }


def archive(files: dict[str, str], folder: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(f"{folder}/{name}", content)
    return buffer.getvalue()


def main(argv: list[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m agentcanvas.support_bundle",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--out", help="the archive to write, or - for the output (default: a new file here)")
    parser.add_argument("--logs", help="a JSON log of the API, or - for the input; its errors go in, not its text")
    parser.add_argument("--metrics-url", default=METRICS_URL, help=f"the API's metrics (default: {METRICS_URL})")
    args = parser.parse_args(argv)
    environ = os.environ if environ is None else environ
    name = f"agentcanvas-support-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    out = args.out or f"{name}.zip"
    with contextlib.redirect_stdout(sys.stderr):  # log lines too: the output may be the archive
        try:
            settings = Settings()
        except ValidationError as exc:  # the API would not start either; the message would show the values
            wrong = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]})
            files = _files({"settings.json": {"refused": wrong}, "versions.json": versions_part()})
        else:
            with _lines(args.logs) as lines:
                files = asyncio.run(collect(settings, environ, logs=lines, metrics_url=args.metrics_url))
    data = archive(files, name)
    if out == "-":
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        return 0
    with open(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
    print(f"{out}: {', '.join(files)}. Look through it before you send it.")
    return 0


@contextlib.contextmanager
def _lines(source: str | None) -> Any:
    if source is None:
        yield None
    elif source == "-":
        yield io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
    else:
        with open(source, encoding="utf-8", errors="replace") as f:
            yield f


if __name__ == "__main__":
    sys.exit(main())
