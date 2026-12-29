"""The AgentCanvas GitHub Action's one step (action.yml): run an `agentcanvas` command, then tell the job what it did.

The command comes from the `command` input, split the way a shell splits words but never run by a shell. The
command line answers one JSON document (`--output json`; docs/user-guide/cli.md), which this script turns into the
step's outputs (`exit-code`, `ok`, `result`, `result-file`, `summary-file`), a Markdown summary on the job's page
and, when asked, one comment on the pull request that the next run of the same command updates.

What the server says (workflow names, diagnostics, failure messages) is the server's data, not the workflow's: in the
summary it is escaped so it cannot add links, HTML or @-mentions, and in the log it is written between
`::stop-commands::` markers so a line of it cannot act as a workflow command. The token is never printed.

Standard library only: it runs before, and apart from, the command line's own environment.
"""

from __future__ import annotations

import html
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

EXIT = {
    0: "done",
    1: "a check failed, or the server refused the request",
    2: "asked wrongly, or something the command needs is missing",
    3: "not signed in, or not allowed",
    4: "the server could not be reached, or failed",
}
# input -> the command line's environment variable (an input left empty keeps what the job's env already sets)
SETTINGS = {
    "URL": "AGENTCANVAS_URL",
    "PROJECT": "AGENTCANVAS_PROJECT",
    "ORG": "AGENTCANVAS_ORG",
    "SERVICE_ACCOUNT": "AGENTCANVAS_SERVICE_ACCOUNT",
    "AUDIENCE": "AGENTCANVAS_AUDIENCE",
    "TOKEN": "AGENTCANVAS_TOKEN",
}
REFUSED = {"login": "the action signs in from its inputs (url, token or service-account): `login` is for terminals",
           "logout": "the action keeps no saved token, so there is nothing to log out"}  # fmt: skip
MAX_CELL = 300
MAX_ROWS = 50
MAX_SUMMARY = 60_000  # a pull request comment holds 65536 characters
MAX_OUTPUT = 100_000  # the `result` output; the whole answer is always in `result-file`

Invoke = Callable[[list[str], dict[str, str]], tuple[int, str, str]]
Request = Callable[[str, str, Mapping[str, str], bytes | None], tuple[int, Any]]


# ------------------------------------------------------------------------------------------- escaping ----
def text(value: Any, limit: int = MAX_CELL) -> str:
    """Untrusted text as Markdown that shows it and does nothing else: one line, no HTML, no links or images, no
    emphasis, no table breaks, no @-mentions."""
    s = " ".join(str(value if value is not None else "").split())
    if len(s) > limit:
        s = s[: limit - 1] + "…"
    s = html.escape(s, quote=False)
    for ch in "\\`*_[]|~#":
        s = s.replace(ch, "\\" + ch)
    # a zero-width space keeps an @-mention from notifying anyone and an address from becoming a link
    return s.replace("@", "@\u200b").replace("://", ":\u200b//").replace("www.", "www\u200b.")


def code(value: Any, limit: int = MAX_CELL) -> str:
    """A short value (a name, an id, a version) as inline code; a backtick in it would end the span."""
    s = " ".join(str(value if value is not None else "").split()).replace("`", "'")
    if len(s) > limit:
        s = s[: limit - 1] + "…"
    return "`" + s.replace("|", "\\|") + "`" if s else "-"


def command_value(value: str) -> str:
    """A value for a workflow command (`::error::…`): `%`, CR and LF escaped as the runner expects."""
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def command_property(value: str) -> str:
    return command_value(value).replace(":", "%3A").replace(",", "%2C")


# ------------------------------------------------------------------------------------------- the answer ----
def parse(stdout: str) -> dict[str, Any] | None:
    """The command's JSON answer: its one line (`runs tail` writes a line per event first, then the answer). Split at
    line feeds only: `splitlines` also splits at U+2028 and others, which the answer's texts may hold."""
    for line in reversed([ln for ln in stdout.split("\n") if ln.strip()]):
        try:
            doc = json.loads(line)
        except ValueError:
            return None
        return doc if isinstance(doc, dict) else None
    return None


