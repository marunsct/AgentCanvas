"""DEV-8 Git hosts: the Git round trip on GitLab, Bitbucket Cloud and Azure DevOps (cloud and self-managed), GitHub
Enterprise Server, a GitHub App instead of a token, and the address checks for self-managed servers.

Each host is a stateful fake behind httpx's mock transport, speaking the part of its REST API the push, the pull
request and the import use, and refusing what the real one refuses (a create of a file that exists, a push whose
parent is not the branch's tip): no request leaves the process, and tokens are checked never to come back out.
"""

from __future__ import annotations

import base64
import email
import email.policy
import hashlib
import json
import re
from typing import Any
from urllib.parse import parse_qs, unquote

import httpx
import jwt
import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from test_gitsync import FakeGitHub, greeting, save_version
from test_publish import make_greeter, set_greeting

from agentcanvas.db.models import GitLink
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow
from agentcanvas.services import git_hosts, gitsync
from agentcanvas.services.git_hosts import Remote, github_app
from agentcanvas.services.git_hosts.base import blob_sha, changes

TOKEN = "glpat-test-token-value-123"
BRANCH = "agentcanvas/greeter"
FOLDER = "agents/greeter"
IR = f"{FOLDER}/workflow.ir.json"


class FakeRepo:
    """One repository: commits holding whole file sets, branches pointing at them, pull requests between branches."""

    label = ""

    def __init__(self, status: int | None = None):
        self.commits: dict[str, dict[str, Any]] = {}
        self.branches: dict[str, str] = {}
        self.pulls: list[dict[str, Any]] = []
        self.calls: list[tuple[str, str]] = []
        self.auth: set[str] = set()
        self.status = status
        self.commit({"README.md": b"# agents\n"}, [], "init", "main")

    def commit(self, files: dict[str, bytes], parents: list[str], message: str, branch: str) -> str:
        sha = hashlib.sha1(f"{len(self.commits)}:{message}".encode()).hexdigest()
        self.commits[sha] = {"files": dict(files), "parents": parents, "message": message}
        self.branches[branch] = sha
        return sha

    def files(self, branch: str) -> dict[str, bytes]:
        return dict(self.commits[self.branches[branch]]["files"])

    def edit(self, branch: str, path: str, data: bytes | None) -> None:
        files = self.files(branch)
        if data is None:
            files.pop(path)
        else:
            files[path] = data
        self.commit(files, [self.branches[branch]], f"edit {path}", branch)

    def merge(self, branch: str) -> None:
        self.branches["main"] = self.branches[branch]
        for pr in self.pulls:
            pr["state"] = "closed"

    def at(self, ref: str) -> dict[str, bytes] | None:
        sha = self.branches.get(ref) or (ref if ref in self.commits else None)
        return dict(self.commits[sha]["files"]) if sha else None

    def same(self, a: str, b: str) -> bool:
        return self.files(a) == self.files(b)

    def open_pull(self, source: str, target: str, title: str, body: str) -> dict[str, Any]:
        pr = {"number": len(self.pulls) + 1, "source": source, "target": target, "title": title, "body": body,
              "state": "open"}  # fmt: skip
        self.pulls.append(pr)
        return pr

    def found(self, source: str, target: str) -> list[dict[str, Any]]:
        return [p for p in self.pulls if (p["source"], p["target"], p["state"]) == (source, target, "open")]

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.raw_path.decode().split("?", 1)[0]
        self.calls.append((request.method, path))
        self.auth.add(request.headers.get("Authorization") or request.headers.get("PRIVATE-TOKEN", ""))
        if self.status:
            return httpx.Response(self.status, json={"message": "401 Unauthorized"})
        q = {k: v[0] for k, v in parse_qs(request.url.query.decode(), keep_blank_values=True).items()}
        return self.route(request, path, q)

    def route(self, request: httpx.Request, path: str, q: dict[str, str]) -> httpx.Response:
        raise NotImplementedError


class FakeGitLab(FakeRepo):
    """GitLab's REST API v4 for the project acme/platform/agents (a subgroup), at `root` (gitlab.com or a server)."""

    label = "GitLab"
    PROJECT = "acme%2Fplatform%2Fagents"

    def __init__(self, status: int | None = None, root: str = "/api/v4"):
        self.root = root
        super().__init__(status)

    def route(self, request: httpx.Request, path: str, q: dict[str, str]) -> httpx.Response:
        prefix = f"{self.root}/projects/{self.PROJECT}"
        assert path.startswith(prefix), path
        path, m = path.removeprefix(prefix), request.method
        body = json.loads(request.content) if request.content else {}
        if m == "GET" and path == "":
            return httpx.Response(200, json={"default_branch": "main"})
        if m == "GET" and path.startswith("/repository/branches/"):
            sha = self.branches.get(unquote(path.rsplit("/", 1)[1]))
            return httpx.Response(200, json={"commit": {"id": sha}}) if sha else httpx.Response(404, json={})
        if m == "POST" and path == "/repository/branches":
            self.branches[q["branch"]] = self.branches[q["ref"]]
            return httpx.Response(201, json={})
        if m == "GET" and path == "/repository/tree":
            files = self.at(q["ref"]) or {}
            under = q.get("path", "")
            listed = sorted(p for p in files if not under or p.startswith(f"{under}/"))
            if under and not listed:
                return httpx.Response(404, json={"message": "404 Tree Not Found"})
            size, page = int(q["per_page"]), int(q["page"])
            chunk = listed[(page - 1) * size : page * size]
            more = page * size < len(listed)
            entries = [{"path": p, "type": "blob", "id": blob_sha(files[p])} for p in chunk]
            return httpx.Response(200, json=entries, headers={"X-Next-Page": str(page + 1) if more else ""})
        if m == "GET" and path.startswith("/repository/files/"):
            name = unquote(path.removeprefix("/repository/files/").removesuffix("/raw"))
            data = (self.at(q["ref"]) or {}).get(name)
            if data is None:
                return httpx.Response(404, json={"message": "404 File Not Found"})
            return httpx.Response(200, content=data) if path.endswith("/raw") else httpx.Response(
                200, json={"blob_id": blob_sha(data)})  # fmt: skip
        if m == "POST" and path == "/repository/commits":
            start = self.branches.get(body["branch"]) or self.branches.get(body.get("start_branch", ""))
            if start is None:
                return httpx.Response(
                    400, json={"message": "You can only create or edit files when you are on a branch"}
                )
            files = dict(self.commits[start]["files"])
            for a in body["actions"]:
                exists = a["file_path"] in files
                if (a["action"] == "create") == exists:
                    return httpx.Response(
                        400,
                        json={"message": f"A file {a['file_path']} {'already exists' if exists else 'does not exist'}"},
                    )
                if a["action"] == "delete":
                    files.pop(a["file_path"])
                else:
                    files[a["file_path"]] = base64.b64decode(a["content"])
            sha = self.commit(files, [start], body["commit_message"], body["branch"])
            return httpx.Response(201, json={"id": sha})
        if m == "GET" and path == "/merge_requests":
            assert q["state"] == "opened"
            found = self.found(q["source_branch"], q["target_branch"])
            return httpx.Response(200, json=[{"iid": p["number"], "web_url": self.url(p)} for p in found])
        if m == "PUT" and path.startswith("/merge_requests/"):
            pr = self.pulls[int(path.rsplit("/", 1)[1]) - 1]
            pr.update(title=body["title"], body=body["description"])
            return httpx.Response(200, json={"iid": pr["number"], "web_url": self.url(pr)})
        if m == "GET" and path == "/repository/compare":
            return httpx.Response(200, json={"diffs": [] if self.same(q["from"], q["to"]) else [{"new_path": "x"}]})
        if m == "POST" and path == "/merge_requests":
            pr = self.open_pull(body["source_branch"], body["target_branch"], body["title"], body["description"])
            return httpx.Response(201, json={"iid": pr["number"], "web_url": self.url(pr)})
        return httpx.Response(500, json={"message": f"unexpected {m} {path}"})

    def url(self, pr: dict[str, Any]) -> str:
        return f"https://gitlab.com/acme/platform/agents/-/merge_requests/{pr['number']}"


