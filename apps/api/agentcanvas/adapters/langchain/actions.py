"""Flow steps that act (HELP-1a, HELP-1b): call a web API (`action.http`), send an e-mail (`action.email`), post a
message to Slack, Teams or a webhook (`action.message`) and add a row to a table (`action.add_row`; `action.read_rows`
reads them back: it changes nothing, so it is not counted, claimed or audited, and tests read too); app connectors
(COMP-3) register their own provider the same way (connectors/blocks.py), so a business app step gets the same
guarantees.

A step names its kind of action; the `ActionProvider` registered for that kind turns the step's settings and the
run's data into what to send (`prepare`), and sends it (`send`). Everything around the send is the same for every
provider (`perform`):

- **Preview.** Test cases, experiments, the Copilot's test runs, dry runs and the key-less demo server never send:
  the step records what it would have sent (an `ac.action` event, "Would send…") and writes its output as if it had.
- **At most once.** A live send is claimed first under a key made of the conversation, the step and the engine's
  task: the same key when the step runs again from the same checkpoint (a retry, a resume, a hand-over after a
  restart). A claimed send is not made twice. A send that failed before anything went out gives its claim back, so
  a retry may send; one whose fate is unknown (a timeout after the request left) keeps it and is not repeated.
- **Limits.** At most `limit` actions a run (AGENTCANVAS_MAX_ACTIONS_PER_RUN, 50) and nothing more once the run is
  being stopped (the kill switch).
- **Audit.** Each live action (sent, refused or failed) is recorded by the gateway: the server's audit log.

The `ActionGateway` is where a step finds its connections and claims its sends. The server's
(`services/actions.py`) keeps them in the database, encrypted, and keeps the project's tables; `LocalActions`, used by
an exported app, reads them from the environment (`AGENTCANVAS_CONNECTION_<NAME>`, JSON `{"kind", "config",
"secret"}`) and keeps a table as a CSV file (`AGENTCANVAS_TABLES_DIR`, default `tables`).

This module is shipped with exported apps: it imports nothing from the server.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import smtplib
import socket
import ssl
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from typing import Any, Literal
from urllib.parse import urlsplit

from agentcanvas.expr import render_template

Mode = Literal["live", "preview"]
OnError = Literal["stop", "continue"]
PREVIEW_KEY = "agentcanvas_preview_actions"  # run config: this run previews its actions (set by the server)
DEFAULT_LIMIT = 50
MAX_SHOWN = 2000  # characters of a value shown in a preview, an event or the audit log
MAX_RECIPIENTS = 50
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # all the attachments of one e-mail together
SMTP_TIMEOUT_S = 20.0
# letters of any alphabet in the domain (müller.example), or how the internet writes them (xn--mller-kva.example)
EMAIL = re.compile(r"^[^@\s,;<>\"]+@[\w.-]+\.([^\W\d_]{2,}|[xX][nN]--[A-Za-z0-9-]+)$")
# a value that is exactly one field ({{ state.items }}): sent as the field's value (a list stays a list in JSON)
WHOLE_FIELD = re.compile(r"^\s*\{\{\s*state\.([A-Za-z_][A-Za-z0-9_]*)((?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s*\}\}\s*$")

# node type -> the provider kind it uses (COMP-3's connector actions register theirs with `register_type`)
ACTION_TYPES: dict[str, str] = {
    "action.http": "http",
    "action.email": "email",
    "action.message": "message",
    "action.add_row": "row",
    "action.read_rows": "rows",
}


def is_action(node_type: str) -> bool:
    """Whether a step type is a flow step that acts: it previews in test runs by itself (not stubbed by a dry run)."""
    return node_type in ACTION_TYPES or node_type.startswith("action.")


class ActionError(Exception):
    """An action that did not happen as asked. `sent`: False when nothing went out (a retry may send again), None
    when it is not known (it is not repeated). `passing`: whether the same send may work a moment later (None: the
    action does not say). The message is safe to show and keep: no secret."""

    def __init__(self, message: str, *, sent: bool | None = False, passing: bool | None = None):
        super().__init__(message)
        self.sent = sent
        self.passing = passing


class ActionRefused(ActionError):
    """Refused before anything went out because of a limit (the run's action cap, the kill switch, an allow-list):
    always stops the run, whatever the step's "If it fails" setting."""


@dataclass
class Connection:
    """A connection as a step uses it: what may be shown (`config`) and its secret part, decrypted (`secret`)."""

    name: str
    kind: str
    config: dict[str, Any] = field(default_factory=dict)
    secret: dict[str, Any] = field(default_factory=dict, repr=False)
    id: str | None = None


@dataclass
class Prepared:
    """What one action will send: `params` for the provider (may hold what a connection adds later, never shown),
    `shown` what a preview, an event or the audit log may show, `summary` one line ("POST api.example.com/tickets")."""

    params: dict[str, Any]
    shown: dict[str, Any]
    summary: str
    connection: str | None = None
    # the params that are written text (an e-mail's subject and body, a message, a request's body): what the server's
    # output guards check before it is sent (AIQ-02b). None: every param
    texts: tuple[str, ...] | None = None


@dataclass
class Policy:
    """The limits that apply to a run's actions (the organisation's, within the server's)."""

    limit: int = DEFAULT_LIMIT
    email_domains: list[str] = field(default_factory=list)  # recipients' domains allowed; empty: any


class ActionProvider:
    """A kind of action (the SPI). `prepare` renders the step's settings with the run's data and checks them (raise
    `ActionError` for a setting that cannot be used); `send` does it (raise `ActionError`, with `sent=None` when it
    may have happened) and returns the step's output details. Register an instance with `register`."""

    kind: str = ""
    label: str = ""
    connection_kinds: tuple[str, ...] = ()  # the connection kinds it takes; () = none
    connection_required: bool = False
    # the output fields that hold what the other side answered: the server's tool-result guards check them (AIQ-02b)
    answers: tuple[str, ...] = ()
    reads: bool = False  # it only reads the project's own data: done in a preview too, and never counted or claimed

    def prepare(self, config: dict[str, Any], state: Any, ctx: ActionContext) -> Prepared:  # pragma: no cover
        raise NotImplementedError

    async def send(self, prepared: Prepared, connection: Connection | None, ctx: ActionContext) -> dict[str, Any]:
        raise NotImplementedError  # pragma: no cover

    def preview(self, prepared: Prepared, connection: Connection | None) -> dict[str, Any]:
        """The output a previewed step writes (besides ok/status/summary): what a live send would have returned."""
        return {}


PROVIDERS: dict[str, ActionProvider] = {}


def register(provider: ActionProvider, *, replace: bool = False) -> ActionProvider:
    """Make a kind of action available to flow steps (built-ins here; app connectors register theirs at startup)."""
    if not provider.kind:
        raise ValueError("an action provider needs a kind")
    if provider.kind in PROVIDERS and not replace:
        raise ValueError(f"an action provider for '{provider.kind}' is registered already")
    PROVIDERS[provider.kind] = provider
    return provider


def register_type(node_type: str, kind: str) -> None:
    """A step type that runs the provider `kind` (e.g. COMP-3's `action.connector`)."""
    if not node_type.startswith("action."):
        raise ValueError("an action step's type starts with 'action.'")
    ACTION_TYPES[node_type] = kind


def provider(kind: str) -> ActionProvider:
    try:
        return PROVIDERS[kind]
    except KeyError:
        raise ActionError(f"no action of kind '{kind}' is available on this server") from None


# ------------------------------------------------------------------------------------------------ gateway ---
class ActionGateway:
    """Where a step finds its connections and claims its sends. This base keeps claims in memory (one process) and
    finds no connection: `LocalActions` reads them from the environment, the server's from its database."""

    transport: Any = None  # tests answer HTTP from a mock transport
    public_only: bool = False  # hosted: public addresses only, whatever a step allows
    record_preview: bool = False

    def __init__(self) -> None:
        self._claims: dict[str, str] = {}
        self._counts: dict[str, int] = {}

    async def policy(self) -> Policy:
        return Policy()

    async def connection(self, name: str) -> Connection | None:
        return None

    def smtp(self) -> dict[str, Any] | None:
        """The server's own mail server ({host, port, security, username, password, from}), or None."""
        return None

    def files(self) -> Any:
        """Reads a file field's reference: (bytes, media type, name); None = the reference carries them."""
        return None

    async def claim(self, key: str, run_id: str | None) -> bool:
        """True when this send is the first under `key`; False when an earlier attempt claimed it."""
        if key in self._claims:
            return False
        self._claims[key] = run_id or ""
        return True

    async def release(self, key: str) -> None:
        self._claims.pop(key, None)

    async def count(self, run_id: str | None, mode: Mode) -> int:
        """Count one more action of the run; returns how many it has made (this one included)."""
        k = f"{mode}:{run_id}"
        self._counts[k] = self._counts.get(k, 0) + 1
        if len(self._counts) > 10_000:  # a long-lived process: forget the oldest runs
            for old in list(self._counts)[:5_000]:
                del self._counts[old]
        return self._counts[k]

    async def stopped(self, run_id: str | None) -> bool:
        return False

    async def screen(self, prepared: Prepared, ctx: ActionContext) -> Prepared:
        """What the step is about to send, as it may be sent: the server checks its written text with the
        organisation's output guards (raise `ActionRefused` when one blocks it). Here: unchanged."""
        return prepared

    async def received(self, answer: Any) -> Any:
        """What the other side answered (a web address's body, a business app's result, its error), as the flow may
        read it: the server checks it with the organisation's tool-result guards. Here: unchanged."""
        return answer

    async def record(self, entry: dict[str, Any]) -> None:
        """Keep what a live action did (the server: its audit log)."""

    async def add_row(self, table: str, row: dict[str, str], ctx: ActionContext) -> dict[str, Any]:
        """Add a row (column -> text) to the table named `table`, made on its first row; returns {table, row_id}.
        Raise `ActionError` (nothing added) when it cannot."""
        raise ActionError("this app keeps no tables: send the row to a webhook connection instead")

    async def read_rows(self, table: str, limit: int, ctx: ActionContext) -> dict[str, Any]:
        """The newest `limit` rows of the table named `table`, oldest first: {table, columns, rows, total}.
        Raise `ActionError` when there is no such table."""
        raise ActionError("this app keeps no tables")


class LocalActions(ActionGateway):
    """An exported app's gateway: connections from `AGENTCANVAS_CONNECTION_<NAME>` (JSON {"kind", "config",
    "secret"}), the mail server from `AGENTCANVAS_SMTP_*`, the cap from `AGENTCANVAS_MAX_ACTIONS_PER_RUN`."""

    def __init__(self, environ: dict[str, str] | None = None) -> None:
        super().__init__()
        self.env = environ if environ is not None else os.environ

    def _set(self, name: str) -> str:
        """A setting, or "" when it is not given (a platform's secret store holds no empty value: "unset", "none")."""
        value = (self.env.get(name) or "").strip()
        return "" if value.lower() in ("unset", "none") else value

    async def policy(self) -> Policy:
        domains = [d.strip().lower() for d in self._set("AGENTCANVAS_ACTION_EMAIL_DOMAINS").split(",")]
        return Policy(
            limit=int(self.env.get("AGENTCANVAS_MAX_ACTIONS_PER_RUN") or DEFAULT_LIMIT),
            email_domains=[d for d in domains if d],
        )

    async def connection(self, name: str) -> Connection | None:
        raw = self._set("AGENTCANVAS_CONNECTION_" + re.sub(r"[^A-Za-z0-9]", "_", name).upper())
        if len(raw) > 1 and raw[0] == raw[-1] == "'":  # `docker run --env-file` keeps the quotes a shell needs
            raw = raw[1:-1]
        if not raw:
            return None
        try:
            doc = json.loads(raw)
        except ValueError:
            raise ActionError(f"the connection '{name}' in the environment is not JSON") from None
        return Connection(
            name=name,
            kind=str(doc.get("kind") or ""),
            config=dict(doc.get("config") or {}),
            secret=dict(doc.get("secret") or {}),
        )

    def smtp(self) -> dict[str, Any] | None:
        host, sender = self._set("AGENTCANVAS_SMTP_HOST"), self._set("AGENTCANVAS_SMTP_FROM")
        if not (host and sender):
            return None
        return {
            "host": host,
            "port": int(self._set("AGENTCANVAS_SMTP_PORT") or 587),
            "security": self.env.get("AGENTCANVAS_SMTP_SECURITY") or "starttls",
            "username": self._set("AGENTCANVAS_SMTP_USERNAME") or None,
            "password": self._set("AGENTCANVAS_SMTP_PASSWORD") or None,
            "from": sender,
        }

    def _table_file(self, table: str) -> Any:
        from pathlib import Path

        folder = Path(self.env.get("AGENTCANVAS_TABLES_DIR") or "tables")
        path = folder / (re.sub(r"[^A-Za-z0-9_.-]", "_", table).strip("._") or "table")
        return path.with_name(path.name + ".csv")

    async def read_rows(self, table: str, limit: int, ctx: ActionContext) -> dict[str, Any]:
        path = self._table_file(table)
        try:
            columns, rows, total = await asyncio.to_thread(tail_csv, path, limit)
        except FileNotFoundError:
            raise ActionError(f"there is no table '{table}' yet ({path})") from None
        except (OSError, ValueError) as exc:
            raise ActionError(f"could not read the table '{table}' ({path}): {exc}") from None
        return {"table": table, "columns": columns, "rows": rows, "total": total}

    async def add_row(self, table: str, row: dict[str, str], ctx: ActionContext) -> dict[str, Any]:
        """An exported app keeps a table as a CSV file in AGENTCANVAS_TABLES_DIR (default `tables`)."""
        path = self._table_file(table)
        row_id = hashlib.sha256(f"{table}\x1f{time.time_ns()}\x1f{id(row)}".encode()).hexdigest()[:20]
        try:
            await asyncio.to_thread(append_csv, path, row)
        except OSError as exc:
            raise ActionError(f"could not write the table '{table}' ({path}): {exc.strerror or exc}") from None
        return {"table": table, "row_id": row_id}


_CSV_LOCK = threading.Lock()


def csv_safe(text: str) -> str:
    """A cell as a spreadsheet opens it safely: text that a spreadsheet would run as a formula starts with '."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def tail_csv(path: Any, limit: int) -> tuple[list[str], list[dict[str, str]], int]:
    """(columns, the last `limit` rows, how many there are) of the CSV file at `path`."""
    import csv
    from collections import deque

    with _CSV_LOCK, path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        last: deque[dict[str, str]] = deque(maxlen=limit)
        total = 0
        for row in reader:
            last.append({k: v or "" for k, v in row.items() if k is not None})
            total += 1
        return list(reader.fieldnames or []), list(last), total


def append_csv(path: Any, row: dict[str, str]) -> None:
    """Append `row` to the CSV file at `path`; a column it does not have yet widens the file (rewritten)."""
    import csv

    with _CSV_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        header: list[str] = []
        if path.exists():
            with path.open(newline="", encoding="utf-8") as f:
                header = next(csv.reader(f), [])
        new = [c for c in row if c not in header]
        if header and new:  # a wider table: write it again with the new columns
            with path.open(newline="", encoding="utf-8") as f:
                kept = list(csv.DictReader(f))
            header += new
            tmp = path.with_name(path.name + ".tmp")
            with tmp.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=header)
                w.writeheader()
                w.writerows(kept)
            tmp.replace(path)
        elif not header:
            header = list(row)
            with path.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(header)
        with path.open("a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=header).writerow({k: csv_safe(v) for k, v in row.items()})


@dataclass
class ActionContext:
    """One action's surroundings: the step, the run, the gateway and the mode."""

    node_id: str
    name: str
    gateway: ActionGateway
    mode: Mode
    run_id: str | None = None
    thread_id: str | None = None
    task: str | None = None  # the engine's task (checkpoint namespace), the same on a retry from the same checkpoint
    files: Any = None  # reads a file reference: (bytes, media type, name)
    policy: Policy = field(default_factory=Policy)
    emit: Callable[[dict[str, Any]], None] | None = None  # takes the step's events; None: the graph run's own stream

    def key(self) -> str | None:
        """The send's idempotency key, or None outside a conversation (nothing to resume)."""
        if not self.thread_id or not self.task:
            return None
        return hashlib.sha256(f"{self.thread_id}\x1f{self.node_id}\x1f{self.task}".encode()).hexdigest()


# --------------------------------------------------------------------------------------------- the step ----
def run_mode(resources: Any, config: dict[str, Any] | None = None) -> Mode:
    """Preview in a dry run, on the key-less demo server and when the run says so (test cases, experiments, the
    Copilot's test runs); live otherwise."""
    if getattr(resources, "dry_run", None) is not None or getattr(resources, "preview_actions", False):
        return "preview"
    configurable = ((config or {}).get("configurable")) or {}
    return "preview" if configurable.get(PREVIEW_KEY) else "live"


def _run_config() -> dict[str, Any]:
    try:
        from langgraph.config import get_config

        return dict(get_config())
    except Exception:  # noqa: BLE001 - outside a graph run (a unit test calling the step)
        return {}


def _emit(ctx: ActionContext, event: dict[str, Any]) -> None:
    if ctx.emit is not None:  # a flow of another framework: whoever runs it hands the events on
        ctx.emit(event)
        return
    try:
        from langgraph.config import get_stream_writer

        get_stream_writer()({"ac_action": event})
    except Exception:  # noqa: BLE001 - outside a graph run there is no stream to record to
        pass


def shown(value: Any) -> Any:
    """`value` cut to what may be shown (long strings and lists shortened)."""
    if isinstance(value, str):
        return value if len(value) <= MAX_SHOWN else value[:MAX_SHOWN] + "…"
    if isinstance(value, dict):
        return {str(k): shown(v) for k, v in list(value.items())[:100]}
    if isinstance(value, (list, tuple)):
        return [shown(v) for v in list(value)[:100]]
    return value


async def perform(kind: str, config: dict[str, Any], state: Any, ctx: ActionContext) -> dict[str, Any]:
    """Prepare, then preview or send one action; returns the step's output. Raises `ActionError` when it failed."""
    prov = provider(kind)
    prepared = prov.prepare(config, state, ctx)
    if prov.reads:
        return {"ok": True, "status": "read", **await prov.send(prepared, None, ctx)}
    ctx.policy = await ctx.gateway.policy()
    base = {
        "kind": kind,
        "node": ctx.name,
        "canvas_node_id": ctx.node_id,
        "run_id": ctx.run_id,
        "summary": prepared.summary,
        "connection": prepared.connection,
    }
    made = await ctx.gateway.count(ctx.run_id, ctx.mode)
    if ctx.policy.limit and made > ctx.policy.limit:
        refusal = (
            f"'{ctx.name}' was not run: this run has made its {ctx.policy.limit} actions, the most a run may make "
            "(AGENTCANVAS_MAX_ACTIONS_PER_RUN). A loop that acts on every item may need a smaller batch."
        )
        if ctx.mode == "live":
            await ctx.gateway.record({**base, "status": "refused", "error": refusal})
        raise ActionRefused(refusal)
    try:  # the server's organisation guards see what is about to be sent (AIQ-02b), in a preview too
        prepared = await ctx.gateway.screen(prepared, ctx)
    except ActionRefused as exc:
        if ctx.mode == "live":
            await ctx.gateway.record({**base, "status": "refused", "error": str(exc)})
        raise
    connection: Connection | None = None
    if prepared.connection:
        connection = await ctx.gateway.connection(prepared.connection)
        if connection is not None and prov.connection_kinds and connection.kind not in prov.connection_kinds:
            raise ActionError(
                f"the connection '{prepared.connection}' is a {connection.kind} connection; "
                f"'{ctx.name}' needs one of: {', '.join(prov.connection_kinds)}"
            )
    if ctx.mode == "preview":
        note = (
            ""
            if connection is not None or not prepared.connection
            else (f" (the connection '{prepared.connection}' does not exist yet: add it before the step runs for real)")
        )
        _emit(ctx, {**base, "mode": "preview", "status": "preview", "would_send": shown(prepared.shown)})
        if ctx.gateway.record_preview:
            await ctx.gateway.record({**base, "mode": "preview", "status": "preview"})
        return {
            "ok": True,
            "status": "preview",
            "summary": f"Would {prepared.summary}{note}",
            **prov.preview(prepared, connection),
        }
    if prepared.connection and connection is None:
        raise ActionError(
            f"the connection '{prepared.connection}' does not exist in this project (Settings > Mailboxes and webhooks)"
        )
    if await ctx.gateway.stopped(ctx.run_id):
        raise ActionRefused(f"'{ctx.name}' was not run: this run is being stopped")
    key = ctx.key()
    if key is not None and not await ctx.gateway.claim(key, ctx.run_id):
        _emit(ctx, {**base, "mode": "live", "status": "duplicate"})
        await ctx.gateway.record({**base, "status": "duplicate"})
        return {
            "ok": True,
            "status": "duplicate",
            "summary": f"Not sent again: an earlier attempt of this step already did, or may have ({prepared.summary})",
        }
    try:
        detail = await prov.send(prepared, connection, ctx)
    except ActionError as exc:
        if key is not None and exc.sent is False:
            await ctx.gateway.release(key)  # nothing went out: a retry may send
        status = "refused" if isinstance(exc, ActionRefused) else "failed"
        _emit(ctx, {**base, "mode": "live", "status": status, "error": str(exc)})
        await ctx.gateway.record({**base, "status": status, "error": str(exc), "sent": exc.sent})
        raise
    except Exception:  # an unexpected failure: whether it went out is unknown, so it is not repeated
        await ctx.gateway.record({**base, "status": "failed", "error": "unexpected failure", "sent": None})
        raise
    _emit(ctx, {**base, "mode": "live", "status": "sent"})
    await ctx.gateway.record({**base, "status": "sent", **{k: v for k, v in detail.items() if k in AUDITED}})
    detail = {k: await ctx.gateway.received(v) if k in prov.answers else v for k, v in detail.items()}
    return {"ok": True, "status": "sent", "summary": prepared.summary[:1].upper() + prepared.summary[1:], **detail}


AUDITED = ("status_code", "message_id", "recipients", "channel", "ts", "table", "row_id")


def action_node(
    *, node_id: str, name: str, type_: str, config: dict[str, Any], resources: Any = None
) -> Callable[[Any], Any]:
    """A flow step that acts (`action.*`): its output field gets {ok, status, summary, ...}. With "If it fails" set
    to continue, a failure is written there ({ok: false, error}) and the flow goes on; else the run stops."""

    async def run(state: Any) -> dict[str, Any]:
        return await act(type_, config, state, context(node_id, name, resources))

    run.__name__ = name
    return run


async def act(type_: str, config: dict[str, Any], state: Any, ctx: ActionContext) -> dict[str, Any]:
    """One step that acts, whatever framework runs the workflow: performs it, applies the step's "If it fails" and
    returns the field it sets ({} without one)."""
    output = config.get("output")
    on_error: OnError = config.get("on_error") or "stop"
    kind = ACTION_TYPES.get(type_) or type_.removeprefix("action.")
    try:
        result = await perform(kind, config, state, ctx)
    except ActionRefused:
        raise
    except ActionError as exc:
        if on_error != "continue":
            raise
        said = await ctx.gateway.received(str(exc)) if provider(kind).answers else str(exc)  # may quote the answer
        result = {"ok": False, "status": "failed", "error": said}
    return {output: result} if output else {}


class FlowMessage(dict):  # type: ignore[type-arg]
    """A chat message of a flow (plain JSON), read by a template as LangGraph's message objects are."""

    @property
    def content(self) -> Any:
        return self.get("content")

    @property
    def type(self) -> str:
        return str(self.get("type") or self.get("role") or "")


_ROLES = {"human", "user", "ai", "assistant", "system", "tool"}


def flow_state(values: dict[str, Any]) -> dict[str, Any]:
    """A flow's fields as a step that acts reads them: a conversation's messages are messages, so a setting that is
    `{{ state.messages }}` sends their text, not their JSON."""

    def message(v: Any) -> bool:
        return isinstance(v, dict) and "content" in v and (v.get("type") or v.get("role")) in _ROLES

    return {
        k: [FlowMessage(m) for m in v] if isinstance(v, list) and v and all(message(m) for m in v) else v
        for k, v in values.items()
    }


def context(node_id: str, name: str, resources: Any) -> ActionContext:
    """The surroundings of one step that acts, inside a graph run: its gateway, mode, run and task."""
    cfg = _run_config()
    configurable = cfg.get("configurable") or {}
    return ActionContext(
        node_id=node_id,
        name=name,
        gateway=getattr(resources, "actions", None) or _local(resources),
        mode=run_mode(resources, cfg),
        # the server's run id; an exported app's ("ac_run"): a run's cap counts that run's actions, not the process's
        run_id=(cfg.get("metadata") or {}).get("run_id") or (cfg.get("metadata") or {}).get("ac_run"),
        thread_id=configurable.get("thread_id"),
        task=configurable.get("checkpoint_ns") or configurable.get("__pregel_task_id"),
        files=getattr(resources, "files", None),
    )


_LOCAL: dict[int, LocalActions] = {}


def _local(resources: Any) -> ActionGateway:
    """The gateway of a Resources without the server's: one per Resources (its claims and counts)."""
    if resources is None:
        return LocalActions()
    gw = getattr(resources, "_local_actions", None)
    if gw is None:
        gw = LocalActions()
        gw.transport = getattr(resources, "http_transport", None)
        gw.public_only = bool(getattr(resources, "public_only", False))
        try:
            resources._local_actions = gw
        except AttributeError:  # pragma: no cover - a resources object that takes no attributes
            pass
    return gw


# ----------------------------------------------------------------------------------------------- helpers ----
def value_of(template: Any, state: Any) -> Any:
    """A setting's value with the run's data: a template that is exactly one field gives the field's own value (a
    list stays a list), any other template its text; a non-string as it is."""
    if not isinstance(template, str):
        return template
    m = WHOLE_FIELD.match(template)
    if m:
        value = state.get(m.group(1)) if hasattr(state, "get") else None
        for part in [p for p in m.group(2).split(".") if p]:
            value = value.get(part) if isinstance(value, dict) else getattr(value, part, None)
        return _plain(value)
    return render_template(template, state) if "{" in template else template


def text_of(template: Any, state: Any) -> str:
    value = value_of(template, state)
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def _plain(value: Any) -> Any:
    if hasattr(value, "content") and hasattr(value, "type"):  # a message: its text
        content = value.content
        return content if isinstance(content, str) else json.dumps(content, default=str)
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "model_dump"):
        return _plain(value.model_dump())
    return value


