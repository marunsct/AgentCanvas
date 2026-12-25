"""Choosing what is inside an app instead of typing its id (FIX-10): the channels, folders, sheets and projects a field
of a connector's action or trigger may have, for the step, app trigger and wizard forms. See `connectors/options.py`.

It changes nothing, and is asked with the caller's own rights: their own connection to the app, or, for an admin of
the organisation, the service connection the step will use. A builder of a step that runs as the organisation
chooses from what their own account sees, and the answer says so (`account`)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from agentcanvas import connectors
from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.connectors import named, options
from agentcanvas.connectors.executor import ConnectorError
from agentcanvas.errors import Unavailable
from agentcanvas.services import oauth

router = APIRouter(tags=["connectors"])
LISTS_PER_MINUTE = 60  # a person's requests, over every app: the app's own limits are shared with the workflows


class OptionsIn(BaseModel):
    field: str = Field(min_length=1, max_length=64, description="the field to fill in, e.g. channel")
    identity: Literal["starter", "service", "auto"] = Field(
        "starter", description="the connection the step will use (its *Acts as*); the service connection is admins'"
    )
    connection: str | None = Field(
        None, max_length=100, description="the organisation's connection the step names; none: the default one"
    )
    project_id: str | None = Field(
        None, max_length=64, description="the step's project: which of the organisation's connections it may use"
    )
    values: dict[str, Any] = Field(
        default_factory=dict, max_length=50, description="the other fields as filled in so far (the team of a channel)"
    )
    search: str | None = Field(None, max_length=200, description="only options with these words")
    folder: str | None = Field(None, max_length=512, description="look inside this folder (an option with `folder`)")
    cursor: str | None = Field(None, max_length=8000, description="the next page, from the answer before")


class OptionOut(BaseModel):
    id: str = Field(description="what goes into the field")
    label: str
    detail: str | None = None
    folder: bool = Field(False, description="it can be opened, by asking again with `folder`")
    pickable: bool = Field(True, description="false: only there to be opened")
    sets: dict[str, str] = Field(default_factory=dict, description="other fields choosing it fills in")


class OptionNeed(BaseModel):
    field: str
    title: str


class OptionProblem(BaseModel):
    kind: Literal["off", "connect", "refused"] = Field(
        description="off: an admin has not switched the app on; connect: there is no working connection; refused: the "
        "app does not let this connection list them (connect again, or give the key the right)"
    )
    detail: str


class OptionsOut(BaseModel):
    options: list[OptionOut]
    cursor: str | None = Field(None, description="there is more: ask again with it")
    needs: list[OptionNeed] = Field(default_factory=list, description="fields to fill in first")
    account: Literal["you", "service"] = Field(description="whose connection the options were read with")
    problem: OptionProblem | None = Field(None, description="why there is nothing to choose: the id can still be typed")


async def _identity(
    user: CurrentUser, connector_id: str, wanted: str, connection: str | None
) -> tuple[str, Literal["you", "service"]]:
    """Asked while acting as the caller, for the project they gave."""
    if wanted == "starter" or user.org_role != "admin":
        return "starter", "you"
    if wanted == "service":
        return "service", "service"
    manifest, _ = await connectors.setup(user.org_id, connector_id)
    _, owner = await connectors.whose("auto", manifest, connection)
    return ("service", "service") if owner == oauth.SERVICE else ("starter", "you")


@router.post("/connectors/{connector_id}/options/{action}", response_model=OptionsOut)
async def connector_options(
    connector_id: str, action: str, body: OptionsIn, request: Request, user: CurrentUser = Depends(current_user)
) -> OptionsOut:
    """What a field of an action or trigger (`action`: its name) may be, a page at a time, from the app itself."""
    if not request.app.state.settings.connectors_enabled:
        raise Unavailable("business connectors are switched off on this server (AGENTCANVAS_CONNECTORS_ENABLED)")
    await request.app.state.ratelimit.hit((f"connector-options:{user.id}", LISTS_PER_MINUTE))
    admin = user.org_role == "admin"
    if body.project_id and admin:  # only an admin's list may come from the organisation's connection
        async with request.app.state.db.sessionmaker() as s:
            await named.check_projects(s, user.org_id, [body.project_id])
    account: Literal["you", "service"] = "service" if admin and body.identity == "service" else "you"
    problem: OptionProblem | None = None
    found = options.Found()
    try:
        with connectors.acting_as(
            user.org_id, user.id, service_ok=admin, project_id=body.project_id if admin else None
        ):
            identity, account = await _identity(user, connector_id, body.identity, body.connection)
            found = await options.options(
                connector_id, action, body.field, values=body.values, search=body.search, folder=body.folder,
                cursor=body.cursor, identity=identity, connection=body.connection if identity == "service" else None,
            )  # fmt: skip
    except connectors.ConnectorOff as exc:
        problem = OptionProblem(kind="off", detail=str(exc))
    except oauth.ConnectionRequired as exc:
        problem = OptionProblem(kind="connect", detail=str(exc))
    except ConnectorError as exc:
        if exc.provider_status not in (401, 403):
            raise
        problem = OptionProblem(kind="refused", detail=str(exc))
    return OptionsOut(
        options=[OptionOut(id=o.id, label=o.label, detail=o.detail, folder=o.folder, pickable=o.pickable, sets=o.sets)
                 for o in found.options],
        cursor=found.cursor, needs=[OptionNeed(**n) for n in found.needs], account=account, problem=problem,
    )  # fmt: skip
