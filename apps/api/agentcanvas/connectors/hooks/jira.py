"""Jira Cloud: Atlassian's OAuth tokens are not tied to one site, so after connecting AgentCanvas asks which Jira
sites the account reaches and keeps the site's cloud id: every request goes to
`https://api.atlassian.com/ex/jira/<cloud id>/...`. An organisation whose people reach several sites names the one
to use in the connector's setting `site` (`acme` for acme.atlassian.net)."""

from __future__ import annotations

import re
from typing import Any

from agentcanvas.connectors.executor import ConnectorError
from agentcanvas.errors import InvalidInput

RESOURCES = "https://api.atlassian.com/oauth/token/accessible-resources"
_CLOUD_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")


def pick_site(resources: Any, site: str | None, product: str = "Jira", title: str = "Jira Cloud") -> dict[str, str]:
    """The `product` (Jira, Confluence) site to use among those the token reaches: Atlassian lists each product of a
    site apart, with that product's scopes."""
    word = product.lower()
    sites = [
        r for r in (resources if isinstance(resources, list) else [])
        if isinstance(r, dict) and any(word in str(s) for s in r.get("scopes") or [])
        and isinstance(r.get("id"), str) and _CLOUD_ID.match(r["id"])
    ]  # fmt: skip
    if site:
        want = f"https://{site}.atlassian.net"
        found = [r for r in sites if str(r.get("url", "")).rstrip("/").lower() == want]
        if not found:
            raise InvalidInput(
                f"the account you connected cannot reach the {product} site {want}: connect an account of it"
            )
        sites = found
    if not sites:
        raise InvalidInput(f"the account you connected reaches no {product} site (did you allow access to one?)")
    if len(sites) > 1:
        names = ", ".join(str(r.get("url", r["id"])) for r in sites[:5])
        raise InvalidInput(
            f"the account you connected reaches several {product} sites ({names}): an admin sets which one in "
            f"Settings > Connectors > {title} > Site, then connect again"
        )
    chosen = sites[0]
    url, name = str(chosen.get("url") or ""), str(chosen.get("name") or "")
    return {"cloud_id": chosen["id"], "site_url": url, "site_name": name}


async def after_connect(ctx: Any) -> dict[str, str]:
    ans = await ctx.call("GET", RESOURCES)
    if ans.status >= 400:
        raise ConnectorError(f"Atlassian answered {ans.status} when asked which sites the account reaches", ans.status)
    return pick_site(ans.json, ctx.params.get("site"))
