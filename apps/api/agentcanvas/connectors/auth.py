"""Signing in to business connectors, with the OAuth connections MCP servers use (`services/oauth.py`).

A connector's connection is an `oauth_connection` row keyed `connector:<id>`, one per person (`owner` = their id) or the
organisation's service identity's (`owner = 'service'`, several with names: `named.py`), so the same encryption with the
organisation's data key, row-locked refresh, `reconnect` status and Disconnect apply. OAuth connectors name their
endpoints in the manifest (no discovery), send no RFC 8707 `resource` parameter, and use the client id and secret an
admin entered, which are kept for `connector:<id>` only: another connector (or MCP server) at the same sign-in server
cannot use them unless the admin enters them there too (CP-3). API keys and passwords are kept in the same row,
encrypted, with no refresh token: a key the provider refuses marks the connection `reconnect`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.connectors import named
from agentcanvas.connectors.manifest import Manifest, OAuth2, builtin, render_plain
from agentcanvas.db.models import OAuthClient, OAuthConnection
from agentcanvas.errors import InvalidInput
from agentcanvas.ids import new_id
from agentcanvas.security.kms import Keyring
from agentcanvas.services import oauth

PREFIX = "connector:"


def resource_for(connector_id: str) -> str:
    """The key of a connector's connections (and of the admin's client credentials' `resources`)."""
    return PREFIX + connector_id


def connector_of(resource: str) -> str | None:
    return resource.removeprefix(PREFIX) if resource.startswith(PREFIX) else None


def token_address(resource: str, kept: str) -> str:
    """Where a connection renews its token: the address it was made with (`kept`), or the app's present one when the app
    has moved from it (HubSpot switches its first one off on 2027-02-16)."""
    manifest = builtin().get(connector_of(resource) or "")
    if manifest is None or not isinstance(manifest.auth, OAuth2) or kept not in manifest.auth.old_token_urls:
        return kept
    return manifest.auth.token_url


def _oauth(manifest: Manifest) -> OAuth2:
    if not isinstance(manifest.auth, OAuth2):
        raise InvalidInput(f"{manifest.title} signs in with a key, not OAuth: enter it instead")
    return manifest.auth


def issuer_of(manifest: Manifest, params: dict[str, Any]) -> str:
    return render_plain(_oauth(manifest).issuer, params=params)


async def client_row(conns: oauth.Connections, s: AsyncSession, org_id: str, manifest: Manifest,
                     params: dict[str, Any]) -> OAuthClient | None:  # fmt: skip
    """The admin's client credentials for this connector, if they were entered for it."""
    row = await s.get(OAuthClient, (org_id, issuer_of(manifest, params), conns.redirect_uri))
    if row is None or row.resources is None or resource_for(manifest.id) not in row.resources:
        return None
    return row


async def save_client(
    conns: oauth.Connections, s: AsyncSession, *, org_id: str, manifest: Manifest, params: dict[str, Any],
    client_id: str, client_secret: str | None,
) -> OAuthClient:  # fmt: skip
    """Keep the OAuth app's credentials an admin made at the provider, for this connector only."""
    conns._need_public_url()
    return await conns.save_client(
        s, org_id=org_id, issuer=issuer_of(manifest, params), resource=resource_for(manifest.id),
        client_id=client_id, client_secret=client_secret,
    )  # fmt: skip


