"""`agentcanvas`: the command line (docs/user-guide/cli.md).

Every command answers text, or with `--output json` one JSON document (`runs tail`: one JSON line per event, then the
result). `{"command": …, "ok": …}` lead it; an error is `{"ok": false, "error": {status, code, title, detail, …}}`.
The exit code says how it went (`EXIT`): 0 done, 1 a check failed or the server refused, 2 asked wrongly, 3 not
signed in or not allowed, 4 the server could not be reached or failed."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn, TextIO, cast
from urllib.parse import quote

import httpx
from agentcanvas_client import ApiError, Client
from agentcanvas_client.models import ManifestApplyIn

from . import __version__, config, files
from .config import NotSignedIn, Usage

OK, FAILED, USAGE, AUTH, UNAVAILABLE = 0, 1, 2, 3, 4
EXIT = {
    OK: "done",
    FAILED: "a check failed, or the server refused the request",
    USAGE: "asked wrongly, or something the command needs is missing",
    AUTH: "not signed in, or not allowed",
    UNAVAILABLE: "the server could not be reached, or failed",
}
USER_AGENT = {"User-Agent": f"agentcanvas-cli/{__version__}"}
TERMINAL_RUN = {"success": OK, "interrupted": OK, "error": FAILED, "cancelled": FAILED}


@dataclass
class Result:
    code: int = OK
    data: dict[str, Any] = field(default_factory=lambda: {})
    lines: list[str] = field(default_factory=lambda: [])


class _Api(Client):
    """The client, with `--timeout` for every call that has none of its own."""

    call_timeout: float | None = None

    def _prepare(self, method: str, template: str, **kw: Any) -> tuple[dict[str, Any], bool]:
        if kw.get("timeout") is None:
            kw["timeout"] = self.call_timeout
        return super()._prepare(method, template, **kw)


class Ctx:
    """One invocation: its options, environment, output, and (made when first needed) the API client."""

    def __init__(
        self,
        args: argparse.Namespace,
        env: Mapping[str, str],
        out: TextIO,
        err: TextIO,
        transport: httpx.BaseTransport | None,
        sleep: Callable[[float], None],
    ):
        self.args, self.env, self.out, self.err, self.transport, self.sleep = args, env, out, err, transport, sleep
        self.saved = config.load(env)
        self._api: Client | None = None
        self._traded: Client | None = None
        self._project: str | None = None

    @property
    def json(self) -> bool:
        return getattr(self.args, "output", None) == "json"

    def setting(self, option: str, variable: str, key: str) -> str | None:
        return getattr(self.args, option, None) or self.env.get(variable) or self.saved.get(key) or None

    def url(self) -> str:
        url = self.setting("url", "AGENTCANVAS_URL", "url")
        if not url:
            raise Usage(
                "which server? Set AGENTCANVAS_URL (e.g. https://agentcanvas.example.com/api) or run "
                "`agentcanvas login --url …`"
            )
        if not url.startswith(("https://", "http://")):
            raise Usage(f"the server's address starts with https:// (got {url[:100]!r})")
        return url.rstrip("/")

    def client(self, token: str | Callable[[], str] | None) -> Client:
        org = self.setting("org", "AGENTCANVAS_ORG", "org")
        api = _Api(self.url(), token=token or "", org_id=org, transport=self.transport, headers=USER_AGENT)
        api.call_timeout = self.timeout()
        return api

    def timeout(self) -> float | None:
        """`--timeout` or AGENTCANVAS_TIMEOUT, in seconds; None: the client's own for each call."""
        given = getattr(self.args, "call_timeout", None) or self.env.get("AGENTCANVAS_TIMEOUT")
        if given is None or given == "":
            return None
        try:
            seconds = float(given)
        except ValueError:
            seconds = 0
        if not 0 < seconds < float("inf"):
            raise Usage(f"--timeout {given!r}: a number of seconds above 0")
        return seconds

    def token(self) -> str | Callable[[], str] | None:
        """The credential: AGENTCANVAS_TOKEN, a service account's token traded for the job's identity token (and
        traded again before it ends: a command may work for longer than an hour), or the one `login` saved."""
        if token := self.env.get("AGENTCANVAS_TOKEN"):
            return token.strip()
        if account := self.env.get("AGENTCANVAS_SERVICE_ACCOUNT"):
            audience = self.env.get("AGENTCANVAS_AUDIENCE") or config.origin(self.url())
            try:
                traded = Client.from_workload_identity(
                    self.url(),
                    service_account_id=account,
                    subject_token=lambda: config.subject_token(self.env, audience, self.transport),
                    transport=self.transport,
                    org_id=self.setting("org", "AGENTCANVAS_ORG", "org"),
                    headers=USER_AGENT,
                )
            except ApiError as e:
                if e.status in (400, 401, 403, 422):
                    raise NotSignedIn(
                        f"the server did not trade the identity token for {account}: {e.detail or e.title}"
                    ) from None
                raise
            self._traded = traded
            return cast(Callable[[], str], traded.token)
        return self.saved.get("token")

    @property
    def api(self) -> Client:
        if self._api is None:
            self._api = self.client(self.token())
        return self._api

    def close(self) -> None:
        for client in (self._api, self._traded):
            if client is not None:
                client.close()

    # -------------------------------------------------------------------------------------------- names ----
    def project(self) -> str:
        """The project's id: `--project`, AGENTCANVAS_PROJECT or login's, by id or name; else the only one."""
        if self._project:
            return self._project
        given = self.setting("project", "AGENTCANVAS_PROJECT", "project")
        if given and given.startswith("prj_"):
            self._project = given
            return given
        projects = list(self.api.iter_list_projects(limit=100))
        if given:
            found = [p for p in projects if p["name"] == given] or [
                p for p in projects if p["name"].casefold() == given.casefold()
            ]
            if len(found) != 1:
                names = ", ".join(sorted(p["name"] for p in projects)) or "none"
                raise Usage(f"no single project is called {given!r} (yours: {names}); give its id (prj_…)")
            self._project = found[0]["id"]
        elif len(projects) == 1:
            self._project = projects[0]["id"]
        else:
            names = ", ".join(sorted(p["name"] for p in projects)) or "none"
            raise Usage(f"which project? Give --project or set AGENTCANVAS_PROJECT (yours: {names})")
        return self._project

    def workflows(self) -> list[tuple[str, str]]:
        """The project's workflows as (id, folder), in the manifest's folder names."""
        rows = list(self.api.iter_list_workflows(self.project(), limit=100))
        return [(w["id"], slug(w["name"])) for w in rows]

    def workflow(self, given: str) -> tuple[str, str]:
        """(id, name) of a workflow given by id (wf_…), by its folder in the manifest, or by its name."""
        if given.startswith("wf_"):
            return given, given
        rows = list(self.api.iter_list_workflows(self.project(), limit=100))
        found = [w for w in rows if slug(w["name"]) == given or w["name"] == given]
        if not found:
            names = ", ".join(sorted(slug(w["name"]) for w in rows)) or "none"
            raise Usage(f"the project has no workflow {given!r} (it has: {names})")
        if len(found) > 1:
            raise Usage(f"several workflows are called {given!r}: give its id (wf_…)")
        return found[0]["id"], slug(found[0]["name"])

    def one(self) -> tuple[str, str]:
        """The one workflow a command acts on (`-w` once)."""
        given: list[str] = self.args.workflow
        if len(given) != 1:
            raise Usage(f"one workflow: -w was given {len(given)} times")
        return self.workflow(given[0])

    def chosen(self) -> list[tuple[str, str]]:
        given: list[str] = getattr(self.args, "workflow", None) or []
        return [self.workflow(w) for w in given] if given else self.workflows()


