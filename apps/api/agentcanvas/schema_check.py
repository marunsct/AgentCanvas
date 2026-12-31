"""JSON Schemas and regular expressions other people write, checked without stopping the server.

A schema comes from whoever writes a workflow, a model, an MCP server or an imported OpenAPI file. Handed straight to
`jsonschema` it can do three things nobody meant: a `pattern` such as `^(\\w+\\s?)*$` backtracks for hours in Python's
`re`, holding the whole process; a `$ref` with an address is fetched (`http://…`, `file://…`); one that refers to itself
never ends. Every check of data against such a schema goes through `errors` or `first`, and every schema that is saved
through `problem`.

**Patterns.** A pattern is parsed by Python and searched by RE2 (it comes with cel-python), whose time grows with the
text alone; Python's meaning is kept (`\\w`, `\\d` and `\\s` know every script). RE2 has no lookaround, backreferences,
atomic groups or possessive repeats. Of those, lookaheads right after a leading `^` (`^(?!draft)`, `^(?=.*\\d).{8,}$`)
are searched on their own; any other such pattern is searched by Python's `re` only where the number of ways it could
match a text of that length is small (`MAX_WAYS`).

**What cannot be checked is never valid.** `matches` and `fullmatches` raise `Unchecked`, `fits` says no, and `errors`
returns an error that says why. `problem` refuses a pattern that could not be checked on a short text when it is saved.

`format` is not checked: JSON Schema makes it a note, and none of the callers asked for more.

Only the standard library, `jsonschema`, its `referencing` and (where installed) `re2` are imported: exports carry this
file as it is.
"""

from __future__ import annotations

import itertools
import json
import math
import re
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from functools import lru_cache
from re import _constants as sre  # type: ignore[attr-defined]
from re import _parser as sre_parser  # type: ignore[attr-defined]
from typing import Any

import referencing.exceptions
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from jsonschema.validators import extend, validator_for
from referencing.jsonschema import DRAFT202012

from agentcanvas.working_time import Budget

try:
    import re2
except ImportError:  # an environment without cel-python: every pattern is searched under MAX_WAYS
    re2 = None  # type: ignore[assignment]

MAX_PATTERN = 5_000  # characters of one pattern
MAX_WAYS = 2_000_000  # ways of matching Python's `re` may have to try (about 0.1 s)
MAX_WORK = 200_000_000  # RE2: the pattern's size times the text's length (at worst about 0.5 s)
SHORT_TEXT = 100  # characters: a pattern that cannot be checked on a text this long is refused when it is saved
MAX_SECONDS = 1.0  # one value against one schema
MAX_ERRORS = 1_000  # errors found in one value; the rest is not looked for
MAX_DEPTH = 100  # levels of a schema that is saved
MAX_SIZE = 500_000  # characters of a schema that is saved, as JSON


class Unchecked(ValueError):
    """Why this text or value could not be checked, in words. Never a reason to take it as valid."""


# ------------------------------------------------------------------------------------------------ patterns ----
class _NotLinear(Exception):
    """RE2 has nothing for this part of the pattern."""


_CATEGORY = {  # (what RE2 calls it, with every script; with the ASCII flag)
    sre.CATEGORY_DIGIT: (r"\p{Nd}", "0-9"),
    sre.CATEGORY_SPACE: (r"\x{9}-\x{d}\x{1c}-\x{20}\x{85}\p{Z}", r"\x{9}-\x{d}\x{20}"),
    sre.CATEGORY_WORD: (r"\p{L}\p{N}_", "0-9A-Za-z_"),
}
_NOT_CATEGORY = {
    sre.CATEGORY_NOT_DIGIT: sre.CATEGORY_DIGIT,
    sre.CATEGORY_NOT_SPACE: sre.CATEGORY_SPACE,
    sre.CATEGORY_NOT_WORD: sre.CATEGORY_WORD,
}
_REPEATS = (sre.MAX_REPEAT, sre.MIN_REPEAT, sre.POSSESSIVE_REPEAT)