def _pairs(config: dict[str, Any], key: str, state: Any) -> dict[str, Any]:
    raw = config.get(key) or {}
    if isinstance(raw, list):  # [{name, value}] as a list (an older shape, or written by hand)
        raw = {str(p.get("name") or p.get("key")): p.get("value") for p in raw if isinstance(p, dict)}
    return {str(k): value_of(v, state) for k, v in raw.items() if str(k).strip()}


def _host_allowed(host: str, allowed: Sequence[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d.lower().strip() or host.endswith("." + d.lower().strip()) for d in allowed if d.strip())


# ------------------------------------------------------------------------------------------- HTTP request ----
HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
HTTP_AUTH_SCHEMES = ("bearer", "api_key", "basic")
MAX_RESPONSE_CHARS = 20_000


def url_host(template: str) -> str | None:
    """The host of a URL setting when it is written out (not a template), else None."""
    if "{" in template.split("//", 1)[-1].split("/", 1)[0]:
        return None
    return urlsplit(template.strip()).hostname


class HttpAction(ActionProvider):
    kind, label = "http", "HTTP request"
    connection_kinds = ("http_auth",)
    answers = ("body",)

    def prepare(self, config: dict[str, Any], state: Any, ctx: ActionContext) -> Prepared:
        method = str(config.get("method") or "POST").upper()
        if method not in HTTP_METHODS:
            raise ActionError(f"'{ctx.name}': the method {method} is not one of {', '.join(HTTP_METHODS)}")
        url = text_of(config.get("url") or "", state).strip()
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ActionError(f"'{ctx.name}': '{url[:200]}' is not a web address (https://…)")
        if parts.username or parts.password:
            raise ActionError(f"'{ctx.name}': put no user name or password in the address; use a connection")
        allowed = [str(d) for d in config.get("allowed_domains") or [] if str(d).strip()]
        fixed = url_host(str(config.get("url") or ""))
        if not allowed and fixed:
            allowed = [fixed]  # a written-out address may be called; a templated host needs its allowed domains
        if not _host_allowed(parts.hostname, allowed):
            raise ActionError(
                f"'{ctx.name}': '{parts.hostname}' is not one of the step's allowed domains "
                f"({', '.join(allowed) or 'none set'})"
            )
        query = {
            k: v if isinstance(v, str) else json.dumps(v, default=str)
            for k, v in _pairs(config, "query", state).items()
        }
        headers = {
            k: v if isinstance(v, str) else json.dumps(v, default=str)
            for k, v in _pairs(config, "headers", state).items()
        }
        if any("\n" in k + v or "\r" in k + v for k, v in headers.items()):
            raise ActionError(f"'{ctx.name}': a header holds a line break")
        body_type = str(config.get("body_type") or ("none" if method in ("GET", "DELETE") else "json"))
        body: Any = None
        if body_type != "none":
            raw = config.get("raw_body")
            body = text_of(raw, state) if isinstance(raw, str) and raw.strip() else _pairs(config, "body", state)
        connection = str(config.get("connection") or "").strip() or None
        where = f"{parts.hostname}{parts.path or '/'}"
        return Prepared(
            params={
                "method": method,
                "url": url,
                "query": query,
                "headers": headers,
                "body_type": body_type,
                "body": body,
                "allowed": allowed,
                "private_ok": bool(config.get("allow_private_network")),
                "timeout": float(config.get("timeout") or 20),
            },
            shown=shown({"method": method, "url": url, "query": query, "headers": headers, "body": body}),
            summary=f"send {method} {where}",
            connection=connection,
            texts=("query", "body"),
        )

    def preview(self, prepared: Prepared, connection: Connection | None) -> dict[str, Any]:
        return {"status_code": None, "body": None, "request": prepared.shown}

    async def send(self, prepared: Prepared, connection: Connection | None, ctx: ActionContext) -> dict[str, Any]:
        import httpx

        from agentcanvas.adapters.langchain.nodes import ToolException, http_request

        p = prepared.params
        headers = dict(p["headers"])
        if connection is not None:
            host = urlsplit(p["url"]).hostname or ""
            hosts = [str(h) for h in connection.config.get("hosts") or []]
            if not _host_allowed(host, hosts):  # a credential goes only where its connection says
                raise ActionRefused(
                    f"the connection '{connection.name}' may only be used for "
                    f"{', '.join(hosts) or 'no host'}; not for {host}"
                )
            headers.update(auth_headers(connection))
        content, json_body = None, None
        if p["body_type"] == "json" and p["body"] is not None:
            if isinstance(p["body"], str):
                content = p["body"].encode()
                headers.setdefault("Content-Type", "application/json")
            else:
                json_body = p["body"]
        elif p["body_type"] == "form" and p["body"] is not None:
            from urllib.parse import urlencode

            form = p["body"] if isinstance(p["body"], dict) else {}
            content = urlencode({k: v if isinstance(v, str) else json.dumps(v) for k, v in form.items()}).encode()
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        elif p["body_type"] == "text" and p["body"] is not None:
            content = (p["body"] if isinstance(p["body"], str) else json.dumps(p["body"])).encode()
            headers.setdefault("Content-Type", "text/plain; charset=utf-8")
        try:
            answer = await http_request(
                p["method"],
                p["url"],
                allowed=p["allowed"],
                who=f"'{ctx.name}'",
                headers=headers,
                params=p["query"] or None,
                json_body=json_body,
                content=content,
                private_ok=p["private_ok"] and not ctx.gateway.public_only,
                timeout=p["timeout"],
                max_bytes=MAX_RESPONSE_CHARS * 4,
                transport=ctx.gateway.transport,
            )
        except ToolException as exc:  # refused before connecting
            raise ActionError(str(exc), sent=False) from None
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ActionError(
                f"could not reach {urlsplit(p['url']).hostname}: {type(exc).__name__}", sent=False
            ) from None
        except httpx.HTTPError as exc:  # the request may have arrived
            raise ActionError(
                f"{urlsplit(p['url']).hostname} did not answer in time or broke off "
                f"({type(exc).__name__}); it may have received the request",
                sent=None,
            ) from None
        text = answer.text(MAX_RESPONSE_CHARS)
        body: Any = text
        if "json" in answer.headers.get("content-type", ""):
            try:
                body = json.loads(text)
            except ValueError:
                pass
        if answer.status_code >= 400:
            sent = False if answer.status_code in (400, 401, 403, 404, 405, 413, 415, 422, 429) else None
            raise ActionError(
                f"{urlsplit(p['url']).hostname} answered HTTP {answer.status_code}: {text[:300]}", sent=sent
            )
        return {"status_code": answer.status_code, "body": body}


def auth_headers(connection: Connection) -> dict[str, str]:
    """The headers that sign a request in with an `http_auth` connection."""
    import base64

    scheme = str(connection.config.get("scheme") or "bearer")
    secret = connection.secret
    if scheme == "bearer":
        return {"Authorization": f"Bearer {secret.get('token') or ''}"}
    if scheme == "api_key":
        return {str(connection.config.get("header") or "X-API-Key"): str(secret.get("token") or "")}
    if scheme == "basic":
        pair = f"{connection.config.get('username') or ''}:{secret.get('password') or ''}"
        return {"Authorization": "Basic " + base64.b64encode(pair.encode()).decode()}
    raise ActionError(f"the connection '{connection.name}' has an unknown sign-in scheme '{scheme}'")


# ------------------------------------------------------------------------------------------------ e-mail ----
def addresses(value: Any) -> list[str]:
    """E-mail addresses from a setting's value: a list, or text separated by commas, semicolons or lines."""
    items = value if isinstance(value, list) else re.split(r"[,;\n]", str(value or ""))
    out: list[str] = []
    for raw in items:
        item = str(raw).strip()
        m = re.match(r"^.*<([^<>]+)>$", item)  # "Name <a@b.c>"
        address = (m.group(1) if m else item).strip()
        if address and address not in out:
            out.append(address)
    return out


def ascii_domain(domain: str) -> str:
    """A domain as mail servers and DNS take it: `müller.example` is `xn--mller-kva.example`. ValueError when it is
    none."""
    if domain.isascii():
        return domain
    import idna  # httpx brings it

    return idna.encode(domain, uts46=True).decode()


def ascii_address(address: str) -> str:
    """An e-mail address with its domain as `ascii_domain` writes it (ValueError)."""
    name, _, domain = address.rpartition("@")
    return f"{name}@{ascii_domain(domain)}"


def checked_addresses(found: list[str], who: str) -> list[str]:
    """The addresses as they are sent to, and shown to whoever approves: a domain that only looks like another one
    is told apart."""
    out = []
    for a in found:
        try:
            if not EMAIL.match(a) or "\n" in a or "\r" in a:
                raise ValueError
            out.append(ascii_address(a))
        except ValueError:
            raise ActionError(f"'{who}': '{a[:100]}' is not an e-mail address") from None
    return out


def domain_allowed(address: str, domains: Sequence[str]) -> bool:
    if not domains:
        return True
    allowed = []
    for d in domains:
        try:
            allowed.append(ascii_domain(d.strip()))
        except ValueError:  # not a domain: it allows nothing
            continue
    try:
        return _host_allowed(ascii_domain(address.rsplit("@", 1)[-1]), allowed)
    except ValueError:
        return False


def stamp(msg: EmailMessage, sender: str) -> str:
    """Give an e-mail the date and the id every message carries (mail servers count one without as junk, and people's
    programs sort it wrong). Returns the id."""
    message_id = make_msgid(domain=sender.rsplit("@", 1)[-1].strip("> ") or None)
    msg["Date"], msg["Message-ID"] = format_datetime(datetime.now(UTC)), message_id
    return message_id


class EmailAction(ActionProvider):
    kind, label = "email", "Send email"
    connection_kinds = ("smtp",)

    def prepare(self, config: dict[str, Any], state: Any, ctx: ActionContext) -> Prepared:
        to = addresses(value_of(config.get("to"), state))
        cc = addresses(value_of(config.get("cc"), state))
        bcc = addresses(value_of(config.get("bcc"), state))
        if not to:
            raise ActionError(f"'{ctx.name}': nobody to send to (the To setting is empty)")
        to, cc, bcc = (checked_addresses(found, ctx.name) for found in (to, cc, bcc))
        if len(to) + len(cc) + len(bcc) > MAX_RECIPIENTS:
            raise ActionError(f"'{ctx.name}': more than {MAX_RECIPIENTS} recipients")
        reply_to = checked_addresses(addresses(value_of(config.get("reply_to"), state)), ctx.name)
        subject = " ".join(text_of(config.get("subject") or "", state).split())[:300]
        body = text_of(config.get("body") or "", state)
        thread = text_of(config.get("reply_to_message") or "", state).strip()
        if thread and not re.match(r"^<?[^<>\s]+@[^<>\s]+>?$", thread):
            raise ActionError(f"'{ctx.name}': '{thread[:100]}' is not a message id (<…@…>)")
        if thread and not thread.startswith("<"):
            thread = f"<{thread}>"
        if thread and not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        files = [str(f) for f in config.get("attachments") or [] if isinstance(f, str)]
        refs = []
        for name in files:
            value = state.get(name) if hasattr(state, "get") else None
            refs += [
                v
                for v in (value if isinstance(value, list) else [value])
                if isinstance(v, dict) and v.get("kind") == "file"
            ]
        connection = str(config.get("connection") or "").strip() or None
        everyone = [*to, *cc, *bcc]
        first = to[0] + (f" and {len(everyone) - 1} more" if len(everyone) > 1 else "")
        return Prepared(
            params={
                "to": to,
                "cc": cc,
                "bcc": bcc,
                "reply_to": reply_to,
                "subject": subject,
                "body": body,
                "thread": thread or None,
                "files": refs,
                "from_name": str(config.get("from_name") or ""),
            },
            shown=shown(
                {
                    "to": to,
                    "cc": cc,
                    "bcc": bcc,
                    "subject": subject,
                    "body": body,
                    "attachments": [str(r.get("name") or "file") for r in refs],
                    **({"in_reply_to": thread} if thread else {}),
                }
            ),
            summary=f"send an e-mail to {first}: “{subject[:80]}”",
            connection=connection,
            texts=("subject", "body"),
        )

    def preview(self, prepared: Prepared, connection: Connection | None) -> dict[str, Any]:
        return {
            "message_id": None,
            "recipients": len(prepared.params["to"] + prepared.params["cc"] + prepared.params["bcc"]),
            "email": prepared.shown,
        }

    async def send(self, prepared: Prepared, connection: Connection | None, ctx: ActionContext) -> dict[str, Any]:
        p = prepared.params
        everyone = [*p["to"], *p["cc"], *p["bcc"]]
        refused = [a for a in everyone if not domain_allowed(a, ctx.policy.email_domains)]
        if refused:
            raise ActionRefused(
                f"'{ctx.name}' may only send to addresses at {', '.join(ctx.policy.email_domains)} "
                f"(the organisation's allow-list); not to {', '.join(refused[:5])}"
            )
        if connection is not None:
            server = {**connection.config, **{k: v for k, v in connection.secret.items() if k == "password"}}
            server["trusted"] = False
        else:
            server = ctx.gateway.smtp()
            if server is None:
                raise ActionError(
                    "no mail server: choose an e-mail connection on the step, or ask the operator to "
                    "set AGENTCANVAS_SMTP_HOST and AGENTCANVAS_SMTP_FROM"
                )
            server = {**server, "trusted": True}
        sender = str(server.get("from") or "")
        if not EMAIL.match(addresses(sender)[0] if sender else ""):
            raise ActionError("the mail server's From address is not set")
        if not sender.isascii():
            sender = checked_addresses(addresses(sender), ctx.name)[0]
        msg = EmailMessage()
        msg["From"] = formataddr((p["from_name"], sender)) if p["from_name"] else sender
        msg["To"] = ", ".join(p["to"])
        if p["cc"]:
            msg["Cc"] = ", ".join(p["cc"])
        if p["reply_to"]:
            msg["Reply-To"] = ", ".join(p["reply_to"])
        msg["Subject"] = p["subject"]
        message_id = stamp(msg, sender)
        if p["thread"]:
            msg["In-Reply-To"] = p["thread"]
            msg["References"] = p["thread"]
        msg.set_content(p["body"])
        size = 0
        for ref in p["files"]:
            data, media, name = await _read_file(ref, ctx)
            size += len(data)
            if size > MAX_ATTACHMENT_BYTES:
                raise ActionError(
                    f"'{ctx.name}': the attachments are larger than {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB together"
                )
            main, _, sub = (media or "application/octet-stream").partition("/")
            msg.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
        await deliver_smtp(server, msg, everyone, public_only=ctx.gateway.public_only)
        return {"message_id": message_id, "recipients": len(everyone)}


async def _read_file(ref: dict[str, Any], ctx: ActionContext) -> tuple[bytes, str, str]:
    from agentcanvas.filecontent import read_inline

    read = ctx.files or read_inline
    try:
        return await read(ref)
    except Exception as exc:  # noqa: BLE001 - a missing or unreadable file: nothing was sent
        raise ActionError(f"'{ctx.name}': could not attach '{ref.get('name') or 'a file'}': {exc}") from None


# ------------------------------------------------------------------------------------------------- SMTP ----
class _PinnedSMTP(smtplib.SMTP):
    """SMTP to an address checked beforehand (no second DNS answer can move it); TLS checks the server's name."""

    def __init__(self, name: str, address: str, timeout: float) -> None:
        self._name, self._address = name, address
        super().__init__(timeout=timeout)

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        return socket.create_connection((self._address, port), timeout, self.source_address)


class _PinnedSMTPSSL(smtplib.SMTP_SSL):
    def __init__(self, name: str, address: str, timeout: float, context: ssl.SSLContext) -> None:
        self._name, self._address = name, address
        super().__init__(timeout=timeout, context=context)

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        sock = socket.create_connection((self._address, port), timeout, self.source_address)
        return self.context.wrap_socket(sock, server_hostname=self._name)


def smtp_connect(name: str, address: str, port: int, security: str, timeout: float) -> smtplib.SMTP:
    """An SMTP session with `name`'s server at `address` (tests replace this)."""
    context = ssl.create_default_context()
    server: smtplib.SMTP
    if security == "tls":
        server = _PinnedSMTPSSL(name, address, timeout, context)
    else:
        server = _PinnedSMTP(name, address, timeout)
    server.connect(name, port)  # to `address` (`_get_socket`); the name stays the one TLS checks
    if security == "starttls":
        server.starttls(context=context)
    return server


async def smtp_address(host: str, port: int, *, trusted: bool, public_only: bool) -> str:
    """The address to reach a mail server at: the operator's own (`trusted`) as it resolves; a connection's never a
    link-local or cloud metadata one, and in the hosted edition only a public one."""
    if trusted:
        return host
    from agentcanvas.adapters.langchain.nodes import ToolException, _connect_address

    try:
        return await _connect_address(host, port, private_ok=not public_only)
    except ToolException as exc:
        raise ActionError(str(exc), sent=False) from None


async def deliver_smtp(server: dict[str, Any], msg: EmailMessage, recipients: list[str], *, public_only: bool) -> None:
    host = str(server.get("host") or "")
    if not host:
        raise ActionError("the mail server has no host")
    port = int(server.get("port") or 587)
    security = str(server.get("security") or "starttls")
    address = await smtp_address(host, port, trusted=bool(server.get("trusted")), public_only=public_only)

    def send() -> None:
        started = time.monotonic()
        try:
            session = smtp_connect(host, address, port, security, SMTP_TIMEOUT_S)
        except (OSError, smtplib.SMTPException) as exc:
            raise ActionError(
                f"could not reach the mail server: {type(exc).__name__}: {str(exc)[:200]}", sent=False
            ) from None
        try:
            with session:
                if server.get("username"):
                    session.login(str(server["username"]), str(server.get("password") or ""))
                refused = session.send_message(msg, to_addrs=recipients)
        except smtplib.SMTPRecipientsRefused as exc:
            raise ActionError(f"the mail server refused every recipient ({len(exc.recipients)})", sent=False) from None
        except (smtplib.SMTPAuthenticationError, smtplib.SMTPSenderRefused) as exc:
            raise ActionError(f"the mail server refused the message: {exc.smtp_code}", sent=False) from None
        except smtplib.SMTPNotSupportedError:
            raise ActionError(
                "the mail server takes no address with letters such as ü before the @", sent=False
            ) from None
        except (OSError, smtplib.SMTPException) as exc:
            took = time.monotonic() - started
            raise ActionError(
                f"the mail server: {type(exc).__name__}: {str(exc)[:200]} (after {took:.0f} s); "
                "it may have taken the message",
                sent=None,
            ) from None
        if refused:
            raise ActionError(f"sent, but the mail server refused {len(refused)} recipient(s)", sent=True)

    await asyncio.to_thread(send)


async def test_smtp(server: dict[str, Any], *, public_only: bool) -> None:
    """Connect and sign in to a mail server, sending nothing (a connection's Test button)."""
    host, port = str(server.get("host") or ""), int(server.get("port") or 587)
    if not host:
        raise ActionError("the mail server has no host")
    address = await smtp_address(host, port, trusted=False, public_only=public_only)

    def check() -> None:
        try:
            with smtp_connect(host, address, port, str(server.get("security") or "starttls"), SMTP_TIMEOUT_S) as s:
                if server.get("username"):
                    s.login(str(server["username"]), str(server.get("password") or ""))
                s.noop()
        except (OSError, smtplib.SMTPException) as exc:
            raise ActionError(f"{type(exc).__name__}: {str(exc)[:200]}") from None

    await asyncio.to_thread(check)


# ------------------------------------------------------------------------------------ requests to a service ----
NOT_SENT = (400, 401, 403, 404, 405, 410, 413, 415, 422, 429)  # answers that say the request was not taken


async def post_json(
    ctx: ActionContext,
    url: str,
    body: Any,
    *,
    allowed: Sequence[str],
    headers: dict[str, str] | None = None,
    private_ok: bool = False,
    timeout: float = 20.0,
) -> Any:
    """POST `body` as JSON through the flow's checked HTTP path (`nodes.http_request`: pinned address, no redirects,
    capped answer). Errors name the host only: a webhook's address is its secret."""
    import httpx

    from agentcanvas.adapters.langchain.nodes import ToolException, http_request

    host = urlsplit(url).hostname or "the service"
    try:
        answer = await http_request(
            "POST",
            url,
            allowed=allowed,
            who=f"'{ctx.name}'",
            headers={"Content-Type": "application/json; charset=utf-8", **(headers or {})},
            content=json.dumps(body, ensure_ascii=False, default=str).encode(),
            private_ok=private_ok and not ctx.gateway.public_only,
            timeout=timeout,
            max_bytes=MAX_RESPONSE_CHARS,
            transport=ctx.gateway.transport,
        )
    except ToolException as exc:  # refused before connecting
        raise ActionError(str(exc), sent=False) from None
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        raise ActionError(f"could not reach {host}: {type(exc).__name__}", sent=False) from None
    except httpx.HTTPError as exc:  # the request may have arrived
        raise ActionError(
            f"{host} did not answer in time or broke off ({type(exc).__name__}); it may have received it", sent=None
        ) from None
    if answer.status_code >= 400:
        raise ActionError(
            f"{host} answered HTTP {answer.status_code}: {answer.text(300)}",
            sent=False if answer.status_code in NOT_SENT else None,
        )
    return answer


def webhook_of(connection: Connection) -> tuple[str, str, dict[str, str]]:
    """A webhook connection's address, host and sign-in header (its optional token, as a bearer token)."""
    url = str(connection.secret.get("url") or "")
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ActionError(
            f"the connection '{connection.name}' has no web address: enter it in Settings > Mailboxes and webhooks"
        )
    if parts.scheme == "http" and not connection.config.get("allow_private_network"):
        raise ActionRefused(f"the connection '{connection.name}' has a plain http address: use its https address")
    token = str(connection.secret.get("token") or "")
    return url, parts.hostname, ({"Authorization": f"Bearer {token}"} if token else {})


# ------------------------------------------------------------------------------------------- Post message ----
# (the same hosts as services/notifier.py's; this module imports nothing from the server)
SLACK_HOSTS = ("hooks.slack.com", "hooks.slack-gov.com")
SLACK_API = "https://slack.com/api/chat.postMessage"
# Teams "Workflows" webhooks (Power Automate), and the older Office 365 connector addresses
TEAMS_HOSTS = ("logic.azure.com", "api.powerplatform.com", "webhook.office.com")
MESSAGE_KINDS = ("slack_webhook", "slack_bot", "teams_webhook", "webhook")
MAX_MESSAGE_CHARS = 25_000  # a Teams card is at most 28 KB
MAX_DETAILS = 25
SLACK_CHANNEL = re.compile(r"^[#@]?[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
SLACK_TS = re.compile(r"^\d{1,12}\.\d{1,9}$")
# after these Slack may have posted the message all the same
SLACK_UNSURE = ("fatal_error", "internal_error", "service_unavailable")
SLACK_ERRORS = {
    "not_in_channel": "the bot is not in that channel: invite it first (in Slack: /invite @your-bot)",
    "channel_not_found": "Slack has no channel by that name that the bot can see: check it, or use its ID (C0…)",
    "invalid_auth": "Slack did not accept the bot token: enter it again in Settings > Mailboxes and webhooks",
    "not_authed": "Slack did not accept the bot token: enter it again in Settings > Mailboxes and webhooks",
    "token_revoked": "the bot token was revoked: enter a new one in Settings > Mailboxes and webhooks",
    "account_inactive": "the bot's Slack account is deactivated",
    "missing_scope": "the Slack app needs the chat:write permission (scope): add it and reinstall the app",
    "is_archived": "that channel is archived",
    "msg_too_long": "the message is too long for Slack",
    "ratelimited": "Slack asked to slow down: try again in a minute",
}


def slack_escape(text: str) -> str:
    """Text from the run cannot mention @channel or make disguised links in Slack."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class _SlackText(str):
    """A text of the run's data, escaped for Slack; `.content` gives it too (a message's text, as in templates)."""

    @property
    def content(self) -> str:
        return str(self)


def _escaped(value: Any) -> Any:
    if hasattr(value, "content") and hasattr(value, "type"):  # a message: its text
        content = value.content
        return _SlackText(slack_escape(content if isinstance(content, str) else json.dumps(content, default=str)))
    if isinstance(value, str):
        return _SlackText(slack_escape(value))
    if isinstance(value, dict):
        return {str(k): _escaped(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_escaped(v) for v in value]
    if hasattr(value, "model_dump"):
        return _escaped(value.model_dump())
    return value


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class MessageAction(ActionProvider):
    """Post a message (a title, text, details and a button) to Slack (an incoming webhook, or a bot in a channel),
    Microsoft Teams (a Workflows webhook: an Adaptive Card) or any webhook (JSON)."""

    kind, label = "message", "Post a message"
    connection_kinds = MESSAGE_KINDS
    connection_required = True

    def prepare(self, config: dict[str, Any], state: Any, ctx: ActionContext) -> Prepared:
        connection = str(config.get("connection") or "").strip()
        if not connection:
            raise ActionError(f"'{ctx.name}': choose where to post (a Slack, Teams or webhook connection)")

        def render(data: Any) -> dict[str, Any]:
            details = {k: _cut(_as_text(v), 2000) for k, v in _pairs(config, "fields", data).items()}
            return {
                "title": _cut(" ".join(text_of(config.get("title") or "", data).split()), 250),
                "text": _cut(text_of(config.get("text") or "", data).strip(), MAX_MESSAGE_CHARS),
                "fields": dict(list(details.items())[:MAX_DETAILS]),
            }

        plain = render(state)
        if not plain["text"] and not plain["title"]:
            raise ActionError(f"'{ctx.name}': nothing to post (the Message is empty)")
        data = {str(k): _escaped(v) for k, v in state.items()} if hasattr(state, "items") else state
        slack = render(data)  # what the run wrote cannot @mention everyone or hide a link in Slack
        link = text_of(config.get("link_url") or "", state).strip()
        if link:
            parts = urlsplit(link)
            if parts.scheme not in ("https", "http") or not parts.hostname:
                raise ActionError(f"'{ctx.name}': the button's link '{link[:200]}' is not a web address (https://…)")
        label = _cut(" ".join(str(config.get("link_label") or "Open").split()), 75) or "Open"
        channel = text_of(config.get("channel") or "", state).strip()
        if channel and not SLACK_CHANNEL.match(channel):
            raise ActionError(f"'{ctx.name}': '{channel[:100]}' is not a Slack channel (#support, or its ID C0…)")
        thread = text_of(config.get("thread") or "", state).strip()
        if thread and not SLACK_TS.match(thread):
            raise ActionError(f"'{ctx.name}': '{thread[:100]}' is not a Slack message's ts (e.g. 1712345678.000100)")
        about = plain["title"] or plain["text"]
        return Prepared(
            params={"plain": plain, "slack": slack, "link": link, "label": label, "channel": channel, "thread": thread},
            shown=shown(
                {
                    **plain,
                    **({"button": {"label": label, "link": link}} if link else {}),
                    **({"channel": channel} if channel else {}),
                    **({"thread": thread} if thread else {}),
                }
            ),
            summary=f"post a message to '{connection}'{f' ({channel})' if channel else ''}: “{_cut(about, 80)}”",
            connection=connection,
            texts=("plain", "slack"),
        )

    def preview(self, prepared: Prepared, connection: Connection | None) -> dict[str, Any]:
        return {"channel": None, "ts": None, "message": prepared.shown}

    async def send(self, prepared: Prepared, connection: Connection | None, ctx: ActionContext) -> dict[str, Any]:
        if connection is None:  # pragma: no cover - `perform` refuses a missing connection first
            raise ActionError(f"'{ctx.name}' has no connection to post through")
        p = prepared.params
        if connection.kind == "slack_webhook":
            url = str(connection.secret.get("url") or "")
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.hostname not in SLACK_HOSTS or not parts.path.startswith("/services/"):
                raise ActionRefused(f"the connection '{connection.name}' is not a Slack incoming webhook address")
            answer = await post_json(ctx, url, slack_payload(p), allowed=[parts.hostname])
            return {"status_code": answer.status_code}
        if connection.kind == "slack_bot":
            token = str(connection.secret.get("token") or "")
            if not token:
                raise ActionError(f"the connection '{connection.name}' has no bot token: enter it in Settings")
            channel = p["channel"] or str(connection.config.get("channel") or "")
            if not channel:
                raise ActionError(f"'{ctx.name}': say which Slack channel to post in (on the step or its connection)")
            body = {**slack_payload(p), "channel": channel, "unfurl_links": False}
            if p["thread"]:
                body["thread_ts"] = p["thread"]
            answer = await post_json(
                ctx, SLACK_API, body, allowed=["slack.com"], headers={"Authorization": f"Bearer {token}"}
            )
            try:
                got = json.loads(answer.text())
            except ValueError:
                raise ActionError("Slack's answer was not JSON; the message may have been posted", sent=None) from None
            if not got.get("ok"):
                why = str(got.get("error") or "unknown_error")
                raise ActionError(f"Slack: {SLACK_ERRORS.get(why, why)}", sent=None if why in SLACK_UNSURE else False)
            return {"channel": got.get("channel"), "ts": got.get("ts")}
        if connection.kind == "teams_webhook":
            url = str(connection.secret.get("url") or "")
            parts = urlsplit(url)
            if parts.scheme != "https" or not _host_allowed(parts.hostname or "", TEAMS_HOSTS):
                raise ActionRefused(f"the connection '{connection.name}' is not a Teams workflow webhook address")
            answer = await post_json(ctx, url, teams_card(p), allowed=[parts.hostname or ""])
            return {"status_code": answer.status_code}
        url, host, headers = webhook_of(connection)
        body = {
            **p["plain"],
            "link": {"url": p["link"], "label": p["label"]} if p["link"] else None,
            "step": ctx.name,
            "run_id": ctx.run_id,
        }
        answer = await post_json(
            ctx, url, body, allowed=[host], headers=headers,
            private_ok=bool(connection.config.get("allow_private_network")),
        )  # fmt: skip
        return {"status_code": answer.status_code}


def slack_payload(p: dict[str, Any]) -> dict[str, Any]:
    """A message as Slack's Block Kit: a header, the text in sections, the details as fields, a link button."""
    m = p["slack"]
    blocks: list[dict[str, Any]] = []
    if p["plain"]["title"]:  # plain text: Slack shows it as it is
        blocks.append({"type": "header", "text": {"type": "plain_text", "text": _cut(p["plain"]["title"], 150)}})
    text = m["text"]
    while text and len(blocks) < 40:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": text[:3000]}})
        text = text[3000:]
    fields = [{"type": "mrkdwn", "text": _cut(f"*{slack_escape(k)}*\n{v}", 2000)} for k, v in m["fields"].items()]
    for i in range(0, len(fields), 10):
        blocks.append({"type": "section", "fields": fields[i : i + 10]})
    if p["link"]:
        button = {"type": "button", "text": {"type": "plain_text", "text": p["label"]}, "url": p["link"]}
        blocks.append({"type": "actions", "elements": [button]})
    return {"text": _cut(m["title"] or m["text"], 3000), "blocks": blocks}


def teams_card(p: dict[str, Any]) -> dict[str, Any]:
    """A message as an Adaptive Card, the way a Teams "Workflows" webhook takes it."""
    m = p["plain"]
    body: list[dict[str, Any]] = []
    if m["title"]:
        body.append({"type": "TextBlock", "text": m["title"], "weight": "Bolder", "size": "Medium", "wrap": True})
    if m["text"]:
        body.append({"type": "TextBlock", "text": m["text"], "wrap": True})
    if m["fields"]:
        facts = [{"title": k, "value": _cut(v, 1000)} for k, v in m["fields"].items()]
        body.append({"type": "FactSet", "facts": facts})
    card: dict[str, Any] = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
    }
    if p["link"]:
        card["actions"] = [{"type": "Action.OpenUrl", "title": p["label"], "url": p["link"]}]
    kind = "application/vnd.microsoft.card.adaptive"
    return {"type": "message", "attachments": [{"contentType": kind, "contentUrl": None, "content": card}]}


