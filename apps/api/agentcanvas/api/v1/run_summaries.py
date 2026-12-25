"""Links to a run's summary page (HELP-7, `services/run_summaries.py`).

Builders make them for any run of their project (`/v1/runs/{run_id}/summary-links`); a member who ran an app makes
them for their own run (`/v1/apps/{app_id}/runs/{app_run_id}/summary-links`, links for the organisation only). The
page reads `GET /v1/run-summaries/{token}` without signing in for a link for anyone, and
`GET /v1/me/run-summaries/{token}` signed in for a link for the organisation (the first answers 401 for such a link,
so the page knows to sign in).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.public import admit
from agentcanvas.api.v1.apps import _own_result
from agentcanvas.errors import Forbidden, NotFound, Unauthorized
from agentcanvas.services import offboarding, org_settings, run_summaries
from agentcanvas.services.run_summaries import RunSummaryOut, SummaryLinkIn, SummaryLinkMade, SummaryLinkOut

router = APIRouter(tags=["runs"])
public_router = APIRouter(tags=["runs"])  # the page itself: the token is the capability
GONE = "this link does not open: it was revoked or it expired, or it never existed"


async def _public(request: Request, session: AsyncSession, run_id: str) -> bool:
    """Whether the run's organisation (and the server) allows links that open without a sign-in."""
    org_id = await run_summaries.org_of(session, run_id)
    return (await org_settings.of_org(session, request.app.state.settings, org_id or "")).public_run_summaries


def _made(row, token: str) -> SummaryLinkMade:
    return SummaryLinkMade(**run_summaries.link_out(row).model_dump(), token=token, path=f"/r/{token}")


async def _create(
    request: Request, session: AsyncSession, run_id: str, body: SummaryLinkIn, user: CurrentUser
) -> SummaryLinkMade:
    row, token = await run_summaries.create(session, run_id, body, user.id)
    note(request, link=row.id, audience=row.audience, hidden=row.hidden, expires_at=row.expires_at.isoformat())
    return _made(row, token)


# ------------------------------------------------------------------------------------ builders ----
@router.post("/runs/{run_id}/summary-links", response_model=SummaryLinkMade, status_code=201)
async def create_summary_link(
    run_id: str,
    body: SummaryLinkIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> SummaryLinkMade:
    """A link to the run's summary page: its input, result, steps in words and approvals, without the fields you
    hide. For the organisation (signed in) unless `audience` is anyone, which needs the permission to manage the
    project's deployments and an organisation that allows such links. The token is shown once."""
    if body.audience == "anyone" and "deployment.manage" not in (user.permissions or frozenset()):
        raise Forbidden("a link for anyone needs the permission 'deployment.manage': make one for the organisation")
    if body.audience == "anyone" and not await _public(request, session, run_id):
        raise Forbidden(
            "links for anyone are switched off (Settings > Organisation > General, or on this server): make one for "
            "the organisation"
        )
    return await _create(request, session, run_id, body, user)


@router.get("/runs/{run_id}/summary-links", response_model=list[SummaryLinkOut])
async def list_summary_links(
    run_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> list[SummaryLinkOut]:
    """The run's summary links, newest first (their tokens are not kept, so not shown)."""
    public = await _public(request, session, run_id)
    return [run_summaries.link_out(r, public) for r in await run_summaries.of_run(session, run_id)]


@router.delete("/runs/{run_id}/summary-links/{link_id}", status_code=204)
async def revoke_summary_link(
    run_id: str, link_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> Response:
    """Revoke a summary link: it opens nothing from now on."""
    await run_summaries.revoke(session, run_id, link_id)
    note(request, link=link_id)
    return Response(status_code=204)


# ------------------------------------------------------------------------- people using apps ----
@router.post("/apps/{app_id}/runs/{app_run_id}/summary-links", response_model=SummaryLinkMade, status_code=201)
async def create_app_summary_link(
    app_id: str,
    app_run_id: str,
    body: SummaryLinkIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> SummaryLinkMade:
    """A link to the summary of one of your runs of this app, for members of your organisation (signed in)."""
    await _own_result(request, session, user, app_id, app_run_id)
    if body.audience != "org":
        raise Forbidden("a link to your run of an app is for your organisation only")
    return await _create(request, session, app_run_id, body, user)


@router.get("/apps/{app_id}/runs/{app_run_id}/summary-links", response_model=list[SummaryLinkOut])
async def list_app_summary_links(
    app_id: str,
    app_run_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> list[SummaryLinkOut]:
    """The summary links of one of your runs of this app."""
    await _own_result(request, session, user, app_id, app_run_id)
    return [run_summaries.link_out(r) for r in await run_summaries.of_run(session, app_run_id)]


@router.delete("/apps/{app_id}/runs/{app_run_id}/summary-links/{link_id}", status_code=204)
async def revoke_app_summary_link(
    app_id: str,
    app_run_id: str,
    link_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Revoke a summary link of one of your runs of this app."""
    await _own_result(request, session, user, app_id, app_run_id)
    await run_summaries.revoke(session, app_run_id, link_id)
    note(request, link=link_id)
    return Response(status_code=204)


# ----------------------------------------------------------------------------------- the page ----
@public_router.get("/run-summaries/{token}", response_model=RunSummaryOut)
async def read_run_summary(token: str, request: Request, session: AsyncSession = Depends(get_session)) -> RunSummaryOut:
    """A run's summary page, for a link for anyone (no sign-in). A link for the organisation answers 401: sign in
    and read `GET /v1/me/run-summaries/{token}`. Revoked, expired and unknown links answer the same 404, and so does
    every link for anyone where the organisation switched them off."""
    link = await run_summaries.find(session, token)
    org_id = await run_summaries.org_of(session, link.run_id) if link is not None else None
    if link is None or org_id is None:
        raise NotFound(GONE)
    settings = await admit(request, session, org_id, what="run summary link", key=f"run-summary:{link.id}")
    if link.audience != "anyone":
        raise Unauthorized("sign in to see this run summary: it is for members of the organisation")
    if not settings.public_run_summaries or await offboarding.closed(session, org_id):
        raise NotFound(GONE)
    choice = await i18n.org_choice(session, request.app.state.settings, org_id)
    locale = i18n.resolve(choice, request.headers.get("accept-language"))
    return await run_summaries.summary(session, request.app.state.runner, link, inside=False, locale=locale)


@router.get("/me/run-summaries/{token}", response_model=RunSummaryOut)
async def read_member_run_summary(
    token: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> RunSummaryOut:
    """A run's summary page for a signed-in member of the run's organisation (any link); another organisation's
    link answers the same 404 as an unknown one."""
    link = await run_summaries.find(session, token)
    if link is None or await run_summaries.org_of(session, link.run_id) != user.org_id:
        raise NotFound(GONE)
    if link.audience == "anyone" and not await _public(request, session, link.run_id):
        raise NotFound(GONE)  # switched off: a link for anyone opens for nobody
    accept = request.headers.get("accept-language")
    locale = await i18n.for_person(session, request.app.state.settings, user.id, user.org_id, accept)
    return await run_summaries.summary(session, request.app.state.runner, link, inside=True, locale=locale)
