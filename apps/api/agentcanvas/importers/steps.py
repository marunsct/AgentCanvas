"""What the importers share to turn another builder's app steps, web requests and triggers into ours: a reference to a
value of the run (`Ref`), JSON written as a template that stays JSON whatever the values hold (`json_text`), the
`action.http` step of a web request (`http_config`), and the credentials that must not come along (`scrub`,
`names_secret`, `without_secrets`). A file never brings a credential: what looks like one is left out, and the report
says where, never what.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

LEFT_OUT = "[left out: a key]"
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
_TAG = re.compile(r"\{\{.*?\}\}", re.S)  # an expression in a finished template
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SAFE_KEY = re.compile(r"^[^'\"\\{}%#\x00-\x1f]{1,200}$")  # what a path in a template or a rule may name
_WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_SECRET_WORDS = {"auth", "authorization", "token", "secret", "password", "passwd", "pwd", "passphrase", "cookie",
                 "credential", "credentials", "signature", "apikey", "key", "bearer", "jwt", "sig"}  # fmt: skip
_SCHEME = re.compile(r"^\s*(?:bearer|basic|digest|token|apikey|api-key)\s*:?\s*", re.I)
_BEARER = re.compile(r"\b(bearer|basic)\s+[A-Za-z0-9+/_.=~-]{16,}", re.I)
_JSON_PAIR = re.compile(r'"((?:[^"\\]|\\.){1,100})"(\s*:\s*)"((?:[^"\\]|\\.)*)"')


# ---- credentials ----
def names_secret(name: Any) -> bool:
    """Whether a header, parameter or field is named like a credential (`X-Api-Key`, `access_token`, `apiKey`)."""
    text = str(name or "")
    words = {w.lower() for w in _WORDS.findall(text)}
    return bool(words & _SECRET_WORDS) or text.lower().replace("-", "").replace("_", "").endswith("apikey")


def written_out(value: Any) -> bool:
    """Whether a finished template holds text of its own besides expressions and the name of a sign-in scheme."""
    return bool(_SCHEME.sub("", _TAG.sub("", str(value or ""))).strip())


def scrub(text: str) -> str:
    """`text` without the keys and tokens that are recognisable as such (`sk-…`, `xoxb-…`, `Bearer …`)."""
    from agentcanvas.validation.analysis import SECRET_PATTERNS

    for pattern in SECRET_PATTERNS:
        text = pattern.sub(LEFT_OUT, text)
    return _BEARER.sub(lambda m: f"{m.group(1)} {LEFT_OUT}", text)


def without_secrets(value: Any) -> Any:
    """`scrub` over every text of a document (the finished workflow, its triggers, the report)."""
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, dict):
        return {k: without_secrets(v) for k, v in value.items()}
    return [without_secrets(v) for v in value] if isinstance(value, list) else value


def clean_url(url: str) -> tuple[str, bool]:
    """A web address without a user name, a password, or parameters that hold a written-out credential, and whether
    anything was left out."""
    try:
        parts = urlsplit(url)
        rows = parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        return url, False
    netloc = parts.netloc.rpartition("@")[2] if "@" in _TAG.sub("", parts.netloc) else parts.netloc
    kept = [(k, v) for k, v in rows if not (names_secret(k) and written_out(v))]
    if netloc == parts.netloc and len(kept) == len(rows):
        return url, False
    # expressions stay as written; the rest is encoded again
    tags: list[str] = []

    def aside(m: re.Match[str]) -> str:
        tags.append(m.group(0))
        return f"zzacexpr{len(tags) - 1}zz"

    query = urlencode([(k, _TAG.sub(aside, v)) for k, v in kept], quote_via=quote)
    query = re.sub(r"zzacexpr(\d+)zz", lambda m: tags[int(m.group(1))], query)
    return urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment)), True


# ---- values of the run ----
def steps_path(path: Iterable[str | int]) -> str:
    """`.a["b c"][0]`: a path as a template and a rule write it. A name dicts have a method for (`items`) goes in
    brackets: Jinja would read the method."""
    out = ""
    for step in path:
        if isinstance(step, int):
            out += f"[{step}]"
        else:
            out += f".{step}" if _IDENT.match(step) and not hasattr(dict, step) else f'["{step}"]'
    return out


def usable_path(path: Iterable[str | int]) -> bool:
    return all((isinstance(s, int) and 0 <= s < 10_000) or (isinstance(s, str) and _SAFE_KEY.match(s)) for s in path)


@dataclass(frozen=True)
class Ref:
    """A value of the run: a field, and the way into it. `loose`: a dry run or a saved test only previews what sends
    something, so the answer is then not there; the template gives nothing instead of stopping the run, and a rule
    first checks `guard` (by default that the first step of the way is there)."""

    channel: str
    path: tuple[str | int, ...] = ()
    loose: bool = False
    guard: str = ""

    def expression(self) -> str:
        """As a template reads it, without its `{{ }}`."""
        base = f"state.{self.channel}"
        if not self.loose or not self.path:
            return base + steps_path(self.path)
        for step in self.path[:-1]:
            base = f"({base}{steps_path([step])} | default({{}}, true))"
        return f"{base}{steps_path(self.path[-1:])} | default('')"

    def template(self) -> str:
        return "{{ " + self.expression() + " }}"

    def rule(self) -> tuple[str, str]:
        """(as a rule reads it, what must hold first: "" or `… && `)."""
        whole = f"state.{self.channel}{steps_path(self.path)}"
        if not self.loose or not self.path:
            return whole, ""
        named = isinstance(self.path[0], str) and _IDENT.match(self.path[0])
        guard = self.guard or (f"has(state.{self.channel}.{self.path[0]})" if named else "")
        return whole, f"{guard} && " if guard else ""


# ---- JSON as a template ----
def json_text(template: str) -> str:
    """JSON written as a template (`{"a": "Hi {{ state.x }}", "n": {{ state.y }}}`) so that it is JSON whatever the
    values hold: an expression inside quotes is escaped as text, one outside them is written as JSON."""
    out: list[str] = []
    quoted, pos = False, 0
    for m in _TAG.finditer(template):
        quoted = _scan(template[pos : m.start()], quoted, out)
        inner = m.group(0)[2:-2].strip()
        if quoted:
            out.append("{{ (" + inner + " | string | tojson)[1:-1] }}")
        elif inner.endswith("| tojson"):
            out.append(m.group(0))
        else:
            out.append("{{ (" + inner + ") | tojson }}")
        pos = m.end()
    _scan(template[pos:], quoted, out)
    return "".join(out)


def _scan(text: str, quoted: bool, out: list[str]) -> bool:
    out.append(text)
    escaped = False
    for ch in text:
        if escaped:
            escaped = False
        elif ch == "\\" and quoted:
            escaped = True
        elif ch == '"':
            quoted = not quoted
    return quoted


def json_string(template: str) -> str:
    """One template as a JSON text."""
    out, pos = "", 0
    for m in _TAG.finditer(template):
        out += json.dumps(template[pos : m.start()], ensure_ascii=False)[1:-1]
        out += "{{ (" + m.group(0)[2:-2].strip() + " | string | tojson)[1:-1] }}"
        pos = m.end()
    return f'"{out}{json.dumps(template[pos:], ensure_ascii=False)[1:-1]}"'


def json_list(items: Iterable[str]) -> str:
    return "[" + ", ".join(json_string(i) for i in items) + "]"


def json_object(items: dict[str, str]) -> str:
    from agentcanvas.importers import jinja_text

    return "{" + ", ".join(f"{jinja_text(json.dumps(k, ensure_ascii=False))}: {json_string(v)}"
                           for k, v in items.items()) + "}"  # fmt: skip


def split_list(template: str) -> list[str]:
    """`a@x.com, {{ state.b }}` as its parts: a comma or semicolon inside an expression does not split."""
    parts, last, pos = [], "", 0
    for m in _TAG.finditer(template):
        head, *rest = re.split(r"[,;\n]", template[pos : m.start()])
        last += head
        for r in rest:
            parts.append(last)
            last = r
        last += m.group(0)
        pos = m.end()
    head, *rest = re.split(r"[,;\n]", template[pos:])
    parts.append(last + head)
    parts += rest
    return [p.strip() for p in parts if p.strip()]


# ---- a web request ----
@dataclass
class Request:
    """A web request as its builder had it, its texts already templates."""

    method: str
    url: str
    query: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    body: dict[str, str] = field(default_factory=dict)
    raw: str = ""  # the whole body, instead of `body`
    kind: str = "none"  # json, form, text or none


def http_config(req: Request, output: str, note: Callable[[str], None]) -> dict[str, Any] | str:
    """The settings of an `action.http` step, or why there can be none. Credentials stay behind, each named (never
    its value) in a note."""
    url = req.url.strip()
    if req.method.upper() not in METHODS:
        return f"it sends {req.method.upper()[:20] or 'no method'}, which an HTTP request step does not"
    if not re.match(r"^https?://", url, re.I):
        return "its address is an expression, or no web address" if url else "it has no address"
    url = re.sub(r"^https?", lambda m: m.group(0).lower(), url)
    host = url.split("//", 1)[1].split("?")[0].split("/")[0]
    if "{{" in host:
        return "which site it calls depends on the run's data; an HTTP request step names the sites it may call"
    url, dropped = clean_url(url)
    left = ["a key in its address"] if dropped else []

    def keep(rows: dict[str, str], what: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for k, v in rows.items():
            if (names_secret(k) and written_out(v)) or scrub(v) != v:
                left.append(f"the {what} '{scrub(k)[:60]}'")
            else:
                out[k] = v
        return out

    config: dict[str, Any] = {"method": req.method.upper(), "url": url, "output": output}
    if query := keep(req.query, "parameter"):
        config["query"] = query
    if headers := keep(req.headers, "header"):
        config["headers"] = headers
    if req.kind != "none" and req.method.upper() != "GET":
        config["body_type"] = req.kind

        def blank(m: re.Match[str]) -> str:
            if not (names_secret(m.group(1)) and written_out(m.group(3))):
                return m.group(0)
            left.append(f"the field '{m.group(1)[:60]}'")
            return f'"{m.group(1)}"{m.group(2)}""'

        if req.raw:
            raw = _JSON_PAIR.sub(blank, req.raw)
            config["raw_body"] = json_text(raw) if req.kind == "json" else raw
        elif body := keep(req.body, "field"):
            config["body"] = body
    for name in ("query", "headers", "body"):
        if len(config.get(name) or {}) > (100 if name == "body" else 50):
            return f"it has more {name} rows than an HTTP request step takes"
    if len(config.get("raw_body") or "") > 100_000:
        return "its body is longer than an HTTP request step takes"
    if left:
        note(f"{', '.join(left)} held a credential and stayed behind: put it in a connection (Settings > Mailboxes "
             "and webhooks) and choose that under Sign in with.")  # fmt: skip
    return config
