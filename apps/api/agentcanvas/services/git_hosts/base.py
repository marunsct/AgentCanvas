"""What every Git host does for a push and a pull request (DEV-8), and the checks shared by all of them.

A `Remote` names a repository on a provider (GitHub, GitLab, Bitbucket Cloud, Azure DevOps), on the provider's own
cloud (`host` = "") or on a self-managed server (`host` = its https address: GitHub Enterprise Server, GitLab
self-managed, Azure DevOps Server). A `GitHost` is one repository's API for a token: the four things the Git round
trip needs (the default branch, a file at a ref, one commit that writes a folder, an open-or-updated pull request).

Hosts are reached with the pinned-address clients (adapters/langchain/pinned.py): public addresses only in the hosted
edition, anything but a link-local or cloud metadata address in the others (a self-managed GitLab is usually on the
company's network). No redirect is followed, so a token never goes to another address than the one named.
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal, NoReturn, Protocol
from urllib.parse import urlsplit

import httpx

from agentcanvas.errors import InvalidInput
from agentcanvas.security.addresses import is_metadata, is_public, parse

Provider = Literal["github", "gitlab", "bitbucket", "azure"]
PROVIDERS: tuple[Provider, ...] = ("github", "gitlab", "bitbucket", "azure")
LABEL: dict[str, str] = {"github": "GitHub", "gitlab": "GitLab", "bitbucket": "Bitbucket", "azure": "Azure DevOps"}
# the project secret a link uses when it names none
DEFAULT_SECRET: dict[str, str] = {
    "github": "GITHUB_TOKEN", "gitlab": "GITLAB_TOKEN", "bitbucket": "BITBUCKET_TOKEN", "azure": "AZURE_DEVOPS_TOKEN",
}  # fmt: skip
SELF_MANAGED: dict[str, bool] = {"github": True, "gitlab": True, "bitbucket": False, "azure": True}

_PART = r"[A-Za-z0-9_.-]+"
_AZURE_PART = r"[A-Za-z0-9_.-](?:[A-Za-z0-9_. -]*[A-Za-z0-9_.-])?"  # Azure project and repository names hold spaces
REPO: dict[str, re.Pattern[str]] = {
    "github": re.compile(rf"^{_PART}/{_PART}$"),
    "gitlab": re.compile(rf"^{_PART}(/{_PART}){{1,19}}$"),  # group/subgroup/…/project
    "bitbucket": re.compile(rf"^{_PART}/{_PART}$"),  # workspace/repository
    "azure": re.compile(rf"^{_PART}/{_AZURE_PART}/{_AZURE_PART}$"),  # organisation (or collection)/project/repository
}
REPO_HINT: dict[str, str] = {
    "github": "owner/name, e.g. acme/agents",
    "gitlab": "group/project (subgroups too), e.g. acme/platform/agents",
    "bitbucket": "workspace/repository, e.g. acme/agents",
    "azure": "organisation/project/repository, e.g. acme/Platform/agents",
}
BRANCH = re.compile(r"^(?!/)(?!.*\.\.)(?!.*//)(?!.*@\{)[A-Za-z0-9._/-]+(?<!/)(?<!\.lock)$")
FOLDER = re.compile(r"^[A-Za-z0-9._ -]+(/[A-Za-z0-9._ -]+)*$")
MAX_FILES = 500
MAX_LISTED = 10_000  # entries a folder listing may have before the push gives up comparing


class GitHostError(InvalidInput):
    """The Git host refused (the message says what to fix; never a token)."""


@dataclass
class Pushed:
    commit: str
    url: str
    branch: str
    created_branch: bool
    files: int
    changed: bool = True  # False: `skip_unchanged` found nothing to commit


@dataclass
class PullRequest:
    number: int
    url: str
    created: bool  # opened by this call (False: an open one was updated)


@dataclass(frozen=True)
class Remote:
    provider: Provider
    repo: str
    host: str = ""  # "" = the provider's cloud; else a self-managed server's https address (normalised)

    @property
    def label(self) -> str:
        return LABEL[self.provider]


class GitHost(Protocol):
    remote: Remote
    max_body: int  # the longest pull request description the host takes

    async def default_branch(self) -> str: ...

    async def read_file(self, path: str, ref: str) -> bytes | None: ...

    async def push(
        self, files: dict[str, bytes], *, branch: str, folder: str, message: str,
        root_files: dict[str, bytes] | None = None, delete: Iterable[str] = (), skip_unchanged: bool = False,
    ) -> Pushed: ...  # fmt: skip

    async def open_pull_request(self, *, branch: str, base: str, title: str, body: str) -> PullRequest | None: ...

    async def aclose(self) -> None: ...


def files_of(zip_bytes: bytes) -> dict[str, bytes]:
    """The export's files by path, without the zip's single top-level folder."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        tops = {n.split("/", 1)[0] for n in names}
        strip = len(tops) == 1 and all("/" in n for n in names)
        return {(n.split("/", 1)[1] if strip else n): z.read(n) for n in names}


