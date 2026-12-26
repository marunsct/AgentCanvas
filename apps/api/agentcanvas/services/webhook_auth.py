"""How an inbound webhook proves who sent it (HELP-3): AgentCanvas's own signature, a secret URL, or the scheme of the
app that sends it (GitHub, Stripe, Slack, Shopify, Zendesk, Typeform, Twilio, Mailgun, SendGrid, Postmark, or any
app's HMAC), described as data in `registry/webhook_presets.json`.

Every check here is pure: it gets the delivery (raw body, headers, the address it was sent to) and the trigger's
secret, and either returns or raises `Refused`. The caller turns every refusal into the same 401, so a sender learns
nothing about why (or whether the trigger exists).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal, NamedTuple
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from pydantic import BaseModel, Field, field_validator

from agentcanvas.security import token_hash

PRESETS_FILE = Path(__file__).resolve().parents[1] / "registry" / "webhook_presets.json"
ALGORITHMS = {"sha1": hashlib.sha1, "sha256": hashlib.sha256, "sha512": hashlib.sha512}
MAX_FIELDS = 1000  # form fields read from one delivery
MAX_PARTS = 200  # parts of one multipart body (text fields and files together)


@dataclass
class Part:
    """A file sent in a multipart form: the field it was sent as, the name the sender gave it, what the sender says
    it is (never trusted: services/files.py sniffs it) and its bytes."""

    field: str
    filename: str
    content_type: str
    data: bytes


class TextField(NamedTuple):
    """A text field of a multipart form, and the character set its part names (None: it names none)."""

    name: str
    data: bytes
    charset: str | None


def decoded(data: bytes, charset: str | None) -> str:
    """Bytes as text: in `charset`, else (none, or one Python does not know) in UTF-8. Never fails."""
    try:
        return data.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


class Refused(Exception):
    """The delivery is not signed by the trigger's sender (the reason is for logs and tests, never the sender)."""


@dataclass
class Delivery:
    """What arrived: the raw body (signatures cover the exact bytes), its headers (any case) and the address the
    sender called (Twilio signs it)."""

    body: bytes
    headers: dict[str, str]
    url: str = ""
    _form: list[tuple[str, str]] | None = field(default=None, repr=False)
    _files: list[Part] | None = field(default=None, repr=False)
    _raw: dict[str, bytes] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.headers = {k.lower(): v for k, v in self.headers.items()}

    def header(self, *names: str) -> str | None:
        for name in names:
            value = self.headers.get(name.lower())
            if value is not None:
                return value
        return None

    @property
    def content_type(self) -> str:
        return (self.headers.get("content-type") or "").split(";", 1)[0].strip().lower()

    def form(self) -> list[tuple[str, str]]:
        """The body's form fields, in order (an x-www-form-urlencoded body, or a multipart form's text fields; none
        otherwise)."""
        if self._form is None:  # kept only once read: a form that cannot be is refused each time it is asked for
            fields: list[tuple[str, str]] = []
            if self.content_type == "application/x-www-form-urlencoded":
                try:
                    text = self.body.decode()
                except UnicodeDecodeError:
                    raise Refused("the form is not UTF-8") from None
                fields = parse_qsl(text, keep_blank_values=True, max_num_fields=MAX_FIELDS)
            elif self.content_type == "multipart/form-data":
                try:
                    sent, self._files = parse_multipart(self.body, self.headers.get("content-type") or "")
                except ValueError as exc:
                    raise Refused(str(exc)) from None
                fields = [(f.name, decoded(f.data, f.charset)) for f in sent]
                self._raw = {f.name: f.data for f in sent}
            self._form = fields
        return self._form

    def raw(self, name: str) -> bytes | None:
        """A multipart form's text field as its bytes, for a sender that names their character set elsewhere."""
        self.form()
        return self._raw.get(name)

    def files(self) -> list[Part]:
        """The files of a multipart form (none for any other body)."""
        self.form()
        return self._files or []


