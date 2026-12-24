"""A GitHub App instead of a personal token (DEV-8).

The operator registers one App (AGENTCANVAS_GITHUB_APP_ID, AGENTCANVAS_GITHUB_APP_PRIVATE_KEY) on github.com or on
their GitHub Enterprise Server (AGENTCANVAS_GITHUB_APP_HOST), and installs it on the repositories AgentCanvas may
write to. A link with `auth: app` then needs no token: the server signs a short JWT as the App, finds the App's
installation on the link's repository, and asks GitHub for an installation token limited to that one repository.
Tokens are kept in memory until five minutes before GitHub expires them (an hour), never stored or shown.

The App's JWT is only ever sent to the App's own host: a link on any other host cannot use the App (it would hand
that host a key to every installation). Every organisation on the server can use the App's installations, so the
hosted edition refuses it, and AGENTCANVAS_GITHUB_APP_ORGS can name the organisations that may.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import jwt

from agentcanvas.errors import InvalidInput
from agentcanvas.services.git_hosts.base import GitHostError, Remote, detail_of, http_client
from agentcanvas.services.git_hosts.github import api_url

MARGIN_S = 300  # a token is renewed this long before GitHub expires it
CACHE_ENTRIES = 512


@dataclass(frozen=True)
class AppConfig:
    app_id: str
    private_key: str
    host: str  # "" = github.com


def private_key(value: str) -> str:
    """The App's PEM key from a setting: the PEM (literal `\\n` allowed, as env files write it) or file:<path>."""
    value = value.strip()
    if value.startswith("file:"):
        return Path(value.removeprefix("file:")).read_text()
    return value.replace("\\n", "\n")


def config(settings: Any) -> AppConfig | None:
    """The App the server is configured with, or None."""
    app_id, key = str(getattr(settings, "github_app_id", "") or ""), getattr(settings, "github_app_private_key", None)
    if not app_id or not key:
        return None
    return AppConfig(app_id=app_id, private_key=private_key(key), host=normalised_host(settings))


def normalised_host(settings: Any) -> str:
    from agentcanvas.services.git_hosts.base import normalise_host

    return normalise_host("github", str(getattr(settings, "github_app_host", "") or ""), public_only=False)


def allowed(settings: Any, org_id: str, remote: Remote) -> AppConfig:
    """The App for a link of `org_id` on `remote`, or InvalidInput saying why it cannot be used."""
    if remote.provider != "github":
        raise InvalidInput("a GitHub App signs in to GitHub only; use a token for other Git hosts")
    if getattr(settings, "edition", "dev") == "hosted":
        raise InvalidInput("this server does not offer its GitHub App to organisations; use a token")
    app = config(settings)
    if app is None:
        raise InvalidInput("this server has no GitHub App (AGENTCANVAS_GITHUB_APP_ID and _PRIVATE_KEY); use a token")
    orgs = list(getattr(settings, "github_app_orgs", []) or [])
    if orgs and org_id not in orgs:
        raise InvalidInput("this server's GitHub App is not offered to this organisation; use a token")
    if remote.host != app.host:
        where = app.host or "github.com"
        raise InvalidInput(f"this server's GitHub App is registered on {where}: links on another host use a token")
    return app


_tokens: OrderedDict[tuple[str, str, int, str], tuple[str, float]] = OrderedDict()


def forget() -> None:
    """Drop every cached installation token (tests; a rotated App key)."""
    _tokens.clear()


class GitHubApp:
    def __init__(
        self, app: AppConfig, transport: httpx.AsyncBaseTransport | None = None, public_only: bool = False,
        clock: Any = time.time,
    ):  # fmt: skip
        self.app = app
        self.transport = transport
        self.public_only = public_only
        self.clock = clock

    def jwt(self) -> str:
        now = int(self.clock())
        claims = {"iat": now - 60, "exp": now + 540, "iss": self.app.app_id}  # GitHub allows at most ten minutes
        try:
            return jwt.encode(claims, self.app.private_key, algorithm="RS256")
        except (ValueError, TypeError, jwt.PyJWTError) as exc:  # never the key itself in the message
            raise InvalidInput("AGENTCANVAS_GITHUB_APP_PRIVATE_KEY is not an RSA private key in PEM form") from exc

    async def _call(self, method: str, path: str, json: Any = None) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.jwt()}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28"}  # fmt: skip
        async with http_client(api_url(self.app.host), headers, self.transport, self.public_only) as http:
            try:
                return await http.request(method, path, json=json)
            except (httpx.HTTPError, OSError) as exc:
                raise GitHostError(f"GitHub could not be reached: {type(exc).__name__}") from exc

    async def installation(self, repo: str) -> int:
        """The App's installation that covers `repo`."""
        r = await self._call("GET", f"/repos/{repo}/installation")
        if r.status_code == 404:
            raise GitHostError(f"the GitHub App is not installed on {repo}: install it there (or use a token)")
        if r.status_code == 401:
            raise GitHostError("GitHub did not accept the App's signature: check AGENTCANVAS_GITHUB_APP_ID and its key")
        if r.status_code != 200:
            raise GitHostError(f"GitHub answered {r.status_code} for the App's installation: {detail_of(r)}")
        return int(r.json()["id"])

    async def token(self, installation_id: int, repo: str) -> str:
        """An installation token that reaches `repo` only, from the cache while it has five minutes left."""
        key = (self.app.app_id, self.app.host, installation_id, repo.lower())
        now = self.clock()
        if (hit := _tokens.get(key)) and hit[1] - MARGIN_S > now:
            _tokens.move_to_end(key)
            return hit[0]
        name = repo.split("/", 1)[1]
        r = await self._call("POST", f"/app/installations/{installation_id}/access_tokens", {"repositories": [name]})
        if r.status_code in (404, 422):
            raise GitHostError(f"the GitHub App's installation does not cover {repo}: add the repository to it")
        if r.status_code == 401:
            raise GitHostError("GitHub did not accept the App's signature: check AGENTCANVAS_GITHUB_APP_ID and its key")
        if r.status_code != 201:
            raise GitHostError(f"GitHub answered {r.status_code} for an installation token: {detail_of(r)}")
        body = r.json()
        try:
            expires = datetime.fromisoformat(str(body["expires_at"]).replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            expires = now + 3600
        _tokens[key] = (str(body["token"]), expires)
        while len(_tokens) > CACHE_ENTRIES:
            _tokens.popitem(last=False)
        return str(body["token"])