class FakeBitbucket(FakeRepo):
    """Bitbucket Cloud's REST API 2.0 for acme/agents."""

    label = "Bitbucket"
    API = "https://api.bitbucket.org/2.0"

    def route(self, request: httpx.Request, path: str, q: dict[str, str]) -> httpx.Response:
        prefix = "/2.0/repositories/acme/agents"
        assert path.startswith(prefix), path
        path, m = path.removeprefix(prefix), request.method
        if m == "GET" and path == "":
            return httpx.Response(200, json={"mainbranch": {"name": "main"}})
        if m == "GET" and path.startswith("/refs/branches/"):
            sha = self.branches.get(unquote(path.removeprefix("/refs/branches/")))
            return httpx.Response(200, json={"target": {"hash": sha}}) if sha else httpx.Response(404, json={})
        if m == "GET" and path.startswith("/src/"):
            commit, _, name = path.removeprefix("/src/").partition("/")
            files = self.at(commit) or {}
            name = unquote(name)
            if name == "" or name.endswith("/"):  # a folder: its files, a page at a time
                under = name.rstrip("/")
                listed = sorted(p for p in files if not under or p.startswith(f"{under}/"))
                if under and not listed:
                    return httpx.Response(
                        404, json={"type": "error", "error": {"message": "No such file or directory"}}
                    )
                size, page = int(q.get("pagelen", 10)), int(q.get("page", 1))
                values = [{"type": "commit_file", "path": p, "size": len(files[p])}
                          for p in listed[(page - 1) * size : page * size]]  # fmt: skip
                out: dict[str, Any] = {"values": values}
                if page * size < len(listed):
                    out["next"] = (
                        f"{self.API}/repositories/acme/agents/src/{commit}/{name}?pagelen={size}&page={page + 1}"
                    )
                return httpx.Response(200, json=out)
            data = files.get(name)
            return httpx.Response(200, content=data) if data is not None else httpx.Response(404, json={})
        if m == "POST" and path == "/src":
            form = self.form(request)
            branch, parents = form.pop("branch").decode(), form.pop("parents").decode()
            message = form.pop("message").decode()
            tip = self.branches.get(branch)
            if tip is not None and tip != parents:
                return httpx.Response(409, json={"type": "error", "error": {"message": "the branch moved"}})
            files = dict(self.commits[parents]["files"])
            for name in form.pop("files", b"").decode().split("\n"):
                if name:
                    files.pop(name.lstrip("/"), None)
            files.update({k.lstrip("/"): v for k, v in form.items()})
            sha = self.commit(files, [parents], message, branch)
            return httpx.Response(201, headers={"Location": f"{self.API}/repositories/acme/agents/commit/{sha}"})
        if m == "GET" and path == "/pullrequests":
            src, dst = re.findall(r'branch\.name="([^"]*)"', q["q"])
            assert 'state="OPEN"' in q["q"]
            return httpx.Response(200, json={"values": [self.pr(p) for p in self.found(src, dst)]})
        body = json.loads(request.content) if request.content else {}
        if m == "PUT" and path.startswith("/pullrequests/"):
            pr = self.pulls[int(path.rsplit("/", 1)[1]) - 1]
            pr.update(title=body["title"], body=body["description"])
            return httpx.Response(200, json=self.pr(pr))
        if m == "POST" and path == "/pullrequests":
            src, dst = body["source"]["branch"]["name"], body["destination"]["branch"]["name"]
            if self.same(src, dst):
                return httpx.Response(
                    400, json={"type": "error", "error": {"message": "There are no changes to be pulled"}}
                )
            return httpx.Response(201, json=self.pr(self.open_pull(src, dst, body["title"], body["description"])))
        return httpx.Response(500, json={"message": f"unexpected {m} {path}"})

    @staticmethod
    def form(request: httpx.Request) -> dict[str, bytes]:
        """The multipart form's fields (a repeated `files` field joined by new lines)."""
        head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
        msg = email.message_from_bytes(head + request.content, policy=email.policy.HTTP)
        out: dict[str, bytes] = {}
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            data = part.get_payload(decode=True)
            out[name] = out[name] + b"\n" + data if name in out else data
        return out

    def pr(self, p: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": p["number"],
            "links": {"html": {"href": f"https://bitbucket.org/acme/agents/pull-requests/{p['number']}"}},
        }


