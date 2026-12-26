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
TRADED_S = 3600.0  # how long a token traded for an identity token lasts (the server's EXCHANGED_TTL)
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
        self.deployed: Client | None = None  # a client with a deployment's key (`run -e`)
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
        """The credential: AGENTCANVAS_TOKEN, a service account's token traded for the job's identity token, or the one
        `login` saved. The traded one lasts an hour; a command or job that works for longer trades again, which needs
        a new identity token: GitHub Actions gives one each time and a projected file is renewed, but a job that was
        handed a single token (GitLab, Bitbucket) is refused then, and told why (`_refused`)."""
        if token := self.env.get("AGENTCANVAS_TOKEN"):
            return token.strip()
        if account := self.env.get("AGENTCANVAS_SERVICE_ACCOUNT"):
            audience = self.env.get("AGENTCANVAS_AUDIENCE") or config.origin(self.url())
            org = self.setting("org", "AGENTCANVAS_ORG", "org")
            key = None  # GitHub Actions gives a new identity token each time; one the job was handed is traded once
            if self.env.get("AGENTCANVAS_ID_TOKEN") or self.env.get("AGENTCANVAS_ID_TOKEN_FILE"):
                identity = config.subject_token(self.env, audience)
                key = config.traded_key(self.url(), account, org, identity)
                if kept := config.load_traded(self.env, key):
                    return self._kept_or_traded(kept, account, audience, org)
            return self._trade(account, audience, org, key)
        return self.saved.get("token")

    def _kept_or_traded(
        self, kept: tuple[str, float], account: str, audience: str, org: str | None
    ) -> Callable[[], str]:
        """The token an earlier command of the job traded for, and a new trade once it ends (a long command)."""
        later: list[Callable[[], str]] = []

        def token() -> str:
            if not later and time.time() < kept[1] - config.SPARE_S / 2:
                return kept[0]
            if not later:
                later.append(self._trade(account, audience, org, None))
            return later[0]()

        return token

    def _trade(self, account: str, audience: str, org: str | None, key: str | None) -> Callable[[], str]:
        """Trade the job's identity token; with `key`, keep the answer for the job's next commands."""
        asked = time.time()
        try:
            traded = Client.from_workload_identity(
                self.url(),
                service_account_id=account,
                subject_token=lambda: config.subject_token(self.env, audience, self.transport),
                transport=self.transport,
                org_id=org,
                headers=USER_AGENT,
            )
        except ApiError as e:
            over = key is None or config.traded_ended(self.env, key)  # no key: the first trade's hour ended
            raise self._refused(e, account, over) from None
        self._traded = traded
        current = cast(Callable[[], str], traded.token)

        def token() -> str:
            try:
                return current()  # near the hour's end it trades again
            except ApiError as e:
                raise self._refused(e, account, True) from None

        if key is not None:
            config.save_traded(self.env, key, token(), asked + TRADED_S)
        return token

    def _refused(self, e: ApiError, account: str, over: bool) -> Exception:
        """A trade the server refused, in words. `over`: the token of an earlier trade ended."""
        if e.status not in (400, 401, 403, 422):
            return e
        said = f"the server did not trade the identity token for {account}: {e.detail or e.title}"
        handed = self.env.get("AGENTCANVAS_ID_TOKEN") or self.env.get("AGENTCANVAS_ID_TOKEN_FILE")
        if not handed or "traded already" not in (e.detail or ""):
            return NotSignedIn(said)
        if over:
            return NotSignedIn(
                f"{said}. The job's identity token was traded for one hour of access, and that hour is over. Split the "
                "job (each job gets an identity token of its own), or let AGENTCANVAS_ID_TOKEN_FILE name a file that "
                "your platform renews"
            )
        return NotSignedIn(
            f"{said}. Another tool or job used it, or an earlier command could not keep its answer: point "
            "AGENTCANVAS_CONFIG at a folder that can be written and that the job's commands share"
        )

    @property
    def api(self) -> Client:
        if self._api is None:
            self._api = self.client(self.token())
        return self._api

    def close(self) -> None:
        for client in (self._api, self._traded, self.deployed):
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
        token = _stdin(ctx).readline().strip()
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


