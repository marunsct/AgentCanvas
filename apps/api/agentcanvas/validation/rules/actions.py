"""Rules for flow steps that act (HELP-1a, HELP-1b: Send email, HTTP request, Post message, Add row; `action.*`).

* E135 error — a step that acts comes after an "Ask for approval" step, and on the way nothing reads the decision: it
  acts whether the person approves or rejects.
* W037 warning — a step that acts goes on when it fails, and no step reads whether it did.
* W130 warning — a step that acts sends what an AI step wrote, and the flow can get from that AI step to it without
  passing an "Ask for approval" (or "Ask a person") step: AI-written text would leave the organisation unchecked.
  An Add row step that keeps its row in a table of this project is left out: nothing leaves the project.
* E130 error — an HTTP request step whose address's host is a template and that lists no allowed domains: nothing
  says where it may send.
* W131 warning — an HTTP request step that signs in with a connection over plain http (the key travels unencrypted).
* E131 error — a step names a connection of a kind it cannot use, or, when publishing, one the project does not have
  (checked by the server with the project's connections: `connection_problems`).
* W132 warning — while editing, a step names a connection the project does not have yet: dry runs and saved tests
  preview the step (they say the connection is missing), a real run would fail, and publishing is refused (E131)
  until it is added. A template that posts to Slack names its connection this way, so it opens with no error and
  runs in a test.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from typing import Any

from agentcanvas.adapters.langchain.actions import is_action, url_host
from agentcanvas.connectors import blocks
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import default_registry
from agentcanvas.validation.engine import Diagnostic, ValidationContext, error, rule, warning

GATES = {"core.approval", "core.human_input"}
# the connection kinds each step type takes (services/actions.KINDS says the same the other way round)
CONNECTION_KINDS = {
    "action.email": ("smtp",),
    "action.http": ("http_auth",),
    "action.message": ("slack_webhook", "slack_bot", "teams_webhook", "webhook"),
    "action.add_row": ("webhook",),
}


def ai_writers(ctx: ValidationContext) -> dict[str, set[str]]:
    """Steps whose output an AI model writes, and the fields they write: steps with a model (they spend), agents."""
    out: dict[str, set[str]] = {}
    for n in ctx.wf.nodes:
        m = ctx.manifest(n)
        if n.disabled or m is None:
            continue
        ai = "spend" in m.side_effects or any(p.type == "ChatModel" for p in m.inputs)
        if ai or n.type.startswith(("agent.", "crewai.")):
            written = ctx.writes.get(n.id, set())
            if written:
                out[n.id] = set(written)
    return out


def _stays_here(n: Any) -> bool:
    """A step that writes to a table of this project, or reads one: nothing leaves the project."""
    return n.type == "action.read_rows" or (
        n.type == "action.add_row" and bool(str(n.config.get("table") or "").strip()) and not n.config.get("connection")
    )


def reaches_ungated(ctx: ValidationContext, start: str, target: str) -> bool:
    """Whether the flow can go from `start` to `target` without passing an approval or question step."""
    return _reaches(ctx, start, target, {n.id for n in ctx.wf.nodes if n.type in GATES and not n.disabled})


def _reaches(ctx: ValidationContext, start: str, target: str, gates: set[str]) -> bool:
    """Whether the flow can go from `start` to `target` without passing one of `gates`."""
    seen: set[str] = set()
    queue = deque(ctx.reach_successors.get(start, set()))
    while queue:
        nxt = queue.popleft()
        if nxt == target:
            return True
        if nxt in seen or nxt in gates:
            continue
        seen.add(nxt)
        queue.extend(ctx.reach_successors.get(nxt, set()))
    return False


@rule
def ai_content_needs_approval(ctx: ValidationContext) -> Iterator[Diagnostic]:
    actions = [n for n in ctx.wf.nodes if is_action(n.type) and not n.disabled and not _stays_here(n)]
    if not actions:
        return
    writers = ai_writers(ctx)
    names = {n.id: n.name for n in ctx.wf.nodes}
    for a in actions:
        used = ctx.reads.get(a.id, set())
        found = sorted(
            (names[w], ch) for w, chans in writers.items() for ch in chans & used if reaches_ungated(ctx, w, a.id)
        )
        if not found:
            continue
        what = ", ".join(f"'{ch}' (written by '{w}')" for w, ch in found[:3])
        yield warning(
            "W130",
            f"'{a.name}' sends AI-written content without an approval: {what}",
            node_id=a.id,
            hint="add an “Ask for approval” step between the AI step and this one, showing what will be sent; "
            "dry runs and saved tests only preview it either way",
        )


def _reads_anything(ctx: ValidationContext, n: Any) -> bool:
    """A step whose code gets the whole state (a script, a subworkflow, a block of the workspace): what it reads
    cannot be seen here, so it may well look at the decision."""
    m = ctx.manifest(n)
    return (
        m is None
        or "code_exec" in m.side_effects
        or n.type == "core.subgraph"
        or default_registry().get(n.type) is None
    )


@rule
def rejecting_stops_it(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """E135: Reject was pressed and the e-mail went out all the same, because no step looked at the answer. A path is
    fine when a step on it that does not act itself reads the decision (a "Choose a path", a script), and so is a step
    that acts and reads it: it tells somebody what was decided."""
    acting = [
        n for n in ctx.wf.nodes
        if not n.disabled and (
            blocks.writes(n.config) and not n.config.get("approve") if n.type == blocks.STEP
            else is_action(n.type) and not _stays_here(n)
        )
    ]  # fmt: skip
    if not acting:
        return
    ids = {n.id for n in acting}
    for ask in ctx.wf.nodes:
        decision = str(ask.config.get("output") or "")
        if ask.type != "core.approval" or ask.disabled or not decision:
            continue
        asks = {
            n.id for n in ctx.wf.nodes
            if not n.disabled and n.id not in ids and (decision in ctx.reads.get(n.id, ()) or _reads_anything(ctx, n))
        }  # fmt: skip
        for a in acting:
            if decision in ctx.reads.get(a.id, ()) or not _reaches(ctx, ask.id, a.id, asks):
                continue
            yield error(
                "E135",
                f"'{a.name}' runs even when the person rejects in '{ask.name}': no step reads '{decision}'",
                node_id=a.id,
                hint=f"add a “Choose a path” step after '{ask.name}' with the condition state.{decision} == true, "
                f"lead that path to '{a.name}' and the other one to Finish",
            )


@rule
def failed_send_is_seen(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W037: a step told to go on when it fails, whose result nothing reads: a reply that was never sent (no address,
    no mail server) ended as a run that succeeded."""
    for a in ctx.wf.nodes:
        out = a.config.get("output")
        if a.disabled or not out or not is_action(a.type) or _stays_here(a) or a.config.get("on_error") != "continue":
            continue
        if any(out in ctx.reads.get(n.id, set()) for n in ctx.wf.nodes if n.id != a.id and not n.disabled):
            continue
        yield warning(
            "W037",
            f"'{a.name}' goes on when it fails and no step looks at '{out}': the run succeeds though nothing was sent",
            node_id=a.id,
            path="config.on_error",
            hint=f"set “If it fails” to stop, or add a “Choose a path” step on state.{out}.ok",
        )


