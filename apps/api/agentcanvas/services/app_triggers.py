"""App-event triggers (COMP-5): a new e-mail, row, issue, contact or deal in a connected app starts a run.

An app trigger (`kind: app`) names a business connector's polled trigger (`registry/connectors/<id>.json`
`triggers[]`), its settings (`params`, checked against the trigger's input schema) and how each new item fills the
workflow's input (`input_mapping`, templates over `body`, the item as the app sends it; without one the item itself
is the input). It always reads the app with an organisation's **service connection** (`connection` names which, when
there are several: connectors/named.py): no person starts its runs.

`PollScheduler` polls each enabled app trigger about every `AGENTCANVAS_APP_TRIGGER_INTERVAL_S`, claiming the poll in
one conditional UPDATE of the trigger's `polled_at`, so one replica polls it at a time, as the schedules claim their
minute. What it keeps between polls is in `trigger.state`: the app's cursor (where its items were read up to), the ids
already taken at the cursor's own value (`seen`: two e-mails can arrive in the same second) and whether the first poll
was made (`primed`; a cursor can still be empty after it, for an app that had nothing yet).

- **The first poll starts nothing.** It finds where the app's items are now; only items that arrive later are events.
  It keeps the newest item it saw as the trigger's sample (encrypted, a day), for picking fields in the editor.
  Switching the trigger back on, or changing its settings, starts afresh in the same way.
- **Oldest first, at most `AGENTCANVAS_APP_TRIGGER_MAX_ITEMS` a poll**: the rest come in the polls after. A poll reads
  further pages of the app's list up to the trigger's cap (`paginate.max_pages`); items beyond it that no later poll
  can reach are said on the trigger.
- **Each item starts one run**, across replicas and retries: its id is claimed in the events' dedup table (for 30
  days) before its run starts, and given back if the start fails.
- **A run that could not start is not lost.** A passing failure (this server is restarting, the database did not
  answer) leaves the cursor before that item, so the next poll tries it again; a refusal (the deployment is
  unpublished, a policy refuses the workflow, a spending cap) too, shown on the trigger and sent to its "could not
  start" alerts, until `MAX_TRIES` polls refused the same item: then it is skipped, so one item cannot stop the rest.
  An item the mapping cannot read is skipped and said. While an admin holds new runs, items are skipped (not failed),
  as a schedule's minutes are.
- **A connection that needs a person switches the trigger off**: the service connection is missing or needs
  Reconnect (the app refused its token and renewing failed). The trigger says why, its "could not start" alerts go
  out and `trigger.disabled` is sent; it polls again once someone reconnects and switches it on. Any other failure
  (the app answered with an error, rate limits, the connector switched off) is shown on the trigger and counted in
  `failures`, and the next poll tries again.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import connectors, observability
from agentcanvas.connectors import named
from agentcanvas.db.models import Deployment, EventDedup, OrgConnector, Project, Trigger, WorkflowRow
from agentcanvas.errors import Conflict, DomainError, InvalidInput, NotFound, Unavailable
from agentcanvas.expr import ExpressionError
from agentcanvas.ids import new_id
from agentcanvas.security.kms import Keyring
from agentcanvas.services import oauth
from agentcanvas.services.run_hold import RunsHeld

log = structlog.get_logger()

MIN_INTERVAL_S = 30.0  # polls are claimed by time: shorter would only add load on the app
POLL_CONCURRENCY = 8  # app triggers polled at once per replica
DEDUP_WINDOW_S = 30 * 86400  # how long an item's id is remembered
NOW_GAP_S = 10.0  # "Poll now" waits this long after the last poll (another replica's, or a double click)
MAX_TRIES = 5  # polls that may refuse the same item's run before it is skipped


class AppConfig(BaseModel):
    connector: str = Field(min_length=1, max_length=100, description="the business connector, e.g. gmail")
    trigger: str = Field(min_length=1, max_length=100, description="its trigger, e.g. new_email")
    params: dict[str, Any] = Field(default_factory=dict, description="the trigger's settings (its input schema)")
    identity: Literal["service"] = Field(
        default="service", description="whose connection reads the app: always the organisation's service connection"
    )
    connection: str | None = Field(
        default=None, max_length=100,
        description="which of the organisation's service connections to the app, by name; omit for the default one",
    )  # fmt: skip
    input_mapping: dict[str, str] | None = Field(
        default=None, description="input field -> template over `body` (the item); omit to use the item as the input"
    )

    @field_validator("input_mapping")
    @classmethod
    def _mapping(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v is not None and (len(v) > 200 or any(len(t) > 4000 for t in v.values())):
            raise ValueError("a mapping has at most 200 fields of 4000 characters")
        return v


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    return f"{'.'.join(map(str, err['loc']))}: {err['msg']}"


async def org_of_workflow(s: AsyncSession, wf_id: str) -> tuple[str, str] | None:
    """(organisation, project) of a workflow."""
    found = (
        await s.execute(
            select(Project.org_id, Project.id)
            .join(WorkflowRow, WorkflowRow.project_id == Project.id)
            .where(WorkflowRow.id == wf_id)
        )
    ).first()
    return (found[0], found[1]) if found is not None else None


async def environment_of(s: AsyncSession, trig: Trigger) -> str | None:
    """The environment a trigger's runs are in: its deployment's (None: it runs the draft)."""
    if trig.deployment_id is None:
        return None
    return await s.scalar(select(Deployment.environment).where(Deployment.id == trig.deployment_id))


async def checked_config(
    s: AsyncSession, wf_id: str, given: dict[str, Any], environment: str | None = None
) -> dict[str, Any]:
    """An app trigger's config as kept: the connector is one this organisation can use (a built-in one, or its own),
    the trigger is one of the connector's, its settings match the trigger's input schema, and a service connection it
    names is one the workflow's project may use in `environment`."""
    try:
        cfg = AppConfig.model_validate(given)
    except ValidationError as exc:
        raise InvalidInput(_first_error(exc)) from None
    where = await org_of_workflow(s, wf_id)
    if where is None:
        raise NotFound(f"workflow '{wf_id}' not found")
    row = await s.get(OrgConnector, (where[0], cfg.connector))
    try:
        manifest = connectors.manifest_for(cfg.connector, row)
    except NotFound:
        raise InvalidInput(f"there is no connector '{cfg.connector[:100]}'") from None
    trig = manifest.trigger(cfg.trigger)
    if trig is None:
        names = ", ".join(t.name for t in manifest.triggers) or "none"
        raise InvalidInput(f"{manifest.title} has no trigger '{cfg.trigger[:100]}' (it has: {names})")
    connectors.check_args(trig, cfg.params)
    kept = cfg.model_dump()
    if not cfg.connection:
        del kept["connection"]
        return kept
    got = named.choose(await named.load(s, where[0], [cfg.connector]), manifest.title, cfg.connection,
                       project_id=where[1], environment=environment)  # fmt: skip
    if isinstance(got, named.Problem):
        raise InvalidInput(got.text)
    return kept


