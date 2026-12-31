"""Workflow use-cases: create, edit (whole IR or commands), layout, validate, generate code."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import cloudmodels
from agentcanvas.connectors import lower as lowering
from agentcanvas.connectors import own
from agentcanvas.db.models import (
    Connection,
    Deployment,
    KnowledgeBase,
    Organization,
    OrgConnector,
    Project,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.db.repositories import PolicyRepo, ProjectRepo, WorkflowRepo
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.i18n import said
from agentcanvas.ids import new_id
from agentcanvas.ir.canonical import ir_hash
from agentcanvas.ir.commands import Command, CommandError, apply_batch
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import ModelOverlay, Registry, without_sampling
from agentcanvas.services import org_settings
from agentcanvas.services.projects import PROJECT_OF
from agentcanvas.settings import Settings
from agentcanvas.validation import Diagnostic, allow_lists, validate
from agentcanvas.validation.engine import SEVERITY_ORDER, error, warning
from agentcanvas.validation.policies import Policy

TEMPLATES = Path(__file__).parents[1] / "registry" / "templates"
DEV_TEMPLATES = Path(__file__).parents[2] / "examples"  # demo workflows with dev-only imports


@dataclass
class WorkflowView:
    row: WorkflowRow
    workflow: Workflow
    diagnostics: list[Diagnostic]


# A model block that follows the project's model (Settings > Models) instead of naming its own: its config has
# `use_project_model: true` and keeps a copy of the project's model in `model` (so anything that reads the IR without
# knowing the flag, an older server or an import elsewhere, still finds a model). Runs, checks and exports put the
# project's current model there first (`with_project_model`); exports also drop the flag.
PROJECT_MODEL = "use_project_model"
PROJECT_MODEL_KEYS = ("model", "base_url", "api_key")  # what the project's model sets; the block keeps the rest


def _as_project_model(config: dict[str, Any], default: dict[str, Any], flag: bool = True) -> dict[str, Any]:
    kept = {k: v for k, v in config.items() if k not in (*PROJECT_MODEL_KEYS, PROJECT_MODEL)}
    out, _ = without_sampling(str(default.get("model", "")), {**kept, **default})  # W020
    return {**out, PROJECT_MODEL: True} if flag else out


def with_default_model(doc: Any, default: dict[str, Any], *, only_following: bool = False, flag: bool = True) -> Any:
    """A template whose chat models (subgraphs included) follow the project's default model from first-run setup;
    their other settings (temperature, max tokens…) stay. `only_following`: only the blocks that already follow it
    (a run, a check or an export of a saved workflow); `flag=False`: the concrete model, without the flag."""
    if isinstance(doc, list):
        return [with_default_model(x, default, only_following=only_following, flag=flag) for x in doc]
    if not isinstance(doc, dict):
        return doc
    out = {k: with_default_model(v, default, only_following=only_following, flag=flag) for k, v in doc.items()}
    config = out.get("config")
    if out.get("type") == "model.chat" and isinstance(config, dict):
        if not only_following or config.get(PROJECT_MODEL):
            out["config"] = _as_project_model(config, default, flag)
        elif not flag:
            out["config"] = {k: v for k, v in config.items() if k != PROJECT_MODEL}
    return out


def follows_project_model(doc: Any) -> bool:
    return any(b["config"].get(PROJECT_MODEL) for b in model_blocks(doc))


def with_project_model(wf: Workflow, default: dict[str, Any] | None, *, export: bool = False) -> Workflow:
    """`wf` with the blocks that follow the project's model set to `default` (the project's `default_model`); for an
    export, the flag is dropped from every block, so generated code sees plain model settings. Unchanged when no
    block follows it (and not an export), or the project has no model (they keep their copy)."""
    doc = wf.model_dump(mode="json")
    if not follows_project_model(doc):
        return wf
    if default and default.get("model"):
        doc = with_default_model(doc, default, only_following=True, flag=not export)
    elif export:  # no project model: the copy it keeps is the model
        doc = _without_flag(doc)
    else:
        return wf
    return Workflow.model_validate(doc)


def _without_flag(doc: Any) -> Any:
    if isinstance(doc, list):
        return [_without_flag(x) for x in doc]
    if not isinstance(doc, dict):
        return doc
    out = {k: _without_flag(v) for k, v in doc.items()}
    if out.get("type") == "model.chat" and isinstance(out.get("config"), dict):
        out["config"] = {k: v for k, v in out["config"].items() if k != PROJECT_MODEL}
    return out


async def project_default_model(session: AsyncSession, project_id: str | None) -> dict[str, Any] | None:
    """The project's model from Settings > Models ({model, base_url?, api_key?}), or None."""
    if not project_id:
        return None
    project = await session.get(Project, project_id)
    default = ((project.settings or {}) if project else {}).get("default_model")
    return default if isinstance(default, dict) and default.get("model") else None


