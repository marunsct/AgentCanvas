"""The `agentcanvas` command line (DEV-6b, packages/cli) against the API in process: pull, push (plan, apply, drift),
validate, test, eval, publish, promote, rollback, runs tail and export, each with its exit code and JSON answer
(some against golden files: UPDATE_GOLDEN=1 rewrites them). Sign-in (a saved token, a CI job's identity token traded
for a service account's), exit codes for refusals and unreachable servers, and a hostile manifest are checked against
scripted answers (httpx.MockTransport). So are run (start, wait, stream), import, secrets and deployments. No network.

The CLI is synchronous: here it runs in a worker thread, its requests carried to the app on the test's event loop."""

from __future__ import annotations

import asyncio
import io
import json
import re
import stat
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from test_manifest import rich_project
from test_publish import greeter, make_greeter, set_greeting

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "packages" / "cli"), str(ROOT / "packages" / "client-python")]
from agentcanvas_cli import files as cli_files  # noqa: E402
from agentcanvas_cli.main import main  # noqa: E402
from agentcanvas_client._runtime import SyncBase  # noqa: E402

GOLDEN = Path(__file__).parent / "golden" / "cli"
P = "prj_default"


class Bridge(httpx.BaseTransport):
    """The sync client's requests, answered by the app on the test's event loop (the CLI runs in another thread)."""

    def __init__(self, app, loop: asyncio.AbstractEventLoop):
        self.inner, self.loop = httpx.ASGITransport(app=app), loop

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        body = request.read()

        async def go() -> tuple[int, list[tuple[bytes, bytes]], bytes]:
            req = httpx.Request(request.method, request.url, headers=request.headers, content=body)
            resp = await self.inner.handle_async_request(req)
            content = await resp.aread()
            return resp.status_code, resp.headers.raw, content

        status, headers, content = asyncio.run_coroutine_threadsafe(go(), self.loop).result(timeout=120)
        headers = [(k, v) for k, v in headers if k.lower() not in (b"content-encoding", b"content-length")]
        return httpx.Response(status, headers=headers, content=content)