async def switched_off(s: AsyncSession, wf_id: str, connector: str) -> list[str]:
    """Why an instant trigger (services/push_triggers.py) refuses its app's calls, if its app is not switched on."""
    where = await org_of_workflow(s, wf_id)
    row = await s.get(OrgConnector, (where[0], connector)) if where is not None else None
    if row is not None and row.enabled:
        return []
    return [f"{named.title_of(connector)} is not switched on: an admin switches it on in Settings > Connectors"]


async def warnings(s: AsyncSession, trig: Trigger) -> list[str]:
    """What stops an app trigger from working now: its connector switched off, or no working service connection."""
    cid = str(trig.config.get("connector") or "")
    where = await org_of_workflow(s, trig.workflow_id)
    if where is None or not cid:
        return []
    row = await s.get(OrgConnector, (where[0], cid))
    title = cid
    try:
        title = connectors.manifest_for(cid, row).title
    except DomainError:
        return [f"There is no connector '{cid}' any more: delete this trigger"]
    if row is None or not row.enabled:
        return [f"{title} is not switched on: an admin switches it on in Settings > Connectors"]
    got = named.choose(await named.load(s, where[0], [cid]), title, trig.config.get("connection"),
                       project_id=where[1], environment=await environment_of(s, trig))  # fmt: skip
    if isinstance(got, named.Problem):
        return [got.text[:1].upper() + got.text[1:]]
    if got.status != "active":
        return [f"{title}'s service connection needs Reconnect: an admin connects it again in Settings > Connectors"]
    return []


