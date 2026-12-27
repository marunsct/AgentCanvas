"""The organisation's guards (AIQ-02b): safety checks it puts on runs, which no workflow can leave out.

A guard (`org_guard`) checks text at one stage of a run with one provider (guards/: the built-in personal data,
prompt injection and harmful-content checks, or Presidio, Amazon Bedrock Guardrails, Azure AI Content Safety or a
webhook through a guard connection), and blocks it, hides what was found (`redact`) or notes it (`flag`). It
applies to the runs of its environments ([]: everywhere; "draft" names drafts) and projects ([]: all), like the
organisation's policies (services/policy_gate.py), and is part of the same run-start check:

- **input**: all that whoever starts the run sends with it, before anything is saved (a run start check,
  `Runner.start_checks`): its input (every message in it, whoever it says wrote it, and the text of attached files),
  its context fields, the answers that continue a paused run, and an application's own tools and context (AG-UI).
  Block refuses the run (422 `policy-refused`, naming the guard, and a `run.refused` event); redact runs it with what
  was found hidden; the decision is in the run's first events (`ac.guard`).
- **output**: the run's answer, before the last event leaves the server (runtime/runner.py), and what a flow step
  that acts sends (an e-mail, a message, a web request, a row: services/actions.py `screen`). Block turns the
  answer into an error (`guard_blocked`) or refuses the step; redact hides what was found. The answer is what the
  run wrote: its fields, and the assistant's messages after the last person's. The rest of a conversation in it is
  checked as well, but what breaks a rule there is withheld in its place instead of failing the run (the run's saved
  conversation still has what earlier answers said before they were checked). While an output guard
  applies, the public streams (a deployment's API, share links, AG-UI) do not stream the answer as it is written
  (runtime/streaming.py): only the checked answer leaves.
- **tool_result**: what a tool or app connector gives an agent, whatever framework the agent is in: LangGraph agents
  and their subagents through a middleware (`ToolResults`), agents designed for another framework where the server
  runs their tools for them (adapters/toolguard.py). Block gives the agent a refusal instead; redact hides what was
  found. Also what a flow's own steps bring in: a business app's, an MCP server's or a web address's answer, a remote
  agent's, an agent's in workspace code (`toolguard.from_step`, `services/actions.py` `received`), each once.
- **retrieval**: the passages a knowledge search finds (services/projects.py). Block leaves a passage out.

What is checked in each is every text there is (services/guard_text.py). A guard whose provider cannot answer blocks,
unless it is set to fail open; so does a value that cannot be checked whole (a damaged document, far too much text).
Every decision is counted (`agentcanvas_guard_checks_total{stage,provider,outcome}`) and kept (`guard_event`, never
the text), with the safety blocks' own (`ac.guard` events), for the Safety page.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

from sqlalchemy import select

from agentcanvas import guards
from agentcanvas.db.models import GuardConnection as ConnectionRow
from agentcanvas.db.models import GuardEvent, OrgGuard, Project
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.runtime.identity import GUARDS
from agentcanvas.services import guard_text, outbound
from agentcanvas.services.guard_text import Piece
from agentcanvas.services.policy_gate import PolicyRefused

log = get_logger(__name__)

EVENT = "ac.guard"
DRAFT = "draft"  # an environment name: draft runs (the editor's, a draft schedule's)
MAX_LEAVES = 50  # calls a guard makes for one value: past them the rest of its texts are checked together, in one
MAX_VALUE = 2_000_000  # characters of one value the guards check at all; more cannot be checked (fail closed)
MAX_SEEN = 20_000  # texts of earlier turns whose result a server remembers (`OrgGuards.seen`)
READ_TIMEOUT_S = 20.0  # reading the text of one attached document
BETWEEN = "\n\u241e\n"  # between texts checked together (a record separator's symbol): what is hidden is put back by it
WITHHELD = "[withheld: this broke your organisation's safety rule '{name}']"


class GuardRefused(PolicyRefused):
    """A run's input broke an organisation guard set to block."""

    outside = "outside.guard"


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
    error: bool = False  # a provider could not answer
    found: list[str] = field(default_factory=list)  # the categories found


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
        known: Iterable[str] = (),
    ):
        self.service, self.snapshot, self.guards = service, snapshot, applicable
        self.known = frozenset(known)  # the workflow's own field names: the only keys no caller chose
        self.said: frozenset[str] = frozenset()  # the texts of the run's input, as they went on
        self.unsent: list[dict[str, Any]] = []  # `ac.guard` events the runner publishes with the run's next event
        self.org_id, self.project_id, self.workflow_id = org_id, project_id, workflow_id
        self.deployment_id, self.run_id = deployment_id, run_id
        self.decisions: list[dict[str, Any]] = []  # guard_event rows not yet saved
        self.passed: set[bytes] = set()  # tool results as they went on (`ProjectGuards.passed`)
        self._set: dict[str, bytes] = {}  # a stage's guards as `_key` names them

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

    async def check(self, stage: str, text: str, *, quiet: bool = False) -> Checked:
        """Run the stage's guards over `text`, in turn (each sees what the one before let through). `quiet`: the
        decisions are not noted again (an earlier turn's, noted when it was new)."""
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
            if not quiet:
                self._note(g, stage, d)
            out.text, out.error = d.text, out.error or d.outcome == "error"
            out.found += [c for c in d.categories if c not in out.found]
            if d.blocked:
                found = ", ".join(d.categories)
                out.blocked, out.why = g, (d.error or (f"found {found}" if found else "; ".join(d.reasons)))
                return out
        return out

    def _unchecked(self, stage: str, why: str) -> Checked:
        """A value (or a part of it) the guards cannot check: like a provider that cannot answer, it stops at the
        first guard that does not fail open."""
        out = Checked("", error=True)
        for g in self.guards:
            if g.stage != stage:
                continue
            self._note(g, stage, guards.Decision("error", "", not g.fail_open, error=why))
            if not g.fail_open:
                out.blocked, out.why = g, why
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

    async def check_value(
        self,
        stage: str,
        value: Any,
        *,
        known: Iterable[str] = (),
        where: guard_text.Where = "data",
        earlier: bool = False,
    ) -> tuple[Any, Checked]:
        """Check every text in a run's input or answer, a tool's answer, ... (services/guard_text.py says which there
        are): the value with what was found hidden, and how it went. The first texts are checked one by one, what is
        past `MAX_LEAVES` and the short ones (keys, names) together, so many texts cost no more calls and none is left
        out. A conversation's earlier turns in an answer are withheld where they break a rule, not refused."""
        pieces: list[Piece] = []
        how: dict[str, Any] = {"stage": stage, "known": {*self.known, *known}, "said": self.said, "where": where,
                               "earlier": earlier}  # fmt: skip
        try:
            guard_text.walk(value, pieces.append, **how)
        except (guard_text.TooDeep, RecursionError):
            got = self._unchecked(stage, "it is nested too deeply to be checked")
            return value, got
        if not pieces:
            return value, Checked("")
        results: list[str | None] = [None] * len(pieces)
        for i, p in enumerate(pieces):
            if not p.fixed:
                results[i] = p.text
                continue
            try:
                p.text = await self.service.text_of(self, p) or ""
            except guards.GuardUnavailable as exc:
                got = self._unchecked(stage, str(exc))
                if got.blocked is None:
                    continue
                if not p.earlier:
                    return value, got
                results[i] = WITHHELD.format(name=got.blocked.name)
        if sum(len(p.text) for p in pieces) > MAX_VALUE:
            got = self._unchecked(stage, f"it is too long to be checked (more than {MAX_VALUE:,} characters)")
            return value, got
        now = [i for i, p in enumerate(pieces) if not p.earlier and p.text]
        stopped = await self._check_now(stage, pieces, now, results)
        if stopped is not None:
            return value, stopped
        await self._check_earlier(stage, pieces, [i for i, p in enumerate(pieces) if p.earlier and p.text], results)
        if all(r is None if p.fixed else r == p.text for p, r in zip(pieces, results, strict=True)):
            return value, Checked("")
        answers = iter(results)
        return guard_text.walk(value, lambda _p: next(answers), **how), Checked("")

    async def _check_now(
        self, stage: str, pieces: list[Piece], which: list[int], results: list[str | None]
    ) -> Checked | None:
        """Check the new texts; the one that stopped it, or None with what goes on in `results`."""
        alone: dict[str, list[int]] = {}  # the same text twice is checked once
        together: list[int] = []
        for i in which:
            text = pieces[i].text
            if pieces[i].label or (text not in alone and len(alone) >= MAX_LEAVES - 1):
                together.append(i)
            else:
                alone.setdefault(text, []).append(i)
        for text, places in alone.items():
            got = await self.check(stage, text)
            if got.blocked is None and got.text != text and any(pieces[i].fixed for i in places):
                g = self._hiding(stage)
                got = Checked(text, g, "what was found in an attached file cannot be hidden", got.error)
            if got.blocked is not None:
                self._remember(stage, text, None, got)
                return got
            self._remember(stage, text, got.text, got)
            for i in places:
                if not pieces[i].fixed:
                    results[i] = got.text
        if not together:
            return None
        got, parts = await self._joined(stage, [pieces[i].text for i in together])
        if got.blocked is None and parts is not None:
            for i, part in zip(together, parts, strict=True):
                if pieces[i].fixed and part != pieces[i].text:
                    got.blocked, got.why = self._hiding(stage), "what was found in an attached file cannot be hidden"
                    return got
                if not pieces[i].fixed:
                    results[i] = part
                self._remember(stage, pieces[i].text, part, got)
            return None
        if got.blocked is None:
            got.blocked, got.why = self._hiding(stage), "too much text to hide what was found in"
        return got

    async def _joined(
        self, stage: str, texts: Sequence[str], *, quiet: bool = False
    ) -> tuple[Checked, list[str] | None]:
        """Check `texts` in one call; each as it goes on, or None when it cannot be told where something was hidden."""
        joined = BETWEEN.join(texts)
        got = await self.check(stage, joined, quiet=quiet)
        if got.blocked is not None or got.text == joined:
            return got, list(texts) if got.blocked is None else None
        parts = got.text.split(BETWEEN)
        apart = len(parts) == len(texts) and not any(BETWEEN in t for t in texts)
        return got, parts if apart else None

    async def _check_earlier(
        self, stage: str, pieces: list[Piece], which: list[int], results: list[str | None]
    ) -> None:
        """A conversation's earlier texts: what a guard hides or blocks in them is hidden or withheld, and the rest
        goes on. Most were checked when they were new and are remembered; the others are checked together, and halved
        to find which one it is, in at most `MAX_LEAVES` calls (what is left then is withheld unread)."""
        fresh: dict[str, list[int]] = {}
        for i in which:
            fresh.setdefault(pieces[i].text, []).append(i)
        answers: dict[str, str | None] = {}  # a text -> as it goes on, or None: withheld
        for text in fresh:
            if (hit := self.service.seen.get(self._key(stage, text))) is not None:
                answers[text] = hit[0]
        batches = [[t for t in fresh if t not in answers]]
        new, calls = set(batches[0]), 0
        who = self._hiding(stage) if which else None
        found: set[str] = set()
        while batches:
            batch = batches.pop()
            if not batch:
                continue
            if calls >= MAX_LEAVES:
                answers.update(dict.fromkeys(batch))
                continue
            calls += 1
            got, parts = await self._joined(stage, batch, quiet=True)
            if parts is not None:
                for text, part in zip(batch, parts, strict=True):
                    answers[text] = part
                    self._remember(stage, text, part, got)
            elif len(batch) == 1:
                one = got.text if got.blocked is None else None  # a text that itself holds the separator
                answers[batch[0]] = one
                self._remember(stage, batch[0], one, got)
            else:
                half = len(batch) // 2
                batches += [batch[half:], batch[:half]]
            who = got.blocked or who
            found.update(got.found)
        changed = [answers.get(t) for t in new if answers.get(t) != t]
        if changed and who is not None:  # said once, not for every turn of the conversation that still has it
            outcome = "blocked" if None in changed else "redacted"
            verdict = guards.GuardVerdict(True, categories=sorted(found))
            self._note(who, stage, guards.Decision(outcome, "", False, verdict))
        for text, places in fresh.items():
            answer = answers.get(text)
            for i in places:
                if answer is None or (pieces[i].fixed and answer != text):
                    results[i] = WITHHELD.format(name=who.name if who is not None else "")
                elif not pieces[i].fixed:
                    results[i] = answer

    def _hiding(self, stage: str) -> Guard:
        """The guard to name when what it hid cannot be put back: the stage's first that redacts."""
        mine = [g for g in self.guards if g.stage == stage]
        return next((g for g in mine if g.action == "redact"), mine[0])

    def stamp(self, stage: str) -> str:
        """The stage's guards as they are set now, in short; "" without any."""
        return self._key(stage, "").hex() if self.has(stage) else ""

    def _key(self, stage: str, text: str) -> bytes:
        """What a result is remembered under: the text, the stage, and the guards as they are set now."""
        if stage not in self._set:
            mine = []
            for g in self.guards:
                if g.stage == stage:
                    conn = self.snapshot.connections.get(g.connection_id or "")
                    mine.append((g.id, g.provider, g.action, g.connection_id, repr(g.settings), repr(conn)))
            self._set[stage] = repr((self.org_id, stage, mine)).encode()
        return sha256(self._set[stage] + b"\0" + text.encode("utf-8", "surrogatepass")).digest()

    def _remember(self, stage: str, text: str, answer: str | None, got: Checked) -> None:
        """Remember an answer's text, so the conversation's next turns need not ask again (and say again) about it."""
        if stage == "output" and not got.error and len(answer or "") <= 20_000:
            self.service.remember(self._key(stage, text), answer)

    def take_unsent(self) -> list[dict[str, Any]]:
        out, self.unsent = self.unsent, []
        return out

    def events(self, start: int = 0) -> list[dict[str, Any]]:
        """`ac.guard` events for the decisions from `start` on that did something (pass is only counted)."""
        return [{"type": "CUSTOM", "name": EVENT, "value": d} for d in self.decisions[start:] if d["outcome"] != "pass"]

    async def check_finished(self, event: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """A RUN_FINISHED event as it may leave: its output checked by the output guards (redacted), or a
        RUN_ERROR `guard_blocked` when one blocks; and the `ac.guard` events to publish before it."""
        asks = event.get("interrupts")
        if not self.has("output") or (event.get("output") is None and not asks):
            return event, []
        start = len(self.decisions)
        output, got = event.get("output"), Checked("")
        if output is not None:  # a pause may have written nothing yet: what it asks is checked all the same
            output, got = await self.check_value("output", output)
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
        if isinstance(asks, list) and asks:  # a paused run: what it shows whoever is asked leaves the server too
            shown, got = await self.check_value(
                "output", [i.get("payload") if isinstance(i, dict) else None for i in asks], where="meta", earlier=True
            )
            if got.blocked is None:
                asks = [{**i, "payload": p} if isinstance(i, dict) else i for i, p in zip(asks, shown, strict=True)]
            else:  # it could not be checked at all
                asks = [{**i, "payload": {}} if isinstance(i, dict) else i for i in asks]
            event, notes = {**event, "interrupts": asks}, self.events(start)
        return ({**event, "output": output} if output is not event.get("output") else event), notes


async def screen_text(rg: RunGuards | None, stage: str, value: Any) -> tuple[Any, Checked]:
    """`value` through the run's guards of `stage` (no guards: unchanged)."""
    if rg is None or not rg.has(stage):
        return value, Checked("")
    return await rg.check_value(stage, value)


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
        # what the output guards made of texts lately (`RunGuards._key` -> the text as it went on, None: withheld)
        self.seen: OrderedDict[bytes, tuple[str | None]] = OrderedDict()
        self._reading = asyncio.Semaphore(2)  # documents read at once: reading one is heavy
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

    def remember(self, key: bytes, answer: str | None) -> None:
        self.seen[key] = (answer,)
        self.seen.move_to_end(key)
        while len(self.seen) > MAX_SEEN:
            self.seen.popitem(last=False)

    async def text_of(self, rg: RunGuards, piece: Piece) -> str | None:
        """The text of a document inside a value, or of a file attached to the run (one its caller may use; any other
        the run's start refuses). None: a picture. `GuardUnavailable`: it cannot be read, so it cannot be checked."""
        from agentcanvas import filecontent

        what = "a document in it"
        if piece.document is not None:
            data, media = piece.document
        else:
            from agentcanvas.errors import NotFound
            from agentcanvas.services.files import FileService, file_bytes

            ref = piece.file or {}
            what = "an attached file"
            try:
                async with self.db.sessionmaker() as s:
                    row = await FileService(s).get(str(rg.project_id), str(ref.get("id")), with_data=True)
                    if rg.deployment_id is not None and row.deployment_id != rg.deployment_id:
                        return None
                    if row.media_type in filecontent.IMAGES:
                        return None
                    data, media = await file_bytes(row), row.media_type
            except NotFound:
                return None
        try:
            async with self._reading, asyncio.timeout(READ_TIMEOUT_S):
                return await asyncio.to_thread(filecontent.text_of, data, media)
        except Exception as exc:  # noqa: BLE001 - whatever its reader raises for a damaged or hostile file
            raise guards.GuardUnavailable(f"{what} could not be read ({type(exc).__name__})") from None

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
            known=_field_names(start.workflow) | set(start.known),
        )
        start.changes["guards"] = rg
        if start.handed_over or not rg.has("input"):
            rg.said = _texts(start.input) if rg.has("output") else frozenset()
            return []
        # everything this request brings: nothing in it was checked before, whatever it says about itself
        sent = {k: v for k, v in {"input": start.input, **start.sent}.items() if v}
        if not sent:
            return []
        checked, got = await screen_text(rg, "input", sent)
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
        if checked is not sent:
            start.changes.update({k: checked[k] for k in sent})
        rg.said = _texts(checked.get("input")) if rg.has("output") else frozenset()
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