def cmd_import(ctx: Ctx) -> Result:
    root = Path(ctx.args.dir)
    try:
        manifest = files.read(root)
    except (FileNotFoundError, ValueError) as e:
        raise Usage(str(e)) from None
    body: dict[str, Any] = {"files": manifest}
    if ctx.args.name:
        body["name"] = ctx.args.name
    made = cast(dict[str, Any], ctx.api.import_project(cast(Any, body), idempotency_key=ctx.args.idempotency_key))
    applied = cast(list[dict[str, Any]], made["applied"])
    todo = cast(list[dict[str, Any]], made["skipped"])
    lines = [f"New project {made['name']} ({made['project_id']}) from {root}: {len(applied)} items."]
    lines += [f"  {i['kind']} {i['name']}: {i['note']}" for i in applied if i.get("note")]
    lines += [f"  to do: {i['kind']} {i['name']}: {i.get('skipped') or i.get('note') or ''}" for i in todo]
    return Result(OK, {k: made[k] for k in ("project_id", "name", "plan_hash", "applied", "skipped")}, lines)


def cmd_secrets_set(ctx: Ctx) -> Result:
    """The value comes from standard input or an environment variable, never from an argument: arguments are kept in
    the shell's history, shown to every process on the machine, and written to CI logs."""
    name: str = ctx.args.name
    if variable := ctx.args.from_env:
        value = ctx.env.get(variable)
        if not value:
            raise Usage(f"the environment variable {variable} is not set, or empty")
    else:
        stdin = _stdin(ctx)
        if stdin.isatty():
            import getpass

            value = getpass.getpass(f"Value of {name}: ")
        else:
            value = stdin.read()
            value = value.removesuffix("\n").removesuffix("\r")  # the newline `echo` and editors add
        if not value:
            raise Usage(
                'no value: pipe it in (`printf %s "$VALUE" | agentcanvas secrets set NAME`), or --from-env VARIABLE'
            )
    project = ctx.project()
    environment: str | None = ctx.args.environment
    ctx.api.put_secret(project, name, {"value": value}, environment=environment)
    data = {"project_id": project, "name": name, "environment": environment}
    return Result(OK, data, [f"Secret {name} is set for {environment or 'every environment'}."])


def cmd_secrets_list(ctx: Ctx) -> Result:
    project = ctx.project()
    rows = [
        {k: s.get(k) for k in ("name", "environment", "reference", "last_rotated_at", "rotation_due")}
        for s in ctx.api.list_secrets(project)
    ]
    lines = [
        f"{s['name']}  {s['environment'] or 'every environment'}" + ("  (rotation due)" if s["rotation_due"] else "")
        for s in rows
    ]
    return Result(OK, {"project_id": project, "secrets": rows}, lines or ["The project has no secrets."])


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


def _breaking(got: Mapping[str, Any]) -> list[str]:
    """What the release changes for those who call the version it replaces: it goes ahead, and says so."""
    checks = cast(list[dict[str, Any]], got.get("checklist") or [])
    contract = next((c for c in checks if c["name"] == "contract"), None)
    if contract is None or not contract.get("items"):
        return []
    return [f"warning: contract: {contract['detail']}", *(f"  {item}" for item in contract["items"])]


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
                f"({req['required_approvals']} needed): request {req['id']}.",
                *_breaking(got),
            ],
        )
    dep = cast(dict[str, Any], got["deployment"])
    data: dict[str, Any] = {
        "status": "released",
        "deployment": dep,
        "checklist": got.get("checklist") or [],
        "api_key_file": None,
    }
    lines = [f"{dep['semver']} is live in {dep['environment']} ({dep['id']}): {dep['endpoint']}", *_breaking(got)]
    data["api_key_file"] = _keep_key(ctx, got.get("api_key"), lines)
    return Result(OK, data, lines)


def _keep_key(ctx: Ctx, key: object, lines: list[str]) -> str | None:
    """A deployment's new key, shown once by the server: into `--key-file`, never printed (CI logs keep everything)."""
    if not key:
        return None
    path: str | None = getattr(ctx.args, "key_file", None)
    if not path:
        lines.append(
            "A new API key was made and is not shown: give --key-file to keep it, or make another "
            "under the deployment's keys."
        )
        return None
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(str(key) + "\n")
    lines.append(f"Its new API key is in {path}.")
    return path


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
    found = _deployment(ctx, wf_id, name, ctx.args.environment)
    body: dict[str, Any] = {}
    if ctx.args.version:
        body["version"] = ctx.args.version
    if ctx.args.message:
        body["message"] = ctx.args.message
    got = ctx.api.rollback(found["id"], body=cast(Any, body), idempotency_key=ctx.args.idempotency_key)
    dep, rel = got["deployment"], got["release"]
    data = {"status": "rolled_back", "deployment": dep, "release": rel}
    return Result(OK, data, [f"{ctx.args.environment} serves {dep['semver']} again (was {rel['previous_semver']})."])


