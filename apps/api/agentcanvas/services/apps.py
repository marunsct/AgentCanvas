"""Apps (HELP-6): a published deployment as a form (or a chat) for the organisation's own people.

A builder switches a deployment's app on in the Publish drawer and gives it a title, a description, an icon and a
category for the gallery, a form or a chat, who finds it and how its result shows. Members then open it from Apps
(`/apps`) and run it without build rights: the run-only `user` role reaches the apps and nothing else
(`security/permissions.py`, `apps.use`).

Who finds an app (`audience`):

- `org`: every member of the organisation, in the gallery;
- `project`: the members who see the deployment's project (all of them, unless projects are private);
- `link`: not listed; any member of the organisation who has its address opens it.

An app's id is its deployment's. Another organisation's app, one switched off, one whose deployment was taken down,
and one the caller may not find answer the same 404 as a missing one. Its runs are the deployment's (Runs, limits,
policies, guards, online evaluators), started through `Runner.start` with origin `app`; each person is their own end
user of the deployment (`app:<deployment>:<user id>`, so its per-end-user limits hold), sees only their own runs, and
answers only the questions their own runs ask. Approvals wait for the people who decide them (Inbox).

What a person sees: the form's fields (the workflow's input contract, never its steps), the answer as the steps that
finish the run write it (none when a safety check covers the answer), and the output fields the builder chose, each
shown as text, Markdown, a table, a file or JSON.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.db.models import Deployment, DeploymentApp, Project, WorkflowRow, WorkflowVersion
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ir.contract import contract, output_names
from agentcanvas.ir.files import file_refs, is_file_schema
from agentcanvas.ir.models import Workflow
from agentcanvas.services.forms import check_answer, left_empty
from agentcanvas.services.share import AttachShape, attach_shape, text_inputs, visitor_hash

Mode = Literal["form", "chat"]
Audience = Literal["org", "project", "link"]
Kind = Literal["auto", "text", "markdown", "table", "file", "json"]
# the gallery's icons (the web app draws them); '' = the default
ICONS = (
    "", "sparkles", "file-text", "mail", "search", "chart", "users", "shield", "calendar", "message", "briefcase",
    "lightbulb", "list", "globe", "clipboard",
)  # fmt: skip
MAX_LAYOUT = 20
MAX_INPUT_BYTES = 256 * 1024  # a form's input, as JSON
MAX_SAMPLE_TEXT = 2000  # a sample value longer than this is not shown as the field's starting value


def end_user(dep_id: str, user_id: str) -> str:
    """The end user a member is when they run a deployment's app."""
    return f"app:{dep_id}:{user_id}"


def files_mark(user_id: str) -> str:
    """The mark on a member's uploads to an app: their runs of it may use those, never another person's. It can
    never be a share link visitor's (a visitor's secret has no ':') or an OAuth caller's (`oauth:`)."""
    return visitor_hash(f"app:{user_id}")


class LayoutItem(BaseModel):
    field: str = Field(max_length=63, description="an output field of the workflow")
    label: str = Field(default="", max_length=120, description="what the result calls it; '' = the field's name")
    kind: Kind = Field(default="auto", description="how it shows: auto picks by the value")


class AppSettingsIn(BaseModel):
    enabled: bool | None = None
    title: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    icon: str | None = Field(default=None, max_length=40)
    category: str | None = Field(default=None, max_length=60)
    mode: Mode | None = None
    audience: Audience | None = None
    output_layout: list[LayoutItem] | None = Field(default=None, max_length=MAX_LAYOUT)
    submit_label: str | None = Field(default=None, max_length=40)

    @field_validator("icon")
    @classmethod
    def _icon(cls, v: str | None) -> str | None:
        if v is not None and v not in ICONS:
            raise ValueError(f"'{v}' is not one of the gallery's icons: {', '.join(i for i in ICONS if i)}")
        return v

    @field_validator("title", "description", "category", "submit_label")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() if v is not None else None


class FormField(BaseModel):
    """One input field of an app's form: a field of the workflow's input contract (a file input is attached instead,
    see `attachments`)."""

    name: str
    type: dict[str, Any] = Field(description="the field's JSON Schema")
    io: str = Field(description="in: only read; inout: also written by the workflow")
    reducer: str = Field("replace", description="add_messages: a conversation's message list")
    description: str | None = None
    primary: bool = Field(description="shown at once; the others are behind 'More fields', sent only when filled in")


class FormShape(BaseModel):
    fields: list[FormField] = Field(default_factory=list)
    sample: dict[str, Any] = Field(default_factory=dict, description="the values the form starts with")
    attachments: AttachShape | None = Field(
        default=None, description="the file input files go to; none: it takes no files"
    )