SENT = ("input", "resume", "context", "client_tools", "client_context")  # what a run's caller sends with it
# the fields of an answer to a paused run and of an application's tools, as the server itself names them
ANSWER = ("approved", "approve", "value", "decisions", "type", "args", "name", "edited_action", "message", "content",
          "error", "answer", "reason", "comment", "description", "parameters")  # fmt: skip


def _field_names(wf: Any) -> set[str]:
    """The names the workflow gives its fields: whoever calls it did not choose them."""
    return {*SENT, *ANSWER, *(c.name for c in wf.state.channels), *(f.name for f in wf.context.fields)}


def _texts(value: Any) -> frozenset[str]:
    """Every text of a run's input (`RunGuards.said`)."""
    pieces: list[Piece] = []
    try:
        guard_text.walk(value, pieces.append, stage="input")
    except (guard_text.TooDeep, RecursionError):
        return frozenset()
    return frozenset(p.text for p in pieces if not p.fixed)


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

    @staticmethod
    def passed(content: Any) -> None:
        """Note what the guards let through (or the note in its place): it goes on unchecked when it comes by again."""
        rg = current()
        if rg is not None and rg.has("tool_result"):
            rg.passed.add(_digest(content))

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
    """Note the decisions from `start` on in the run's events (`ac.guard`): inside a graph run at once, in another
    framework's run with its next event (the runner)."""
    from agentcanvas.adapters.langchain.events import write_custom  # ADR 0011: LangGraph stays in the adapter

    rg.unsent += [ev for ev in rg.events(start) if not write_custom({"ac_guard": ev["value"]})]