def model_blocks(doc: Any) -> list[dict[str, Any]]:
    """Every model block (`model.chat`) of a workflow document, those in groups of steps (subgraphs) included."""
    if isinstance(doc, list):
        return [b for x in doc for b in model_blocks(x)]
    if not isinstance(doc, dict):
        return []
    found = [doc] if doc.get("type") == "model.chat" and isinstance(doc.get("config"), dict) else []
    return found + [b for v in doc.values() for b in model_blocks(v)]


def missing_keys(doc: Any, secrets: dict[str, str]) -> list[tuple[dict[str, Any], str, str, bool]]:
    """Model blocks whose provider needs a key that is nowhere (W033): (block, model, key, is a backup model). A
    model in your own cloud account is W030's; a `$secret` the block names is the publish checklist's."""
    from agentcanvas.adapters.langchain.nodes import PROVIDER_KEYS, has_provider_key

    out = []
    for block in model_blocks(doc):
        config = block["config"]
        own = str(config.get("model") or "")
        models = [(own, config, False)] + [(str(b), {}, True) for b in config.get("fallbacks") or [] if b]
        for model, params, backup in models:
            provider = model.partition(":")[0]
            if (key := PROVIDER_KEYS.get(provider)) and not has_provider_key(provider, params, secrets):
                out.append((block, model, key, backup))
    return out


def missing_key_text(name: str, model: str, key: str, backup: bool) -> str:
    if backup:
        return said("model.warn.backupKey", name=name, model=model, key=key)
    return said("model.warn.key", name=name, model=model, key=key)


GALLERY = "gallery"  # a template's `metadata.gallery`: category, tags, difficulty, sample_input (S23)
SAMPLE_INPUT = "sample_input"  # a workflow's `metadata.sample_input`: its template's, the Run tab's first input
GALLERY_CATEGORIES = (
    "Getting started", "Customer support", "Content", "Sales", "Data extraction", "Research", "HR", "Engineering",
    "Operations",
)  # fmt: skip


def template_gallery(doc: dict[str, Any]) -> dict[str, Any]:
    """The gallery metadata of a template document ({} when it has none)."""
    g = (doc.get("metadata") or {}).get(GALLERY)
    return g if isinstance(g, dict) else {}


def block_types(doc: Any) -> set[str]:
    """Block types in a workflow document, groups of steps (subgraphs) included."""
    out: set[str] = set()
    if isinstance(doc, dict):
        for key in ("nodes", "resources"):
            out |= {i["type"] for i in doc.get(key) or [] if isinstance(i, dict) and isinstance(i.get("type"), str)}
        for value in doc.values():
            out |= block_types(value)
    elif isinstance(doc, list):
        for value in doc:
            out |= block_types(value)
    return out


def runs_in(settings: Settings, doc: dict[str, Any]) -> bool:
    """A template the server can run: the hosted service, and a server that keeps workspace code in a sandbox, refuse
    blocks that execute workspace code on the host (E041)."""
    if settings.edition != "hosted" and not settings.isolates_workspace_code:
        return True
    from agentcanvas.registry import default_registry

    registry = default_registry()
    return not any((m := registry.get(t)) is not None and m.hosted_forbidden for t in block_types(doc))