def cmd_deployments_list(ctx: Ctx) -> Result:
    chosen = ctx.chosen()
    names = dict(chosen)
    rows: list[dict[str, Any]] = []
    for wf_id, name in chosen:
        rows += [{**d, "workflow": name, "workflow_id": wf_id} for d in ctx.api.list_deployments(wf_id)]
    waiting = [
        cast(dict[str, Any], r)
        for r in ctx.api.iter_list_release_requests(status="pending", limit=100)
        if r["workflow_id"] in names
    ]
    lines = [
        f"{d['workflow']}  {d['environment']}  {d['semver']}  {d['id']}" + ("" if d["active"] else "  (unpublished)")
        for d in rows
    ]
    lines += [
        f"waits for approval: {names[r['workflow_id']]} {r['semver']} to {r['environment']} "
        f"(request {r['id']}, {len(r['approvals'])} of {r['required_approvals']} approved)"
        for r in waiting
    ]
    return Result(OK, {"deployments": rows, "requests": waiting}, lines or ["Nothing is published."])


def cmd_deployments_approve(ctx: Ctx) -> Result:
    body = {"comment": ctx.args.message or ""}
    try:
        got = cast(dict[str, Any], ctx.api.approve_release(ctx.args.request_id, body=cast(Any, body)))
    except ApiError as e:
        if e.status != 403:
            raise
        where = f"{config.origin(ctx.url())}/inbox"
        return Result(AUTH, {"error": _problem(e)}, [*_error_lines(e), f"An approver can decide it at {where}."])
    req, dep = cast(dict[str, Any], got["request"]), cast("dict[str, Any] | None", got.get("deployment"))
    if dep is None:
        left = f"{len(req['approvals'])} of {req['required_approvals']} approvals"
        done = "approved" if req["status"] == "approved" else f"approved; it still waits ({left})"
        data = {"status": req["status"], "request": req, "deployment": None, "api_key_file": None}
        return Result(OK, data, [f"{req['semver']} to {req['environment']}: {done}."])
    lines = [f"Approved: {dep['semver']} is live in {dep['environment']} ({dep['id']}): {dep['endpoint']}"]
    kept = _keep_key(ctx, got.get("api_key"), lines)
    return Result(OK, {"status": "released", "request": req, "deployment": dep, "api_key_file": kept}, lines)


def cmd_deployments_reject(ctx: Ctx) -> Result:
    body = {"comment": ctx.args.message or ""}
    req = cast(dict[str, Any], ctx.api.reject_release(ctx.args.request_id, body=cast(Any, body)))
    data = {"status": req["status"], "request": req}
    return Result(OK, data, [f"Rejected: {req['semver']} does not go to {req['environment']}."])


# ---------------------------------------------------------------------------------------------- runs ----
def _run_input(ctx: Ctx) -> dict[str, Any]:
    """The run's input: `--input` JSON, or a file's (`-`: standard input)."""
    text, where = cast("str | None", ctx.args.input), "--input"
    if ctx.args.input_file:
        where = ctx.args.input_file
        try:
            text = _stdin(ctx).read() if where == "-" else Path(where).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            raise Usage(f"--input-file {where}: {e}") from None
    if text is None:
        return {}
    try:
        value: Any = json.loads(text)
    except ValueError as e:
        raise Usage(f'{where}: not JSON ({e}); the input is an object, e.g. {{"question": "Hello"}}') from None
    if not isinstance(value, dict):
        raise Usage(f'{where}: the input is a JSON object, e.g. {{"question": "Hello"}}')
    return cast(dict[str, Any], value)


def _stdin(ctx: Ctx) -> TextIO:
    return cast("TextIO | None", getattr(ctx.args, "stdin", None)) or sys.stdin