async def begin(
    conns: oauth.Connections, s: AsyncSession, *, org_id: str, user_id: str, manifest: Manifest,
    params: dict[str, Any], service: bool, return_to: str | None, about: named.About | None = None,
) -> oauth.Begun:  # fmt: skip
    """Start a sign-in to the connector's provider: the address to send the browser to. `about`: which of the
    organisation's service connections it is for (checked already: `named.check_about`)."""
    auth = _oauth(manifest)
    conns._need_public_url()
    if await client_row(conns, s, org_id, manifest, params) is None:
        raise InvalidInput(
            f"an admin first enters the client id and secret of the OAuth app made at {manifest.title} "
            f"(Settings > Connectors > {manifest.title}); its redirect address is {conns.redirect_uri}"
        )
    meta = oauth.ServerAuth(
        resource=resource_for(manifest.id), issuer=render_plain(auth.issuer, params=params),
        authorization_endpoint=render_plain(auth.authorize_url, params=params),
        token_endpoint=render_plain(auth.token_url, params=params),
        revocation_endpoint=render_plain(auth.revoke_url, params=params) if auth.revoke_url else None,
        scope=auth.scope_separator.join(manifest.scopes()) or None,
    )  # fmt: skip
    extra = {k: render_plain(v, params=params) for k, v in auth.authorize_params.items()}
    flow_meta = {"connector": manifest.id, "auth": "oauth2", "token_auth": auth.token_auth,
                 "token_types": auth.token_types}  # fmt: skip
    if service:
        flow_meta["connection"] = (about or named.About()).dump()
    return await conns.start(
        s, meta, org_id=org_id, user_id=user_id, service=service, return_to=return_to, send_resource=False,
        use_pkce=auth.pkce, extra_params=extra, flow_meta=flow_meta,
    )  # fmt: skip


async def save_secret(
    keyring: Keyring, s: AsyncSession, *, org_id: str, owner: str, created_by: str, manifest: Manifest, secret: str,
    about: named.About | None = None,
) -> OAuthConnection:  # fmt: skip
    """Keep an API key (or `user:password`) as the connection of `owner` (a person's id, or `service`; `about`: which
    of the service connections)."""
    if isinstance(manifest.auth, OAuth2):
        raise InvalidInput(f"{manifest.title} signs in with OAuth: use Connect")
    resource = resource_for(manifest.id)
    fernet = await keyring.fernet(s, org_id)
    if owner == oauth.SERVICE:
        about = about or named.About()
        row = await named.place(s, org_id=org_id, resource=resource, created_by=created_by, about=about)
    else:
        row = await s.scalar(
            select(OAuthConnection).where(
                OAuthConnection.org_id == org_id, OAuthConnection.owner == owner, OAuthConnection.resource == resource
            )
        )
    if row is None:
        row = OAuthConnection(id=new_id("oac"), org_id=org_id, owner=owner, resource=resource, created_by=created_by)
        s.add(row)
    row.issuer, row.token_endpoint, row.client_id, row.client_secret_enc = "", "", "", None
    row.revocation_endpoint, row.refresh_token_enc, row.expires_at, row.scope = None, None, None, None
    row.access_token_enc = fernet.encrypt(secret.encode())
    row.status = "active"
    row.meta = {"connector": manifest.id, "auth": manifest.auth.type, "send_resource": False}
    if about is not None and not about.connection_id and about.project_ids is not None:
        await named.scope(s, row, about.project_ids)
    await s.commit()
    await s.refresh(row)
    return row


async def states(s: AsyncSession, org_id: str, user_id: str) -> dict[str, dict[str, str | None]]:
    """Each connector's connection status for this person (`you`) and the organisation (`service`: of its connections,
    the default one's, else `active` when any works)."""
    rows = await s.execute(
        select(OAuthConnection.resource, OAuthConnection.owner, OAuthConnection.status)
        .where(
            OAuthConnection.org_id == org_id,
            OAuthConnection.owner.in_([user_id, oauth.SERVICE]),
            OAuthConnection.resource.startswith(PREFIX),
        )  # the last one read stays: the default, and one that works
        .order_by(OAuthConnection.is_default, OAuthConnection.status.desc())
    )
    out: dict[str, dict[str, str | None]] = {}
    for resource, owner, status in rows.all():
        cid = connector_of(resource) or ""
        out.setdefault(cid, {"you": None, "service": None})["service" if owner == oauth.SERVICE else "you"] = status
    return out
