"""Bitbucket Cloud (DEV-8), through the REST API 2.0. Bitbucket Data Center has another API and is not supported.

A push is one form post to `/src`, which writes every file of the commit (and removes those named in `files`) in one
commit on the branch, created from `parents` when it is new. `parents` is the branch's tip as read: if someone pushed
meanwhile, Bitbucket refuses instead of overwriting. Bitbucket lists no Git object ids, so a push that may change
nothing compares sizes and then contents, stopping at the first difference.

The token (BITBUCKET_TOKEN by default) is a repository, project or workspace access token, sent as a bearer token,
with Repositories: write and Pull requests: write. A value of the form `user:secret` (an Atlassian account email and
API token, or a user name and app password) is sent as basic authentication instead.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

import httpx

from agentcanvas.services.git_hosts.base import (
    MAX_LISTED,
    GitHostError,
    HttpHost,
    PullRequest,
    Pushed,
    Remote,
    check,
    http_client,
    limit,
    wanted_paths,
)

API = "https://api.bitbucket.org/2.0"
WEB = "https://bitbucket.org"
MAX_PAGES = 100


class Bitbucket(HttpHost):
    needs = "Repositories: write and Pull requests: write"
    max_body = 30_000

    def __init__(
        self, remote: Remote, token: str, transport: httpx.AsyncBaseTransport | None = None, public_only: bool = False
    ):
        self.base = f"/repositories/{remote.repo}"
        auth: httpx.Auth | None = None
        headers: dict[str, str] = {}
        if ":" in token:
            user, _, secret = token.partition(":")
            auth = httpx.BasicAuth(user, secret)
        else:
            headers["Authorization"] = f"Bearer {token}"
        super().__init__(remote, http_client(API, headers, transport, public_only, auth=auth))

    async def default_branch(self) -> str:
        found = await self.call("GET", self.base)
        name = (found.get("mainbranch") or {}).get("name")
        if not name:
            raise GitHostError(f"{self.remote.repo} has no commits yet; add a first commit (a README) and push again")
        return str(name)

    async def tip(self, branch: str) -> str | None:
        found = await self.call("GET", f"{self.base}/refs/branches/{quote(branch, safe='')}", missing=True)
        return str(found["target"]["hash"]) if found else None

    async def read_file(self, path: str, ref: str) -> bytes | None:
        commit = await self.tip(ref) if not re.fullmatch(r"[0-9a-f]{40}", ref) else ref
        if commit is None:
            return None
        data: bytes | None = await self.call("GET", f"{self.base}/src/{commit}/{quote(path, safe='/')}",
                                             missing=True, raw=True)  # fmt: skip
        return data

    async def listing(self, commit: str, folder: str) -> dict[str, int]:
        """path -> size of every file under `folder` at `commit`."""
        out: dict[str, int] = {}
        url: str | None = f"{self.base}/src/{commit}/{quote(folder, safe='/')}{'/' if folder else ''}"
        params: dict[str, Any] | None = {"max_depth": 50, "pagelen": 100}
        for _ in range(MAX_PAGES):
            if url is None:
                return out
            r = await self.request("GET", url, params=params)
            if r.status_code == 404:
                return out
            if r.status_code != 200:
                self.refuse(r)
            page = r.json()
            files = [e for e in page.get("values", []) if e.get("type") == "commit_file"]
            out.update({e["path"]: int(e.get("size", -1)) for e in files})
            url, params = self.same_host(page.get("next")), None
            if len(out) > MAX_LISTED:
                break
        raise GitHostError(f"{self.remote.repo} is too large to compare its files; push to a smaller folder")

    def same_host(self, url: Any) -> str | None:
        """A `next` page link, only when it is Bitbucket's API (a link elsewhere would carry the token there)."""
        if isinstance(url, str) and url.startswith(f"{API}/"):
            return url.removeprefix(API)
        return None

    async def unchanged(self, commit: str, wanted: dict[str, bytes], sizes: dict[str, int], gone: list[str]) -> bool:
        if gone or any(sizes.get(p) != len(d) for p, d in wanted.items()):
            return False
        for path, data in sorted(wanted.items()):  # same sizes: compare what is there, until one differs
            if await self.read_file(path, commit) != data:
                return False
        return True

    async def push(
        self, files: dict[str, bytes], *, branch: str, folder: str, message: str,
        root_files: dict[str, bytes] | None = None, delete: Iterable[str] = (), skip_unchanged: bool = False,
    ) -> Pushed:  # fmt: skip
        check("bitbucket", self.remote.repo, branch, folder)
        limit(files, root_files)
        head = await self.tip(branch)
        created = head is None
        if created and (head := await self.tip(await self.default_branch())) is None:
            raise GitHostError(f"{self.remote.repo} has no commits yet; add a first commit (a README) and push again")
        assert head is not None
        wanted = wanted_paths(files, folder, root_files)
        sizes = await self.listing(head, folder)
        for path in root_files or {}:
            if folder and not path.startswith(f"{folder}/"):
                found = await self.read_file(path, head)
                if found is not None:
                    sizes[path] = len(found)
        gone = sorted(({f"{folder}/{p}" if folder else p for p in delete} - set(wanted)) & set(sizes))
        if skip_unchanged and not created and await self.unchanged(head, wanted, sizes, gone):
            return Pushed(commit=head, url=self.tree_url(branch, folder), branch=branch, created_branch=False,
                          files=len(files), changed=False)  # fmt: skip
        form: list[tuple[str, Any]] = [("message", (None, message.encode())), ("branch", (None, branch.encode())),
                                       ("parents", (None, head.encode()))]  # fmt: skip
        form += [(f"/{path}", (path.rsplit("/", 1)[-1], data)) for path, data in sorted(wanted.items())]
        form += [("files", (None, f"/{path}".encode())) for path in gone]
        r = await self.request("POST", f"{self.base}/src", files=form)
        if r.status_code != 201:
            self.refuse(r)
        commit = r.headers.get("location", "").rstrip("/").rsplit("/", 1)[-1]
        if not re.fullmatch(r"[0-9a-f]{7,64}", commit):
            commit = await self.tip(branch) or ""
        return Pushed(commit=commit, url=self.tree_url(branch, folder), branch=branch, created_branch=created,
                      files=len(files))  # fmt: skip

    def tree_url(self, branch: str, folder: str) -> str:
        return f"{WEB}/{self.remote.repo}/src/{branch}/{folder}".rstrip("/")

    async def open_pull_request(self, *, branch: str, base: str, title: str, body: str) -> PullRequest | None:
        """The open pull request from `branch` into `base`, updated, or a new one; None when Bitbucket sees nothing
        to pull (the branch holds what `base` does)."""
        check("bitbucket", self.remote.repo, branch, "")
        target = base.replace("\\", "\\\\").replace('"', '\\"')  # the host's own name, quoted for its query
        q = f'source.branch.name="{branch}" AND destination.branch.name="{target}" AND state="OPEN"'
        found = (await self.call("GET", f"{self.base}/pullrequests", params={"q": q})).get("values") or []
        if found:
            number = int(found[0]["id"])
            changed = {"title": title, "description": body}
            done = await self.call("PUT", f"{self.base}/pullrequests/{number}", json=changed)
            return PullRequest(number=number, url=str(done["links"]["html"]["href"]), created=False)
        made = {"title": title, "description": body, "source": {"branch": {"name": branch}},
                "destination": {"branch": {"name": base}}}  # fmt: skip
        try:
            done = await self.call("POST", f"{self.base}/pullrequests", json=made)
        except GitHostError as exc:
            if "no changes" in str(exc).lower():
                return None
            raise
        return PullRequest(number=int(done["id"]), url=str(done["links"]["html"]["href"]), created=True)
