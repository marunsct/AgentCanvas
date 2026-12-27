"""Config rules: JSON Schema validation, expressions and templates, secrets."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from typing import Any

from jinja2 import TemplateSyntaxError, meta, nodes
from jinja2.sandbox import SandboxedEnvironment

from agentcanvas import schema_check
from agentcanvas.expr import ExpressionError, check_condition
from agentcanvas.ir.models import SECRET_NAME
from agentcanvas.validation.analysis import SECRET_PATTERNS, iter_formatted, iter_strings, plain_secrets
from agentcanvas.validation.engine import Diagnostic, ValidationContext, error, rule, warning

_jinja = SandboxedEnvironment()
# what a value in a template can be asked for: `{{ state.name.upper() }}`
_METHODS = {
    n for t in (str, bytes, int, float, list, tuple, dict, set, date, datetime, time, timedelta) for n in dir(t)
}
_GLOBALS = set(_jinja.globals) - {"lipsum"}  # runs leave it out (`expr`)
_LOOP = {"caller", "super", "loop", "varargs", "kwargs"}


def _unknown_in_template(tree: nodes.Template) -> str | None:
    """A filter, a test, a function or a method templates do not have. The first two stop a run even where a value is
    missing; a method no kind of value has can never work."""
    for f in tree.find_all((nodes.Filter, nodes.Test)):
        kind, known = ("filter", _jinja.filters) if isinstance(f, nodes.Filter) else ("test", _jinja.tests)
        if f.name not in known:
            return f"templates have no {kind} '{f.name}'"
    calls = list(tree.find_all(nodes.Call))
    undeclared = meta.find_undeclared_variables(tree) if calls else set()
    for call in calls:
        if isinstance(call.node, nodes.Name) and call.node.name in undeclared - _GLOBALS - _LOOP:
            return f"templates have no {call.node.name}()"
        if isinstance(call.node, nodes.Getattr) and call.node.attr not in _METHODS and not _of_jinja(call.node.node):
            return f"templates have no .{call.node.attr}()"
    return None


def _of_jinja(node: nodes.Node) -> bool:
    """`loop.cycle(…)`, `ns.x()`: a helper of the template language itself, not a value of the run."""
    return isinstance(node, nodes.Name) and node.name not in ("state", "args", "input", "item")


def _label(schema: dict, at: list) -> str:
    """The setting at a config path as the inspector names it: "Rules 2, Condition" for `cases[1].when`."""
    parts: list[str] = []
    for p in at:
        if isinstance(p, int):
            below = schema.get("items")
            parts[-1:] = [f"{parts[-1]} {p + 1}"] if parts else [str(p + 1)]
        else:
            below = schema.get("properties", {}).get(p, schema.get("additionalProperties"))
            parts.append((isinstance(below, dict) and below.get("title")) or str(p))
        schema = below if isinstance(below, dict) else {}
    return ", ".join(parts)


def _names(required: Any) -> list[str]:
    return [str(n) for n in required]


@rule
def config_matches_schema(ctx: ValidationContext) -> Iterator[Diagnostic]:
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        m = ctx.manifest(el)
        if m is None:
            continue
        # an organisation's own connector brings the schema of its steps with it
        for err in sorted(schema_check.errors(m.config_schema, el.config), key=lambda e: list(e.absolute_path)):
            at = list(err.absolute_path)
            missing = err.validator == "required"
            if missing:  # one error per name; the setting is the one that is not there, not the object around it
                at.append(next(p for p in _names(err.validator_value) if err.message.startswith(repr(p))))
            path = "config" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in at)
            label = _label(m.config_schema, at)
            if missing or (err.instance == "" and err.validator in ("minLength", "pattern")):
                said = f"'{el.name}' needs “{label}”"
            else:
                said = f"'{el.name}': “{label}”: {err.message}" if label else f"'{el.name}': {err.message}"
            yield error("E004", said, node_id=el.id, path=path)


@rule
def embedded_schemas(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """Config values with format `json_schema` (structured output, input forms) must be valid JSON Schemas."""
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        m = ctx.manifest(el)
        if m is None:
            continue
        for key, prop in m.config_schema.get("properties", {}).items():
            value = el.config.get(key)
            if prop.get("format") != "json_schema" or not isinstance(value, dict) or not value:
                continue
            if why := schema_check.problem(value):
                yield error(
                    "E004",
                    f"'{el.name}': {key} is not a valid JSON Schema: {why}",
                    node_id=el.id,
                    path=f"config.{key}",
                )
            if key == "response_format" and value.get("type", "object") != "object":
                yield error(
                    "E004",
                    f"'{el.name}': structured output must be an object schema",
                    node_id=el.id,
                    path=f"config.{key}",
                )


@rule
def expressions_compile(ctx: ValidationContext) -> Iterator[Diagnostic]:
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        m = ctx.manifest(el)
        if m is None:
            continue
        for path, fmt, value in iter_formatted(m.config_schema, el.config):
            if fmt == "cel":
                try:
                    check_condition(value)
                except ExpressionError as exc:
                    yield error("E013", f"'{el.name}': {exc}", node_id=el.id, path=path)
            elif fmt in ("prompt", "template", "url_template"):
                try:
                    unknown = _unknown_in_template(_jinja.parse(value))
                except TemplateSyntaxError as exc:
                    unknown = exc.message
                if unknown:
                    yield error("E014", f"'{el.name}': template error: {unknown}", node_id=el.id, path=path)


@rule
def saved_prompts_fill_prompt_settings(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """E133: a block names a saved prompt (AIQ-10) for a setting that is not one of its prompts."""
    from agentcanvas.services.prompts import prompt_fields

    for n in ctx.wf.nodes:
        if not n.prompts:
            continue
        m = ctx.manifest(n)
        if m is None:
            continue
        allowed = prompt_fields(m.config_schema)
        for field in sorted(set(n.prompts) - allowed):
            where = f"; it can for {', '.join(sorted(allowed))}" if allowed else ""
            message = f"'{n.name}': a saved prompt cannot fill '{field}'{where}"
            yield error("E133", message, node_id=n.id, path=f"prompts.{field}")


@rule
def no_secret_literals(ctx: ValidationContext) -> Iterator[Diagnostic]:
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        for path, s in iter_strings(el.config):
            if any(p.search(s) for p in SECRET_PATTERNS):
                yield error(
                    "E050",
                    f"'{el.name}': a secret-looking value is written inline",
                    node_id=el.id,
                    path=path,
                    hint='store it as a project secret and reference it as {"$secret": "NAME"}',
                )


@rule
def plain_text_keys(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W021: a header or environment value that looks like a key, typed in: runs work, exports refuse it."""
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        for key, name in plain_secrets(el.config):
            what = "header" if key == "headers" else "environment variable"
            yield warning(
                "W021",
                f"'{el.name}': the {what} {name} is typed in as plain text; an export would carry it, so exports "
                "refuse it",
                node_id=el.id,
                path=f"config.{key}.{name}",
                hint='store it as a project secret and reference it as {"$secret": "NAME"}',
            )


