"""What each route's code can reach, read from the code itself: the functions its endpoint calls, those they call, and
so on, through the services handed to it, made by it or kept in `app.state`. Used by test_side_effect_permissions.py to
find every route that writes something besides what it is for.

It follows names, so it finds a little too much (two classes with a method of one name) and nothing chosen at run
time (a table of handlers); each such place says so in the test's lists."""

from __future__ import annotations

import ast
import functools
import importlib
import inspect
import textwrap
import types
import typing
from collections.abc import Iterator
from typing import Any

from fastapi.routing import iter_route_contexts

from agentcanvas.db import models

PACKAGE = "agentcanvas"
WORKSPACES = {"ws", "here", "workspace"}  # what a project's workspace is called where it is written
CODE = "workspace files"


def _ours(o: Any) -> bool:
    return str(getattr(o, "__module__", "")).startswith(PACKAGE)


def _codes(code: types.CodeType) -> Iterator[types.CodeType]:
    yield code
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            yield from _codes(const)


def _classes(hint: Any) -> Iterator[type]:
    if isinstance(hint, type) and _ours(hint):
        yield hint
    for arg in typing.get_args(hint):
        yield from _classes(arg)


def _method(cls: type, name: str) -> types.FunctionType | None:
    found = inspect.getattr_static(cls, name, None)
    if isinstance(found, classmethod | staticmethod):
        found = found.__func__
    return found if isinstance(found, types.FunctionType) and _ours(found) else None


def _hints(f: Any) -> dict[str, Any]:
    try:
        return typing.get_type_hints(f)
    except (NameError, AttributeError, TypeError):  # a name only type checkers import
        return {}


class Reach:
    def __init__(self, app: Any, written: set[str]):
        """`written`: the names of the database models whose writes to look for."""
        self.written = written
        self.state = {k: type(v) for k, v in app.state._state.items() if _ours(type(v))}
        self._calls = functools.lru_cache(None)(self._read)

    def _named(self, f: types.FunctionType, names: set[str]) -> Iterator[Any]:
        """The functions and classes of ours that `f` names: its module's, or imported inside it."""
        modules = [importlib.import_module(n) for n in names if n.startswith(PACKAGE + ".")]
        todo = [f.__globals__.get(n) for n in names] + [getattr(m, n, None) for m in modules for n in names]
        for o in todo:
            if isinstance(o, types.ModuleType) and o.__name__.startswith(PACKAGE):
                yield from (x for n in names if _ours(x := getattr(o, n, None)))
            elif isinstance(o, type | types.FunctionType) and _ours(o):
                yield o

    def _read(self, f: types.FunctionType) -> tuple[tuple[types.FunctionType, ...], frozenset[str]]:
        calls: list[types.FunctionType] = []
        for code in _codes(f.__code__):
            names = set(code.co_names)
            classes: set[type] = set()
            for o in self._named(f, names):
                if isinstance(o, types.FunctionType):
                    calls.append(o)
                    classes |= set(_classes(_hints(o).get("return")))
                elif isinstance(o, type):
                    classes.add(o)
                    if (init := _method(o, "__init__")) is not None:
                        calls.append(init)
            if "state" in names:
                classes |= {self.state[n] for n in names & set(self.state)}
            for hint in _hints(f).values():
                classes |= set(_classes(hint))
            owner = f.__globals__.get(f.__qualname__.split(".")[0])
            if isinstance(owner, type):
                classes.add(owner)
            calls += [m for c in classes if c.__module__ != models.__name__ for n in names if (m := _method(c, n))]
        return tuple(dict.fromkeys(calls)), self._writes(f)

    def _writes(self, f: types.FunctionType) -> frozenset[str]:
        """The models `f` makes a row of, or names in an insert, update or delete, and workspace files."""
        found: set[str] = set()
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(f)))
        except (OSError, SyntaxError):  # made at run time (a dataclass's own methods): it writes nothing
            return frozenset()
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            name = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
            if name in self.written and f.__globals__.get(name) in (None, getattr(models, name)):
                found.add(name)
            first = n.args[0] if n.args else None
            if name in ("insert", "update", "delete") and isinstance(first, ast.Name) and first.id in self.written:
                found.add(first.id)
            if (
                isinstance(n.func, ast.Attribute)
                and name in ("write", "delete", "move")
                and isinstance(n.func.value, ast.Name)
                and n.func.value.id in WORKSPACES
            ):
                found.add(CODE)
        return frozenset(found)

    def writes(self, endpoint: Any) -> dict[str, str]:
        """What the endpoint can write, each with the shortest way there."""
        found: dict[str, str] = {}
        todo = [(inspect.unwrap(endpoint), "")]
        seen = set()
        while todo:
            f, path = todo.pop(0)
            if f in seen or not isinstance(f, types.FunctionType):
                continue
            seen.add(f)
            path = f"{path} > {f.__qualname__}" if path else f.__qualname__
            calls, writes = self._calls(f)
            for w in writes:
                found.setdefault(w, path)
            todo += [(c, path) for c in calls]
        return found


def endpoints(app: Any) -> Iterator[tuple[str, str, Any]]:
    """Every route that changes something: (method, path without /v1, endpoint)."""
    for r in iter_route_contexts(app.routes):
        for method in sorted((getattr(r, "methods", None) or set()) - {"GET", "HEAD", "OPTIONS"}):
            yield method, r.path.removeprefix("/v1"), r.endpoint