class FakeAzure(FakeRepo):
    """Azure DevOps' Git REST API for acme/Platform Team/agents (a project name with a space)."""

    label = "Azure DevOps"
    ZERO = "0" * 40

    def __init__(self, status: int | None = None, root: str = "/acme/Platform%20Team"):
        self.root = root
        super().__init__(status)
        self.branches["mainline"] = self.branches["main"]  # the refs filter is a prefix: this one must not count

    def route(self, request: httpx.Request, path: str, q: dict[str, str]) -> httpx.Response:
        prefix = f"{self.root}/_apis/git/repositories/agents"
        assert path.startswith(prefix), path
        assert q.pop("api-version") == "7.0"
        path, m = path.removeprefix(prefix), request.method
        body = json.loads(request.content) if request.content else {}
        ref = q.get("versionDescriptor.version", "")
        if m == "GET" and path == "":
            return httpx.Response(200, json={"defaultBranch": "refs/heads/main"})
        if m == "GET" and path == "/refs":
            wanted = "refs/" + q["filter"]
            refs = [{"name": f"refs/heads/{b}", "objectId": s} for b, s in self.branches.items()
                    if f"refs/heads/{b}".startswith(wanted)]  # fmt: skip
            return httpx.Response(200, json={"value": refs, "count": len(refs)})
        if m == "POST" and path == "/refs":
            for r in body:
                assert r["oldObjectId"] == self.ZERO
                self.branches[r["name"].removeprefix("refs/heads/")] = r["newObjectId"]
            return httpx.Response(200, json={"value": [{"success": True}]})
        if m == "GET" and path == "/items":
            files = self.at(ref) or {}
            if "scopePath" in q:
                under = q["scopePath"].strip("/")
                listed = sorted(p for p in files if not under or p.startswith(f"{under}/"))
                if under and not listed:
                    return httpx.Response(
                        404, json={"message": f"TF401174: The item '{q['scopePath']}' could not be found"}
                    )
                items = [{"path": f"/{under}", "gitObjectType": "tree", "objectId": "t"}] if under else []
                items += [{"path": f"/{p}", "gitObjectType": "blob", "objectId": blob_sha(files[p])} for p in listed]
                return httpx.Response(200, json={"value": items, "count": len(items)})
            data = files.get(q["path"].lstrip("/"))
            if data is None:
                return httpx.Response(404, json={"message": "TF401174: The item could not be found"})
            if q.get("$format") == "octetStream":
                return httpx.Response(200, content=data)
            return httpx.Response(200, json={"objectId": blob_sha(data), "gitObjectType": "blob", "path": q["path"]})
        if m == "POST" and path == "/pushes":
            [update], [commit] = body["refUpdates"], body["commits"]
            branch = update["name"].removeprefix("refs/heads/")
            parent = update["oldObjectId"]  # a new branch: the commit it starts from, as Microsoft's sample has it
            if parent != self.branches.get(branch, parent) or parent not in self.commits:
                return httpx.Response(409, json={"message": "TF401028: The reference has already been updated"})
            files = dict(self.commits[parent]["files"])
            for c in commit["changes"]:
                name, exists = c["item"]["path"].lstrip("/"), c["item"]["path"].lstrip("/") in files
                if (c["changeType"] == "add" and exists) or (c["changeType"] != "add" and not exists):
                    return httpx.Response(400, json={"message": f"TF: {c['changeType']} of {name} refused"})
                if c["changeType"] == "delete":
                    files.pop(name)
                else:
                    assert c["newContent"]["contentType"] == "base64encoded"
                    files[name] = base64.b64decode(c["newContent"]["content"])
            sha = self.commit(files, [parent], commit["comment"], branch)
            return httpx.Response(201, json={"commits": [{"commitId": sha}], "refUpdates": [{"newObjectId": sha}]})
        if m == "GET" and path == "/pullrequests":
            assert q["searchCriteria.status"] == "active"
            src, dst = (q[f"searchCriteria.{k}RefName"].removeprefix("refs/heads/") for k in ("source", "target"))
            return httpx.Response(200, json={"value": [{"pullRequestId": p["number"]} for p in self.found(src, dst)]})
        if m == "PATCH" and path.startswith("/pullrequests/"):
            assert len(body["description"]) <= 4000
            self.pulls[int(path.rsplit("/", 1)[1]) - 1].update(title=body["title"], body=body["description"])
            return httpx.Response(200, json={})
        if m == "GET" and path == "/diffs/commits":
            same = self.same(q["baseVersion"], q["targetVersion"])
            return httpx.Response(200, json={"aheadCount": 0 if same else 1, "changes": [] if same else [{"x": 1}]})
        if m == "POST" and path == "/pullrequests":
            assert len(body["description"]) <= 4000
            src, dst = (body[f"{k}RefName"].removeprefix("refs/heads/") for k in ("source", "target"))
            return httpx.Response(
                201, json={"pullRequestId": self.open_pull(src, dst, body["title"], body["description"])["number"]}
            )
        return httpx.Response(500, json={"message": f"unexpected {m} {path}"})


CASES = {
    "gitlab": (FakeGitLab, "acme/platform/agents", "GITLAB_TOKEN", f"PRIVATE-TOKEN {TOKEN}",
               "https://gitlab.com/acme/platform/agents/-/merge_requests/1"),
    "bitbucket": (FakeBitbucket, "acme/agents", "BITBUCKET_TOKEN", f"Bearer {TOKEN}",
                  "https://bitbucket.org/acme/agents/pull-requests/1"),
    "azure": (FakeAzure, "acme/Platform Team/agents", "AZURE_DEVOPS_TOKEN",
              "Basic " + base64.b64encode(f":{TOKEN}".encode()).decode(),
              "https://dev.azure.com/acme/Platform%20Team/_git/agents/pullrequest/1"),
}  # fmt: skip


CI_FILES = {
    "gitlab": [".gitlab/agentcanvas/{wf}.yml", ".gitlab-ci.yml"],
    "bitbucket": ["bitbucket-pipelines.yml"],
    "azure": [".azure-pipelines/agentcanvas-{wf}.yml"],
}


