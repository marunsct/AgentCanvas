"""Projects as code (DEV-5): a project as a folder of files, and a plan/apply that brings a project to what they say.

The manifest is a set of text files (a zip when downloaded):

    agentcanvas.yaml                        format, project name, the organisation's environments, variables,
                                            secret names (never their values), deployment pins, the
                                            organisation library version it pins (the tag, never its files),
                                            the project's connections (their settings, never a secret)
    workflows/<slug>/workflow.ir.json       the draft, as the Git round trip writes it (`gitsync.ir_bytes`)
    workflows/<slug>/layout.json            where its steps sit on the canvas
    workflows/<slug>/tests.json             saved test cases
    workflows/<slug>/triggers.yaml          schedules, webhooks, e-mail, forms and app events (no secret, token or
                                            address)
    workflows/<slug>/gate.yaml              release gates, by environment
    workflows/<slug>/datasets.yaml          datasets (name, description, file) ...
    workflows/<slug>/datasets/<file>.jsonl  ... and their examples, one per line
    workflows/<slug>/evaluators/<file>.yaml evaluators
    workflows/<slug>/online/<env>.yaml      online evaluators of the deployment in an environment
    prompts/<name>.yaml                     saved prompts (AIQ-10): every version, its labels
    knowledge/<name>.yaml                   knowledge bases: settings and the sources they follow, no documents
    workspace/<path>                        the workspace's code, as text
    org/policies.yaml                       the organisation's policies: only for those who manage them

Everything is named, never by id: a workflow by its folder (`gitsync.slug` of its name), the rest by name inside it,
so a manifest applies to another project or server. A plan compares the files with the project and lists what apply
would do, item by item; it changes nothing. Apply takes the same files and the plan's hash, plans again and refuses
(409) when the plan changed meanwhile, so it does exactly what was reviewed. Without `prune`, nothing is deleted.

What apply never does, and says so in the plan (`skipped`): set a secret's value (a manifest has only names), delete
a secret, publish or promote (a deployment pin is changed through the release flow, with its rules, gates and
approvals), make a trigger bound to an environment where the workflow has no deployment yet, or change the
organisation's policies when `org/policies.yaml` is not in the files. A new webhook's secret or address is never in a
plan, an export or apply's answer: apply says where to see it.

Each kind of thing is a `Kind` in `KINDS`; `register` adds another (an organisation's guards, say), which then takes
part in export, plan and apply. Connections, knowledge bases and code are in `services/manifest_project.py`.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
import zipfile
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import (
    Connection,
    Dataset,
    DatasetVersion,
    Deployment,
    Evaluator,
    OnlineEvaluator,
    Organization,
    OrgPolicy,
    Project,
    ReleaseGate,
    TestCase,
    Trigger,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.db.repositories import PolicyRepo
from agentcanvas.errors import DomainError, Forbidden, InvalidInput
from agentcanvas.ids import new_id
from agentcanvas.ir.diff import diff_workflows
from agentcanvas.ir.models import SECRET_NAME, Workflow
from agentcanvas.services import gates
from agentcanvas.services.gitsync import ir_bytes, parse_ir, safe_relative, slug
from agentcanvas.services.variables import SECRET_LIKE
from agentcanvas.workspace.store import workflow_key

FORMAT = 1
ROOT = "agentcanvas.yaml"
POLICIES = "org/policies.yaml"
MAX_FILES = 2000
MAX_BYTES = 20 * 1024 * 1024  # all the files together
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,49}$")
ENV = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
EVERY = "*"  # every environment's value (a secret's or variable's `environment` NULL)
SHORT = 300  # characters of a value a plan shows
Action = Literal["create", "update", "delete", "none"]
Files = dict[str, str]


# ------------------------------------------------------------------------------------------------- helpers ----
def canon(value: Any) -> Any:
    """`value` with every mapping's keys in order: what makes an export the same bytes every time."""
    if isinstance(value, dict):
        return {str(k): canon(value[k]) for k in sorted(value, key=str)}
    if isinstance(value, list | tuple):
        return [canon(v) for v in value]
    return value