@dataclass
class PollOutcome:
    """What one poll did: the runs it started, how many new items it found, whether it was the first poll (which
    starts nothing), what it skipped and why it stopped, if it did."""

    started: list[str] = field(default_factory=list)
    found: int = 0
    primed: bool = False
    skipped: list[str] = field(default_factory=list)
    error: str | None = None
    disabled: bool = False
    sample: bool = False


class PollScheduler:
    """Polls each enabled app trigger about every `interval_s` (see the module's docstring)."""

    def __init__(self, db: Any, runner: Any, keyring: Keyring, interval_s: float = 60.0, max_items: int = 25):
        self.db, self.runner, self.keyring = db, runner, keyring
        self.interval_s = max(MIN_INTERVAL_S, float(interval_s or 0))
        self.max_items = max(1, int(max_items))
        self._task: asyncio.Task | None = None
        # called with (trigger id, why) when a run could not start for good, or the trigger was switched off
        # (run_notify: "could not start" alerts)
        self.start_failed_hooks: list[Callable[[str, str], Awaitable[None]]] = []

    def start(self) -> None:
        observability.job_started("app_triggers")
        self._task = asyncio.create_task(self._loop(), name="app-trigger-poller")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("app_triggers"):
                    await self.tick(datetime.now(UTC))
            except Exception:
                log.exception("app_trigger.tick_failed")
            await asyncio.sleep(min(15.0, self.interval_s / 4))

    async def tick(self, now: datetime) -> list[str]:
        """Poll every enabled app trigger that is due (one replica each); returns the runs started."""
        cutoff = now - timedelta(seconds=self.interval_s)
        async with self.db.sessionmaker() as s:
            rows = (
                await s.scalars(
                    select(Trigger).where(
                        Trigger.kind == "app",
                        Trigger.enabled,
                        or_(Trigger.polled_at.is_(None), Trigger.polled_at <= cutoff),
                    )
                )
            ).all()
        gate = asyncio.Semaphore(POLL_CONCURRENCY)
        done = await asyncio.gather(*(self._poll(t.id, now, cutoff, gate) for t in rows), return_exceptions=True)
        out: list[str] = []
        for trig, got in zip(rows, done, strict=True):
            if isinstance(got, BaseException):
                log.warning("app_trigger.poll_failed", trigger=trig.id, error=str(got)[:200] or type(got).__name__)
            elif got is not None:
                out += got.started
        return out

    async def poll_now(self, trigger_id: str, now: datetime | None = None) -> PollOutcome:
        """ "Poll now": an enabled trigger is polled at once (as a scheduled poll, starting runs for what is new, and
        keeping the newest item as its sample); a switched-off one only fetches what is there now as its sample,
        and starts nothing. 409 within `NOW_GAP_S` of its last poll."""
        now = now or datetime.now(UTC)
        async with self.db.sessionmaker() as s:
            trig = await s.get(Trigger, trigger_id)
        if trig is None or trig.kind != "app":
            raise NotFound(f"app trigger '{trigger_id}' not found")
        if not trig.enabled:
            return await self._sample_only(trig, now)
        got = await self._poll(trigger_id, now, now - timedelta(seconds=NOW_GAP_S), None, keep_sample=True)
        if got is None:
            raise Conflict("it was polled a moment ago: try again in a few seconds")
        return got

    # --------------------------------------------------------------------------------------------- one poll ----
    async def _claim(self, trigger_id: str, now: datetime, cutoff: datetime) -> Trigger | None:
        """The trigger as it is now, if this replica claimed its poll (at most one does until `cutoff` passes)."""
        async with self.db.sessionmaker() as s:
            claimed = await s.execute(
                update(Trigger)
                .where(
                    Trigger.id == trigger_id, Trigger.kind == "app", Trigger.enabled,
                    or_(Trigger.polled_at.is_(None), Trigger.polled_at <= cutoff),
                )
                .values(polled_at=now)
            )  # fmt: skip
            await s.commit()
            if claimed.rowcount != 1:  # type: ignore[attr-defined]
                return None
            return await s.get(Trigger, trigger_id)

    async def _poll(
        self, trigger_id: str, now: datetime, cutoff: datetime, gate: asyncio.Semaphore | None,
        keep_sample: bool = False,
    ) -> PollOutcome | None:  # fmt: skip
        if gate is not None:
            async with gate:
                return await self._poll(trigger_id, now, cutoff, None, keep_sample)
        trig = await self._claim(trigger_id, now, cutoff)
        if trig is None:
            return None  # another replica polls it this round (or it was switched off meanwhile)
        async with self.db.sessionmaker() as s:
            where = await org_of_workflow(s, trig.workflow_id)
            environment = await environment_of(s, trig)
        if where is None:
            return PollOutcome(error="its workflow no longer exists")
        org_id, project_id = where
        cfg = trig.config or {}
        state = dict(trig.state or {})
        cursor, primed = state.get("cursor"), bool(state.get("primed"))
        # a state kept before ids were (no `seen`): None, so what is at the cursor counts as taken, once
        seen = list(state["seen"]) if "seen" in state else ([] if cursor is None else None)
        try:
            with connectors.acting_as(org_id, None, project_id=project_id, environment=environment):
                polled = await connectors.poll(
                    str(cfg["connector"]), str(cfg["trigger"]), cursor, inputs=dict(cfg.get("params") or {}),
                    identity="service", max_items=self.max_items, seen=seen, primed=primed,
                    connection=cfg.get("connection"),
                )  # fmt: skip
        except oauth.ConnectionRequired as exc:
            return await self._switch_off(trig, org_id, project_id, str(exc))
        except Exception as exc:  # noqa: BLE001 - the app's errors, rate limits, the connector off, the network
            text = _why(exc)
            log.info("app_trigger.poll_error", trigger=trig.id, error=text[:200])
            await self._outcome(trig.id, {"last_error": text, "failures": Trigger.failures + 1})
            return PollOutcome(error=text)
        out = PollOutcome()
        if (keep_sample or not primed) and polled.items:
            out.sample = await self._keep_sample(trig, org_id, polled.items[-1]["data"], now)
        if not primed:  # the first poll: where the app's items are now; nothing that was there is an event
            await self._keep_state(trig.id, _place(polled.cursor, polled.seen))
            await self._outcome(trig.id, {"last_error": None, "failures": 0})
            out.primed = True
            return out
        items, keep_to = polled.items, (polled.cursor, polled.seen)
        out.found = len(items)
        retry = dict(state.get("retry") or {})
        for i, item in enumerate(items):
            before = polled.place(i)
            try:
                run_id = await self._start(trig, project_id, item)
            except RunsHeld as exc:  # an admin holds new runs: this item is skipped, as a schedule's minute is
                from agentcanvas.services.triggers import mark_skipped, note_skipped, skipped

                await mark_skipped(self.db, trig.id, skipped(exc))
                await note_skipped(self.db, trig, {"item_id": item["id"]})
                out.skipped.append(skipped(exc))
                continue
            except _Unreadable as exc:  # this item only: the others are read
                out.skipped.append(str(exc))
                await self._outcome(trig.id, {"last_error": str(exc)[:500]})
                continue
            except Exception as exc:  # noqa: BLE001
                text = _why(exc)
                if _passing(exc):  # a restart, the database: this item is read again next poll
                    log.warning("app_trigger.start_deferred", trigger=trig.id, error=text[:200])
                    keep_to, out.error = before, text
                    await self._outcome(trig.id, {"last_error": text, "failures": Trigger.failures + 1})
                    break
                tries = int(retry.get("n", 0)) + 1 if retry.get("id") == item["id"] else 1
                await self._outcome(trig.id, {"last_error": text, "failures": Trigger.failures + 1})
                for hook in self.start_failed_hooks:
                    await hook(trig.id, text)
                if tries < MAX_TRIES:  # kept: the next poll tries it again (the refusal may be fixed by then)
                    retry = {"id": item["id"], "n": tries}
                    keep_to, out.error = before, text
                    break
                out.skipped.append(f"not run after {tries} tries: {text}"[:500])  # it must not hold back the rest
                retry = {}
                continue
            retry = {}
            if run_id is not None:
                out.started.append(run_id)
                await self._outcome(trig.id, {"last_run_id": run_id, "last_error": None, "failures": 0})
        new_state = _place(*keep_to) | ({"retry": retry} if retry else {})
        if new_state != state:
            await self._keep_state(trig.id, new_state)
        if not items and trig.last_error and not out.error:  # read again without trouble
            await self._outcome(trig.id, {"last_error": None, "failures": 0})
        if polled.note and not out.error:  # items no later poll can reach: said on the trigger until the next poll
            log.warning("app_trigger.pages_capped", trigger=trig.id)
            out.skipped.append(polled.note)
            await self._outcome(trig.id, {"last_error": polled.note[:500]})
        log.info("app_trigger.polled", trigger=trig.id, found=out.found, started=len(out.started))
        return out

    async def _start(self, trig: Trigger, project_id: str, item: dict[str, Any]) -> str | None:
        """Start the run of one new item, once: None when another poll started it already, or the trigger was
        switched off meanwhile."""
        from agentcanvas.services.triggers import TriggerService, map_input

        async with self.db.sessionmaker() as s:
            fresh = await s.get(Trigger, trig.id)  # its mapping, and whether it is still on: as they are now
            if fresh is None or not fresh.enabled:
                return None
            body = item.get("data")
            try:
                payload = map_input(fresh.config.get("input_mapping"), body, keep_types=True)
            except (ValueError, ExpressionError, InvalidInput) as exc:
                raise _Unreadable(
                    f"an item ({str(item['id'])[:100]}) could not fill the workflow input: {exc}"
                ) from None
            claim = await _claim_item(s, project_id, trig.id, str(item["id"]))
        if claim is None:
            return None  # started already (another replica, or a poll whose cursor was not kept)
        try:  # no connection held while the run starts, or while the claim is given back in another task
            async with self.db.sessionmaker() as s:
                wf, kw = await TriggerService(s, self.keyring).target(fresh)
            h = await self.runner.start(wf, input=payload, origin="trigger", trigger_id=trig.id, **kw)
        except BaseException:
            await asyncio.shield(_release(self.db, claim))
            raise
        log.info("app_trigger.fired", trigger=trig.id, run=h.run_id)
        return h.run_id

    async def _sample_only(self, trig: Trigger, now: datetime) -> PollOutcome:
        """A switched-off trigger's "Poll now": what the app has now, its newest item kept as the sample."""
        async with self.db.sessionmaker() as s:
            where = await org_of_workflow(s, trig.workflow_id)
            environment = await environment_of(s, trig)
        if where is None:
            raise NotFound("the trigger's workflow no longer exists")
        cfg = trig.config or {}
        try:
            with connectors.acting_as(where[0], None, project_id=where[1], environment=environment):
                polled = await connectors.poll(
                    str(cfg["connector"]), str(cfg["trigger"]), None, inputs=dict(cfg.get("params") or {}),
                    identity="service", max_items=self.max_items, connection=cfg.get("connection"),
                )  # fmt: skip
        except Exception as exc:  # noqa: BLE001 - said, not raised: the trigger is off, nothing else changes
            return PollOutcome(error=_why(exc))
        out = PollOutcome(found=len(polled.items))
        if polled.items:
            out.sample = await self._keep_sample(trig, where[0], polled.items[-1]["data"], now)
        return out

    async def _switch_off(self, trig: Trigger, org_id: str, project_id: str, why: str) -> PollOutcome:
        text = f"switched off: {why} Then switch this trigger on again."[:500]
        log.warning("app_trigger.switched_off", trigger=trig.id)
        async with self.db.sessionmaker() as s:
            await s.execute(
                update(Trigger)
                .where(Trigger.id == trig.id)
                .values(enabled=False, last_error=text, failures=Trigger.failures + 1)
            )
            await s.commit()
        for hook in self.start_failed_hooks:
            await hook(trig.id, text)
        from agentcanvas.services import outbound  # here: outbound -> outbox -> triggers -> this module

        data = {"trigger_id": trig.id, "workflow_id": trig.workflow_id, "kind": "app",
                "connector": str(trig.config.get("connector") or "")}  # fmt: skip
        await outbound.emit_detached(self.db, org_id, project_id, "trigger.disabled", data)
        return PollOutcome(error=text, disabled=True)

    async def _keep_sample(self, trig: Trigger, org_id: str, data: Any, now: datetime) -> bool:
        from agentcanvas.services.triggers import sample_of

        try:
            async with self.db.sessionmaker() as s:
                f = await self.keyring.fernet(s, org_id)
                sample = sample_of(data, b"", "application/json", {}, now)
                kept = f.encrypt(_dumps(sample).encode()).decode()
                await s.execute(update(Trigger).where(Trigger.id == trig.id).values(sample_enc=kept, sample_at=now))
                await s.commit()
            return True
        except Exception:  # a sample is a convenience: the poll goes on
            log.warning("app_trigger.sample_not_kept", trigger=trig.id, exc_info=True)
            return False

    async def _keep_state(self, trigger_id: str, state: dict[str, Any]) -> None:
        try:
            async with self.db.sessionmaker() as s:
                await s.execute(update(Trigger).where(Trigger.id == trigger_id).values(state=state))
                await s.commit()
        except Exception:  # read again next poll: the items started are remembered, so none runs twice
            log.warning("app_trigger.state_not_saved", trigger=trigger_id, exc_info=True)

    async def _outcome(self, trigger_id: str, values: dict[str, Any]) -> None:
        try:
            async with self.db.sessionmaker() as s:
                await s.execute(update(Trigger).where(Trigger.id == trigger_id).values(**values))
                await s.commit()
        except Exception:
            log.warning("app_trigger.outcome_not_saved", trigger=trigger_id, exc_info=True)


