"""The organisation's named service connections to a business app (several per app: support@ and sales@ in Gmail, a
Salesforce sandbox and production), and which one a step, an agent's app block or an app trigger uses.

Each is an `oauth_connection` row of the service identity with a `name`. It is every project's (`all_projects`) or
that of the projects listed in `oauth_connection_project`, and every environment's or one environment's own. A block
names one (`connection`), or names none and gets the default:

1. of the connections of its name, only those this project may use count;
2. of those, the environment's own wins, else every environment's (the rule action connections follow, DEV-2);
3. with no name: the one marked `is_default`, else the only one there is; with several and no default, none.

A connection the project may not use is never used: publishing refuses the workflow, a run of a deployment or trigger
is refused at its start (`ConnectionGate`), and the call itself looks again (`resolve`), so a change made in between
holds too. People's own connections (`identity: starter`) have no name and no scope: they are whoever starts the run.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import (
    Deployment,
    OAuthConnection,
    OAuthConnectionProject,
    Project,
    Trigger,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.errors import Conflict, DomainError, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services import oauth

if TYPE_CHECKING:
    from agentcanvas.runtime.runner import StartCheck

DEFAULT = "Default"  # the name of an organisation's first (or, before names, only) connection to an app
# how a connection is named: an address (support@acme.com) is fine, a template or a control character is not
NAME = re.compile(r"^[^\s{}<>\x00-\x1f\x7f](?:[^{}<>\x00-\x1f\x7f]{0,98}[^\s{}<>\x00-\x1f\x7f])?$")
WHERE = "Settings > Connectors"
PREFIX = "connector:"  # as `auth.PREFIX`, which imports this module


class ConnectionNotAllowed(DomainError):
    """A published workflow names a service connection its project may not use (or that is not there)."""

    status, title, type_ = 409, "Connection not available", "https://agentcanvas.dev/errors/connection-not-allowed"


@dataclass(frozen=True)
class Found:
    """One service connection, as choosing needs it."""

    id: str
    connector: str
    name: str
    environment: str | None
    is_default: bool
    status: str
    projects: frozenset[str] | None  # None: every project's

    def allows(self, project_id: str | None) -> bool:
        return self.projects is None or (project_id is not None and project_id in self.projects)


@dataclass(frozen=True)
class Problem:
    """Why no connection fits. `missing`: the organisation has none at all (an app not connected yet)."""

    kind: Literal["missing", "unknown", "project", "environment", "choose"]
    text: str


def check_name(name: str) -> str:
    name = name.strip()
    if not NAME.match(name):
        raise InvalidInput("a connection's name is 1 to 100 characters on one line, without { } < >")
    return name


async def load(s: AsyncSession, org_id: str, connector_ids: Iterable[str] | None = None) -> list[Found]:
    """The organisation's service connections (to these apps, or to every app)."""
    q = select(OAuthConnection).where(OAuthConnection.org_id == org_id, OAuthConnection.owner == oauth.SERVICE)
    if connector_ids is not None:
        q = q.where(OAuthConnection.resource.in_([PREFIX + c for c in connector_ids]))
    else:
        q = q.where(OAuthConnection.resource.startswith(PREFIX))
    q = q.order_by(
        OAuthConnection.is_default.desc(), OAuthConnection.name, OAuthConnection.environment.is_not(None),
        OAuthConnection.environment,
    )  # fmt: skip
    rows = (await s.scalars(q)).all()
    scoped = [r.id for r in rows if not r.all_projects]
    projects: dict[str, set[str]] = {}
    if scoped:
        link = OAuthConnectionProject
        pairs = await s.execute(select(link.connection_id, link.project_id).where(link.connection_id.in_(scoped)))
        for cid, pid in pairs.all():
            projects.setdefault(cid, set()).add(pid)
    return [found(r, projects.get(r.id, set())) for r in rows]


def found(row: OAuthConnection, projects: Iterable[str]) -> Found:
    return Found(
        id=row.id, connector=row.resource.removeprefix(PREFIX), name=row.name, environment=row.environment,
        is_default=row.is_default, status=row.status, projects=None if row.all_projects else frozenset(projects),
    )  # fmt: skip