def _secret_refs(value: object, path: str = "config") -> Iterator[tuple[str, object]]:
    if isinstance(value, dict):
        if "$secret" in value:
            yield path, value["$secret"]
            return
        for k, v in value.items():
            yield from _secret_refs(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _secret_refs(v, f"{path}[{i}]")


@rule
def secret_names(ctx: ValidationContext) -> Iterator[Diagnostic]:
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        for path, name in _secret_refs(el.config):
            if not isinstance(name, str) or not SECRET_NAME.fullmatch(name):
                yield error(
                    "E051",
                    f"'{el.name}': secret name {name!r} is not a variable name",
                    node_id=el.id,
                    path=path,
                    hint="use letters, digits and _ (e.g. OPENAI_API_KEY): exports read secrets from the environment",
                )


@rule
def prompts_get_the_data(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W035: Ask AI sends its prompt and nothing else, so one that names no data field gives the same answer whatever
    the run was started with ("Write a polite reply" to a message it never sees)."""
    channels = ctx.wf.state.channels
    if not any(c.io in ("in", "inout") for c in channels) or any("file" in str(c.type) for c in channels):
        return  # nothing to pass on; or the files are shown to the AI without being named
    for n in ctx.wf.nodes:
        prompt = n.config.get("prompt")
        if n.type != "core.llm" or n.disabled or not isinstance(prompt, str) or not prompt.strip():
            continue
        if "{{" not in prompt and "{%" not in prompt:
            yield warning(
                "W035",
                f"'{n.name}' passes no data to the AI: its prompt names no data field, so the input is not seen",
                node_id=n.id,
                path="config.prompt",
                hint="insert the field it is about, e.g. {{ state.message }}",
            )


@rule
def text_has_no_fields(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W036: Ask AI saves its answer as text, also when the prompt asks for JSON, so a later step that reads a field of
    it (`state.score.tier`) fails the run. (A method of a text, `state.answer.contains("x")`, is fine.)"""
    writers = {str(n.config.get("output")): n for n in ctx.wf.nodes if n.type == "core.llm" and not n.disabled}
    several = [w for n in ctx.wf.nodes for w in [n.config.get("output")] if n.type != "core.llm" and w in writers]
    for name in several:  # another step may fill it with an object
        writers.pop(str(name), None)
    if not writers:
        return
    read = re.compile(r"\bstate\.(" + "|".join(map(re.escape, writers)) + r")(?:\.(\w+)\b(?!\s*\()|\[)")
    told = set()
    for n in ctx.wf.nodes:
        for _, text in iter_strings(n.config):
            for m in read.finditer(text):
                step = writers[m[1]]
                if n.disabled or step.id in told:
                    continue
                told.add(step.id)
                yield warning(
                    "W036",
                    f"'{n.name}' reads a field inside '{m[1]}', but '{step.name}' saves it as text, which has none",
                    node_id=step.id,
                    path="config.output",
                    hint="use an AI Agent with an answer format: it fills structured_response with the fields",
                )
