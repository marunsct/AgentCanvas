"""Structured logging (structlog). Bind request_id / workflow_id / thread_id / run_id as context."""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog


class _JsonLines(logging.StreamHandler):
    """The handler `configure_logging(json=True)` puts on the root logger (found again by its class)."""


# paths that carry a capability (the hashed-token convention, security/token_hash.py): a webhook's secret address
# (`/v1/hooks/{id}/{token}`), a share link (`/s/{token}`, `/v1/share/{token}/…`), an export's download link
# (`/v1/exports/{token}`), a form's page (`/f/{token}`, `/v1/forms/{token}`) and a run's summary (`/r/{token}`,
# `/v1/run-summaries/{token}`, `/v1/me/run-summaries/{token}`)
_CAPABILITY_PATH = re.compile(
    r"(/v1/hooks/[^/?#\s\"]+/|/s/(?=sh_)|/f/(?=fm_)|/r/(?=rsum_)|/v1/share/|/v1/exports/|/v1/forms/|/run-summaries/)"
    r"[^/?#\s\"]+"
)


def redact_path(text: str) -> str:
    """A path (or a log line holding one) without the secret a webhook's secret address, a share link, an export's
    download link or a form's link carries."""
    return _CAPABILITY_PATH.sub(r"\1***", text)


class RedactPaths(logging.Filter):
    """Takes the token out of webhook secret addresses in uvicorn's access lines (`"POST /v1/hooks/trg_1/*** …"`):
    the address is the credential, and access logs are kept and shipped where credentials must not be."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(redact_path(a) if isinstance(a, str) else a for a in record.args)
        if isinstance(record.msg, str):
            record.msg = redact_path(record.msg)
        return True


# one list for the life of the process, changed in place: a logger that has logged keeps the list it first saw
# (`cache_logger_on_first_use`), so with a new list per call it would go on logging as configured before
_PROCESSORS: list[structlog.types.Processor] = []


def configure_logging(json: bool = False, level: int = logging.INFO) -> None:
    from agentcanvas.observability import add_trace_ids, count_log_event

    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactPaths) for f in access.filters):
        access.addFilter(RedactPaths())

    shared: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        add_trace_ids,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    # Tracebacks are plain text in both forms, made before the secrets are masked. The console renderer's own (rich)
    # prints every frame's local variables: they can hold keys and people's data, and formatting them blocked the
    # event loop for minutes when a large object was among them.
    processors = [*shared, count_log_event, structlog.processors.format_exc_info, hide_secret_values]
    console = structlog.dev.ConsoleRenderer(exception_formatter=structlog.dev.plain_traceback)
    processors.append(structlog.processors.JSONRenderer() if json else console)
    _PROCESSORS[:] = processors
    structlog.configure(
        processors=_PROCESSORS,
        wrapper_class=structlog.make_filtering_bound_logger(level),
        cache_logger_on_first_use=True,
    )
    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if not isinstance(h, _JsonLines)]
    if not json:
        return
    # uvicorn (access lines, a crash outside the app) and libraries log through the standard library: without this
    # their lines are plain text, without the request id, and a traceback there keeps secrets in clear. Levels stay
    # as they are (uvicorn's own at --log-level, other libraries at warning).
    handler = _JsonLines(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=[*shared, structlog.stdlib.add_logger_name],
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                hide_secret_values,
                structlog.processors.JSONRenderer(),
            ],
        )
    )
    root.addHandler(handler)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        server = logging.getLogger(name)
        server.handlers, server.propagate = [], True


def hide_secret_values(_logger: Any, _method: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """Mask project secret values (6+ characters) in log fields and tracebacks (S12): an exception message can
    echo a header or a URL that holds one."""
    from agentcanvas.services import projects

    registry = projects.CURRENT
    hidden = [v for vals in (registry.secrets.values() if registry else ()) for v in vals.values() if len(v) >= 6]
    if registry is not None:  # each environment's own values too (DEV-2); a log line must never be lost to this
        own = (getattr(registry, "environment_secrets", None) or {}).values()
        hidden += [v for by_env in own for vals in by_env.values() for v in vals.values() if len(v) >= 6]
    if not hidden:
        return event
    for key, value in event.items():
        if isinstance(value, str) and any(v in value for v in hidden):
            masked = value
            for v in sorted(hidden, key=len, reverse=True):
                masked = masked.replace(v, "***")
            event[key] = masked
    return event


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
