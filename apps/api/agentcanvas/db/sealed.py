"""Column types that keep run content encrypted at rest (SEC-8; the policy is in security/run_content.py).

`SealedJson` is a JSON column (JSONB on Postgres) and `SealedText` a text column whose value is encrypted with the
data key of the organisation it belongs to before it is written, when that organisation's run content is encrypted:

- JSON: `{"$enc": "g1", "org": "<organisation id>", "ct": "<AES-256-GCM ciphertext of the value's JSON>"}`;
- text: `$enc:g1:` followed by the same object, as JSON.

Reading undoes it with the organisation the envelope names, so rows written before (plain JSON, plain text) and rows
of an organisation that switched it off later stay readable, and a value already sealed (copied from another row) is
kept as it is. SQL NULL stays NULL, so `IS NULL` filters keep working; nothing else of a sealed column can be filtered
or searched in SQL.

Which organisation a value belongs to is `CONTENT_ORG`, set where the organisation becomes known: a request's
(`db/rls.py` `scope`), a run's (`runtime/runner.py`), a job's (`run_content.as_org`). The types are synchronous and
never wait for a key service: they use the keys `run_content` keeps unwrapped in memory and fail closed
(`KeyUnavailable`, 503) when the key is not at hand or was revoked, never writing plain text in its place when the
organisation encrypts.
"""

from __future__ import annotations

import json
from contextvars import ContextVar
from typing import Any, Protocol

from sqlalchemy import JSON, Dialect, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator, TypeEngine

CONTENT_ORG: ContextVar[str | None] = ContextVar("agentcanvas_content_org", default=None)
MARK = "$enc"
VERSION = "g1"
TEXT_PREFIX = f"{MARK}:{VERSION}:"


class Sealer(Protocol):
    """What the column types need (security/run_content.py `Policy`)."""

    def seals(self, org_id: str | None) -> bool: ...
    def encrypt(self, org_id: str, data: bytes) -> str: ...
    def decrypt(self, org_id: str, token: str) -> bytes: ...
    def unknown_org(self, column: str) -> None: ...


_sealer: Sealer | None = None


def install(sealer: Sealer | None) -> None:
    """Set (or clear, None) the policy the column types use: run_content.configure does."""
    global _sealer  # noqa: PLW0603 - one policy per process, chosen by the server
    _sealer = sealer


def installed() -> Sealer | None:
    return _sealer


def is_envelope(value: Any) -> bool:
    return isinstance(value, dict) and value.get(MARK) == VERSION and isinstance(value.get("ct"), str)


def is_sealed_text(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(TEXT_PREFIX)


def _org_for(column: str) -> str | None:
    """The organisation a value is written for, or None to keep it plain (nobody encrypts, or nobody knows whose)."""
    org = CONTENT_ORG.get()
    sealer = _sealer
    if sealer is None:
        return None
    if org is None:
        sealer.unknown_org(column)  # raises when every organisation encrypts: never plain text instead
        return None
    return org if sealer.seals(org) else None


def seal_json(value: Any, column: str = "?") -> Any:
    """`value` as it is stored: an envelope when its organisation encrypts, else itself."""
    if value is None or is_envelope(value):
        return value
    org = _org_for(column)
    if org is None:
        return value
    assert _sealer is not None
    data = json.dumps(value, separators=(",", ":"), default=str).encode()
    return {MARK: VERSION, "org": org, "ct": _sealer.encrypt(org, data)}


def open_json(value: Any) -> Any:
    """A stored value as it was written: an envelope decrypted (KeyUnavailable when its key cannot be had)."""
    if not is_envelope(value):
        return value
    return json.loads(_need().decrypt(str(value["org"]), value["ct"]))


def seal_text(value: str | None, column: str = "?") -> str | None:
    if value is None or is_sealed_text(value):
        return value
    org = _org_for(column)
    if org is None:
        return value
    assert _sealer is not None
    box = {"org": org, "ct": _sealer.encrypt(org, value.encode())}
    return TEXT_PREFIX + json.dumps(box, separators=(",", ":"))


def open_text(value: str | None) -> str | None:
    if not is_sealed_text(value):
        return value
    assert value is not None
    box = json.loads(value[len(TEXT_PREFIX) :])
    return _need().decrypt(str(box["org"]), str(box["ct"])).decode()


def _need() -> Sealer:
    if _sealer is None:
        from agentcanvas.security.kms import KeyUnavailable

        raise KeyUnavailable("run content is encrypted, and this process has no keyring to read it")
    return _sealer


class SealedJson(TypeDecorator[Any]):
    """A JSON column whose value is run content (see the module's doc)."""

    impl = JSON(none_as_null=True)
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(JSONB(none_as_null=True))
        return dialect.type_descriptor(JSON(none_as_null=True))

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        return seal_json(value, "json")

    def process_result_value(self, value: Any, dialect: Dialect) -> Any:
        return open_json(value)


class SealedText(TypeDecorator[str]):
    """A text column whose value is run content (see the module's doc)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Dialect) -> str | None:
        return seal_text(value, "text")

    def process_result_value(self, value: str | None, dialect: Dialect) -> str | None:
        return open_text(value)