@pytest.fixture(params=list(CASES))
async def host(request, app, api_client):
    """(provider, fake, workflow id): a greeter connected to the fake host's repository, its token a secret."""
    provider = request.param
    fake_cls, repo, secret, _, _ = CASES[provider]
    fake = fake_cls()
    app.state.git_transport = httpx.MockTransport(fake.handler)
    wf = await make_greeter(api_client)
    r = await api_client.put(f"/v1/projects/prj_default/secrets/{secret}", json={"value": TOKEN})
    assert r.status_code == 204
    body = {"provider": provider, "repo": repo, "branch": BRANCH, "folder": FOLDER}
    r = await api_client.put(f"/v1/workflows/{wf}/git", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["provider"] == provider and r.json()["token_secret"] == secret and r.json()["auth"] == "pat"
    yield provider, fake, wf
    del app.state.git_transport


def seen(fake: FakeRepo) -> set[str]:
    """What the fake saw in its sign-in header, with PRIVATE-TOKEN marked as such."""
    return {a if a.startswith(("Bearer", "Basic")) else f"PRIVATE-TOKEN {a}" for a in fake.auth}


# ------------------------------------------------------------------ the round trip on each host ----
async def test_a_push_commits_the_export_and_opens_a_pull_request(api_client, host):
    provider, fake, wf = host
    await save_version(api_client, wf, "first cut")
    r = await api_client.post(f"/v1/workflows/{wf}/git/push", json={"version": "1.0.0"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created_branch"] is True and out["changed"] is True and out["pr_created"] is True
    assert out["base"] == "main" and out["pr_number"] == 1 and out["pr_url"] == CASES[provider][4]
    assert seen(fake) == {CASES[provider][3]} and TOKEN not in r.text
    files = fake.files(BRANCH)
    assert files["README.md"] == b"# agents\n" and fake.files("main") == {"README.md": b"# agents\n"}
    assert Workflow.model_validate_json(files[IR]).id == wf
    assert f"{FOLDER}/pyproject.toml" in files and f"{FOLDER}/.agentcanvas-files" in files
    assert not any(p.startswith(".github/") for p in files)  # GitHub Actions' file is for GitHub only
    ci = [p.format(wf=gitsync.slug(wf)) for p in CI_FILES[provider]]  # DEV-7: the host's own pipeline file
    assert all(p in files for p in ci), sorted(files)
    assert "Generated by AgentCanvas" in files[ci[0]].decode() and "uv run pytest -q" in files[ci[0]].decode()
    pr = fake.pulls[0]
    assert (pr["source"], pr["target"], pr["title"]) == (BRANCH, "main", "Greeter: v1.0.0 from AgentCanvas")
    assert "whole workflow is new" in pr["body"] and "> first cut" in pr["body"] and "uv run pytest" in pr["body"]
    link = (await api_client.get(f"/v1/workflows/{wf}/git")).json()
    assert link["pr_url"] == out["pr_url"] and link["last_version"] == "v1.0.0" and link["last_error"] is None


async def test_pushing_again_updates_the_pull_request_and_unchanged_makes_no_commit(api_client, host):
    _, fake, wf = host
    await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    head, commits = fake.branches[BRANCH], len(fake.commits)
    again = (await api_client.post(f"/v1/workflows/{wf}/git/push", json={})).json()
    assert again["changed"] is False and again["pr_created"] is False and again["pr_number"] == 1
    assert fake.branches[BRANCH] == head and len(fake.commits) == commits and len(fake.pulls) == 1
    await set_greeting(api_client, wf, "Hey")
    newer = (await api_client.post(f"/v1/workflows/{wf}/git/push", json={})).json()
    assert newer["changed"] is True and newer["pr_number"] == 1 and len(fake.pulls) == 1
    assert fake.commits[fake.branches[BRANCH]]["parents"] == [head]
    assert b"Hey {{ state.who }}" in fake.files(BRANCH)[IR]


async def test_files_an_earlier_push_wrote_and_this_one_drops_are_removed(api_client, host):
    _, fake, wf = host
    await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    manifest = fake.files(BRANCH)[f"{FOLDER}/.agentcanvas-files"].decode().splitlines()
    fake.edit(BRANCH, f"{FOLDER}/old_module.py", b"print('stale')\n")
    fake.edit(BRANCH, f"{FOLDER}/.agentcanvas-files", "\n".join([*manifest, "old_module.py"]).encode())
    fake.edit(BRANCH, f"{FOLDER}/notes.md", b"mine\n")
    fake.edit(BRANCH, "docs/notes.md", b"mine\n")
    r = await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    assert r.status_code == 200, r.text
    after = fake.files(BRANCH)
    assert f"{FOLDER}/old_module.py" not in after
    assert after[f"{FOLDER}/notes.md"] == b"mine\n" and after["docs/notes.md"] == b"mine\n"


async def test_the_branch_and_the_draft_meet_without_overwriting_each_other(api_client, host):
    _, fake, wf = host
    await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    theirs = Workflow.model_validate_json(fake.files(BRANCH)[IR])
    theirs.nodes[0].config["values"] = {"out": "Hi {{ state.who }}"}
    fake.edit(BRANCH, IR, gitsync.ir_bytes(theirs, wf))
    head = fake.branches[BRANCH]
    r = await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    assert r.status_code == 409 and "Import from branch" in r.json()["detail"] and fake.branches[BRANCH] == head
    r = await api_client.post(f"/v1/workflows/{wf}/git/pull", json={})
    assert r.status_code == 200 and r.json()["outcome"] == "applied", r.text
    assert await greeting(api_client, wf) == "Hi {{ state.who }}"
    assert (await api_client.post(f"/v1/workflows/{wf}/git/pull", json={})).json()["outcome"] == "same"


async def test_nothing_to_review_once_the_branch_is_merged(api_client, host):
    _, fake, wf = host
    await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    fake.merge(BRANCH)
    out = (await api_client.post(f"/v1/workflows/{wf}/git/push", json={})).json()
    assert out["changed"] is False and out["pr_number"] is None and "nothing to review" in out["note"]


async def test_a_refused_token_is_explained_and_remembered(api_client, app, host):
    provider, fake, wf = host
    app.state.git_transport = httpx.MockTransport(type(fake)(status=401).handler)
    r = await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    assert r.status_code == 422 and "did not accept the token" in r.text and TOKEN not in r.text
    assert git_hosts.LABEL[provider] in r.json()["detail"]
    assert "did not accept the token" in (await api_client.get(f"/v1/workflows/{wf}/git")).json()["last_error"]


async def test_a_missing_token_names_the_hosts_secret(api_client, app):
    app.state.git_transport = httpx.MockTransport(FakeAzure().handler)
    try:
        wf = await make_greeter(api_client)
        body = {"provider": "azure", "repo": "acme/Platform Team/agents", "branch": BRANCH}
        assert (await api_client.put(f"/v1/workflows/{wf}/git", json=body)).status_code == 200
        r = await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    finally:
        del app.state.git_transport
    assert r.status_code == 422 and "AZURE_DEVOPS_TOKEN" in r.text and "token for Azure DevOps" in r.text


# ------------------------------------------------------------------ each host's own ways ----
async def test_gitlab_listings_are_read_a_page_at_a_time(monkeypatch):
    from agentcanvas.services.git_hosts import gitlab

    monkeypatch.setattr(gitlab, "PAGE", 2)
    fake = FakeGitLab()
    fake.edit("main", f"{FOLDER}/a.py", b"a")
    fake.edit("main", f"{FOLDER}/b.py", b"b")
    fake.edit("main", f"{FOLDER}/c.py", b"c")
    async with git_hosts.connect(Remote("gitlab", "acme/platform/agents"), TOKEN,
                                 transport=httpx.MockTransport(fake.handler)) as gl:  # fmt: skip
        out = await gl.push({"a.py": b"a", "b.py": b"b", "c.py": b"C", "d.py": b"d"}, branch="main", folder=FOLDER,
                            message="m", skip_unchanged=True)  # fmt: skip
    assert [c for c in fake.calls if c[1].endswith("/tree")] == [
        ("GET", f"/api/v4/projects/{FakeGitLab.PROJECT}/repository/tree")
    ] * 2
    assert out.changed and fake.files("main")[f"{FOLDER}/c.py"] == b"C" and fake.files("main")[f"{FOLDER}/d.py"] == b"d"


async def test_a_self_managed_gitlab_is_reached_at_its_own_address():
    fake = FakeGitLab(root="/gitlab/api/v4")
    seen_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(request.url.host)
        return fake.handler(request)

    host = git_hosts.normalise_host("gitlab", " https://Git.Example.com/gitlab/ ", public_only=True)
    assert host == "https://git.example.com/gitlab"
    remote = Remote("gitlab", "acme/platform/agents", host)
    async with git_hosts.connect(remote, TOKEN, transport=httpx.MockTransport(handler)) as gl:
        assert await gl.default_branch() == "main"
        pushed = await gl.push({"x.txt": b"x"}, branch=BRANCH, folder="", message="m")
    assert set(seen_hosts) == {"git.example.com"} and pushed.url.startswith("https://git.example.com/gitlab/acme/")


async def test_azure_devops_server_and_entra_tokens():
    fake = FakeAzure(root="/tfs/DefaultCollection/Platform%20Team")
    remote = Remote("azure", "tfs/DefaultCollection/Platform Team/agents", "https://ado.example.com")
    with pytest.raises(InvalidInput):  # a collection is one part of the path on a server: give the address its /tfs
        git_hosts.check("azure", remote.repo, "b", "")
    remote = Remote("azure", "DefaultCollection/Platform Team/agents", "https://ado.example.com/tfs")
    entra = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2ln"
    async with git_hosts.connect(remote, entra, transport=httpx.MockTransport(fake.handler)) as az:
        assert await az.default_branch() == "main"
        assert await az.read_file("README.md", "main") == b"# agents\n"
    assert fake.auth == {f"Bearer {entra}"}


def test_azure_descriptions_fit_its_4000_characters():
    from test_gitsync import _wf

    from agentcanvas.services.git_hosts.azure import Azure

    def steps(text: str) -> Workflow:
        return Workflow.model_validate({**_wf().model_dump(mode="json"), "nodes": [
            {"id": f"n_{i}", "type": "core.set", "name": f"step_{i}", "config": {"values": {"out": text * 100}}}
            for i in range(40)]})  # fmt: skip

    link = GitLink(workflow_id="wf_x", repo="a/b/c", branch="b", folder="", provider="azure")
    body = gitsync.pr_body(link, "Big", "v2", "note", steps("a"), steps("b"), limit=Azure.max_body)
    assert len(body) == 4000 and body.endswith("(cut: the description was too long)\n")
    small = gitsync.pr_body(link, "Small", "v2", "", None, steps("a"), limit=Azure.max_body)
    assert ".github/workflows" not in small and "uv run pytest" in small and "whole workflow is new" in small


async def test_bitbucket_basic_credentials_and_a_moved_branch():
    fake = FakeBitbucket()
    async with git_hosts.connect(Remote("bitbucket", "acme/agents"), "me@example.com:api-token",
                                 transport=httpx.MockTransport(fake.handler)) as bb:  # fmt: skip
        await bb.push({"a.txt": b"1"}, branch=BRANCH, folder="", message="one")
        tip = fake.branches[BRANCH]

        original = bb.tip

        async def stale(branch: str) -> str | None:  # someone pushes between our read and our commit
            found = await original(branch)
            if branch == BRANCH:
                fake.edit(BRANCH, "theirs.txt", b"theirs")
            return found

        bb.tip = stale  # type: ignore[method-assign]
        with pytest.raises(git_hosts.GitHostError, match="rejected the push"):
            await bb.push({"a.txt": b"2"}, branch=BRANCH, folder="", message="two")
    assert fake.auth == {"Basic " + base64.b64encode(b"me@example.com:api-token").decode()}
    assert fake.files(BRANCH)["a.txt"] == b"1" and fake.commits[fake.branches[BRANCH]]["parents"] == [tip]


def test_a_bitbucket_next_page_elsewhere_is_not_followed():
    bb = git_hosts.connect(
        Remote("bitbucket", "acme/agents"), "t", transport=httpx.MockTransport(lambda r: httpx.Response(500))
    )
    assert (
        bb.same_host("https://api.bitbucket.org/2.0/repositories/acme/agents/src/x/?page=2")
        == "/repositories/acme/agents/src/x/?page=2"
    )
    assert (
        bb.same_host("https://evil.example.com/2.0/x") is None
        and bb.same_host("https://api.bitbucket.org/2.0.evil.com/") is None
    )


def test_what_a_push_writes_leaves_out_what_is_there():
    there = {"a": blob_sha(b"a"), "b": blob_sha(b"old"), "gone": blob_sha(b"g"), "kept": blob_sha(b"k")}
    assert changes({"a": b"a", "b": b"new", "c": b"c"}, there, ["gone", "missing", "a"]) == (["c"], ["b"], ["gone"])
    assert blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"  # `git hash-object` of the same


# ------------------------------------------------------------------ each host's CI file (DEV-7) ----
async def connect(api_client, provider: str, branch: str) -> str:
    wf = await make_greeter(api_client)
    body = {"provider": provider, "repo": CASES[provider][1], "branch": branch, "folder": f"agents/{branch[-1]}"}
    r = await api_client.put(f"/v1/workflows/{wf}/git", json=body)
    assert r.status_code == 200, r.text
    return wf


@pytest.fixture
async def on(request, app, api_client):
    """(fake, push) for the provider the test names: push(wf) pushes a workflow and returns the pull request."""
    provider = request.param
    fake = CASES[provider][0]()
    app.state.git_transport = httpx.MockTransport(fake.handler)
    r = await api_client.put(f"/v1/projects/prj_default/secrets/{CASES[provider][2]}", json={"value": TOKEN})
    assert r.status_code == 204

    async def push(wf: str) -> dict[str, Any]:
        r = await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
        assert r.status_code == 200, r.text
        return next(p for p in fake.pulls if p["number"] == r.json()["pr_number"])

    yield fake, push
    del app.state.git_transport


@pytest.mark.parametrize("on", ["gitlab"], indirect=True)
async def test_gitlab_includes_the_workflows_ci_files_and_keeps_a_teams_own(api_client, on):
    fake, push = on
    wf = await connect(api_client, "gitlab", "agentcanvas/a")
    pr = await push(wf)
    files = fake.files("agentcanvas/a")
    root = yaml.safe_load(files[".gitlab-ci.yml"])
    assert root == {"include": [{"local": ".gitlab/agentcanvas/*.yml"}]}
    job = yaml.safe_load(files[f".gitlab/agentcanvas/{gitsync.slug(wf)}.yml"])[f"agentcanvas-{gitsync.slug(wf)}"]
    assert job["script"] == ["cd agents/a", "uv sync", "uv run pytest -q"]
    assert job["rules"][0]["changes"][0] == "agents/a/**/*" and '_TARGET_BRANCH_NAME == "main"' in job["rules"][0]["if"]
    assert "on the merge request" in pr["body"] and "does not include it" not in pr["body"]

    # a team's own pipeline file on the default branch is never replaced: the merge request says what to add
    fake.edit("main", ".gitlab-ci.yml", b"stages: [build]\nbuild:\n  script: [make]\n")
    other = await connect(api_client, "gitlab", "agentcanvas/b")
    pr = await push(other)
    assert fake.files("agentcanvas/b")[".gitlab-ci.yml"] == b"stages: [build]\nbuild:\n  script: [make]\n"
    assert f".gitlab/agentcanvas/{gitsync.slug(other)}.yml" in fake.files("agentcanvas/b")
    assert "does not include it yet" in pr["body"] and 'local: ".gitlab/agentcanvas/*.yml"' in pr["body"]

    # once it includes the folder, nothing more is asked
    fake.edit("main", ".gitlab-ci.yml", b"include:\n  - local: .gitlab/agentcanvas/*.yml\nstages: [build]\n")
    third = await connect(api_client, "gitlab", "agentcanvas/c")
    pr = await push(third)
    assert b"stages: [build]" in fake.files("agentcanvas/c")[".gitlab-ci.yml"]
    assert "does not include it" not in pr["body"]


@pytest.mark.parametrize("on", ["bitbucket"], indirect=True)
async def test_bitbucket_lists_each_branchs_pipeline_in_one_file_and_keeps_a_teams_own(api_client, on):
    fake, push = on
    first = await connect(api_client, "bitbucket", "agentcanvas/a")
    await push(first)
    fake.merge("agentcanvas/a")
    second = await connect(api_client, "bitbucket", "agentcanvas/b")
    pr = await push(second)
    doc = yaml.safe_load(fake.files("agentcanvas/b")["bitbucket-pipelines.yml"])
    pipelines = doc["pipelines"]["pull-requests"]
    assert list(pipelines) == ["agentcanvas/a", "agentcanvas/b"]  # the merged one is kept
    step = pipelines["agentcanvas/b"][0]["step"]
    assert step["script"] == ["cd agents/b", "uv sync", "uv run pytest -q"]
    assert step["condition"] == {"changesets": {"includePaths": ["agents/b/**"]}}
    assert "on this pull request" in pr["body"]

    fake.edit("main", "bitbucket-pipelines.yml", b"image: python:3.12\npipelines:\n  default:\n    - step:\n")
    third = await connect(api_client, "bitbucket", "agentcanvas/c")
    pr = await push(third)
    assert fake.files("agentcanvas/c")["bitbucket-pipelines.yml"].startswith(b"image: python:3.12")
    assert "leaves alone" in pr["body"] and "agentcanvas/c:" in pr["body"] and "cd agents/c" in pr["body"]


@pytest.mark.parametrize("on", ["azure"], indirect=True)
async def test_azure_pipelines_get_a_file_per_workflow_and_the_policy_is_explained(api_client, on):
    fake, push = on
    wf = await connect(api_client, "azure", "agentcanvas/a")
    pr = await push(wf)
    path = f".azure-pipelines/agentcanvas-{gitsync.slug(wf)}.yml"
    doc = yaml.safe_load(fake.files("agentcanvas/a")[path])
    assert doc["trigger"] == {"branches": {"include": ["agentcanvas/a"]}, "paths": {"include": ["agents/a"]}}
    assert doc["pr"]["branches"] == {"include": ["main"]} and path in doc["pr"]["paths"]["include"]
    scripts = [(s["script"], s.get("workingDirectory")) for s in doc["steps"] if "script" in s]
    here = "$(Build.SourcesDirectory)/agents/a"
    assert scripts == [("pip install uv", None), ("uv sync", here), ("uv run pytest -q", here)]
    assert "build validation of `main`" in pr["body"]


def test_ci_files_for_each_host_parse_and_use_the_exports_toolchain():
    ts = ["package.json", "src/workflow.ts", "python/sidecar.py", "python/requirements.txt"]
    for folder in ("", "agents/my agent"):
        for provider in ("gitlab", "bitbucket", "azure"):
            link = GitLink(workflow_id="wf_x", repo="a/b/c", branch="agentcanvas/x", folder=folder, provider=provider)
            ci = gitsync.ci_files(link, "main", 'Name: "quoted"\n# hash', ts)
            for text in ci.files.values():
                assert text.startswith(b"# Generated by AgentCanvas") and text.count(b"\n#") == 0  # one comment line
                doc = yaml.safe_load(text)
                flat = json.dumps(doc)
                assert "npm test" in flat or "include" in flat
                if provider != "azure" and "npm test" in flat:
                    assert "node:22" in flat and "PYTHON=/tmp/agentcanvas-py/bin/python" in flat
                if provider == "azure":
                    assert "pip install -r python/requirements.txt" in flat and "NodeTool@0" in flat
                if folder:
                    assert "cd 'agents/my agent'" in flat or provider == "azure" or "include" in flat
    # a default branch whose name a rule cannot quote safely is not named in it
    link = GitLink(workflow_id="wf_x", repo="a/b", branch="agentcanvas/x", folder="", provider="gitlab")
    job = yaml.safe_load(gitsync.gitlab_ci_file(link, 'ma"in', "X"))["agentcanvas-wf-x"]
    assert job["rules"][0]["if"] == '$CI_PIPELINE_SOURCE == "merge_request_event"'
    link.provider = "azure"
    assert yaml.safe_load(gitsync.azure_ci_file(link, "bad..name", "X"))["pr"]["branches"] == {"include": ["*"]}


# ------------------------------------------------------------------ where a host may be ----
def test_self_managed_addresses_are_checked():
    ok = git_hosts.normalise_host
    assert ok("github", "", public_only=True) == ""
    assert ok("github", "https://GHE.example.com:443/", public_only=True) == "https://ghe.example.com"
    assert ok("azure", "https://ado.example.com:8443/tfs", public_only=False) == "https://ado.example.com:8443/tfs"
    assert ok("gitlab", "https://10.0.0.5", public_only=False) == "https://10.0.0.5"  # a company's own network
    assert ok("gitlab", "https://[fd00::5]", public_only=False) == "https://[fd00::5]"
    refused = {
        ("gitlab", "http://git.example.com", False): "over https",
        ("gitlab", "https://user:pw@git.example.com", False): "no user name",
        ("gitlab", "https://git.example.com/?x=1", False): "no user name",
        ("gitlab", "https://git.example.com/a b", False): "path",
        ("gitlab", "https://169.254.169.254", False): "metadata",
        ("gitlab", "https://[fd00:ec2::254]", False): "metadata",
        ("gitlab", "https://[::ffff:169.254.169.254]", False): "metadata",
        ("gitlab", "https://10.0.0.5", True): "public address",
        ("gitlab", "https://localhost", True): "public address",
        ("gitlab", "https://127.0.0.1:8443", True): "public address",
        ("bitbucket", "https://bitbucket.example.com", False): "cloud only",
        ("gitlab", "https://git.example.com:99999", False): "not an address",
    }
    for (provider, host, public_only), why in refused.items():
        with pytest.raises(InvalidInput, match=why):
            ok(provider, host, public_only=public_only)


def test_repositories_are_named_the_way_each_host_names_them():
    good = [("github", "acme/agents"), ("gitlab", "acme/platform/ai/agents"), ("bitbucket", "acme/agents"),
            ("azure", "acme/Platform Team/agents")]  # fmt: skip
    bad = [("github", "acme/platform/agents"), ("gitlab", "acme"), ("gitlab", "acme/../x"), ("bitbucket", "a/b/c"),
           ("azure", "acme/agents"), ("azure", "acme/ Platform/agents"), ("github", "acme/age nts"),
           ("svn", "acme/agents")]  # fmt: skip
    for provider, repo in good:
        git_hosts.check(provider, repo, "main", "")
    for provider, repo in bad:
        with pytest.raises(InvalidInput):
            git_hosts.check(provider, repo, "main", "")


async def test_the_pinned_client_refuses_an_internal_address_at_connection():
    """No transport: the pinned client. In the hosted edition a name (here an address) inside the network is refused
    when connecting, whatever was checked when the link was saved."""
    async with git_hosts.connect(Remote("gitlab", "acme/agents", "https://10.1.2.3"), TOKEN, public_only=True) as gl:
        with pytest.raises(git_hosts.GitHostError, match="could not be reached"):
            await gl.default_branch()


async def test_connecting_checks_the_host_and_the_hosted_edition_keeps_to_public_ones(api_client, app, monkeypatch):
    wf = await make_greeter(api_client)
    body = {"provider": "gitlab", "repo": "acme/agents", "branch": BRANCH, "host": "https://10.0.0.5"}
    r = await api_client.put(f"/v1/workflows/{wf}/git", json=body)
    assert r.status_code == 200 and r.json()["host"] == "https://10.0.0.5"
    monkeypatch.setattr(app.state.settings, "edition", "hosted")
    assert (await api_client.put(f"/v1/workflows/{wf}/git", json=body)).status_code == 422
    body["host"] = "http://git.example.com"
    assert (await api_client.put(f"/v1/workflows/{wf}/git", json=body)).status_code == 422
    body.update(host="https://bitbucket.example.com", provider="bitbucket")
    assert (await api_client.put(f"/v1/workflows/{wf}/git", json=body)).status_code == 422
    hosts = (await api_client.get("/v1/git/hosts")).json()
    assert [h["id"] for h in hosts["hosts"]] == ["github", "gitlab", "bitbucket", "azure"]
    assert hosts["hosts"][2]["self_managed"] is False and hosts["hosts"][1]["token_secret"] == "GITLAB_TOKEN"
    assert hosts["github_app"] is False


async def test_moving_a_link_forgets_what_was_known_of_the_old_place(api_client, host):
    _, _, wf = host
    await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    before = (await api_client.get(f"/v1/workflows/{wf}/git")).json()
    assert before["pr_number"] == 1
    moved = {**before, "provider": "github", "repo": "acme/agents", "host": "https://ghe.example.com"}
    moved = {k: moved[k] for k in ("provider", "repo", "branch", "folder", "host")}
    after = (await api_client.put(f"/v1/workflows/{wf}/git", json=moved)).json()
    assert after["pr_number"] is None and after["last_version"] is None and after["token_secret"] == "GITHUB_TOKEN"


# ------------------------------------------------------------------ GitHub Enterprise Server ----
async def test_github_enterprise_server_is_its_api_v3(api_client, app):
    fake = FakeGitHub()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "ghe.example.com" and request.url.path.startswith("/api/v3/")
        return fake.handler(httpx.Request(request.method, str(request.url).replace("/api/v3", ""),
                                          headers=request.headers, content=request.content))  # fmt: skip

    app.state.git_transport = httpx.MockTransport(handler)
    try:
        wf = await make_greeter(api_client)
        await api_client.put("/v1/projects/prj_default/secrets/GITHUB_TOKEN", json={"value": TOKEN})
        body = {"repo": "acme/agents", "branch": BRANCH, "folder": FOLDER, "host": "https://ghe.example.com/"}
        assert (await api_client.put(f"/v1/workflows/{wf}/git", json=body)).json()["host"] == "https://ghe.example.com"
        out = (await api_client.post(f"/v1/workflows/{wf}/git/push", json={})).json()
        pushed = await api_client.post(f"/v1/workflows/{wf}/github", json={**body, "branch": "other"})
    finally:
        del app.state.git_transport
    assert out["pr_created"] is True and ".github/workflows/agentcanvas-" in "".join(fake.files(BRANCH))
    assert pushed.status_code == 200 and pushed.json()["url"].startswith("https://ghe.example.com/acme/agents/tree/")


async def test_push_to_another_host_in_one_commit(api_client, app):
    """S31's one-off push takes a provider too (DEV-8)."""
    fake = FakeAzure()
    app.state.git_transport = httpx.MockTransport(fake.handler)
    try:
        wf = await make_greeter(api_client)
        await api_client.put("/v1/projects/prj_default/secrets/AZURE_DEVOPS_TOKEN", json={"value": TOKEN})
        body = {"provider": "azure", "repo": "acme/Platform Team/agents", "branch": BRANCH, "folder": FOLDER}
        r = await api_client.post(f"/v1/workflows/{wf}/github", json=body)
    finally:
        del app.state.git_transport
    assert r.status_code == 200, r.text
    assert r.json()["created_branch"] is True and f"{FOLDER}/README.md" in fake.files(BRANCH) and TOKEN not in r.text


# ------------------------------------------------------------------ a GitHub App instead of a token ----
APP_ID = "424242"
INSTALLATION = 77


def _keypair() -> tuple[str, Any]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return pem.decode(), key.public_key()


PEM, PUBLIC = _keypair()


class FakeGitHubWithApp(FakeGitHub):
    """GitHub, and its App endpoints: a JWT signed with the App's key mints repository-scoped installation tokens."""

    def __init__(self):
        super().__init__()
        self.minted: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/acme/agents/installation" or path.startswith("/app/"):
            signed = request.headers["Authorization"].removeprefix("Bearer ")
            claims = jwt.decode(
                signed, PUBLIC, algorithms=["RS256"], options={"verify_exp": False, "verify_iat": False}
            )
            assert claims["iss"] == APP_ID and claims["exp"] - claims["iat"] <= 600
            if path.endswith("/installation"):
                return httpx.Response(200, json={"id": INSTALLATION})
            assert path == f"/app/installations/{INSTALLATION}/access_tokens"
            self.minted.append(json.loads(request.content))
            return httpx.Response(201, json={"token": f"ghs_installation_{len(self.minted)}",
                                             "expires_at": "2999-01-01T00:00:00Z"})  # fmt: skip
        assert request.headers["Authorization"].startswith("Bearer ghs_installation_")
        return super().handler(request)


@pytest.fixture
def github_app_settings(app, monkeypatch):
    github_app.forget()
    monkeypatch.setattr(app.state.settings, "github_app_id", APP_ID)
    monkeypatch.setattr(app.state.settings, "github_app_private_key", PEM.replace("\n", "\\n"))  # as an env file has it
    yield app.state.settings
    github_app.forget()


async def test_a_github_app_pushes_with_installation_tokens(api_client, app, github_app_settings):
    fake = FakeGitHubWithApp()
    app.state.git_transport = httpx.MockTransport(fake.handler)
    try:
        assert (await api_client.get("/v1/git/hosts")).json()["github_app"] is True
        wf = await make_greeter(api_client)  # no GITHUB_TOKEN secret anywhere
        body = {"repo": "acme/agents", "branch": BRANCH, "folder": FOLDER, "auth": "app"}
        r = await api_client.put(f"/v1/workflows/{wf}/git", json=body)
        assert r.status_code == 200 and r.json()["auth"] == "app" and r.json()["installation_id"] is None
        out = await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
        assert out.status_code == 200 and out.json()["pr_created"] is True, out.text
        await set_greeting(api_client, wf, "Hey")
        assert (await api_client.post(f"/v1/workflows/{wf}/git/push", json={})).json()["changed"] is True
        assert (await api_client.post(f"/v1/workflows/{wf}/git/pull", json={})).json()["outcome"] == "same"
        link = (await api_client.get(f"/v1/workflows/{wf}/git")).json()
    finally:
        del app.state.git_transport
    assert link["installation_id"] == INSTALLATION
    assert fake.minted == [{"repositories": ["agents"]}]  # one token, for that repository only, then the cache
    assert fake.auth == {"Bearer ghs_installation_1"} and "ghs_" not in out.text


async def test_an_installation_token_is_renewed_before_it_expires():
    pem_app = github_app.AppConfig(app_id=APP_ID, private_key=PEM, host="")
    fake, now = FakeGitHubWithApp(), [1_000_000.0]
    github_app.forget()

    def handler(request: httpx.Request) -> httpx.Response:
        response = fake.handler(request)
        if request.url.path.endswith("/access_tokens"):  # GitHub's tokens last an hour
            stamp = "1970-01-12T14:46:40Z"  # 1_000_000 + 3600 seconds
            return httpx.Response(201, json={**response.json(), "expires_at": stamp})
        return response

    client = github_app.GitHubApp(pem_app, httpx.MockTransport(handler), clock=lambda: now[0])
    first = await client.token(INSTALLATION, "acme/agents")
    now[0] += 3600 - github_app.MARGIN_S - 1
    assert await client.token(INSTALLATION, "acme/agents") == first
    now[0] += 2
    assert await client.token(INSTALLATION, "acme/agents") != first and len(fake.minted) == 2
    github_app.forget()


async def test_the_github_app_is_only_for_its_own_host_and_allowed_organisations(api_client, app, github_app_settings,
                                                                                 monkeypatch):  # fmt: skip
    wf = await make_greeter(api_client)
    body = {"repo": "acme/agents", "branch": BRANCH, "auth": "app"}
    r = await api_client.put(f"/v1/workflows/{wf}/git", json={**body, "host": "https://ghe.example.com"})
    assert r.status_code == 422 and "registered on github.com" in r.text  # its JWT never goes to another host
    r = await api_client.put(f"/v1/workflows/{wf}/git", json={**body, "provider": "gitlab"})
    assert r.status_code == 422 and "GitHub only" in r.text
    monkeypatch.setattr(app.state.settings, "github_app_orgs", ["org_someone_else"])
    r = await api_client.put(f"/v1/workflows/{wf}/git", json=body)
    assert r.status_code == 422 and "not offered to this organisation" in r.text
    assert (await api_client.get("/v1/git/hosts")).json()["github_app"] is False
    monkeypatch.setattr(app.state.settings, "github_app_orgs", [])
    monkeypatch.setattr(app.state.settings, "edition", "hosted")  # every tenant could reach every installation
    r = await api_client.put(f"/v1/workflows/{wf}/git", json=body)
    assert r.status_code == 422 and "does not offer its GitHub App" in r.text
    monkeypatch.setattr(app.state.settings, "edition", "dev")
    monkeypatch.setattr(app.state.settings, "github_app_private_key", None)
    r = await api_client.put(f"/v1/workflows/{wf}/git", json=body)
    assert r.status_code == 422 and "has no GitHub App" in r.text


async def test_a_link_whose_app_was_taken_away_says_so_at_push(api_client, app, github_app_settings, monkeypatch):
    fake = FakeGitHubWithApp()
    app.state.git_transport = httpx.MockTransport(fake.handler)
    try:
        wf = await make_greeter(api_client)
        body = {"repo": "acme/agents", "branch": BRANCH, "auth": "app"}
        assert (await api_client.put(f"/v1/workflows/{wf}/git", json=body)).status_code == 200
        monkeypatch.setattr(app.state.settings, "github_app_orgs", ["org_someone_else"])
        r = await api_client.post(f"/v1/workflows/{wf}/git/push", json={})
    finally:
        del app.state.git_transport
    assert r.status_code == 422 and "not offered to this organisation" in r.text and not fake.calls


def test_an_unusable_app_key_says_which_setting_without_showing_it():
    client = github_app.GitHubApp(github_app.AppConfig(app_id=APP_ID, private_key="not a key", host=""))
    with pytest.raises(InvalidInput, match="AGENTCANVAS_GITHUB_APP_PRIVATE_KEY") as caught:
        client.jwt()
    assert "not a key" not in str(caught.value)


def test_the_app_key_can_be_a_file(tmp_path):
    path = tmp_path / "app.pem"
    path.write_text(PEM)
    assert github_app.private_key(f"file:{path}") == PEM
    assert github_app.private_key(PEM.replace("\n", "\\n")) == PEM


def test_half_an_app_is_reported():
    from agentcanvas.settings import Settings, setting_warnings

    events = [e for e, _ in setting_warnings(Settings(github_app_id=APP_ID), {})]
    assert "settings.github_app_incomplete" in events
    assert "settings.github_app_incomplete" not in [e for e, _ in setting_warnings(Settings(), {})]