def check(provider: str, repo: str, branch: str, folder: str) -> None:
    if provider not in REPO:
        raise InvalidInput(f"the Git host is one of {', '.join(PROVIDERS)}")
    if not REPO[provider].match(repo) or any(p in (".", "..") for p in repo.split("/")):
        raise InvalidInput(f"the repository is {REPO_HINT[provider]}")
    if not BRANCH.match(branch):
        raise InvalidInput(f"'{branch}' is not a valid branch name")
    if folder and (not FOLDER.match(folder) or any(p in (".", "..", ".git") for p in folder.split("/"))):
        raise InvalidInput(f"'{folder}' is not a valid folder (letters, digits, . _ - and / between parts)")


def normalise_host(provider: str, host: str, *, public_only: bool) -> str:
    """A self-managed server's address as a link keeps it ("" for the provider's cloud): https, a host name or
    address and maybe a port and a path (GitLab under /gitlab), nothing else. An address that is never reachable from
    here (cloud metadata; in the hosted edition any private one) is refused now; a name is checked again, at every
    connection, by the pinned client."""
    host = host.strip().rstrip("/")
    if not host:
        return ""
    if not SELF_MANAGED.get(provider, False):
        raise InvalidInput(f"{LABEL.get(provider, provider)} is reached at its cloud only (no self-managed server)")
    try:
        parts = urlsplit(host)
        port = parts.port
    except ValueError as exc:
        raise InvalidInput(f"'{host[:100]}' is not an address: {exc}") from exc
    if parts.scheme != "https":
        raise InvalidInput("a self-managed Git server is reached over https (the token travels with every call)")
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or "@" in parts.netloc:
        raise InvalidInput("a Git server's address is https://host[:port][/path], with no user name, query or #")
    if not re.fullmatch(r"(/[A-Za-z0-9._~-]+)*", parts.path):
        raise InvalidInput("a Git server's address path holds letters, digits and . _ ~ - between slashes")
    name = parts.hostname.lower()
    try:
        ip = parse(name)
    except ValueError:
        ip = None
    if ip is not None and is_metadata(ip):
        raise InvalidInput("a link-local or cloud metadata address is not a Git server")
    if public_only and ((ip is not None and not is_public(ip)) or name == "localhost" or name.endswith(".localhost")):
        raise InvalidInput("on this server a Git server must be at a public address")
    netloc = f"[{name}]" if ip is not None and ip.version == 6 else name
    return f"https://{netloc}{f':{port}' if port and port != 443 else ''}{parts.path}"


def blob_sha(data: bytes) -> str:
    """The Git object id of a file holding `data` (what GitLab and Azure DevOps list for each file).
    Git defines it as SHA-1: it names a file to compare, and protects nothing."""
    # nosemgrep: insecure-hash-algorithm-sha1
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def http_client(
    base_url: str, headers: dict[str, str], transport: httpx.AsyncBaseTransport | None, public_only: bool,
    auth: httpx.Auth | None = None,
) -> httpx.AsyncClient:  # fmt: skip
    """The client for one host: `transport` is a test's mock (never a real host); otherwise the pinned client."""
    headers = {"User-Agent": "AgentCanvas", **headers}
    if transport is not None:
        return httpx.AsyncClient(base_url=base_url, headers=headers, transport=transport, timeout=30, auth=auth)
    from agentcanvas.adapters.langchain.pinned import no_metadata_async_client, public_async_client

    make = public_async_client if public_only else no_metadata_async_client
    client: httpx.AsyncClient = make(base_url=base_url, headers=headers, timeout=30, follow_redirects=False, auth=auth)
    return client