@dataclass
class _Target:
    """What `run` runs: a workflow's draft with the caller's token, or a deployment with its own key."""

    api: Client
    name: str
    wf_id: str | None = None
    dep_id: str | None = None

    def start(self, body: dict[str, Any], key: str | None) -> str:
        if self.dep_id:
            return self.api.api_run_start(self.dep_id, cast(Any, body), idempotency_key=key)["run_id"]
        with self.api.start_run(cast(str, self.wf_id), cast(Any, {**body, "stream": False})) as answer:
            return str(answer.result["run_id"])

    def stream(self, body: dict[str, Any]) -> Any:
        if self.dep_id:
            return self.api.api_run_stream(self.dep_id, cast(Any, body))
        return self.api.start_run(cast(str, self.wf_id), cast(Any, body))

    def result(self, run_id: str) -> dict[str, Any]:
        """Its status and, once it ended, its output (a draft's: the conversation's values)."""
        if self.dep_id:
            got = cast(dict[str, Any], self.api.api_run_get(self.dep_id, run_id))
            return {k: got.get(k) for k in ("thread_id", "status", "error", "output")} | {
                "interrupts": got.get("interrupts") or []
            }
        run = self.api.get_run(run_id)
        out: dict[str, Any] = {
            "thread_id": run["thread_id"], "status": run["status"], "error": run.get("error"), "output": None,
            "interrupts": [],
        }  # fmt: skip
        if run["status"] in ("success", "interrupted"):
            thread = self.api.get_thread(run["thread_id"])
            out |= {"output": thread.get("values"), "interrupts": thread.get("interrupts") or []}
        return out


def _target(ctx: Ctx) -> _Target:
    args = ctx.args
    if not args.deployment and not args.environment:
        if not args.workflow:
            raise Usage("run what? Give -w WORKFLOW (its draft), -w WORKFLOW -e ENVIRONMENT or --deployment dep_…")
        if args.idempotency_key:
            raise Usage("--idempotency-key is for a deployment's runs (-e or --deployment)")
        wf_id, name = ctx.one()
        return _Target(ctx.api, name, wf_id=wf_id)
    key = (ctx.env.get("AGENTCANVAS_DEPLOYMENT_KEY") or "").strip()
    if not key:
        raise Usage("a deployment runs with its own key: set AGENTCANVAS_DEPLOYMENT_KEY (never on the command line)")
    if args.idempotency_key and args.stream:
        raise Usage("--idempotency-key goes with waiting or --detach, not with --stream")
    dep_id, name = cast("str | None", args.deployment), cast(str, args.deployment)
    if not dep_id:
        if not args.workflow:
            raise Usage("-e names an environment of a workflow: give -w WORKFLOW too, or --deployment dep_…")
        wf_id, name = ctx.one()
        dep_id = _deployment(ctx, wf_id, name, args.environment)["id"]
    ctx.deployed = ctx.client(key)
    return _Target(ctx.deployed, name, dep_id=dep_id)


def _deployment(ctx: Ctx, wf_id: str, name: str, environment: str) -> dict[str, Any]:
    deps = [d for d in ctx.api.list_deployments(wf_id) if d["environment"] == environment]
    if not deps:
        raise Usage(f"{name} has no deployment in {environment}")
    return cast(dict[str, Any], deps[0])


def cmd_run(ctx: Ctx) -> Result:
    target = _target(ctx)
    body: dict[str, Any] = {"input": _run_input(ctx)}
    if ctx.args.thread:
        body["thread_id"] = ctx.args.thread
    data: dict[str, Any] = {"workflow": target.name, "deployment_id": target.dep_id}
    if ctx.args.stream:
        with target.stream(body) as stream:
            run_id = str(stream.run_id or "")
            data["events"] = _follow(ctx, stream)
    else:
        run_id = target.start(body, ctx.args.idempotency_key)
    data["run_id"] = run_id
    if ctx.args.detach:
        lines = [run_id] if target.dep_id else [run_id, f"Follow it with `agentcanvas runs tail {run_id}`."]
        return Result(OK, data | {"status": "running"}, lines)
    deadline = time.monotonic() + ctx.args.wait
    pause = 0.5
    while (got := target.result(run_id))["status"] == "running":
        if time.monotonic() > deadline:
            detail = f"run {run_id} is still running after {ctx.args.wait:g} s (it goes on; --wait waits longer)"
            return Result(FAILED, data | got | {"error": {"code": "timeout", "detail": detail}}, [detail])
        ctx.sleep(pause)
        pause = min(pause * 1.5, 5)
    problem = got.pop("error")
    data |= got | {"run_error": problem}
    code = TERMINAL_RUN.get(got["status"], FAILED)
    if code != OK:
        data["error"] = {"code": f"run-{got['status']}", "detail": problem or f"the run ended {got['status']}"}
        return Result(code, data, [f"run {run_id}: {got['status']}" + (f" ({problem})" if problem else "")])
    lines = [json.dumps(got["output"], indent=2, ensure_ascii=False, default=str)]
    if got["status"] == "interrupted":
        waits = json.dumps(got["interrupts"], ensure_ascii=False, default=str)
        lines += [f"run {run_id} waits for an answer in conversation {got['thread_id']}: {waits}"]
    return Result(OK, data, lines)


