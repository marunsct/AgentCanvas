"""The text the organisation's guards check in a value (AIQ-02b, services/org_guards.py): a run's input or answer, a
tool's answer, a knowledge passage, what a step sends.

Every string is checked: values, the keys of objects, the parts of messages, tool calls and their arguments
(`additional_kwargs` too), the text inside data: URLs, inline files and attached files. Whoever sends a value chooses
its field names, so a field called `name`, `url`, `id` or `type` is text like any other. Left out is only what says
nothing by itself, inside a real message (a known role) or a part of one: a role or type this file knows (`ROLES`,
`TYPES`), an id with an id's shape, a time in a model's own metadata, and the field names messages always have.

`walk(value, visit)` goes through a value in a fixed order and gives each text to `visit` as a `Piece`; it returns the
value with what `visit` answered in each text's place. The guards go through a value twice: once to collect the
pieces, and once, when something must be hidden, to put the results back where they came from.

A picture, sound or video holds no text to read here; numbers are not text, except one shaped like a card number.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote, unquote_to_bytes

from agentcanvas import filecontent

MAX_DEPTH = 100  # objects and lists inside each other: a deeper value cannot be checked (fail closed)
ROLES = {"human": "human", "user": "human", "ai": "ai", "assistant": "ai", "AIMessageChunk": "ai",
         "HumanMessageChunk": "human", "system": "system", "developer": "system", "SystemMessageChunk": "system",
         "tool": "tool", "ToolMessageChunk": "tool", "function": "function", "chat": "chat",
         "remove": "remove"}  # fmt: skip
TYPES = {
    "text", "input_text", "output_text", "refusal", "text-plain", "image", "image_url", "input_image", "file",
    "input_file", "document", "audio", "input_audio", "video", "media", "url", "base64", "content", "tool_call",
    "tool_call_chunk", "invalid_tool_call", "tool_use", "tool_result", "function", "function_call", "thinking",
    "redacted_thinking", "reasoning", "reasoning_content", "json", "json_object", "json_schema", "ephemeral",
    # a person's decisions about tool calls
    "approve", "edit", "reject", "respond", "accept", "ignore",
    # why a model stopped
    "stop", "end_turn", "tool_calls", "length", "max_tokens", "stop_sequence", "STOP", "MAX_TOKENS", "success", "error",
    "auto", "low", "high", "v1",
}  # fmt: skip
TYPE_KEYS = {"role", "type", "status", "finish_reason", "stop_reason", "detail", "output_version"}
ID_KEYS = {"id", "tool_call_id", "tool_use_id", "call_id", "run_id", "message_id", "file_id", "system_fingerprint"}
# the names messages, their parts and tool calls have for their fields
FIELDS = {
    "role", "type", "content", "id", "name", "example", "status", "artifact", "refusal", "text", "parts", "index",
    "tool_calls", "invalid_tool_calls", "tool_call_chunks", "tool_call_id", "tool_use_id", "call_id", "function",
    "function_call", "arguments", "args", "input", "error", "additional_kwargs", "response_metadata", "usage_metadata",
    "image_url", "url", "detail", "source", "file", "file_id", "filename", "file_data", "input_audio", "data", "format",
    "base64", "mime_type", "media_type", "extras", "title", "context", "citations", "annotations", "thinking",
    "signature", "reasoning", "summary", "cache_control", "finish_reason", "stop_reason", "stop_sequence", "model",
    "model_name", "model_provider", "system_fingerprint", "created_at", "usage", "token_usage", "input_tokens",
    "output_tokens", "total_tokens", "prompt_tokens", "completion_tokens", "input_token_details",
    "output_token_details", "service_tier", "logprobs", "chunk_position", "output_version", "parsed", "run_id",
    "message_id", "kind", "size", "decisions", "edited_action", "message", "approved", "approve", "value", "answer",
}  # fmt: skip
# their insides are the tool's or the person's own data
OPEN = {"args", "arguments", "input", "artifact", "parsed", "value"}
META = {"response_metadata", "usage_metadata"}  # what a model's service says about its answer
# short fields of a message, checked together with the keys
LONE = {"id", "name", "type", "role", "kind", "mime_type", "media_type", "url", "detail", "format", "filename", "model",
        "tool_call_id", "status"}  # fmt: skip
INLINE = {"data", "base64", "file_data"}  # base64 bytes in a part or an inline file
_UUID = r"[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}"
_PREFIX = r"(?:[a-z]{2,12}[-_]{1,2}){0,3}"  # "run--", "lc_run--", "call_", "msg_", "chatcmpl-"
_ID = re.compile(rf"{_PREFIX}(?:(?P<uuid>{_UUID})(?:-\d{{1,4}})?|(?P<run>[A-Za-z0-9]{{10,64}}))")
_TIME = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,9})?)?(?:Z|[+-]\d\d:?\d\d)?")
_DATA_URL = re.compile(r"\s*data:([^,]*),", re.I)
_MEDIA = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"RIFF", b"OggS", b"ID3", b"fLaC",
          b"\x1aE\xdf\xa3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf1", b"BM", b"II*\x00", b"MM\x00*")  # fmt: skip


class TooDeep(ValueError):
    """The value's objects and lists are nested deeper than `MAX_DEPTH`."""