class _Linear:
    """A parsed pattern written again for RE2. `ascii_only`: it uses `\\b`, which RE2 knows for ASCII text only."""

    def __init__(self, end: str):
        self.end, self.ascii_only = end, False

    def seq(self, items: Any, flags: int, last: bool) -> str:
        """`last`: nothing comes after these items."""
        n = len(items)
        return "".join(self.one(op, av, flags, last and i == n) for i, (op, av) in enumerate(items, start=1))

    def one(self, op: Any, av: Any, flags: int, last: bool) -> str:
        if op is sre.LITERAL:
            return rf"\x{{{av:x}}}"
        if op is sre.NOT_LITERAL:
            return rf"[^\x{{{av:x}}}]"
        if op is sre.ANY:
            return "(?s:.)" if flags & re.DOTALL else r"[^\n]"
        if op is sre.IN:
            return self.charset(av, flags)
        if op is sre.BRANCH:
            return "(?:" + "|".join(self.seq(p, flags, last) for p in av[1]) + ")"
        if op is sre.SUBPATTERN:
            _, added, removed, inner = av
            flags = (flags | added) & ~removed
            return f"({'?i' if flags & re.IGNORECASE else '?-i'}:{self.seq(inner, flags, last)})"
        if op in (sre.MAX_REPEAT, sre.MIN_REPEAT):
            low, high, inner = av
            return _repeated(self.seq(inner, flags, False), int(low), None if high is sre.MAXREPEAT else int(high),
                             "?" if op is sre.MIN_REPEAT else "")  # fmt: skip
        if op is sre.AT:
            return self.place(av, flags, last)
        raise _NotLinear

    def charset(self, items: list[Any], flags: int) -> str:
        negated = items[0][0] is sre.NEGATE
        within, without = "", []  # what the set names, and the categories it names by what they are not
        kind = 1 if flags & re.ASCII else 0
        for op, av in items[1:] if negated else items:
            if op is sre.LITERAL:
                within += rf"\x{{{av:x}}}"
            elif op is sre.RANGE:
                within += rf"\x{{{av[0]:x}}}-\x{{{av[1]:x}}}"
            elif op is sre.CATEGORY and av in _CATEGORY:
                within += _CATEGORY[av][kind]
            elif op is sre.CATEGORY and av in _NOT_CATEGORY:
                without.append(_CATEGORY[_NOT_CATEGORY[av]][kind])
            else:
                raise _NotLinear
        if not without:
            return f"[{'^' if negated else ''}{within}]"
        if negated:
            if within or len(without) > 1:
                raise _NotLinear
            return f"[{without[0]}]"
        return "(?:" + "|".join([*([f"[{within}]"] if within else []), *(f"[^{w}]" for w in without)]) + ")"

    def place(self, av: Any, flags: int, last: bool) -> str:
        if av is sre.AT_BEGINNING_STRING or av is sre.AT_BEGINNING:
            return "(?m:^)" if av is sre.AT_BEGINNING and flags & re.MULTILINE else r"\A"
        if av is sre.AT_END:
            if flags & re.MULTILINE:
                return "(?m:$)"
            if not last:  # it stands before a last line break, which is written as taking it
                raise _NotLinear
            return self.end
        if av is sre.AT_END_STRING:
            return r"\z"
        if av in (sre.AT_BOUNDARY, sre.AT_NON_BOUNDARY):
            self.ascii_only = True
            return r"\b" if av is sre.AT_BOUNDARY else r"\B"
        raise _NotLinear


def _repeated(inner: str, low: int, high: int | None, lazy: str) -> str:
    """`inner` repeated; RE2 counts to 1,000, so a longer count is written as several."""
    if max(low, high or 0) > 10_000:
        raise _NotLinear
    inner = f"(?:{inner})"
    out = "".join(f"{inner}{{{n}}}" for n in _chunks(low))
    if high is None:
        return f"(?:{out}{inner}*{lazy})"
    return "(?:" + out + "".join(f"{inner}{{0,{n}}}{lazy}" for n in _chunks(high - low)) + ")"


