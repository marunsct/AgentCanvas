"""Azure DevOps Services and Azure DevOps Server (DEV-8), through the Git REST API (api-version 7.0).

A repository is organisation/project/repository on dev.azure.com, or collection/project/repository on a server. A
push is one call to the Pushes API: one commit with every change (add, edit, delete) and the branch's ref moved from
the tip it had when read, so a push that raced someone else's is refused, not merged over it. Azure DevOps lists
each file's Git object id, so files whose content is already there are left out and a push that changes nothing makes
no commit. A pull request's description holds at most 4000 characters.

The token (AZURE_DEVOPS_TOKEN by default) is a personal access token with Code: Read & write, sent as basic
authentication; a Microsoft Entra access token (a JWT) is sent as a bearer token.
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

WEB = "https://dev.azure.com"
VERSION = "7.0"
NO_COMMIT = "0" * 40


def _heads(branch: str) -> str:
    return f"refs/heads/{branch}"


class Azure(HttpHost):
    needs = "Code: Read & write"
    max_body = 4000

    def __init__(
        self, remote: Remote, token: str, transport: httpx.AsyncBaseTransport | None = None, public_only: bool = False
    ):
        org, project, repo = remote.repo.split("/")
        self.web = remote.host or WEB
        self.site = "/".join(quote(p, safe="") for p in (org, project))
        self.base = f"/{self.site}/_apis/git/repositories/{quote(repo, safe='')}"
        self.repo_name = repo
        auth: httpx.Auth | None = None
        headers: dict[str, str] = {}
        if token.count(".") == 2 and token.startswith("eyJ"):  # an Entra access token
            headers["Authorization"] = f"Bearer {token}"
        else:
            auth = httpx.BasicAuth("", token)
        super().__init__(remote, http_client(self.web, headers, transport, public_only, auth=auth))

    async def az(self, method: str, path: str, *, params: dict[str, Any] | None = None, **kw: Any) -> Any:
        return await self.call(method, f"{self.base}{path}", params={"api-version": VERSION, **(params or {})}, **kw)

    async def default_branch(self) -> str:
        found = await self.az("GET", "")
        ref = str(found.get("defaultBranch") or "")
        if not ref.startswith("refs/heads/"):
            raise GitHostError(f"{self.remote.repo} has no commits yet; add a first commit (a README) and push again")
        return ref.removeprefix("refs/heads/")

    async def tip(self, branch: str) -> str | None:
        found = await self.az("GET", "/refs", params={"filter": f"heads/{branch}"})
        exact = [r for r in found.get("value", []) if r.get("name") == _heads(branch)]  # the filter is a prefix
        return str(exact[0]["objectId"]) if exact else None

    def _at(self, ref: str) -> dict[str, str]:
        return {"versionDescriptor.version": ref, "versionDescriptor.versionType": "branch"}

    async def read_file(self, path: str, ref: str) -> bytes | None:
        params = {"path": f"/{path}", "$format": "octetStream", **self._at(ref)}
        data: bytes | None = await self.az("GET", "/items", params=params, missing=True, raw=True)
        return data

    async def listing(self, ref: str, folder: str) -> dict[str, str]:
        """path -> blob id of every file under `folder` at `ref` (the whole repository for "")."""
        params = {"scopePath": f"/{folder}", "recursionLevel": "Full", **self._at(ref)}
        found = await self.az("GET", "/items", params=params, missing=True)
        items = (found or {}).get("value", [])
        if len(items) > MAX_LISTED:
            raise GitHostError(f"{self.remote.repo} is too large to compare its files; push to a smaller folder")
        return {i["path"].lstrip("/"): i["objectId"] for i in items if i.get("gitObjectType") == "blob"}

    async def file_ids(self, ref: str, paths: Iterable[str]) -> dict[str, str]:
        out = {}
        for path in paths:
            found = await self.az("GET", "/items", params={"path": f"/{path}", **self._at(ref)}, missing=True)
            if found and found.get("gitObjectType") == "blob":
                out[path] = str(found["objectId"])
        return out

    async def push(
        self, files: dict[str, bytes], *, branch: str, folder: str, message: str,
        root_files: dict[str, bytes] | None = None, delete: Iterable[str] = (), skip_unchanged: bool = False,
    ) -> Pushed:  # fmt: skip
        check("azure", self.remote.repo, branch, folder)
        limit(files, root_files)
        head = await self.tip(branch)
        created = head is None
        start = await self.default_branch() if created else branch
        if created and (head := await self.tip(start)) is None:
            raise GitHostError(f"{self.remote.repo} has no commits yet; add a first commit (a README) and push again")
        assert head is not None
        wanted = wanted_paths(files, folder, root_files)
        there = await self.listing(start, folder)
        outside = [p for p in (root_files or {}) if folder and not p.startswith(f"{folder}/")]
        there.update(await self.file_ids(start, outside))
        create, update, gone = changes(wanted, there, {f"{folder}/{p}" if folder else p for p in delete})
        if not (create or update or gone):  # no empty commit: a new branch starts at the default branch's tip
            if created:
                new = {"name": _heads(branch), "oldObjectId": NO_COMMIT, "newObjectId": head}
                await self.az("POST", "/refs", json=[new])
            return Pushed(commit=head, url=self.tree_url(branch, folder), branch=branch, created_branch=created,
                          files=len(files), changed=False)  # fmt: skip

        def content(path: str) -> dict[str, str]:
            return {"content": base64.b64encode(wanted[path]).decode(), "contentType": "base64encoded"}

        made = [{"changeType": "add", "item": {"path": f"/{p}"}, "newContent": content(p)} for p in create]
        made += [{"changeType": "edit", "item": {"path": f"/{p}"}, "newContent": content(p)} for p in update]
        made += [{"changeType": "delete", "item": {"path": f"/{p}"}} for p in gone]
        # `oldObjectId` is the commit the push builds on: the branch's tip, or for a new branch the commit it starts
        # from (zeros are for a repository's first commit). Pushes - Create, "Update a file in a new branch".
        ref = {"name": _heads(branch), "oldObjectId": head}
        body = {"refUpdates": [ref], "commits": [{"comment": message, "changes": made}]}
        done = await self.az("POST", "/pushes", json=body)
        commit = str(((done.get("commits") or [{}])[0]).get("commitId") or "")
        return Pushed(commit=commit, url=self.tree_url(branch, folder), branch=branch, created_branch=created,
                      files=len(files))  # fmt: skip

    def repo_url(self) -> str:
        return f"{self.web}/{self.site}/_git/{quote(self.repo_name, safe='')}"

    def tree_url(self, branch: str, folder: str) -> str:
        return f"{self.repo_url()}?path=/{quote(folder, safe='/')}&version=GB{quote(branch, safe='/')}"

    async def open_pull_request(self, *, branch: str, base: str, title: str, body: str) -> PullRequest | None:
        """The active pull request from `branch` into `base`, updated, or a new one; None when the branch has no
        commit `base` lacks."""
        check("azure", self.remote.repo, branch, "")
        criteria = {"searchCriteria.sourceRefName": _heads(branch), "searchCriteria.targetRefName": _heads(base),
                    "searchCriteria.status": "active"}  # fmt: skip
        found = (await self.az("GET", "/pullrequests", params=criteria)).get("value") or []
        if found:
            number = int(found[0]["pullRequestId"])
            await self.az("PATCH", f"/pullrequests/{number}", json={"title": title, "description": body})
            return PullRequest(number=number, url=f"{self.repo_url()}/pullrequest/{number}", created=False)
        diff = await self.az("GET", "/diffs/commits", params={
            "baseVersion": base, "baseVersionType": "branch", "targetVersion": branch, "targetVersionType": "branch",
            "$top": "1",
        })  # fmt: skip
        if not diff.get("aheadCount") or not diff.get("changes"):
            return None
        made = {"sourceRefName": _heads(branch), "targetRefName": _heads(base), "title": title, "description": body}
        done = await self.az("POST", "/pullrequests", json=made)
        number = int(done["pullRequestId"])
        return PullRequest(number=number, url=f"{self.repo_url()}/pullrequest/{number}", created=True)