@dataclass
class Piece:
    """One text of a value. `label`: a key or a short field, checked together with the others; `file`: a stored file
    whose text must be read first (`FileService`), `document`: a PDF or Word file inside the value (bytes, media
    type); neither can have a part of it hidden. `earlier`: not what this run just wrote (a conversation's earlier
    turns, a person's or a tool's message in it), so a guard that blocks withholds it and the rest goes on."""

    text: str = ""
    label: bool = False
    earlier: bool = False
    file: dict[str, Any] | None = None
    document: tuple[bytes, str] | None = None

    @property
    def fixed(self) -> bool:
        return self.file is not None or self.document is not None


# what goes in a piece's place: its text, or for a fixed piece None (it stays) or the note that replaces it
Visit = Callable[[Piece], str | None]


def is_message(v: Any) -> bool:
    """A chat message: an object with content and a role this file knows (or a message object of the framework)."""
    if isinstance(v, dict):
        return isinstance(v.get("content"), str | list) and role(v) != ""
    return hasattr(v, "content") and hasattr(v, "type") and hasattr(v, "model_copy") and role(v) != ""


def role(v: Any) -> str:
    """human, ai, system, tool, ... of a message; "" when it says none this file knows."""
    given = (v.get("role") or v.get("type")) if isinstance(v, dict) else getattr(v, "type", "")
    return ROLES.get(given, "") if isinstance(given, str) else ""


def looks_like_id(value: str) -> bool:
    """A UUID, or one unbroken run of letters and digits mixed as a generator mixes them. No number a guard looks for
    (a card, an IBAN, a national id) and no words are that; anything else is only checked, never refused for it."""
    m = _ID.fullmatch(value)
    if m is None:
        return False
    run = m["uuid"] or m["run"]
    mixed = any(c.isdigit() for c in run) and any(c.isalpha() for c in run)
    return mixed and (m["uuid"] is not None or re.search(r"\d{8}|[a-z]{12}|[A-Z]{12}", run) is None)


def structural(key: str, value: str) -> bool:
    """A field of a message (or of a part of one) that says nothing by itself. The caller writes these too: only
    values that can be nothing else are left out."""
    if key in TYPE_KEYS:
        return value in TYPES or value in ROLES
    if key in ID_KEYS:
        return value == "" or looks_like_id(value)
    return key == "created_at" and _TIME.fullmatch(value) is not None


# in a caller's own data, in a message (or one of its parts), or in what a model's service says about its answer
Where = Literal["data", "message", "meta"]


