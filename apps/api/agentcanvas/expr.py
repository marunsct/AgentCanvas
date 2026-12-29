"""Safe expression evaluation. NEVER use Python eval() on user input.

- Conditions (routers):   CEL  (https://cel.dev) via `cel-python`, e.g.  state.urgency == "high"
- Text templates (prompts): sandboxed Jinja2, e.g.  "Classify: {{ state.ticket }}"
- A "Decide with AI" step's question and how its model's answer is read: here because every framework's runtime and
  every export carries this module, so all of them decide alike.
"""

from __future__ import annotations

import contextvars
import functools
import json
import math
import operator
import re
import string
import sys
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any

import celpy
import lark
from celpy.adapter import json_to_cel
from celpy.celtypes import BoolType, DoubleType, IntType, ListType, MapType, UintType
from celpy.evaluation import CELEvalError, Evaluator, base_functions
from jinja2 import Environment, StrictUndefined, UndefinedError, nodes, pass_environment
from jinja2.nodes import EvalContext
from jinja2.runtime import Context, Macro
from jinja2.sandbox import SandboxedEnvironment
from jinja2.visitor import NodeTransformer

_cel_env = celpy.Environment()


class ExpressionError(ValueError):
    pass


# ------------------------------------------------------------- bounded templates ----
# A template renders inside the server process, on its event loop. The sandbox stops escapes but not a template that
# loops for hours or builds a string of gigabytes, so every render has a time limit (checked at each loop step, call,
# attribute and operator) and every way to build something big is checked before it allocates. A template can keep what
# it builds (in a list), so there is also a limit on all of it together.
RENDER_SECONDS = 1.0  # a template that takes longer stops with an error
MAX_TEXT = 10_000_000  # characters a template may output, or build into one string
MAX_ITEMS = 1_000_000  # items a template may build into one list
MAX_MADE = 200_000_000  # bytes of all the texts and lists one template, or one condition, may build
MAX_INT_BITS = 100_000  # an integer a template computes (about 30,000 digits)
MAX_JSON_INDENT = 100
MAX_PRECISION = 400  # digits `round` may keep or drop: a float has no more
MAX_SCAN = 20_000_000_000  # steps of the filters whose work grows with the square of the text (about a second)

# the time limits count this thread's CPU time, not the clock: a render or an evaluation is pure computation in one
# thread, and on a busy machine a trivial condition waited over a second for the CPU and was stopped as too slow (CI,
# 2026-12-29); a runaway one still uses the CPU and is stopped all the same
_spent = time.thread_time
_deadline: contextvars.ContextVar[float | None] = contextvars.ContextVar("template_deadline", default=None)
_made: contextvars.ContextVar[list[int] | None] = contextvars.ContextVar("built_bytes", default=None)


class TemplateTooBig(ExpressionError):
    pass


def _count(value: Any, each: int = 0) -> Any:
    """`value`, just built, counted towards what one template may build in all (`each`: bytes of one of its items, when
    they are new too)."""
    made = _made.get()
    if made is not None and isinstance(value, str | bytes | list | tuple):
        made[0] += sys.getsizeof(value) + (each * len(value) if isinstance(value, list | tuple) else 0)
        if made[0] > MAX_MADE:
            raise TemplateTooBig(f"it builds more than {MAX_MADE // 1_000_000} MB of texts and lists in all")
    return value


def _tick() -> None:
    deadline = _deadline.get()
    if deadline is not None and _spent() > deadline:
        raise TemplateTooBig(f"the template took longer than {RENDER_SECONDS:g} s")


def _limit(value: Any) -> int:
    return MAX_TEXT if isinstance(value, str | bytes) else MAX_ITEMS


def _text_size(value: Any, sizes: dict[int, int] | None = None) -> int:
    """About how long `str(value)` is, without building it: a list that holds one long text many times is small in
    memory and enormous as text. Each object is looked at once."""
    if isinstance(value, str | bytes | bytearray):
        return len(value)
    if isinstance(value, int):
        return value.bit_length() // 3 + 1
    if not isinstance(value, dict | list | tuple | set | frozenset):
        return 1
    sizes = {} if sizes is None else sizes
    if id(value) not in sizes:
        sizes[id(value)] = 0  # inside itself, a list is written as [...]
        parts = [*value.keys(), *value.values()] if isinstance(value, dict) else value
        sizes[id(value)] = 2 * len(value) + sum(_text_size(v, sizes) for v in parts)
    return sizes[id(value)]


def _refuse_size(size: int, limit: int) -> None:
    if size > limit:
        raise TemplateTooBig(f"the template builds something too big ({size:,} > {limit:,})")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


