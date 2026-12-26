"""Outcome wizards (HELP-8): a business user answers three to five plain questions and gets a workflow that already
does the job: its trigger, its alert rules, a saved test and its connections picked, ready for the Go-live checklist
(services/go_live.py).

A recipe is a JSON file in `registry/recipes/` (`Recipe`): the questions, the template it starts from (or a
workflow of its own, `workflow`), and what the answers change and add:

- `set`: a step's setting gets an answer (`{"node", "path", "value"}`), or a piece of its text is replaced
  (`{"node", "path", "replace": [old, new]}`);
- `edits`: steps, connections between them, data fields and kit files put in or taken out (`Edit`): where the job
  differs by the app it uses;
- `guard_first`: a prompt-injection check before the first step, for workflows that take text from outside;
- `triggers`: what starts it (the first whose `when` matches): created switched off, the checklist turns it on;
- `alerts` and `results`: who gets an e-mail when it fails, and with each result;
- `tests`: saved tests (the first is the sample the wizard runs);
- `share`: where people use it (a website chat, Slack, Teams, an app): the checklist says what is left to do there.

Answers fill `{{ answers.<question> }}` (and `{{ answers.<question>.<part> }}`: a connection's `id` or `name`, a
time's `hour` or `minute`). A string that is only a placeholder takes the answer as it is (a list, a number, or
nothing: the setting is then left out); placeholders inside text are replaced by the answer's text. A chosen
channel or folder (`item`) has a part for each field its action takes (`{{ answers.channel.team_id }}`), and an
example of a reference number (`example`) is a pattern that finds others like it. Answers never
carry template markers (`{{`, `{%`, `{#`), so what a person types stays text in every prompt.
"""

from __future__ import annotations

import copy
import json
import re
from functools import cache, reduce
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from agentcanvas import i18n, schema_check
from agentcanvas.errors import InvalidInput
from agentcanvas.services import recipe_words as words
from agentcanvas.services.recipe_words import Say, as_written

RECIPES = Path(__file__).parents[1] / "registry" / "recipes"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
MARKERS = ("{{", "{%", "{#", "%}", "}}", "#}")
PLACEHOLDER = re.compile(r"\{\{ answers\.([a-z][a-z0-9_]*)(?:\.([a-z_]+))? \}\}")
MAX_EMAILS = 20
GUARD_ID = "n_recipe_guard"
EXAMPLE = re.compile(r"[A-Za-z0-9 #/_.:-]{3,40}")
MAX_ASKED = 7  # questions one person is asked, whatever they choose

QuestionKind = Literal["choice", "text", "emails", "connection", "knowledge_base", "members", "time", "timezone",
                       "item", "example", "table"]  # fmt: skip


class RecipeOption(BaseModel):
    value: str
    label: str
    help: str = ""
    connector: str | None = Field(
        default=None, description="the app this choice works through: its connection is shown, and who sets it up"
    )


