"""The organisation's guards (AIQ-02b): safety checks it puts on runs, which no workflow can leave out.

A guard (`org_guard`) checks text at one stage of a run with one provider (guards/: the built-in personal data,
prompt injection and harmful-content checks, or Presidio, Amazon Bedrock Guardrails, Azure AI Content Safety or a
webhook through a guard connection), and blocks it, hides what was found (`redact`) or notes it (`flag`). It
applies to the runs of its environments ([]: everywhere; "draft" names drafts) and projects ([]: all), like the
organisation's policies (services/policy_gate.py), and is part of the same run-start check:

- **input**: a new run's input, before anything is saved (a run start check, `Runner.start_checks`). Block refuses
  the run (422 `policy-refused`, naming the guard, and a `run.refused` event); redact runs it with what was found
  hidden; the decision is in the run's first events (`ac.guard`).
- **output**: the run's answer, before the last event leaves the server (runtime/runner.py), and what a flow step
  that acts sends (an e-mail, a message, a web request, a row: services/actions.py `screen`). Block turns the
  answer into an error (`guard_blocked`) or refuses the step; redact hides what was found. While an output guard
  applies, the public streams (a deployment's API, share links, AG-UI) do not stream the answer as it is written
  (runtime/streaming.py): only the checked answer leaves.
- **tool_result**: what a tool or app connector gives an agent (LangGraph agents: middleware, `ToolResults`).
  Block gives the agent a refusal instead; redact hides what was found. Other frameworks: input and output only.
- **retrieval**: the passages a knowledge search finds (services/projects.py). Block leaves a passage out.

A guard whose provider cannot answer blocks, unless it is set to fail open. Every decision is counted
(`agentcanvas_guard_checks_total{stage,provider,outcome}`) and kept (`guard_event`, never the text), with the
decisions of the workflows' own safety blocks (their `ac.guard` events), for the Safety page.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from agentcanvas import guards
from agentcanvas.db.models import GuardConnection as ConnectionRow
from agentcanvas.db.models import GuardEvent, OrgGuard, Project
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.runtime.identity import GUARDS
from agentcanvas.services import outbound
from agentcanvas.services.policy_gate import PolicyRefused

log = get_logger(__name__)

EVENT = "ac.guard"
DRAFT = "draft"  # an environment name: draft runs (the editor's, a draft schedule's)
MAX_LEAVES = 50  # strings of one value checked one by one; past it the rest are checked together
SKIP_KEYS = {"id", "type", "role", "tool_call_id", "name", "kind", "mime_type", "media_type", "url", "ref"}
WITHHELD = "[withheld: this broke your organisation's safety rule '{name}']"


class GuardRefused(PolicyRefused):
    """A run's input broke an organisation guard set to block."""


@dataclass(frozen=True)
class Guard:
    id: str
    name: str
    stage: str
    provider: str
    action: str
    connection_id: str | None = None
    settings: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)
    environments: tuple[str, ...] = ()
    projects: tuple[str, ...] = ()
    fail_open: bool = False

    def applies(self, environment: str, project_id: str | None) -> bool:
        if self.environments and (environment or DRAFT) not in self.environments:
            return False
        return not self.projects or project_id in self.projects


@dataclass
class Snapshot:
    """An organisation's guards and guard connections, as one server reads them every few seconds."""

    guards: list[Guard]
    connections: dict[str, guards.GuardConnection]  # by id
    by_name: dict[str, guards.GuardConnection]


@dataclass
class Checked:
    """What the guards of one stage made of a text: `text` goes on (redacted where a guard redacted); `blocked`:
    the guard that stopped it."""

    text: str
    blocked: Guard | None = None
    why: str = ""


def _of(row: OrgGuard) -> Guard:
    return Guard(
        id=row.id,
        name=row.name,
        stage=row.stage,
        provider=row.provider,
        action=row.action,
        connection_id=row.connection_id,
        settings=dict(row.settings or {}),
        environments=tuple(str(e) for e in row.environments or ()),
        projects=tuple(str(p) for p in row.projects or ()),
        fail_open=bool(row.fail_open),
    )