class _Walk:
    def __init__(self, visit: Visit, *, stage: str, known: Iterable[str], said: frozenset[str]):
        self.visit, self.stage, self.known, self.said = visit, stage, frozenset(known), said
        self.earlier = False  # inside a message that is not what the run just wrote (at the output)
        self.person = False  # inside a person's message, at the output

    # ---- one text
    def text(self, value: str, *, label: bool = False) -> str:
        if not value.strip():
            return value
        if self.person and value in self.said:  # the person's own words of this run, as its input check left them
            return value
        out = self.visit(Piece(value, label=label, earlier=self.earlier))
        return value if out is None else out

    def fixed(self, whole: str, piece: Piece) -> str:
        piece.earlier = self.earlier
        out = self.visit(piece)
        return whole if out is None else out

    def string(self, key: str, value: str, where: Where) -> str:
        """A string value: a data: URL and an inline file are read, arguments written as JSON are looked into."""
        if where != "data" and structural(key, value):
            return value
        if (m := _DATA_URL.match(value)) is not None:
            return self.data_url(value, m, where)
        if key in INLINE and (raw := _base64(value)) is not None:
            return self.inline(value, raw, lambda b: base64.b64encode(b).decode())
        out = self.text(value, label=where == "meta" or (where == "message" and key in LONE))
        if key == "arguments" and "\\" in value:  # escapes hide words from a check; the tool reads them unescaped
            try:
                args = json.loads(value)
            except (ValueError, RecursionError):
                return out
            read = self.value(args, "", "data", 1)
            return out if read == args else json.dumps(read, ensure_ascii=False)
        return out

    def data_url(self, value: str, m: re.Match[str], where: Where) -> str:
        head, body = m.group(1), value[m.end() :]
        coded = head.lower().replace(" ", "").endswith(";base64")
        raw = _base64(unquote_to_bytes(body).decode("latin-1")) if coded else unquote_to_bytes(body)
        if raw is None:
            return self.text(value)

        def back(data: bytes) -> str:
            return value[: m.end()] + (base64.b64encode(data).decode() if coded else quote(data))

        out = self.inline(value, raw, back)
        if _is_media(raw) or raw.startswith((b"%PDF-", b"PK\x03\x04")):  # the rest is not read as it is written
            kept = self.text(head, label=True)
            return out if kept == head or out != value else f"data:{kept},{body}"
        return out

    def inline(self, whole: str, raw: bytes, back: Callable[[bytes], str]) -> str:
        """Bytes written in a string: their text, and the string as it is written unless they are a picture, sound or
        video. `back`: bytes as the string holds them."""
        if _is_media(raw):
            return whole
        if raw.startswith((b"%PDF-", b"PK\x03\x04")):  # its text is read, or the guard cannot check it
            media = "application/pdf" if raw.startswith(b"%PDF-") else filecontent.DOCX
            return self.fixed(whole, Piece(document=(raw, media)))
        read = raw.decode("utf-8", errors="replace")
        checked = self.text(read)
        written = self.text(whole)
        return written if checked == read else back(checked.encode())

    # ---- values
    def value(self, v: Any, key: str, where: Where, depth: int) -> Any:
        if depth > MAX_DEPTH:
            raise TooDeep
        if isinstance(v, str):
            return self.string(key, v, where)
        if v is None or isinstance(v, bool | float):
            return v
        if isinstance(v, int):
            return self.number(v)
        if isinstance(v, dict):
            return self.object(v, where, depth)
        if isinstance(v, list | tuple):
            return self.items(v, key, where, depth)
        if isinstance(v, bytes | bytearray):
            return self.inline("", bytes(v), lambda b: b.decode()) or v
        return self.model(v, where, depth) if hasattr(type(v), "model_fields") and hasattr(v, "model_copy") else v

    def number(self, v: int) -> Any:
        written = str(v)
        if not (15 <= len(written) <= 16 and written[0] in "3456"):  # a payment card's length and first digit
            return v
        out = self.text(written)
        return v if out == written else out

    def object(self, v: dict[Any, Any], where: Where, depth: int) -> dict[Any, Any]:
        return self.fields(v, "message" if is_message(v) else where, depth)

    def fields(self, v: dict[Any, Any], where: Where, depth: int) -> dict[Any, Any]:
        out: dict[Any, Any] = {}
        if self.stage == "input" and v.get("kind") == "file" and isinstance(v.get("id"), str) and v["id"]:
            self.fixed("", Piece(file=v))  # an attached file's text; its reference is checked below as well
        for k, item in v.items():
            name = k
            if isinstance(k, str) and k not in self.known and not (where != "data" and k in FIELDS):
                name = self.text(k, label=True)
            inside = where
            if not isinstance(item, str):
                if k in OPEN:
                    inside = "data"
                elif k == "decisions" and where == "data":
                    inside = "message"
                elif k in META and where == "message":
                    inside = "meta"
            new = self.value(item, k if isinstance(k, str) else "", inside, depth + 1)
            while name in out:  # two keys hidden alike
                name = f"{name} "
            out[name] = new
        return out

    def items(self, v: Any, key: str, where: Where, depth: int) -> Any:
        """A list. At the output of a run, a conversation's newest turn is what the run wrote: the assistant's messages
        after the last person's. The rest of it was sent or answered before."""
        last = -1
        if self.stage == "output":
            last = max((i for i, m in enumerate(v) if is_message(m) and role(m) == "human"), default=-1)
        out = []
        for i, item in enumerate(v):
            held = self.earlier, self.person
            if self.stage == "output" and is_message(item):
                self.earlier = self.earlier or i < last or role(item) != "ai"
                self.person = role(item) == "human"
            try:
                out.append(self.value(item, key, where, depth + 1))
            finally:
                self.earlier, self.person = held
        return tuple(out) if isinstance(v, tuple) else out

    def model(self, v: Any, where: Where, depth: int) -> Any:
        """A message object of the framework (or another model): its fields, those it was given beside its own too."""
        names = [*type(v).model_fields, *(getattr(v, "model_extra", None) or {})]
        mine = {n: getattr(v, n, None) for n in names}
        out = self.fields(mine, "message" if is_message(v) else where, depth)
        changed = {k: x for k, x in out.items() if k not in mine or not _same(x, mine[k])}
        return v.model_copy(update=changed) if changed else v


