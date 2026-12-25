"""Salesforce: each organisation's records live on its own instance (`acme.my.salesforce.com`), which the sign-in
does not fix in advance. After connecting, AgentCanvas asks the sign-in server's OpenID Connect UserInfo endpoint
who the account is; its `urls.rest` names the instance, whose host is kept (`connection.instance_host`) and every
request goes to it. The host must be an https Salesforce host (`*.salesforce.com`), as the manifest's allowed hosts
also insist on each request.

`describe_object` keeps of each field what an agent needs to fill a record in (its API name, label, type, whether it
can be set, a picklist's active values): Salesforce's full description runs to tens of attributes per field."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from agentcanvas.connectors.executor import ConnectorError
from agentcanvas.errors import InvalidInput

SHAPED = {"describe_object"}
_HOST = re.compile(r"^([a-z0-9]([a-z0-9-]{0,78}[a-z0-9])?\.){1,6}salesforce\.com$")
_SFID = re.compile(r"^[A-Za-z0-9]{15,18}$")
KEEP = ("name", "label", "type", "length", "nillable", "createable", "updateable", "referenceTo")


def instance(info: Any) -> dict[str, str]:
    """What to keep of a UserInfo answer: the instance's host, and the organisation's and user's ids."""
    urls = info.get("urls") if isinstance(info, dict) else None
    rest = urls.get("rest") if isinstance(urls, dict) else None
    parts = urlsplit(rest if isinstance(rest, str) else "")
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.port not in (None, 443) or parts.username or not _HOST.match(host):
        raise InvalidInput("Salesforce did not say which instance the account you connected is on: connect again")
    out = {"instance_host": host}
    for key in ("organization_id", "user_id"):
        value = info.get(key)
        if isinstance(value, str) and _SFID.match(value):
            out[key] = value
    return out


async def after_connect(ctx: Any) -> dict[str, str]:
    login = ctx.params.get("login") or "login"
    ans = await ctx.call("GET", f"https://{login}.salesforce.com/services/oauth2/userinfo")
    if ans.status >= 400:
        raise ConnectorError(f"Salesforce answered {ans.status} when asked who the account is", ans.status)
    return instance(ans.json)


def _field(f: dict[str, Any]) -> dict[str, Any]:
    out = {k: f[k] for k in KEEP if k in f}
    values = f.get("picklistValues")
    if isinstance(values, list) and values:
        out["picklistValues"] = [v.get("value") for v in values if isinstance(v, dict) and v.get("active", True)]
    return out


def shape(kind: str, name: str, body: Any) -> Any:
    if kind == "action" and name == "describe_object" and isinstance(body, dict):
        fields = body.get("fields")
        if isinstance(fields, list):
            body["fields"] = [_field(f) for f in fields if isinstance(f, dict)]
    return body
