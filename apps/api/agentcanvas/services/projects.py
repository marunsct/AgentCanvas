"""Per-project runtime context: the project's workspace and its resolver (models, tools, scripts, secrets).

Workflows are mapped to their project when a workflow is loaded (`PROJECT_OF`), so the runner — which only sees
the IR — can resolve `scripts.`/`tools.`/`nodes.` imports from the right workspace.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentcanvas.errors import Unavailable
from agentcanvas.project_secrets import ProjectSecrets
from agentcanvas.registry import Registry, default_registry
from agentcanvas.services import version_code
from agentcanvas.settings import Settings
from agentcanvas.workspace import Workspace, loader, versions
from agentcanvas.workspace.catalog import Catalog, scan

PROJECT_OF: dict[str, str] = {}  # workflow id -> project id (filled by WorkflowService)
CURRENT: ProjectRegistry | None = None  # the running app's registry (set at startup; one app per process)
DEFAULT_PROJECT = "prj_default"
KEPT_VERSIONS = 64  # versions whose resolvers this process keeps; those no run holds go first, oldest first
PACKAGES_TTL_S = 10.0  # how long the organisation's approved Python packages are kept before they are read again
_SAFE = re.compile(r"^[A-Za-z0-9_-]+$")


def _project_in(key: str) -> str:
    """The project of a resolver's key, `project[@environment][#commit]`."""
    return key.partition("#")[0].partition("@")[0]


def _replace(target: dict[str, str], values: dict[str, str]) -> None:
    """`target` holds `values`, changed in place (resolvers hold the dict)."""
    if target != values:
        target.clear()
        target.update(values)


