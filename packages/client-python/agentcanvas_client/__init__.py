"""A Python client for the AgentCanvas API (DEV-6a): generated from packages/ir-schema/openapi.json, with the API's
conventions (credentials, retries with idempotency keys, rate limits, problem documents, pages, server-sent events)
done once in `_runtime.py`. See the package's README."""

from . import models
from ._runtime import ApiError, AsyncEventStream, Event, EventStream, RateLimit, Retry
from ._version import OPERATIONS, SCHEMAS, __version__
from .client import AsyncClient, Client
from .webhooks import WebhookError, verify_webhook

__all__ = [
    "OPERATIONS",
    "SCHEMAS",
    "ApiError",
    "AsyncClient",
    "AsyncEventStream",
    "Client",
    "Event",
    "EventStream",
    "RateLimit",
    "Retry",
    "WebhookError",
    "__version__",
    "models",
    "verify_webhook",
]