class Cli:
    def __init__(self, transport: httpx.BaseTransport, env: dict[str, str]):
        self.transport, self.env = transport, env

    def run(self, *argv: str, stdin: str | None = None, **env: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(
            list(argv),
            env={**self.env, **env},
            stdout=out,
            stderr=err,
            transport=self.transport,
            stdin=io.StringIO(stdin) if stdin is not None else None,
            sleep=lambda s: time.sleep(0.05),
        )
        return code, out.getvalue(), err.getvalue()

    def json(self, *argv: str, **env: str) -> tuple[int, dict[str, Any]]:
        code, out, err = self.run("--output", "json", *argv, **env)
        assert out, err
        return code, json.loads(out)

    async def ajson(self, *argv: str, **env: str) -> tuple[int, dict[str, Any]]:
        return await asyncio.to_thread(self.json, *argv, **env)

    async def arun(self, *argv: str, **env: str) -> tuple[int, str, str]:
        return await asyncio.to_thread(self.run, *argv, **env)


@pytest.fixture
async def cli(app, tmp_path):
    env = {
        "AGENTCANVAS_URL": "http://test",
        "AGENTCANVAS_CONFIG": str(tmp_path / "cfg" / "config.json"),
        "AGENTCANVAS_PROJECT": P,
    }
    return Cli(Bridge(app, asyncio.get_running_loop()), env)


def scripted(handler) -> Cli:
    return Cli(
        httpx.MockTransport(handler),
        {"AGENTCANVAS_URL": "https://ac.example/api", "AGENTCANVAS_CONFIG": "/nonexistent/x.json"},
    )


def normal(doc: Any) -> Any:
    """Ids, times, hashes and durations replaced, for golden files."""
    text = json.dumps(doc, indent=2, sort_keys=True)
    text = re.sub(r'"[a-z]{2,4}_[0-9A-Z]{26}"', '"<id>"', text)
    text = re.sub(r'"\d{4}-\d\d-\d\dT[\d:.]+(Z|[+-]\d\d:\d\d)?"', '"<time>"', text)
    text = re.sub(r'"[0-9a-f]{64}"', '"<hash>"', text)
    text = re.sub(r'"duration_ms": \d+', '"duration_ms": 0', text)
    return json.loads(text)


def golden(name: str, doc: Any) -> None:
    import os

    path = GOLDEN / f"{name}.json"
    got = json.dumps(normal(doc), indent=2, sort_keys=True) + "\n"
    if os.environ.get("UPDATE_GOLDEN"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(got)
    assert got == path.read_text(), f"{name}: the CLI's JSON answer changed (UPDATE_GOLDEN=1 rewrites it)"


# --------------------------------------------------------------------------------------- in process ----
async def test_pull_edit_plan_apply_and_drift(api_client, cli, tmp_path):
    wf, hook_secret = await rich_project(api_client)
    folder = tmp_path / "support"
    code, pulled = await cli.ajson("pull", str(folder))
    assert code == 0 and pulled["project_id"] == P and "agentcanvas.yaml" in pulled["written"]
    assert (folder / "workflows/greeter/workflow.ir.json").is_file()
    assert hook_secret not in "".join(p.read_text() for p in folder.rglob("*") if p.is_file())
    (folder / "README.md").write_text("ours\n")  # never sent, never touched

    code, plan = await cli.ajson("push", str(folder), "--check")
    assert code == 0 and plan["changes"] == 0 and plan["applied"] is None  # the folder is the project

    triggers = folder / "workflows/greeter/triggers.yaml"
    assert yaml.safe_load(triggers.read_text())[0]["config"]["schedule"] == "0 9 * * 1-5"
    triggers.write_text(triggers.read_text().replace("0 9 * * 1-5", "30 8 * * 1-5"))
    code, plan = await cli.ajson("push", str(folder), "--check")
    assert code == 1 and plan["ok"] is False and plan["changes"] == 1  # drift: the files and the project differ
    changed = [i for i in plan["plan"]["items"] if i["action"] != "none"]  # other kinds may join the manifest
    golden("push-plan", plan | {"plan": plan["plan"] | {"items": changed, "summary": None}})
    code, out, _ = await cli.arun("push", str(folder))
    assert code == 0 and "~ trigger greeter/cron" in out and "config.schedule" in out and "plan " in out

    code, stale = await cli.ajson("push", str(folder), "--apply", "--plan-hash", "0" * 64)
    assert code == 1 and stale["error"]["code"] == "plan-changed" and stale["applied"] is None
    code, done = await cli.ajson(
        "push", str(folder), "--apply", "--plan-hash", plan["plan"]["plan_hash"], "--idempotency-key", "ci-run-7"
    )
    assert code == 0 and [(i["name"], i["action"]) for i in done["applied"]] == [("greeter/cron", "update")]
    listed = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()
    assert {t["kind"]: t["config"].get("schedule") for t in listed}["cron"] == "30 8 * * 1-5"
    assert (await cli.ajson("push", str(folder), "--check"))[0] == 0
    code, again = await cli.ajson("push", str(folder), "--apply")
    assert code == 0 and again["applied"] == []

    # the project moves on: pull brings it back, and --clean removes what it no longer has
    await api_client.delete(
        f"/v1/workflows/{wf}/test-cases/{(await api_client.get(f'/v1/workflows/{wf}/test-cases')).json()[0]['id']}"
    )
    (folder / "workflows/greeter/notes.yaml").write_text("x: 1\n")
    code, pulled = await cli.ajson("pull", str(folder))
    assert code == 0 and pulled["written"] == ["workflows/greeter/tests.json"]
    assert pulled["stale"] == ["workflows/greeter/notes.yaml"] and pulled["removed"] == []
    code, pulled = await cli.ajson("pull", str(folder), "--clean")
    assert (
        pulled["removed"] == ["workflows/greeter/notes.yaml"] and not (folder / "workflows/greeter/notes.yaml").exists()
    )
    assert (folder / "README.md").read_text() == "ours\n"

    code, _, err = await cli.arun("push", str(tmp_path / "empty"))
    assert code == 2 and "not a project's folder" in err


async def test_validate_test_eval_publish_promote_rollback_export(api_client, cli, tmp_path):
    wf, _ = await rich_project(api_client)
    code, valid = await cli.ajson("validate")
    assert code == 0 and valid["workflows"][0]["workflow"] == "greeter" and valid["errors"] == 0

    code, tested = await cli.ajson("test", "-w", "greeter")
    assert code == 0 and tested["failed"] == 0
    golden("test", tested)
    bad = {"name": "wrong", "input": {"who": "Ada"}, "expect": {"channels": {"out": "Goodbye Ada"}}}
    assert (await api_client.post(f"/v1/workflows/{wf}/test-cases", json=bad)).status_code == 201
    code, out, err = await cli.arun("test")
    assert code == 1 and "FAIL wrong" in err and "1 failed" in err
    await api_client.delete(
        f"/v1/workflows/{wf}/test-cases/"
        + next(c["id"] for c in (await api_client.get(f"/v1/workflows/{wf}/test-cases")).json() if c["name"] == "wrong")
    )

    code, scored = await cli.ajson("eval", "-w", "greeter", "--dataset", "Smoke tests", "--min-score", "exact=0.9")
    assert code == 0 and scored["scores"] == {"exact": 1.0} and scored["experiment"]["status"] == "done", scored
    await set_greeting(api_client, wf, "Goodbye")  # the draft gets worse
    code, scored = await cli.ajson("eval", "-w", wf, "-d", "Smoke tests", "--min-score", "0.5")
    assert code == 1 and scored["failures"] == ["exact: 0.000 is below 0.5"]
    assert (await cli.ajson("eval", "-w", "greeter", "-d", "Smoke tests", "--min-score", "2"))[0] == 2
    assert (await cli.ajson("eval", "-w", "greeter", "-d", "nope"))[0] == 2

    # the release gate on prod refuses the worse draft: a failed check, with the checklist
    code, refused = await cli.ajson("publish", "-w", "greeter")
    assert code == 1 and refused["error"]["status"] == 422 and refused["error"]["checklist"]
    await set_greeting(api_client, wf, "Hello")
    key_file = tmp_path / "prod.key"
    code, out, _ = await cli.arun("publish", "-w", "greeter", "--key-file", str(key_file), "-m", "first")
    assert code == 0 and "is live in prod" in out and str(key_file) in out
    key = key_file.read_text().strip()
    assert key and key not in out and stat.S_IMODE(key_file.stat().st_mode) == 0o600
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    ir = greeter(wf, "Hello")
    ir["nodes"][0]["name"] = "say_hello"  # another version, the same answers
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    assert r.status_code == 200, r.text
    await api_client.request("DELETE", f"/v1/workflows/{wf}/gates/prod")
    code, second = await cli.ajson("publish", "-w", "greeter", "--idempotency-key", "release-2")
    assert code == 0, second
    assert code == 0 and second["status"] == "released" and second["api_key_file"] is None
    again = await cli.ajson("publish", "-w", "greeter", "--idempotency-key", "release-2")  # a retried job: once
    assert again[1]["deployment"]["semver"] == second["deployment"]["semver"]

    code, promoted = await cli.ajson("promote", "-w", "greeter", "--from", "prod", "--to", "staging")
    assert code == 0 and promoted["deployment"]["version_id"] == second["deployment"]["version_id"]
    assert (await cli.ajson("promote", "-w", "greeter", "--to", "staging"))[0] == 2  # from what?

    code, back = await cli.ajson("rollback", "-w", "greeter", "-e", "prod")
    assert code == 0 and back["release"]["action"] == "rollback"
    assert back["deployment"]["semver"] != second["deployment"]["semver"]
    assert (await cli.ajson("rollback", "-w", "greeter", "-e", "nowhere"))[0] == 2
    assert (await cli.ajson("rollback", "-w", "greeter", "-w", "greeter", "-e", "prod"))[0] == 2  # which one?

    code, exported = await cli.ajson("export", "-w", "greeter", str(tmp_path / "greeter.zip"))
    assert code == 0 and (tmp_path / "greeter.zip").read_bytes()[:2] == b"PK" and exported["bytes"] > 100


async def test_runs_tail_follows_a_run_to_its_end(app, api_client, cli):
    wf, _ = await rich_project(api_client)
    await api_client.request("DELETE", f"/v1/workflows/{wf}/gates/prod")
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    started = await api_client.post(
        f"/v1/deployments/{pub['deployment']['id']}/runs",
        json={"input": {"who": "Ada"}},
        headers={"Authorization": f"Bearer {pub['api_key']}"},
    )
    assert started.status_code in (200, 202), started.text
    run_id = started.json()["run_id"]
    code, out, _ = await cli.arun("--output", "json", "runs", "tail", run_id)
    lines = [json.loads(line) for line in out.splitlines()]
    assert code == 0 and lines[-1]["status"] == "success" and lines[-1]["command"] == "runs tail"
    assert any(line.get("event", {}).get("type") == "RUN_FINISHED" for line in lines[:-1]) or lines[-1]["events"] == 0
    code, _, err = await cli.arun("runs", "tail", "run_missing")
    assert code == 1 and "404" in err


async def test_workflows_are_named_by_folder_name_or_id(api_client, cli):
    wf, _ = await rich_project(api_client)
    for given in ("greeter", "Greeter", wf):
        assert (await cli.ajson("validate", "-w", given))[0] == 0
    code, out = await cli.ajson("validate", "-w", "nope")
    assert code == 2 and "it has: greeter" in out["error"]["detail"]
    await api_client.post(f"/v1/projects/{P}/workflows", json={"name": "Greeter"})
    code, out = await cli.ajson("validate", "-w", "greeter")
    assert code == 2 and "give its id" in out["error"]["detail"]
    code, out = await cli.ajson("validate", AGENTCANVAS_PROJECT="Default project")
    assert code == 0 and len(out["workflows"]) == 2


# ------------------------------------------------------------------------------------ scripted answers ----
def test_exit_codes_say_what_went_wrong(monkeypatch):
    monkeypatch.setattr(SyncBase, "_sleep", lambda self, s: None)

    def answer(status: int):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                status, json={"type": "about:blank", "title": "Nope", "detail": "no", "status": status}
            )

        return scripted(handler)

    assert answer(401).run("whoami")[0] == 3
    assert answer(403).run("validate", "-p", "prj_x")[0] == 3
    assert answer(404).run("validate", "-p", "prj_x", "-w", "wf_x")[0] == 1
    assert answer(503).run("whoami")[0] == 4

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    code, out, err = scripted(down).run("--output", "json", "whoami")
    assert code == 4 and json.loads(out)["error"]["code"] == "unreachable"
    assert answer(200).run("frobnicate")[0] == 2
    assert answer(200).run("publish")[0] == 2  # -w is required
    code, _, err = Cli(httpx.MockTransport(down), {"AGENTCANVAS_CONFIG": "/nonexistent/x.json"}).run("whoami")
    assert code == 2 and "AGENTCANVAS_URL" in err
    assert answer(200).run("--version")[0] == 0


def test_the_timeout_is_the_commands_or_the_calls_own():
    seen: list[float] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"]["read"])
        if request.url.path.endswith("/test-cases/run"):
            return httpx.Response(200, json={"passed": 1, "failed": 0, "results": []})
        raise httpx.ReadTimeout("slow", request=request)

    cli = scripted(answer)
    assert cli.run("test", "-w", "wf_1")[0] == 0
    assert cli.run("--timeout", "7", "test", "-w", "wf_1")[0] == 0
    assert cli.run("test", "-w", "wf_1", "--timeout", "8")[0] == 0
    assert cli.run("test", "-w", "wf_1", AGENTCANVAS_TIMEOUT="9")[0] == 0
    assert seen == [1800, 7, 8, 9]
    code, late = cli.json("validate", "-w", "wf_1")
    assert code == 4 and late["error"]["code"] == "timeout" and "--timeout" in late["error"]["detail"]
    assert cli.run("test", "-w", "wf_1", "--timeout", "soon")[0] == 2
    code, out, _ = cli.run("--json", "test", "-w", "wf_1")
    assert code == 0 and json.loads(out)["ok"] is True


def test_login_keeps_the_token_for_its_owner_only_and_never_prints_it(tmp_path):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.headers.get("authorization") != "Bearer act_secret_123":
            return httpx.Response(401, json={"title": "Unauthorized", "detail": "sign in", "status": 401})
        return httpx.Response(
            200,
            json={"id": "usr_1", "email": "ci@example.com", "org_id": "org_1", "role": "builder", "memberships": {}},
        )

    cfg = tmp_path / "home" / "config.json"
    cli = Cli(httpx.MockTransport(handler), {"AGENTCANVAS_CONFIG": str(cfg)})
    code, out, err = cli.run(
        "login", "--url", "https://ac.example/api", "--token-stdin", "-p", "Support", stdin="act_secret_123\n"
    )
    assert code == 0, err
    assert "act_secret_123" not in out + err and "ci@example.com" in out
    assert stat.S_IMODE(cfg.stat().st_mode) == 0o600
    assert json.loads(cfg.read_text()) == {
        "project": "Support",
        "token": "act_secret_123",
        "url": "https://ac.example/api",
    }
    code, out, _ = cli.run("whoami")  # from the saved file
    assert code == 0 and "builder in org_1" in out and seen[-1].url == "https://ac.example/api/v1/me"
    code, out, _ = cli.run("whoami", AGENTCANVAS_TOKEN="act_other")  # the environment comes first
    assert code == 3 and "agentcanvas login" in _
    assert cli.run("logout")[0] == 0 and "token" not in json.loads(cfg.read_text())
    assert cli.run("whoami")[0] == 3
    code, _, err = cli.run("login", "--url", "https://ac.example/api", "--token-stdin", stdin="act_wrong\n")
    assert code == 3 and "token" not in json.loads(cfg.read_text())  # a token that does not work is not saved


def test_a_ci_job_trades_its_identity_token_for_a_service_account_token():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "pipelines.actions.githubusercontent.com":
            assert request.headers["authorization"] == "bearer gh-request-token"
            return httpx.Response(200, json={"value": "gh.oidc.jwt"})
        if request.url.path == "/api/v1/auth/token-exchange":
            body = json.loads(request.content)
            ok = body == {"service_account_id": "sa_ci", "subject_token": "gh.oidc.jwt"}
            if not ok:
                return httpx.Response(401, json={"title": "Unauthorized", "detail": "untrusted", "status": 401})
            return httpx.Response(
                200,
                json={
                    "access_token": "acs_1h",
                    "expires_in": 3600,
                    "expires_at": "x",
                    "token_id": "tok_1",
                    "org_id": "org_1",
                    "token_type": "Bearer",
                },
            )
        assert request.headers["authorization"] == "Bearer acs_1h"
        return httpx.Response(
            200,
            json={
                "id": "usr_sa",
                "email": "sa@x",
                "org_id": "org_1",
                "role": "builder",
                "memberships": {},
                "service_account_id": "sa_ci",
                "scopes": ["workflows:read"],
            },
        )

    github = {
        "AGENTCANVAS_SERVICE_ACCOUNT": "sa_ci",
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://pipelines.actions.githubusercontent.com/idtoken?api-version=2.0",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "gh-request-token",
    }
    cli = scripted(handler)
    code, out, err = cli.run("whoami", **github)
    assert code == 0, err
    assert "sa_ci: builder in org_1" in out and "limited to: workflows:read" in out
    assert seen[0].url.params["audience"] == "https://ac.example"  # the server's address, as the docs say
    assert "gh.oidc.jwt" not in out + err and "acs_1h" not in out + err
    code, out, err = cli.run("whoami", **github, AGENTCANVAS_AUDIENCE="api://agentcanvas")
    assert code == 0 and seen[-3].url.params["audience"] == "api://agentcanvas"

    code, out, err = cli.run("whoami", AGENTCANVAS_SERVICE_ACCOUNT="sa_ci", AGENTCANVAS_ID_TOKEN="forged")
    assert code == 3 and "untrusted" in err
    code, out, err = cli.run("whoami", AGENTCANVAS_SERVICE_ACCOUNT="sa_ci")
    assert code == 2 and "id-token: write" in err


def test_the_commands_of_one_job_share_what_its_identity_token_was_traded_for(tmp_path):
    """The server trades an identity token once: a GitLab job hands the same one to each of its commands."""
    trades: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/token-exchange":
            given = json.loads(request.content)["subject_token"]
            if given in trades:
                detail = "this identity token was traded already"
                return httpx.Response(401, json={"title": "Unauthorized", "detail": detail, "status": 401})
            trades.append(given)
            traded = {"access_token": f"acs_{given}", "expires_in": 3600, "expires_at": "x", "token_id": "tok_1"}
            return httpx.Response(200, json={**traded, "org_id": "org_1", "token_type": "Bearer"})
        assert request.headers["authorization"] == f"Bearer acs_{trades[-1]}"
        return httpx.Response(200, json={"id": "usr_sa", "email": "sa@x", "org_id": "org_1", "role": "builder",
                                         "memberships": {}})  # fmt: skip

    cli = scripted(handler)
    job = {"AGENTCANVAS_SERVICE_ACCOUNT": "sa_ci", "AGENTCANVAS_CONFIG": str(tmp_path / "ac" / "config.json")}
    for _ in range(3):
        code, _, err = cli.run("whoami", **job, AGENTCANVAS_ID_TOKEN="job-1")
        assert code == 0, err
    assert trades == ["job-1"]
    kept = tmp_path / "ac" / "traded.json"
    assert kept.stat().st_mode & 0o777 == 0o600 and '"job-1"' not in kept.read_text()  # never the identity token
    assert cli.run("whoami", **job, AGENTCANVAS_ID_TOKEN="job-2")[0] == 0  # another job's
    assert trades == ["job-1", "job-2"]
    kept.write_text(json.dumps({**json.loads(kept.read_text()), "ends": time.time() + 30}))  # about to end
    code, _, err = cli.run("whoami", **job, AGENTCANVAS_ID_TOKEN="job-2")
    assert code == 3 and "traded already" in err
    assert "one hour of access, and that hour is over. Split the job" in err  # what happened, and what to do
    kept.unlink()  # another tool traded it, or the folder could not be written: no hour that ended
    code, _, err = cli.run("whoami", **job, AGENTCANVAS_ID_TOKEN="job-2")
    assert code == 3 and "AGENTCANVAS_CONFIG" in err and "hour is over" not in err


def test_a_command_that_outlasts_its_identity_token_says_why_it_stops(tmp_path):
    trades: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/token-exchange":
            if trades:
                detail = "this identity token was traded already: it works once"
                return httpx.Response(401, json={"title": "Unauthorized", "detail": detail, "status": 401})
            trades.append("one")
            traded = {"access_token": "acs_1", "expires_in": 0, "expires_at": "x", "token_id": "tok_1"}
            return httpx.Response(200, json={**traded, "org_id": "org_1", "token_type": "Bearer"})
        raise AssertionError(f"sent without a token that lasts: {request.url.path}")

    job = {"AGENTCANVAS_SERVICE_ACCOUNT": "sa_ci", "AGENTCANVAS_CONFIG": str(tmp_path / "ac" / "config.json")}
    code, _, err = scripted(handler).run("whoami", **job, AGENTCANVAS_ID_TOKEN="only-one")
    assert code == 3 and "that hour is over. Split the job" in err and "only-one" not in err


async def test_saved_prompts_are_pulled_and_pushed_as_files(api_client, cli, tmp_path):
    """AIQ-10: a project's saved prompts are files under prompts/, which push brings back with new versions."""
    made = await api_client.post(f"/v1/projects/{P}/prompts", json={"name": "greet", "text": "Hello {{ state.who }}"})
    assert made.status_code == 201, made.text
    folder = tmp_path / "prompts-project"
    code, pulled = await cli.ajson("pull", str(folder))
    assert code == 0 and "prompts/greet.yaml" in pulled["written"]
    path = folder / "prompts/greet.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["versions"].append({"version": 2, "text": "Hi {{ state.who }}"})
    doc["labels"] = {"production": 2}
    path.write_text(yaml.safe_dump(doc))
    code, done = await cli.ajson("push", str(folder), "--apply")
    assert code == 0 and [(i["kind"], i["name"], i["action"]) for i in done["applied"]] == [
        ("prompt", "greet", "update")
    ]
    got = (await api_client.get(f"/v1/projects/{P}/prompts/greet")).json()
    assert (got["latest"], got["labels"]) == (2, {"production": 2})


def test_pull_never_writes_outside_its_folder(tmp_path):
    for path in (
        "../escape.txt",
        "/etc/agentcanvas",
        "workflows/../../x",
        "workflows/.git/hooks/post-checkout",
        "notes/elsewhere.txt",
        "C:/x",
        "workflows\\..\\x",
    ):

        def handler(request: httpx.Request, path: str = path) -> httpx.Response:
            return httpx.Response(200, json={"files": {"agentcanvas.yaml": "format: 1\n", path: "pwned"}})

        folder = tmp_path / "f"
        code, _, err = scripted(handler).run("pull", str(folder), "-p", "prj_x")
        assert code == 1 and ("will not write" in err or "outside" in err), (path, err)
        assert not list(tmp_path.rglob("*escape*")) and not (tmp_path / "x").exists()
        assert not folder.exists() or not any(folder.iterdir())  # nothing written at all

    folder = tmp_path / "linked"
    (folder / "workflows").mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    (folder / "workflows" / "greeter").symlink_to(tmp_path / "outside")

    def linked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"files": {"workflows/greeter/workflow.ir.json": "{}"}})

    code, _, err = scripted(linked).run("pull", str(folder), "-p", "prj_x")
    assert code == 1 and "symbolic link" in err and not list((tmp_path / "outside").iterdir())
    assert cli_files.local(folder) == {}  # nor read through one