def choose(
    every: list[Found], title: str, name: str | None, *, project_id: str | None, environment: str | None,
    any_environment: bool = False,
) -> Found | Problem:  # fmt: skip
    """The connection `name` (none: the default) is for this project and environment, among one app's (`every`).
    `any_environment`: a draft being edited, which may be published to any environment: another environment's own
    counts when there is no closer one."""
    if not every:
        return Problem("missing", f"{title} has no service connection: an admin connects it in {WHERE}")
    wanted = [c for c in every if c.name == name] if name else every
    if not wanted:
        names = ", ".join(dict.fromkeys(f"'{c.name}'" for c in every if c.allows(project_id)))
        return Problem("unknown", f"there is no {title} connection named '{name}'"
                       + (f" (this project has {names})" if names else "")
                       + f": pick another, or an admin adds it in {WHERE}")  # fmt: skip
    which = f"the {title} connection '{name}'" if name else f"any of the organisation's {title} connections"
    allowed = [c for c in wanted if c.allows(project_id)]
    if not allowed:
        return Problem("project", f"this project may not use {which}: an admin allows it in {WHERE}")
    here = [c for c in allowed if c.environment is None or c.environment == environment]
    if not here and any_environment:
        here = allowed
    if not here:
        there = ", ".join(sorted({c.environment or "" for c in allowed}))
        return Problem("environment", f"{which.replace('any of ', '')} {'is' if name else 'are'} only for {there}, "
                       f"not {environment or 'for drafts'}: an admin adds one for it in {WHERE}")  # fmt: skip
    if not name:
        names = [c.name for c in here if c.is_default] or list(dict.fromkeys(c.name for c in here))
        if len(set(names)) > 1:
            listed = ", ".join(f"'{n}'" for n in names)
            return Problem("choose", f"this project can use several {title} connections ({listed}) and none is the "
                           "default: choose one")  # fmt: skip
        here = [c for c in here if c.name == names[0]]
    return next((c for c in here if c.environment == environment), None) or here[0]


async def resolve(
    s: AsyncSession, org_id: str, connector_id: str, title: str, name: str | None, *, project_id: str | None,
    environment: str | None,
) -> Found:  # fmt: skip
    """The connection a call uses, looked up as it is now; raises `ConnectionRequired` saying why there is none."""
    every = await load(s, org_id, [connector_id])
    got = choose(every, title, name, project_id=project_id, environment=environment)
    if isinstance(got, Problem):
        raise oauth.ConnectionRequired(got.text[:1].upper() + got.text[1:])
    return got


# ------------------------------------------------------------------------------------------- what uses one ----
@dataclass(frozen=True)
class Use:
    """A block (or trigger) that acts as the organisation's service connection to an app: always, or (`identity: auto`)
    in every run no person starts and once published."""

    connector: str
    name: str | None  # the connection it names; None: the default
    block: str
    block_id: str | None = None


def uses(doc: Any) -> Iterator[Use]:
    """The business app blocks of a workflow document, its subgraphs included, that use a service connection."""
    from agentcanvas.connectors import blocks

    if isinstance(doc, dict):
        cfg = doc.get("config")
        if doc.get("type") in blocks.TYPES and isinstance(cfg, dict) and not doc.get("disabled"):
            if blocks.identity_of(cfg) != "starter" and isinstance(cfg.get("connector"), str):
                yield Use(cfg["connector"], blocks.connection_of(cfg), str(doc.get("name") or ""), doc.get("id"))
        for value in doc.values():
            yield from uses(value)
    elif isinstance(doc, list):
        for value in doc:
            yield from uses(value)


def title_of(connector_id: str) -> str:
    from agentcanvas.connectors import blocks

    m = blocks.manifest_of(connector_id)
    return m.title if m is not None else connector_id


class ConnectionGate:
    """A runner start check (runtime/runner.py `start_checks`): a run of a deployment or a trigger whose blocks name a
    service connection its project may not use (or that is not there) is refused before it does anything. An app with
    no service connection at all is not refused here: its steps say so when they run, as before."""

    def __init__(self, db: Any):
        self.db = db

    async def __call__(self, start: StartCheck) -> list[dict[str, Any]]:
        if start.handed_over and not start.readmitted:  # admitted when it started
            return []
        if not (start.deployment_id or start.trigger_id) or not start.org_id:
            return []
        wanted = list(uses(start.workflow.model_dump(mode="json")))
        if not wanted:
            return []
        async with self.db.sessionmaker() as s:
            every = await load(s, start.org_id, {u.connector for u in wanted})
        for u in wanted:
            got = choose([c for c in every if c.connector == u.connector], title_of(u.connector), u.name,
                         project_id=start.project_id, environment=start.environment)  # fmt: skip
            if isinstance(got, Problem) and got.kind != "missing":
                raise ConnectionNotAllowed(f"'{u.block}': {got.text}")
        return []


