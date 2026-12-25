"""GitLab.com and GitLab self-managed (DEV-8), through the REST API v4.

A push is one call to the Commits API, which takes every file of the commit at once (create, update or delete each),
so it is one commit as on GitHub. Which files to create or update comes from the folder's listing: GitLab lists
each file's Git object id, so files whose content is already there are left out, and a push that changes nothing
makes no commit. Merge requests stand in for pull requests. The token (GITLAB_TOKEN by default) is a personal,
project or group access token with the `api` scope and at least the Developer role.
"""

from __future__ import annotations

import base64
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
    changes,
    check,
    http_client,
    limit,
    wanted_paths,
)

WEB = "https://gitlab.com"
PAGE = 100


class GitLab(HttpHost):
    needs = "the api scope and at least the Developer role on that project"
    max_body = 60_000  # GitLab takes a million characters; the description stays the size GitHub's is

    def __init__(
        self, remote: Remote, token: str, transport: httpx.AsyncBaseTransport | None = None, public_only: bool = False
    ):
        web = remote.host or WEB
        self.web = web
        self.project = f"/projects/{quote(remote.repo, safe='')}"
        super().__init__(remote, http_client(f"{web}/api/v4", {"PRIVATE-TOKEN": token}, transport, public_only))

    async def default_branch(self) -> str:
        found = await self.call("GET", self.project)
        if not found.get("default_branch"):
            raise GitHostError(f"{self.remote.repo} has no commits yet; add a first commit (a README) and push again")
        return str(found["default_branch"])

    async def read_file(self, path: str, ref: str) -> bytes | None:
        url = f"{self.project}/repository/files/{quote(path, safe='')}/raw"
        data: bytes | None = await self.call("GET", url, params={"ref": ref}, missing=True, raw=True)
        return data

    async def tip(self, branch: str) -> str | None:
        found = await self.call("GET", f"{self.project}/repository/branches/{quote(branch, safe='')}", missing=True)
        return str(found["commit"]["id"]) if found else None

    async def listing(self, ref: str, folder: str) -> dict[str, str]:
        """path -> blob id of every file under `folder` at `ref` (the whole repository for "")."""
        out: dict[str, str] = {}
        page = 1
        while True:
            params: dict[str, Any] = {"ref": ref, "recursive": "true", "per_page": PAGE, "page": page}
            if folder:
                params["path"] = folder
            r = await self.request("GET", f"{self.project}/repository/tree", params=params)
            if r.status_code == 404:  # the folder (or the ref) is not there yet
                return out
            if r.status_code != 200:
                self.refuse(r)
            out.update({e["path"]: e["id"] for e in r.json() if e.get("type") == "blob"})
            following = r.headers.get("x-next-page", "")
            if not following.isdigit() or int(following) <= page:
                return out
            if len(out) > MAX_LISTED:
                raise GitHostError(f"{self.remote.repo} is too large to compare its files; push to a smaller folder")
            page = int(following)

    async def file_ids(self, ref: str, paths: Iterable[str]) -> dict[str, str]:
        out = {}
        for path in paths:
            url = f"{self.project}/repository/files/{quote(path, safe='')}"
            found = await self.call("GET", url, params={"ref": ref}, missing=True)
            if found:
                out[path] = str(found["blob_id"])
        return out

    async def push(
        self, files: dict[str, bytes], *, branch: str, folder: str, message: str,
        root_files: dict[str, bytes] | None = None, delete: Iterable[str] = (), skip_unchanged: bool = False,
    ) -> Pushed:  # fmt: skip
        check("gitlab", self.remote.repo, branch, folder)
        limit(files, root_files)
        head = await self.tip(branch)
        created = head is None
        default = await self.default_branch() if created else branch
        if created and (head := await self.tip(default)) is None:
            raise GitHostError(f"{self.remote.repo} has no commits yet; add a first commit (a README) and push again")
        assert head is not None
        wanted = wanted_paths(files, folder, root_files)
        there = await self.listing(default, folder)
        outside = [p for p in (root_files or {}) if folder and not p.startswith(f"{folder}/")]
        there.update(await self.file_ids(default, outside))
        create, update, gone = changes(wanted, there, {f"{folder}/{p}" if folder else p for p in delete})
        if not (create or update or gone):  # GitLab makes no empty commit: nothing to write is no commit
            if created:  # the default branch already holds the export: the branch starts there
                start = {"branch": branch, "ref": default}
                await self.call("POST", f"{self.project}/repository/branches", params=start)
            return Pushed(commit=head, url=self.tree_url(branch, folder), branch=branch, created_branch=created,
                          files=len(files), changed=False)  # fmt: skip
        actions: list[dict[str, Any]] = [
            {"action": kind, "file_path": p, "encoding": "base64", "content": base64.b64encode(wanted[p]).decode()}
            for kind, paths in (("create", create), ("update", update)) for p in paths
        ]  # fmt: skip
        actions += [{"action": "delete", "file_path": p} for p in gone]
        body: dict[str, Any] = {"branch": branch, "commit_message": message, "actions": actions}
        if created:
            body["start_branch"] = default
        commit = await self.call("POST", f"{self.project}/repository/commits", json=body)
        return Pushed(commit=str(commit["id"]), url=self.tree_url(branch, folder), branch=branch,
                      created_branch=created, files=len(files))  # fmt: skip

    def tree_url(self, branch: str, folder: str) -> str:
        return f"{self.web}/{self.remote.repo}/-/tree/{branch}/{folder}".rstrip("/")

    async def open_pull_request(self, *, branch: str, base: str, title: str, body: str) -> PullRequest | None:
        """The open merge request from `branch` into `base`, updated, or a new one; None when there is nothing to
        merge (the branch holds what `base` does)."""
        check("gitlab", self.remote.repo, branch, "")
        mrs = f"{self.project}/merge_requests"
        found = await self.call("GET", mrs, params={"state": "opened", "source_branch": branch, "target_branch": base})
        if found:
            iid = found[0]["iid"]
            done = await self.call("PUT", f"{mrs}/{iid}", json={"title": title, "description": body})
            return PullRequest(number=int(iid), url=str(done["web_url"]), created=False)
        compared = await self.call("GET", f"{self.project}/repository/compare", params={"from": base, "to": branch})
        if not compared.get("diffs"):
            return None
        made = {"source_branch": branch, "target_branch": base, "title": title, "description": body}
        done = await self.call("POST", mrs, json=made)
        return PullRequest(number=int(done["iid"]), url=str(done["web_url"]), created=True)