async def test_pull_and_push_carry_the_organisation_library_pin(api_client, cli, tmp_path):
    """FIX-2 (DEV-9b follow-up): pull writes the pinned library version into agentcanvas.yaml (the tag, not the
    library's files); push with another tag pins that version in the project."""
    from test_library import FMT_V2, first_version, pin, publish, put

    await first_version(api_client)
    await pin(api_client, P, "v1")
    folder = tmp_path / "pinned"
    code, pulled = await cli.ajson("pull", str(folder))
    assert code == 0, pulled
    root = folder / "agentcanvas.yaml"
    assert yaml.safe_load(root.read_text())["library"] == "v1"
    assert not (folder / "org" / "block.yaml").exists() and not (folder / "org" / "scripts").exists()

    await put(api_client, P, "scripts/fmt.py", FMT_V2)
    await publish(api_client, tag="v2", paths=["scripts/fmt.py"])
    root.write_text(root.read_text().replace("library: v1", "library: v2"))
    (folder / "workspace" / "scripts" / "fmt.py").write_text(FMT_V2)  # the project's own copy, pulled with its code
    code, out, _ = await cli.arun("push", str(folder))
    assert code == 0 and "~ library org" in out, out
    code, done = await cli.ajson("push", str(folder), "--apply")
    assert code == 0 and [(i["kind"], i["action"]) for i in done["applied"]] == [("library", "update")], done
    assert (await api_client.get(f"/v1/projects/{P}/library")).json()["tag"] == "v2"
    assert (await cli.ajson("push", str(folder), "--check"))[0] == 0