# ---------------------------------------------------------------------------------------------- managing them ----
@dataclass(frozen=True)
class About:
    """The service connection a sign-in or a key is for: one there is (`connection_id`), or a new one."""

    connection_id: str | None = None
    name: str | None = None  # None (and no id): the organisation's default one, made when there is none
    environment: str | None = None
    project_ids: tuple[str, ...] | None = None  # None: every project

    def dump(self) -> dict[str, Any]:
        """As the sign-in in progress keeps it (`oauth_flow.meta`)."""
        return {"connection_id": self.connection_id, "name": self.name, "environment": self.environment,
                "project_ids": list(self.project_ids) if self.project_ids is not None else None}  # fmt: skip

    @classmethod
    def read(cls, data: Any) -> About:
        data = data if isinstance(data, dict) else {}
        ids = data.get("project_ids")
        return cls(data.get("connection_id"), data.get("name"), data.get("environment"),
                   tuple(ids) if ids is not None else None)  # fmt: skip


async def check_projects(s: AsyncSession, org_id: str, project_ids: Iterable[str]) -> list[str]:
    """These projects, all of them the organisation's (else 422, without saying whether one is another's)."""
    ids = list(dict.fromkeys(project_ids))
    if not ids:
        raise InvalidInput("name at least one project, or allow every project")
    mine = set((await s.scalars(select(Project.id).where(Project.org_id == org_id, Project.id.in_(ids)))).all())
    unknown = [i for i in ids if i not in mine]
    if unknown:
        raise InvalidInput(f"no project '{unknown[0][:100]}' in this organisation")
    return ids


def _rows(org_id: str, resource: str) -> Any:
    return select(OAuthConnection).where(
        OAuthConnection.org_id == org_id, OAuthConnection.owner == oauth.SERVICE, OAuthConnection.resource == resource
    )


async def service_row(s: AsyncSession, org_id: str, resource: str, connection_id: str) -> OAuthConnection:
    row = await s.scalar(_rows(org_id, resource).where(OAuthConnection.id == connection_id))
    if row is None:
        raise NotFound(f"connection '{connection_id[:100]}' not found")
    return row


async def _taken(s: AsyncSession, org_id: str, resource: str, name: str, environment: str | None) -> Any:
    same = OAuthConnection.environment.is_(None) if environment is None else OAuthConnection.environment == environment
    return await s.scalar(_rows(org_id, resource).where(OAuthConnection.name == name, same))


def _already(name: str, environment: str | None) -> Conflict:
    where = f" for {environment}" if environment else ""
    return Conflict(f"there is a connection named '{name}'{where} already: reconnect that one, or choose another name")


async def check_about(s: AsyncSession, org_id: str, resource: str, about: About) -> About:
    """`about` before anyone is sent to sign in: its connection exists, or its name is free and its projects are the
    organisation's."""
    if about.connection_id:
        await service_row(s, org_id, resource, about.connection_id)
        return About(connection_id=about.connection_id)
    if about.name is None:
        if about.environment or about.project_ids is not None:
            raise InvalidInput("give the connection a name")
        return about
    name = check_name(about.name)
    if await _taken(s, org_id, resource, name, about.environment) is not None:
        raise _already(name, about.environment)
    ids = about.project_ids
    return About(
        None, name, about.environment, tuple(await check_projects(s, org_id, ids)) if ids is not None else None
    )


async def still_there(s: AsyncSession, org_id: str, project_ids: Iterable[str]) -> list[str]:
    q = select(Project.id).where(Project.org_id == org_id, Project.id.in_(list(project_ids)))
    return list((await s.scalars(q)).all())


async def place(
    s: AsyncSession, *, org_id: str, resource: str, created_by: str, about: About
) -> OAuthConnection:  # fmt: skip
    """The row a finished sign-in (or a key) is kept in: the connection reconnected, or a new one, not in the session's
    database yet: the caller fills its credentials in, then calls `scope`."""
    make = OAuthConnection
    if about.connection_id:
        return await service_row(s, org_id, resource, about.connection_id)
    rows = (await s.scalars(_rows(org_id, resource))).all()
    if about.name is None:  # as before connections had names: the organisation's default one
        row = next((r for r in sorted(rows, key=lambda r: r.environment or "") if r.is_default), None)
        if row is None:
            row = next((r for r in rows if r.name == DEFAULT and r.environment is None), None)
        if row is None:
            row = make(id=new_id("oac"), org_id=org_id, owner=oauth.SERVICE, resource=resource, created_by=created_by,
                       name=DEFAULT, is_default=True)  # fmt: skip
            s.add(row)
        return row
    if any(r.name == about.name and r.environment == about.environment for r in rows):
        raise _already(about.name, about.environment)  # made while the person was signing in
    same = [r for r in rows if r.name == about.name]
    row = make(id=new_id("oac"), org_id=org_id, owner=oauth.SERVICE, resource=resource, created_by=created_by,
               name=about.name, environment=about.environment, all_projects=about.project_ids is None,
               is_default=same[0].is_default if same else not rows)  # fmt: skip
    s.add(row)
    return row