def without_gallery(doc: dict[str, Any]) -> dict[str, Any]:
    """A template document as a workflow: the gallery metadata only describes the template, and its kit (what it
    brings beside the workflow) is added once, so both are dropped."""
    out = {k: v for k, v in doc.items() if k != "metadata"}
    meta = {k: v for k, v in (doc.get("metadata") or {}).items() if k not in (GALLERY, "kit")}
    return {**out, "metadata": meta} if meta else out


def list_templates(settings: Settings) -> dict[str, dict[str, Any]]:
    dirs = [TEMPLATES] + ([DEV_TEMPLATES] if settings.env in ("dev", "test") else [])
    out: dict[str, dict[str, Any]] = {}
    for d in dirs:
        for p in sorted(d.glob("*.ir.json")):
            out[p.name.removesuffix(".ir.json")] = json.loads(p.read_text())
    return out


def _uses_connections(doc: Any) -> bool:
    """Whether a workflow (subgraphs included) has a step that acts naming a connection."""
    if isinstance(doc, dict):
        if str(doc.get("type", "")).startswith("action.") and (doc.get("config") or {}).get("connection"):
            return True
        return any(_uses_connections(v) for v in doc.values())
    if isinstance(doc, list):
        return any(_uses_connections(v) for v in doc)
    return False