def table(head: Iterable[str], rows: Iterable[Iterable[str]]) -> list[str]:
    head = list(head)
    out = ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    rows = list(rows)
    out += ["| " + " | ".join(r) + " |" for r in rows[:MAX_ROWS]]
    if len(rows) > MAX_ROWS:
        out.append(f"\n… and {len(rows) - MAX_ROWS} more (the whole answer is in the step's `result-file`)")
    return out


def _push(doc: dict[str, Any]) -> list[str]:
    plan = doc.get("plan") or {}
    items = [i for i in plan.get("items") or [] if i.get("action") != "none"]
    summary = plan.get("summary") or {}
    counts = ", ".join(f"{n} {k}" for k, n in summary.items() if n and k != "none") or "nothing to change"
    lines = [f"Plan {code(str(plan.get('plan_hash', ''))[:12])}: {text(counts)}."]
    if items:
        notes = [f"skipped: {i['skipped']}" if i.get("skipped") else i.get("note") or "" for i in items]
        rows = [
            [text(i.get("action")), text(i.get("kind")), code(i.get("name")), text(n)]
            for i, n in zip(items, notes, strict=True)
        ]
        lines += ["", *table(["Change", "Kind", "Name", "Note"], rows)]
    lines += [f"- warning: {text(w)}" for w in plan.get("warnings") or []]
    applied = doc.get("applied")
    if applied is not None:
        lines += ["", f"Applied {len(applied)} change{'s' * (len(applied) != 1)}."]
    elif not doc.get("ok") and doc.get("changes"):
        lines += ["", "The project differs from the files."]
    return lines


def _then(lines: list[str]) -> list[str]:
    """Lines after a table, a blank line between."""
    return ["", *lines[:MAX_ROWS]] if lines else []


def _validate(doc: dict[str, Any]) -> list[str]:
    rows, problems = [], []
    for wf in doc.get("workflows") or []:
        diags = wf.get("diagnostics") or []
        errors = [d for d in diags if d.get("severity") == "error"]
        rows.append([code(wf.get("workflow")), "ok" if wf.get("ok") else "**failed**", str(len(errors)),
                     str(len(diags) - len(errors))])  # fmt: skip
        problems += [f"- {code(wf.get('workflow'))} {text(d.get('code'))}: {text(d.get('message'))}" for d in errors]
    return [*table(["Workflow", "Result", "Errors", "Warnings"], rows), *_then(problems)]


def _test(doc: dict[str, Any]) -> list[str]:
    rows, failures = [], []
    for wf in doc.get("workflows") or []:
        rows.append([code(wf.get("workflow")), str(wf.get("passed", 0)), str(wf.get("failed", 0))])
        for r in wf.get("results") or []:
            if not r.get("passed"):
                why = "; ".join(str(f) for f in r.get("failures") or []) or "failed"
                failures.append(f"- {code(wf.get('workflow'))} {code(r.get('name'))}: {text(why)}")
    return [*table(["Workflow", "Passed", "Failed"], rows), *_then(failures)]


def _num(v: Any) -> str:
    return "no score" if v is None else f"{float(v):.3f}"


def _eval(doc: dict[str, Any]) -> list[str]:
    exp = doc.get("experiment")
    if not isinstance(exp, dict):
        return []
    minimum = doc.get("min_scores") or {}
    lines = [f"Experiment {code(exp.get('id'))} on {code(doc.get('workflow'))}: {text(exp.get('status'))}."]
    rows = []
    for name, score in (doc.get("scores") or {}).items():
        floor = minimum.get(name, minimum.get("*"))
        verdict = "-" if floor is None else ("ok" if score is not None and score >= floor else "**below**")
        rows.append([code(name), _num(score), "-" if floor is None else _num(floor), verdict])
    if rows:
        lines += ["", *table(["Evaluator", "Mean", "Minimum", "Result"], rows)]
    lines += [f"- {text(f)}" for f in doc.get("failures") or []]
    return lines