async def scope(s: AsyncSession, row: OAuthConnection, project_ids: Iterable[str] | None) -> None:
    """Which projects may use the connection from now on (None: every one). Not committed."""
    row.all_projects = project_ids is None
    await s.flush()
    link = OAuthConnectionProject
    kept = {p.project_id: p for p in (await s.scalars(select(link).where(link.connection_id == row.id))).all()}
    wanted = set(project_ids or ())
    for pid, old in kept.items():
        if pid not in wanted:
            await s.delete(old)
    for pid in sorted(wanted - set(kept)):
        s.add(link(connection_id=row.id, project_id=pid))
    await s.flush()


@dataclass(frozen=True)
class UsedBy:
    """Something that uses a connection: a workflow's draft or published version, a trigger, or a knowledge source."""

    kind: Literal["draft", "deployment", "trigger"]
    project_id: str
    project: str
    workflow_id: str
    workflow: str
    environment: str | None
    named: bool  # it names the connection; else it uses it as the default


async def used_by(s: AsyncSession, org_id: str, connector_id: str) -> dict[str, list[UsedBy]]:
    """What uses each of the app's service connections, by connection id: drafts, published versions and app triggers
    across the organisation's projects."""
    from agentcanvas.connectors import blocks

    every = await load(s, org_id, [connector_id])
    out: dict[str, list[UsedBy]] = {c.id: [] for c in every}
    if not every:
        return out
    title = title_of(connector_id)
    of_org = (select(WorkflowRow.id, WorkflowRow.name, WorkflowRow.project_id, Project.name)
              .join(Project, Project.id == WorkflowRow.project_id).where(Project.org_id == org_id))  # fmt: skip
    workflows = {w: (n, p, pn) for w, n, p, pn in (await s.execute(of_org)).all()}

    def note(kind: Any, wf_id: str, name: str | None, environment: str | None) -> None:
        wf_name, pid, pname = workflows[wf_id]
        got = choose(every, title, name, project_id=pid, environment=environment, any_environment=kind == "draft")
        if isinstance(got, Problem):
            return
        use = UsedBy(kind, pid, pname, wf_id, wf_name, environment, bool(name))
        if use not in out[got.id]:
            out[got.id].append(use)

    ids = list(workflows)
    for start in range(0, len(ids), 200):  # a page of workflows at a time: their documents are large
        page = ids[start : start + 200]
        drafts = await s.execute(select(WorkflowRow.id, WorkflowRow.draft_ir).where(WorkflowRow.id.in_(page)))
        for wf_id, ir in drafts.all():
            for name in {u.name for u in uses(ir) if u.connector == connector_id}:
                note("draft", wf_id, name, None)
        live = await s.execute(
            select(Deployment.workflow_id, Deployment.environment, WorkflowVersion.ir)
            .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
            .where(Deployment.workflow_id.in_(page), Deployment.active)
        )
        for wf_id, environment, ir in live.all():
            for name in {u.name for u in uses(ir) if u.connector == connector_id}:
                note("deployment", wf_id, name, environment)
        triggers = await s.execute(
            select(Trigger.workflow_id, Trigger.config, Deployment.environment)
            .outerjoin(Deployment, Deployment.id == Trigger.deployment_id)
            .where(Trigger.workflow_id.in_(page), Trigger.kind == "app")
        )
        for wf_id, config, environment in triggers.all():
            if (config or {}).get("connector") == connector_id:
                note("trigger", wf_id, blocks.connection_of(config), environment)
    return out


async def rename(s: AsyncSession, org_id: str, row: OAuthConnection, name: str) -> None:
    """Rename a connection (not committed). Refused while something names it: published versions cannot be edited, so
    they would lose their connection."""
    name = check_name(name)
    if name == row.name:
        return
    if await _taken(s, org_id, row.resource, name, row.environment) is not None:
        raise _already(name, row.environment)
    named = [u for u in (await used_by(s, org_id, row.resource.removeprefix(PREFIX))).get(row.id, []) if u.named]
    if named:
        who = ", ".join(dict.fromkeys(f"'{u.workflow}'" for u in named[:5]))
        raise Conflict(f"{who} choose{'s' if len({u.workflow_id for u in named}) == 1 else ''} this connection by its "
                       "name, so it cannot be renamed: change them first (and publish them again)")  # fmt: skip
    row.name = name


async def move(s: AsyncSession, org_id: str, row: OAuthConnection, environment: str | None) -> None:
    """Make a connection one environment's own, or every environment's (not committed)."""
    if environment == row.environment:
        return
    if await _taken(s, org_id, row.resource, row.name, environment) is not None:
        raise _already(row.name, environment)
    row.environment = environment


async def make_default(s: AsyncSession, org_id: str, row: OAuthConnection) -> None:
    """Make this the connection used where none is named (not committed)."""
    for other in (await s.scalars(_rows(org_id, row.resource))).all():
        other.is_default = other.name == row.name