# ------------------------------------------------------------------------------------------------ Add row ----
TABLE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,99}$")
MAX_COLUMNS = 50
MAX_CELL = 10_000


def cell(value: Any) -> str:
    """A value as a table keeps it: text (a list or an object as JSON), at most MAX_CELL characters."""
    return _cut(_as_text(value), MAX_CELL)


class RowAction(ActionProvider):
    """Add a row: to a table of the project (the server keeps it; Tables page, CSV download), or to a webhook (e.g.
    a Zapier, Make or Power Automate address that adds it to a spreadsheet), as one flat JSON object."""

    kind, label = "row", "Add row"
    connection_kinds = ("webhook",)

    def prepare(self, config: dict[str, Any], state: Any, ctx: ActionContext) -> Prepared:
        table = str(config.get("table") or "").strip()
        connection = str(config.get("connection") or "").strip() or None
        if bool(table) == bool(connection):
            raise ActionError(f"'{ctx.name}': choose a table of this project, or a connection to send the row to")
        if table and not TABLE_NAME.match(table):
            raise ActionError(f"'{ctx.name}': '{table[:100]}' is not a table name (letters, digits, spaces, _ . -)")
        values = _pairs(config, "values", state)
        if not values:
            raise ActionError(f"'{ctx.name}': no columns to fill in")
        if len(values) > MAX_COLUMNS:
            raise ActionError(f"'{ctx.name}': more than {MAX_COLUMNS} columns")
        for column in values:
            if len(column) > 100 or "\n" in column or "\r" in column:
                raise ActionError(f"'{ctx.name}': '{column[:100]}' is not a column name")
        where = f"the table '{table}'" if table else f"'{connection}'"
        return Prepared(
            params={"table": table or None, "values": values},
            shown=shown({"table": table or None, "row": values}),
            summary=f"add a row to {where}",
            connection=connection,
            texts=("values",),
        )

    def preview(self, prepared: Prepared, connection: Connection | None) -> dict[str, Any]:
        return {"table": prepared.params["table"], "row_id": None, "row": prepared.shown["row"]}

    async def send(self, prepared: Prepared, connection: Connection | None, ctx: ActionContext) -> dict[str, Any]:
        p = prepared.params
        if connection is not None:
            url, host, headers = webhook_of(connection)
            answer = await post_json(
                ctx, url, p["values"], allowed=[host], headers=headers,
                private_ok=bool(connection.config.get("allow_private_network")),
            )  # fmt: skip
            return {"status_code": answer.status_code}
        return await ctx.gateway.add_row(p["table"], {k: cell(v) for k, v in p["values"].items()}, ctx)


MAX_READ = 500  # rows one Read rows step gives


class ReadRowsAction(ActionProvider):
    """Read rows: the newest rows of a table of the project, for the steps after it."""

    kind, label = "rows", "Read rows"
    reads = True

    def prepare(self, config: dict[str, Any], state: Any, ctx: ActionContext) -> Prepared:
        table = str(config.get("table") or "").strip()
        if not TABLE_NAME.match(table):
            raise ActionError(f"'{ctx.name}': choose a table of this project to read")
        limit = min(max(int(config.get("limit") or 50), 1), MAX_READ)
        return Prepared(params={"table": table, "limit": limit}, shown={"table": table},
                        summary=f"read the table '{table}'")  # fmt: skip

    async def send(self, prepared: Prepared, connection: Connection | None, ctx: ActionContext) -> dict[str, Any]:
        return await ctx.gateway.read_rows(prepared.params["table"], prepared.params["limit"], ctx)


register(HttpAction())
register(EmailAction())
register(MessageAction())
register(RowAction())
register(ReadRowsAction())