def _release(doc: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    if doc.get("status") == "pending":
        req = doc.get("request") or {}
        lines.append(f"Waits for approval: {code(req.get('semver'))} to {code(req.get('environment'))}, "
                     f"{text(req.get('required_approvals'))} needed (request {code(req.get('id'))}).")  # fmt: skip
    elif (dep := doc.get("deployment")) and doc.get("status") == "rolled_back":
        lines.append(f"{code(dep.get('environment'))} serves {code(dep.get('semver'))} again.")
    elif dep:
        lines.append(f"{code(dep.get('semver'))} is live in {code(dep.get('environment'))} ({code(dep.get('id'))}).")
    return lines + _checklist(doc.get("checklist") or [])


def _checklist(items: Iterable[dict[str, Any]]) -> list[str]:
    failed = [f"- **failed** {code(c.get('name'))}: {text(c.get('detail'))}" for c in items if not c.get("ok")]
    return ["", "Release checklist:", *failed] if failed else []


def _other(doc: dict[str, Any]) -> list[str]:
    command = doc.get("command")
    if command == "runs tail":
        return [f"Run {code(doc.get('run_id'))}: {text(doc.get('status'))}"
                + (f" ({text(doc.get('error'))})" if doc.get("error") else "")]  # fmt: skip
    if command == "run":  # its status only: what a run answers may not be for everyone who sees the job
        return [f"Run {code(doc.get('run_id'))} of {code(doc.get('workflow'))}: {text(doc.get('status'))}."]
    if command == "import":
        todo = [f"- to do: {text(i.get('kind'))} {code(i.get('name'))}: {text(i.get('skipped') or i.get('note'))}"
                for i in doc.get("skipped") or []]  # fmt: skip
        return [f"New project {code(doc.get('name'))} ({code(doc.get('project_id'))}).", *_then(todo)]
    if command == "secrets set":
        return [f"Secret {code(doc.get('name'))} is set for {text(doc.get('environment') or 'every environment')}."]
    if command == "export":
        return [f"{code(doc.get('workflow'))} exported to {code(doc.get('file'))} ({text(doc.get('bytes'))} bytes)."]
    if command == "pull":
        return [f"{len(doc.get('written') or [])} files written, {text(doc.get('unchanged'))} unchanged."]
    if command == "whoami":
        return [f"Signed in as {code(doc.get('service_account_id') or doc.get('email'))}: {text(doc.get('role'))} "
                f"in {code(doc.get('org_id'))}."]  # fmt: skip
    return []


RENDER: dict[str, Callable[[dict[str, Any]], list[str]]] = {
    "push": _push, "validate": _validate, "test": _test, "eval": _eval,
    "publish": _release, "promote": _release, "rollback": _release,
    "deployments approve": _release, "deployments rollback": _release,
}  # fmt: skip


def _error(err: dict[str, Any]) -> list[str]:
    head = " ".join(str(x) for x in (err.get("status"), err.get("title")) if x) or str(err.get("code") or "error")
    lines = [f"**Error**: {text(head)}" + (f": {text(err.get('detail'), 1000)}" if err.get("detail") else "")]
    for e in (err.get("errors") or [])[:20]:
        if isinstance(e, dict):
            lines.append(f"- {code(e.get('loc'))}: {text(e.get('msg'))}")
    return lines + _checklist(err.get("checklist") or [])


def summary(argv: list[str], doc: dict[str, Any] | None, exit_code: int, raw: str = "") -> str:
    """The Markdown the job's page (and the pull request) shows for one command."""
    shown = " ".join(shlex.quote(a) for a in argv)
    verdict = "passed" if exit_code == 0 else "failed"
    lines = [f"### AgentCanvas: `agentcanvas {shown.replace('`', chr(39))}` {verdict}", "",
             f"Exit code {exit_code}: {EXIT.get(exit_code, 'unexpected')}.", ""]  # fmt: skip
    if doc is None:
        lines.append("The command line gave no JSON answer; its output is in the step's log.")
        if raw.strip():
            lines += ["", "```text", raw.strip()[-2000:].replace("```", "'''"), "```"]
    else:
        body = RENDER.get(str(doc.get("command")), _other)(doc)
        if isinstance(doc.get("error"), dict):
            body += ([""] if body else []) + _error(doc["error"])
        lines += body
    out = "\n".join(lines).rstrip() + "\n"
    return out if len(out) <= MAX_SUMMARY else out[: MAX_SUMMARY - 60] + "\n\n… (cut: see the step's `result-file`)\n"


# ------------------------------------------------------------------------------------------- GitHub ----
def set_outputs(path: str | None, values: Mapping[str, str]) -> None:
    """Step outputs, each between delimiters no value can hold (a fresh random one per output)."""
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for key, value in values.items():
            delimiter = f"ghadelimiter_{secrets.token_hex(16)}"
            f.write(f"{key}<<{delimiter}\n{value}\n{delimiter}\n")


def log_untrusted(title: str, content: str, out=sys.stdout) -> None:
    """Text from the server, in the log, unable to act as a workflow command."""
    if not content.strip():
        return
    token = secrets.token_hex(16)
    out.write(f"::group::{title}\n::stop-commands::{token}\n{content.rstrip()}\n::{token}::\n::endgroup::\n")


def pull_request_number(env: Mapping[str, str]) -> int | None:
    if env.get("GITHUB_EVENT_NAME") not in ("pull_request", "pull_request_target"):
        return None
    try:
        event = json.loads(Path(env.get("GITHUB_EVENT_PATH", "")).read_text())
        return int(event["pull_request"]["number"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def http_request(method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> tuple[int, Any]:
    req = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # GITHUB_API_URL: the runner's own API
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def comment(env: Mapping[str, str], marker: str, body: str, request: Request = http_request) -> str:
    """Create, or update, the pull request comment that carries `marker`; what happened, in words."""
    number = pull_request_number(env)
    if number is None:
        return "not a pull request: no comment"
    token = env.get("INPUT_GITHUB_TOKEN") or ""
    api = (env.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    repo = env.get("GITHUB_REPOSITORY") or ""
    if not token or "/" not in repo or not api.startswith("https://"):
        return "no github-token, repository or https API address: no comment"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "agentcanvas-action",
               "Content-Type": "application/json"}  # fmt: skip
    data = json.dumps({"body": f"{marker}\n{body}"}).encode()
    found = None
    for page in range(1, 11):  # the first 1000 comments
        status, got = request("GET", f"{api}/repos/{repo}/issues/{number}/comments?per_page=100&page={page}",
                              headers, None)  # fmt: skip
        if status != 200 or not isinstance(got, list):
            return f"could not read the pull request's comments ({status}): no comment"
        found = next((c for c in got if isinstance(c, dict) and str(c.get("body", "")).startswith(marker)), None)
        if found or len(got) < 100:
            break
    if found:
        status, _ = request("PATCH", f"{api}/repos/{repo}/issues/comments/{int(found['id'])}", headers, data)
        return "comment updated" if status == 200 else f"could not update the comment ({status})"
    status, _ = request("POST", f"{api}/repos/{repo}/issues/{number}/comments", headers, data)
    return (
        "comment added"
        if status == 201
        else f"could not add a comment ({status}): does the job have `permissions: pull-requests: write`?"
    )


# ------------------------------------------------------------------------------------------- the step ----
GLOBAL_WITH_VALUE = {"--url", "--project", "-p", "--org", "--output", "--timeout"}


def command_word(argv: list[str]) -> str | None:
    """The command (`push`, `runs`…) among the words: the first that is neither a global option nor its value."""
    skip = False
    for word in argv:
        if skip:
            skip = False
        elif word in GLOBAL_WITH_VALUE:
            skip = True
        elif not word.startswith("-"):
            return word
    return None


def flag(env: Mapping[str, str], name: str, default: bool) -> bool:
    value = (env.get(f"INPUT_{name}") or "").strip().lower()
    return default if not value else value in ("true", "yes", "1", "on")


def subprocess_invoke(argv: list[str], env: dict[str, str]) -> tuple[int, str, str]:
    cli = shutil.which("agentcanvas", path=env.get("PATH"))
    if cli is None:
        return 2, "", "the agentcanvas command line is not installed: leave the action's `install` input on\n"
    done = subprocess.run([cli, *argv], env=env, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout, done.stderr


def refuse(out, title: str, why: str) -> int:
    out.write(f"::error title={command_property(title)}::{command_value(why)}\n")
    return 2


def main(env: Mapping[str, str] | None = None, invoke: Invoke = subprocess_invoke, request: Request = http_request,
         out=sys.stdout) -> int:  # fmt: skip
    """The step: run the command, write the outputs, the summary and maybe the comment; the step's exit code."""
    env = dict(os.environ if env is None else env)
    try:
        argv = shlex.split(env.get("INPUT_COMMAND") or "")
    except ValueError as e:
        return refuse(out, "agentcanvas", f"the command input does not split into words: {e}")
    if argv[:1] == ["agentcanvas"]:
        argv = argv[1:]
    command = command_word(argv)
    if command is None:
        return refuse(out, "agentcanvas", "the command input names no command: e.g. `push project/ --check`")
    if command in REFUSED:
        return refuse(out, f"agentcanvas {command}", REFUSED[command])

    child = {k: v for k, v in env.items() if not k.startswith("INPUT_")}  # inputs reach the command line only so
    for name, variable in SETTINGS.items():
        if value := (env.get(f"INPUT_{name}") or "").strip():
            child[variable] = value
    child["AGENTCANVAS_OUTPUT"] = "json"
    exit_code, stdout, stderr = invoke(argv, child)

    doc = parse(stdout)
    md = summary(argv, doc, exit_code, raw=stdout + stderr)
    log_untrusted("The command line's answer (JSON)", stdout, out)
    log_untrusted("The command line's messages", stderr, out)
    out.write(md.replace("::", ": :") + "\n")  # readable in the log too, and never a workflow command

    temp = Path(env.get("RUNNER_TEMP") or ".")
    stamp = secrets.token_hex(4)
    result_file, summary_file = temp / f"agentcanvas-{stamp}.json", temp / f"agentcanvas-{stamp}.md"
    result_text = json.dumps(doc, ensure_ascii=False) if doc is not None else ""
    result_file.write_text(result_text + "\n", encoding="utf-8")
    summary_file.write_text(md, encoding="utf-8")
    outputs = {"exit-code": str(exit_code), "ok": "true" if exit_code == 0 else "false",
               "result-file": str(result_file), "summary-file": str(summary_file),
               "result": result_text if len(result_text) <= MAX_OUTPUT else ""}  # fmt: skip
    set_outputs(env.get("GITHUB_OUTPUT"), outputs)

    if flag(env, "SUMMARY", True) and env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md + "\n")
    if flag(env, "COMMENT", False):
        key = (env.get("INPUT_COMMENT_KEY") or "").strip() or " ".join(argv)
        marker = f"<!-- agentcanvas-action: {html.escape(key.replace('--', '- -'), quote=True)[:200]} -->"
        out.write(f"Pull request: {comment(env, marker, md, request)}.\n")

    fail = flag(env, "FAIL_ON_ERROR", True)
    if exit_code != 0:
        error = (doc or {}).get("error")
        detail = error.get("detail") if isinstance(error, dict) else None
        msg = f"exit code {exit_code}: {EXIT.get(exit_code, 'unexpected')}" + (f" ({detail})" if detail else "")
        level = "error" if fail else "warning"
        out.write(f"::{level} title={command_property('agentcanvas ' + command)}::{command_value(msg[:1000])}\n")
    return exit_code if fail else 0


if __name__ == "__main__":
    sys.exit(main())
