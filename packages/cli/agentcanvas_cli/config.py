"""Where the command line finds its server and credentials.

In order: the command's options, the environment (`AGENTCANVAS_URL`, `AGENTCANVAS_TOKEN`, `AGENTCANVAS_PROJECT`,
`AGENTCANVAS_ORG`), then the file `agentcanvas login` writes (`AGENTCANVAS_CONFIG`, or
`$XDG_CONFIG_HOME/agentcanvas/config.json`, readable by its owner only). A CI job with its own identity token needs no
stored token: with `AGENTCANVAS_SERVICE_ACCOUNT` set, the token is traded for a one-hour service-account token
(`AGENTCANVAS_ID_TOKEN`, a file named by `AGENTCANVAS_ID_TOKEN_FILE`, or GitHub Actions' own, asked for the audience
`AGENTCANVAS_AUDIENCE`, by default the server's address). The server trades an identity token once, so what it gave for
one the job was handed (GitLab's, a projected one) is kept beside that file for the job's next commands."""

from __future__ import annotations

import hashlib
import json
import os
import time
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
    _write(path, {k: v for k, v in data.items() if v})
    return path


def _write(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(dict(data), f, indent=2, sort_keys=True)
        f.write("\n")
    os.chmod(tmp, 0o600)  # an older file of the same name may have had wider rights
    os.replace(tmp, path)


# --- what a given identity token was traded for ------------------------------------------------------------------
SPARE_S = 120.0  # a kept token is used while it lasts this much longer


def _traded_path(env: Mapping[str, str]) -> Path:
    return config_path(env).with_name("traded.json")


def traded_key(url: str, account: str, org: str | None, identity: str) -> str:
    """Which trade it was: a hash, as the file never holds the identity token."""
    return hashlib.sha256("\0".join((url, account, org or "", identity)).encode()).hexdigest()


def load_traded(env: Mapping[str, str], key: str) -> tuple[str, float] | None:
    """The token kept for this trade and when it ends (unix time); None: none that still lasts."""
    try:
        data = json.loads(_traded_path(env).read_text())
        if data["key"] == key and float(data["ends"]) > time.time() + SPARE_S:
            return str(data["token"]), float(data["ends"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def traded_ended(env: Mapping[str, str], key: str) -> bool:
    """Whether this trade's token was kept here and has ended (or is about to)."""
    try:
        data = json.loads(_traded_path(env).read_text())
        return data["key"] == key and float(data["ends"]) <= time.time() + SPARE_S
    except (OSError, ValueError, KeyError, TypeError):
        return False


def save_traded(env: Mapping[str, str], key: str, token: str, ends: float) -> None:
    """Keep the last trade's token, readable by its owner only. A home that cannot be written keeps none."""
    try:
        _write(_traded_path(env), {"key": key, "token": token, "ends": ends})
    except OSError:
        pass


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
