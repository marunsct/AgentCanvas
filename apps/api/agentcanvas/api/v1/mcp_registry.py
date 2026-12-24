"""The MCP registry browser (COMP-2): `GET /mcp-registry` lists remote MCP servers from the registry the server is
set to (services/mcp_registry.py), `POST /mcp-registry/probe` says how one of them signs in. Beside the curated
gallery (`GET /mcp-connectors`) and the business connectors (`/connectors`), not instead of them."""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.deps import CurrentUser, current_user, get_session, get_settings_dep
from agentcanvas.db.models import OAuthClient, Organization
from agentcanvas.errors import Forbidden
from agentcanvas.services import mcp_registry, org_settings
from agentcanvas.services.mcp_registry import Probe, RegistryPage
from agentcanvas.settings import Settings
from agentcanvas.validation import allow_lists

router = APIRouter(tags=["catalog"])


async def _mode(
    session: AsyncSession, settings: Settings, org_id: str
) -> tuple[mcp_registry.Mode, allow_lists.AllowLists, str | None]:
    org = await session.get(Organization, org_id)
    own = org.settings if org else None
    mode: mcp_registry.Mode = org_settings.apply_server(settings, own).mcp_registry
    reason = None
    if not settings.mcp_registry_url.strip():
        mode, reason = "off", "this server has no MCP registry set (AGENTCANVAS_MCP_REGISTRY_URL)"
    elif mode == "off":
        reason = "the MCP registry is switched off for this organisation (Settings > Organisation > General)"
    return mode, allow_lists.of(own), reason


@router.get("/mcp-registry", response_model=RegistryPage)
async def browse_registry(
    search: str = Query("", max_length=100, description="words in the server's name or description"),
    cursor: str = Query("", max_length=500, description="the page after the one that gave this `next_cursor`"),
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> RegistryPage:
    """Remote MCP servers from the MCP registry that an App connector block can use, ten minutes old at most. Each
    says who published it, where it points and whether the organisation's approved connectors allow it; with the
    organisation's registry set to `approved`, only those are listed. Nothing is added by listing it."""
    mode, lists, reason = await _mode(session, settings, user.org_id)
    if mode == "off":
        return RegistryPage(mode="off", reason=reason)
    if mode == "approved" and not lists.connectors:
        return RegistryPage(
            mode=mode, policy=lists.mode,
            reason="only approved connectors are listed, and the organisation has none yet: an admin adds their "
            "hosts in Settings > Policies",
        )  # fmt: skip
    servers, next_cursor = await mcp_registry.fetch(
        settings.mcp_registry_url, search.strip(), cursor, public_only=settings.edition == "hosted"
    )
    return RegistryPage(
        mode=mode, source=urlsplit(settings.mcp_registry_url).hostname, policy=lists.mode,
        servers=mcp_registry.judge(servers, lists, mode), next_cursor=next_cursor,
    )  # fmt: skip


class ProbeIn(BaseModel):
    url: str = Field(max_length=2048, description="the remote MCP server's streamable HTTP address")


class ProbeOut(Probe):
    ready: bool = Field(
        default=True, description="oauth with an admin's client: false until an admin enters one for this server"
    )


@router.post("/mcp-registry/probe", response_model=ProbeOut)
async def probe_mcp_server(
    body: ProbeIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> ProbeOut:
    """How a remote MCP server signs in, asked of the server itself: none, each person signs in (OAuth: whether
    AgentCanvas registers itself or an admin enters a client first), or a key in a header. Sends no credentials."""
    mode, _, reason = await _mode(session, settings, user.org_id)
    if mode == "off":
        raise Forbidden(reason or "the MCP registry is off")
    found = await mcp_registry.probe(body.url, public_only=settings.edition == "hosted")
    ready = True
    if found.auth == "oauth" and found.client == "admin" and found.issuer:
        conns = getattr(request.app.state, "oauth", None)
        row = await session.get(OAuthClient, (user.org_id, found.issuer, conns.redirect_uri)) if conns else None
        url = mcp_registry.server_url(body.url, public_only=False)
        ready = row is not None and (row.resources is None or url in row.resources)
    return ProbeOut(**found.model_dump(), ready=ready)