def _same(a: Any, b: Any) -> bool:
    return a is b or (type(a) is type(b) and a == b)


def _base64(value: str) -> bytes | None:
    """The bytes a string holds as base64 (either alphabet, line breaks and missing padding allowed), or None."""
    s = "".join(value.split()).replace("-", "+").replace("_", "/").rstrip("=")
    if len(s) < 8:
        return None
    try:
        return base64.b64decode(s + "=" * (-len(s) % 4), validate=True)
    except (binascii.Error, ValueError):
        return None


def _is_media(raw: bytes) -> bool:
    """A picture, sound or video: it starts as one, and is not simply readable text that begins that way."""
    if not (raw.startswith(_MEDIA) or raw[4:8] == b"ftyp"):
        return False
    head = raw[:8192]
    return sum(c < 9 or 13 < c < 32 or c > 126 for c in head) > len(head) // 10


def walk(
    value: Any,
    visit: Visit,
    *,
    stage: str,
    known: Iterable[str] = (),
    said: frozenset[str] = frozenset(),
    where: Where = "data",
    earlier: bool = False,
) -> Any:
    """`value` with what `visit` answered in the place of each of its texts (see the module's docstring). `known`:
    keys the workflow or the server names itself, which no caller chose; `said`: what the person said in this run, as
    its input check let it through; `where`: "meta" checks every text of the value together; `earlier`: what breaks a
    rule anywhere in it is withheld in its place (`Piece.earlier`). Raises `TooDeep`."""
    walking = _Walk(visit, stage=stage, known=known, said=said)
    walking.earlier = earlier
    return walking.value(value, "", where, 0)