def _chunks(n: int) -> list[int]:
    return [1000] * (n // 1000) + ([n % 1000] if n % 1000 else [])


def _ways(items: Any, n: int) -> tuple[float, float]:
    """At most how many ways a backtracking search may take through `items` on `n` characters, and through the parts
    that are settled on their own (lookarounds, atomic groups)."""
    ways, aside = 1.0, 0.0
    for op, av in items:
        if op is sre.BRANCH:
            found = [_ways(p, n) for p in av[1]]
            w, s = sum(f[0] for f in found), sum(f[1] for f in found)
        elif op is sre.SUBPATTERN:
            w, s = _ways(av[3], n)
        elif op is sre.GROUPREF_EXISTS:
            found = [_ways(p, n) for p in av[1:] if p is not None]
            w, s = 1 + sum(f[0] for f in found), sum(f[1] for f in found)
        elif op in (sre.ASSERT, sre.ASSERT_NOT, sre.ATOMIC_GROUP):
            inner, s = _ways(av if op is sre.ATOMIC_GROUP else av[1], n)
            w, s = 1.0, inner + s
        elif op in _REPEATS:
            low, high, body = av
            inner, s = _ways(body, n)
            times = min(int(high), n // max(int(body.getwidth()[0]), 1) + 1)
            w = _power(inner, times) * max(times - int(low) + 1, 1)
            s *= max(times, 1)
            if op is sre.POSSESSIVE_REPEAT:
                w, s = 1.0, w + s
        else:
            w, s = (n if op is sre.GROUPREF else 1.0), 0.0
        ways, aside = ways * w, aside + ways * s
    return ways, aside


def _power(base: float, times: int) -> float:
    try:
        return base ** max(times, 1) if base > 1 else 1.0
    except OverflowError:
        return math.inf


class _Pattern:
    """One pattern, ready to search with."""

    def __init__(self, pattern: str, full: bool):
        if len(pattern) > MAX_PATTERN:
            raise Unchecked(f"a pattern has at most {MAX_PATTERN} characters")
        self.text, self.full = pattern, full
        try:
            self.python = re.compile(pattern)
            self.parsed = sre_parser.parse(pattern)
        except (re.error, OverflowError) as exc:
            raise Unchecked(f"'{self.shown()}' is not a regular expression: {exc}") from None
        except RecursionError:
            raise Unchecked(f"the pattern '{self.shown()}' nests too deep") from None
        self.ascii_only = False
        self.linear: list[tuple[Any, bool]] = []  # each to be found, or not found; empty: Python's `re` it is
        if re2 is not None:
            self._write(list(self.parsed), self.parsed.state.flags)

    def shown(self) -> str:
        return self.text if len(self.text) <= 80 else self.text[:79] + "…"

    def _write(self, items: list[Any], flags: int) -> None:
        writer = _Linear(r"\z" if self.full else r"(?:\n?\z)")
        ahead: list[tuple[Any, bool]] = []
        if items and items[0][0] is sre.AT and not flags & re.MULTILINE and items[0][1] is not sre.AT_END:
            while len(items) > 1 and items[1][0] in (sre.ASSERT, sre.ASSERT_NOT) and items[1][1][0] == 1:
                op, av = items.pop(1)  # `^(?=a)(?!b)c` is: ^a is found, ^b is not, ^c is
                ahead.append(([items[0], *av[1]], op is sre.ASSERT))
        assert re2 is not None  # `__init__` asked
        try:
            parts = [(writer.seq(p, flags, True), found) for p, found in ahead]
            rest = writer.seq(items, flags, True)
            parts.append((rf"\A(?:{rest})\z" if self.full else rest, True))
            options = re2.Options()
            options.log_errors = False
            lead = "(?i)" if flags & re.IGNORECASE else ""
            self.linear = [(re2.compile(lead + p, options), found) for p, found in parts]
        except (_NotLinear, re2.error, RecursionError):
            return
        self.ascii_only = writer.ascii_only

    def use_re2(self, text: str) -> bool:
        return bool(self.linear) and (not self.ascii_only or text.isascii())

    def refuse_slow(self, n: int) -> None:
        """Raise unless Python's `re` surely ends soon on `n` characters."""
        ways, aside = _ways(self.parsed, n)
        starts = 1 if self.full or _anchored(self.parsed) else n + 1
        if not (ways + aside) * starts <= MAX_WAYS:  # also "not a number": infinitely many ways, none of them aside
            raise Unchecked(
                f"the pattern '{self.shown()}' could take too long on a text of {n} characters: write it without "
                "lookaround or backreferences, or with fewer repeats inside each other"
            )

    def refuse_work(self, text: str) -> None:
        if sum(p.programsize for p, _ in self.linear) * len(text) > MAX_WORK:
            raise Unchecked(f"the pattern '{self.shown()}' is too large for a text of {len(text)} characters")

    def found(self, text: str) -> bool:
        if self.use_re2(text):
            self.refuse_work(text)
            text = _whole_characters(text)
            return all((p.search(text) is not None) is wanted for p, wanted in self.linear)
        self.refuse_slow(len(text))
        return (self.python.fullmatch if self.full else self.python.search)(text) is not None


def _anchored(items: Any) -> bool:
    first = items[0] if len(items) else (None, None)
    return first[0] is sre.AT and (
        first[1] is sre.AT_BEGINNING_STRING or (first[1] is sre.AT_BEGINNING and not items.state.flags & re.MULTILINE)
    )


def _whole_characters(text: str) -> str:
    """`text` as RE2 can read it (UTF-8): half a character, which has none, as the sign for an unknown one."""
    try:
        text.encode()
        return text
    except UnicodeEncodeError:
        return re.sub("[\ud800-\udfff]", "\ufffd", text)


@lru_cache(maxsize=1024)
def _compiled(pattern: str, full: bool = False) -> _Pattern:
    return _Pattern(pattern, full)


def matches(pattern: str, text: str) -> bool:
    """Whether `pattern` is found in `text`, as `re.search` finds it; `Unchecked` when that cannot be said in time."""
    return _compiled(pattern).found(text)


def fullmatches(pattern: str, text: str) -> bool:
    """Whether `pattern` matches all of `text`, as `re.fullmatch` does; `Unchecked` as in `matches`."""
    return _compiled(pattern, True).found(text)


def fits(pattern: str, text: str, *, full: bool = False) -> bool:
    """Whether a value is what `pattern` asks for (`full`: all of it); one that cannot be checked is not."""
    try:
        return _compiled(pattern, full).found(text)
    except Unchecked:
        return False


def pattern_problem(pattern: Any) -> str | None:
    """Why a pattern cannot be saved, or None: it is no regular expression, or could not be checked even on a short
    text."""
    if not isinstance(pattern, str):
        return "a pattern is a text"
    try:
        found = _compiled(pattern)
        if not found.linear or found.ascii_only:
            found.refuse_slow(SHORT_TEXT)
    except Unchecked as exc:
        return str(exc)
    return None


# ------------------------------------------------------------------------------------------------- schemas ----
_ends = threading.local()  # the time the check going on in this thread has


def _timed(keyword: Callable[..., Any]) -> Callable[..., Any]:
    def check(validator: Any, value: Any, instance: Any, schema: Any) -> Iterator[ValidationError]:
        if _ends.budget.spent():
            raise Unchecked(f"checking it took longer than {_ends.budget.seconds:g} s")
        if _ends.at is not None and time.monotonic() > _ends.at:
            raise Unchecked("there was no time left to check it")
        yield from keyword(validator, value, instance, schema) or ()

    return check


def _pattern(validator: Any, pattern: str, instance: Any, schema: Any) -> Iterator[ValidationError]:
    if isinstance(instance, str) and not matches(pattern, instance):
        yield ValidationError(f"{instance!r} does not match {pattern!r}")


def _pattern_properties(validator: Any, patterns: Any, instance: Any, schema: Any) -> Iterator[ValidationError]:
    if isinstance(instance, dict):
        for pattern, below in patterns.items():
            for k, v in instance.items():
                if matches(pattern, k):
                    yield from validator.descend(v, below, path=k, schema_path=pattern)


def _additional_properties(validator: Any, allowed: Any, instance: Any, schema: Any) -> Iterator[ValidationError]:
    if not isinstance(instance, dict):
        return
    named, patterns = schema.get("properties", {}), schema.get("patternProperties", {})
    extra = {k: None for k in instance if k not in named and not any(matches(p, k) for p in patterns)}
    # what is left goes to jsonschema's own check, whose words people know, as if there were no patterns
    rest = {k: instance[k] for k in extra}
    if patterns and allowed is False and extra:
        verb = "does" if len(extra) == 1 else "do"
        shown = ", ".join(repr(k) for k in sorted(extra))
        yield ValidationError(f"{shown} {verb} not match any of the regexes: {', '.join(map(repr, sorted(patterns)))}")
    elif rest:
        yield from Draft202012Validator.VALIDATORS["additionalProperties"](validator, allowed, rest, {}) or ()


def _unevaluated_properties(validator: Any, allowed: Any, instance: Any, schema: Any) -> Iterator[ValidationError]:
    """jsonschema's own check, which searches every `patternProperties` it meets with Python's `re`: only where each
    of the document's is sure to end soon on the longest name."""
    if not isinstance(instance, dict):
        return
    longest = max((len(k) for k in instance), default=0)
    for pattern in _ends.patterns():
        _compiled(pattern).refuse_slow(longest)
    yield from Draft202012Validator.VALIDATORS["unevaluatedProperties"](validator, allowed, instance, schema) or ()


def _unique_items(validator: Any, wanted: Any, instance: Any, schema: Any) -> Iterator[ValidationError]:
    """jsonschema compares each item with every other one when they cannot be sorted."""
    if wanted and isinstance(instance, list) and len({_key(v) for v in instance}) < len(instance):
        yield ValidationError(f"{instance!r} has non-unique elements")


def _key(value: Any) -> Any:
    """Equal for equal JSON values: 1 is 1.0 and not true."""
    if isinstance(value, dict):
        return ("object", frozenset((k, _key(v)) for k, v in value.items()))
    if isinstance(value, list | tuple):
        return ("array", tuple(_key(v) for v in value))
    if isinstance(value, bool) or value is None:
        return ("word", value)
    return value


_OWN = {
    "pattern": _pattern,
    "patternProperties": _pattern_properties,
    "additionalProperties": _additional_properties,
    "unevaluatedProperties": _unevaluated_properties,
    "uniqueItems": _unique_items,
}


@lru_cache(maxsize=8)
def _checker(base: Any) -> Any:
    """`base`, one of jsonschema's validators, with these keywords."""
    keywords = {k: _timed(_OWN[k] if k in _OWN else v) for k, v in base.VALIDATORS.items()}
    made: Any = extend(base, keywords)
    evolve = made.evolve

    def still_ours(self: Any, **changes: Any) -> Any:
        """A `$schema` inside a schema would choose jsonschema's plain validator again."""
        new = evolve(self, **changes)
        return new if type(new) is made else made(new.schema, registry=self._registry, _resolver=new._resolver)

    made.evolve = still_ours
    return made


def errors(
    schema: Any, data: Any, *, until: float | None = None, base: Any = Draft202012Validator
) -> list[ValidationError]:
    """What is wrong with `data` by `schema` (at most `MAX_ERRORS`), as jsonschema says it. What cannot be checked (a
    pattern that would take too long, a reference to another document or to itself without end, a broken schema, more
    than `MAX_SECONDS` of work) is an error too. `until`: a time (`time.monotonic`) for all of several checks together;
    `base`: the validator of an older draft."""
    outer = getattr(_ends, "at", None), getattr(_ends, "budget", None), getattr(_ends, "patterns", None)
    _ends.at, _ends.budget = until, Budget(MAX_SECONDS)
    _ends.patterns = lru_cache(maxsize=1)(lambda: _patterns(schema))
    try:
        if until is not None and time.monotonic() > until:
            raise Unchecked("there was no time left to check it")
        return list(itertools.islice(_checker(base)(schema, registry=_registry()).iter_errors(data), MAX_ERRORS))
    except Unchecked as exc:
        why = str(exc)
    except RecursionError:
        why = "its schema refers to itself without end, or nests too deep"
    except referencing.exceptions.Unresolvable as exc:
        why = f"its schema refers to {str(getattr(exc, 'ref', ''))[:200]!r}, which is not part of it"
    except Exception as exc:  # noqa: BLE001 - jsonschema trips over a broken schema in any way there is
        why = f"its schema is not a valid JSON Schema ({type(exc).__name__})"
    finally:
        _ends.at, _ends.budget, _ends.patterns = outer
    return [ValidationError(f"it cannot be checked: {why}", instance=None)]


def first(schema: Any, data: Any) -> ValidationError | None:
    """The first of `errors`, or None."""
    return next(iter(errors(schema, data)), None)


@lru_cache(maxsize=1)
def _registry() -> Any:
    from jsonschema_specifications import REGISTRY

    return REGISTRY


def _patterns(schema: Any) -> list[str]:
    """Every `patternProperties` name of a schema, wherever it stands."""
    out: dict[str, None] = {}
    todo = [schema]
    while todo:
        at = todo.pop()
        if isinstance(at, dict):
            named = at.get("patternProperties")
            out |= dict.fromkeys(k for k in named if isinstance(k, str)) if isinstance(named, dict) else {}
            todo += at.values()
        elif isinstance(at, list):
            todo += at
    return list(out)


def _depth(value: Any) -> int:
    level, depth = [value], 0
    while level and depth <= MAX_DEPTH:
        level = [
            v for at in level if isinstance(at, dict | list) for v in (at.values() if isinstance(at, dict) else at)
        ]
        depth += 1
    return depth


def problem(schema: Any) -> str | None:
    """Why a schema cannot be saved, in words, or None: it is not a valid JSON Schema (2020-12), too large or too deep,
    refers to another document or to itself without end, or holds a pattern that could not be checked."""
    if not isinstance(schema, dict | bool):
        return "a JSON Schema is an object"
    if _depth(schema) > MAX_DEPTH:
        return f"it nests more than {MAX_DEPTH} levels deep"
    try:
        if len(json.dumps(schema, default=str)) > MAX_SIZE:
            return f"it is longer than {MAX_SIZE} characters"
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        if exc.validator != "format":  # a broken pattern is said below, in our words
            return str(exc.message)
    except (RecursionError, ValueError, TypeError) as exc:
        return f"it cannot be read ({type(exc).__name__})"
    return _walk(schema)


# the keywords whose schemas look at the same value again: a reference round them never ends
_SAME_VALUE = ("allOf", "anyOf", "oneOf", "not", "if", "then", "else", "dependentSchemas")


def _walk(schema: Any) -> str | None:
    root = _registry().resolver_with_root(DRAFT202012.create_resource(schema))
    todo, seen = [(schema, root)], set()
    again: dict[int, list[int]] = {}  # a schema -> those that look at the same value
    while todo:
        at, resolver = todo.pop()
        if not isinstance(at, dict) or id(at) in seen:
            continue
        seen.add(id(at))
        for p in (at.get("pattern"), *(at.get("patternProperties") or {})):
            if p is not None and (why := pattern_problem(p)):
                return why
        same: list[Any] = []
        for key in ("$ref", "$dynamicRef"):
            if key in at:
                try:
                    found = resolver.lookup(at[key])
                except referencing.exceptions.Unresolvable:
                    return f"it refers to {str(at[key])[:200]!r}, which is not part of it (nothing is fetched)"
                same.append(found.contents)
                todo.append((found.contents, found.resolver))
        for key in _SAME_VALUE:
            below = at.get(key)
            same += (
                below if isinstance(below, list) else below.values() if key == "dependentSchemas" and below else [below]
            )
        again[id(at)] = [id(s) for s in same if isinstance(s, dict)]
        for sub in DRAFT202012.subresources_of(at):
            todo.append((sub, resolver.in_subresource(DRAFT202012.create_resource(sub))))
    return "it refers to itself without end" if _round(again) else None


def _round(again: Mapping[int, list[int]]) -> bool:
    """Whether some schema leads back to itself (a walk that keeps no Python frames)."""
    done: set[int] = set()
    for start in again:
        path, stack = set(), [(start, iter(again[start]))] if start not in done else []
        path.add(start)
        while stack:
            at, rest = stack[-1]
            nxt = next((n for n in rest if n not in done), None)
            if nxt is None:
                stack.pop()
                path.discard(at)
                done.add(at)
            elif nxt in path:
                return True
            else:
                path.add(nxt)
                stack.append((nxt, iter(again.get(nxt, []))))
    return False


# ------------------------------------------------------------------------------------------------- MCP ----
class _Answers:
    """What the MCP client asks of a validator for one tool's structured answers."""

    def __init__(self, schema: Any):
        self.schema = schema

    def iter_errors(self, data: Any) -> Iterator[ValidationError]:
        base = validator_for(self.schema, default=Draft202012Validator)  # servers write draft 7 too, and say so
        return iter(errors(self.schema, data, base=base))


def guard_mcp_client() -> None:
    """An MCP server sends both a tool's answer and the schema the client checks it with, on this process's event
    loop: have the client check it here."""
    from mcp import ClientSession

    ClientSession._output_schema_validator = lambda self, name, schema: _Answers(schema)  # type: ignore[method-assign]