_STATE_READ = re.compile(r"\bstate(?:\.([A-Za-z_]\w*)|\[\s*[\"']([^\"']+)[\"']\s*\])")


def read_from_input(wf: Workflow) -> set[str]:
    """The fields a block's text reads that no block writes: only the run's input fills them (the web's
    `readOnlyFromInput`, run/inputForm.ts, says the same)."""
    read: set[str] = set()
    written: set[str] = set()

    def walk(v: Any) -> None:
        if isinstance(v, str):
            read.update(m.group(1) or m.group(2) for m in _STATE_READ.finditer(v))
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)

    for n in wf.nodes:
        walk(n.config)
        for key, v in n.config.items():  # as the block types declare them (test_apps checks that none is missed)
            if key.endswith("output") and isinstance(v, str):  # output, flag_output, report_output, …
                written.add(v)
            elif key in ("writes", "outputs") and isinstance(v, list):
                written.update(x for x in v if isinstance(x, str))
        if n.type == "core.set" and isinstance(n.config.get("values"), dict):
            written.update(n.config["values"])
    return read - written


def form_shape(wf: Workflow) -> FormShape:
    """The form for a workflow's input: its input contract's fields (files apart), which come first, and the sample
    input the form starts with (a template's)."""
    names = contract(wf).input
    by_name = {c.name: c for c in wf.state.channels}
    channels = [by_name[n] for n in names if n in by_name and not is_file_schema(by_name[n].type)]
    raw = wf.metadata.get("sample_input") if isinstance(wf.metadata, dict) else None
    sample = {k: v for k, v in (raw if isinstance(raw, dict) else {}).items() if k in {c.name for c in channels}}
    sample = {k: v for k, v in sample.items() if len(json.dumps(v, default=str)) <= MAX_SAMPLE_TEXT}
    needed = read_from_input(wf)
    main = {c.name for c in channels if c.name in sample or c.io == "in" or c.name in needed}
    if not main:  # none stands out: the first four (a message list is a chat's, not a form's)
        main = {c.name for c in [c for c in channels if c.reducer != "add_messages"][:4]}
    return FormShape(
        fields=[
            FormField(
                name=c.name, type=c.type, io=c.io, reducer=c.reducer, description=c.description,
                primary=c.name in main,
            )
            for c in channels
        ],
        sample=sample,
        attachments=attach_shape(wf),
    )  # fmt: skip


