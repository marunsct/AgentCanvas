"""Form triggers (HELP-4): which of a workflow's input fields a form's page asks for, and what a submission may be.

The page is public: anyone with its link may send it. So what is sent is read strictly: only the form's own fields,
each of the type its data field says (one of its choices, a date that exists, text no longer than `MAX_TEXT`, a
number, yes or no, a list or an object no larger than `MAX_JSON`), a conversation's field as one message, and a file
field only as files sent with the form (their bytes, which the run stores: never a reference to a file the project
already keeps).
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime
from typing import Any

from agentcanvas.errors import InvalidInput
from agentcanvas.ir.files import accepts, is_file_schema
from agentcanvas.ir.models import Channel, Workflow

EMAIL = re.compile(r"[^\s@,;<>]{1,200}@[^\s@,;<>]{1,200}")
MAX_TEXT = 20_000  # characters of one text field
MAX_JSON = 100_000  # characters of one list or object, as JSON
MAX_WHOLE = 2**63  # a larger one cannot be kept in a run's state
MAX_CHOICES_SAID = 20  # of a field's choices, in the words that refuse another
DAY = re.compile(r"\d{4}-\d\d-\d\d", re.ASCII)
MOMENT = re.compile(r"\d{4}-\d\d-\d\d[Tt ]\d\d:\d\d(:\d\d(\.\d{1,6})?)?([Zz]|[+-]\d\d:\d\d)?", re.ASCII)
MAX_FILES = 5  # files of one file field


def _inputs(wf: Workflow) -> list[Channel]:
    return [c for c in wf.state.channels if c.io in ("inout", "in")]


def default_fields(wf: Workflow) -> list[str]:
    """What a form asks for when the builder chose nothing: the fields only the input fills (`io: in`), else those
    of the workflow's sample input, else its first four input fields (not a conversation's messages)."""
    inputs = _inputs(wf)
    only_in = [c.name for c in inputs if c.io == "in"]
    if only_in:
        return only_in
    sample = (wf.metadata or {}).get("sample_input") if isinstance(wf.metadata, dict) else None
    if isinstance(sample, dict):
        named = [c.name for c in inputs if c.name in sample]
        if named:
            return named
    return [c.name for c in inputs if c.reducer != "add_messages"][:4]


def fields(wf: Workflow, config: dict[str, Any]) -> list[dict[str, Any]]:
    """The form's fields, in its order: each input field it asks for, with the label people see (also as its
    schema's `title`, which the shared input form shows), the line under it, and for a file field what it takes.
    That line is the form's own (`help`): a data field's description is a note for whoever builds the workflow, so only
    a form made before `help` existed still shows it, and none that only repeats the label."""
    by = {c.name: c for c in _inputs(wf)}
    chosen = config.get("fields")
    names = [n for n in (chosen if isinstance(chosen, list) else default_fields(wf)) if n in by]
    given = config.get("labels")
    labels: dict[str, Any] = given if isinstance(given, dict) else {}
    own = config.get("help")
    typed: dict[str, Any] = config.get("inputs") or {}
    needed = set(config.get("required") or [])
    out = []
    for name in dict.fromkeys(names):
        c = by[name]
        label = str(labels.get(name) or "").strip() or None
        about = own.get(name) if isinstance(own, dict) else c.description
        if about and _plain(about) == _plain(label or name):
            about = None
        schema = dict(c.type or {})
        if label:
            schema["title"] = label
        is_text = schema.get("type", "string") == "string" and c.reducer != "add_messages"
        out.append({
            "name": name, "label": label, "description": about or None, "type": schema, "reducer": c.reducer,
            "input": typed.get(name) if is_text else None, "required": name in needed,
            "file": is_file_schema(c.type), "accept": accepts(c.type),
            "multiple": is_file_schema(c.type) and (c.type or {}).get("type") == "array",
        })  # fmt: skip
    return out


def left_empty(channels: list[Channel], given: dict[str, Any]) -> dict[str, Any]:
    """`given` with the fields a person left empty as an empty value of their kind (empty text, an empty list, else
    none). Left out, `{{ state.amount }}` in a prompt failed the run after the person was thanked for their answers. A
    field with a default keeps it; a file and a conversation's messages stay out."""
    empty: dict[str, Any] = {"string": "", "array": []}
    return given | {
        c.name: empty.get(str((c.type or {}).get("type") or "string"))
        for c in channels
        if c.name not in given and c.default is None and c.reducer != "add_messages" and not is_file_schema(c.type)
    }


def _plain(text: str) -> str:
    return re.sub(r"\W+", " ", text).strip().casefold()


def _blank(value: Any) -> bool:
    """Nothing given: left out, only spaces, an empty list or message, a box not ticked (0 is an answer)."""
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict) and "content" in value[0]:
        value = value[0]["content"]
    return value is None or value is False or value in ([], {}) or (isinstance(value, str) and not value.strip())


def _json_size(value: Any) -> int:
    return len(json.dumps(value, default=str))


