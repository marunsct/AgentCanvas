"""Rules for flow steps that act (HELP-1a, HELP-1b: Send email, HTTP request, Post message, Add row; `action.*`).

* W130 warning — a step that acts sends what an AI step wrote, and the flow can get from that AI step to it without
  passing an "Ask for approval" (or "Ask a person") step: AI-written text would leave the organisation unchecked.
* E130 error — an HTTP request step whose address's host is a template and that lists no allowed domains: nothing
  says where it may send.
* W131 warning — an HTTP request step that signs in with a connection over plain http (the key travels unencrypted).
* E131 error — a step names a connection the project does not have, or one of a kind it cannot use (checked by the
  server with the project's connections: `connection_problems`).
* E132 error — an Add row step names neither a table nor a connection, or both.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator

from agentcanvas.adapters.langchain.actions import is_action, url_host
from agentcanvas.ir.models import Workflow
from agentcanvas.validation.engine import Diagnostic, ValidationContext, error, rule, warning

GATES = {"core.approval", "core.human_input"}
# the connection kinds each step type takes (services/actions.KINDS says the same the other way round)
CONNECTION_KINDS = {
    "action.email": ("smtp",),
    "action.http": ("http_auth",),
    "action.message": ("slack_webhook", "slack_bot", "teams_webhook", "webhook"),
    "action.add_row": ("webhook",),
}


def _ai_writers(ctx: ValidationContext) -> dict[str, set[str]]:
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


def _reaches_ungated(ctx: ValidationContext, start: str, target: str) -> bool:
    """Whether the flow can go from `start` to `target` without passing an approval or question step."""
    gates = {n.id for n in ctx.wf.nodes if n.type in GATES and not n.disabled}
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
    actions = [n for n in ctx.wf.nodes if is_action(n.type) and not n.disabled]
    if not actions:
        return
    writers = _ai_writers(ctx)
    names = {n.id: n.name for n in ctx.wf.nodes}
    for a in actions:
        used = ctx.reads.get(a.id, set())
        found = sorted(
            (names[w], ch) for w, chans in writers.items() for ch in chans & used if _reaches_ungated(ctx, w, a.id)
        )
        if not found:
            continue
        what = ", ".join(f"'{ch}' (written by '{w}')" for w, ch in found[:3])
        yield warning(
            "W130",
            f"'{a.name}' sends AI-written content without an approval: {what}",
            node_id=a.id,
            hint="add an “Ask for approval” step between the AI step and this one, showing what will be sent; "
            "test runs only preview it either way",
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


def connection_problems(wf: Workflow, known: dict[str, str]) -> list[Diagnostic]:
    """E131 for each step that names a connection the project lacks (`known`: name -> kind), or one of the wrong
    kind. Subgraphs' steps are checked too."""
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
            if name not in known:
                out.append(
                    error(
                        "E131",
                        f"'{n.name}': this project has no connection named '{name}'",
                        node_id=n.id,
                        path="config.connection",
                        hint="add it under Settings > Connections, or pick another one",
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