# ------------------------------------------------------------------------------------------- the stages ---
def _digest(content: Any) -> bytes:
    return sha256(json.dumps(content, sort_keys=True, default=str).encode("utf-8", "replace")).digest()


async def tool_result(content: Any) -> tuple[Any, str | None]:
    """A tool's answer through the run's tool-result guards: (content, the guard that blocked it or None)."""
    rg = current()
    if rg is None or not rg.has("tool_result") or content is None:
        return content, None
    if rg.passed and _digest(content) in rg.passed:
        return content, None
    start = len(rg.decisions)
    out, got = await screen_text(rg, "tool_result", content)
    emit(rg, start)
    return (content, got.blocked.name) if got.blocked else (out, None)


PASSAGE = ("text", "title", "source", "heading", "page", "score", "doc_id", "kb_id", "ordinal", "meta", "metadata")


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
        for passage in found:  # its text, and its title, address and metadata: whoever wrote the document chose them
            checked, got = await rg.check_value("retrieval", passage, known=PASSAGE, where="meta")
            if got.blocked is None:
                kept.append(checked)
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
    elif isinstance(before, dict) and isinstance(after, dict):  # the same fields in the same order, some renamed
        for (k, b), (k2, a) in zip(before.items(), after.items(), strict=False):
            _diff(k, k2, changed)
            _diff(b, a, changed)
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
        return {replaced(k, changed) if isinstance(k, str) else k: replaced(v, changed) for k, v in value.items()}
    if isinstance(value, list):
        return [replaced(v, changed) for v in value]
    return value