# --------------------------------------------------------------- run, import, secrets, deployments ----
async def test_run_starts_waits_and_streams(app, api_client, cli):
    wf, _ = await rich_project(api_client)
    code, done = await cli.ajson("run", "-w", "greeter", "--input", '{"who": "Ada"}')
    assert code == 0 and done["status"] == "success" and done["output"]["out"] == "Hello Ada", done
    code, out, _ = await cli.arun("run", "-w", wf, "-i", '{"who": "Bo"}')
    assert code == 0 and json.loads(out)["out"] == "Hello Bo"  # as text: the answer, ready for jq

    code, out, _ = await cli.arun("run", "-w", "greeter", "-i", '{"who": "Cy"}', "--stream", "--json")
    lines = [json.loads(line) for line in out.splitlines()]
    assert code == 0 and lines[-1]["status"] == "success" and lines[-1]["output"]["out"] == "Hello Cy"
    assert lines[-1]["events"] == len(lines) - 1 and any(e["event"]["type"] == "RUN_FINISHED" for e in lines[:-1])

    code, out, _ = await cli.arun("run", "-w", "greeter", "--detach", "-i", '{"who": "Di"}')
    run_id = out.splitlines()[0]
    assert code == 0 and "runs tail" in out
    code, out, _ = await cli.arun("runs", "tail", run_id)
    assert code == 0 and "success" in out.splitlines()[-1]

    for bad in (["-i", "{who"], ["-i", '["Ada"]'], ["--input-file", "/nonexistent.json"], ["--idempotency-key", "k"]):
        assert (await cli.ajson("run", "-w", "greeter", *bad))[0] == 2, bad
    assert (await cli.ajson("run"))[0] == 2  # what?

    # what an environment serves runs with the deployment's own key, taken from the environment only
    await api_client.request("DELETE", f"/v1/workflows/{wf}/gates/prod")
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    code, out = await cli.ajson("run", "-w", "greeter", "-e", "prod")
    assert code == 2 and "AGENTCANVAS_DEPLOYMENT_KEY" in out["error"]["detail"]
    keyed = {"AGENTCANVAS_DEPLOYMENT_KEY": pub["api_key"]}
    args = ["-w", "greeter", "-e", "prod", "-i", '{"who": "Eve"}', "--idempotency-key", "job-1"]
    code, one = await cli.ajson("run", *args, **keyed)
    assert code == 0 and one["output"]["out"] == "Hello Eve" and one["deployment_id"] == pub["deployment"]["id"]
    assert (await cli.ajson("run", *args, **keyed))[1]["run_id"] == one["run_id"]  # a retried job: once
    code, out, _ = await cli.arun(
        "run", "--deployment", pub["deployment"]["id"], "-i", '{"who": "Flo"}', "--stream", "--json", **keyed
    )
    assert code == 0 and json.loads(out.splitlines()[-1])["output"]["out"] == "Hello Flo" and pub["api_key"] not in out
    assert (await cli.ajson("run", "-w", "greeter", "-e", "nowhere", **keyed))[0] == 2


