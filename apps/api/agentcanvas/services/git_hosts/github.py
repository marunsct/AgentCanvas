"""GitHub and GitHub Enterprise Server (S31, G-14).

The export's files are written under a folder of the repository with GitHub's Git Data API (blobs, a tree on top of
the branch's tree, a commit, then the branch moved to it, never forced), so the push is a single commit that changes
only that folder. A branch that does not exist yet is created from the repository's default branch, ready for a pull
request. The token is a project secret (GITHUB_TOKEN by default) or a GitHub App's installation token
(git_hosts/github_app.py); a fine-grained token with Contents read and write on the repository is enough to push.
"""

from __future__ import annotations

import base64
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

import httpx

from agentcanvas.services.git_hosts.base import (
    GitHostError,
    HttpHost,
    PullRequest,
    Pushed,
    Remote,
    check,
    explain,
    http_client,
    limit,
    wanted_paths,
)

API = "https://api.github.com"
WEB = "https://github.com"


class GitHubError(GitHostError):
    """GitHub refused the push (the message says what to fix)."""


def api_url(host: str) -> str:
    """The REST API of github.com, or of a GitHub Enterprise Server at `host`."""
    return f"{host}/api/v3" if host else API


def web_url(host: str) -> str:
    return host or WEB


class GitHub(HttpHost):
    needs = "Contents read and write on that repository"
    error = GitHubError
    max_body = 60_000  # GitHub takes 65536 characters in a pull request description

    def __init__(
        self, remote: Remote, token: str, transport: httpx.AsyncBaseTransport | None = None,
        public_only: bool = False, api: str | None = None,
    ):  # fmt: skip
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28"}  # fmt: skip
        super().__init__(remote, http_client(api or api_url(remote.host), headers, transport, public_only))

    async def gh(
        self, method: str, path: str, json: Any = None, ok: tuple[int, ...] = (200, 201), missing: bool = False,
        params: dict[str, str] | None = None, accept: str | None = None,
    ) -> Any:  # fmt: skip
        """The answer of `/repos/<repo><path>`: JSON (or the body's bytes when `accept` asks for raw content)."""
        url, headers = f"/repos/{self.remote.repo}{path}", {"Accept": accept} if accept else None
        r = await self.request(method, url, json=json, params=params, headers=headers)
        if r.status_code in ok:
            return r.content if accept else r.json()
        if r.status_code == 404 and missing:
            return None
        raise GitHubError(explain(self.remote, r, self.needs))

    async def default_branch(self) -> str:
        return str((await self.gh("GET", ""))["default_branch"])

    async def read_file(self, path: str, ref: str) -> bytes | None:
        """A file at a branch, tag or commit; None when the file (or the branch) is not there."""
        return await self.gh("GET", f"/contents/{quote(path, safe='/')}", params={"ref": ref}, missing=True,
                             accept="application/vnd.github.raw+json")  # fmt: skip

    async def push(
        self, files: dict[str, bytes], *, branch: str, folder: str, message: str,
        root_files: dict[str, bytes] | None = None, delete: Iterable[str] = (), skip_unchanged: bool = False,
    ) -> Pushed:  # fmt: skip
        """One commit putting `files` under `folder` on `branch` (created from the default branch if new).

        `root_files` go at the repository's root (such as a CI file, which GitHub reads only from
        `.github/workflows`). `delete` names paths under `folder` to remove: files an earlier push wrote that this one
        no longer has, never "whatever else the folder holds", which at the repository's root is the whole
        repository. `skip_unchanged` makes no commit when the result would be the tree the branch already has."""
        repo = self.remote.repo
        check("github", repo, branch, folder)
        limit(files, root_files)
        ref = await self.gh("GET", f"/git/ref/heads/{branch}", missing=True)
        created = ref is None
        if created:
            default = await self.default_branch()
            base = await self.gh("GET", f"/git/ref/heads/{default}", missing=True)
            if base is None:
                raise GitHubError(f"{repo} has no commits yet; add a first commit (a README) and push again")
            parent = base["object"]["sha"]
        else:
            parent = ref["object"]["sha"]
        base_tree = (await self.gh("GET", f"/git/commits/{parent}"))["tree"]["sha"]
        wanted = wanted_paths(files, folder, root_files)
        tree: list[dict[str, Any]] = []
        for path, data in sorted(wanted.items()):
            content = base64.b64encode(data).decode()
            blob = await self.gh("POST", "/git/blobs", {"content": content, "encoding": "base64"})
            tree.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        gone = sorted({f"{folder}/{p}" if folder else p for p in delete} - set(wanted))
        if gone:  # only blobs that exist: deleting a path the tree lacks is an error at GitHub
            listing = await self.gh("GET", f"/git/trees/{base_tree}", params={"recursive": "1"})
            if listing.get("truncated"):
                raise GitHubError(f"{repo} is too large to compare its files; push again after removing them by hand")
            there = {e["path"] for e in listing["tree"] if e["type"] == "blob"}
            tree += [{"path": p, "mode": "100644", "type": "blob", "sha": None} for p in gone if p in there]
        new_tree = await self.gh("POST", "/git/trees", {"base_tree": base_tree, "tree": tree})
        if skip_unchanged and new_tree["sha"] == base_tree and not created:
            return Pushed(commit=parent, url=self.tree_url(branch, folder), branch=branch, created_branch=False,
                          files=len(files), changed=False)  # fmt: skip
        made = {"message": message, "tree": new_tree["sha"], "parents": [parent]}
        commit = await self.gh("POST", "/git/commits", made)
        if created:
            await self.gh("POST", "/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit["sha"]})
        else:
            await self.gh("PATCH", f"/git/refs/heads/{branch}", {"sha": commit["sha"], "force": False})
        return Pushed(commit=commit["sha"], url=self.tree_url(branch, folder), branch=branch, created_branch=created,
                      files=len(files))  # fmt: skip

    def tree_url(self, branch: str, folder: str) -> str:
        return f"{web_url(self.remote.host)}/{self.remote.repo}/tree/{branch}/{folder}".rstrip("/")

    async def open_pull_request(self, *, branch: str, base: str, title: str, body: str) -> PullRequest | None:
        """The open pull request from `branch` into `base`: its title and description are updated, or one is opened.
        None when GitHub sees nothing to compare (the branch holds what `base` does)."""
        check("github", self.remote.repo, branch, "")
        owner = self.remote.repo.split("/", 1)[0]
        found = await self.gh("GET", "/pulls", params={"head": f"{owner}:{branch}", "base": base, "state": "open"})
        if found:
            number = found[0]["number"]
            done = await self.gh("PATCH", f"/pulls/{number}", {"title": title, "body": body})
            return PullRequest(number=number, url=done["html_url"], created=False)
        try:
            done = await self.gh("POST", "/pulls", {"title": title, "head": branch, "base": base, "body": body})
        except GitHubError as exc:
            if "No commits between" in str(exc):
                return None
            raise
        return PullRequest(number=done["number"], url=done["html_url"], created=True)