@rule
def http_action_settings(ctx: ValidationContext) -> Iterator[Diagnostic]:
    for n in ctx.wf.nodes:
        if n.type != "action.http" or n.disabled:
            continue
        url = n.config.get("url")
        if isinstance(url, str) and url and not n.config.get("allowed_domains") and url_host(url) is None:
            yield error(
                "E130",
                f"'{n.name}': its address's host comes from the run's data, and no allowed domains are listed",
                node_id=n.id,
                path="config.allowed_domains",
                hint="list the hosts it may call under Allowed domains, e.g. api.example.com",
            )
        if isinstance(url, str) and url.startswith("http://") and n.config.get("connection"):
            yield warning(
                "W131",
                f"'{n.name}' signs in over plain http: its key or password travels unencrypted",
                node_id=n.id,
                path="config.url",
                hint="use the https address of the service",
            )


@rule
def add_row_destination(ctx: ValidationContext) -> Iterator[Diagnostic]:
    for n in ctx.wf.nodes:
        if n.type != "action.add_row" or n.disabled:
            continue
        table = str(n.config.get("table") or "").strip()
        connection = str(n.config.get("connection") or "").strip()
        if bool(table) != bool(connection):
            continue
        yield error(
            "E132",
            f"'{n.name}' adds its row to {'both a table and a connection' if table else 'nowhere'}: choose one",
            node_id=n.id,
            path="config.table",
            hint="pick a table of this project (or type a new name), or a webhook connection, not both",
        )


def connection_problems(wf: Workflow, known: dict[str, str], *, publishing: bool = False) -> list[Diagnostic]:
    """E131 for each step that names a connection of the wrong kind (`known`: name -> kind), or, when `publishing`,
    one the project lacks; W132 for one it lacks while editing (dry runs and saved tests preview it).
    Subgraphs' steps are checked too."""
    out: list[Diagnostic] = []

    def visit(w: Workflow) -> None:
        for n in w.nodes:
            if n.type == "core.subgraph":
                try:
                    visit(w.subworkflow(n))
                except Exception:  # noqa: BLE001 - a broken subgraph is reported by its own rule
                    pass
            name = n.config.get("connection") if is_action(n.type) else None
            if not isinstance(name, str) or not name.strip() or n.disabled:
                continue
            kinds = CONNECTION_KINDS.get(n.type)
            if name not in known and publishing:
                out.append(
                    error(
                        "E131",
                        f"'{n.name}': this project has no connection named '{name}'",
                        node_id=n.id,
                        path="config.connection",
                        hint="add it under Settings > Mailboxes and webhooks, or pick another one",
                    )
                )
            elif name not in known:
                out.append(
                    warning(
                        "W132",
                        f"'{n.name}' needs a connection named '{name}', which this project does not have yet: "
                        "dry runs and saved tests only preview it, a live run would fail",
                        node_id=n.id,
                        path="config.connection",
                        hint="add it under Settings > Mailboxes and webhooks with that name (publishing needs it), or "
                        "pick another one",
                    )
                )
            elif kinds and known[name] not in kinds:
                out.append(
                    error(
                        "E131",
                        f"'{n.name}': the connection '{name}' is a {known[name]} connection; this step needs "
                        f"{' or '.join(kinds)}",
                        node_id=n.id,
                        path="config.connection",
                    )
                )

    visit(wf)
    return out