def form_input(wf: Workflow, given: dict[str, Any]) -> dict[str, Any]:
    """A form's input as the run takes it: only fields of the workflow's input contract (a file input is filled from
    the attached files instead), at most `MAX_INPUT_BYTES` of JSON. An answer that is none of a
    field's choices, or no real date, is refused. A field left empty that a block reads is sent as empty."""
    if len(json.dumps(given, default=str)) > MAX_INPUT_BYTES:
        raise InvalidInput(i18n.said("app.inputTooLarge", n=MAX_INPUT_BYTES // 1024))
    allowed = {f.name for f in form_shape(wf).fields}
    unknown = sorted(set(given) - allowed)
    if unknown:
        raise InvalidInput(i18n.said("app.noInput", names=", ".join(repr(u) for u in unknown)))
    types = {c.name: c.type for c in wf.state.channels}
    for name, value in given.items():
        if value not in (None, "", []):  # left empty
            check_answer(name, types.get(name) or {}, value)
    needed = read_from_input(wf) & allowed  # what no block fills: a block that reads one left empty would fail the run
    return left_empty([c for c in wf.state.channels if c.name in needed], given)


def outputs(wf: Workflow) -> list[str]:
    """The output fields a result may show: the workflow's outputs, in their order."""
    return output_names(wf)


def check_layout(wf: Workflow, layout: list[LayoutItem]) -> None:
    known = set(outputs(wf))
    if bad := [i.field for i in layout if i.field not in known]:
        raise InvalidInput(
            i18n.said("app.notOutput", names=", ".join(bad), known=", ".join(known) or i18n.said("app.none"))
        )
    if len({i.field for i in layout}) != len(layout):
        raise InvalidInput(i18n.said("app.outputTwice"))


def _kind(value: Any) -> str:
    if file_refs(value):
        return "file"
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        return "table"
    if isinstance(value, dict | list):
        return "json"
    if isinstance(value, str) and re.search(r"(^|\n)(#{1,6} |[-*] |\d+\. |\|)|\*\*|`", value):
        return "markdown"
    return "text"


class ResultItem(BaseModel):
    field: str
    label: str
    kind: Literal["text", "markdown", "table", "file", "json"]
    value: Any = None


def result_of(wf: Workflow, layout: list[dict[str, Any]] | None, output: dict[str, Any] | None) -> list[ResultItem]:
    """What a run's result shows: the builder's chosen output fields (still outputs of the version that ran) in their
    order, else every output field that has a value; each with how it shows."""
    out = output or {}
    known = outputs(wf)
    items: list[ResultItem] = []
    chosen = [LayoutItem.model_validate(i) for i in layout or [] if isinstance(i, dict)]
    chosen = [i for i in chosen if i.field in known] or [LayoutItem(field=f) for f in known]
    for i in chosen:
        if i.field not in out:
            continue
        value = out[i.field]
        kind = _kind(value) if i.kind == "auto" else i.kind
        items.append(ResultItem(field=i.field, label=i.label or i.field, kind=kind, value=value))  # type: ignore[arg-type]
    return items


def file_ids(items: list[ResultItem]) -> set[str]:
    """The stored files a result names: its reader may download those."""
    return {str(r.get("id")) for i in items for r in file_refs(i.value) if r.get("id")}


@dataclass
class Found:
    """An app a caller may open."""

    app: DeploymentApp
    dep: Deployment
    project_id: str
    wf: Workflow


async def pinned(session: AsyncSession, dep: Deployment) -> Workflow:
    version = await session.get(WorkflowVersion, dep.version_id)
    if version is None:
        raise NotFound(i18n.said("app.noVersion", id=dep.id))
    return Workflow.model_validate(version.ir)


def _visible(app: DeploymentApp, project_id: str, access: Any, token_projects: frozenset[str] | None) -> bool:
    if token_projects is not None and project_id not in token_projects:  # a token confined to projects (SEC-5)
        return False
    return app.audience != "project" or access.role_in(project_id) is not None


class AppService:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def settings(self, dep_id: str) -> DeploymentApp | None:
        return await self.s.get(DeploymentApp, dep_id)

    async def update(self, dep: Deployment, wf: Workflow, body: AppSettingsIn, user_id: str) -> DeploymentApp:
        """Save a deployment's app settings (made, switched off, on first save). Commits."""
        app = await self.settings(dep.id)
        if app is None:
            app = DeploymentApp(deployment_id=dep.id, enabled=False, output_layout=[])
            self.s.add(app)
        mode = body.mode or app.mode or "form"
        if mode == "chat" and not text_inputs(wf):
            raise InvalidInput(i18n.said("app.noChat"))
        if body.output_layout is not None:
            check_layout(wf, body.output_layout)
            app.output_layout = [i.model_dump() for i in body.output_layout]
        if body.enabled and not dep.active:
            raise InvalidInput(i18n.said("app.takenDown"))
        for name in ("enabled", "title", "description", "icon", "category", "mode", "audience", "submit_label"):
            value = getattr(body, name)
            if value is not None:
                setattr(app, name, value)
        app.updated_by = user_id
        await self.s.commit()
        await self.s.refresh(app)
        return app

    async def gallery(
        self, org_id: str, access: Any, token_projects: frozenset[str] | None
    ) -> list[tuple[DeploymentApp, Deployment, str, str]]:
        """The apps the caller finds in the gallery: switched on, of a live deployment of their organisation, for the
        whole organisation or a project they see. (app, deployment, project id, workflow name), by title."""
        q = (
            select(DeploymentApp, Deployment, WorkflowRow.project_id, WorkflowRow.name)
            .join(Deployment, Deployment.id == DeploymentApp.deployment_id)
            .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(
                Project.org_id == org_id, DeploymentApp.enabled.is_(True), Deployment.active.is_(True),
                DeploymentApp.audience.in_(("org", "project")),
            )
        )  # fmt: skip
        rows = [
            (app, dep, project, name)
            for app, dep, project, name in (await self.s.execute(q)).all()
            if _visible(app, project, access, token_projects)
        ]
        return sorted(rows, key=lambda r: ((r[0].title or r[3]).lower(), r[1].environment))

    async def open(self, app_id: str, org_id: str, access: Any, token_projects: frozenset[str] | None) -> Found:
        """The app `app_id` for a caller of `org_id` with project `access`, or the same 404 as a missing one."""
        q = (
            select(DeploymentApp, Deployment, WorkflowRow.project_id, Project.org_id)
            .join(Deployment, Deployment.id == DeploymentApp.deployment_id)
            .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(DeploymentApp.deployment_id == app_id)
        )
        row = (await self.s.execute(q)).first()
        if row is None:
            raise NotFound(i18n.said("app.notFound", id=app_id))
        app, dep, project_id, owner = row
        shown = owner == org_id and app.enabled and dep.active
        if not shown or not _visible(app, project_id, access, token_projects):
            raise NotFound(i18n.said("app.notFound", id=app_id))
        return Found(app=app, dep=dep, project_id=project_id, wf=await pinned(self.s, dep))