class WorkflowService:
    def __init__(
        self, session: AsyncSession, settings: Settings, registry_for: Callable[[str], Registry] | None = None
    ):
        self.repo = WorkflowRepo(session)
        self.projects = ProjectRepo(session)
        self.settings = settings
        self.registry_for = registry_for  # project id -> registry incl. workspace custom nodes
        self._policies: dict[str, list[Policy]] = {}  # project id -> its organisation's policies (FR-X-19)
        self._org: dict[str, Settings] = {}  # project id -> the server's settings as its organisation has them
        self._lists: dict[str, allow_lists.AllowLists] = {}  # project id -> its organisation's approved lists
        self._models: dict[str, ModelOverlay] = {}  # project id -> its organisation's model registry (AIQ-06a)

    def registry(self, project_id: str) -> Registry | None:
        from agentcanvas.services import projects

        provider = self.registry_for or (projects.CURRENT.run_registry if projects.CURRENT else None)
        return provider(project_id) if provider else None

    async def policies(self, project_id: str) -> list[Policy]:
        if project_id not in self._policies:
            rows = await PolicyRepo(self.repo.s).of_project(project_id)
            self._policies[project_id] = [Policy.model_validate(r, from_attributes=True) for r in rows]
        return self._policies[project_id]

    async def allow_lists(self, project_id: str) -> allow_lists.AllowLists:
        """The organisation's approved models and connectors (AIQ-01)."""
        if project_id not in self._lists:
            own = await self.repo.s.scalar(
                select(Organization.settings).join(Project, Project.org_id == Organization.id)
                .where(Project.id == project_id)
            )  # fmt: skip
            self._lists[project_id] = allow_lists.of(own)
        return self._lists[project_id]

    async def models(self, project_id: str) -> ModelOverlay:
        """The organisation's model registry (Settings > Models): its own models, prices, dates and notes."""
        if project_id not in self._models:
            from agentcanvas.services import org_models

            self._models[project_id], self._lists[project_id] = await org_models.load_for_project(
                self.repo.s, project_id
            )
        return self._models[project_id]

    async def org_registry(self, project_id: str) -> Registry | None:
        """The project's registry (workspace nodes included) with the organisation's models; None without one."""
        registry = await asyncio.to_thread(self.registry, project_id)
        overlay = await self.models(project_id)
        return overlay.registry(registry) if overlay.models else registry

    async def _validate(
        self, wf: Workflow, project_id: str | None = None, *, environment: str | None = None
    ) -> list[Diagnostic]:
        """Validation diagnostics, with the organisation's policies for `environment` (None: as the editor sees
        them)."""
        # the registry reads the project's workspace (a walk of its folders, its node code): off the event loop; the
        # organisation's models are in it (their prices, dates, regions: AIQ-06a)
        registry = await self.org_registry(project_id) if project_id else None
        if follows_project_model(wf.model_dump(mode="json")):  # checked as it runs: with the project's model
            wf = with_project_model(wf, await project_default_model(self.repo.s, project_id))
        if project_id and project_id not in self._org:
            self._org[project_id] = await org_settings.of_project(self.repo.s, self.settings, project_id)
        settings = self._org.get(project_id or "", self.settings)
        policies = await self.policies(project_id) if project_id else None
        with own.using(await self.own_connectors(wf, project_id)):
            found = validate(
                wf, registry, edition=settings.edition, allow_local_mcp=settings.allow_local_mcp,
                isolated=settings.isolates_workspace_code, sandbox_mcp=settings.sandbox_mcp,
                javascript=settings.runs_javascript, policies=policies, environment=environment,
                publishing=environment is not None, max_steps=settings.recursion_limit,
            )  # fmt: skip
            found += await self._connectors(wf, project_id, environment)
        if project_id:
            found += allow_lists.check_lists(wf, await self.allow_lists(project_id))
        found += await self._cloud_credentials(
            wf, project_id, hosted=settings.edition == "hosted", environment=environment
        )
        found += self._provider_keys(wf, project_id, environment)
        found += await self._library(wf, project_id)
        found += await self._action_connections(wf, project_id, environment)
        found += await self._saved_prompts(wf, project_id, publishing=environment is not None)
        found += await self._to_fill_in(wf, project_id)
        if not any(r.type == "mcp.server" for r in wf.resources):
            return sorted(found, key=lambda d: SEVERITY_ORDER[d.severity])
        drift = await self._tool_drift(wf)
        return sorted(found + drift, key=lambda d: SEVERITY_ORDER[d.severity]) if drift else found

    async def _to_fill_in(self, wf: Workflow, project_id: str | None) -> list[Diagnostic]:
        """W136: a knowledge base the project does not have; W137: an address that only stands for the user's own."""
        from agentcanvas.validation.rules import to_fill_in

        if not project_id:
            return []
        found = to_fill_in.placeholder_addresses(wf)
        if to_fill_in.searches_knowledge(wf):
            rows = await self.repo.s.scalars(select(KnowledgeBase.name).where(KnowledgeBase.project_id == project_id))
            found += to_fill_in.missing_knowledge(wf, set(rows))
        return found

    async def _saved_prompts(self, wf: Workflow, project_id: str | None, *, publishing: bool) -> list[Diagnostic]:
        """W133: a block names a saved prompt (or a label of one) the project does not have: its runs use the
        block's own text. E134: the same when publishing, which would pin text nobody chose (AIQ-10)."""
        from agentcanvas.services.prompts import PromptService, uses_prompts

        doc = wf.model_dump(mode="json")
        if not project_id or not uses_prompts(doc):
            return []
        out = []
        for lk, why in await PromptService(self.repo.s).problems(project_id, doc):
            at = {"node_id": lk.node_id, "path": f"prompts.{lk.field}"}
            if publishing:
                hint = "save the prompt (Settings > Prompts), set its label, or unlink the setting"
                out.append(error("E134", f"'{lk.where}': {why}; publishing would pin the block's own text", **at,
                                 hint=hint))  # fmt: skip
            else:
                out.append(warning("W133", f"'{lk.where}': {why}; runs use the block's own text", **at))
        return out

    async def _library(self, wf: Workflow, project_id: str | None) -> list[Diagnostic]:
        """E150: the organisation library's code the workflow uses and the project does not pin (DEV-9b)."""
        from agentcanvas.services import projects, version_code
        from agentcanvas.workspace import library

        if not project_id or projects.CURRENT is None or f'"{library.LIBRARY_DIR}.' not in wf.model_dump_json():
            return []
        reg = projects.CURRENT

        def check() -> list[Diagnostic]:
            code = version_code.current(project_id)  # a version's own files, while it is checked for a release
            root = code.root if code is not None else reg.workspace(project_id).root
            return library.check_workflow(wf, root, reg.catalog(project_id, code))

        return await asyncio.to_thread(check)

    async def _action_connections(
        self, wf: Workflow, project_id: str | None, environment: str | None = None
    ) -> list[Diagnostic]:
        """E131: a step that acts names a connection it cannot use, or, publishing to an environment, one the project
        does not have there (every environment's connections and that environment's own, DEV-2); W132: one the
        project does not have yet, while editing (test runs preview it)."""
        if not project_id or not _uses_connections(wf.model_dump(mode="json")):
            return []
        from agentcanvas.validation.rules.actions import connection_problems

        q = select(Connection.name, Connection.kind).where(Connection.project_id == project_id)
        if environment is not None:
            q = q.where(or_(Connection.environment.is_(None), Connection.environment == environment))
        rows = await self.repo.s.execute(q.order_by(Connection.environment.is_not(None)))  # its own comes last: wins
        return connection_problems(wf, {name: kind for name, kind in rows.all()}, publishing=environment is not None)

    async def _cloud_credentials(
        self, wf: Workflow, project_id: str | None, *, hosted: bool, environment: str | None = None
    ) -> list[Diagnostic]:
        """W030: a model in your own cloud account with no credentials in sight (the project's secrets, or the
        server's identity, which the hosted edition does not lend)."""
        from agentcanvas.services import projects

        blocks = [r for r in wf.resources if r.type == "model.chat" and cloudmodels.cloud_of(r.config.get("model", ""))]
        if not blocks or not project_id:
            return []
        secrets = projects.CURRENT.secrets_for(project_id, environment) if projects.CURRENT else {}
        out = []
        for r in blocks:
            model = str(r.config["model"])
            # the server's identity is looked for in files: off the event loop
            problem = await asyncio.to_thread(cloudmodels.credentials_problem, model, secrets, hosted=hosted)
            if problem:
                out.append(warning("W030", f"'{r.name}': {problem}", node_id=r.id, path="config.model"))
        return out

    async def use_project_model(self, wf_id: str, expected_version: int | None = None) -> tuple[WorkflowView, int]:
        """Make every model block of the workflow (subgraphs included) follow the project's model, saved as an edit
        (a new draft version, validated); returns the view and how many blocks changed. `expected_version` None: the
        current one (a change of every workflow of the project at once)."""
        row = await self.repo.require(wf_id)
        if expected_version is not None and expected_version != row.version:  # as any edit: not over a newer one
            raise Conflict("workflow was modified by someone else; reload and retry", expected_version=expected_version)
        default = await project_default_model(self.repo.s, row.project_id)
        if default is None:
            raise InvalidInput("the project has no model yet: choose one in Settings > Models first")
        before = row.draft_ir
        after = with_default_model(before, default)
        changed = sum(a != b for a, b in zip(model_blocks(before), model_blocks(after), strict=True))
        if not changed:
            return await self._view(row), 0
        view = await self.replace(wf_id, after, row.version if expected_version is None else expected_version)
        return view, changed

    async def for_export(self, wf: Workflow, project_id: str) -> Workflow:
        """`wf` as generated code gets it: the blocks that follow the project's model name it, without the flag, and
        business app blocks are web API tools (with the organisation's settings for each app, e.g. a subdomain)."""
        wf = with_project_model(wf, await project_default_model(self.repo.s, project_id), export=True)
        if not lowering.has_blocks(wf):
            return wf
        rows = await self._org_connectors(project_id)
        with own.using(await self.own_connectors(wf, project_id)):
            return lowering.lower(wf, {cid: dict(r.params or {}) for cid, r in rows.items()})

    async def own_connectors(self, wf: Workflow, project_id: str | None) -> own.Own:
        """The organisation's own connectors `wf` names, to read its business app blocks with (`own.using`)."""
        return await own.of_project(self.repo.s, project_id, wf)

    async def _org_connectors(self, project_id: str | None) -> dict[str, OrgConnector]:
        org_id = (
            await self.repo.s.scalar(select(Project.org_id).where(Project.id == project_id)) if project_id else None
        )
        if org_id is None:
            return {}
        rows = await self.repo.s.scalars(select(OrgConnector).where(OrgConnector.org_id == org_id))
        return {r.connector_id: r for r in rows.all()}

    async def _connectors(
        self, wf: Workflow, project_id: str | None, environment: str | None = None
    ) -> list[Diagnostic]:
        """W062: a business app block whose app this organisation has not switched on, or whose service connection
        (for schedules, webhooks and deployments) nobody connected: its runs would fail. E063: publishing to
        `environment`, it names a service connection the project may not use there, or names none where there are
        several and no default (its runs would be refused); W063: the same while editing."""
        from agentcanvas.connectors import blocks, named

        used = [el for el in [*wf.resources, *wf.nodes] if el.type in blocks.TYPES and blocks.manifest_of(
            el.config.get("connector"))]  # fmt: skip
        if not used or not project_id:
            return []
        hint = "an admin switches it on and connects it in Settings > Connectors"
        if not self.settings.connectors_enabled:
            return [warning("W062", f"'{el.name}': business apps are switched off on this server", node_id=el.id,
                            hint="an operator sets AGENTCANVAS_CONNECTORS_ENABLED") for el in used]  # fmt: skip
        rows = await self._org_connectors(project_id)
        service: list[named.Found] = []
        if any(blocks.identity_of(el.config) != "starter" for el in used) and rows:
            service = await named.load(self.repo.s, next(iter(rows.values())).org_id)
        out: list[Diagnostic] = []
        for el in used:
            m = blocks.manifest_of(el.config.get("connector"))
            assert m is not None
            row = rows.get(m.id)
            if row is None or not row.enabled:
                out.append(warning("W062", f"'{el.name}': {m.title} is not switched on in this organisation, so its "
                                   "runs fail", node_id=el.id, hint=hint))  # fmt: skip
            elif (who := blocks.identity_of(el.config)) != "starter":
                got = named.choose(
                    [c for c in service if c.connector == m.id], m.title, blocks.connection_of(el.config),
                    project_id=project_id, environment=environment, any_environment=environment is None,
                )  # fmt: skip
                if isinstance(got, named.Problem) and got.kind != "missing":
                    at = {"node_id": el.id, "path": "config.connection"}
                    pick = "pick one of the connections the list offers"
                    out.append(error("E063", f"'{el.name}': {got.text}", hint=pick, **at) if environment is not None
                               else warning("W063", f"'{el.name}': {got.text}", hint=pick, **at))  # fmt: skip
                    continue
                if isinstance(got, named.Found) and got.status == "active":
                    continue
                said = "needs connecting again" if isinstance(got, named.Found) else "is not connected yet"
                out.append(warning(
                    "W062", f"'{el.name}' acts as the organisation's {m.title} service connection, which {said}"
                    if who == "service" else
                    f"'{el.name}' acts as the organisation's {m.title} service connection on a schedule, a "
                    f"trigger and once published, and it {said}: only a draft run you start works, as you",
                    node_id=el.id, hint=hint,
                ))  # fmt: skip
        return out

    def _provider_keys(self, wf: Workflow, project_id: str | None, environment: str | None = None) -> list[Diagnostic]:
        """W033: a hosted model whose provider's key is not set (no project secret, no server variable)."""
        from agentcanvas.services import projects

        if not project_id or projects.CURRENT is None or projects.CURRENT.resources_class is not None:
            return []  # outside a server, or the key-less demo server, where every model answers
        top = {r.id for r in wf.resources}
        return [
            warning(
                "W033", missing_key_text(str(block.get("name")), model, key, backup),
                node_id=block.get("id") if block.get("id") in top else None,
                path="config.fallbacks" if backup else "config.model",
                hint="Add the key in Settings > Secrets, or pick a model that is set up here",
            )
            for block, model, key, backup in missing_keys(
                wf.model_dump(mode="json"), projects.CURRENT.secrets_for(project_id, environment)
            )
        ]  # fmt: skip

    async def _tool_drift(self, wf: Workflow) -> list[Diagnostic]:
        """W045: app connectors whose server changed tools a live deployment pinned (its runs leave them out)."""
        q = (
            select(Deployment.environment, Deployment.tool_drift, WorkflowVersion.semver)
            .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
            .where(Deployment.workflow_id == wf.id, Deployment.active, Deployment.tool_drift.is_not(None))
        )
        blocks = {r.name: r for r in wf.resources if r.type == "mcp.server"}
        out: list[Diagnostic] = []
        for environment, drift, semver in (await self.repo.s.execute(q)).all():
            for name, d in sorted((drift or {}).items()):
                if name not in blocks or not isinstance(d, dict):
                    continue
                if d.get("unpinned"):
                    what = f"v{semver} ({environment}) was published before its tools were browsed, so its runs offer "
                    what += "whatever the server offers now"
                else:
                    parts = [f"new tool(s) {', '.join(d['added'])}"] if d.get("added") else []
                    parts += [f"changed tool(s) {', '.join(d['changed'])}"] if d.get("changed") else []
                    then = "stop its runs" if d.get("outcome") == "failed" else "are left out of its runs"
                    what = f"the server changed since v{semver} was published to {environment}: "
                    what += f"{'; '.join(parts)} {then}"
                out.append(warning(
                    "W045", f"'{name}': {what}", node_id=blocks[name].id,
                    hint="Browse tools to review the server's tools, then publish again",
                ))  # fmt: skip
        return out

    async def _view(self, row: WorkflowRow) -> WorkflowView:
        wf = Workflow.model_validate(row.draft_ir)
        PROJECT_OF[wf.id] = row.project_id  # lets the runner resolve workspace code for this workflow
        return WorkflowView(row, wf, await self._validate(wf, row.project_id))

    async def create(
        self,
        project_id: str,
        name: str,
        template: str | None,
        created_by: str | None,
        wf_id: str | None = None,
        doc: dict[str, Any] | None = None,
        keep_models: bool = False,
    ) -> WorkflowView:
        """An empty workflow, or one from a template; `doc`: a template's document already changed (an outcome
        wizard's, services/recipes.py), made like a template's. A template's chat models become the project's
        default model; with `keep_models` (a pack's, services/packs.py) only those that follow the project's do."""
        project = await self.projects.require(project_id)
        wf_id = wf_id or new_id("wf")
        if template or doc is not None:
            given = doc if doc is not None else list_templates(self.settings).get(str(template))
            if given is None:
                raise NotFound(f"template '{template}' not found")
            sample = template_gallery(given).get(SAMPLE_INPUT)
            made: dict[str, Any] = without_gallery(given)
            if isinstance(sample, dict) and sample:  # the Run panel starts from it, not from empty fields
                made["metadata"] = {**(made.get("metadata") or {}), SAMPLE_INPUT: sample}
            default = (project.settings or {}).get("default_model")
            if default:
                made = with_default_model(made, default, only_following=keep_models)
            wf = Workflow.model_validate({**made, "id": wf_id, "name": name or made["name"]})
        else:
            wf = Workflow(id=wf_id, name=name)
        ir = wf.model_dump(mode="json")
        row = WorkflowRow(
            id=wf_id,
            project_id=project_id,
            name=wf.name,
            draft_ir=ir,
            layout={},
            version=1,
            ir_hash=ir_hash(ir),
            created_by=created_by,
        )
        return await self._view(await self.repo.create(row))

    async def create_from_ir(
        self, project_id: str, raw_ir: dict[str, Any], layout: dict[str, Any], created_by: str | None
    ) -> WorkflowView:
        """A new workflow from an IR document built elsewhere (an Agent Spec import, S16)."""
        await self.projects.require(project_id)
        try:
            wf = Workflow.model_validate(raw_ir)
        except ValidationError as exc:
            raise InvalidInput("the imported workflow is not valid", errors=_pydantic_errors(exc)) from exc
        ir = wf.model_dump(mode="json")
        known = {n.id for n in wf.nodes} | {r.id for r in wf.resources} | {"START", "END"}
        row = WorkflowRow(
            id=wf.id,
            project_id=project_id,
            name=wf.name,
            draft_ir=ir,
            layout={k: v for k, v in layout.items() if k in known},
            version=1,
            ir_hash=ir_hash(ir),
            created_by=created_by,
        )
        return await self._view(await self.repo.create(row))

    async def get(self, wf_id: str) -> WorkflowView:
        return await self._view(await self.repo.require(wf_id))

    async def list(self, project_id: str, limit: int, cursor: str | None) -> list[WorkflowRow]:
        await self.projects.require(project_id)
        return await self.repo.list(project_id, limit, cursor)

    async def replace(
        self, wf_id: str, raw_ir: dict[str, Any], expected_version: int, layout: dict[str, Any] | None = None
    ) -> WorkflowView:
        await self.repo.require(wf_id)
        try:
            wf = Workflow.model_validate(raw_ir)
        except ValidationError as exc:
            raise InvalidInput("the IR document is not valid", errors=_pydantic_errors(exc)) from exc
        if wf.id != wf_id:
            raise InvalidInput(f"IR id '{wf.id}' does not match workflow '{wf_id}'")
        return await self._save(wf_id, wf, expected_version, layout)

    async def apply_commands(
        self, wf_id: str, commands: list[Command], expected_version: int
    ) -> tuple[WorkflowView, list[Command]]:
        current = Workflow.model_validate((await self.repo.require(wf_id)).draft_ir)
        try:
            new, inverse = apply_batch(current, commands)
        except CommandError as exc:
            raise InvalidInput(str(exc)) from exc
        return await self._save(wf_id, new, expected_version), inverse

    async def _save(
        self, wf_id: str, wf: Workflow, expected_version: int, layout: dict[str, Any] | None = None
    ) -> WorkflowView:
        ir = wf.model_dump(mode="json")
        await self.repo.save_ir(wf_id, ir, ir_hash(ir), wf.name, expected_version, layout)
        row = await self.repo.require(wf_id)
        await self.repo.s.refresh(row)
        return await self._view(row)

    async def set_layout(self, wf_id: str, positions: dict[str, dict[str, float]], replace: bool) -> dict[str, Any]:
        row = await self.repo.require(wf_id)
        wf = Workflow.model_validate(row.draft_ir)
        known = {n.id for n in wf.nodes} | {r.id for r in wf.resources} | {"START", "END"}
        layout = {} if replace else dict(row.layout or {})
        layout.update(positions)
        layout = {k: v for k, v in layout.items() if k in known}  # drop positions of deleted elements
        await self.repo.save_layout(wf_id, layout)
        return layout

    async def rename(self, wf_id: str, name: str) -> WorkflowView:
        """A new name for the workflow (its IR and its row), as one more version of the draft."""
        row = await self.repo.require(wf_id)
        wf = Workflow.model_validate(row.draft_ir).model_copy(update={"name": name})
        return await self._save(wf_id, wf, row.version)

    async def duplicate(self, wf_id: str, name: str | None, created_by: str | None) -> WorkflowView:
        """A copy of the draft in the same project, with its layout; versions, runs and deployments stay with the
        original. Code in the original's own workspace folder is shared, not copied (imports name that folder)."""
        row = await self.repo.require(wf_id)
        copy_id = new_id("wf")
        ir = {**row.draft_ir, "id": copy_id, "name": name or f"{row.name} (copy)"}
        return await self.create_from_ir(row.project_id, ir, dict(row.layout or {}), created_by)

    async def delete(self, wf_id: str) -> None:
        await self.repo.delete(wf_id)


def _pydantic_errors(exc: ValidationError) -> list[dict[str, Any]]:
    return [{"loc": ".".join(str(p) for p in e["loc"]), "msg": e["msg"]} for e in exc.errors()]