class RecipeQuestion(BaseModel):
    """One question of a wizard, asked with a picker where there is one."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    kind: QuestionKind
    label: str
    help: str = ""
    required: bool = True
    default: str | None = None
    placeholder: str = ""
    long: bool = Field(default=False, description="text: several lines")
    max_length: int = Field(default=200, ge=1, le=4000)
    options: list[RecipeOption] = Field(default_factory=list, description="choice: the choices")
    connection_kinds: list[str] = Field(default_factory=list, description="connection: the kinds that fit")
    connector: str | None = Field(default=None, description="item: the app it is in")
    owner: str | None = Field(default=None, description="item: the action or trigger that will take it")
    field: str | None = Field(default=None, description="item: that action's field, chosen with its picker")
    when: dict[str, str | list[str]] = Field(
        default_factory=dict, description="asked only when these earlier answers are given (one of the values)"
    )

    @model_validator(mode="after")
    def _shape(self) -> RecipeQuestion:
        if self.kind == "choice" and not self.options:
            raise ValueError(f"question '{self.id}': a choice needs options")
        if self.kind == "connection" and not self.connection_kinds:
            raise ValueError(f"question '{self.id}': say which connection kinds fit")
        if self.kind == "item" and not (self.connector and self.owner and self.field):
            raise ValueError(f"question '{self.id}': say which app, action and field it is for")
        return self


class SetStep(BaseModel):
    node: str
    path: str = Field(description="inside the step, e.g. config.connection")
    value: Any = None
    replace: tuple[str, str] | None = None
    when: dict[str, str | list[str]] = Field(default_factory=dict)


class Edit(BaseModel):
    """Steps, edges, data fields and kit files put in or taken out. What is put in replaces what has the same id."""

    when: dict[str, str | list[str]] = Field(default_factory=dict)
    drop: list[str] = Field(default_factory=list, description="steps and edges, by id (a step takes its edges along)")
    drop_channels: list[str] = Field(default_factory=list)
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)
    channels: list[dict[str, Any]] = Field(default_factory=list)
    files: dict[str, tuple[str, str]] = Field(
        default_factory=dict, description="kit file -> [text, what replaces it]: the text must be there"
    )
    kit_text: dict[str, str] = Field(default_factory=dict, description="text replaced in the kit's tests and dataset")
    drop_files: list[str] = Field(default_factory=list, description="kit files left out: nothing runs them any more")
    passes: list[str] = Field(default_factory=list, description="steps the template's own saved tests now pass too")


class RecipeTrigger(BaseModel):
    kind: Literal["email", "form", "cron", "webhook", "app"]
    config: dict[str, Any] = Field(default_factory=dict)
    when: dict[str, str | list[str]] = Field(default_factory=dict)


class Rule(BaseModel):
    to: str = Field(description="the question whose e-mail addresses get it")
    events: list[Literal["success", "failure", "could_not_start", "recovery"]]
    fields: list[str] = Field(default_factory=list)
    note: str = ""


class RecipeTest(BaseModel):
    name: str
    input: dict[str, Any]
    expect: dict[str, Any] = Field(default_factory=dict)
    mocks: dict[str, Any] = Field(default_factory=dict)
    pins: dict[str, dict[str, Any]] = Field(
        default_factory=dict, description="step -> what it gives in this test, instead of running (an app not asked)"
    )
    when: dict[str, str | list[str]] = Field(default_factory=dict)


class Recipe(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    title: str
    outcome: str = Field(description="what it does, in one or two sentences")
    icon: str = "spark"
    order: int = 100
    name: str = Field(description="the new workflow's name")
    template: str | None = None
    workflow: dict[str, Any] | None = Field(default=None, description="a workflow of its own, instead of a template")
    skip_files: list[str] = Field(default_factory=list, description="kit files left out, by path prefix")
    questions: list[RecipeQuestion] = Field(min_length=1, max_length=16)
    set: list[SetStep] = Field(default_factory=list)
    edits: list[Edit] = Field(default_factory=list)
    guard_first: str | None = Field(default=None, description="the input field a prompt-injection check reads first")
    triggers: list[RecipeTrigger] = Field(default_factory=list)
    alerts: Rule | None = None
    results: Rule | None = None
    tests: list[RecipeTest] = Field(default_factory=list)
    share: str | None = Field(default=None, description="where people use it: website, slack, teams or app")
    apps: list[str] = Field(default_factory=list, description="the apps it always works through, by connector id")
    notes: list[str] = Field(default_factory=list, description="what to know before going live, in plain words")
    team_reads: list[str] = Field(
        default_factory=list, description="AI steps that write for the people here: they write in the wizard's language"
    )
    file_words: dict[str, list[str]] = Field(
        default_factory=dict, description="kit file -> pieces of it that make words people read, translated too"
    )

    @model_validator(mode="after")
    def _source(self) -> Recipe:
        if (self.template is None) == (self.workflow is None):
            raise ValueError(f"recipe '{self.key}': give a template or a workflow, not both")
        ids = [q.id for q in self.questions]
        if len(set(ids)) != len(ids):
            raise ValueError(f"recipe '{self.key}': two questions have the same id")
        return self

    def question(self, qid: str) -> RecipeQuestion | None:
        return next((q for q in self.questions if q.id == qid), None)


class QuestionOut(RecipeQuestion):
    picking: dict[str, Any] | None = Field(default=None, description="item: its picker, as for a step's field")
    fields: list[str] = Field(default_factory=list, description="item: every field the answer gives")
    addresses: dict[str, str] = Field(
        default_factory=dict,
        description="item: for a field that also takes the thing's web address, a pattern whose first group is the id",
    )


class RecipeOut(BaseModel):
    """A wizard as the gallery shows it: what it does, its questions, and what applying it makes."""

    key: str
    title: str
    outcome: str
    icon: str
    questions: list[QuestionOut]
    apps: list[str] = Field(default_factory=list, description="the apps it always works through")
    makes: list[str] = Field(description="what applying it makes, in plain words")
    notes: list[str]
    share: str | None


@cache
def _load() -> dict[str, Recipe]:
    out: dict[str, Recipe] = {}
    for p in sorted(RECIPES.glob("*.json")):
        r = Recipe.model_validate(json.loads(p.read_text(encoding="utf-8")))
        if r.key != p.stem:
            raise ValueError(f"{p.name}: its key is '{r.key}'")
        out[r.key] = r
    return dict(sorted(out.items(), key=lambda kv: (kv[1].order, kv[0])))


def all_recipes() -> dict[str, Recipe]:
    return _load()


def recipe(key: str) -> Recipe:
    from agentcanvas.errors import NotFound

    found = _load().get(key)
    if found is None:
        raise NotFound(i18n.said("recipe.notFound", name=key))
    return found


SHARES = ("website", "slack", "teams", "app")  # recipe.share.* in the message catalogue


def trigger_words(kind: str, locale: str = "en") -> str:
    return i18n.t(f"recipe.trigger.{kind}", locale)


def makes(r: Recipe, locale: str = "en") -> list[str]:
    """What applying the recipe makes, in the wizard's words."""
    out = [i18n.t("recipe.makes.workflow", locale, name=r.name)]
    kinds = list(dict.fromkeys(trigger_words(t.kind, locale) for t in r.triggers))
    if kinds:
        what = reduce(lambda a, b: i18n.t("recipe.makes.or", locale, a=a, b=b), kinds)
        out.append(i18n.t("recipe.makes.offUntilLive", locale, what=what))
    if r.alerts:
        out.append(i18n.t("recipe.makes.alerts", locale))
    if r.results:
        out.append(i18n.t("recipe.makes.results", locale))
    if r.tests:
        out.append(i18n.t("recipe.makes.test", locale))
    if r.share in SHARES:
        out.append(i18n.t("recipe.makes.share", locale, what=i18n.t(f"recipe.share.{r.share}", locale)))
    elif r.share:
        out.append(i18n.t("recipe.makes.shareAny", locale))
    return out