def count(stage: str, provider: str, outcome: str) -> None:
    from agentcanvas import observability

    observability.GUARD_CHECKS.labels(stage=stage, provider=provider, outcome=outcome).inc()


class RunGuards:
    """The organisation guards that apply to one run, and what they decided (kept at the end of the run)."""

    def __init__(
        self,
        service: OrgGuards,
        snapshot: Snapshot,
        applicable: list[Guard],
        *,
        org_id: str,
        project_id: str | None,
        workflow_id: str,
        deployment_id: str | None,
        run_id: str,
    ):
        self.service, self.snapshot, self.guards = service, snapshot, applicable
        self.org_id, self.project_id, self.workflow_id = org_id, project_id, workflow_id
        self.deployment_id, self.run_id = deployment_id, run_id
        self.decisions: list[dict[str, Any]] = []  # guard_event rows not yet saved

    def has(self, stage: str) -> bool:
        return any(g.stage == stage for g in self.guards)

    @property
    def output_guarded(self) -> bool:
        """An output guard applies: the answer must not stream before it is checked."""
        return self.has("output")

    def _provider(self, g: Guard) -> guards.GuardProvider | Exception:
        try:
            conn = self.snapshot.connections.get(g.connection_id or "") if g.connection_id else None
            return guards.provider(
                g.provider, g.settings, conn, public_only=self.service.public_only, transport=self.service.transport
            )
        except guards.GuardUnavailable as exc:
            return exc
        except Exception as exc:  # noqa: BLE001 - a damaged setting fails like an unavailable provider
            return guards.GuardUnavailable(f"the guard '{g.name}' cannot be used: {type(exc).__name__}")

    async def check(self, stage: str, text: str) -> Checked:
        """Run the stage's guards over `text`, in turn (each sees what the one before let through)."""
        out = Checked(text)
        if not text or not text.strip():
            return out
        for g in self.guards:
            if g.stage != stage:
                continue
            conn = self.snapshot.connections.get(g.connection_id or "")
            timeout = float((conn.config if conn else {}).get("timeout_s") or guards.DEFAULT_TIMEOUT_S)
            d = await guards.decide(
                self._provider(g), out.text, stage, action=g.action, fail_open=g.fail_open, timeout_s=timeout
            )
            self._note(g, stage, d)
            out.text = d.text
            if d.blocked:
                found = ", ".join(d.categories)
                out.blocked, out.why = g, (d.error or (f"found {found}" if found else "; ".join(d.reasons)))
                return out
        return out

    def _note(self, g: Guard, stage: str, d: guards.Decision) -> None:
        count(stage, g.provider, d.outcome)
        value = {
            "source": "org",
            "guard": g.name,
            "guard_id": g.id,
            "stage": stage,
            "provider": g.provider,
            "outcome": d.outcome,
            "categories": d.categories,
            "latency_ms": d.latency_ms,
        }
        self.decisions.append(value)
        if d.outcome != "pass":
            log.info("guard.decided", run_id=self.run_id, guard=g.name, stage=stage, outcome=d.outcome)

    async def check_value(self, stage: str, value: Any) -> tuple[Any, Checked]:
        """Check the text in a run's input or output (strings, messages, nested data); the value with what was
        found hidden, and how it went. A conversation's history is not checked again: only the newest turn."""
        leaves: list[tuple[Any, Any, str]] = []  # (container, key, text)
        copy = _collect(value, leaves, ("human",) if stage == "input" else ("ai",) if stage == "output" else None)
        if not leaves:
            return value, Checked("")
        if len(leaves) > MAX_LEAVES:  # checked together: what a guard redacts there cannot be put back, so it blocks
            head, rest = leaves[: MAX_LEAVES - 1], leaves[MAX_LEAVES - 1 :]
            joined = "\n\n".join(t for _, _, t in rest)
            together = await self.check(stage, joined)
            if together.blocked or together.text != joined:
                g = together.blocked or next(x for x in self.guards if x.stage == stage)
                return value, Checked(joined, g, together.why or "too much text to hide what was found in")
            leaves = head
        for container, key, text in leaves:
            got = await self.check(stage, text)
            if got.blocked:
                return value, got
            if got.text != text:
                _put(container, key, got.text)
        return copy, Checked("")

    def events(self, start: int = 0) -> list[dict[str, Any]]:
        """`ac.guard` events for the decisions from `start` on that did something (pass is only counted)."""
        return [{"type": "CUSTOM", "name": EVENT, "value": d} for d in self.decisions[start:] if d["outcome"] != "pass"]

    async def check_finished(self, event: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """A RUN_FINISHED event as it may leave: its output checked by the output guards (redacted), or a
        RUN_ERROR `guard_blocked` when one blocks; and the `ac.guard` events to publish before it."""
        if not self.has("output") or not isinstance(event.get("output"), dict):
            return event, []
        start = len(self.decisions)
        output, got = await self.check_value("output", event["output"])
        notes = self.events(start)
        if got.blocked is not None:
            message = (
                f"The answer was withheld: it broke your organisation's safety rule '{got.blocked.name}' ({got.why})"
            )
            error = {"type": "RUN_ERROR", "code": "guard_blocked", "message": message, "guard": got.blocked.name}
            for k in ("runId", "threadId", "usage", "duration_ms"):
                if k in event:
                    error[k] = event[k]
            return error, notes
        return ({**event, "output": output} if output is not event["output"] else event), notes


def _is_message(v: Any) -> bool:
    if isinstance(v, dict):
        return isinstance(v.get("content"), str | list) and (v.get("type") or v.get("role")) is not None
    return hasattr(v, "content") and hasattr(v, "type") and hasattr(v, "model_copy")


def _role(v: Any) -> str:
    r = (v.get("type") or v.get("role")) if isinstance(v, dict) else getattr(v, "type", "")
    return {"user": "human", "assistant": "ai"}.get(str(r), str(r))


class _Msg:
    """A message object in a copied list: its content is replaced by a copy of the message."""

    def __init__(self, items: list[Any], i: int):
        self.items, self.i = items, i


def _collect(value: Any, leaves: list[tuple[Any, Any, str]], roles: tuple[str, ...] | None = None) -> Any:
    """A copy of `value` whose strings can be replaced, with each string to check noted in `leaves`. In a
    conversation only the newest turn is checked: from the last person's message on, the messages of `roles`
    (input: the person's; output: the AI's; None: both)."""
    if isinstance(value, str):
        holder = [value]
        leaves.append((holder, 0, value))
        return _Holder(holder)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if k in SKIP_KEYS and isinstance(v, str):
                out[k] = v
            elif isinstance(v, str):
                out[k] = v
                leaves.append((out, k, v))
            else:
                out[k] = _unwrap(_collect(v, leaves, roles))
        return out
    if isinstance(value, list):
        items = list(value)
        if any(_is_message(m) for m in items):  # a conversation: only the newest turn after the last person's
            last_human = max((i for i, m in enumerate(items) if _role(m) == "human"), default=-1)
            newest = range(last_human, len(items)) if last_human >= 0 else range(len(items))
            for i in newest:
                m = items[i]
                if not _is_message(m) or _role(m) not in (roles or ("human", "ai")):
                    continue
                if isinstance(m, dict):
                    items[i] = dict(m)
                    if isinstance(m["content"], str):
                        leaves.append((items[i], "content", m["content"]))
                    else:
                        items[i]["content"] = _unwrap(_collect(m["content"], leaves, roles))
                elif isinstance(m.content, str):
                    leaves.append((_Msg(items, i), "content", m.content))
            return items
        return [_unwrap(_collect(v, leaves, roles)) for v in items]
    return value


class _Holder:
    def __init__(self, box: list[str]):
        self.box = box


def _unwrap(v: Any) -> Any:
    return v.box[0] if isinstance(v, _Holder) else v


def _put(container: Any, key: Any, text: str) -> None:
    if isinstance(container, _Msg):
        m = container.items[container.i]
        container.items[container.i] = m.model_copy(update={"content": text})
    else:
        container[key] = text


async def screen_text(rg: RunGuards | None, stage: str, value: Any) -> tuple[Any, Checked]:
    """`value` through the run's guards of `stage` (no guards: unchanged)."""
    if rg is None or not rg.has(stage):
        return value, Checked("")
    out, got = await rg.check_value(stage, value)
    return _unwrap(out), got


# ----------------------------------------------------------------------------------------------- service ---
class OrgGuards:
    """The server's organisation guards: read every `ttl` seconds per organisation (a change on this server is seen
    at once: `forget`), a run start check, the finish hook that keeps decisions, and per-project gateways for
    External safety check blocks."""

    def __init__(
        self,
        db: Any,
        keyring: Any,
        *,
        environment: Callable[[str | None], Awaitable[str]],
        public_only: bool = False,
        ttl: float = 5.0,
    ):
        self.db, self.keyring, self.ttl, self.public_only = db, keyring, ttl, public_only
        self.environment = environment  # a deployment id -> its environment ("" for drafts), as the policy gate
        self.transport: Any = None  # tests answer outside providers from a mock transport
        self._snapshots: dict[str, tuple[float, Snapshot]] = {}
        self._pending: set[asyncio.Future[None]] = set()

    def forget(self, org_id: str | None = None) -> None:
        if org_id is None:
            self._snapshots.clear()
        else:
            self._snapshots.pop(org_id, None)

    async def snapshot(self, org_id: str) -> Snapshot:
        now = time.monotonic()
        hit = self._snapshots.get(org_id)
        if hit is not None and hit[0] >= now:
            return hit[1]
        from agentcanvas.services.guard_connections import decrypt

        async with self.db.sessionmaker() as s:
            rows = (
                await s.scalars(
                    select(OrgGuard).where(OrgGuard.org_id == org_id, OrgGuard.enabled).order_by(OrgGuard.name)
                )
            ).all()
            conns = (await s.scalars(select(ConnectionRow).where(ConnectionRow.org_id == org_id))).all()
            connections: dict[str, guards.GuardConnection] = {}
            for c in conns:
                try:
                    secret = await decrypt(s, self.keyring, org_id, c)
                except Exception:  # a key that cannot be read: the connection is unusable, its guards fail closed
                    log.exception("guards.connection_unreadable", connection_id=c.id)
                    continue
                connections[c.id] = guards.GuardConnection(c.name, c.provider, dict(c.config or {}), secret, id=c.id)
        snap = Snapshot([_of(r) for r in rows], connections, {c.name: c for c in connections.values()})
        self._snapshots[org_id] = (now + self.ttl, snap)
        if len(self._snapshots) > 1000:
            self._snapshots = {k: v for k, v in self._snapshots.items() if v[0] >= now}
        return snap

    async def __call__(self, start: Any) -> list[dict[str, Any]]:
        """The run start check: which guards apply to the run (kept on it), and its input through the input
        guards."""
        if not start.org_id:
            return []
        snap = await self.snapshot(start.org_id)
        if not snap.guards:
            return []
        environment = await self.environment(start.deployment_id)
        applicable = [g for g in snap.guards if g.applies(environment, start.project_id)]
        if not applicable:
            return []
        rg = RunGuards(
            self,
            snap,
            applicable,
            org_id=start.org_id,
            project_id=start.project_id,
            workflow_id=start.workflow.id,
            deployment_id=start.deployment_id,
            run_id=start.run_id,
        )
        start.changes["guards"] = rg
        if start.handed_over or start.resume or not start.input or not rg.has("input"):
            return []
        checked, got = await screen_text(rg, "input", start.input)
        if got.blocked is not None:
            data = {
                "workflow_id": start.workflow.id,
                "deployment_id": start.deployment_id,
                "origin": start.origin,
                "guards": [got.blocked.name],
            }
            # kept once the refused start has let go of the database (it may hold SQLite's write lock until then)
            self._later(self._refused(rg, start.org_id, start.project_id, data))
            raise GuardRefused(
                f"refused by your organisation's safety rule '{got.blocked.name}': {got.why}",
                policies=[got.blocked.name],
                errors=[{"code": "E140", "message": got.why, "node_id": None}],
            )
        if checked is not start.input:
            start.changes["input"] = checked
        return rg.events()

    def _later(self, work: Awaitable[None]) -> None:
        task = asyncio.ensure_future(work)
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def _refused(self, rg: RunGuards, org_id: str, project_id: str | None, data: dict[str, Any]) -> None:
        await self.keep(rg)
        await outbound.emit_detached(self.db, org_id, project_id, "run.refused", data)

    async def drain(self) -> None:
        """Wait for the decisions still being saved (tests; a shutdown)."""
        while self._pending:
            await asyncio.gather(*list(self._pending), return_exceptions=True)

    def for_project(self, project_id: str) -> ProjectGuards:
        return ProjectGuards(self, project_id)

    async def keep(self, rg: RunGuards, blocks: list[dict[str, Any]] = ()) -> None:  # type: ignore[assignment]
        """Save the run's decisions not saved yet (and its safety blocks' `blocks`). Never raises."""
        rows = [*rg.decisions, *blocks]
        rg.decisions = []
        await self._save(rg.org_id, rg.project_id, rg.workflow_id, rg.deployment_id, rg.run_id, rows)

    async def _save(
        self,
        org_id: str | None,
        project_id: str | None,
        workflow_id: str | None,
        deployment_id: str | None,
        run_id: str | None,
        rows: list[dict[str, Any]],
    ) -> None:
        if not rows or not org_id:
            return
        now = datetime.now(UTC)
        try:
            async with self.db.sessionmaker() as s:
                for d in rows:
                    s.add(
                        GuardEvent(
                            id=new_id("gev"),
                            org_id=org_id,
                            project_id=project_id,
                            workflow_id=workflow_id,
                            deployment_id=deployment_id,
                            run_id=run_id,
                            guard_id=d.get("guard_id"),
                            guard=str(d.get("guard") or d.get("node") or "")[:200],
                            source=str(d.get("source") or "org"),
                            stage=str(d.get("stage") or "block"),
                            provider=str(d.get("provider") or "")[:60],
                            outcome=d["outcome"] if d.get("outcome") in guards.OUTCOMES else "error",
                            categories=[str(c)[:60] for c in d.get("categories") or []][:20],
                            latency_ms=d.get("latency_ms") if isinstance(d.get("latency_ms"), int) else None,
                            created_at=now,
                        )
                    )
                await s.commit()
        except Exception:
            log.exception("guards.events_not_saved", run_id=run_id, rows=len(rows))

    async def on_run_finished(self, h: Any, status: str, error: str | None, interrupts: list[dict[str, Any]]) -> None:
        """Keep the run's organisation-guard decisions and its safety blocks' (their `ac.guard` events)."""
        blocks = [
            {**ev["value"], "stage": "block"}
            for ev in [*h.events, *getattr(h, "held", [])]
            if ev.get("type") == "CUSTOM"
            and ev.get("name") == EVENT
            and isinstance(ev.get("value"), dict)
            and ev["value"].get("source") == "block"
        ]
        for b in blocks:
            count("block", str(b.get("provider") or ""), str(b.get("outcome") or "error"))
        rg: RunGuards | None = getattr(h, "guards", None)
        if rg is not None:
            await self.keep(rg, blocks)
            return
        if not blocks:
            return
        project_id = getattr(h, "project_id", None)
        async with self.db.sessionmaker() as s:
            org_id = await s.scalar(select(Project.org_id).where(Project.id == project_id)) if project_id else None
        await self._save(org_id, project_id, h.workflow_id, h.deployment_id, h.run_id, blocks)


class ProjectGuards:
    """What a project's runs see of the organisation's guards: External safety check blocks find their guard
    connection here, by name."""

    def __init__(self, service: OrgGuards, project_id: str):
        self.service, self.project_id = service, project_id
        self._org: str | None = None

    @property
    def public_only(self) -> bool:
        return self.service.public_only

    @property
    def transport(self) -> Any:
        return self.service.transport

    @staticmethod
    async def tool_result(content: Any) -> tuple[Any, str | None]:
        return await tool_result(content)

    async def connection(self, name: str) -> guards.GuardConnection | None:
        if self._org is None:
            async with self.service.db.sessionmaker() as s:
                self._org = await s.scalar(select(Project.org_id).where(Project.id == self.project_id))
        if self._org is None:
            return None
        return (await self.service.snapshot(self._org)).by_name.get(name)


def current() -> RunGuards | None:
    """The organisation guards of the run this code runs in (set by the runner), or None."""
    rg = GUARDS.get()
    return rg if isinstance(rg, RunGuards) else None


def emit(rg: RunGuards, start: int) -> None:
    """Note the decisions from `start` on in the run's events (inside a graph run: `ac.guard`)."""
    try:
        from langgraph.config import get_stream_writer

        writer = get_stream_writer()
    except Exception:  # noqa: BLE001 - outside a graph run
        return
    for ev in rg.events(start):
        try:
            writer({"ac_guard": ev["value"]})
        except Exception:  # noqa: BLE001
            return


# ------------------------------------------------------------------------------------------- the stages ---
async def tool_result(content: Any) -> tuple[Any, str | None]:
    """A tool's answer through the run's tool-result guards: (content, the guard that blocked it or None)."""
    rg = current()
    if rg is None or not rg.has("tool_result") or not isinstance(content, str | list):
        return content, None
    start = len(rg.decisions)
    out, got = await screen_text(rg, "tool_result", content)
    emit(rg, start)
    return (content, got.blocked.name) if got.blocked else (out, None)


def guarded_search(search: Callable[..., Awaitable[list[dict[str, Any]]]]) -> Callable[..., Awaitable[Any]]:
    """A knowledge search whose passages pass the run's retrieval guards: a blocked passage is left out, a
    redacted one hidden where the guard found something."""

    async def run(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        found = await search(*args, **kwargs)
        rg = current()
        if rg is None or not rg.has("retrieval"):
            return found
        start = len(rg.decisions)
        kept: list[dict[str, Any]] = []
        for passage in found:
            text = passage.get("text") if isinstance(passage, dict) else None
            if not isinstance(text, str):
                kept.append(passage)
                continue
            got = await rg.check("retrieval", text)
            if got.blocked is None:
                kept.append({**passage, "text": got.text} if got.text != text else passage)
        emit(rg, start)
        return kept

    return run


async def screen_action(
    params: dict[str, Any], keys: tuple[str, ...] | None
) -> tuple[dict[str, Any], dict[str, str], Checked]:
    """What a flow step that acts is about to send, through the run's output guards: the parameters named by
    `keys` (None: all of them) with what was found hidden, each changed text (before -> after, to show the same in
    the preview), or the guard that blocked them."""
    rg = current()
    if rg is None or not rg.has("output"):
        return params, {}, Checked("")
    start = len(rg.decisions)
    picked = {k: v for k, v in params.items() if keys is None or k in keys}
    out, got = await screen_text(rg, "output", picked)
    emit(rg, start)
    if got.blocked:
        return params, {}, got
    changed: dict[str, str] = {}
    _diff(picked, out, changed)
    return {**params, **out}, changed, got


def _diff(before: Any, after: Any, changed: dict[str, str]) -> None:
    if isinstance(before, str) and isinstance(after, str):
        if before != after:
            changed[before] = after
    elif isinstance(before, dict) and isinstance(after, dict):
        for k in before:
            _diff(before[k], after.get(k), changed)
    elif isinstance(before, list) and isinstance(after, list):
        for b, a in zip(before, after, strict=False):
            _diff(b, a, changed)


def replaced(value: Any, changed: dict[str, str]) -> Any:
    """`value` with each changed text replaced (where it is whole or part of a string)."""
    if not changed:
        return value
    if isinstance(value, str):
        for before, after in sorted(changed.items(), key=lambda kv: -len(kv[0])):
            value = value.replace(before, after)
        return value
    if isinstance(value, dict):
        return {k: replaced(v, changed) for k, v in value.items()}
    if isinstance(value, list):
        return [replaced(v, changed) for v in value]
    return value