class HmacSpec(BaseModel):
    """An HMAC signature scheme: a header carries `prefix + encode(HMAC(secret, payload))`, where the payload is
    built from the raw body and, when the sender signs one, a timestamp (`{timestamp}` and `{body}` in `payload`)."""

    signature_header: list[str] = Field(default_factory=lambda: ["X-Signature"], min_length=1, max_length=4)
    algorithm: Literal["sha1", "sha256", "sha512"] = "sha256"
    encoding: Literal["hex", "base64"] = "hex"
    prefix: str = Field(default="", max_length=32)
    payload: str = Field(default="{body}", max_length=100)
    timestamp_header: str | None = Field(default=None, max_length=100)
    tolerance_s: int | None = Field(default=None, ge=1, le=7 * 86400)
    format: Literal["plain", "kv"] = "plain"  # kv: `t=…,v1=…` in one header (Stripe)
    timestamp_key: str = "t"
    signature_key: str = "v1"

    @field_validator("payload")
    @classmethod
    def _has_body(cls, v: str) -> str:
        if "{body}" not in v:
            raise ValueError("the signed payload must include {body}")
        rest = v.replace("{body}", "").replace("{timestamp}", "")
        if "{" in rest or "}" in rest:
            raise ValueError("the signed payload may use only {timestamp} and {body}")
        return v

    @field_validator("signature_header")
    @classmethod
    def _names(cls, v: list[str]) -> list[str]:
        for name in v:
            if not name or len(name) > 100 or not all(c.isalnum() or c in "-_" for c in name):
                raise ValueError(f"'{name}' is not a header name")
        return v


class Preset(BaseModel):
    """One app's webhook scheme (a `registry/webhook_presets.json` entry)."""

    id: str
    label: str
    scheme: Literal["hmac", "twilio", "mailgun", "ecdsa", "basic"]
    secret: Literal["generated", "vendor"]
    secret_label: str = "Secret"
    setup: str = ""
    docs: str = ""
    configurable: bool = False  # generic: the trigger's own `hmac` settings replace these
    challenge: Literal["slack"] | None = None
    form_json_field: str | None = None  # a form field that carries the event as JSON (Slack interactivity)
    dedup_header: list[str] = Field(default_factory=list)
    dedup_field: str | None = None  # a dotted path into the body
    dedup_window_s: int = 600
    # what the app takes for "received": most take any 2xx, some only 200, and an app that got no answer sends the
    # delivery again until it gets one, so a repeat is answered as received too (conflict: 409, for a caller's own code)
    received_status: Literal[200, 202] = 202
    repeats: Literal["received", "conflict"] = "received"
    # hmac / ecdsa
    signature_header: list[str] = Field(default_factory=list)
    algorithm: Literal["sha1", "sha256", "sha512"] = "sha256"
    encoding: Literal["hex", "base64"] = "hex"
    prefix: str = ""
    payload: str = "{body}"
    timestamp_header: str | None = None
    tolerance_s: int | None = None
    format: Literal["plain", "kv"] = "plain"
    timestamp_key: str = "t"
    signature_key: str = "v1"

    def hmac_spec(self, own: dict[str, Any] | None = None) -> HmacSpec:
        if self.configurable and own:
            return HmacSpec.model_validate(own)
        return HmacSpec.model_validate(self.model_dump(include=set(HmacSpec.model_fields)))


@cache
def presets() -> dict[str, Preset]:
    data = json.loads(PRESETS_FILE.read_text())["presets"]
    return {key: Preset.model_validate({"id": key, **value}) for key, value in data.items()}


def preset(key: str) -> Preset:
    found = presets().get(key)
    if found is None:
        raise ValueError(f"'{key}' is not a webhook preset: use one of {', '.join(presets())}")
    return found