def texts(r: Recipe) -> list[str]:
    """Every text of the wizard itself a person reads. (What it makes says more: `build`, `trigger_of`, `tests_of`.)"""
    out = [r.title, r.outcome, r.name, *r.notes, *(rule.note for rule in (r.alerts, r.results) if rule)]
    for q in r.questions:
        out += [q.default or ""] if q.kind == "text" else []
        out += [q.label, q.help, q.placeholder, *(s for o in q.options for s in (o.label, o.help))]
    return [s for s in out if s]


def localized(r: Recipe, locale: str) -> Recipe:
    """The recipe with its texts in `locale` (i18n/recipes/), for showing it and for what is said of an answer."""

    def tr(text: str) -> str:
        return i18n.recipe_text(text, locale)

    def question(q: RecipeQuestion) -> RecipeQuestion:
        options = [o.model_copy(update={"label": tr(o.label), "help": tr(o.help)}) for o in q.options]
        return q.model_copy(update={
            "label": tr(q.label), "help": tr(q.help), "placeholder": tr(q.placeholder), "options": options,
            # words it starts with; any other default is a value (a choice, a time)
            "default": tr(q.default) if q.kind == "text" and q.default else q.default,
        })  # fmt: skip

    def rule(x: Rule | None) -> Rule | None:
        return x and x.model_copy(update={"note": tr(x.note)})

    return r.model_copy(update={
        "title": tr(r.title), "outcome": tr(r.outcome), "name": tr(r.name), "notes": [tr(n) for n in r.notes],
        "questions": [question(q) for q in r.questions], "alerts": rule(r.alerts), "results": rule(r.results),
    })  # fmt: skip