def test_run_says_how_the_run_ended_and_how_long_it_waited():
    status = "running"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert json.loads(request.content) == {"input": {"q": 1}, "stream": False}  # from standard input
            return httpx.Response(202, json={"run_id": "run_1", "thread_id": "t1"})
        if request.url.path.endswith("/threads/t1"):
            pause = [{"id": "i1", "value": "Approve?"}]
            return httpx.Response(200, json={"values": {"draft": "x"}, "interrupts": pause})
        error = "model refused" if status == "error" else None
        return httpx.Response(200, json={"id": "run_1", "thread_id": "t1", "status": status, "error": error})

    def run(*more: str) -> tuple[int, dict[str, Any], str]:
        argv = ["run", "-w", "wf_1", "--input-file", "-", *more]
        code, out, _ = scripted(handler).run(*argv, "--json", stdin='{"q": 1}')
        _, text, err = scripted(handler).run(*argv, stdin='{"q": 1}')
        return code, json.loads(out), text + err

    code, out, text = run("--wait", "0")
    assert code == 1 and out["error"]["code"] == "timeout" and out["run_id"] == "run_1" and "still running" in text
    status = "error"
    code, out, text = run()
    assert code == 1 and out["error"] == {"code": "run-error", "detail": "model refused"} and "model refused" in text
    status = "interrupted"  # waits for a person: not a failure, and it says for what
    code, out, text = run()
    assert code == 0 and out["interrupts"][0]["id"] == "i1" and "waits for an answer in conversation t1" in text


