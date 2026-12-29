"""Domain exceptions. The API layer maps them to RFC 9457 problem+json (ADR 0009)."""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    status = 400
    title = "Bad request"
    type_ = "about:blank"
    # the message (its key in i18n/messages) a caller outside the organisation gets in place of the detail and the
    # extra fields, when those say more than such a caller should know (agentcanvas/outside.py)
    outside: str | None = None
    to_member = False  # raised for a member of the organisation before the request is known to be theirs

    def __init__(self, detail: str, **extra: Any):
        super().__init__(detail)
        self.detail = detail
        self.extra = extra


class NotFound(DomainError):
    status, title, type_ = 404, "Not found", "https://agentcanvas.dev/errors/not-found"


class Conflict(DomainError):
    status, title, type_ = 409, "Conflict", "https://agentcanvas.dev/errors/conflict"


class PreconditionRequired(DomainError):
    status, title, type_ = 428, "Precondition required", "https://agentcanvas.dev/errors/precondition-required"


class InvalidInput(DomainError):
    status, title, type_ = 422, "Invalid input", "https://agentcanvas.dev/errors/invalid"


class WorkflowHasErrors(DomainError):
    status, title, type_ = 422, "Workflow has errors", "https://agentcanvas.dev/errors/validation"
    outside = "outside.policy"  # the errors name its steps and fields


class Unauthorized(DomainError):
    status, title, type_ = 401, "Unauthorized", "https://agentcanvas.dev/errors/unauthorized"


class Forbidden(DomainError):
    status, title, type_ = 403, "Forbidden", "https://agentcanvas.dev/errors/forbidden"


class Unavailable(DomainError):
    status, title, type_ = 503, "Unavailable", "https://agentcanvas.dev/errors/unavailable"


class TooManyRequests(DomainError):
    status, title, type_ = 429, "Too many requests", "https://agentcanvas.dev/errors/rate-limited"


class SpendingCapReached(TooManyRequests):
    title, type_ = "Spending cap reached", "https://agentcanvas.dev/errors/spending-cap"
    outside = "outside.spending"


class UpstreamError(DomainError):
    status, title, type_ = 502, "Upstream error", "https://agentcanvas.dev/errors/upstream"