def out(r: Recipe, locale: str = "en") -> RecipeOut:
    r = localized(r, locale)
    return RecipeOut(
        key=r.key, title=r.title, outcome=r.outcome, icon=r.icon,
        questions=[_question_out(q) for q in r.questions], makes=makes(r, locale), apps=r.apps, notes=r.notes,
        share=r.share if r.share in SHARES else None,
    )  # fmt: skip


def item_fields(q: RecipeQuestion) -> list[str]:
    """What an `item` answer gives: its field, and those its picker needs first and the action takes (a channel's
    team)."""
    from agentcanvas.connectors.manifest import builtin

    m = builtin().get(q.connector or "")
    act = (m.action(q.owner or "") or m.trigger(q.owner or "")) if m else None
    props = (act.input_schema.get("properties") or {}) if act else {}
    if m is None or q.field not in props or (p := m.picker_of(q.owner or "", q.field or "")) is None:
        raise ValueError(f"question '{q.id}': {q.connector}.{q.owner} has no picker for '{q.field}'")
    return [*(n for n in p.needs if n in props), str(q.field)]


def item_extras(q: RecipeQuestion) -> list[str]:
    """What an `item` answer may give besides: what its picker finds along the way and the action takes when it is
    there (the drive a shared workbook is in)."""
    from agentcanvas.connectors.manifest import builtin

    m = builtin()[q.connector or ""]
    act = m.action(q.owner or "") or m.trigger(q.owner or "")
    p = m.picker_of(q.owner or "", q.field or "")
    return [n for n in (p.uses if p else []) if act and n in (act.input_schema.get("properties") or {})]


def _question_out(q: RecipeQuestion) -> QuestionOut:
    if q.kind != "item":
        return QuestionOut(**q.model_dump())
    from agentcanvas.connectors.manifest import builtin

    m = builtin()[q.connector or ""]
    act = m.action(q.owner or "") or m.trigger(q.owner or "")
    assert act is not None
    picking, fields = m.picking(act), item_fields(q)
    addresses = {f: a for f in fields if (a := picking.get(f, {}).get("address"))}
    return QuestionOut(**q.model_dump(), picking=picking[q.field or ""], fields=fields, addresses=addresses)


# ------------------------------------------------------------------------------------------------ answers ---
class Project(BaseModel):
    """What of the project the answers are checked against."""

    connections: list[dict[str, str]] = Field(default_factory=list, description="{id, name, kind}")
    knowledge_bases: list[str] = Field(default_factory=list)
    tables: list[str] = Field(default_factory=list, description="the project's tables, by name")


def _asked(q_when: dict[str, str | list[str]], answers: dict[str, Any]) -> bool:
    for qid, wanted in q_when.items():
        given = answers.get(qid)
        allowed = wanted if isinstance(wanted, list) else [wanted]
        if allowed == ["*"] and given not in (None, "", []):  # any answer
            continue
        if given not in allowed:
            return False
    return True


class _Wrong(Exception):
    """An answer that cannot be taken: a `recipe.wrong.*` message and its values."""

    def __init__(self, key: str, **values: Any) -> None:
        super().__init__(key)
        self.key, self.values = key, values


def _text(q: RecipeQuestion, v: Any) -> str:
    if not isinstance(v, str):
        raise _Wrong("text")
    v = v.strip()
    if len(v) > q.max_length:
        raise _Wrong("long", n=q.max_length)
    if any(m in v for m in MARKERS):
        raise _Wrong("markers", a="{{", b="{%")
    if not q.long and "\n" in v:
        raise _Wrong("oneLine")
    return v


def _emails(q: RecipeQuestion, v: Any) -> list[str]:
    items = v if isinstance(v, list) else re.split(r"[\s,;]+", v) if isinstance(v, str) else None
    if items is None:
        raise _Wrong("emails")
    found = list(dict.fromkeys(str(x).strip().lower() for x in items if str(x).strip()))
    bad = [x for x in found if not EMAIL.match(x) or len(x) > 320]
    if bad:
        raise _Wrong("email", given=bad[0][:80])
    if len(found) > MAX_EMAILS:
        raise _Wrong("manyEmails", n=MAX_EMAILS)
    return found