_PERCENT_SPEC = re.compile(r"%(?:\(([^)]*)\))?[-#0 +]*(\*|\d+)?(?:\.(\*|\d+))?")


def _check_percent(fmt: str | bytes, args: Any) -> None:
    """`fmt % args`: widths and precisions, written or given by `*`, and the values put in stay within MAX_TEXT."""
    if isinstance(fmt, bytes):
        fmt = fmt.decode("latin-1")
        args = {k.decode("latin-1") if isinstance(k, bytes) else k: v for k, v in args.items()} if isinstance(
            args, dict) else args  # fmt: skip
    star, size = False, len(fmt) + (0 if isinstance(args, dict) else _text_size(args))
    for m in _PERCENT_SPEC.finditer(fmt):
        name, *parts = m.groups()
        if name is not None and isinstance(args, dict):  # a named value can be put in many times
            size += _text_size(args.get(name))
            _refuse_size(size, MAX_TEXT)
        for part in parts:
            star = star or part == "*"
            if part and part != "*":
                _refuse_size(int(part), MAX_TEXT)
    _refuse_size(size, MAX_TEXT)
    if star:
        for v in args if isinstance(args, tuple) else (args,):
            if isinstance(v, int) and _is_int(v):
                _refuse_size(v, MAX_TEXT)


def _check_format(fmt: str, args: Any, kwargs: Any) -> None:
    """`fmt.format(...)`: widths in the format specs (and nested ones given as arguments) and the values put in stay
    within MAX_TEXT."""
    try:
        fields = [(name, spec or "") for _, name, spec, _ in string.Formatter().parse(fmt)]
    except ValueError:
        return  # formatting raises the error itself
    specs = [spec for _, spec in fields]
    named = kwargs if isinstance(kwargs, dict) else {}
    size, nth = len(fmt), 0
    for name, _ in fields:
        if name is None:
            continue  # text after the last field
        first = re.split(r"[.\[]", name, maxsplit=1)[0]
        if not first:
            first, nth = str(nth), nth + 1
        if first.isdecimal():
            size += _text_size(args[int(first)]) if len(first) < 10 and int(first) < len(args) else 0
        else:
            size += _text_size(named.get(first))
        _refuse_size(size, MAX_TEXT)
    for spec in specs:
        for digits in re.findall(r"\d+", spec):
            _refuse_size(int(digits), MAX_TEXT)
    if any("{" in spec for spec in specs):
        for v in [*args, *(kwargs.values() if isinstance(kwargs, dict) else ())]:
            if _is_int(v):
                _refuse_size(v, MAX_TEXT)


def _check_replace(s: Any, old: Any, new: Any, count: Any = -1) -> None:
    kind: Any = bytes if isinstance(s, bytes) else str
    if isinstance(old, kind) and isinstance(new, kind):
        found = s.count(old) if old else len(s) + 1
        if _is_int(count) and count >= 0:
            found = min(found, count)
        _refuse_size(len(s) + found * max(0, len(new) - len(old)), MAX_TEXT)


def _check_str_call(name: str, s: str | bytes, args: tuple[Any, ...], kwargs: dict[str, Any]) -> tuple[Any, ...]:
    """A call of a method of a text (or its bytes) that can build a big one: refused when its result would be."""
    given = [*args, *kwargs.values()]
    if name in ("center", "ljust", "rjust", "zfill") and given and _is_int(given[0]):
        _refuse_size(given[0], MAX_TEXT)
    elif name == "expandtabs" and given and _is_int(given[0]):
        tabs = s.count(b"\t") if isinstance(s, bytes) else s.count("\t")
        _refuse_size(len(s) + tabs * max(0, given[0]), MAX_TEXT)
    elif name == "replace" and len(args) >= 2:
        _check_replace(s, *args[:3])
    elif name == "join" and len(args) == 1:
        items = list(args[0])
        _refuse_size(sum(len(x) if isinstance(x, str | bytes) else 0 for x in items) + len(s) * len(items), MAX_TEXT)
        return (items,)
    elif name == "translate" and len(args) == 1 and isinstance(args[0], dict):
        longest = max((len(v) for v in args[0].values() if isinstance(v, str)), default=1)
        _refuse_size(len(s) * max(1, longest), MAX_TEXT)
    return args