def _follow(ctx: Ctx, stream: Any) -> int:
    """Write a run's events as they come (JSON lines with `--json`); how many there were."""
    events = 0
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
    return events


def cmd_runs_tail(ctx: Ctx) -> Result:
    run_id: str = ctx.args.run_id
    events = 0
    try:
        with ctx.api.run_events(run_id, after=ctx.args.after) as stream:
            events = _follow(ctx, stream)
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
    p.add_argument(
        "--prune",
        action="store_true",
        help="also delete what the files leave out (never secrets, connections or knowledge bases)",
    )
    p.add_argument("--plan-hash", help="apply only if the plan is still this reviewed one")
    p.add_argument("--check", action="store_true", help="exit 1 when the plan has changes (drift)")
    keyed(p)

    p = command("import", cmd_import, "make a new project from a folder's manifest")
    p.add_argument("dir", nargs="?", default=".", help="the folder (default: here)")
    p.add_argument("--name", help="the new project's name (default: the one in agentcanvas.yaml)")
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

    def rolls_back(p: argparse.ArgumentParser) -> None:
        workflow(p)
        p.add_argument("--environment", "-e", required=True)
        p.add_argument("--version", help="by id or semver (default: the release before the current one)")
        p.add_argument("--message", "-m")
        keyed(p)

    rolls_back(command("rollback", cmd_rollback, "point an environment back at a version it served before"))

    def group(name: str, help: str) -> Any:
        g = sub.add_parser(name, help=help, description=help)
        _common(g, False)
        inner = g.add_subparsers(dest="subcommand", metavar="COMMAND", parser_class=Parser)
        inner.required = True
        return inner

    dsub = group("deployments", "deployments: list, approve, reject, rollback")
    p = command("list", cmd_deployments_list, "what each environment serves, and the releases that wait", into=dsub)
    workflow(p, many=True)
    p = command(
        "approve", cmd_deployments_approve, "approve a release that waits (needs a person's sign-in)", into=dsub
    )
    p.add_argument("request_id", help="the release request (rrq_…), as `deployments list` shows it")
    p.add_argument("--message", "-m")
    p.add_argument("--key-file", help="write a new deployment key to this file (it is never printed)")
    p = command("reject", cmd_deployments_reject, "turn a release that waits down", into=dsub)
    p.add_argument("request_id", help="the release request (rrq_…), as `deployments list` shows it")
    p.add_argument("--message", "-m")
    rolls_back(command("rollback", cmd_rollback, "the same as `agentcanvas rollback`", into=dsub))

    ssub = group("secrets", "a project's secrets: set, list")
    p = command(
        "set", cmd_secrets_set, "set a secret, its value from standard input or an environment variable", into=ssub
    )
    p.add_argument("name", help="the secret's name, e.g. OPENAI_API_KEY")
    p.add_argument("--from-env", metavar="VARIABLE", help="take the value from this environment variable")
    p.add_argument("--environment", "-e", help="only for this environment (default: every one)")
    command("list", cmd_secrets_list, "the secrets' names (never their values)", into=ssub)

    p = command("run", cmd_run, "run a workflow and wait for its answer; a failed run fails")
    p.add_argument("--workflow", "-w", action="append", help="its folder in the manifest, its name or its id")
    p.add_argument("--environment", "-e", help="run what this environment serves (default: the draft), with the "
                   "deployment's key in AGENTCANVAS_DEPLOYMENT_KEY")  # fmt: skip
    p.add_argument("--deployment", metavar="ID", help="or a deployment by id (dep_…): needs its key only")
    given = p.add_mutually_exclusive_group()
    given.add_argument("--input", "-i", metavar="JSON", help='the input, e.g. \'{"question": "Hello"}\'')
    given.add_argument("--input-file", metavar="FILE", help="or a file that holds it (-: standard input)")
    p.add_argument("--thread", metavar="ID", help="continue this conversation")
    how = p.add_mutually_exclusive_group()
    how.add_argument("--stream", action="store_true", help="show the run's events as they come, then its answer")
    how.add_argument("--detach", action="store_true", help="start it and print its id, without waiting")
    p.add_argument("--wait", type=float, default=1800, metavar="SECONDS", help="how long to wait (default 1800)")
    keyed(p)

    rsub = group("runs", "runs: tail")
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
    return " ".join(str(w) for w in (args.command, getattr(args, "subcommand", None)) if w)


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