def _item(q: RecipeQuestion, v: Any) -> dict[str, Any]:
    """A chosen channel or folder: {field: value} for the action's fields (just the id when it takes only one), each
    as the action accepts it. `label`, its name, is only for people."""
    from agentcanvas.connectors.manifest import builtin

    fields, extras = item_fields(q), item_extras(q)
    if isinstance(v, str) and len(fields) == 1:
        v = {fields[0]: v}
    if (
        not isinstance(v, dict)
        or not set(v) <= {*fields, *extras, "label"}
        or not all(isinstance(x, str) for x in v.values())
    ):
        raise _Wrong("item", fields=", ".join(f.replace("_", " ") for f in fields))
    given = {k: x.strip() for k, x in v.items()}
    m = builtin()[q.connector or ""]
    act = m.action(q.owner or "") or m.trigger(q.owner or "")
    props = act.input_schema["properties"] if act else {}
    extras = [n for n in extras if given.get(n)]
    for name in [*fields, *extras]:
        x = given.get(name, "")
        pattern = props[name].get("pattern")
        if (
            not x
            or len(x) > min(1000, props[name].get("maxLength", 1000))
            or any(k in x for k in MARKERS)
            or (pattern and not schema_check.fits(pattern, x))
        ):
            raise _Wrong("item", fields=name.replace("_", " "))
    label = given.get("label", "")[:200]
    return {k: given[k] for k in [*fields, *extras]} | {
        "text": label if label and not any(k in label for k in MARKERS) else "it"
    }


def _example(q: RecipeQuestion, v: Any) -> dict[str, str]:
    """An example of a reference number, as a pattern for others like it: the same letters-digits shape, where a
    number may have grown by two digits. It goes into a script's text: letters, digits and -#/_.: only."""
    text = _text(q, v)
    if not EXAMPLE.fullmatch(text) or not any(c.isdigit() for c in text):
        raise _Wrong("example")
    shape = ""
    for run in re.finditer(r"[A-Z]+|[a-z]+|\d+|.", text):
        s = run.group(0)
        n = len(s)
        shape += (f"\\d{{{n},{n + 2}}}" if s.isdigit() else f"[A-Z]{{{n}}}" if s.isupper()
                  else f"[a-z]{{{n}}}" if s.islower() else re.escape(s))  # fmt: skip
    return {"text": text, "pattern": rf"(?<!\w){shape}(?!\w)"}


def _one(q: RecipeQuestion, v: Any, project: Project) -> Any:
    """An answer as the recipe uses it (None: not given)."""
    if v is None or v == "" or v == []:
        return None
    if q.kind == "choice":
        if v not in {o.value for o in q.options}:
            raise _Wrong("choice", options=", ".join(o.label for o in q.options))
        return v
    if q.kind == "text":
        return _text(q, v) or None
    if q.kind in ("emails", "members"):
        return _emails(q, v) or None
    if q.kind == "connection":
        conn = next((c for c in project.connections if c["id"] == v), None)
        if conn is None:
            raise _Wrong("connection")
        if conn["kind"] not in q.connection_kinds:
            raise _Wrong("connectionKind", name=conn["name"])
        return dict(conn)
    if q.kind == "knowledge_base":
        if v not in project.knowledge_bases:
            raise _Wrong("knowledge")
        return v
    if q.kind == "table":
        if v not in project.tables:
            raise _Wrong("table")
        return v
    if q.kind == "item":
        return _item(q, v)
    if q.kind == "example":
        return _example(q, v)
    if q.kind == "time":
        m = TIME.match(str(v).strip())
        if not m:
            raise _Wrong("time")
        return {"hour": int(m.group(1)), "minute": int(m.group(2)), "text": f"{int(m.group(1)):02d}:{m.group(2)}"}
    if q.kind == "timezone":
        from agentcanvas.services.triggers import zone

        try:
            zone(str(v))
        except ValueError as exc:
            raise _Wrong("zone", why=str(exc)) from None
        return str(v)
    raise _Wrong("kind")  # pragma: no cover - the model allows no other