def slug(name: str) -> str:
    """A workflow's folder in a manifest (as the server names it: services/gitsync.py `slug`)."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50].strip("-") or "workflow"


# ------------------------------------------------------------------------------------------- commands ----
def cmd_login(ctx: Ctx) -> Result:
    url = ctx.url()
    token = ctx.env.get("AGENTCANVAS_TOKEN")
    if ctx.args.token_stdin:
        token = (ctx.args.stdin or sys.stdin).readline().strip()
    elif not token and not ctx.env.get("AGENTCANVAS_SERVICE_ACCOUNT"):
        import getpass

        if not sys.stdin.isatty():
            raise Usage("no token: pipe it with --token-stdin, or set AGENTCANVAS_TOKEN")
        token = getpass.getpass("API token (act_… or acs_…): ").strip()
    if ctx.env.get("AGENTCANVAS_SERVICE_ACCOUNT") and not token:
        credential, keep = ctx.token(), None  # checks the trade works; a traded token lasts an hour: not kept
    else:
        credential = keep = token
    with ctx.client(credential) as api:
        me = api.me()
    saved = {
        **ctx.saved,
        "url": url,
        "token": keep,
        "project": ctx.args.project or ctx.saved.get("project"),
        "org": ctx.args.org or ctx.saved.get("org"),
    }
    path = config.save(ctx.env, cast(dict[str, str | None], saved))
    who = me.get("service_account_id") or me["email"]
    data = {
        "url": url,
        "user": who,
        "org_id": me["org_id"],
        "role": me["role"],
        "config": str(path),
        "token_saved": bool(keep),
    }
    return Result(
        OK,
        data,
        [
            f"Signed in to {url} as {who} ({me['role']} in {me['org_id']}).",
            f"Saved in {path}" + ("" if keep else " (the address only: the traded token is not kept)"),
        ],
    )


def cmd_logout(ctx: Ctx) -> Result:
    if "token" in ctx.saved:
        path = config.save(ctx.env, {k: v for k, v in ctx.saved.items() if k != "token"})
        return Result(OK, {"config": str(path), "removed": True}, [f"The token is removed from {path}."])
    return Result(OK, {"removed": False}, ["No token was saved."])


def cmd_whoami(ctx: Ctx) -> Result:
    me = ctx.api.me()
    data = {
        k: me.get(k)
        for k in ("id", "email", "org_id", "role", "service_account_id", "scopes", "project_ids", "environments")
    }
    lines = [f"{me.get('service_account_id') or me['email']}: {me['role']} in {me['org_id']}"]
    if me.get("scopes"):
        lines.append(f"  limited to: {', '.join(me.get('scopes') or [])}")
    return Result(OK, data, lines)


def cmd_pull(ctx: Ctx) -> Result:
    root = Path(ctx.args.dir)
    project = ctx.project()
    got = cast(dict[str, Any], ctx.api.get_manifest(project, format="json"))
    manifest = cast(dict[str, str], got["files"])
    try:
        written, unchanged, stale = files.write(root, manifest, clean=ctx.args.clean)
    except files.BadPath as e:
        return Result(FAILED, {"error": {"detail": str(e)}}, [str(e)])
    data = {
        "project_id": project,
        "dir": str(root),
        "written": written,
        "unchanged": len(unchanged),
        "stale": stale,
        "removed": stale if ctx.args.clean else [],
    }
    lines = [f"{project} -> {root}: {len(written)} written, {len(unchanged)} unchanged"]
    lines += [f"  wrote {p}" for p in written]
    if stale:
        verb = "removed" if ctx.args.clean else "not in the project (remove with --clean)"
        lines += [f"  {verb}: {p}" for p in stale]
    return Result(OK, data, lines)


SIGN = {"create": "+", "update": "~", "delete": "-", "none": " "}


def plan_lines(plan: Mapping[str, Any]) -> list[str]:
    lines: list[str] = []
    for item in cast(list[dict[str, Any]], plan["items"]):
        if item["action"] == "none":
            continue
        line = f"{SIGN[item['action']]} {item['kind']} {item['name']}"
        if item.get("skipped"):
            line += f"  (skipped: {item['skipped']})"
        elif item.get("note"):
            line += f"  ({item['note']})"
        lines.append(line)
        lines += [f"      {d['path']}" for d in cast(list[dict[str, Any]], item.get("diff") or [])[:20]]
    summary = cast(dict[str, int], plan.get("summary") or {})
    lines.append(", ".join(f"{n} {k}" for k, n in summary.items() if n) or "nothing to change")
    lines += [f"warning: {w}" for w in cast(list[str], plan.get("warnings") or [])]
    return lines


def changes(plan: Mapping[str, Any]) -> int:
    return sum(1 for i in cast(list[dict[str, Any]], plan["items"]) if i["action"] != "none" and not i.get("skipped"))


def cmd_push(ctx: Ctx) -> Result:
    root = Path(ctx.args.dir)
    try:
        manifest = files.read(root)
    except (FileNotFoundError, ValueError) as e:
        raise Usage(str(e)) from None
    project = ctx.project()
    prune = bool(ctx.args.prune)
    plan = cast(dict[str, Any], ctx.api.plan_manifest(project, {"files": manifest, "prune": prune}))
    data: dict[str, Any] = {"project_id": project, "plan": plan, "changes": changes(plan), "applied": None}
    lines = plan_lines(plan)
    if not ctx.args.apply:
        lines.append(f"plan {plan['plan_hash']}")
        failed = ctx.args.check and data["changes"] > 0
        if failed:
            lines.append("The project differs from the files.")
        return Result(FAILED if failed else OK, data, lines)
    if ctx.args.plan_hash and ctx.args.plan_hash != plan["plan_hash"]:
        lines.append(f"The plan is no longer the reviewed one ({ctx.args.plan_hash[:12]}…): review the plan again.")
        return Result(FAILED, data | {"error": {"code": "plan-changed", "detail": "the plan changed"}}, lines)
    if data["changes"] == 0:
        lines.append("Nothing to apply.")
        return Result(OK, data | {"applied": []}, lines)
    body: ManifestApplyIn = {"files": manifest, "prune": prune, "plan_hash": plan["plan_hash"]}
    done = cast(dict[str, Any], ctx.api.apply_manifest(project, body, idempotency_key=ctx.args.idempotency_key))
    applied = cast(list[dict[str, Any]], done["applied"])
    data["applied"], data["skipped"] = applied, done["skipped"]
    lines.append(f"Applied {len(applied)} change{'s' * (len(applied) != 1)}.")
    lines += [f"  {i['kind']} {i['name']}: {i['note']}" for i in applied if i.get("note")]
    return Result(OK, data, lines)


def cmd_validate(ctx: Ctx) -> Result:
    out: list[dict[str, Any]] = []
    lines: list[str] = []
    errors = 0
    for wf_id, name in ctx.chosen():
        diags = cast(list[dict[str, Any]], ctx.api.validate_workflow(wf_id))
        bad = [d for d in diags if d["severity"] == "error"]
        errors += len(bad)
        out.append({"workflow": name, "workflow_id": wf_id, "ok": not bad, "diagnostics": diags})
        lines.append(f"{'ok  ' if not bad else 'FAIL'} {name}")
        for d in diags:
            where = d.get("node_id") or d.get("edge_id") or d.get("path") or ""
            lines.append(f"      {d['severity']} {d['code']}{f' at {where}' if where else ''}: {d['message']}")
    return Result(FAILED if errors else OK, {"workflows": out, "errors": errors}, lines)


def cmd_test(ctx: Ctx) -> Result:
    out: list[dict[str, Any]] = []
    lines: list[str] = []
    failed = 0
    for wf_id, name in ctx.chosen():
        body: dict[str, Any] = {"version": ctx.args.version} if ctx.args.version else {}
        got = ctx.api.run_test_cases(wf_id, cast(Any, body))
        failed += got["failed"]
        out.append(
            {
                "workflow": name,
                "workflow_id": wf_id,
                "passed": got["passed"],
                "failed": got["failed"],
                "results": got["results"],
            }
        )
        lines.append(f"{name}: {got['passed']} passed, {got['failed']} failed")
        for r in got["results"]:
            lines.append(f"  {'ok  ' if r['passed'] else 'FAIL'} {r['name']}")
            lines += [f"        {f}" for f in r.get("failures") or []]
    return Result(FAILED if failed else OK, {"workflows": out, "failed": failed}, lines)


def _thresholds(given: Sequence[str]) -> dict[str, float]:
    """`--min-score 0.8` (every evaluator) and `--min-score exact=0.9` (one)."""
    out: dict[str, float] = {}
    for item in given:
        name, _, value = item.rpartition("=")
        try:
            score = float(value)
        except ValueError:
            raise Usage(f"--min-score {item!r}: a number from 0 to 1, or EVALUATOR=NUMBER") from None
        if not 0 <= score <= 1:
            raise Usage(f"--min-score {item!r}: a number from 0 to 1")
        out[name or "*"] = score
    return out


def cmd_eval(ctx: Ctx) -> Result:
    wf_id, name = ctx.one()
    datasets = list(ctx.api.iter_list_datasets(wf_id, limit=100))
    found = [d for d in datasets if ctx.args.dataset in (d["id"], d["name"])]
    if len(found) != 1:
        names = ", ".join(sorted(d["name"] for d in datasets)) or "none"
        raise Usage(f"workflow {name} has no single dataset {ctx.args.dataset!r} (it has: {names})")
    minimum = _thresholds(ctx.args.min_score or [])
    body: dict[str, Any] = {"dataset_id": found[0]["id"]}
    if ctx.args.split:
        body["split"] = ctx.args.split
    exp = ctx.api.start_experiment(wf_id, cast(Any, body))
    deadline = time.monotonic() + ctx.args.timeout
    while exp["status"] == "running":
        if time.monotonic() > deadline:
            data = {
                "experiment": exp,
                "error": {"code": "timeout", "detail": f"still running after {ctx.args.timeout} s"},
            }
            return Result(FAILED, data, [f"Experiment {exp['id']} is still running after {ctx.args.timeout} s."])
        ctx.sleep(ctx.args.poll)
        exp = ctx.api.get_experiment(exp["id"])
    lines = [f"Experiment {exp['id']} on {name} with {found[0]['name']}: {exp['status']}"]
    failures: list[str] = []
    if exp["status"] != "done":
        failures.append(f"the experiment ended {exp['status']}" + (f": {exp['error']}" if exp.get("error") else ""))
    scores: dict[str, float | None] = {}
    for target in exp["summary"]:
        lines.append(
            f"  {target['label']}: pass rate {_pct(target['pass_rate'])}, {target['errors']} errors, "
            f"{target['completed']}/{target['examples']} completed"
        )
        for ev in target["evaluators"]:
            scores[ev["evaluator"]] = ev["mean"]
            lines.append(f"    {ev['evaluator']}: {_num(ev['mean'])}")
    for evaluator, floor in minimum.items():
        names = list(scores) if evaluator == "*" else [evaluator]
        if evaluator != "*" and evaluator not in scores:
            failures.append(
                f"no evaluator {evaluator!r} scored this experiment (it has: {', '.join(scores) or 'none'})"
            )
        for n in names:
            got = scores.get(n)
            if n in scores and (got is None or got < floor):
                failures.append(f"{n}: {_num(got)} is below {floor}")
    lines += [f"FAIL {f}" for f in failures]
    data = {
        "workflow": name,
        "workflow_id": wf_id,
        "experiment": exp,
        "scores": scores,
        "min_scores": minimum,
        "failures": failures,
    }
    return Result(FAILED if failures else OK, data, lines)


def _pct(v: float | None) -> str:
    return "-" if v is None else f"{v:.0%}"


def _num(v: float | None) -> str:
    return "no score" if v is None else f"{v:.3f}"


def _released(ctx: Ctx, got: Mapping[str, Any], verb: str) -> Result:
    """The answer of publish or promote: released (with a new key, kept only in --key-file), or waiting (202)."""
    if "request" in got:  # the environment's rule asks for approvals
        req = cast(dict[str, Any], got["request"])
        data = {"status": "pending", "request": req, "checklist": got.get("checklist") or []}
        return Result(
            OK,
            data,
            [
                f"{verb.capitalize()} of {req['semver']} to {req['environment']} waits for approval "
                f"({req['required_approvals']} needed): request {req['id']}."
            ],
        )
    dep = cast(dict[str, Any], got["deployment"])
    data: dict[str, Any] = {
        "status": "released",
        "deployment": dep,
        "checklist": got.get("checklist") or [],
        "api_key_file": None,
    }
    lines = [f"{dep['semver']} is live in {dep['environment']} ({dep['id']}): {dep['endpoint']}"]
    if key := got.get("api_key"):  # shown once: never printed (CI logs keep everything)
        if path := getattr(ctx.args, "key_file", None):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(str(key) + "\n")
            data["api_key_file"] = path
            lines.append(f"Its new API key is in {path}.")
        else:
            lines.append(
                "A new API key was made and is not shown: give --key-file to keep it, or make another "
                "under the deployment's keys."
            )
    return Result(OK, data, lines)


def cmd_publish(ctx: Ctx) -> Result:
    wf_id, _ = ctx.one()
    body: dict[str, Any] = {"environment": ctx.args.environment}
    if ctx.args.message:
        body["message"] = ctx.args.message
    if ctx.args.override_reason:
        body["override_reason"] = ctx.args.override_reason
    got = ctx.api.publish(wf_id, cast(Any, body), idempotency_key=ctx.args.idempotency_key)
    return _released(ctx, cast(dict[str, Any], got), "publish")


def cmd_promote(ctx: Ctx) -> Result:
    wf_id, _ = ctx.one()
    if bool(ctx.args.from_environment) == bool(ctx.args.version):
        raise Usage("promote what: give --from ENVIRONMENT or --version VERSION")
    body: dict[str, Any] = {"to_environment": ctx.args.to}
    for key, value in (
        ("from_environment", ctx.args.from_environment),
        ("version", ctx.args.version),
        ("message", ctx.args.message),
        ("override_reason", ctx.args.override_reason),
    ):
        if value:
            body[key] = value
    got = ctx.api.promote(wf_id, cast(Any, body), idempotency_key=ctx.args.idempotency_key)
    return _released(ctx, cast(dict[str, Any], got), "promotion")


def cmd_rollback(ctx: Ctx) -> Result:
    wf_id, name = ctx.one()
    deps = [d for d in ctx.api.list_deployments(wf_id) if d["environment"] == ctx.args.environment]
    if not deps:
        raise Usage(f"{name} has no deployment in {ctx.args.environment}")
    body: dict[str, Any] = {}
    if ctx.args.version:
        body["version"] = ctx.args.version
    if ctx.args.message:
        body["message"] = ctx.args.message
    got = ctx.api.rollback(deps[0]["id"], body=cast(Any, body), idempotency_key=ctx.args.idempotency_key)
    dep, rel = got["deployment"], got["release"]
    data = {"status": "rolled_back", "deployment": dep, "release": rel}
    return Result(OK, data, [f"{ctx.args.environment} serves {dep['semver']} again (was {rel['previous_semver']})."])


def cmd_runs_tail(ctx: Ctx) -> Result:
    run_id: str = ctx.args.run_id
    events = 0
    try:
        with ctx.api.run_events(run_id, after=ctx.args.after) as stream:
            for event in stream:
                events += 1
                try:
                    body = event.json()
                except ValueError:
                    body = {"data": event.data}
                if ctx.json:
                    ctx.out.write(json.dumps({"event": body}, separators=(",", ":"), default=str) + "\n")
                else:
                    ctx.out.write(_event_line(body) + "\n")
                ctx.out.flush()
    except ApiError as e:
        if e.status != 404:
            raise
        # not followed here (it ended a while ago, or runs on another server): its outcome, when it has one
        run = ctx.api.get_run(run_id)
        if run["status"] == "running":
            raise
    run = ctx.api.get_run(run_id)
    code = TERMINAL_RUN.get(run["status"], FAILED)
    data = {
        "run_id": run_id,
        "status": run["status"],
        "error": run.get("error"),
        "events": events,
        "thread_id": run["thread_id"],
    }
    return Result(code, data, [f"run {run_id}: {run['status']}" + (f" ({run['error']})" if run.get("error") else "")])


def _event_line(ev: Mapping[str, Any]) -> str:
    kind = str(ev.get("type") or "event")
    bits = [kind]
    for key in ("stepName", "node_id", "messageId", "delta", "message", "error"):
        if ev.get(key) is not None:
            bits.append(f"{key}={str(ev[key])[:200]}")
    return " ".join(bits)


def cmd_export(ctx: Ctx) -> Result:
    wf_id, name = ctx.one()
    query = {"framework": ctx.args.framework, "target": ctx.args.target, "version": ctx.args.version}
    data = ctx.api.request("GET", f"/v1/workflows/{quote(wf_id, safe='')}/export.zip", query=query)
    if not isinstance(data, bytes):
        raise ApiError(502, {"title": "not a zip", "detail": "the server did not answer a zip file"})
    path = Path(ctx.args.path or f"{name}-{ctx.args.framework or 'export'}.zip")
    path.write_bytes(data)
    return Result(
        OK,
        {"workflow": name, "workflow_id": wf_id, "file": str(path), "bytes": len(data)},
        [f"{name} exported to {path} ({len(data)} bytes)."],
    )


# ------------------------------------------------------------------------------------------- the parser ----
class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(Parser.err or sys.stderr)
        raise Usage(message)

    err: TextIO | None = None  # where usage goes (main's stderr)


def _common(p: argparse.ArgumentParser, top: bool, timeout: bool = True) -> None:
    d: Any = None if top else argparse.SUPPRESS  # given before or after the command
    p.add_argument("--url", default=d, help="the server's API address (AGENTCANVAS_URL), e.g. https://host/api")
    p.add_argument("--project", "-p", default=d, help="the project, by id or name (AGENTCANVAS_PROJECT)")
    p.add_argument("--org", default=d, help="the organisation to act in, by id (AGENTCANVAS_ORG)")
    p.add_argument("--output", choices=("text", "json"), default=d, help="text (default) or one JSON document")
    p.add_argument("--json", dest="output", action="store_const", const="json", default=argparse.SUPPRESS,
                   help="the same as --output json")  # fmt: skip
    if timeout:  # (`eval` has a --timeout of its own: how long to wait for the experiment)
        p.add_argument("--timeout", dest="call_timeout", metavar="SECONDS", default=d,
                       help="how long to wait for each answer (AGENTCANVAS_TIMEOUT; default: 30, and up to 30 minutes "
                       "where the server runs tests or a workflow before it answers)")  # fmt: skip


def parser() -> Parser:
    top = Parser(
        prog="agentcanvas",
        description="The AgentCanvas command line. Exit codes: " + "; ".join(f"{k} {v}" for k, v in EXIT.items()) + ".",
    )
    top.add_argument("--version", action="version", version=f"agentcanvas {__version__}")
    _common(top, True)
    sub = top.add_subparsers(dest="command", metavar="COMMAND", parser_class=Parser)
    sub.required = True

    def command(name: str, fn: Callable[[Ctx], Result], help: str, into: Any = sub) -> Parser:
        p = cast(Parser, into.add_parser(name, help=help, description=help))
        _common(p, False, timeout=name != "eval")
        p.set_defaults(fn=fn)
        return p

    def workflow(p: argparse.ArgumentParser, many: bool = False) -> None:
        help = "a workflow, by its folder in the manifest, its name or its id"
        if many:
            p.add_argument("--workflow", "-w", action="append", help=help + " (repeat; default: every one)")
        else:
            p.add_argument("--workflow", "-w", action="append", required=True, help=help)

    def keyed(p: argparse.ArgumentParser) -> None:
        p.add_argument("--idempotency-key", help="the same key on a retried job does it once (default: a new one)")

    p = command("login", cmd_login, "check a token and save the server's address and the token")
    p.add_argument("--token-stdin", action="store_true", help="read the token from standard input")
    p.set_defaults(stdin=None)  # main(stdin=…) for tests
    command("logout", cmd_logout, "remove the saved token")
    command("whoami", cmd_whoami, "who the credential acts as, and its limits")

    p = command("pull", cmd_pull, "download the project's manifest into a folder (projects as code)")
    p.add_argument("dir", nargs="?", default=".", help="the folder (default: here)")
    p.add_argument("--clean", action="store_true", help="remove manifest files the project no longer has")

    p = command("push", cmd_push, "plan (default) or apply the folder's manifest to the project")
    p.add_argument("dir", nargs="?", default=".", help="the folder (default: here)")
    how = p.add_mutually_exclusive_group()
    how.add_argument("--plan", action="store_true", help="show what applying would change (default)")
    how.add_argument("--apply", action="store_true", help="apply the plan")
    p.add_argument("--prune", action="store_true", help="also delete what the files leave out (secrets never)")
    p.add_argument("--plan-hash", help="apply only if the plan is still this reviewed one")
    p.add_argument("--check", action="store_true", help="exit 1 when the plan has changes (drift)")
    keyed(p)

    p = command("validate", cmd_validate, "validate the workflows' drafts on the server; errors fail")
    workflow(p, many=True)

    p = command("test", cmd_test, "run the workflows' saved test cases; a failed case fails")
    workflow(p, many=True)
    p.add_argument("--version", help="test a version (id or semver) instead of the draft")

    p = command("eval", cmd_eval, "run an experiment on a dataset and check its scores")
    workflow(p)
    p.add_argument("--dataset", "-d", required=True, help="the dataset, by name or id")
    p.add_argument(
        "--min-score",
        action="append",
        metavar="[EVALUATOR=]SCORE",
        help="fail below this mean score (0 to 1), for one evaluator or every one; repeat",
    )
    p.add_argument("--split", help="only the examples of this split")
    p.add_argument("--timeout", type=float, default=1800, help="seconds to wait for it (default 1800)")
    p.add_argument("--poll", type=float, default=3, help=argparse.SUPPRESS)

    p = command("publish", cmd_publish, "publish the draft to an environment (the release checklist first)")
    workflow(p)
    p.add_argument("--environment", "-e", default="prod", help="default: prod")
    p.add_argument("--message", "-m")
    p.add_argument("--override-reason", help="admins: publish although the release gate fails (audited)")
    p.add_argument("--key-file", help="write a new deployment key to this file (it is never printed)")
    keyed(p)

    p = command("promote", cmd_promote, "release what one environment serves, unchanged, to another")
    workflow(p)
    p.add_argument("--from", dest="from_environment", help="the environment whose version to promote")
    p.add_argument("--version", help="or a version, by id or semver")
    p.add_argument("--to", required=True, help="the environment to release to")
    p.add_argument("--message", "-m")
    p.add_argument("--override-reason", help="admins: promote although the release gate fails (audited)")
    p.add_argument("--key-file", help="write a new deployment key to this file (it is never printed)")
    keyed(p)

    p = command("rollback", cmd_rollback, "point an environment back at a version it served before")
    workflow(p)
    p.add_argument("--environment", "-e", required=True)
    p.add_argument("--version", help="by id or semver (default: the release before the current one)")
    p.add_argument("--message", "-m")
    keyed(p)

    runs = sub.add_parser("runs", help="runs: tail", description="runs")
    _common(runs, False)
    rsub = runs.add_subparsers(dest="runs_command", metavar="COMMAND", parser_class=Parser)
    rsub.required = True
    p = command("tail", cmd_runs_tail, "follow a run's events until it ends; a failed run fails", into=rsub)
    p.add_argument("run_id")
    p.add_argument("--after", type=int, help="only events after this sequence number")

    p = command("export", cmd_export, "download a workflow as a project of its (or another) framework")
    workflow(p)
    p.add_argument("--framework", "-f", help="another installed framework (e.g. crewai)")
    p.add_argument("--target", help="where the deploy kit deploys: local, server, kubernetes, cloudrun, aws, azure")
    p.add_argument("--version", help="a version, by id or semver (default: the draft)")
    p.add_argument("path", nargs="?", help="the zip file to write (default: <workflow>-<framework>.zip)")
    return top


def _name(args: argparse.Namespace) -> str:
    return "runs tail" if args.command == "runs" else str(args.command)


def _problem(e: ApiError) -> dict[str, Any]:
    out: dict[str, Any] = {"status": e.status, "code": e.code, "title": e.title, "detail": e.detail}
    if e.errors:
        out["errors"] = e.errors
    if e.problem.get("checklist"):
        out["checklist"] = e.problem["checklist"]
    if e.request_id:
        out["request_id"] = e.request_id
    return out


def _code_of(e: ApiError) -> int:
    if e.status in (401, 403):
        return AUTH
    if e.status == 429 or e.status >= 500:
        return UNAVAILABLE
    return FAILED


def _emit(out: TextIO, err: TextIO, as_json: bool, command: str, result: Result) -> None:
    if as_json:
        doc = {"command": command, "ok": result.code == OK, "exit_code": result.code, **result.data}
        out.write(json.dumps(doc, default=str, ensure_ascii=False) + "\n")  # one line: `runs tail` writes JSON lines
        return
    target = out if result.code == OK else err
    for line in result.lines:
        target.write(line + "\n")


def _error_lines(e: ApiError) -> Iterator[str]:
    yield f"error: {e.status} {e.title}" + (f": {e.detail}" if e.detail else "")
    for err in e.errors[:20]:
        if isinstance(err, dict):
            item = cast(dict[str, Any], err)
            yield f"  {item.get('loc', '')}: {item.get('msg', '')}"
    checklist = cast(list[dict[str, Any]], e.problem.get("checklist") or [])
    for c in checklist:
        if not c.get("ok"):
            yield f"  FAIL {c.get('name')}: {c.get('detail', '')}"
    if e.status == 401:
        yield "Sign in with `agentcanvas login`, or set AGENTCANVAS_TOKEN."


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    stdin: TextIO | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Run one command; returns its exit code (`EXIT`). The keywords are for tests and embedding."""
    out, err = stdout or sys.stdout, stderr or sys.stderr
    environ = dict(os.environ if env is None else env)
    p = parser()
    Parser.err = err
    try:
        args = p.parse_args(list(sys.argv[1:] if argv is None else argv))
    except Usage as e:
        err.write(f"agentcanvas: {e}\n")
        return USAGE
    except SystemExit as e:  # --help, --version
        return int(e.code or 0)
    if not getattr(args, "output", None):
        args.output = environ.get("AGENTCANVAS_OUTPUT") or "text"
    if stdin is not None:
        args.stdin = stdin
    command = _name(args)
    ctx: Ctx | None = None
    try:
        ctx = Ctx(args, environ, out, err, transport, sleep)
        result = cast(Callable[[Ctx], Result], args.fn)(ctx)
    except Usage as e:
        result = Result(USAGE, {"error": {"code": "usage", "detail": str(e)}}, [f"agentcanvas {command}: {e}"])
    except NotSignedIn as e:
        result = Result(AUTH, {"error": {"code": "not-signed-in", "detail": str(e)}}, [f"agentcanvas {command}: {e}"])
    except ApiError as e:
        result = Result(_code_of(e), {"error": _problem(e)}, list(_error_lines(e)))
    except httpx.ReadTimeout:
        detail = "the server did not answer in time: it may still be working (--timeout waits longer)"
        result = Result(UNAVAILABLE, {"error": {"code": "timeout", "detail": detail}}, [f"error: {detail}"])
    except httpx.TransportError as e:
        detail = f"could not reach the server: {type(e).__name__}: {e}"
        result = Result(UNAVAILABLE, {"error": {"code": "unreachable", "detail": detail}}, [f"error: {detail}"])
    finally:
        if ctx is not None:
            ctx.close()
    _emit(out, err, args.output == "json", command, result)
    return result.code


if __name__ == "__main__":
    sys.exit(main())
