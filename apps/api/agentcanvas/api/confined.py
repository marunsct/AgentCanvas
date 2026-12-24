"""What a token confined to environments (SEC-5, `CurrentUser.token_environments`) may change.

An API token or service account confined to `staging` changes only what staging runs, whatever its role. It may not:

- release to another environment, or change a deployment there (its keys, limits, share link, app, channels, sign-in,
  rollout, online evaluators) or a trigger, gate, connection, secret or variable of it;
- set or delete a value of **every** environment (a secret, a variable, a connection without an environment): it
  reaches the other environments too. Its own environment's value takes that one's place there;
- change a setting the whole project (`PROJECT_WIDE`) or organisation (`ORG_WIDE`) shares, which a live environment
  reads at its next run, or delete a workflow or project that serves another environment.

Reading is not confined, nor is what no environment has a value of its own of: drafts, the project's files, knowledge,
tables, datasets and saved prompts (a deployed version keeps its own copy of code and prompts). Permissions and
projects narrow those.

`may_change` is the one check. `environment_policy` runs on every signed-in route and calls it where the address says
which environment the request is about; a route that reads it from its body or its own row calls it itself.
`tests/test_confined_tokens.py` has the table of routes, and fails for a new one that names an environment and is not
in it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import Deployment, OnlineEvaluator, ReleaseRequest, Trigger, WorkflowRow
from agentcanvas.errors import Forbidden

READS = ("GET", "HEAD", "OPTIONS")
# settings every environment of a project reads at its next run: none has a value of its own
PROJECT_WIDE = re.compile(
    r"^/projects/\{project_id\}/"
    r"(model-defaults|spending-caps|run-limit|setup|sandbox|library|trace-export)$"
)
# the organisation's own settings that say what runs and how, in every environment
ORG_WIDE = re.compile(
    r"^/org/(settings|policies|run-policy|guards|guard-connections|models|encryption-key|library|connectors|runs)(/|$)"
    r"|^/connections/clients$"
)
TRIES = re.compile(r"/(test|try)$")  # checks a setting, changes none
SERVICE_CONNECTION = "/org/connectors/{connector_id}/connections/{connection_id}"  # its route reads its row
# the path parameter that names something of one environment, and how that environment is read
_OF_DEPLOYMENT = select(Deployment.environment)
OF_ONE = {
    "dep_id": (_OF_DEPLOYMENT, Deployment.id),
    "trigger_id": (_OF_DEPLOYMENT.join(Trigger, Trigger.deployment_id == Deployment.id), Trigger.id),
    "oev_id": (
        _OF_DEPLOYMENT.join(OnlineEvaluator, OnlineEvaluator.deployment_id == Deployment.id), OnlineEvaluator.id,
    ),
    "req_id": (select(ReleaseRequest.environment), ReleaseRequest.id),
}  # fmt: skip


def may_change(user: CurrentUser, environment: str | None) -> None:
    """403 when the caller's token is confined to environments and `environment` is not one of them (None: what
    every environment shares)."""
    only = user.token_environments
    if only is None or (environment is not None and environment in only):
        return
    allowed = ", ".join(sorted(only)) or "none"
    what = f"not '{environment}'" if environment is not None else "not what every environment shares"
    raise Forbidden(f"this API token may release to and change {allowed} only, {what}")


def may_change_all(user: CurrentUser, environments: Iterable[str | None]) -> None:
    for environment in environments:
        may_change(user, environment)


async def serving(session: AsyncSession, *where: object) -> list[str]:
    """The environments that serve the workflows `where` picks now."""
    q = select(Deployment.environment).join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
    q = q.where(Deployment.active, *where)  # type: ignore[arg-type]
    return sorted(set((await session.scalars(q)).all()))


async def environment_policy(
    request: Request, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> None:
    """After `org_scope` (the ids are the caller's) and `role_policy`: a token confined to environments changes
    nothing of another one (403)."""
    if user.token_environments is None or request.method in READS:
        return
    route = getattr(request.scope.get("route"), "path", request.url.path).removeprefix("/v1")
    named = request.path_params
    for param, (q, key) in OF_ONE.items():
        if rid := named.get(param):
            environment = await session.scalar(q.where(key == rid))
            if environment is not None:  # a trigger without one runs the draft
                may_change(user, environment)
    if route.startswith("/workflows/{wf_id}/gates/"):
        may_change(user, named["environment"])
    elif route.startswith("/org/environments/"):
        may_change(user, named["name"])
    elif (PROJECT_WIDE.match(route) or ORG_WIDE.match(route)) and route != SERVICE_CONNECTION:
        if not TRIES.search(route):
            may_change(user, None)
    elif request.method == "DELETE" and route == "/workflows/{wf_id}":
        may_change_all(user, await serving(session, WorkflowRow.id == named["wf_id"]))
    elif request.method == "DELETE" and route == "/projects/{project_id}":
        may_change_all(user, await serving(session, WorkflowRow.project_id == named["project_id"]))