def check_answers(r: Recipe, given: dict[str, Any], project: Project, locale: str = "en") -> dict[str, Any]:
    """The answers, checked and resolved, in the questions' order; a question not asked (its `when`) is left out.
    A question left empty takes its default; a required one still empty is refused."""
    unknown = set(given) - {q.id for q in r.questions}
    if unknown:
        raise InvalidInput(i18n.t("recipe.wrong.question", locale, name=sorted(unknown)[0]))
    answers: dict[str, Any] = {}
    plain: dict[str, Any] = {}  # the answers as given, for the next questions' `when`
    for q in r.questions:
        if not _asked(q.when, plain):
            continue
        raw = given.get(q.id)
        if raw is None or raw == "" or raw == []:
            raw = q.default
        try:
            value = _one(q, raw, project)
        except _Wrong as exc:
            raise InvalidInput(f"{q.label}: {i18n.t(f'recipe.wrong.{exc.key}', locale, **exc.values)}") from None
        if value is None and q.required:
            raise InvalidInput(i18n.t("recipe.wrong.missing", locale, question=q.label))
        answers[q.id] = value
        plain[q.id] = raw
    return answers


# --------------------------------------------------------------------------------------------------- fill ---
_DROP = object()


def _value(answers: dict[str, Any], qid: str, part: str | None) -> Any:
    if qid not in answers:
        return None
    v = answers[qid]
    if isinstance(v, dict):
        return v.get(part or ("name" if "name" in v else "text"))
    if part:
        raise InvalidInput(f"the answer '{qid}' has no part '{part}'")
    return v


def _as_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    return str(v)


def fill(value: Any, answers: dict[str, Any]) -> Any:
    """`value` with the answers put in (see the module's docstring); a setting whose answer is not given is left
    out of the dict or list it is in."""
    if isinstance(value, str):
        whole = PLACEHOLDER.fullmatch(value)
        if whole:
            v = _value(answers, whole.group(1), whole.group(2))
            return _DROP if v is None or v == [] else v
        return PLACEHOLDER.sub(lambda m: _as_text(_value(answers, m.group(1), m.group(2))), value)
    if isinstance(value, dict):
        filled = {k: fill(v, answers) for k, v in value.items()}
        return {k: v for k, v in filled.items() if v is not _DROP}
    if isinstance(value, list):
        return [v for v in (fill(x, answers) for x in value) if v is not _DROP]
    return value


def filled(value: Any, answers: dict[str, Any]) -> Any:
    """`fill`, with None for a value whose answer is not given."""
    v = fill(value, answers)
    return None if v is _DROP else v


# ---------------------------------------------------------------------------------------------- the doc ---
def _node(doc: dict[str, Any], node_id: str) -> dict[str, Any]:
    node = next((n for n in doc.get("nodes", []) if n.get("id") == node_id), None)
    if node is None:
        raise ValueError(f"the workflow has no step '{node_id}'")
    return node


def _set_path(node: dict[str, Any], path: str, value: Any) -> None:
    keys = path.split(".")
    trail = [node]
    for k in keys[:-1]:
        trail.append(trail[-1].setdefault(k, {}))
        if not isinstance(trail[-1], dict):
            raise ValueError(f"'{path}' is not a setting of the step")
    if value is None:
        trail[-1].pop(keys[-1], None)
        for parent, k in zip(reversed(trail[:-1]), reversed(keys[:-1]), strict=True):  # no empty settings left
            if parent.get(k) == {}:
                parent.pop(k)
    else:
        trail[-1][keys[-1]] = value


def _get_path(node: dict[str, Any], path: str) -> Any:
    cur: Any = node
    for k in path.split("."):
        cur = cur.get(k) if isinstance(cur, dict) else None
    return cur


def _guard_first(doc: dict[str, Any], field: str, say: Say) -> None:
    """A prompt-injection check before the first step: the run stops when `field` tries to give the AI orders."""
    if any(n.get("type") == "guard.injection" for n in doc.get("nodes", [])):
        return  # the template checks already
    first = [e for e in doc.get("edges", []) if e.get("kind", "flow") == "flow" and e["source"].get("node") == "START"]
    for e in first:
        e["source"] = {"node": GUARD_ID}
    doc["nodes"].insert(0, {
        "id": GUARD_ID, "type": "guard.injection", "name": "check_for_injection",
        "label": say("Check for prompt injection"), "config": {"input": field, "on_fail": "stop"},
    })  # fmt: skip
    doc["edges"].insert(0, {
        "id": "e_recipe_guard", "kind": "flow", "source": {"node": "START"}, "target": {"node": GUARD_ID},
    })  # fmt: skip