class _Unreadable(Exception):
    """One item the trigger's mapping cannot turn into the workflow's input."""


def _place(cursor: Any, seen: list[str]) -> dict[str, Any]:
    """A trigger's `state` after a poll: where the next one goes on from."""
    return {"cursor": cursor, "seen": seen, "primed": True}


def _passing(exc: BaseException) -> bool:
    """A start that may work if tried again soon (the server is restarting, the database failed); not the product
    refusing the run."""
    return isinstance(exc, Unavailable) or not isinstance(exc, DomainError)


def _why(exc: BaseException) -> str:
    """What a failure says on the trigger: a product error's own words; anything else by its kind only (a database
    or network error's text can hold data)."""
    if isinstance(exc, DomainError):
        return (str(exc) or type(exc).__name__)[:500]
    return f"{type(exc).__name__} (see the server log)"


def _dumps(value: Any) -> str:
    import json

    return json.dumps(value, default=str)


def handler(trigger_id: str) -> str:
    return f"app:{trigger_id}"


async def _claim_item(s: AsyncSession, project_id: str, trigger_id: str, item_id: str) -> str | None:
    """Claim one item of the app (its id), so its run starts once whoever polls; the claim's id, or None when it was
    claimed before. Claims older than `DEDUP_WINDOW_S` are forgotten."""
    cutoff = datetime.now(UTC) - timedelta(seconds=DEDUP_WINDOW_S)
    await s.execute(
        delete(EventDedup).where(
            EventDedup.project_id == project_id,
            EventDedup.handler == handler(trigger_id),
            EventDedup.created_at < cutoff,
        )
    )
    claim = EventDedup(id=new_id("dd"), project_id=project_id, handler=handler(trigger_id), value=item_id[:500],
                       event_id="")  # fmt: skip
    s.add(claim)
    try:
        await s.commit()
    except IntegrityError:
        await s.rollback()
        return None
    return claim.id


async def _release(db: Any, claim_id: str) -> None:
    """Forget a claimed item whose run did not start, so the next poll starts it."""
    try:
        async with db.sessionmaker() as s:
            await s.execute(delete(EventDedup).where(EventDedup.id == claim_id))
            await s.commit()
    except Exception:  # the item stays claimed: it does not run (said)
        log.warning("app_trigger.release_failed", claim=claim_id, exc_info=True)
