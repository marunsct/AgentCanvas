"""Outcome wizards (HELP-8): a business user answers three to five plain questions and gets a workflow that already
does the job: its trigger, its alert rules, a saved test and its connections picked, ready for the Go-live checklist
(services/go_live.py).

A recipe is a JSON file in `registry/recipes/` (`Recipe`): the questions, the template it starts from (or a
workflow of its own, `workflow`), and what the answers change and add:

- `set`: a step's setting gets an answer (`{"node", "path", "value"}`), or a piece of its text is replaced
  (`{"node", "path", "replace": [old, new]}`);
- `guard_first`: a prompt-injection check before the first step, for workflows that take text from outside;
- `triggers`: what starts it (the first whose `when` matches): created switched off, the checklist turns it on;
- `alerts` and `results`: who gets an e-mail when it fails, and with each result;
- `tests`: saved tests (the first is the sample the wizard runs);
- `share`: where people use it (a website chat, Slack, Teams, an app): the checklist says what is left to do there.

Answers fill `{{ answers.<question> }}` (and `{{ answers.<question>.<part> }}`: a connection's `id` or `name`, a
time's `hour` or `minute`). A string that is only a placeholder takes the answer as it is (a list, a number, or
nothing: the setting is then left out); placeholders inside text are replaced by the answer's text. Answers never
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

from agentcanvas import i18n
from agentcanvas.errors import InvalidInput

RECIPES = Path(__file__).parents[1] / "registry" / "recipes"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
MARKERS = ("{{", "{%", "{#", "%}", "}}", "#}")
PLACEHOLDER = re.compile(r"\{\{ answers\.([a-z][a-z0-9_]*)(?:\.([a-z_]+))? \}\}")
MAX_EMAILS = 20
GUARD_ID = "n_recipe_guard"

QuestionKind = Literal["choice", "text", "emails", "connection", "knowledge_base", "members", "time", "timezone"]


class RecipeOption(BaseModel):
    value: str
    label: str
    help: str = ""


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
    when: dict[str, str | list[str]] = Field(
        default_factory=dict, description="asked only when these earlier answers are given (one of the values)"
    )

    @model_validator(mode="after")
    def _shape(self) -> RecipeQuestion:
        if self.kind == "choice" and not self.options:
            raise ValueError(f"question '{self.id}': a choice needs options")
        if self.kind == "connection" and not self.connection_kinds:
            raise ValueError(f"question '{self.id}': say which connection kinds fit")
        return self


class SetStep(BaseModel):
    node: str
    path: str = Field(description="inside the step, e.g. config.connection")
    value: Any = None
    replace: tuple[str, str] | None = None
    when: dict[str, str | list[str]] = Field(default_factory=dict)


class RecipeTrigger(BaseModel):
    kind: Literal["email", "form", "cron", "webhook"]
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
    questions: list[RecipeQuestion] = Field(min_length=1, max_length=8)
    set: list[SetStep] = Field(default_factory=list)
    guard_first: str | None = Field(default=None, description="the input field a prompt-injection check reads first")
    triggers: list[RecipeTrigger] = Field(default_factory=list)
    alerts: Rule | None = None
    results: Rule | None = None
    tests: list[RecipeTest] = Field(default_factory=list)
    share: str | None = Field(default=None, description="where people use it: website, slack, teams or app")
    notes: list[str] = Field(default_factory=list, description="what to know before going live, in plain words")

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


class RecipeOut(BaseModel):
    """A wizard as the gallery shows it: what it does, its questions, and what applying it makes."""

    key: str
    title: str
    outcome: str
    icon: str
    questions: list[RecipeQuestion]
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
        raise NotFound(f"wizard '{key}' not found")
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
    """Every text of the recipe a person reads (not the answers it starts with: those go into the workflow)."""
    out = [r.title, r.outcome, *r.notes]
    for q in r.questions:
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
        })  # fmt: skip

    return r.model_copy(update={
        "title": tr(r.title), "outcome": tr(r.outcome), "notes": [tr(n) for n in r.notes],
        "questions": [question(q) for q in r.questions],
    })  # fmt: skip


def out(r: Recipe, locale: str = "en") -> RecipeOut:
    r = localized(r, locale)
    return RecipeOut(
        key=r.key, title=r.title, outcome=r.outcome, icon=r.icon,
        questions=list(r.questions), makes=makes(r, locale), notes=r.notes,
        share=r.share if r.share in SHARES else None,
    )  # fmt: skip


# ------------------------------------------------------------------------------------------------ answers ---
class Project(BaseModel):
    """What of the project the answers are checked against."""

    connections: list[dict[str, str]] = Field(default_factory=list, description="{id, name, kind}")
    knowledge_bases: list[str] = Field(default_factory=list)


def _asked(q_when: dict[str, str | list[str]], answers: dict[str, Any]) -> bool:
    for qid, wanted in q_when.items():
        given = answers.get(qid)
        allowed = wanted if isinstance(wanted, list) else [wanted]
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
        raise InvalidInput(f"no such question: {sorted(unknown)[0]}")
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


def _guard_first(doc: dict[str, Any], field: str) -> None:
    """A prompt-injection check before the first step: the run stops when `field` tries to give the AI orders."""
    if any(n.get("type") == "guard.injection" for n in doc.get("nodes", [])):
        return  # the template checks already
    first = [e for e in doc.get("edges", []) if e.get("kind", "flow") == "flow" and e["source"].get("node") == "START"]
    for e in first:
        e["source"] = {"node": GUARD_ID}
    doc["nodes"].insert(0, {
        "id": GUARD_ID, "type": "guard.injection", "name": "check_for_injection",
        "label": "Check for prompt injection", "config": {"input": field, "on_fail": "stop"},
    })  # fmt: skip
    doc["edges"].insert(0, {
        "id": "e_recipe_guard", "kind": "flow", "source": {"node": "START"}, "target": {"node": GUARD_ID},
    })  # fmt: skip


def build(r: Recipe, answers: dict[str, Any], template_doc: dict[str, Any] | None) -> dict[str, Any]:
    """The workflow document the answers make (a template's, still with its gallery metadata and kit)."""
    source = template_doc if r.template else r.workflow
    if source is None:
        raise InvalidInput(f"the wizard's template '{r.template}' is not on this server")
    doc = fill(copy.deepcopy(source), answers)  # a recipe's own workflow may name answers anywhere
    for step in r.set:
        if not _asked(step.when, {k: _plain(v) for k, v in answers.items()}):
            continue
        node = _node(doc, step.node)
        if step.replace is not None:
            old, new = step.replace
            text = _get_path(node, step.path)
            if not isinstance(text, str) or old not in text:
                raise ValueError(f"step '{step.node}' has no '{old}' in {step.path}")
            _set_path(node, step.path, text.replace(old, str(fill(new, answers))))
        else:
            _set_path(node, step.path, filled(step.value, answers))
    if r.guard_first:
        _guard_first(doc, r.guard_first)
    meta = doc.setdefault("metadata", {})
    kit = meta.get("kit")
    if isinstance(kit, dict):
        if r.skip_files and isinstance(kit.get("files"), dict):
            kit["files"] = {p: c for p, c in kit["files"].items() if not p.startswith(tuple(r.skip_files))}
        if r.triggers:
            kit.pop("triggers", None)  # the wizard's trigger instead of the template's
    meta["recipe"] = {"key": r.key, **({"share": filled(r.share, answers)} if r.share else {})}
    return doc


def _plain(v: Any) -> Any:
    """An answer as `when` compares it: a connection by its id, anything else as it is."""
    return v.get("id") if isinstance(v, dict) and "id" in v else v


def trigger_of(r: Recipe, answers: dict[str, Any]) -> RecipeTrigger | None:
    """The recipe's trigger for these answers, filled in."""
    plain = {k: _plain(v) for k, v in answers.items()}
    for t in r.triggers:
        if _asked(t.when, plain):
            return RecipeTrigger(kind=t.kind, config=fill(t.config, answers))
    return None


def tests_of(r: Recipe, answers: dict[str, Any]) -> list[RecipeTest]:
    return [RecipeTest.model_validate(fill(t.model_dump(), answers)) for t in r.tests]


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
    return problems