def _drop(doc: dict[str, Any], ids: set[str]) -> None:
    def touches(e: dict[str, Any]) -> bool:
        return e.get("id") in ids or e["source"].get("node") in ids or e["target"].get("node") in ids

    for part in ("nodes", "resources"):
        doc[part] = [x for x in doc.get(part, []) if x.get("id") not in ids]
    doc["edges"] = [e for e in doc.get("edges", []) if not touches(e)]


def _put(items: list[dict[str, Any]], new: list[dict[str, Any]], key: str) -> None:
    for x in new:
        at = next((i for i, y in enumerate(items) if y.get(key) == x.get(key)), None)
        if at is None:
            items.append(x)
        else:
            items[at] = x


def _write_in(doc: dict[str, Any], node_id: str, order: str) -> None:
    """Tell an AI step which language to write in: its instructions are in English, and so its text would be."""
    node = _node(doc, node_id)
    path = next((p for p in ("config.system_prompt", "config.prompt") if isinstance(_get_path(node, p), str)), None)
    if path is None:
        raise ValueError(f"step '{node_id}' has no instructions for an AI")
    _set_path(node, path, f"{order}\n\n{_get_path(node, path)}")


def _edit(doc: dict[str, Any], e: Edit, answers: dict[str, Any], say: Say) -> None:
    there = {x["id"] for part in ("nodes", "edges", "resources") for x in doc.get(part, [])}
    if gone := set(e.drop) - there:
        raise ValueError(f"the workflow has no '{sorted(gone)[0]}' to take out")
    _drop(doc, set(e.drop))
    channels = doc.setdefault("state", {}).setdefault("channels", [])
    channels[:] = [c for c in channels if c.get("name") not in e.drop_channels]
    _put(doc["nodes"], fill(words.tell_nodes(copy.deepcopy(e.nodes), say), answers), "id")
    _put(doc["edges"], fill(copy.deepcopy(e.edges), answers), "id")
    _put(channels, words.tell_channels(copy.deepcopy(e.channels), say), "name")
    kit = (doc.get("metadata") or {}).get("kit") or {}
    files = kit.get("files") or {}
    for path, (old, new) in e.files.items():
        if old not in files.get(path, ""):
            raise ValueError(f"the kit's {path} has no '{old}'")
        files[path] = files[path].replace(old, str(fill(new, answers)))
    if gone := set(e.drop_files) - set(files):
        raise ValueError(f"the kit has no '{sorted(gone)[0]}' to leave out")
    for path in e.drop_files:
        del files[path]
    for old, new in e.kit_text.items():
        text = json.dumps(str(fill(new, answers)))[1:-1]
        for part in ("tests", "dataset"):
            if part in kit:
                kit[part] = json.loads(json.dumps(kit[part]).replace(json.dumps(old)[1:-1], text))
    if "tests" in kit:
        routes = [(t, (t.get("expect") or {}).get("route")) for t in kit["tests"]]
        kit["tests"] = [t for t, route in routes if not set(route or []) & set(e.drop)]
        for _, route in routes:
            if route is not None:
                route.extend(e.passes)


