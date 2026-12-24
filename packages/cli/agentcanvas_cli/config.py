"""Where the command line finds its server and credentials.

In order: the command's options, the environment (`AGENTCANVAS_URL`, `AGENTCANVAS_TOKEN`, `AGENTCANVAS_PROJECT`,
`AGENTCANVAS_ORG`), then the file `agentcanvas login` writes (`AGENTCANVAS_CONFIG`, or
`$XDG_CONFIG_HOME/agentcanvas/config.json`, readable by its owner only). A CI job with its own identity token needs no
stored token: with `AGENTCANVAS_SERVICE_ACCOUNT` set, the token is traded for a one-hour service-account token
(`AGENTCANVAS_ID_TOKEN`, a file named by `AGENTCANVAS_ID_TOKEN_FILE`, or GitHub Actions' own, asked for the audience
`AGENTCANVAS_AUDIENCE`, by default the server's address)."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote, urlsplit

import httpx


class Usage(Exception):
    """The command was asked wrongly, or something it needs is missing (exit 2)."""


class NotSignedIn(Exception):
    """No credential works (exit 3)."""


def config_path(env: Mapping[str, str]) -> Path:
    if given := env.get("AGENTCANVAS_CONFIG"):
        return Path(given)
    base = env.get("XDG_CONFIG_HOME") or str(Path(env.get("HOME") or Path.home()) / ".config")
    return Path(base) / "agentcanvas" / "config.json"


def load(env: Mapping[str, str]) -> dict[str, str]:
    path = config_path(env)
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Usage(f"{path}: not a configuration this command line wrote ({e}); remove it and sign in again") from None
    if not isinstance(data, dict):
        raise Usage(f"{path}: not a configuration this command line wrote; remove it and sign in again")
    return {str(k): str(v) for k, v in cast(dict[str, Any], data).items() if v is not None}


def save(env: Mapping[str, str], data: Mapping[str, str | None]) -> Path:
    """Write the configuration, readable and writable by its owner only (it holds a token)."""
    path = config_path(env)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({k: v for k, v in data.items() if v}, f, indent=2, sort_keys=True)
        f.write("\n")
    os.chmod(tmp, 0o600)  # an older file of the same name may have had wider rights
    os.replace(tmp, path)
    return path


def origin(url: str) -> str:
    """`https://host[:port]` of an address (the audience a CI job asks its identity token for)."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def subject_token(env: Mapping[str, str], audience: str, transport: httpx.BaseTransport | None = None) -> str:
    """The CI job's own identity token: given, in a file (a Kubernetes projected token), or asked of GitHub Actions."""
    if token := env.get("AGENTCANVAS_ID_TOKEN"):
        return token.strip()
    if file := env.get("AGENTCANVAS_ID_TOKEN_FILE"):
        try:
            return Path(file).read_text().strip()
        except OSError as e:
            raise Usage(f"AGENTCANVAS_ID_TOKEN_FILE: cannot read {file} ({e.strerror})") from None
    url, bearer = env.get("ACTIONS_ID_TOKEN_REQUEST_URL"), env.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if url and bearer:
        if not url.startswith("https://"):
            raise Usage("ACTIONS_ID_TOKEN_REQUEST_URL is not an https address")
        with httpx.Client(transport=transport, timeout=30, follow_redirects=False) as http:
            r = http.get(f"{url}&audience={quote(audience, safe='')}", headers={"Authorization": f"bearer {bearer}"})
        if r.status_code != 200:
            raise NotSignedIn(
                f"GitHub Actions gave no identity token ({r.status_code}): does the job have "
                "`permissions: id-token: write`?"
            )
        value = cast(dict[str, Any], r.json()).get("value")
        if not isinstance(value, str) or not value:
            raise NotSignedIn("GitHub Actions gave no identity token")
        return value
    raise Usage(
        "AGENTCANVAS_SERVICE_ACCOUNT is set but there is no identity token to trade: set AGENTCANVAS_ID_TOKEN or "
        "AGENTCANVAS_ID_TOKEN_FILE, or run in GitHub Actions with `permissions: id-token: write`"
    )