class ProjectRegistry:
    def __init__(self, settings: Settings, adapter: Any, resources_class: Any = None):
        self.settings = settings
        self.adapter = adapter
        self.resources_class = resources_class  # e.g. DemoResources on the key-less dev server
        self._resources: dict[str, Any] = {}
        self._catalogs: dict[str, tuple[str, Catalog, Registry]] = {}
        self.secrets: dict[str, dict[str, str]] = {}  # project id -> {name: value}, filled by the secrets service
        # DEV-2, filled by the secrets service: project id -> environment -> its own secret values, and project id ->
        # environment ("" every one) -> variable values
        self.environment_secrets: dict[str, dict[str, dict[str, str]]] = {}
        self.variables: dict[str, dict[str, dict[str, str]]] = {}
        # project id -> environment ("" every one) -> secrets set there that cannot be read (SecretCache.unread)
        self.unread_secrets: dict[str, dict[str, set[str]]] = {}
        # (project id, environment or "") -> the merged (secrets, variables) a run there reads, updated in place
        self._views: dict[tuple[str, str], tuple[dict[str, str], dict[str, str]]] = {}
        self.knowledge: Any = None  # services.knowledge.Searcher (S24), set at startup
        # project id -> its answer cache; set at startup to the database's, so replicas share it (G-8)
        self.answer_cache: Callable[[str], Any] | None = None
        self.files: Any = None  # services.files.FileStore (G-5), set at startup
        self.actions: Any = None  # services.actions.ActionService (HELP-1a), set at startup
        self.refused: set[str] = set()  # projects whose organisation's key is refused (SecretCache.refused)
        self.guards: Any = None  # services.org_guards.OrgGuards (AIQ-02), set at startup
        self.db: Any = None  # the server's Database, set at startup (workspace changes lock through it)
        self._packages: dict[str, tuple[float, list[str]]] = {}  # project id -> (read at, approved Python packages)
        # the workspace files of saved versions, which their runs load (services/version_code.py)
        self.versions = versions.cache_of(settings)
        self.versions.on_evict.append(self._version_gone)
        self._versions_used: OrderedDict[tuple[str, str], versions.Code] = OrderedDict()  # newest last
        self._closing: set[asyncio.Task[Any]] = set()

    def workspace(self, project_id: str) -> Workspace:
        if not _SAFE.match(project_id):
            raise ValueError(f"invalid project id '{project_id}'")
        return Workspace(Path(self.settings.workspaces_dir) / project_id).ensure()

    # ------------------------------------------------------------------ environments' values (DEV-2) ----
    def secrets_for(self, project_id: str, environment: str | None = None) -> dict[str, str]:
        """The secrets a run in `environment` reads: every environment's values with the environment's own on top.
        None: every environment's values only (the draft). The dict is updated in place when a value changes."""
        if not environment:
            return self.secrets.setdefault(project_id, ProjectSecrets())
        return self._view(project_id, environment)[0]

    def variables_for(self, project_id: str, environment: str | None = None) -> dict[str, str]:
        """The variables a run in `environment` reads (as `secrets_for`)."""
        return self._view(project_id, environment or "")[1]

    def secret_values(self, project_id: str) -> dict[str, str]:
        """Every secret value of the project, every environment's and each environment's own (keys `NAME` and
        `NAME@env`): what anything that shows a conversation of the project masks, whatever environment it ran in."""
        out = dict(self.secrets.get(project_id, {}))
        for env, values in self.environment_secrets.get(project_id, {}).items():
            out.update({f"{name}@{env}": v for name, v in values.items()})
        return out

    def _view(self, project_id: str, environment: str) -> tuple[dict[str, str], dict[str, str]]:
        key = (project_id, environment)
        view = self._views.get(key)
        if view is None:
            secrets = self.secrets.setdefault(project_id, ProjectSecrets()) if not environment else ProjectSecrets()
            view = self._views[key] = (secrets, {})
            self._fill(project_id, environment, view)
        return view

    def _fill(self, project_id: str, environment: str, view: tuple[dict[str, str], dict[str, str]]) -> None:
        secrets, variables = view
        own = self.variables.get(project_id, {})
        _replace(variables, {**own.get("", {}), **(own.get(environment, {}) if environment else {})})
        if environment:  # every environment's secrets are `self.secrets[project_id]` itself, kept up to date in place
            mine = self.environment_secrets.get(project_id, {}).get(environment, {})
            unread = self.unread_secrets.get(project_id, {})
            lost = unread.get(environment, set())  # its own value cannot be read: another environment's is no stand-in
            values = {k: v for k, v in {**self.secrets.get(project_id, {}), **mine}.items() if k not in lost}
            _replace(secrets, values)
            if isinstance(secrets, ProjectSecrets):
                secrets.unread = frozenset(lost | (unread.get("", set()) - set(mine)))

    def values_changed(self, project_id: str) -> None:
        """The secrets service reloaded the project's values: bring its environments' views up to date in place."""
        for (pid, env), view in self._views.items():
            if pid == project_id:
                self._fill(pid, env, view)

    # ----------------------------------------------------------------------------------- resolvers ----
    def resources(self, project_id: str, environment: str | None = None, code: versions.Code | None = None) -> Any:
        """The project's resolver; with `environment`, the one its deployment and trigger runs there use: that
        environment's secrets, variables and connections (DEV-2). With `code`, it loads a version's workspace files
        instead of the live ones; everything else (secrets, connections, approved packages) is the project's now."""
        key = f"{project_id}@{environment}" if environment else project_id
        if code is not None:
            key = f"{key}#{code.commit}"
            self._used(code)
        if key not in self._resources:
            ws = self.workspace(project_id) if code is None else Workspace(code.root)
            secrets = self.secrets_for(project_id, environment)
            from agentcanvas.sandbox import script_runner

            runner = script_runner(self.settings, ws.root, secrets)
            if runner is not None and hasattr(runner, "allowed_packages"):
                runner.allowed_packages = lambda: self.python_packages(project_id)
            res = self.adapter.new_resources(
                workspace=ws.root,
                secrets=secrets,
                script_runner=runner,
                registry=lambda: self.registry(project_id, code),
                resources_class=self.resources_class,
            )
            res.variables = self.variables_for(project_id, environment)
            res.environment = environment
            res.secrets_refused = lambda: project_id in self.refused
            res.mask_values = lambda: self.secret_values(project_id)
            if self.settings.sandbox_mcp and runner is not None:  # local app connectors start in its sandbox
                res.mcp_sandbox = runner
            if self.knowledge is not None:  # passages pass the organisation's retrieval guards (AIQ-02b)
                from agentcanvas.services.org_guards import guarded_search

                res.knowledge = guarded_search(self.knowledge.for_project(project_id))
            if self.answer_cache is not None:
                res.answers = self.answer_cache(project_id)
            if self.files is not None:
                res.files = self.files.for_project(project_id)
            if self.actions is not None:
                res.actions = self.actions.for_project(project_id, environment)
            if self.guards is not None:  # External safety check blocks' connections, the tool-result guards
                res.guards = self.guards.for_project(project_id)
            self._resources[key] = res
        return self._resources[key]

    async def python_packages(self, project_id: str) -> list[str]:
        """The Python packages the project's organisation approves for the sandbox (Settings > Policies), read again
        after PACKAGES_TTL_S: a change reaches every server within seconds. None kept: none approved."""
        now = time.monotonic()
        hit = self._packages.get(project_id)
        if hit is not None and now - hit[0] < PACKAGES_TTL_S:
            return hit[1]
        if self.db is None:
            return []
        from sqlalchemy import select

        from agentcanvas.db.models import Organization, Project
        from agentcanvas.validation import allow_lists

        async with self.db.sessionmaker() as s:
            own = await s.scalar(
                select(Organization.settings).join(Project, Project.org_id == Organization.id)
                .where(Project.id == project_id)
            )  # fmt: skip
        packages = allow_lists.of(own).python_packages
        self._packages[project_id] = (now, packages)
        return packages

    async def aclose(self) -> None:
        """Release per-project sandboxes (a LangSmith Sandbox stays up until its idle timeout otherwise), and the
        app connectors' sandboxes."""
        if self.settings.sandbox_mcp:
            from agentcanvas.sandbox.mcp import SESSIONS

            await SESSIONS.aclose()
        for res in self._resources.values():
            runner = getattr(res, "script_runner", None)
            if runner is not None and hasattr(runner, "aclose"):
                await runner.aclose()

    # ------------------------------------------------------------------------------ versions' files ----
    def _used(self, code: versions.Code) -> None:
        """Keep the resolvers of the versions used last: past KEPT_VERSIONS, of those no run holds."""
        key = (code.project_id, code.commit)
        self._versions_used[key] = code
        self._versions_used.move_to_end(key)
        if len(self._versions_used) > KEPT_VERSIONS:
            for old in [k for k, c in self._versions_used.items() if k != key and not self.versions.holds(c)]:
                if len(self._versions_used) <= KEPT_VERSIONS:
                    break
                self._version_gone(old[0], old[1], self._versions_used[old].root)

    def _version_gone(self, project_id: str, commit: str, root: Path) -> None:
        """Drop what this process keeps of a version's files: resolvers (their sandboxes closed), its catalogue and
        its modules. Called from any thread, for a version no run of this process holds."""
        loader.forget(root)
        self._versions_used.pop((project_id, commit), None)
        self._catalogs.pop(f"{project_id}#{commit}", None)
        mine = [k for k in list(self._resources) if k.endswith(f"#{commit}") and _project_in(k) == project_id]
        for key in mine:
            runner = getattr(self._resources.pop(key, None), "script_runner", None)
            if runner is None or not hasattr(runner, "aclose"):
                continue
            with contextlib.suppress(RuntimeError):  # no loop in a worker thread: its sandbox stops when idle
                task = asyncio.get_running_loop().create_task(runner.aclose())
                self._closing.add(task)
                task.add_done_callback(self._closing.discard)

    async def forget(self, project_id: str) -> None:
        """A deleted project: close its sandbox and drop what is cached for it, its versions' files included."""
        for key in [k for k in self._resources if _project_in(k) == project_id]:
            res = self._resources.pop(key, None)
            runner = getattr(res, "script_runner", None)
            if runner is not None and hasattr(runner, "aclose"):
                await runner.aclose()
        await asyncio.to_thread(self.versions.forget, project_id)
        self._catalogs.pop(project_id, None)
        self.secrets.pop(project_id, None)
        self.environment_secrets.pop(project_id, None)
        self.unread_secrets.pop(project_id, None)
        self.variables.pop(project_id, None)
        for key in [k for k in self._views if k[0] == project_id]:
            del self._views[key]
        for wf_id in [w for w, p in PROJECT_OF.items() if p == project_id]:
            PROJECT_OF.pop(wf_id, None)

    def has_handlers(self, project_id: str) -> bool:
        """True when the project's workspace has event handler code (without creating the workspace)."""
        events = Path(self.settings.workspaces_dir) / project_id / "events"
        return events.is_dir() and any(p.name != "__init__.py" for p in events.glob("*.py"))

    def catalog(self, project_id: str, code: versions.Code | None = None) -> Catalog:
        return self._scan(project_id, code)[1]

    def registry(self, project_id: str, code: versions.Code | None = None) -> Registry:
        """Built-in node types plus the project's workspace custom nodes (M5-T7), or those of a version's files."""
        return self._scan(project_id, code)[2]

    def run_registry(self, project_id: str) -> Registry:
        """The registry of the run that starts or goes on now: its version's, or the project's."""
        return self.registry(project_id, version_code.current(project_id))

    def run_revision(self, project_id: str) -> str:
        """The revision of the workspace code the run that starts now loads."""
        code = version_code.current(project_id)
        return (Workspace(code.root) if code is not None else self.workspace(project_id)).revision()

    def _scan(self, project_id: str, code: versions.Code | None = None) -> tuple[str, Catalog, Registry]:
        ws = self.workspace(project_id) if code is None else Workspace(code.root)
        key = project_id if code is None else f"{project_id}#{code.commit}"
        rev = ws.revision()
        cached = self._catalogs.get(key)
        if cached is None or cached[0] != rev:
            # importing user code (to read a Pydantic config model) only when scripts run in-process anyway
            cat = scan(ws.root, import_code=self.settings.script_execution == "inprocess")
            builtin = {m.type for m in default_registry().all()}
            custom = [m for m in cat.nodes if m.type not in builtin]
            cat.problems += [
                {"path": "nodes/", "message": f"'{m.type}' is a built-in type"} for m in cat.nodes if m.type in builtin
            ]
            cached = (rev, cat, default_registry().with_manifests(custom))
            self._catalogs[key] = cached
        return cached

    def project_of(self, workflow_id: str) -> str:
        """The project a workflow belongs to, as `PROJECT_OF` has it. A workflow missing from the map used to get the
        default project's secrets, files and workspace; with several organisations (Matura mode) that is another
        organisation's, so there it fails closed (F6 of the isolation audit) and the caller loads the workflow
        through the service first. Outside Matura mode the single default project is the fallback, as before."""
        project = PROJECT_OF.get(workflow_id)
        if project is not None:
            return project
        if self.settings.auth_mode == "matura":
            raise Unavailable(f"workflow '{workflow_id}' has no project in this process: retry the request")
        return DEFAULT_PROJECT

    def for_workflow(self, wf: Any, environment: str | None = None) -> Any:
        """The resolver of a workflow's run, or of reading its conversations: with the workspace files of the version
        that runs (`version_code.CURRENT`), or the live ones."""
        project_id = self.project_of(wf.id) if wf is not None else DEFAULT_PROJECT
        return self.resources(project_id, environment, version_code.current(project_id))