def _file_refs(name: str, value: Any, multiple: bool) -> Any:
    items = value if isinstance(value, list) else [value]
    if not multiple and len(items) > 1:
        raise InvalidInput(f"'{name}' takes one file")
    if len(items) > MAX_FILES:
        raise InvalidInput(f"'{name}' takes at most {MAX_FILES} files")
    refs = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("data"), str) or set(item) - {"name", "data", "kind"}:
            raise InvalidInput(f"'{name}': send each file as its name and its bytes (base64)")
        refs.append({"kind": "file", "name": str(item.get("name") or "file")[:200], "data": item["data"]})
    return refs if multiple else refs[0]


def _same(a: Any, b: Any) -> bool:
    return a == b and isinstance(a, bool) == isinstance(b, bool)  # True is no 1


def _real_day(text: str) -> bool:
    try:
        return DAY.fullmatch(text) is not None and date.fromisoformat(text) is not None
    except ValueError:  # 2027-02-31
        return False


def _real_time(text: str) -> bool:
    try:
        return MOMENT.fullmatch(text) is not None and datetime.fromisoformat(text) is not None
    except ValueError:
        return False


def check_answer(label: str, schema: dict[str, Any], value: Any, asked: str | None = None) -> None:
    """Refuse an answer that is none of its field's choices (`enum`, also of a list's items), or no real date
    (`format: date` or `date-time`, or a form that asks for a date: `asked`). A run would take either as it is."""
    if isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for v in value:
                check_answer(label, items, v)
    choices = schema.get("enum")
    if isinstance(choices, list) and not any(_same(value, c) for c in choices):
        shown = ", ".join(str(c) for c in choices[:MAX_CHOICES_SAID] if c is not None)
        raise InvalidInput(f"'{label}' takes one of: {shown}{', …' if len(choices) > MAX_CHOICES_SAID else ''}")
    if not isinstance(value, str):
        return
    if (schema.get("format") == "date" or asked == "date") and not _real_day(value):
        raise InvalidInput(f"'{label}' takes a date that exists, written like 2027-02-28")
    if schema.get("format") == "date-time" and not _real_time(value):
        raise InvalidInput(f"'{label}' takes a date and time that exist, written like 2027-02-28T14:30")


def submission(form_fields: list[dict[str, Any]], values: Any) -> dict[str, Any]:
    """The run's input from what was sent, or `InvalidInput` saying what is wrong (in words a visitor follows)."""
    if not isinstance(values, dict):
        raise InvalidInput("send the form's fields as an object")
    by = {f["name"]: f for f in form_fields}
    out: dict[str, Any] = {}
    for name, f in by.items():
        if f.get("required") and _blank(values.get(name)):
            raise InvalidInput(f"'{f['label'] or name}' is needed")
    for name, value in values.items():
        f = by.get(name)
        if f is None:
            raise InvalidInput(f"'{str(name)[:100]}' is not a field of this form")
        label = f["label"] or name
        if value is None or value == "" or value == []:
            continue  # left empty: not sent
        if f["file"]:
            out[name] = _file_refs(label, value, f["multiple"])
            continue
        if f["reducer"] == "add_messages":
            text = value
            if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
                text = value[0].get("content") if value[0].get("role", "user") == "user" else None
            if not isinstance(text, str) or len(text) > MAX_TEXT:
                raise InvalidInput(f"'{label}' takes a message of at most {MAX_TEXT} characters")
            out[name] = [{"role": "user", "content": text}]
            continue
        kind, kept = (f["type"] or {}).get("type"), value
        if kind == "string" or (kind is None and isinstance(value, str)):
            if not isinstance(value, str) or len(value) > MAX_TEXT:
                raise InvalidInput(f"'{label}' takes text of at most {MAX_TEXT} characters")
            if f.get("input") == "email":  # it may be written to: one address, nothing a mail header would read as more
                if not EMAIL.fullmatch(value.strip()):
                    raise InvalidInput(f"'{label}' takes one e-mail address, such as name@example.com")
                kept = value.strip()
        elif kind in ("number", "integer"):
            whole = isinstance(value, int) or (isinstance(value, float) and value.is_integer())
            if isinstance(value, bool) or not isinstance(value, (int, float)) or (kind == "integer" and not whole):
                raise InvalidInput(f"'{label}' takes {'a whole number' if kind == 'integer' else 'a number'}")
            kept_whole = isinstance(value, int) or kind == "integer"
            if abs(value) >= MAX_WHOLE if kept_whole else not math.isfinite(value):
                raise InvalidInput(f"'{label}' takes a smaller number")
            if kind == "integer":
                kept = int(value)
        elif kind == "boolean":
            if not isinstance(value, bool):
                raise InvalidInput(f"'{label}' takes yes or no")
        elif kind == "array":
            if not isinstance(value, list) or _json_size(value) > MAX_JSON:
                raise InvalidInput(f"'{label}' takes a list")
        elif kind == "object":
            if not isinstance(value, dict) or _json_size(value) > MAX_JSON:
                raise InvalidInput(f"'{label}' takes an object")
        elif _json_size(value) > MAX_JSON:
            raise InvalidInput(f"'{label}' is too large")
        check_answer(label, f["type"] or {}, kept, f.get("input"))
        out[name] = kept
    return out