async def test_import_makes_a_project_from_the_files(api_client, cli, tmp_path):
    await rich_project(api_client)
    folder = str(tmp_path / "support")
    assert (await cli.arun("pull", folder))[0] == 0
    code, made = await cli.ajson("import", folder, "--name", "Support two", "--idempotency-key", "import-1")
    assert code == 0 and made["project_id"].startswith("prj_") and made["name"] == "Support two", made
    assert any(i["kind"] == "secret" for i in made["skipped"])  # what is left to do
    again = await cli.ajson("import", folder, "--name", "Support two", "--idempotency-key", "import-1")
    assert again[1]["project_id"] == made["project_id"]
    code, out, _ = await cli.arun("import", folder, "--name", "Support three")
    assert code == 0 and "New project Support three" in out and "to do: secret" in out
    code, taken = await cli.ajson("import", folder, "--name", "Support two")
    assert code == 1 and taken["error"]["status"] == 409
    assert (await cli.ajson("import", str(tmp_path / "empty")))[0] == 2


async def test_a_secrets_value_never_comes_from_an_argument(app, api_client, cli):
    value = "sk-live-9f8e7d"
    code, out, err = await asyncio.to_thread(cli.run, "secrets", "set", "SMTP_PASSWORD", stdin=value + "\n")
    assert code == 0 and value not in out + err
    code, out = await cli.ajson("secrets", "set", "API_KEY", "--from-env", "CI_KEY", "-e", "prod", CI_KEY=value)
    assert code == 0 and out["environment"] == "prod" and value not in json.dumps(out)
    assert app.state.projects.secrets.get(P, {}).get("SMTP_PASSWORD") == value  # the newline is echo's
    code, listed = await cli.ajson("secrets", "list")
    assert {(s["name"], s["environment"]) for s in listed["secrets"]} >= {("SMTP_PASSWORD", None), ("API_KEY", "prod")}
    assert value not in json.dumps(listed)
    assert (await cli.arun("secrets", "set", "API_KEY", value))[0] == 2  # an argument is refused
    assert (await cli.arun("secrets", "set", "API_KEY", "--from-env", "UNSET"))[0] == 2
    assert (await asyncio.to_thread(cli.run, "secrets", "set", "API_KEY", stdin="\n"))[0] == 2