def key_of(value: Any) -> str:
    return json.dumps(canon(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def dump_yaml(doc: Any) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, default_flow_style=False, width=120)


def dump_json(doc: Any) -> str:
    return json.dumps(canon(doc), indent=2, ensure_ascii=False) + "\n"


def load_yaml(files: Files, path: str, default: Any = None) -> Any:
    if path not in files:
        return default
    try:
        doc = yaml.safe_load(files[path])
    except yaml.YAMLError as exc:
        raise InvalidInput(f"{path} is not valid YAML: {str(exc).splitlines()[0]}", file=path) from None
    return default if doc is None else doc


def load_json(files: Files, path: str, default: Any = None) -> Any:
    if path not in files:
        return default
    try:
        return json.loads(files[path])
    except ValueError as exc:
        raise InvalidInput(f"{path} is not valid JSON: {exc}", file=path) from None


def _mapping(doc: Any, path: str, what: str = "a mapping") -> dict[str, Any]:
    if not isinstance(doc, dict):
        raise InvalidInput(f"{path} must hold {what}", file=path)
    return doc


def _checked(model: type[BaseModel], data: Any, where: str) -> BaseModel:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        err = exc.errors()[0]
        loc = ".".join(str(p) for p in err["loc"])
        raise InvalidInput(f"{where}: {loc + ': ' if loc else ''}{err['msg']}", file=where.split(" ")[0]) from None


def unique(base: str, taken: set[str], sep: str = "-", limit: int = 50, close: str = "") -> str:
    """`base`, or `base-2`, `base-3`... (`sep`, `close`) when taken; the result is added to `taken`."""
    name, n = base, 1
    while name in taken:
        n += 1
        tail = f"{sep}{n}{close}"
        name = base[: limit - len(tail)] + tail
    taken.add(name)
    return name


def short(value: Any) -> Any:
    """A value as a plan shows it: long text cut, big structures summarised."""
    if isinstance(value, str) and len(value) > SHORT:
        return value[:SHORT] + f"… ({len(value)} characters)"
    text = key_of(value)
    if len(text) > SHORT:
        size = f"{len(value)} items" if isinstance(value, list | dict) else f"{len(text)} characters"
        return f"({size}, {hashlib.sha256(text.encode()).hexdigest()[:8]})"
    return value


def changes(before: Any, after: Any, path: str = "") -> list[dict[str, Any]]:
    """What differs between two specs, by dotted path (mappings are followed, anything else compared whole)."""
    if isinstance(before, dict) and isinstance(after, dict):
        out: list[dict[str, Any]] = []
        for k in sorted({*before, *after}, key=str):
            out += changes(before.get(k), after.get(k), f"{path}.{k}" if path else str(k))
        return out
    if key_of(before) == key_of(after):
        return []
    return [{"path": path or ".", "before": short(before), "after": short(after)}]


def split(name: str) -> tuple[str, str]:
    """(workflow slug, the rest) of a workflow's item's name."""
    wf, _, rest = name.partition("/")
    return wf, rest


def env_key(environment: str | None) -> str:
    return environment or EVERY


def env_of(key: str) -> str | None:
    return None if key == EVERY else key


# -------------------------------------------------------------------------------------------------- context ----
@dataclass
class Hooks:
    """What apply needs from the server around it (the API layer gives it)."""

    workflows: Callable[[], Any]  # a WorkflowService
    keyring: Any
    snapshot_gate: Callable[[list[Evaluator], dict[str, float], list[dict[str, Any]]], Awaitable[list[dict[str, Any]]]]
    forget_conversations: Callable[[str], Awaitable[None]]
    secrets_changed: Callable[[], Awaitable[None]]
    rules_changed: Callable[[], None]
    pin_library: Callable[[str | None], Awaitable[None]] | None = None  # pin a library version (None: none)
    knowledge: Callable[[], tuple[Any, Any]] | None = None  # a KnowledgeService and a KnowledgeSync
    # write (or, with None, delete) workspace files as one commit, after making these workflows' code folders
    write_code: Callable[[dict[str, str | None], list[str]], Awaitable[None]] | None = None


@dataclass
class Ctx:
    session: AsyncSession
    org_id: str
    project_id: str
    user_id: str | None
    role: str  # the caller's (built-in) role in the project: gates.guard reads it
    can: Callable[[str], bool]  # a permission in the project
    org_can: Callable[[str], bool]  # a permission in the organisation (its policies)
    hooks: Hooks | None = None  # None: planning only
    rows: dict[str, WorkflowRow] = field(default_factory=dict)  # slug -> the project's workflow
    environments: list[str] | None = None  # the organisation's, when it keeps a list
    new_ids: dict[str, str] = field(default_factory=dict)  # apply: new workflows' ids, made in the files' order
    workspace: Any = None  # the project's Workspace: its code, and which library version its org/block.yaml pins
    # 403 when the caller's token is confined to environments and this is none of them (None: every environment's)
    may_change: Callable[[str | None], None] | None = None
    new_project: bool = False  # an import's: no environment runs anything of it yet; the organisation's is not new
    org_admin: bool = False  # an admin of the organisation: may follow an app's folder with its service connection
    wanted: set[str] = field(default_factory=set)  # planning: the workflows the files hold
    ready: set[str] = field(default_factory=set)  # planning: the knowledge bases apply will have made
    code: dict[str, list[Item]] = field(default_factory=dict)  # apply: the code to "write" and to "delete"

    def wf_id(self, wf: str) -> str | None:
        row = self.rows.get(wf)
        return row.id if row else None

    def workflow_ids(self) -> dict[str, str]:
        """Every workflow's id by its folder, with those apply is about to make."""
        return {**{wf: row.id for wf, row in self.rows.items()}, **self.new_ids}


async def load(ctx: Ctx) -> Ctx:
    """The project's workflows by slug (each workflow's name; `-2`, `-3`... for repeats, oldest first)."""
    q = select(WorkflowRow).where(WorkflowRow.project_id == ctx.project_id)
    rows = (await ctx.session.scalars(q.order_by(WorkflowRow.created_at, WorkflowRow.id))).all()
    taken: set[str] = set()
    ctx.rows = {unique(slug(r.name), taken): r for r in rows}
    org = await ctx.session.get(Organization, ctx.org_id)
    ctx.environments = list(org.environments) if org is not None and org.environments else None
    return ctx


# ---- a workflow's own code is `flows/<its id>/` in the workspace; a manifest names it by the workflow's folder
def code_folder(wf: str) -> str:
    """The name a manifest gives a workflow's code folder: fit for a Python package (`flows.wf_support_bot`)."""
    return "wf_" + wf.replace("-", "_")


def _renamed(value: Any, names: dict[str, str]) -> Any:
    """`value` (text, or a JSON document) with the code folders renamed, in paths and in import paths."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if "flows" not in text:
        return value
    for old, new in names.items():
        text = text.replace(f"flows.{old}.", f"flows.{new}.").replace(f"flows/{old}/", f"flows/{new}/")
    return text if isinstance(value, str) else json.loads(text)


def portable(ctx: Ctx, value: Any) -> Any:
    """`value` naming code folders as a manifest does (one that names them by this project's ids is brought in line)."""
    return _renamed(value, {workflow_key(wf_id): code_folder(wf) for wf, wf_id in ctx.workflow_ids().items()})


def local(ctx: Ctx, value: Any) -> Any:
    """`value` naming code folders as this project's workspace does."""
    return _renamed(value, {code_folder(wf): workflow_key(wf_id) for wf, wf_id in ctx.workflow_ids().items()})


def workflow_folders(files: Files) -> list[str]:
    found = sorted({p.split("/")[1] for p in files if p.startswith("workflows/") and p.count("/") >= 2})
    for wf in found:
        if not SLUG.match(wf):
            raise InvalidInput(f"workflows/{wf}: a workflow's folder is lower case letters, digits and dashes")
        if f"workflows/{wf}/workflow.ir.json" not in files:
            raise InvalidInput(f"workflows/{wf}/ has no workflow.ir.json", file=f"workflows/{wf}/workflow.ir.json")
    return found


# ----------------------------------------------------------------------------------------------------- kinds ----
@dataclass
class Item:
    kind: str
    name: str
    action: Action
    diff: list[dict[str, Any]] = field(default_factory=list)
    skipped: str | None = None  # why apply leaves it as it is
    note: str | None = None  # what to know about it
    before: Any = None
    after: Any = None

    def public(self) -> dict[str, Any]:
        return {"kind": self.kind, "name": self.name, "action": self.action, "diff": self.diff,
                "skipped": self.skipped, "note": self.note}  # fmt: skip


class Kind:
    """One kind of thing a manifest holds. Specs are plain JSON values, compared as such; `current` reads the
    project, `read` the files, `write` puts specs into files (`root` is agentcanvas.yaml's document)."""

    key = ""
    permission = "workflow.edit"  # what applying a change needs
    order = 50  # applied in this order (deletes the other way round)
    in_workflow = True  # its items are a workflow's ("<workflow>/<name>")
    paths: tuple[str, ...] = ()  # the files it reads besides the built-in kinds' (regular expressions)
    names_code = False  # its specs name workspace code (`flows.<workflow>.scripts.x:run`): see `portable`

    def managed(self, files: Files) -> bool:
        """Whether the files speak for this kind at all (a kind they leave out is not compared)."""
        return True

    def exported(self, ctx: Ctx) -> bool:
        return True

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        raise NotImplementedError

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        raise NotImplementedError

    async def settled(self, ctx: Ctx, specs: dict[str, Any]) -> dict[str, Any]:
        """The project's or the files' specs in the form they are compared and written in."""
        return {name: portable(ctx, spec) for name, spec in specs.items()} if self.names_code else specs

    def same(self, before: Any, after: Any) -> bool:
        return key_of(before) == key_of(after)

    def diff(self, before: Any, after: Any) -> list[dict[str, Any]]:
        return changes(before, after) if before is not None and after is not None else []

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        if item.action == "delete" and not prune:
            return "kept: apply with prune to delete it"
        return None

    def rank(self, item: Item) -> tuple[Any, ...]:
        return (item.name,)

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        """The environments whose runs applying `item` changes (None: every one's; none: only what is a draft or no
        environment's), which a token confined to environments must have (api/confined.py)."""
        return []

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        raise NotImplementedError


def _needs_workflow(ctx: Ctx, item: Item, desired_workflows: set[str]) -> str | None:
    wf, _ = split(item.name)
    if item.action != "delete" and wf not in ctx.rows and wf not in desired_workflows:
        return f"the workflow '{wf}' is not in the manifest"
    return None


# ---- variables: one item per name and environment ("NAME", every environment's; "NAME@prod", prod's own)
def env_name(name: str, environment: str) -> str:
    return name if environment == EVERY else f"{name}@{environment}"


def name_env(item_name: str) -> tuple[str, str]:
    name, _, env = item_name.partition("@")
    return name, env or EVERY


class VariableKind(Kind):
    key, order, in_workflow = "variable", 10, False

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        from agentcanvas.services.variables import VariableService

        rows = await VariableService(ctx.session).list(ctx.project_id)
        return {env_name(r.name, env_key(r.environment)): {"value": r.value} for r in rows}

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name, given in _mapping(root.get("variables") or {}, ROOT, "variables: NAME: value").items():
            if not SECRET_NAME.match(str(name)):
                raise InvalidInput(f"{ROOT}: variable '{name}' is not an UPPER_SNAKE_CASE name", file=ROOT)
            if SECRET_LIKE.search(str(name)):
                raise InvalidInput(f"{ROOT}: '{name}' sounds like a key or password: list it under secrets", file=ROOT)
            values = {EVERY: given} if not isinstance(given, dict) else given
            for env, value in values.items():
                if env != EVERY and not ENV.match(str(env)):
                    raise InvalidInput(f"{ROOT}: variable {name}: '{env}' is not an environment ('*': every)")
                if not isinstance(value, str | int | float | bool):
                    raise InvalidInput(f"{ROOT}: variable {name}: a value is text", file=ROOT)
                out[env_name(str(name), str(env))] = {"value": value if isinstance(value, str) else json.dumps(value)}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[str, dict[str, str]] = {}
        for item_name, spec in specs.items():
            name, env = name_env(item_name)
            by.setdefault(name, {})[env] = spec["value"]
        if by:
            root["variables"] = {n: (v[EVERY] if list(v) == [EVERY] else canon(v)) for n, v in sorted(by.items())}

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        env = name_env(item.name)[1]
        if item.action != "delete" and env != EVERY and ctx.environments and env not in ctx.environments:
            return f"'{env}' is not one of the organisation's environments: an admin adds it in Settings > Organisation"
        return await super().skipped(ctx, item, prune)

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        return [env_of(name_env(item.name)[1])]

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from agentcanvas.services.variables import VariableService

        name, env = name_env(item.name)
        svc = VariableService(ctx.session)
        if item.action == "delete":
            await svc.delete(ctx.project_id, name, env_of(env))
        else:
            await svc.put(ctx.project_id, name, item.after["value"], ctx.user_id, env_of(env))
        return None


# ---- saved prompts (AIQ-10): every version and label, one file each ("prompts/<name>.yaml")
PROMPT_FILE = re.compile(r"^prompts/([^/]+)\.yaml$")


class PromptSpec(BaseModel):
    description: str = Field("", max_length=2000)
    labels: dict[str, int] = Field(default_factory=dict)
    versions: list[dict[str, Any]] = Field(min_length=1)


class PromptKind(Kind):
    """A manifest without a `prompts/` folder leaves the project's prompts alone. Versions never change: apply adds
    the files' versions past the project's newest, and refuses (skips) a prompt whose saved versions differ."""

    key, order, in_workflow = "prompt", 15, False
    paths = (PROMPT_FILE.pattern,)

    def managed(self, files: Files) -> bool:
        return any(PROMPT_FILE.match(p) for p in files)

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        from agentcanvas.services.prompts import PromptService

        svc = PromptService(ctx.session)
        out = {}
        for row in await svc.list(ctx.project_id):
            versions = sorted(await svc.versions(row), key=lambda v: v.number)
            out[row.name] = {
                "description": row.description or "", "labels": dict(row.labels or {}),
                "versions": [{"text": v.text, "message": v.message or ""} for v in versions],
            }  # fmt: skip
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        from agentcanvas.ir.models import LATEST, PROMPT_LABEL, PROMPT_NAME
        from agentcanvas.services.prompts import check_text

        out = {}
        for path in sorted(files):
            m = PROMPT_FILE.match(path)
            if m is None:
                continue
            name = m.group(1)
            if not PROMPT_NAME.match(name):
                raise InvalidInput(f"{path}: a prompt's name is lower case letters, digits, '-' and '_'", file=path)
            spec = _checked(PromptSpec, _mapping(load_yaml(files, path, {}), path), path)
            assert isinstance(spec, PromptSpec)
            versions = []
            for i, v in enumerate(spec.versions, start=1):
                if not isinstance(v, dict) or not isinstance(v.get("text"), str):
                    raise InvalidInput(f"{path}: version {i} needs its text", file=path)
                if v.get("version", i) != i:
                    raise InvalidInput(f"{path}: versions are numbered 1, 2, 3 ... in order", file=path)
                try:
                    check_text(v["text"])
                except InvalidInput as exc:
                    raise InvalidInput(f"{path}: version {i}: {exc.detail}", file=path) from None
                if versions and versions[-1]["text"] == v["text"]:
                    raise InvalidInput(f"{path}: version {i} has the same text as version {i - 1}", file=path)
                versions.append({"text": v["text"], "message": str(v.get("message") or "")})
            for label, number in spec.labels.items():
                if label == LATEST or not PROMPT_LABEL.match(label) or not 1 <= number <= len(versions):
                    raise InvalidInput(f"{path}: label '{label}' must name one of its versions", file=path)
            out[name] = {"description": spec.description, "labels": dict(spec.labels), "versions": versions}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        for name, spec in specs.items():
            doc: dict[str, Any] = {"description": spec["description"]} if spec["description"] else {}
            if spec["labels"]:
                doc["labels"] = canon(spec["labels"])
            doc["versions"] = [
                {"version": i, **({"message": v["message"]} if v["message"] else {}), "text": v["text"]}
                for i, v in enumerate(spec["versions"], start=1)
            ]
            files[f"prompts/{name}.yaml"] = dump_yaml(doc)

    def diff(self, before: Any, after: Any) -> list[dict[str, Any]]:
        if before is None or after is None:
            return []
        keys = ("description", "labels")
        out = changes({k: before[k] for k in keys}, {k: after[k] for k in keys})
        old, new = before["versions"], after["versions"]
        out += [{"path": f"versions.{i}", "before": None, "after": "added"} for i in range(len(old) + 1, len(new) + 1)]
        out += [
            {"path": f"versions.{i}", "before": short(o["text"]), "after": short(n["text"])}
            for i, (o, n) in enumerate(zip(old, new, strict=False), start=1)
            if key_of(o) != key_of(n)
        ]
        return out

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        if item.action == "update":
            old, new = item.before["versions"], item.after["versions"]
            if len(new) < len(old):
                return (f"the project has versions past the files' last ({len(new) + 1} to {len(old)}): pull the "
                        "project's files first")  # fmt: skip
            changed = [i for i, (o, n) in enumerate(zip(old, new, strict=False), start=1) if key_of(o) != key_of(n)]
            if changed:
                return f"version {changed[0]} differs from the project's: a saved version never changes; add a new one"
        return await super().skipped(ctx, item, prune)

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from agentcanvas.db.models import Prompt
        from agentcanvas.services.prompts import PromptService

        svc = PromptService(ctx.session)
        if item.action == "delete":
            await svc.delete(ctx.project_id, item.name)
            return None
        spec = item.after
        have = 0
        if item.action == "create":
            first = spec["versions"][0]
            await svc.create(ctx.project_id, item.name, first["text"], description=spec["description"],
                             message=first["message"], user_id=ctx.user_id)  # fmt: skip
            have = 1
        else:
            have = len(item.before["versions"])
        for v in spec["versions"][have:]:
            await svc.add_version(ctx.project_id, item.name, v["text"], message=v["message"], user_id=ctx.user_id)
        row: Prompt = await svc.get(ctx.project_id, item.name)
        row.description, row.labels = spec["description"], dict(spec["labels"])
        await ctx.session.commit()
        return None


# ---- secrets: names only
class SecretKind(Kind):
    key, permission, order, in_workflow = "secret", "secrets.manage", 5, False

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        return {env_name(n, env): {} for n, env in await _secret_names(ctx)}

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        given = root.get("secrets") or {}
        if isinstance(given, list):  # a list of names: every environment's
            given = {str(n): [EVERY] for n in given}
        for name, envs in _mapping(given, ROOT, "secrets: NAME: [environments]").items():
            if not SECRET_NAME.match(str(name)):
                raise InvalidInput(f"{ROOT}: secret '{name}' is not an UPPER_SNAKE_CASE name", file=ROOT)
            for env in envs if isinstance(envs, list) else [EVERY]:
                if env != EVERY and not ENV.match(str(env)):
                    raise InvalidInput(f"{ROOT}: secret {name}: '{env}' is not an environment ('*': every)")
                out[env_name(str(name), str(env))] = {}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[str, list[str]] = {}
        for k in specs:
            name, env = name_env(k)
            by.setdefault(name, []).append(env)
        if by:
            root["secrets"] = {n: sorted(e) for n, e in sorted(by.items())}

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        name, _, env = item.name.partition("@")
        where = f"?environment={env}" if env else ""
        if item.action == "create":
            item.note = "needs secret"
            return f"needs secret: set its value in Settings > Secrets (PUT /v1/projects/{{id}}/secrets/{name}{where})"
        if item.action == "delete":
            return "secrets are never deleted by apply: delete it in Settings > Secrets"
        return None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:  # never: every change is skipped
        return None


async def _secret_names(ctx: Ctx) -> list[tuple[str, str]]:
    from agentcanvas.db.models import Secret

    q = select(Secret.name, Secret.environment).where(Secret.project_id == ctx.project_id)
    return sorted((n, env_key(e)) for n, e in (await ctx.session.execute(q)).all())


# ---- the organisation library's version the project pins (DEV-9b): only its tag, never the library's files
LIBRARY_ITEM = "org"


class LibraryKind(Kind):
    """`library: <tag>` in agentcanvas.yaml. A manifest without the key leaves the pin alone; `library: null` says
    the project pins no version: apply with prune unpins (without prune nothing is deleted). Apply pins through the
    same path as Workspace > Organisation library: the version's files are copied under the workspace's org/ as one
    commit. Before the workflows, which may use them."""

    key, permission, order, in_workflow = "library", "code.edit", 12, False

    def managed(self, files: Files) -> bool:
        root = load_yaml(files, ROOT, {})
        return isinstance(root, dict) and "library" in root

    def exported(self, ctx: Ctx) -> bool:
        return ctx.workspace is not None

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        return [None]

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        import asyncio

        from agentcanvas.workspace import library

        if ctx.workspace is None:
            return {}
        pin = await asyncio.to_thread(library.pinned, ctx.workspace.root)
        return {LIBRARY_ITEM: {"tag": pin.tag}} if pin is not None else {}

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        from agentcanvas.workspace.library import TAG

        tag = root.get("library")
        if tag is None:
            return {}
        if not isinstance(tag, str | int | float) or isinstance(tag, bool) or not TAG.match(str(tag)):
            raise InvalidInput(f"{ROOT}: library is the tag of a version of the organisation library (v1, 2.0.1)",
                               file=ROOT)  # fmt: skip
        return {LIBRARY_ITEM: {"tag": str(tag)}}

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        if LIBRARY_ITEM in specs:
            root["library"] = specs[LIBRARY_ITEM]["tag"]

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        from agentcanvas.errors import NotFound
        from agentcanvas.services.library import LibraryService

        if item.action == "delete" and not prune:
            return "kept: apply with prune to unpin the organisation library (its copy under org/ goes)"
        if item.action in ("create", "update"):
            try:
                await LibraryService(ctx.session, ctx.org_id).get(item.after["tag"])
            except NotFound:
                return (f"the organisation library has no version '{item.after['tag']}': publish it first "
                        "(Workspace > Organisation library)")  # fmt: skip
        return None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        assert ctx.hooks is not None
        if ctx.hooks.pin_library is None:
            raise InvalidInput("this server cannot pin the organisation library from a manifest here")
        await ctx.hooks.pin_library(None if item.action == "delete" else item.after["tag"])
        return None


# ---- workflows
class WorkflowKind(Kind):
    key, order, in_workflow, names_code = "workflow", 20, False, True

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        out = {}
        for wf, row in ctx.rows.items():
            ir = Workflow.model_validate(row.draft_ir).model_copy(update={"id": wf}).model_dump(mode="json")
            out[wf] = {"ir": ir, "layout": dict(row.layout or {})}
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for wf in workflow_folders(files):
            path = f"workflows/{wf}/workflow.ir.json"
            parsed, problem = parse_ir(files[path].encode(), wf)
            if parsed is None:
                raise InvalidInput(f"{path}: {problem}", file=path)
            layout = _mapping(load_json(files, f"workflows/{wf}/layout.json", {}), f"workflows/{wf}/layout.json")
            out[wf] = {"ir": parsed.model_dump(mode="json"), "layout": layout}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        for wf, spec in specs.items():
            files[f"workflows/{wf}/workflow.ir.json"] = ir_bytes(Workflow.model_validate(spec["ir"]), wf).decode()
            if spec["layout"]:
                files[f"workflows/{wf}/layout.json"] = dump_json(spec["layout"])

    def diff(self, before: Any, after: Any) -> list[dict[str, Any]]:
        if before is None or after is None:
            return []
        d = diff_workflows(Workflow.model_validate(before["ir"]), Workflow.model_validate(after["ir"]))
        out: list[dict[str, Any]] = [
            {"path": f"workflow.{c.path}", "before": short(c.before), "after": short(c.after)} for c in d.workflow
        ]
        for part in ("nodes", "resources", "edges", "channels"):
            el = getattr(d, part)
            out += [{"path": f"{part}.{i}", "before": None, "after": "added"} for i in el.added]
            out += [{"path": f"{part}.{i}", "before": "removed", "after": None} for i in el.removed]
            for ch in el.changed:
                out += [
                    {"path": f"{part}.{ch.id}.{f.path}", "before": short(f.before), "after": short(f.after)}
                    for f in ch.fields
                ]
        if key_of(before["ir"]) != key_of(after["ir"]) and not out:
            out.append({"path": "ir", "before": None, "after": "changed"})
        if key_of(before["layout"]) != key_of(after["layout"]):
            out.append({"path": "layout", "before": short(before["layout"]), "after": short(after["layout"])})
        return out

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        if item.action != "delete" or (wf_id := ctx.wf_id(item.name)) is None:
            return []
        q = select(Deployment.environment).where(Deployment.workflow_id == wf_id, Deployment.active)
        return list(await ctx.session.scalars(q.order_by(Deployment.environment)))

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        assert ctx.hooks is not None
        svc = ctx.hooks.workflows()
        if item.action == "create":
            wf_id = ctx.new_ids.pop(item.name, None) or new_id("wf")
            view = await svc.create_from_ir(
                ctx.project_id, {**item.after["ir"], "id": wf_id}, item.after["layout"], ctx.user_id
            )
            ctx.rows[item.name] = view.row
        elif item.action == "update":
            row = ctx.rows[item.name]
            view = await svc.replace(row.id, {**item.after["ir"], "id": row.id}, row.version, item.after["layout"])
            ctx.rows[item.name] = view.row
        else:
            row = ctx.rows.pop(item.name)
            await ctx.hooks.forget_conversations(row.id)
            await svc.delete(row.id)
        return None


# ---- evaluators
class EvaluatorSpec(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: str
    config: dict[str, Any] = Field(default_factory=dict)
    threshold: float | None = Field(default=None, ge=0, le=1)


async def _evaluators(ctx: Ctx, wf_id: str) -> list[Evaluator]:
    q = select(Evaluator).where(Evaluator.workflow_id == wf_id).order_by(Evaluator.created_at, Evaluator.id)
    return list((await ctx.session.scalars(q)).all())


class EvaluatorKind(Kind):
    key, permission, order, names_code = "evaluator", "eval.manage", 30, True

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        out = {}
        for wf, row in ctx.rows.items():
            for e in await _evaluators(ctx, row.id):
                out[f"{wf}/{e.name}"] = {"kind": e.kind, "config": e.config or {}, "threshold": e.threshold}
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for path in sorted(files):
            m = re.fullmatch(r"workflows/([^/]+)/evaluators/([^/]+)\.yaml", path)
            if not m:
                continue
            e = _checked(EvaluatorSpec, load_yaml(files, path, {}), path)
            assert isinstance(e, EvaluatorSpec)
            name = f"{m[1]}/{e.name}"
            if name in out:
                raise InvalidInput(f"{path}: another file names the evaluator '{e.name}' too", file=path)
            out[name] = {"kind": e.kind, "config": e.config, "threshold": e.threshold}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        taken: dict[str, set[str]] = {}
        for name, spec in sorted(specs.items()):
            wf, ev = split(name)
            stem = unique(slug(ev), taken.setdefault(wf, set()))
            doc = {"name": ev, "kind": spec["kind"], "config": canon(spec["config"]), "threshold": spec["threshold"]}
            files[f"workflows/{wf}/evaluators/{stem}.yaml"] = dump_yaml(doc)

    def rank(self, item: Item) -> tuple[Any, ...]:  # combined evaluators after the ones they combine
        spec = item.after or item.before or {}
        return (spec.get("kind") in ("composite", "pairwise"), item.name)

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        wf, ev = split(item.name)
        wf_id = ctx.wf_id(wf)
        assert wf_id is not None
        found = {e.name: e for e in await _evaluators(ctx, wf_id)}
        old = found.get(ev)
        if old is not None:
            await gates.guard(ctx.session, ctx.role, evaluator_id=old.id)
        if item.action == "delete" or (old is not None and item.after and old.kind != item.after["kind"]):
            assert old is not None
            await ctx.session.delete(old)
            await ctx.session.flush()
            old = None
            if item.action == "delete":
                await ctx.session.commit()
                return None
        spec = item.after
        config = await _evaluator_config(ctx, spec["kind"], spec["config"])
        if spec["kind"] == "composite":
            for part in config.get("evaluators", []):
                other = found.get(part)
                if part == ev or other is None or other.kind in ("composite", "pairwise"):
                    raise InvalidInput(f"composite evaluator '{ev}': '{part}' is not a plain evaluator of '{wf}'")
        if old is None:
            ctx.session.add(Evaluator(
                id=new_id("evl"), workflow_id=wf_id, name=ev, kind=spec["kind"], config=config,
                threshold=spec["threshold"], created_by=ctx.user_id,
            ))  # fmt: skip
        else:
            old.config, old.threshold = config, spec["threshold"]
        await ctx.session.commit()
        return None


async def _evaluator_config(ctx: Ctx, kind: str, config: dict[str, Any]) -> dict[str, Any]:
    from agentcanvas.evaluation import JUDGES, check_config
    from agentcanvas.services import model_defaults

    project = await ctx.session.get(Project, ctx.project_id)
    settings = project.settings if project else None
    if kind in JUDGES and not config.get("model"):
        config = {**config, "model": model_defaults.require(settings, "judge")}
    return check_config(kind, config, lambda model: model_defaults.problem(settings, model))


# ---- datasets
async def _datasets(ctx: Ctx, wf_id: str) -> dict[str, tuple[Dataset, Any]]:
    """A workflow's datasets by name (`name (2)`... for repeats, oldest first), with their latest version."""
    from agentcanvas.services.datasets import DatasetService

    svc = DatasetService(ctx.session)
    found = sorted(await svc.list(wf_id), key=lambda p: (p[0].created_at, p[0].id))
    taken: set[str] = set()
    return {unique(d.name, taken, " (", 120, ")"): (d, v) for d, v in found}


def _example(e: dict[str, Any]) -> dict[str, Any]:
    from agentcanvas.services.datasets import Example

    return Example.model_validate(e).model_dump(mode="json")


class DatasetKind(Kind):
    key, permission, order = "dataset", "eval.manage", 32

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        from agentcanvas.services.datasets import DatasetService

        out = {}
        for wf, row in ctx.rows.items():
            for name, (ds, v) in (await _datasets(ctx, row.id)).items():
                full = await DatasetService(ctx.session).version(ds.id, v.number)
                out[f"{wf}/{name}"] = {"description": ds.description or "",
                                       "examples": [_example(e) for e in full.examples]}  # fmt: skip
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for wf in workflow_folders(files):
            index_path = f"workflows/{wf}/datasets.yaml"
            index = _mapping(load_yaml(files, index_path, {}), index_path)
            for name, given in index.items():
                about = _mapping(given or {}, index_path, f"for '{name}': description and file")
                rel = str(about.get("file") or f"datasets/{slug(str(name))}.jsonl")
                path = f"workflows/{wf}/{rel}"
                if not safe_relative(rel) or path not in files:
                    raise InvalidInput(f"{index_path}: dataset '{name}': no file {path}", file=index_path)
                examples = []
                for n, line in enumerate(files[path].split("\n"), 1):  # not splitlines(): it cuts at U+2028
                    if not line.strip():
                        continue
                    try:
                        examples.append(_example(json.loads(line)))
                    except (ValueError, ValidationError) as exc:
                        raise InvalidInput(f"{path} line {n}: not an example ({str(exc).splitlines()[0]})") from None
                out[f"{wf}/{name}"] = {"description": str(about.get("description") or ""), "examples": examples}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        index: dict[str, dict[str, Any]] = {}
        taken: dict[str, set[str]] = {}
        for name, spec in sorted(specs.items()):
            wf, ds = split(name)
            rel = f"datasets/{unique(slug(ds), taken.setdefault(wf, set()))}.jsonl"
            index.setdefault(wf, {})[ds] = {"description": spec["description"], "file": rel}
            files[f"workflows/{wf}/{rel}"] = "".join(key_of(e) + "\n" for e in spec["examples"])
        for wf, doc in index.items():
            files[f"workflows/{wf}/datasets.yaml"] = dump_yaml(doc)

    def same(self, before: Any, after: Any) -> bool:
        return key_of(_comparable(before, after)) == key_of(_comparable(after, after))

    def diff(self, before: Any, after: Any) -> list[dict[str, Any]]:
        if before is None or after is None:
            return []
        out = changes(before["description"], after["description"], "description")
        b, a = _comparable(before, after)["examples"], _comparable(after, after)["examples"]
        if key_of(b) != key_of(a):
            bk, ak = {key_of(x) for x in b}, {key_of(x) for x in a}
            after_text = f"{len(a)} examples ({len(ak - bk)} new or changed, {len(bk - ak)} gone)"
            out.append({"path": "examples", "before": f"{len(b)} examples", "after": after_text})
        return out

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from agentcanvas.services.datasets import DatasetService, Example

        wf, name = split(item.name)
        wf_id = ctx.wf_id(wf)
        assert wf_id is not None
        svc = DatasetService(ctx.session)
        found = (await _datasets(ctx, wf_id)).get(name)
        if item.action == "delete":
            assert found is not None
            await gates.guard(ctx.session, ctx.role, dataset_id=found[0].id, delete=True)
            await svc.delete(found[0].id)
            return None
        spec = item.after
        if found is None:
            ds_id = (await svc.create(wf_id, name, spec["description"], ctx.user_id)).dataset_id
            before: Any = {"description": spec["description"], "examples": []}
        else:
            ds_id = found[0].id
            await gates.guard(ctx.session, ctx.role, dataset_id=ds_id)
            before = item.before
            if found[0].description != spec["description"]:
                await svc.rename(ds_id, None, spec["description"])
        if not self.same(before, spec) or (found is None and spec["examples"]):
            examples = [Example.model_validate(e) for e in spec["examples"]]
            await svc.replace(ds_id, examples, "applied from the project manifest", ctx.user_id)
        return None


def _comparable(spec: Any, desired: Any) -> Any:
    """A dataset spec as compared with `desired`: when the files' examples carry no ids, ids do not count."""
    if spec is None:
        return None
    if all(e.get("id") for e in desired["examples"]):
        return spec
    return {**spec, "examples": [{**e, "id": ""} for e in spec["examples"]]}


# ---- saved test cases
class TestSpec(BaseModel):
    __test__ = False
    name: str = Field(min_length=1, max_length=200)
    input: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] | None = None
    mocks: dict[str, Any] = Field(default_factory=dict)
    pins: dict[str, Any] = Field(default_factory=dict)
    expect: dict[str, Any] = Field(default_factory=dict)


def _tests_by_name(rows: Iterable[TestCase]) -> dict[str, TestCase]:
    taken: set[str] = set()
    return {unique(r.name, taken, " #", 200): r for r in rows}


class TestCaseKind(Kind):
    __test__ = False
    key, permission, order = "test_case", "eval.manage", 40

    async def _rows(self, ctx: Ctx, wf_id: str) -> dict[str, TestCase]:
        q = select(TestCase).where(TestCase.workflow_id == wf_id).order_by(TestCase.created_at, TestCase.id)
        return _tests_by_name((await ctx.session.scalars(q)).all())

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        out = {}
        for wf, row in ctx.rows.items():
            for name, t in (await self._rows(ctx, row.id)).items():
                out[f"{wf}/{name}"] = _test_spec(t.input, t.context, t.mocks, t.pins, t.expect)
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for wf in workflow_folders(files):
            path = f"workflows/{wf}/tests.json"
            given = load_json(files, path, [])
            if not isinstance(given, list):
                raise InvalidInput(f"{path} must hold a list of test cases", file=path)
            for n, t in enumerate(given, 1):
                spec = _checked(TestSpec, t, f"{path} test {n}")
                assert isinstance(spec, TestSpec)
                if f"{wf}/{spec.name}" in out:
                    raise InvalidInput(f"{path}: two test cases are named '{spec.name}'", file=path)
                out[f"{wf}/{spec.name}"] = _test_spec(spec.input, spec.context, spec.mocks, spec.pins, spec.expect)
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[str, list[dict[str, Any]]] = {}
        for name, spec in sorted(specs.items()):  # by name: the same files whatever order they were made in
            wf, t = split(name)
            by.setdefault(wf, []).append({"name": t, **spec})
        for wf, tests in by.items():
            files[f"workflows/{wf}/tests.json"] = dump_json_list(tests)

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        wf, name = split(item.name)
        wf_id = ctx.wf_id(wf)
        assert wf_id is not None
        row = (await self._rows(ctx, wf_id)).get(name)
        if item.action == "delete":
            assert row is not None
            await ctx.session.delete(row)
        else:
            s = item.after
            if row is None:
                row = TestCase(id=new_id("tc"), workflow_id=wf_id, name=name, created_by=ctx.user_id)
                ctx.session.add(row)
            row.input, row.context, row.mocks, row.pins, row.expect = (
                s["input"],
                s["context"],
                s["mocks"],
                s["pins"],
                s["expect"],
            )
            row.last_result = None
        await ctx.session.commit()
        return None


def _test_spec(input: Any, context: Any, mocks: Any, pins: Any, expect: Any) -> dict[str, Any]:
    from agentcanvas.services.testcases import Expect

    try:
        checked = Expect.model_validate(expect or {}).model_dump(mode="json")
    except ValidationError as exc:
        raise InvalidInput(f"a test case's expect is not valid: {str(exc).splitlines()[0]}") from None
    return {"input": input or {}, "context": context, "mocks": mocks or {}, "pins": pins or {}, "expect": checked}


def dump_json_list(items: list[Any]) -> str:
    return json.dumps([canon(i) for i in items], indent=2, ensure_ascii=False) + "\n"


# ---- triggers
TRIGGER_NAME = "name"  # a trigger made from a manifest keeps its name in its config
DERIVED = ("auth", "preset")  # an e-mail trigger's, set from its source
KINDS_OF_TRIGGER = ("webhook", "cron", "email", "form", "app")  # what a manifest carries (not channels)


class TriggerSpec(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    kind: Literal["webhook", "cron", "email", "form", "app"]
    environment: str | None = Field(default=None, pattern=ENV.pattern)
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


async def _deployment(ctx: Ctx, wf_id: str | None, environment: str) -> Deployment | None:
    if wf_id is None:
        return None
    q = select(Deployment).where(Deployment.workflow_id == wf_id, Deployment.environment == environment)
    return await ctx.session.scalar(q)


class TriggerKind(Kind):
    key, order = "trigger", 50

    async def _rows(self, ctx: Ctx, wf_id: str) -> dict[str, Trigger]:
        q = select(Trigger).where(Trigger.workflow_id == wf_id, Trigger.kind.in_(KINDS_OF_TRIGGER))
        rows = (await ctx.session.scalars(q.order_by(Trigger.created_at, Trigger.id))).all()
        envs = await self._envs(ctx, [r.deployment_id for r in rows if r.deployment_id])
        named = {str(r.config[TRIGGER_NAME]) for r in rows if (r.config or {}).get(TRIGGER_NAME)}
        out: dict[str, Trigger] = {}
        for r in rows:
            given = (r.config or {}).get(TRIGGER_NAME)
            if given and str(given) not in out:
                out[str(given)] = r
                continue
            env = envs.get(r.deployment_id or "")
            out[unique(f"{r.kind}-{env}" if env else r.kind, named | set(out))] = r
        return out

    async def _envs(self, ctx: Ctx, dep_ids: list[str]) -> dict[str, str]:
        if not dep_ids:
            return {}
        q = select(Deployment.id, Deployment.environment).where(Deployment.id.in_(dep_ids))
        return dict((await ctx.session.execute(q)).all())  # type: ignore[arg-type]

    async def _spec(self, ctx: Ctx, t: Trigger, envs: dict[str, str]) -> dict[str, Any]:
        from agentcanvas.services.triggers import PRIVATE

        config = {k: v for k, v in (t.config or {}).items() if k not in (*PRIVATE, "mailbox", TRIGGER_NAME)}
        if t.kind == "email":
            for k in DERIVED:
                config.pop(k, None)
            if conn_id := config.pop("connection_id", None):
                conn = await ctx.session.get(Connection, conn_id)
                config["connection"] = conn.name if conn is not None else conn_id
        return {"kind": t.kind, "environment": envs.get(t.deployment_id or ""), "enabled": bool(t.enabled),
                "config": canon(config)}  # fmt: skip

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        out = {}
        for wf, row in ctx.rows.items():
            rows = await self._rows(ctx, row.id)
            envs = await self._envs(ctx, [r.deployment_id for r in rows.values() if r.deployment_id])
            for name, t in rows.items():
                out[f"{wf}/{name}"] = await self._spec(ctx, t, envs)
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for wf in workflow_folders(files):
            path = f"workflows/{wf}/triggers.yaml"
            given = load_yaml(files, path, [])
            if not isinstance(given, list):
                raise InvalidInput(f"{path} must hold a list of triggers", file=path)
            for n, t in enumerate(given, 1):
                spec = _checked(TriggerSpec, t, f"{path} trigger {n}")
                assert isinstance(spec, TriggerSpec)
                if f"{wf}/{spec.name}" in out:
                    raise InvalidInput(f"{path}: two triggers are named '{spec.name}'", file=path)
                for k in ("secret", "token_hash", "password_hash", "token_enc"):
                    if k in spec.config:
                        raise InvalidInput(f"{path}: trigger '{spec.name}': a manifest holds no '{k}'", file=path)
                out[f"{wf}/{spec.name}"] = {"kind": spec.kind, "environment": spec.environment,
                                            "enabled": spec.enabled, "config": canon(spec.config)}  # fmt: skip
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[str, list[dict[str, Any]]] = {}
        for name, spec in sorted(specs.items()):  # by name, as tests
            wf, t = split(name)
            doc: dict[str, Any] = {"name": t, "kind": spec["kind"]}
            if spec["environment"]:
                doc["environment"] = spec["environment"]
            doc |= {"enabled": spec["enabled"], "config": spec["config"]}
            by.setdefault(wf, []).append(doc)
        for wf, triggers in by.items():
            files[f"workflows/{wf}/triggers.yaml"] = dump_yaml(triggers)

    def same(self, before: Any, after: Any) -> bool:
        return key_of(_trigger_normal(before)) == key_of(_trigger_normal(after))

    def diff(self, before: Any, after: Any) -> list[dict[str, Any]]:
        if before is None or after is None:
            return []
        return changes(_trigger_normal(before), _trigger_normal(after))

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        if item.action in ("create", "update") and item.after["environment"]:
            env = item.after["environment"]
            if await _deployment(ctx, ctx.wf_id(split(item.name)[0]), env) is None:
                return f"waits for a deployment in {env}: publish the workflow there, then apply again"
        elif item.action in ("create", "update") and item.after["enabled"] and _starts_on_draft(item.before):
            from agentcanvas.services import draft_triggers

            rule = await draft_triggers.rule(ctx.session, ctx.project_id)
            if rule.needs_environment:
                return f"names no environment ({rule.why}): give it one the workflow is published to, or switch it off"
        if item.action == "update" and _replaced(item.before, item.after):
            item.note = "replaced" + (": a new address and secret" if item.after["kind"] not in ("cron", "app") else "")
        elif item.action == "create" and item.after["kind"] in ("webhook", "email"):
            item.note = "a new address"
        return await super().skipped(ctx, item, prune)

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        return [spec["environment"] for spec in (item.before, item.after) if spec and spec["environment"]]

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from agentcanvas.services.triggers import TriggerIn, TriggerPatch, TriggerService

        assert ctx.hooks is not None
        svc = TriggerService(ctx.session, ctx.hooks.keyring)
        wf, name = split(item.name)
        wf_id = ctx.wf_id(wf)
        assert wf_id is not None
        row = (await self._rows(ctx, wf_id)).get(name)
        replaces = row is not None and row.enabled and row.deployment_id is None  # it runs the draft already
        if item.action == "delete" or (row is not None and _replaced(item.before, item.after)):
            assert row is not None
            await svc.delete(row.id)
            row = None
            if item.action == "delete":
                return None
        spec, note = item.after, None
        config = dict(spec["config"])
        if spec["kind"] == "email" and (conn_name := config.pop("connection", None)):
            conn = await ctx.session.scalar(
                select(Connection).where(Connection.project_id == ctx.project_id, Connection.name == conn_name)
            )
            if conn is None:
                raise InvalidInput(f"trigger '{name}': the project has no connection named '{conn_name}'")
            config["connection_id"] = conn.id
        if row is None:
            dep = await _deployment(ctx, wf_id, spec["environment"]) if spec["environment"] else None
            made = TriggerIn(kind=spec["kind"], deployment_id=dep.id if dep else None, config=config)
            row, shown = await svc.create(wf_id, made, enabled=spec["enabled"], replaces=replaces)
            del shown  # shown once to whoever asks for it in the trigger's settings, never in a manifest's answer
            note = _secret_note(row)
        else:
            b, a = _trigger_normal(item.before)["config"], _trigger_normal(spec)["config"]
            changed = {k for k in {*a, *b} if key_of(a.get(k)) != key_of(b.get(k))}
            if spec["kind"] == "form" and changed:
                row, _ = await svc.update(row.id, TriggerPatch(config=config))
            elif spec["kind"] == "email" and changed - {"input_mapping"}:
                given = {k: v for k, v in config.items() if k not in ("source", "connection_id", "input_mapping")}
                row, _ = await svc.update(row.id, TriggerPatch(config=given))
            elif spec["kind"] == "app" and changed & {"params", "connection"}:  # other items: it starts afresh
                given = {"params": config.get("params") or {}, "connection": config.get("connection")}
                row, _ = await svc.update(row.id, TriggerPatch(config=given))
            if spec["kind"] in ("email", "webhook", "app") and "input_mapping" in changed:
                row, _ = await svc.update(row.id, TriggerPatch(input_mapping=config.get("input_mapping")))
            if spec["kind"] == "webhook" and "keep_types" in changed:  # not a setting of its own anywhere else
                row.config = {**row.config, "keep_types": bool(a.get("keep_types", True))}
        row.config = {**row.config, TRIGGER_NAME: name}
        await svc.set_enabled(row.id, spec["enabled"], commit=False)
        await ctx.session.commit()
        return note


def _public(config: dict[str, Any]) -> dict[str, Any]:
    from agentcanvas.services.triggers import PRIVATE

    return {k: v for k, v in config.items() if k not in (*PRIVATE, "mailbox", TRIGGER_NAME, *DERIVED)}


def _trigger_normal(spec: Any) -> Any:
    """A trigger spec with the defaults its kind fills in, so a manifest may leave them out."""
    from agentcanvas.services.app_triggers import AppConfig
    from agentcanvas.services.triggers import CronConfig, FormConfig, WebhookConfig

    if spec is None:
        return None
    config = dict(spec["config"])
    try:
        if spec["kind"] == "cron":
            config = CronConfig.model_validate(config).model_dump()
        elif spec["kind"] == "form":
            config = FormConfig.model_validate(config).model_dump()
        elif spec["kind"] == "app":
            config = AppConfig.model_validate(config).model_dump()
        elif spec["kind"] == "webhook":
            hook = WebhookConfig.model_validate(config).checked()
            config = hook.model_dump(exclude_none=True) | ({"hmac": hook.hmac.model_dump()} if hook.hmac else {})
    except (ValidationError, DomainError):
        pass  # compared as given; apply says what is wrong
    return {**spec, "config": canon(config)}


def _starts_on_draft(before: Any) -> bool:
    """Whether a trigger that names no environment did not run the draft before (services/draft_triggers.py)."""
    return before is None or bool(before["environment"]) or not before["enabled"]


def _replaced(before: Any, after: Any) -> bool:
    """Whether a trigger's change needs a new trigger (what an existing one cannot change)."""
    if before is None or after is None:
        return False
    b, a = _trigger_normal(before), _trigger_normal(after)
    if b["kind"] != a["kind"] or b["environment"] != a["environment"]:
        return True
    bc, ac = b["config"], a["config"]
    keys = {*bc, *ac}
    if a["kind"] == "cron":
        mutable: set[str] = set()
    elif a["kind"] == "webhook":
        mutable = {"input_mapping", "keep_types"}
    elif a["kind"] == "email":
        mutable = keys - {"source", "connection"}
    elif a["kind"] == "app":  # another app, event or identity is another trigger
        mutable = {"params", "connection", "input_mapping"}
    else:
        mutable = keys
    return any(key_of(bc.get(k)) != key_of(ac.get(k)) for k in keys - mutable)


def _secret_note(t: Trigger) -> str | None:
    config = t.config or {}
    if t.kind == "webhook" or (t.kind == "email" and config.get("auth")):
        if config.get("auth") == "preset" and not any(k in config for k in ("secret", "password_hash")):
            return "needs secret: paste the app's signing secret in the trigger's settings"
        return "needs secret: make a new secret (Rotate) in the trigger's settings to see it and its address"
    return None


# ---- release gates
class GateSpec(gates.GateRules):
    """A gate as `gate.yaml` holds it: every field of the gate (N3). `dataset_version`: null while the gate measures
    with its dataset's latest version, which is the one the files carry. An older one comes with `dataset_hash`, its
    examples' own: version numbers mean nothing in another project, so the number counts only where that matches."""

    model_config = ConfigDict(extra="forbid")
    dataset: str = Field(min_length=1)
    dataset_hash: str | None = None


class GateKind(Kind):
    key, permission, order = "gate", "policies.manage", 60

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        return [split(item.name)[1]]

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        out = {}
        for wf, row in ctx.rows.items():
            sets = {d.id: (n, v.number) for n, (d, v) in (await _datasets(ctx, row.id)).items()}
            q = select(ReleaseGate).where(ReleaseGate.workflow_id == row.id).order_by(ReleaseGate.environment)
            for g in (await ctx.session.scalars(q)).all():
                dataset, latest = sets.get(g.dataset_id, (g.dataset_id, None))
                spec = {**gates.rules_of(g), "dataset": dataset, "min_scores": g.min_scores or {}}
                if g.dataset_version == latest:
                    spec["dataset_version"] = None
                elif g.dataset_version is not None:
                    spec["dataset_hash"] = await self._hash(ctx, g.dataset_id, g.dataset_version)
                out[f"{wf}/{g.environment}"] = canon(spec)
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for wf in workflow_folders(files):
            path = f"workflows/{wf}/gate.yaml"
            for env, given in _mapping(load_yaml(files, path, {}), path).items():
                if not ENV.match(str(env)):
                    raise InvalidInput(f"{path}: '{env}' is not an environment", file=path)
                g = _checked(GateSpec, given, f"{path} {env}")
                assert isinstance(g, GateSpec)
                gates.check_rules(g)
                stated = {"dataset", "min_scores", "max_regression", *g.model_fields_set}
                out[f"{wf}/{env}"] = canon({k: v for k, v in g.model_dump().items() if k in stated})
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[str, dict[str, Any]] = {}
        for name, spec in sorted(specs.items()):
            wf, env = split(name)
            by.setdefault(wf, {})[env] = spec
        for wf, doc in by.items():
            files[f"workflows/{wf}/gate.yaml"] = dump_yaml(doc)

    @staticmethod
    def _whole(before: Any, after: Any) -> dict[str, Any]:
        """`after` with the fields its file leaves out as the project's gate has them: a file from before a field
        existed must not switch that condition off."""
        base = before or GateSpec(dataset=after["dataset"]).model_dump()
        out = {**base, **after}
        if out["dataset_version"] is None:  # the latest when it was saved: a gate that did not follow is not changed
            out["dataset_version"] = base["dataset_version"]
        out.pop("dataset_hash", None)
        return canon(out)

    def same(self, before: Any, after: Any) -> bool:
        return super().same(self._whole(None, before), self._whole(before, after))

    def diff(self, before: Any, after: Any) -> list[dict[str, Any]]:
        return super().diff(self._whole(None, before), self._whole(before, after)) if before and after else []

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        if item.action in ("create", "update") and (number := item.after.get("dataset_version")) is not None:
            wf_id = ctx.wf_id(split(item.name)[0])
            found = (await _datasets(ctx, wf_id)).get(item.after["dataset"]) if wf_id else None
            if found is None or not await self._pinned(ctx, found[0].id, item.after):
                if item.action == "update" and [d["path"] for d in item.diff] == ["dataset_version"]:
                    return f"this project's dataset has no such version {number}: the gate keeps the version it has"
                item.note = f"measures with the dataset's latest version: this project has no such version {number}"
        return await super().skipped(ctx, item, prune)

    @staticmethod
    async def _hash(ctx: Ctx, dataset_id: str, number: int) -> str | None:
        """The hash of one version's examples (their ids aside, which a copy gives anew); None: no such version, or
        an empty one."""
        q = select(DatasetVersion.examples).where(
            DatasetVersion.dataset_id == dataset_id, DatasetVersion.number == number
        )
        examples = await ctx.session.scalar(q)
        if not examples:
            return None
        plain = [{k: v for k, v in _example(e).items() if k != "id"} for e in examples]
        return hashlib.sha256(key_of(plain).encode()).hexdigest()[:16]

    async def _pinned(self, ctx: Ctx, dataset_id: str, spec: dict[str, Any]) -> int | None:
        """The version `spec` names, when this project has that very one."""
        number, wanted = spec.get("dataset_version"), spec.get("dataset_hash")
        if number is None:
            return None
        have = await self._hash(ctx, dataset_id, number)
        return number if have is not None and wanted in (None, have) else None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from datetime import UTC, datetime

        from agentcanvas.services.datasets import DatasetService

        assert ctx.hooks is not None
        wf, env = split(item.name)
        wf_id = ctx.wf_id(wf)
        assert wf_id is not None
        gate = await ctx.session.scalar(
            select(ReleaseGate).where(ReleaseGate.workflow_id == wf_id, ReleaseGate.environment == env)
        )
        if item.action == "delete":
            assert gate is not None
            await ctx.session.delete(gate)
            await ctx.session.commit()
            return None
        spec = self._whole(item.before, item.after)
        found = (await _datasets(ctx, wf_id)).get(spec["dataset"])
        if found is None:
            raise InvalidInput(f"gate {item.name}: '{wf}' has no dataset named '{spec['dataset']}'")
        evaluators = await _evaluators(ctx, wf_id)
        if unknown := sorted(set(spec["min_scores"]) - {e.name for e in evaluators}):
            raise InvalidInput(f"gate {item.name}: '{unknown[0]}' is not an evaluator of '{wf}'")
        # the version the file names, when the project has it; else the latest, whose examples the files carry
        number = await self._pinned(ctx, found[0].id, item.after)
        version = await DatasetService(ctx.session).version(found[0].id, number)
        if not spec["min_scores"] and not gates.fitting(evaluators, version.examples):
            raise InvalidInput(f"gate {item.name}: add an evaluator to '{wf}' before gating a release on it")
        if gate is None:
            gate = ReleaseGate(id=new_id("gate"), workflow_id=wf_id, environment=env)
            ctx.session.add(gate)
        rules = GateSpec.model_validate(spec if item.before else item.after)
        measures = await ctx.hooks.snapshot_gate(evaluators, spec["min_scores"], version.examples)
        gates.check_bounds(rules, measures)
        gates.set_rules(gate, rules)
        gate.dataset_id, gate.dataset_version, gate.evaluators = found[0].id, version.number, measures
        gate.updated_by, gate.updated_at = ctx.user_id, datetime.now(UTC)
        await ctx.session.commit()
        return f"measures with version {version.number} of '{spec['dataset']}'"


# ---- online evaluators
class OnlineSpec(BaseModel):
    sampling: float = Field(default=1.0, ge=0, le=1)
    filter: dict[str, Any] = Field(default_factory=dict)
    alert_below: float | None = Field(default=None, ge=0, le=1)
    alert_drop: float | None = Field(default=None, gt=0, le=1)
    window_minutes: int = Field(default=60, ge=5, le=1440)
    min_samples: int = Field(default=5, ge=1, le=1000)


class OnlineKind(Kind):
    key, permission, order = "online_evaluator", "eval.manage", 70

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        out = {}
        for wf, row in ctx.rows.items():
            q = (
                select(OnlineEvaluator, Evaluator.name, Deployment.environment)
                .join(Evaluator, Evaluator.id == OnlineEvaluator.evaluator_id)
                .join(Deployment, Deployment.id == OnlineEvaluator.deployment_id)
                .where(Deployment.workflow_id == row.id)
            )
            for o, ev, env in (await ctx.session.execute(q)).all():
                out[f"{wf}/{env}/{ev}"] = _online_spec(o)
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for path in sorted(files):
            m = re.fullmatch(r"workflows/([^/]+)/online/([^/]+)\.yaml", path)
            if not m:
                continue
            if not ENV.match(m[2]):
                raise InvalidInput(f"{path}: '{m[2]}' is not an environment", file=path)
            for ev, given in _mapping(load_yaml(files, path, {}), path, "evaluator name: settings").items():
                spec = _checked(OnlineSpec, given or {}, f"{path} {ev}")
                out[f"{m[1]}/{m[2]}/{ev}"] = canon(spec.model_dump())
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[tuple[str, str], dict[str, Any]] = {}
        for name, spec in sorted(specs.items()):
            wf, rest = split(name)
            env, _, ev = rest.partition("/")
            by.setdefault((wf, env), {})[ev] = spec
        for (wf, env), doc in by.items():
            files[f"workflows/{wf}/online/{env}.yaml"] = dump_yaml(doc)

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        if item.action in ("create", "update"):
            wf, rest = split(item.name)
            env = rest.partition("/")[0]
            if await _deployment(ctx, ctx.wf_id(wf), env) is None:
                return f"waits for a deployment in {env}: publish the workflow there, then apply again"
        return await super().skipped(ctx, item, prune)

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        return [split(item.name)[1].partition("/")[0]]

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from agentcanvas.evaluation import ONLY_IN_EXPERIMENTS

        wf, rest = split(item.name)
        env, _, ev = rest.partition("/")
        wf_id = ctx.wf_id(wf)
        dep = await _deployment(ctx, wf_id, env)
        assert wf_id is not None and dep is not None
        evaluator = next((e for e in await _evaluators(ctx, wf_id) if e.name == ev), None)
        row = None
        if evaluator is not None:
            row = await ctx.session.scalar(
                select(OnlineEvaluator).where(
                    OnlineEvaluator.deployment_id == dep.id, OnlineEvaluator.evaluator_id == evaluator.id
                )
            )
        if item.action == "delete":
            assert row is not None
            await ctx.session.delete(row)
            await ctx.session.commit()
            return None
        if evaluator is None:
            raise InvalidInput(f"online evaluator {item.name}: '{wf}' has no evaluator named '{ev}'")
        if evaluator.kind in ONLY_IN_EXPERIMENTS:
            raise InvalidInput(f"online evaluator {item.name}: a {evaluator.kind} evaluator runs in experiments only")
        spec = item.after
        if row is None:
            row = OnlineEvaluator(id=new_id("oev"), deployment_id=dep.id, evaluator_id=evaluator.id,
                                  created_by=ctx.user_id)  # fmt: skip
            ctx.session.add(row)
        for k in OnlineSpec.model_fields:
            setattr(row, k, spec[k])
        await ctx.session.commit()
        return None


def _online_spec(o: OnlineEvaluator) -> dict[str, Any]:
    return canon({"sampling": o.sampling, "filter": o.filter or {}, "alert_below": o.alert_below,
                  "alert_drop": o.alert_drop, "window_minutes": o.window_minutes,
                  "min_samples": o.min_samples})  # fmt: skip


# ---- deployment pins: shown, never applied
class DeploymentKind(Kind):
    key, permission, order = "deployment", "deployment.publish", 80

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        out = {}
        for wf, row in ctx.rows.items():
            q = (
                select(Deployment.environment, WorkflowVersion.semver)
                .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
                .where(Deployment.workflow_id == row.id, Deployment.active.is_(True))
            )
            for env, semver in (await ctx.session.execute(q)).all():
                out[f"{wf}/{env}"] = {"version": semver}
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for wf, pins in _mapping(root.get("deployments") or {}, ROOT, "deployments: workflow: {env: version}").items():
            for env, version in _mapping(pins or {}, ROOT, f"deployments: {wf}: environment: version").items():
                if not ENV.match(str(env)):
                    raise InvalidInput(f"{ROOT}: deployments: {wf}: '{env}' is not an environment", file=ROOT)
                out[f"{wf}/{env}"] = {"version": str(version)}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[str, dict[str, str]] = {}
        for name, spec in sorted(specs.items()):
            wf, env = split(name)
            by.setdefault(wf, {})[env] = spec["version"]
        if by:
            root["deployments"] = by

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        wf, env = split(item.name)
        if item.action == "delete":
            return "take it down in Publish (DELETE /v1/deployments/{id}): apply does not change what is live"
        if item.action in ("create", "update"):
            version = item.after["version"]
            exists = ctx.wf_id(wf) is not None and await ctx.session.scalar(
                select(WorkflowVersion.id).where(
                    WorkflowVersion.workflow_id == ctx.wf_id(wf), WorkflowVersion.semver == version
                )
            )
            how = "promote" if exists else "publish"
            return (f"{how} {version} to {env} through the release flow (POST /v1/workflows/{{id}}/{how}): apply "
                    "does not change what is live; the environment's rules, gates and approvals apply")  # fmt: skip
        return None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:  # never: every change is skipped
        return None


# ---- the organisation's policies (only with org/policies.yaml, only for those who manage them)
class PolicySpec(BaseModel):
    description: str = Field("", max_length=1000)
    scope: Literal["node", "resource", "workflow"] = "node"
    match: str = Field("true", max_length=2000)
    require: str = Field(min_length=1, max_length=2000)
    severity: Literal["error", "warning"] = "error"
    environments: list[str] = Field(default_factory=list)
    enabled: bool = True
    runtime: Literal["off", "warn", "block"] = "block"


class PolicyKind(Kind):
    key, permission, order, in_workflow = "policy", "policies.manage", 90, False

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        return [None]  # the organisation's

    def managed(self, files: Files) -> bool:
        return POLICIES in files

    def exported(self, ctx: Ctx) -> bool:
        return ctx.org_can("policies.manage")

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        rows: list[OrgPolicy] = await PolicyRepo(ctx.session).list(ctx.org_id)
        return {p.name: canon({k: getattr(p, k) for k in PolicySpec.model_fields}) for p in rows}

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for name, given in _mapping(load_yaml(files, POLICIES, {}), POLICIES).items():
            if not str(name).strip() or len(str(name)) > 120:
                raise InvalidInput(f"{POLICIES}: a policy's name is 1 to 120 characters", file=POLICIES)
            spec = _checked(PolicySpec, given, f"{POLICIES} {name}")
            out[str(name)] = canon(spec.model_dump())
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        files[POLICIES] = dump_yaml({n: s for n, s in sorted(specs.items())})

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from agentcanvas.expr import ExpressionError
        from agentcanvas.services.environments import check_policy_environments
        from agentcanvas.validation.policies import check_policy

        repo = PolicyRepo(ctx.session)
        found = next((p for p in await repo.list(ctx.org_id) if p.name == item.name), None)
        if item.action == "delete":
            assert found is not None
            await repo.delete(ctx.org_id, found.id)
            return None
        spec = item.after
        try:
            check_policy(spec["match"], spec["require"])
        except ExpressionError as exc:
            raise InvalidInput(f"policy '{item.name}': {exc}") from None
        try:
            environments = await check_policy_environments(
                ctx.session, ctx.org_id, spec["environments"], found.environments if found else ()
            )
        except InvalidInput as exc:
            raise InvalidInput(f"policy '{item.name}': {exc.detail}") from None
        await repo.save(ctx.org_id, {"name": item.name, **spec, "environments": environments},
                        policy_id=found.id if found else None, created_by=ctx.user_id)  # fmt: skip
        return None


KINDS: list[Kind] = [
    SecretKind(), VariableKind(), PromptKind(), LibraryKind(), WorkflowKind(), EvaluatorKind(), DatasetKind(),
    TestCaseKind(), TriggerKind(), GateKind(), OnlineKind(), DeploymentKind(), PolicyKind(),
]  # fmt: skip


def register(kind: Kind) -> None:
    """Another kind of thing a manifest holds (replacing one with the same key)."""
    KINDS[:] = [k for k in KINDS if k.key != kind.key] + [kind]


from agentcanvas.services import manifest_project as _project_kinds  # noqa: E402, F401  (registers its kinds above)


# ------------------------------------------------------------------------------------------------- export ----
async def export(ctx: Ctx) -> Files:
    """The project as files (what `plan` against the same project calls all "none")."""
    project = await ctx.session.get(Project, ctx.project_id)
    assert project is not None
    root: dict[str, Any] = {"format": FORMAT, "project": {"name": project.name}}
    if ctx.environments:
        root["environments"] = list(ctx.environments)
    files: Files = {}
    for kind in KINDS:
        if kind.exported(ctx):
            kind.write(await kind.settled(ctx, await kind.current(ctx)), files, root)
    files[ROOT] = dump_yaml(root)
    return dict(sorted(files.items()))


def to_zip(files: Files) -> bytes:
    """The files as a zip, the same bytes for the same files (fixed times, sorted names)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, text in sorted(files.items()):
            info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, text.encode())
    return buf.getvalue()


def from_upload(files: dict[str, str] | None, archive: str | None) -> Files:
    """The files a request sent: as a map of path -> text, or a zip (base64); checked for size and paths."""
    if (files is None) == (archive is None):
        raise InvalidInput("send the manifest as `files` (path -> text) or as `archive` (a zip, base64)")
    if archive is not None:
        try:
            raw = base64.b64decode(archive, validate=True)
        except (binascii.Error, ValueError):
            raise InvalidInput("`archive` is not base64") from None
        files = _unzip(raw)
    assert files is not None
    if len(files) > MAX_FILES:
        raise InvalidInput(f"a manifest has at most {MAX_FILES} files")
    if sum(len(t.encode()) for t in files.values()) > MAX_BYTES:
        raise InvalidInput(f"a manifest holds at most {MAX_BYTES // (1024 * 1024)} MB")
    out: Files = {}
    for path, text in files.items():
        clean = path.strip().removeprefix("./")
        if not safe_relative(clean) or "\\" in clean:
            raise InvalidInput(f"'{path[:200]}' is not a path inside the manifest")
        out[clean] = text
    if ROOT not in out:
        raise InvalidInput(f"a manifest has {ROOT} at its top")
    return out


def _unzip(raw: bytes) -> Files:
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise InvalidInput("`archive` is not a zip file") from None
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES:
        raise InvalidInput(f"a manifest has at most {MAX_FILES} files")
    if sum(i.file_size for i in infos) > MAX_BYTES:
        raise InvalidInput(f"a manifest holds at most {MAX_BYTES // (1024 * 1024)} MB")
    out: Files = {}
    left = MAX_BYTES
    for i in infos:
        try:
            with zf.open(i) as fh:
                data = fh.read(left + 1)  # what the header says is not trusted
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError) as exc:  # encrypted, damaged
            raise InvalidInput(f"{i.filename[:200]} cannot be read from the zip: {exc}") from None
        left -= len(data)
        if left < 0:
            raise InvalidInput(f"a manifest holds at most {MAX_BYTES // (1024 * 1024)} MB")
        try:
            out[i.filename] = data.decode()
        except UnicodeDecodeError:
            raise InvalidInput(f"{i.filename[:200]} is not UTF-8 text") from None
    return out


# --------------------------------------------------------------------------------------------- plan, apply ----
@dataclass
class Plan:
    items: list[Item]
    warnings: list[str]
    prune: bool
    project_name: str | None = None

    @property
    def hash(self) -> str:
        """What apply checks: every item, and the whole of each spec it compares (not only what the plan shows)."""
        doc = {"format": FORMAT, "prune": self.prune,
               "items": [{**i.public(), "b": key_of(i.before), "a": key_of(i.after)} for i in self.items]}  # fmt: skip
        return hashlib.sha256(key_of(doc).encode()).hexdigest()

    def summary(self) -> dict[str, int]:
        out = {"create": 0, "update": 0, "delete": 0, "none": 0, "skipped": 0}
        for i in self.items:
            if i.skipped and i.action != "none":
                out["skipped"] += 1
            else:
                out[i.action] += 1
        return out


def _root(files: Files) -> dict[str, Any]:
    root = _mapping(load_yaml(files, ROOT, {}), ROOT)
    fmt = root.get("format", FORMAT)
    if fmt != FORMAT:
        raise InvalidInput(f"{ROOT}: format {fmt} is not one this server reads (it reads {FORMAT})", file=ROOT)
    return root


KNOWN = (
    re.compile(r"^agentcanvas\.yaml$"),
    re.compile(r"^org/policies\.yaml$"),
    re.compile(
        r"^workflows/[^/]+/(workflow\.ir\.json|layout\.json|tests\.json|triggers\.yaml|gate\.yaml|datasets\.yaml)$"
    ),
    re.compile(r"^workflows/[^/]+/(datasets/[^/]+\.jsonl|evaluators/[^/]+\.yaml|online/[^/]+\.yaml)$"),
    re.compile(r"(^|/)(README(\.md)?|\.gitignore|\.gitattributes)$"),
)


async def plan(ctx: Ctx, files: Files, prune: bool = False) -> Plan:
    """What apply would do to bring the project to `files`. Reads only."""
    root = _root(files)
    known = [*KNOWN, *(re.compile(p) for k in KINDS for p in k.paths)]
    warnings = [f"{p}: not a file this server reads; left alone" for p in sorted(files)
                if not any(k.search(p) for k in known)]  # fmt: skip
    given_envs = root.get("environments")
    if isinstance(given_envs, list) and ctx.environments is not None:
        if missing := sorted(set(map(str, given_envs)) - set(ctx.environments)):
            warnings.append(f"environment '{missing[0]}' is not one of the organisation's: an admin adds it in "
                            "Settings > Organisation")  # fmt: skip
    desired_workflows = ctx.wanted = set(workflow_folders(files))
    items: list[Item] = []
    for kind in KINDS:
        if not kind.managed(files):
            continue
        before = await kind.settled(ctx, await kind.current(ctx))
        after = await kind.settled(ctx, kind.read(files, root))
        for name in sorted({*before, *after}):
            b, a = before.get(name), after.get(name)
            action: Action = (
                "create" if b is None else "delete" if a is None else "none" if kind.same(b, a) else "update"
            )
            item = Item(kind.key, name, action, kind.diff(b, a) if action == "update" else [], before=b, after=a)
            if action != "none":
                item.skipped = (
                    _needs_workflow(ctx, item, desired_workflows) if kind.in_workflow else None
                ) or await kind.skipped(ctx, item, prune)
            items.append(item)
    project = root.get("project")
    name = project.get("name") if isinstance(project, dict) else None
    return Plan(items, warnings, prune, str(name) if name else None)


def _order(plan_: Plan) -> list[Item]:
    by_key = {k.key: k for k in KINDS}
    todo = [i for i in plan_.items if i.action != "none" and not i.skipped]
    deletes = sorted((i for i in todo if i.action == "delete"),
                     key=lambda i: (-by_key[i.kind].order, by_key[i.kind].rank(i)))  # fmt: skip
    rest = sorted(
        (i for i in todo if i.action != "delete"), key=lambda i: (by_key[i.kind].order, by_key[i.kind].rank(i))
    )
    return deletes + rest


def check_permissions(ctx: Ctx, plan_: Plan) -> None:
    """403 naming what the caller may not change, before anything is applied."""
    by_key = {k.key: k for k in KINDS}
    missing: dict[str, str] = {}
    for item in _order(plan_):
        kind = by_key[item.kind]
        allowed = ctx.org_can(kind.permission) if kind.key == "policy" else ctx.can(kind.permission)
        if not allowed:
            missing.setdefault(kind.permission, f"{item.kind} {item.name}")
    if missing:
        perm, first = next(iter(missing.items()))
        raise Forbidden(
            f"applying this needs the permission '{perm}' (for {first}); you may plan it but not apply it",
            permissions=sorted(missing),
        )


async def check_environments(ctx: Ctx, plan_: Plan) -> None:
    """403 for a token confined to environments when an item changes what another one runs, before anything is
    applied."""
    if ctx.may_change is None:
        return
    by_key = {k.key: k for k in KINDS}
    for item in _order(plan_):
        if ctx.new_project and by_key[item.kind].key != "policy":
            continue
        for environment in await by_key[item.kind].environments(ctx, item):
            try:
                ctx.may_change(environment)
            except Forbidden as exc:
                raise Forbidden(f"{item.kind} {item.name}: {exc.detail}") from None


async def apply(ctx: Ctx, plan_: Plan) -> list[Item]:
    """Do the plan, in order (deletes first, the other way round); stops at the first failure, which names what was
    already done. Returns the items applied, each with what to know about it (`note`)."""
    assert ctx.hooks is not None
    check_permissions(ctx, plan_)
    await check_environments(ctx, plan_)
    by_key = {k.key: k for k in KINDS}
    todo = _order(plan_)
    new = [i.name for i in todo if i.kind == "workflow" and i.action == "create"]
    ctx.new_ids = dict(zip(new, sorted(new_id("wf") for _ in new), strict=True))  # oldest first, as exported
    code = [i for i in todo if i.kind == "code"]
    ctx.code = {"delete": [i for i in code if i.action == "delete"], "write": [i for i in code if i.action != "delete"]}
    done: list[Item] = []
    try:
        for item in todo:
            try:
                if by_key[item.kind].names_code and item.after is not None:
                    item.after = local(ctx, item.after)
                note = await by_key[item.kind].apply(ctx, item)
            except DomainError as exc:
                await ctx.session.rollback()
                raise type(exc)(
                    f"{item.kind} {item.name}: {exc.detail}",
                    **{**exc.extra, "applied": [f"{i.kind} {i.name}" for i in done]},
                ) from None
            if note:
                item.note = f"{item.note}; {note}" if item.note else note
            done.append(item)
    finally:
        if any(i.kind == "variable" for i in done):
            await ctx.hooks.secrets_changed()
        if any(i.kind == "policy" for i in done):
            ctx.hooks.rules_changed()
    return done