def detail_of(r: httpx.Response) -> str:
    """The host's own words for a refusal, short (hosts put them in different places)."""
    try:
        body: Any = r.json()
    except ValueError:
        return " ".join(r.text[:200].split())
    if isinstance(body, dict):
        for key in ("message", "error", "error_description"):
            value = body.get(key)
            if isinstance(value, dict):
                value = value.get("message")
            if isinstance(value, list):
                value = "; ".join(str(v) for v in value[:3])
            if value:
                return " ".join(str(value).split())[:300]
    return ""


def explain(remote: Remote, r: httpx.Response, needs: str) -> str:
    """What a refusal means and what to do, from its status."""
    host, detail = remote.label, detail_of(r)
    if r.status_code in (401, 203) or 300 <= r.status_code < 400:  # Azure DevOps: 203 or a redirect to its sign-in
        return f"{host} did not accept the token; check the project secret holding it"
    if r.status_code in (403, 404):
        return f"{host} refused access to {remote.repo} ({r.status_code}: {detail}); the token needs {needs}"
    if r.status_code in (400, 409, 412, 422):
        return f"{host} rejected the push: {detail} (if the branch moved meanwhile, push again)"
    return f"{host} answered {r.status_code}: {detail}"


class HttpHost:
    """The shared part of a host: one HTTP client and a `call` that turns refusals into GitHostError."""

    remote: Remote
    needs = "read and write access to the repository"
    error = GitHostError
    max_body = 60_000

    def __init__(self, remote: Remote, http: httpx.AsyncClient):
        self.remote = remote
        self.http = http

    async def __aenter__(self) -> Any:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self.http.aclose()

    async def request(self, method: str, url: str, **kw: Any) -> httpx.Response:
        try:
            return await self.http.request(method, url, **kw)
        except (httpx.HTTPError, OSError) as exc:  # OSError: the pinned client refused the address
            raise self.error(f"{self.remote.label} could not be reached: {type(exc).__name__}") from exc

    async def call(
        self, method: str, url: str, *, json: Any = None, ok: tuple[int, ...] = (200, 201), missing: bool = False,
        params: dict[str, Any] | None = None, raw: bool = False, headers: dict[str, str] | None = None, **kw: Any,
    ) -> Any:  # fmt: skip
        """JSON (or the body's bytes with `raw`); None for a 404 when `missing` says that is an answer."""
        r = await self.request(method, url, json=json, params=params, headers=headers, **kw)
        if r.status_code in ok:
            if raw:
                return r.content
            return r.json() if r.content else {}
        if r.status_code == 404 and missing:
            return None
        self.refuse(r)

    def refuse(self, r: httpx.Response) -> NoReturn:
        raise self.error(explain(self.remote, r, self.needs))


def changes(
    wanted: dict[str, bytes], there: dict[str, str], delete: Iterable[str]
) -> tuple[list[str], list[str], list[str]]:
    """(paths to create, to update, to delete) to turn the tree whose files are `there` (path -> blob id) into one
    holding `wanted`, removing the `delete` paths that exist; files whose content is already there are left out."""
    create = sorted(p for p in wanted if p not in there)
    update = sorted(p for p in wanted if p in there and there[p] != blob_sha(wanted[p]))
    gone = sorted({p for p in delete if p in there} - set(wanted))
    return create, update, gone


def wanted_paths(files: dict[str, bytes], folder: str, root_files: dict[str, bytes] | None) -> dict[str, bytes]:
    out = {f"{folder}/{path}" if folder else path: data for path, data in files.items()}
    out.update(root_files or {})
    return out


def limit(files: dict[str, bytes], root_files: dict[str, bytes] | None) -> None:
    if len(files) + len(root_files or {}) > MAX_FILES:
        raise InvalidInput(f"the export has {len(files)} files; at most {MAX_FILES} can be pushed at once")