# ------------------------------------------------------------------------------------------------ checks ----
def same(expected: str | bytes, sent: str | bytes) -> bool:
    """Constant-time comparison of text that may hold any byte (`compare_digest` on `str` takes ASCII only)."""
    a = expected.encode() if isinstance(expected, str) else expected
    b = sent.encode(errors="replace") if isinstance(sent, str) else sent
    return hmac.compare_digest(a, b)


def digest(secret: str, message: bytes, algorithm: str, encoding: str) -> str:
    mac = hmac.new(secret.encode(), message, ALGORITHMS[algorithm]).digest()
    return mac.hex() if encoding == "hex" else base64.b64encode(mac).decode()


def timestamp_of(value: str) -> float:
    """Unix seconds (`1531420618`, or milliseconds) or an ISO 8601 time (`2021-03-25T05:09:27Z`, Zendesk's)."""
    value = value.strip()
    try:
        n = float(value)
    except ValueError:
        try:
            t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise Refused("the timestamp is not a time") from None
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp()
    if not math.isfinite(n):  # "nan" is as old as any time
        raise Refused("the timestamp is not a time")
    return n / 1000 if n > 1e11 else n


def _fresh(ts: str | None, tolerance: int | None, now: float) -> None:
    if tolerance is None:
        return
    if ts is None:
        raise Refused("no timestamp")
    if abs(now - timestamp_of(ts)) > tolerance:
        raise Refused("stale")


def check_hmac(spec: HmacSpec, secret: str, d: Delivery, now: float) -> None:
    header = d.header(*spec.signature_header)
    if not header:
        raise Refused("no signature header")
    if spec.format == "kv":  # t=1492774577,v1=5257a869…,v1=…: any v1 may match (a secret being rolled signs twice)
        pairs = [p.split("=", 1) for p in header.split(",") if "=" in p]
        timestamps = [v.strip() for k, v in pairs if k.strip() == spec.timestamp_key]
        sent = [v.strip() for k, v in pairs if k.strip() == spec.signature_key]
        ts = timestamps[0] if len(timestamps) == 1 else None
        if ts is None or not sent:
            raise Refused("malformed signature header")
    else:
        ts = d.header(spec.timestamp_header) if spec.timestamp_header else None
        if spec.timestamp_header and ts is None:
            raise Refused("no timestamp header")
        sent = [header.strip()]
    if "{timestamp}" in spec.payload and ts is None:
        raise Refused("no timestamp")
    _fresh(ts, spec.tolerance_s, now)
    head, _, tail = spec.payload.partition("{body}")
    message = head.replace("{timestamp}", ts or "").encode() + d.body + tail.replace("{timestamp}", ts or "").encode()
    expected = spec.prefix + digest(secret, message, spec.algorithm, spec.encoding)
    if not any(same(expected, s) for s in sent):
        raise Refused("signature mismatch")


def twilio_urls(url: str) -> list[str]:
    """The address as Twilio may have signed it: with and without the default port (Twilio's own libraries try both)."""
    parts = urlsplit(url)
    default = {"https": 443, "http": 80}.get(parts.scheme)
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    bare = urlunsplit(parts._replace(netloc=host))
    ported = urlunsplit(parts._replace(netloc=f"{host}:{parts.port or default}")) if default else url
    return list(dict.fromkeys([url, bare, ported]))


def twilio_signature(token: str, url: str, params: list[tuple[str, str]], algorithm: str = "sha1") -> str:
    """Twilio's `X-Twilio-Signature`: the URL, then each POST field's name and value sorted by name, HMAC'd, base64."""
    message = url + "".join(k + v for k, v in sorted(params, key=lambda kv: kv[0]))
    return digest(token, message.encode(), algorithm, "base64")


