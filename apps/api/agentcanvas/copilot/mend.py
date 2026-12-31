"""Reading what weak and local models write almost right, so a person's request does not fail on a bracket:

- `mended`: JSON whose brackets are miscounted (a long list of changes with one `}` too few or too many). Only brackets
  and commas are added or left out, never a name or a value; what still does not read is None.
- `written_calls`: tool calls a model wrote into its answer (`<tool_call><function=…>`) instead of making them.

What comes out is checked like any other call: against the tool's schema, the block's settings and the workflow, and the
person still accepts it.
"""

from __future__ import annotations

import json
import re
from typing import Any

from agentcanvas.ir.commands import COMMAND_OPS

MAX_MENDS = 12  # brackets added or left out in one text: beyond that it is not a slip but another structure
MAX_OPEN = 3  # brackets left open at the end: a change cut off in its middle leaves more
_COMMAND = re.compile(r'\{\s*"op"\s*:\s*"(?:' + "|".join(sorted(COMMAND_OPS)) + r')"')
_CLOSER = {"{": "}", "[": "]"}


def mended(text: str) -> Any | None:
    """The value of `text` with its brackets put right, or None. A text that was cut off is not mended: what is
    missing there is content."""
    out: list[str] = []
    stack: list[str] = []
    mends = 0
    comma = -1  # where the last comma is in `out`, while nothing has followed it
    i = 0

    def close(depth: int) -> None:
        """Close what is open beyond `depth`: before a comma that belongs to the item outside."""
        nonlocal mends, comma
        missing = [_CLOSER[stack.pop()] for _ in range(len(stack) - depth)]
        mends += len(missing)
        out.insert(comma, "".join(missing)) if comma >= 0 else out.append("".join(missing))
        comma = comma + 1 if comma >= 0 else -1

    while i < len(text):
        char = text[i]
        if char == '"':
            end = _string_end(text, i)
            if end is None:
                return None
            out.append(text[i:end])
            comma, i = -1, end
            continue
        if char in "{[":
            if stack and stack[0] == "[" and len(stack) > 1 and _COMMAND.match(text, i):
                close(1)  # the next change: the one before was not closed
            elif char == "{" and comma >= 0 and stack[-1:] == ["{"]:
                # an object where a name belongs: the one it is in should have ended before the comma
                close(max((n + 1 for n, c in enumerate(stack) if c == "["), default=len(stack)))
            stack.append(char)
        elif char in "}]":
            opener = "{" if char == "}" else "["
            if opener not in stack:
                mends, i = mends + 1, i + 1  # one too many
                continue
            depth = len(stack) - 1 - stack[::-1].index(opener)
            if depth == 0 and text[i + 1 :].strip(" \t\r\n,}]"):  # it would end the whole while more follows
                mends, i = mends + 1, i + 1
                if stack[-1] != opener:  # the wrong kind of bracket
                    out.append(_CLOSER[stack.pop()])
                    comma = -1
                continue
            if comma >= 0:  # nothing followed it
                del out[comma]
                comma = -1
            close(depth + 1)
            stack.pop()
        if char == ",":
            comma = len(out)
        elif not char.isspace():
            comma = -1
        out.append(char)
        i += 1
    if comma >= 0 or len(stack) > MAX_OPEN:  # cut off (a reply that hit its limit): the rest is missing, not a bracket
        return None
    close(0)
    if mends > MAX_MENDS:
        return None
    try:
        return json.loads("".join(out))
    except ValueError:
        return None


def _string_end(text: str, start: int) -> int | None:
    i = start + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == '"':
            return i + 1
        else:
            i += 1
    return None


MARK = re.compile(r"<tool_call>|<function=[\w.-]+>")
_FUNCTION = re.compile(r"<function=([\w.-]+)>(.*?)(?=</function>|<function=|</tool_call>|\Z)", re.DOTALL)
_PARAMETER = re.compile(r"<parameter=([\w.-]+)>\n?(.*?)\n?(?=</parameter>|<parameter=|\Z)", re.DOTALL)
_OBJECT = re.compile(r"<tool_call>\s*(\{.*?)(?=</tool_call>|<tool_call>|\Z)", re.DOTALL)


def _read(value: str) -> Any:
    """A parameter: JSON when it is some (a list, an object, a number), else its text."""
    if value.lstrip()[:1] not in ("{", "["):
        return value
    try:
        return json.loads(value)
    except ValueError:
        found = mended(value)
        return value if found is None else found


def written_calls(text: str) -> tuple[str, list[dict[str, Any]]]:
    """(the answer without the calls written into it, those calls as `{"name", "args"}`). A change written as if it
    were a tool (`<function=UpdateNode>`) is a call of `propose_changes` with that change."""
    first = MARK.search(text)
    if first is None:
        return text, []
    rest, calls = text[first.start() :], []
    for name, body in _FUNCTION.findall(rest):
        calls.append({"name": name, "args": {key: _read(value) for key, value in _PARAMETER.findall(body)}})
    if not calls:
        for body in _OBJECT.findall(rest):
            call = _read(body.strip())
            args = call.get("arguments", call.get("args", {})) if isinstance(call, dict) else None
            args = _read(args) if isinstance(args, str) else args
            if isinstance(args, dict) and isinstance(call.get("name"), str):
                calls.append({"name": call["name"], "args": args})
    out: list[dict[str, Any]] = []
    for call in calls:
        if call["name"] not in COMMAND_OPS:
            out.append(call)
        elif out and out[-1].get("changes"):
            out[-1]["args"]["commands"].append({"op": call["name"], **call["args"]})
        else:
            args = {"commands": [{"op": call["name"], **call["args"]}]}
            out.append({"name": "propose_changes", "args": args, "changes": True})
    return text[: first.start()].rstrip(), [{"name": c["name"], "args": c["args"]} for c in out]


class Shown:
    """The part of a streamed answer a person may see: up to the first tool call written into it. A `<` that may still
    become one is held back until the next piece."""

    def __init__(self) -> None:
        self.text = ""
        self.sent = 0

    def add(self, piece: str) -> str:
        self.text += piece
        mark = MARK.search(self.text)
        end = mark.start() if mark else len(self.text)
        if not mark:
            tail = self.text.rfind("<", self.sent)
            if tail >= 0 and any(m.startswith(self.text[tail:][: len(m)]) for m in ("<tool_call>", "<function=")):
                end = tail
        out, self.sent = self.text[self.sent : max(end, self.sent)], max(end, self.sent)
        return out

    def rest(self) -> str:
        """What was held back and turned out to be plain text."""
        mark = MARK.search(self.text, max(0, self.sent - 1))
        out = "" if mark else self.text[self.sent :]
        self.sent = len(self.text)
        return out