async def test_deployments_are_listed_and_a_waiting_release_decided(api_client, cli, tmp_path):
    wf, _ = await rich_project(api_client)
    await api_client.request("DELETE", f"/v1/workflows/{wf}/gates/prod")
    rule = {"required_approvals": 1, "allow_self": True}
    assert (await api_client.put("/v1/org/environments/prod/rule", json=rule)).status_code == 200
    code, asked = await cli.ajson("publish", "-w", "greeter")
    assert code == 0 and asked["status"] == "pending"
    code, listed = await cli.ajson("deployments", "list")
    assert code == 0 and listed["command"] == "deployments list" and listed["deployments"] == []
    assert [r["id"] for r in listed["requests"]] == [asked["request"]["id"]]

    code, out = await cli.ajson("deployments", "reject", asked["request"]["id"], "-m", "not yet")
    assert code == 0 and out["status"] == "rejected"
    asked = (await cli.ajson("publish", "-w", "greeter"))[1]
    key_file = tmp_path / "prod.key"
    code, out = await cli.ajson("deployments", "approve", asked["request"]["id"], "--key-file", str(key_file))
    assert code == 0 and out["status"] == "released" and out["deployment"]["environment"] == "prod", out
    assert key_file.read_text().strip() and key_file.read_text().strip() not in json.dumps(out)
    code, text, _ = await cli.arun("deployments", "list", "-w", "greeter")
    assert code == 0 and text.startswith("greeter  prod  ")
    assert (await cli.ajson("deployments", "approve", "rrq_missing"))[0] == 1

    ir = greeter(wf, "Hello")
    ir["nodes"][0]["name"] = "say_hello"  # another version, the same answers
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    asked = (await cli.ajson("publish", "-w", "greeter"))[1]
    assert (await cli.ajson("deployments", "approve", asked["request"]["id"]))[0] == 0
    code, back = await cli.ajson("deployments", "rollback", "-w", "greeter", "-e", "prod")
    assert code == 0 and back["deployment"]["semver"] == out["deployment"]["semver"]


async def test_a_breaking_change_is_published_and_said(api_client, cli):
    wf = await make_greeter(api_client)
    code, text, _ = await cli.arun("publish", "-w", "greeter")
    assert code == 0 and "warning" not in text
    ir = greeter(wf, "Hello")
    ir["state"]["channels"][1]["io"] = "private"  # callers read `out`
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    assert r.status_code == 200, r.text
    code, text, _ = await cli.arun("publish", "-w", "greeter")
    assert code == 0 and "1.1.0 is live in prod" in text
    assert "warning: contract: 2 breaking change(s) vs v1.0.0\n" in text
    assert "  output field 'out' was removed\n" in text


def test_an_api_token_cannot_approve_and_is_told_where_to():
    def handler(request: httpx.Request) -> httpx.Response:
        detail = "sign in to approve a release: an API token cannot"
        return httpx.Response(403, json={"title": "Forbidden", "status": 403, "detail": detail})

    code, _, err = scripted(handler).run("deployments", "approve", "rrq_1")
    assert code == 3 and "an API token cannot" in err and "https://ac.example/inbox" in err