def check_twilio(p: Preset, token: str, d: Delivery) -> None:
    sent = d.header(*p.signature_header)
    if not sent:
        raise Refused("no signature header")
    params = d.form() if d.content_type == "application/x-www-form-urlencoded" else []
    if d.content_type == "application/json":  # JSON bodies: the URL carries bodySHA256, which the signature covers
        query = dict(parse_qsl(urlsplit(d.url).query))
        if not same(hashlib.sha256(d.body).hexdigest(), query.get("bodySHA256", "")):
            raise Refused("body hash mismatch")
    elif d.body and d.content_type != "application/x-www-form-urlencoded":  # Twilio sends no other, and signs no other
        raise Refused("the signature does not cover this body")
    if not any(same(twilio_signature(token, u, params, p.algorithm), sent.strip()) for u in twilio_urls(d.url)):
        raise Refused("signature mismatch")


def check_mailgun(p: Preset, key: str, d: Delivery, now: float) -> str:
    """Mailgun signs `timestamp + token` (hex HMAC-SHA256 with the webhook signing key): inside a `signature` object
    of an event webhook's JSON, or as form fields of a route's post. Returns the token (each delivery's own)."""
    if d.content_type == "application/json":
        try:
            sig = read_json(d.body).get("signature") or {}
        except (ValueError, AttributeError):
            raise Refused("not JSON") from None
    else:
        sig = dict(d.form())
    if not isinstance(sig, dict):
        raise Refused("no signature")
    ts, token, sent = (str(sig.get(k) or "") for k in ("timestamp", "token", "signature"))
    if not (ts and token and sent):
        raise Refused("no signature")
    _fresh(ts, p.tolerance_s, now)
    if not same(digest(key, (ts + token).encode(), p.algorithm, "hex"), sent):
        raise Refused("signature mismatch")
    return token


def load_public_key(text: str) -> Any:
    """An ECDSA public key as SendGrid shows it (base64 of the DER key) or as PEM; ValueError for anything else."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_der_public_key, load_pem_public_key

    text = text.strip()
    try:
        key = (
            load_pem_public_key(text.encode())
            if text.startswith("-----BEGIN")
            else load_der_public_key(base64.b64decode(text, validate=True))
        )
    except (ValueError, binascii.Error, TypeError):
        raise ValueError("not a public key: paste the verification key as shown (base64) or as PEM") from None
    if not isinstance(key, ec.EllipticCurvePublicKey):
        raise ValueError("not an elliptic-curve (ECDSA) public key")
    return key


def check_ecdsa(p: Preset, public_key: str, d: Delivery, now: float) -> None:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec

    sent = d.header(*p.signature_header)
    ts = d.header(p.timestamp_header) if p.timestamp_header else None
    if not sent or ts is None:
        raise Refused("no signature or timestamp header")
    _fresh(ts, p.tolerance_s, now)
    head, _, tail = p.payload.partition("{body}")
    message = head.replace("{timestamp}", ts).encode() + d.body + tail.replace("{timestamp}", ts).encode()
    try:
        signature = base64.b64decode(sent.strip(), validate=True)
        load_public_key(public_key).verify(signature, message, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, binascii.Error):
        raise Refused("signature mismatch") from None


def basic_password(d: Delivery) -> str:
    """The password of a delivery's `Authorization: Basic` header (Postmark puts it in the URL it calls)."""
    scheme, _, value = (d.header("authorization") or "").partition(" ")
    if scheme.lower() != "basic":
        raise Refused("no basic credentials")
    try:
        _, _, password = base64.b64decode(value.strip(), validate=True).decode().partition(":")
    except ValueError:  # not base64, not UTF-8, or not even ASCII
        raise Refused("malformed basic credentials") from None
    return password


def check(p: Preset, secret: str, d: Delivery, now: float, own_hmac: dict[str, Any] | None = None) -> str | None:
    """Check a delivery against a preset's scheme; returns a delivery id the scheme itself carries (Mailgun's token),
    if any. `secret` is the trigger's (a password's hash for `basic`)."""
    if p.scheme == "hmac":
        check_hmac(p.hmac_spec(own_hmac), secret, d, now)
    elif p.scheme == "twilio":
        check_twilio(p, secret, d)
    elif p.scheme == "mailgun":
        return check_mailgun(p, secret, d, now)
    elif p.scheme == "ecdsa":
        check_ecdsa(p, secret, d, now)
    elif p.scheme == "basic":
        if not same(secret, hash_token(basic_password(d))):
            raise Refused("wrong password")
    return None


