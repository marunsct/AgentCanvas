"""Confluence Cloud: as for Jira, Atlassian's tokens are not tied to one site, so after connecting AgentCanvas keeps
the cloud id of the account's Confluence site (requests go to `https://api.atlassian.com/ex/confluence/<cloud id>/`).

As a knowledge source, a space's pages are listed a page of results at a time: Confluence gives the next page as an
address (`_links.next`), of which only the `cursor` value is kept and sent back, never the address itself. Each page
is HTML (Confluence's storage format) and opens at the site's own address (`_links.base` + the page's `webui`)."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlsplit

from agentcanvas.connectors.executor import ConnectorError
from agentcanvas.connectors.hooks.jira import RESOURCES, pick_site

SHAPED: tuple[str, ...] = ()  # no action's answer is reshaped: only the knowledge listing


async def after_connect(ctx: Any) -> dict[str, str]:
    ans = await ctx.call("GET", RESOURCES)
    if ans.status >= 400:
        raise ConnectorError(f"Atlassian answered {ans.status} when asked which sites the account reaches", ans.status)
    return pick_site(ans.json, ctx.params.get("site"), "Confluence", "Confluence")


def next_cursor(link: Any) -> str | None:
    """The `cursor` of Confluence's next-page address (`/wiki/api/v2/spaces/1/pages?cursor=...&limit=250`)."""
    if not isinstance(link, str) or not link:
        return None
    found = parse_qs(urlsplit(link).query).get("cursor")
    return found[0] if found and found[0] else None


def _site(base: Any) -> str | None:
    """The site's own address, only when it is an Atlassian site (it is shown to people as a link)."""
    if not isinstance(base, str):
        return None
    parts = urlsplit(base)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not (host.endswith(".atlassian.net") or host.endswith(".jira.com")):
        return None
    return base.rstrip("/")


def shape(kind: str, name: str, body: Any) -> Any:
    if kind != "knowledge" or name != "changes" or not isinstance(body, dict):
        return body
    links: dict[str, Any] = body["_links"] if isinstance(body.get("_links"), dict) else {}
    site = _site(links.get("base"))
    pages = []
    for page in body.get("results") or []:
        if not isinstance(page, dict):
            continue
        own: dict[str, Any] = page["_links"] if isinstance(page.get("_links"), dict) else {}
        webui = own.get("webui")
        url = f"{site}{webui}" if site and isinstance(webui, str) and webui.startswith("/") else None
        pages.append({**page, "mime": "text/html", "url": url})
    return {**body, "results": pages, "next": next_cursor(links.get("next"))}