def build(
    r: Recipe, answers: dict[str, Any], template_doc: dict[str, Any] | None, locale: str = i18n.DEFAULT,
    say: Say | None = None,
) -> dict[str, Any]:  # fmt: skip
    """The workflow document the answers make (a template's, still with its gallery metadata and kit), with what people
    read of it in `locale` (`say` in its place: another way to translate)."""
    say = say or words.in_language(locale)
    source = template_doc if r.template else r.workflow
    if source is None:
        raise InvalidInput(i18n.said("recipe.noTemplate", name=str(r.template)))
    doc = fill(words.tell_doc(copy.deepcopy(source), say), answers)  # a recipe's own workflow may name answers anywhere
    plain = {k: _plain(v) for k, v in answers.items()}
    for e in r.edits:
        if _asked(e.when, plain):
            _edit(doc, e, answers, say)
    for step in r.set:
        if not _asked(step.when, plain):
            continue
        node = _node(doc, step.node)
        read = words.read_by_people(node, step.path)
        if step.replace is not None:
            old, new = (say(s) if read and words.worded(s) else s for s in step.replace)
            text = _get_path(node, step.path)
            if not isinstance(text, str) or old not in text:
                raise ValueError(f"step '{step.node}' has no '{old}' in {step.path}")
            _set_path(node, step.path, text.replace(old, str(fill(new, answers))))
        else:
            value = say(step.value) if read and words.worded(step.value) else step.value
            _set_path(node, step.path, filled(value, answers))
    for path, pieces in r.file_words.items():
        files = doc["metadata"]["kit"]["files"]
        for piece in pieces:
            if piece not in files[path]:
                raise ValueError(f"the kit's {path} has no '{piece}'")
            files[path] = files[path].replace(piece, say(piece))
    if locale != i18n.DEFAULT:
        for node_id in r.team_reads:
            _write_in(doc, node_id, i18n.t("recipe.writeIn", locale))
    if r.guard_first:
        _guard_first(doc, r.guard_first, say)
    if r.template:  # what this job does, not what its template did: the report no longer comes from "your Python code"
        doc["description"] = localized(r, locale).outcome
    meta = doc.setdefault("metadata", {})
    kit = meta.get("kit")
    if isinstance(kit, dict):
        if r.skip_files and isinstance(kit.get("files"), dict):
            kit["files"] = {p: c for p, c in kit["files"].items() if not p.startswith(tuple(r.skip_files))}
        if r.triggers:
            kit.pop("triggers", None)  # the wizard's trigger instead of the template's
    meta["recipe"] = {"key": r.key, **({"share": filled(r.share, answers)} if r.share else {})}
    return doc


def apps_of(r: Recipe, answers: dict[str, Any]) -> list[str]:
    """The apps the choices made work through."""
    found = [o.connector for q in r.questions for o in q.options if o.connector and answers.get(q.id) == o.value]
    return list(dict.fromkeys([*r.apps, *found]))


def _plain(v: Any) -> Any:
    """An answer as `when` compares it: a connection by its id, anything else as it is."""
    return v.get("id") if isinstance(v, dict) and "id" in v else v


def trigger_of(r: Recipe, answers: dict[str, Any], say: Say = as_written) -> RecipeTrigger | None:
    """The recipe's trigger for these answers, filled in; a form speaks the language of `say`."""
    plain = {k: _plain(v) for k, v in answers.items()}
    for t in r.triggers:
        if _asked(t.when, plain):
            return RecipeTrigger(
                kind=t.kind, config=fill(words.tell_trigger(t.kind, copy.deepcopy(t.config), say), answers)
            )
    return None


def tests_of(r: Recipe, answers: dict[str, Any], say: Say = as_written) -> list[RecipeTest]:
    plain = {k: _plain(v) for k, v in answers.items()}

    def told(t: RecipeTest) -> dict[str, Any]:
        d = t.model_dump()
        return {**d, "name": say(t.name), "input": words.tell_input(d["input"], say)}

    return [RecipeTest.model_validate(fill(told(t), answers)) for t in r.tests if _asked(t.when, plain)]


def recipients(rule: Rule | None, answers: dict[str, Any]) -> list[str]:
    if rule is None:
        return []
    v = answers.get(rule.to)
    return list(v) if isinstance(v, list) else []


def validate_all() -> list[str]:
    """Problems with the recipes on this server (tests; a broken file fails at load)."""
    problems = []
    try:
        loaded = _load()
    except (ValidationError, ValueError) as exc:
        return [str(exc)]
    for r in loaded.values():
        ids = {q.id for q in r.questions}
        text = json.dumps(r.model_dump())
        for m in PLACEHOLDER.finditer(text):
            if m.group(1) not in ids:
                problems.append(f"{r.key}: '{m.group(1)}' is not one of its questions")
        for q in r.questions:
            for qid in q.when:
                if qid not in ids:
                    problems.append(f"{r.key}: question '{q.id}' depends on unknown '{qid}'")
            if q.kind == "item":
                item_fields(q)
    return problems