# how a secret URL's token (or a Basic password) is kept: its SHA-256, so the database never holds it (the
# hashed-token convention, security/token_hash.py)
hash_token = token_hash.hash_token


# ------------------------------------------------------------------------------------------------ bodies ----
def read_json(raw: bytes | str) -> Any:
    """A JSON body ({} for an empty one); ValueError when it is not one, or nests deeper than can be read."""
    try:
        return json.loads(raw or "{}")
    except RecursionError:
        raise ValueError("the JSON is nested too deeply") from None


def parse_body(d: Delivery, form_json_field: str | None = None) -> Any:
    """The delivery's body as data: JSON, or a form's fields (`a=1&b=2` → {"a": "1", "b": "2"}; a name sent more
    than once → a list). A multipart form's files are described (file name, type, size), not carried. ValueError
    when it is none of these."""
    raw = d.body.strip()
    if d.content_type in ("application/x-www-form-urlencoded", "multipart/form-data"):
        try:
            out = _grouped(d.form())
        except Refused as exc:
            raise ValueError(str(exc)) from None
        for f in d.files():  # the trigger that takes files reads them itself (services/mail_in.py)
            described = {"filename": f.filename, "content_type": f.content_type, "size": len(f.data)}
            out[f.field] = [*_listed(out[f.field]), described] if f.field in out else described
        if form_json_field and isinstance(out.get(form_json_field), str):
            try:
                out[form_json_field] = read_json(out[form_json_field])
            except ValueError:
                pass  # left as the text it is
        return out
    if d.content_type.startswith("multipart/"):
        raise ValueError("only multipart/form-data is accepted: send JSON, a URL-encoded form or a multipart form")
    return read_json(raw)


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _grouped(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        out[k] = [*_listed(out[k]), v] if k in out else v
    return out


def parse_multipart(body: bytes, content_type: str) -> tuple[list[TextField], list[Part]]:
    """A multipart/form-data body's text fields (in order) and files. ValueError when it is not one (no boundary, no
    parts, more than `MAX_PARTS`). Read with the standard library's MIME parser: a form is a MIME multipart."""
    from email import policy
    from email.parser import BytesParser

    if "boundary=" not in content_type.lower():
        raise ValueError("a multipart body needs a boundary")
    head = b"Content-Type: " + content_type.encode("latin-1", errors="replace") + b"\r\n\r\n"
    msg = BytesParser(policy=policy.HTTP).parsebytes(head + body)
    if not msg.is_multipart():
        raise ValueError("not a multipart body")
    parts = list(msg.iter_parts())
    if not any(p.get_param("name", header="content-disposition") for p in parts):
        raise ValueError("the multipart body has no form fields")
    if len(parts) > MAX_PARTS:
        raise ValueError(f"a multipart body has at most {MAX_PARTS} parts")
    fields: list[TextField] = []
    files: list[Part] = []
    for part in parts:
        name = part.get_param("name", header="content-disposition")
        if not isinstance(name, str) or not name:
            continue  # not a form field
        data = part.get_payload(decode=True)
        data = data if isinstance(data, bytes) else b""
        filename = part.get_filename()
        if filename is not None:
            files.append(Part(name, filename, part.get_content_type(), data))
        else:
            fields.append(TextField(name, data, part.get_content_charset()))
    return fields, files


def at_path(value: Any, path: str) -> Any:
    """`a.b.0.c` into nested dicts and lists; None when any step is missing."""
    for step in path.split("."):
        if isinstance(value, dict):
            value = value.get(step)
        elif isinstance(value, list) and step.isdecimal() and int(step) < len(value):
            value = value[int(step)]
        else:
            return None
    return value