def _check_int_call(name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
    """`to_bytes` of any length, and `from_bytes` of a number longer than one a template may compute."""
    for v in [*args, *kwargs.values()]:
        if name == "to_bytes" and _is_int(v):
            _refuse_size(v, MAX_INT_BITS // 8)
        elif name == "from_bytes" and isinstance(v, bytes | bytearray | list | tuple):
            _refuse_size(len(v), MAX_INT_BITS // 8)


def _filter(check: Callable[..., Any]) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Wrap one of Jinja's filters: `check` sees its arguments (and may return the value, materialised) first."""

    def wrap(f: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(f)  # keeps Jinja's pass_context / pass_eval_context markers
        def bounded(*args: Any, **kwargs: Any) -> Any:
            _tick()
            got = check(*args, **kwargs)
            return _count(f(*got, **kwargs) if got is not None else f(*args, **kwargs))

        return bounded

    return wrap


def _skip_context(args: tuple[Any, ...]) -> tuple[Any, ...]:
    """The filter's own arguments, past the context Jinja passes to some filters first."""
    return args[1:] if args and isinstance(args[0], EvalContext | Context | Environment) else args


def _width_check(*args: Any, **kwargs: Any) -> None:  # center(value, width), batch(value, n), slice(value, n)
    own = [*_skip_context(args)[1:], *kwargs.values()]
    if own and _is_int(own[0]):
        _refuse_size(own[0], MAX_ITEMS if not isinstance(_skip_context(args)[0], str) else MAX_TEXT)


def _indent_check(*args: Any, **kwargs: Any) -> None:
    own = _skip_context(args)
    width = own[1] if len(own) > 1 else kwargs.get("width", 4)
    w = width if _is_int(width) else len(str(width))
    text = str(own[0]) if own else ""
    _refuse_size(len(text) + w * (text.count("\n") + 1), MAX_TEXT)


def _join_check(*args: Any, **kwargs: Any) -> tuple[Any, ...] | None:
    own = _skip_context(args)
    if len(own) == 0:
        return None
    sep = own[1] if len(own) > 1 else kwargs.get("d", "")
    items = list(own[0]) if not isinstance(own[0], str | dict) else own[0]
    sizes: dict[int, int] = {}
    known = len(items) if isinstance(items, str) else sum(_text_size(x, sizes) for x in items)
    _refuse_size(known + _text_size(sep) * len(items), MAX_TEXT)
    return (*args[: len(args) - len(own)], items, *own[1:])


def _replace_check(*args: Any, **kwargs: Any) -> None:
    own = [*_skip_context(args), *kwargs.values()]
    if len(own) >= 3:
        _check_replace(str(own[0]), *own[1:4])


def _format_check(*args: Any, **kwargs: Any) -> None:
    own = _skip_context(args)
    if own:
        _check_percent(str(own[0]), tuple(own[1:]) if own[1:] else kwargs)


def _sum_check(*args: Any, **kwargs: Any) -> tuple[Any, ...] | None:
    own = _skip_context(args)
    if len(own) == 0 or isinstance(own[0], str | dict):
        return None
    items = list(own[0])
    sizes = [len(x) for x in items if isinstance(x, list | tuple)]
    _refuse_size(sum(sizes), MAX_ITEMS)
    _refuse_size(len(sizes) * sum(sizes), MAX_ITEMS * 100)  # adding lists one by one copies them again each time
    return (*args[: len(args) - len(own)], items, *own[1:])


def _tojson_check(*args: Any, **kwargs: Any) -> None:
    own = [*_skip_context(args)[1:], *kwargs.values()]
    if own and _is_int(own[0]):
        _refuse_size(own[0], MAX_JSON_INDENT)


def _round_check(*args: Any, **kwargs: Any) -> None:
    for v in [*_skip_context(args)[1:], *kwargs.values()]:
        if _is_int(v):  # `10 ** precision` is computed for "ceil" and "floor"
            _refuse_size(abs(v), MAX_PRECISION)


def _int_check(*args: Any, **kwargs: Any) -> None:
    own = _skip_context(args)
    base = own[2] if len(own) > 2 else kwargs.get("base", 10)
    if own and isinstance(own[0], str) and base != 10:  # Python itself refuses a long number in base 10
        _refuse_size(len(own[0]), MAX_INT_BITS // 4)


def _wordwrap_check(*args: Any, **kwargs: Any) -> None:
    own = _skip_context(args)
    if own and isinstance(own[0], str):  # each run of spaces is read again from each of its places
        _refuse_size(sum((m.end() - m.start()) ** 2 for m in re.finditer(r"[^\S\n]+", own[0])), MAX_SCAN)


def _striptags_check(*args: Any, **kwargs: Any) -> None:
    text = str(_skip_context(args)[0])
    _refuse_size(text.count("<") * len(text), MAX_SCAN)  # the text is copied once for each tag


_FILTER_CHECKS: dict[str, Callable[..., Any]] = {
    "center": _width_check, "batch": _width_check, "slice": _width_check, "indent": _indent_check,
    "join": _join_check, "replace": _replace_check, "format": _format_check, "sum": _sum_check,
    "tojson": _tojson_check, "round": _round_check, "int": _int_check, "wordwrap": _wordwrap_check,
    "striptags": _striptags_check,
}  # fmt: skip
# Filters that write their value as text first, whatever it is.
_TEXT_FILTERS = (
    "capitalize", "center", "e", "escape", "forceescape", "format", "indent", "lower", "pprint", "replace", "safe",
    "string", "striptags", "title", "tojson", "trim", "truncate", "upper", "urlencode", "urlize", "wordcount",
    "wordwrap", "xmlattr",
)  # fmt: skip


def _text_check(*args: Any, **kwargs: Any) -> None:
    for v in _skip_context(args)[:1]:
        _refuse_size(_text_size(v), MAX_TEXT)


class _Steps(NodeTransformer):
    """Every `for` loop steps through a counter that checks the time; every `~` checks the size it builds, and a
    `{% set %}` block and a slice are counted; `x.name(` asks for x's method, `x.name` for x's field first (see
    `getattr`)."""

    def visit_Call(self, node: nodes.Call) -> nodes.Node:
        self.generic_visit(node)
        if isinstance(node.node, nodes.Getattr):
            name = nodes.Const(node.node.attr, lineno=node.lineno)
            node.node = nodes.Filter(node.node.node, "_ac_method", [name], [], None, None, lineno=node.lineno)
        return node

    def visit_For(self, node: nodes.For) -> nodes.Node:
        self.generic_visit(node)
        node.iter = nodes.Filter(node.iter, "_ac_steps", [], [], None, None, lineno=node.lineno)
        return node

    def visit_AssignBlock(self, node: nodes.AssignBlock) -> nodes.Node:
        self.generic_visit(node)
        node.filter = nodes.Filter(node.filter, "_ac_count", [], [], None, None, lineno=node.lineno)
        return node

    def visit_Getitem(self, node: nodes.Getitem) -> nodes.Node:
        self.generic_visit(node)
        if isinstance(node.arg, nodes.Slice):  # Jinja cuts it itself: `getitem` below is not asked
            return nodes.Filter(node, "_ac_count", [], [], None, None, lineno=node.lineno)
        return node

    def visit_Concat(self, node: nodes.Concat) -> nodes.Node:
        self.generic_visit(node)
        joined = nodes.List(node.nodes, lineno=node.lineno)
        return nodes.Filter(joined, "_ac_concat", [], [], None, None, lineno=node.lineno)


def _steps(iterable: Any) -> Any:
    for item in iterable:
        _tick()
        yield item


def _concat(parts: list[Any]) -> str:
    _refuse_size(_text_size(parts), MAX_TEXT)
    return _count("".join(str(p) for p in parts))


def _listed(value: Any) -> list[Any]:
    """The `list` filter: what `batch` and `map` hand out is built here, item by item."""
    if isinstance(value, str | bytes | list | tuple | dict):
        _refuse_size(len(value), MAX_ITEMS)
        return list(value)
    out: list[Any] = []
    for item in value:
        if len(out) % 1000 == 0:
            _tick()
            _refuse_size(len(out), MAX_ITEMS)
        out.append(_count(item) if isinstance(item, list) else item)
    return _count(out, each=32)


@pass_environment
def _method(env: BoundedEnvironment, obj: Any, name: str) -> Any:
    _tick()
    return SandboxedEnvironment.getattr(env, obj, name)


def _finalize(value: Any) -> Any:
    _tick()
    _refuse_size(_text_size(value), MAX_TEXT)
    return value


_SEQUENCES = str | bytes | list | tuple
DICT_METHODS = frozenset(name for name in dir(dict) if not name.startswith("_"))  # items, keys, values, get, pop…


class BoundedEnvironment(SandboxedEnvironment):
    """The sandbox, with a time limit and size checks: see the section comment."""

    intercepted_binops = frozenset({"*", "**", "+", "%"})

    def __init__(self, **options: Any) -> None:
        super().__init__(finalize=_finalize, **options)
        self.globals.pop("lipsum", None)  # placeholder text of any length: nothing a workflow needs
        for name, check in _FILTER_CHECKS.items():
            self.filters[name] = _filter(check)(self.filters[name])
        for name in _TEXT_FILTERS:  # outside the check above: it may write the value itself
            self.filters[name] = _filter(_text_check)(self.filters[name])
        self.filters["list"] = _listed
        self.filters["_ac_steps"] = _steps
        self.filters["_ac_count"] = _count
        self.filters["_ac_concat"] = _concat
        self.filters["_ac_method"] = _method

    def _parse(self, source: str, name: str | None, filename: str | None) -> nodes.Template:
        return _Steps().visit(super()._parse(source, name, filename))

    def call_binop(self, context: Any, operator: str, left: Any, right: Any) -> Any:
        _tick()
        if operator == "*":
            for seq, n in ((left, right), (right, left)):
                if isinstance(seq, str | bytes | list | tuple) and _is_int(n):
                    _refuse_size(len(seq) * n, _limit(seq))
            if _is_int(left) and _is_int(right):
                _refuse_size(left.bit_length() + right.bit_length(), MAX_INT_BITS)
        elif operator == "**" and _is_int(left) and _is_int(right) and right > 0 and abs(left) > 1:
            _refuse_size(right * left.bit_length(), MAX_INT_BITS)
        elif operator == "+" and isinstance(left, _SEQUENCES) and isinstance(right, _SEQUENCES):
            _refuse_size(len(left) + len(right), _limit(left))
        elif operator == "%" and isinstance(left, str | bytes):
            _check_percent(left, right)
        return _count(super().call_binop(context, operator, left, right))

    def call(__self, __context: Any, __obj: Any, *args: Any, **kwargs: Any) -> Any:
        _tick()
        owner = getattr(__obj, "__self__", None)
        if isinstance(owner, str | bytes):
            args = _check_str_call(getattr(__obj, "__name__", ""), owner, args, kwargs)
        elif isinstance(owner, int) or owner is int:  # `from_bytes` belongs to the type
            _check_int_call(getattr(__obj, "__name__", ""), args, kwargs)
        elif isinstance(owner, list) and getattr(__obj, "__name__", "") == "extend" and args:
            items = list(args[0])
            _refuse_size(len(owner) + len(items), MAX_ITEMS)
            args = (items,)
        got = super().call(__context, __obj, *args, **kwargs)
        if isinstance(owner, str | bytes):
            return _count(got, each=50) if got is not owner else got  # `split` builds a text for each item
        if isinstance(__obj, Macro) or getattr(__obj, "__name__", "") == "copy":
            return _count(got)
        return got

    def getattr(self, obj: Any, attribute: str) -> Any:
        """`x.items` is x's field `items` when it has one, as in a condition: Jinja reads a dict's method first, so a
        list action's answer (`{"items": [...]}`) printed Python's `items`. `x.items()` still calls the method."""
        _tick()
        if isinstance(obj, dict) and attribute in DICT_METHODS and attribute in obj:
            return super().getitem(obj, attribute)
        return super().getattr(obj, attribute)

    def getitem(self, obj: Any, argument: Any) -> Any:
        _tick()
        return super().getitem(obj, argument)

    def wrap_str_format(self, value: Any) -> Callable[..., str] | None:
        wrapped = super().wrap_str_format(value)
        if wrapped is None:
            return None
        fmt, is_map = value.__self__, value.__name__ == "format_map"

        def checked(*args: Any, **kwargs: Any) -> str:
            _check_format(fmt, () if is_map else args, args[0] if is_map and args else kwargs)
            return _count(wrapped(*args, **kwargs))

        return checked


_jinja = BoundedEnvironment(undefined=StrictUndefined, autoescape=False)


# ------------------------------------------------------------- bounded conditions ----
# A condition runs inside the server process too, on its event loop. Each macro (`exists`, `all`, `map`…) loops over a
# list, so nesting them multiplies the work (about 40 times per level over a few dozen items, a second at three
# levels): conditions are kept short and shallow when they are checked, and every evaluation has a time limit.
CEL_SECONDS = 1.0  # a condition that takes longer stops with an error
MAX_CONDITION = 4_000  # characters
MAX_MACRO_DEPTH = 2  # a macro inside a macro, not deeper
MACROS = frozenset({"all", "exists", "exists_one", "map", "filter"})

_cel_deadline: contextvars.ContextVar[float | None] = contextvars.ContextVar("cel_deadline", default=None)


class ConditionTooSlow(Exception):  # not a ValueError: celpy would turn that into a value and go on
    pass


# celpy compares and computes only within one kind of number, so `state.score >= 0.8` failed for a score of 1 (and
# `3 / 2.0` was 1). CEL compares whole and decimal numbers by their value; here a sum of both is a decimal one too.
_Number = IntType | UintType | DoubleType


def _mixed(a: Any, b: Any) -> bool:
    return isinstance(a, _Number) and isinstance(b, _Number) and type(a) is not type(b)


def _plain(n: Any) -> int | float:
    return float(n) if isinstance(n, float) else int(n)


def _alike(a: Any, b: Any) -> Any:
    """`b` for a test of `a == b`: where one has a whole number and the other a decimal one, `a`'s own when they are
    the same number (exactly: Python rounds neither), and another of `a`'s kind when they are not."""
    if _mixed(a, b):
        return a if _plain(a) == _plain(b) else type(a)(0 if a else 1)
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return ListType([_alike(x, y) for x, y in zip(a, b, strict=True)])
    if isinstance(a, dict) and isinstance(b, dict):
        return MapType({k: _alike(a[k], v) if k in a else v for k, v in b.items()})
    return b


def _compared(name: str, by: Callable[[Any, Any], Any]) -> Callable[[Any, Any], Any]:
    base = base_functions[name]

    def compare(a: Any, b: Any) -> Any:
        return BoolType(by(_plain(a), _plain(b))) if _mixed(a, b) else base(a, b)

    return compare


def _tested(name: str) -> Callable[[Any, Any], Any]:
    base = base_functions[name]
    return lambda a, b: base(a, _alike(a, b))


def _computed(name: str) -> Callable[[Any, Any], Any]:
    base = base_functions[name]

    def compute(a: Any, b: Any) -> Any:
        if _mixed(a, b) and (isinstance(a, DoubleType) or isinstance(b, DoubleType)):
            a, b = DoubleType(a), DoubleType(b)
        return base(a, b)

    return compute


def _rest(a: Any, b: Any) -> Any:
    """`%`: celpy has none for decimal numbers."""
    if isinstance(a, _Number) and isinstance(b, _Number) and (isinstance(a, float) or isinstance(b, float)):
        if not b:
            raise ZeroDivisionError
        return DoubleType(math.fmod(a, b))
    return base_functions["_%_"](a, b)


def _found_in(item: Any, container: Any) -> Any:
    if isinstance(container, dict) and isinstance(item, _Number):
        container = ListType(list(container))
    if isinstance(container, list):
        container = ListType([_alike(item, c) for c in container])
    return base_functions["_in_"](item, container)


_FUNCTIONS: dict[str, Any] = {
    "_<_": _compared("_<_", operator.lt), "_<=_": _compared("_<=_", operator.le),
    "_>_": _compared("_>_", operator.gt), "_>=_": _compared("_>=_", operator.ge),
    "_==_": _tested("_==_"), "_!=_": _tested("_!=_"), "_in_": _found_in,
    **{name: _computed(name) for name in ("_+_", "_-_", "_*_", "_/_")}, "_%_": _rest,
}  # fmt: skip


class _BoundedEvaluator(Evaluator):
    """celpy's evaluator, checking the deadline at each step, in macros' sub-evaluations too."""

    def sub_evaluator(self, ast: lark.Tree) -> Evaluator:
        return _BoundedEvaluator(ast, activation=self.activation)

    def visit_children(self, tree: lark.Tree) -> list[Any]:
        deadline = _cel_deadline.get()
        if deadline is not None and _spent() > deadline:
            raise ConditionTooSlow(f"the condition took longer than {CEL_SECONDS:g} s")
        return super().visit_children(tree)

    def addition(self, tree: lark.Tree) -> Any:
        """`+` puts two texts or lists together, and `map` keeps what it makes for each item."""
        got = super().addition(tree)
        if len(tree.children) == 2:
            try:
                _count(got)
            except TemplateTooBig as exc:
                raise ConditionTooSlow(str(exc)) from None
        return got


class _BoundedRunner(celpy.InterpretedRunner):
    def evaluate(self, context: Any) -> Any:
        token = _cel_deadline.set(_spent() + CEL_SECONDS)
        built = _made.set([0])
        try:
            return _BoundedEvaluator(ast=self.ast, activation=self.new_activation()).evaluate(context)
        except ConditionTooSlow as exc:
            raise ExpressionError(str(exc)) from None
        finally:
            _made.reset(built)
            _cel_deadline.reset(token)


def _macro_depth(tree: lark.Tree) -> int:
    """How deeply macros nest in a parsed condition."""
    deepest, stack = 0, [(tree, 0)]
    while stack:
        node, depth = stack.pop()
        if node.data == "member_dot_arg" and any(
            isinstance(c, lark.Token) and str(c) in MACROS for c in node.children
        ):  # fmt: skip
            depth += 1
            deepest = max(deepest, depth)
        stack.extend((c, depth) for c in node.children if isinstance(c, lark.Tree))
    return deepest


@lru_cache(maxsize=1024)
def _compile_cel(source: str):
    if len(source) > MAX_CONDITION:
        raise ExpressionError(f"the condition is longer than {MAX_CONDITION:,} characters")
    try:
        ast = _cel_env.compile(source)
    except Exception as exc:  # celpy raises several error types
        raise ExpressionError(f"invalid condition '{source}': {exc}") from exc
    if _macro_depth(ast) > MAX_MACRO_DEPTH:
        raise ExpressionError(
            f"the condition nests macros (all, exists, map, filter…) more than {MAX_MACRO_DEPTH} deep: each level "
            "multiplies the work; split it into steps"
        )
    return _BoundedRunner(_cel_env, ast, _FUNCTIONS)


_MACROS = {"all", "exists", "exists_one", "filter", "map", "min", "reduce"}  # x.exists(y, …): the condition language's
_KNOWN = {n for n in {**base_functions, **_FUNCTIONS} if n.isidentifier()} | {"has", "dyn"}
_MEANT = {  # what models and people write from other languages -> what to write here
    "toLowerCase": "matches('(?i)…')", "lowerAscii": "matches('(?i)…')", "lower": "matches('(?i)…')",
    "includes": "contains('…')", "startswith": "startsWith('…')", "endswith": "endsWith('…')", "len": "size(…)",
    "length": "size(…)",
}  # fmt: skip


def _unknown_function(ast: lark.Tree) -> str | None:
    """A function or a method the condition language does not have: it compiled, and every run stopped there."""
    for call in ast.iter_subtrees():
        if call.data not in ("ident_arg", "dot_ident_arg", "member_dot_arg"):
            continue
        name = str(call.children[1 if call.data == "member_dot_arg" else 0])
        if name not in _KNOWN and not (call.data == "member_dot_arg" and name in _MACROS):
            instead = f"; write {_MEANT[name]}" if name in _MEANT else ""
            return f"conditions have no {name}(){instead}"
    return None


def check_condition(source: str) -> None:
    """Raise ExpressionError if the condition does not compile, names a function there is not, is too long or nests
    macros too deeply (used by the validator)."""
    if unknown := _unknown_function(_compile_cel(source).ast):
        raise ExpressionError(f"the condition cannot run: {unknown}")


def eval_condition(source: str, state: dict[str, Any]) -> bool:
    program, values = _compile_cel(source), _jsonable(state)
    try:
        return bool(program.evaluate({"state": json_to_cel(values)}))
    except CELEvalError as exc:  # celpy's own words name Python classes, and quote the whole value
        raise ExpressionError(f"the condition `{source}` cannot be worked out: {_why_not(source, values)}") from exc


_READ = re.compile(r"\bstate((?:\.\w+(?!\w*\s*\()|\[\"[^\"]+\"\])+)")
_PART = re.compile(r"\.(\w+)|\[\"([^\"]+)\"\]")


def _kind(value: Any) -> str:
    if value is None:
        return "empty"
    kinds = ((bool, "true or false"), (str, "a text"), (int | float, "a number"), (list, "a list"))
    return next((name for of, name in kinds if isinstance(value, of)), "a group of fields")


def _why_not(source: str, state: Any) -> str:
    """Which value of the state a condition could not use, in words; never the value itself."""
    read = []
    for m in _READ.finditer(source):
        value, name = state, ""
        for part in _PART.finditer(m[1]):
            key = part[1] or part[2]
            if not isinstance(value, dict):
                return f"`{name}` is {_kind(value)}, so it has no field `{key}`"
            if key not in value:
                return f"`{name}` has no field `{key}`" if name else f"the field `{key}` has not been filled"
            value, name = value[key], f"{name}.{key}".lstrip(".")
        read.append(f"`{name}` is {_kind(value)}")
    return "it does not fit the kind of its values" + (f" ({', '.join(dict.fromkeys(read))})" if read else "")


def eval_expression(source: str, variables: dict[str, Any]) -> Any:
    """Evaluate CEL over named variables, e.g. `event.data.amount > 100` with {"event": {...}} (event filters)."""
    program = _compile_cel(source)
    try:
        return program.evaluate({k: json_to_cel(_jsonable(v)) for k, v in variables.items()})
    except Exception as exc:  # missing fields, type errors
        raise ExpressionError(f"cannot evaluate '{source}': {exc}") from exc


def to_cel(value: Any) -> Any:
    """Convert a value for CEL once, to evaluate many expressions over it with `eval_cel`."""
    return json_to_cel(_jsonable(value))


def eval_cel(source: str, variables: dict[str, Any]) -> Any:
    """`eval_expression` over variables already converted with `to_cel` (no per-call conversion)."""
    program = _compile_cel(source)
    try:
        return program.evaluate(variables)
    except Exception as exc:  # missing fields, type errors
        raise ExpressionError(f"cannot evaluate '{source}': {exc}") from exc


_NO_FIELD = re.compile(r"^'dict object' has no attribute '(\w+)'$")


def _unfilled(exc: Exception) -> str:
    """Jinja's "'dict object' has no attribute 'title'" in the words of the workflow; other errors as they are."""
    m = _NO_FIELD.match(str(exc)) if isinstance(exc, UndefinedError) else None
    return f"the field `{m[1]}` has not been filled" if m else str(exc)


def render_template(source: str, state: dict[str, Any], **names: Any) -> str:
    """Render a sandboxed Jinja template with `state` (and extra names, e.g. `args` for HTTP tool URLs)."""
    token = _deadline.set(_spent() + RENDER_SECONDS)
    built = _made.set([0])
    try:
        out: list[str] = []
        size = 0
        for chunk in _jinja.from_string(source).generate(state=state, **names):
            size += len(chunk)
            _refuse_size(size, MAX_TEXT)
            out.append(chunk)
        return "".join(out)
    except Exception as exc:  # MemoryError and RecursionError included: a template must never stop the server
        shown = source if len(source) <= 40 else f"{source[:40]}…"
        raise ExpressionError(f"template error in '{shown}': {_unfilled(exc)}") from exc
    finally:
        _made.reset(built)
        _deadline.reset(token)


def _jsonable(value: Any) -> Any:
    """Convert LangChain messages and other objects to plain JSON for CEL."""
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "model_dump"):
        return _jsonable(value.model_dump())
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


# ------------------------------------------------------------- Decide with AI ----
DECIDE_INSTRUCTIONS = (
    "Choose exactly one of these options:\n{options}\n\nAnswer with JSON only, no other text: "
    '{{"choice": "<one option name>", "confidence": <0 to 1, how sure you are>, "reason": "<one short sentence>"}}'
)


MAX_OBJECTS = 100  # `{` the answer is read from at most: a decision is near the start, not after pages of code
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")  # a number as JSON writes it


def about(state: Any, fields: Any) -> dict[str, Any]:
    """What an approval shows beside the value it asks about (its "Also show" fields), as part of the pause; nothing
    when it names none. A draft alone cannot be judged: the message it answers has to be there."""
    named = [f for f in fields or () if isinstance(f, str)]
    return {"about": {f: _jsonable(state.get(f)) for f in named}} if named else {}


def _reject(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")  # NaN and Infinity: TypeScript's JSON.parse refuses them too


_DECODER = json.JSONDecoder(parse_constant=_reject)


def _decision_object(text: str) -> dict[str, Any]:
    """The JSON object in a model's answer that holds a `choice` (else the first object): read at each `{` in turn,
    so reasoning, a code fence or braces around the JSON do not hide it."""
    first: dict[str, Any] | None = None
    start = text.find("{")
    for _ in range(MAX_OBJECTS):
        if start < 0:
            break
        try:
            found, _end = _DECODER.raw_decode(text, start)
        except ValueError:
            found = None
        if isinstance(found, dict):
            if "choice" in found:
                return found
            first = found if first is None else first
        start = text.find("{", start + 1)
    return first or {}


def decision(text: str, choices: list[str] | dict[str, str]) -> dict[str, Any]:
    """The decision in a model's answer: {choice, confidence, reason}; `choice` is None when the answer names no
    option (no JSON, or a name that is none of `choices`, in any case). The TypeScript twin (Mastra's flow.ts) reads
    every answer the same way."""
    found = _decision_object(text)
    raw = found.get("choice")
    choice = raw.strip() if isinstance(raw, str) else ""
    names = list(choices)
    folded = {n.lower(): n for n in reversed(names)}  # the first option of a name, whatever its case
    name = choice if choice in names else folded.get(choice.lower()) if choice else None
    given = found.get("confidence")
    value = math.nan
    if isinstance(given, int | float):  # a bool too: true is 1
        value = float(given) if not isinstance(given, int) or abs(given) < 2**1000 else math.inf
    elif isinstance(given, str) and _NUMBER.fullmatch(given.strip()):
        value = float(given.strip())
    confidence = min(1.0, max(0.0, value)) if math.isfinite(value) else None
    reason = found.get("reason")
    return {"choice": name, "confidence": confidence, "reason": reason[:500] if isinstance(reason, str) else ""}


def chosen(made: Any, default: str, min_confidence: float | None) -> str:
    """The path a decision takes: its choice, or `default` when it made none or is less sure than the minimum."""
    made = made if isinstance(made, dict) else {}
    confidence = made.get("confidence")
    unsure = min_confidence is not None and (not isinstance(confidence, int | float) or confidence < min_confidence)
    return default if unsure or not made.get("choice") else str(made["choice"])


def decide_prompt(prompt: str, choices: dict[str, str]) -> str:
    """What a Decide with AI step asks its model: the rendered question, the options and the answer's shape."""
    options = "\n".join(f"- {route}: {when}" for route, when in choices.items())
    return f"{prompt}\n\n" + DECIDE_INSTRUCTIONS.format(options=options)
