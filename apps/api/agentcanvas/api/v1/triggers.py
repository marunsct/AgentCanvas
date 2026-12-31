"""Triggers (M6-T5, HELP-3, HELP-4): manage a workflow's webhook, schedule, e-mail and form triggers; the webhook
endpoints (signed by AgentCanvas or by the sending app, or a secret address), which also take the e-mail a mail
service posts; the webhook presets; listening for a sample delivery; and a form's public page (`/v1/forms/{token}`:
the token is the capability)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import connectors, i18n, outside
from agentcanvas.api import idempotency, paging
from agentcanvas.api.audit import note
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import CurrentUser, current_user, get_session, project_access
from agentcanvas.api.urls import api_base
from agentcanvas.db.models import Deployment, Run, Trigger, WorkflowRow
from agentcanvas.db.repositories import ScopeRepo
from agentcanvas.errors import Conflict, DomainError, InvalidInput, NotFound
from agentcanvas.expr import ExpressionError
from agentcanvas.services import draft_triggers, push_triggers, skipped_mail, webhook_auth
from agentcanvas.services.run_hold import RunsHeld
from agentcanvas.services.triggers import (
    MINUTE,
    PRIVATE,
    Accepted,
    Cron,
    TriggerIn,
    TriggerPatch,
    TriggerService,
    map_input,
    mark_skipped,
    note_skipped,
    public_headers,
    sample_of,
    skipped,
    zone,
)

router = APIRouter(tags=["triggers"])
public_router = APIRouter(tags=["triggers"])  # signed webhooks, not user sign-in


class SkippedMail(BaseModel):
    at: datetime
    sender: str = Field(description="the address in its From line (empty: it was too large to read)")
    subject: str
    why: Literal["automatic", "sender", "too_large", "held", "refused"] = Field(
        description="automatic: an auto-reply, a bounce or a mailing list; sender: not one the trigger takes mail "
        "from; too_large: not read; held: new runs were on hold; refused: the run could not start (`detail`)"
    )
    detail: str


class TriggerOut(BaseModel):
    id: str
    kind: str
    deployment_id: str | None
    environment: str | None = Field(
        default=None, description="the environment whose published version it runs; null: it runs the draft"
    )
    enabled: bool
    config: dict[str, Any]  # without the webhook's secret, token or password (their hashes neither)
    url: str | None = Field(
        default=None,
        description="webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only "
        "when made: `secret_url`)",
    )
    address: str | None = Field(default=None, description="e-mail from a mailbox: the address people send mail to")
    form_url: str | None = Field(
        default=None, description="forms: the page's path (`/f/<token>`), for builders only: the link is the key"
    )
    secret_set: bool = Field(default=False, description="webhooks: it has what it checks deliveries with")
    listening_until: datetime | None = Field(default=None, description="webhooks: keeps the next delivery until then")
    sample_at: datetime | None = Field(default=None, description="webhooks: when the kept sample delivery arrived")
    created_at: datetime
    warnings: list[str] = Field(default_factory=list, description="what would stop this trigger's runs from working")
    last_run_id: str | None = Field(default=None, description="cron: the run it last started")
    last_error: str | None = Field(default=None, description="cron: why its last run could not start, if it failed")
    failures: int = Field(default=0, description="cron: runs that could not start in a row")
    last_fired: datetime | None = Field(default=None, description="cron: the minute (UTC) it last fired for")
    last_run_status: str | None = Field(default=None, description="cron: the status of the run it last started")
    next_runs: list[datetime] = Field(
        default_factory=list, description="cron: the next three times (UTC) its schedule fires, whether or not it is on"
    )
    polled_at: datetime | None = Field(default=None, description="app triggers: when the app was last polled")
    primed: bool = Field(
        default=False, description="app triggers: its first poll was made (it starts runs for what is new since)"
    )
    skipped_mail: list[SkippedMail] = Field(
        default_factory=list,
        description="e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), "
        "for builders only",
    )


class TriggerCreated(TriggerOut):
    # webhooks: shown once — the signing secret AgentCanvas made, the secret address's token, or Postmark's password;
    # forms: the link's token (also in `form_url`)
    secret: str | None = None
    secret_url: str | None = Field(default=None, description="a secret address (auth=token): the path to POST, once")


class PresetOut(BaseModel):
    id: str
    label: str
    scheme: str
    secret: str = Field(description="generated: AgentCanvas makes it, to paste into the app; vendor: the app shows it")
    secret_label: str
    setup: str
    docs: str
    configurable: bool


class SampleOut(BaseModel):
    listening_until: datetime | None = None
    received_at: datetime | None = None
    content_type: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = None


def next_runs(schedule: str, timezone: str | None, after: datetime, n: int = 3) -> list[datetime]:
    """The next `n` UTC minutes after `after` that a schedule fires at, exactly as the scheduler decides it
    (`Cron.fires_at`, daylight saving included); none for a schedule that cannot be read. Looks one local day at a
    time, up to eight years ahead (a schedule on 29 February fires once in four)."""
    try:
        cron, tz = Cron(schedule), zone(timezone)
    except ValueError:
        return []
    minutes, hours, _, months, _ = (sorted(f) for f in cron.fields)
    day = after.astimezone(tz).date()
    found: set[datetime] = set()
    for _ in range(366 * 8 + 2):
        if day.month in months:
            for h in hours:
                for m in minutes:
                    local = datetime(day.year, day.month, day.day, h, m)
                    for fold in (0, 1):  # an hour that happens twice: both passes are candidates
                        t = local.replace(tzinfo=tz, fold=fold).astimezone(UTC)
                        if t > after and cron.fires_at(t, tz):
                            found.add(t)
        if len(found) >= n:
            break
        day += timedelta(days=1)
    return sorted(found)[:n]


def _out(t: Trigger, now: datetime | None = None) -> dict[str, Any]:
    cron = t.kind == "cron"
    auth = t.config.get("auth", "agentcanvas" if t.kind == "webhook" else None)
    posted = (t.kind == "webhook" or (t.kind == "email" and auth)) and auth != "token"
    listening = t.listen_until if t.listen_until and t.listen_until > (now or datetime.now(UTC)) else None
    return {
        "id": t.id, "kind": t.kind, "deployment_id": t.deployment_id, "enabled": t.enabled,
        "config": {k: v for k, v in t.config.items() if k not in PRIVATE}, "created_at": t.created_at,
        "url": f"/v1/hooks/{t.id}" if posted else None,
        "secret_set": any(k in t.config for k in PRIVATE), "listening_until": listening,
        "sample_at": t.sample_at if t.sample_enc else None, "form_url": None,
        "last_run_id": t.last_run_id, "last_error": t.last_error, "failures": t.failures or 0,
        "last_fired": datetime.strptime(t.last_fired, MINUTE).replace(tzinfo=UTC) if cron and t.last_fired else None,
        "next_runs": next_runs(str(t.config.get("schedule", "")), t.config.get("timezone"), now or datetime.now(UTC))
        if cron else [],
        "polled_at": t.polled_at if t.kind == "app" else None,
        "primed": t.kind == "app" and bool((t.state or {}).get("primed")),
    }  # fmt: skip


def svc(request: Request, session: AsyncSession = Depends(get_session)):
    return TriggerService(session, request.app.state.keyring)


def _builder(request: Request) -> bool:
    """Whether the caller may see a form's link (the link lets anyone start runs): who may change the workflow."""
    user = getattr(request.state, "user", None)
    perms = getattr(user, "permissions", None)
    return perms is None or "workflow.edit" in perms


async def _more(s: TriggerService, t: Trigger, request: Request) -> dict[str, Any]:
    """What a trigger's row needs read from elsewhere: a mailbox's address, a form's link, its own warnings."""
    out: dict[str, Any] = {
        "warnings": [
            i18n.tell(w, i18n.reader(request)) for w in [*await s.warnings(t.workflow_id), *await s.trigger_warnings(t)]
        ]
    }
    if t.deployment_id:
        out["environment"] = await s.s.scalar(select(Deployment.environment).where(Deployment.id == t.deployment_id))
    if t.kind == "email" and t.config.get("connection_id"):
        from agentcanvas.db.models import Connection as ConnectionRow

        conn = await s.s.get(ConnectionRow, str(t.config["connection_id"]))
        if conn is not None:
            out["address"] = (conn.config or {}).get("address") or (conn.config or {}).get("username")
    if t.kind == "email" and _builder(request):
        out["skipped_mail"] = await skipped_mail.listed(s, t)
    if t.kind == "form" and _builder(request):
        token = await s.form_token(t)
        out["form_url"] = f"/f/{token}" if token else None
    return out


@router.post("/workflows/{wf_id}/triggers", response_model=TriggerCreated, status_code=201)
async def create_trigger(
    wf_id: str,
    body: TriggerIn,
    request: Request,
    s: TriggerService = Depends(svc),
    user: CurrentUser = Depends(current_user),
) -> TriggerCreated:
    """Make a trigger. A webhook's secret (AgentCanvas's signing secret, a secret address's token, Postmark's
    password) is in this answer only."""
    if body.deployment_id:
        dep = await s.s.get(Deployment, body.deployment_id)
        if dep is not None and dep.workflow_id == wf_id:  # another one's is refused below
            may_change(user, dep.environment)
    elif body.environment:
        may_change(user, body.environment)
    trig, secret = await s.create(wf_id, body)
    return TriggerCreated(**{**_out(trig), **await _more(s, trig, request), **_shown(trig, secret)})


def _shown(trig: Trigger, secret: str | None) -> dict[str, Any]:
    if secret is not None and trig.kind == "form":
        return {"secret": secret, "form_url": f"/f/{secret}"}
    if secret is not None and trig.config.get("auth") == "token":
        return {"secret": secret, "secret_url": f"/v1/hooks/{trig.id}/{secret}"}
    return {"secret": secret}


@router.get("/webhook-presets", response_model=list[PresetOut])
async def webhook_presets() -> list[PresetOut]:
    """The apps whose own webhook signatures a webhook trigger can check (auth=preset), with how to set each up."""
    return [PresetOut(**p.model_dump(include=set(PresetOut.model_fields))) for p in webhook_auth.presets().values()]


class PushTriggerOut(BaseModel):
    connector: str
    trigger: str
    preset: str = Field(description="how the app signs its calls: the webhook trigger's `preset`")
    events: list[str] = Field(description="the events to send to the address, as the app names them")


@router.get("/webhook-push-triggers", response_model=list[PushTriggerOut])
async def webhook_push_triggers() -> list[PushTriggerOut]:
    """The app triggers that can be instant: the app calls a webhook (`config.source`) instead of being read about
    once a minute. Whoever sets it up pastes the address at the app; nothing is registered there for you."""
    return [
        PushTriggerOut(connector=c, trigger=t, preset=p.preset, events=list(p.events))
        for (c, t), p in push_triggers.PUSHES.items()
    ]


@router.get("/workflows/{wf_id}/triggers", response_model=list[TriggerOut])
async def list_triggers(
    wf_id: str,
    request: Request,
    s: TriggerService = Depends(svc),
    session: AsyncSession = Depends(get_session),
    pages: paging.Pager = paging.pager(),
) -> list[TriggerOut]:
    triggers = pages.window(await s.list(wf_id), lambda t: t.id)
    # how each schedule's last run went, in one query (the run may be gone: retention deletes runs)
    last = [t.last_run_id for t in triggers if t.last_run_id]
    status = (
        {rid: st for rid, st in (await session.execute(select(Run.id, Run.status).where(Run.id.in_(last)))).all()}
        if last
        else {}
    )
    return [
        TriggerOut(**{**_out(t), **await _more(s, t, request)}, last_run_status=status.get(t.last_run_id or ""))
        for t in triggers
    ]


@router.patch("/triggers/{trigger_id}", response_model=TriggerCreated)
async def enable_trigger(
    trigger_id: str,
    body: TriggerPatch,
    request: Request,
    s: TriggerService = Depends(svc),
    user: CurrentUser = Depends(current_user),
) -> TriggerCreated:
    """Switch a trigger on or off; for a webhook, set the app's signing secret, make a new secret (shown in this
    answer only), or change its input mapping; for an e-mail trigger, its mapping and which mail it takes; for a
    form, its page, or a new link (the old one stops working)."""
    if body.environment:  # the one it runs now was checked by `environment_policy`
        may_change(user, body.environment)
    trig, secret = await s.update(trigger_id, body)
    if "environment" in body.model_fields_set:
        note(request, environment=body.environment or "draft")
    return TriggerCreated(**{**_out(trig), **await _more(s, trig, request), **_shown(trig, secret)})


class ServedOut(BaseModel):
    environment: str
    deployment_id: str
    semver: str


class TriggerRuleOut(BaseModel):
    """Whether a trigger of the workflow may run its draft (services/draft_triggers.py)."""

    draft_triggers: str = Field(description="the organisation's setting as it applies: unless_rules, no_new or never")
    needs_environment: bool = Field(description="a new trigger (or one switched on) must name an environment")
    why: str | None = Field(description="why it must: the release rules and the organisation's setting")
    environments: list[ServedOut] = Field(description="what a trigger can be bound to: they serve the workflow now")


class DraftTriggerOut(BaseModel):
    id: str
    kind: str
    enabled: bool
    workflow_id: str
    workflow_name: str
    project_id: str
    project_name: str
    environments: list[ServedOut] = Field(description="what it can be bound to; none: publish the workflow first")


def _served(found: list[draft_triggers.Served]) -> list[ServedOut]:
    return [ServedOut(**asdict(e)) for e in found]


@router.get("/workflows/{wf_id}/trigger-rule", response_model=TriggerRuleOut)
async def trigger_rule(wf_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> TriggerRuleOut:
    """Whether a trigger of this workflow may run its draft, and the environments one can be bound to."""
    row = await session.get(WorkflowRow, wf_id)
    if row is None:
        raise NotFound(f"workflow '{wf_id}' not found")
    r = await draft_triggers.rule(session, row.project_id, wf_id)
    return TriggerRuleOut(
        draft_triggers=r.level, needs_environment=r.needs_environment, environments=_served(r.environments),
        why=i18n.tell(r.why, i18n.reader(request)) if r.why else None,
    )  # fmt: skip


@router.get("/org/draft-triggers", response_model=list[DraftTriggerOut])
async def list_draft_triggers(
    request: Request, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> list[DraftTriggerOut]:
    """The organisation's triggers that run a draft instead of what an environment serves, past release gates,
    approvals and environment policies, in the projects you see. `PATCH /triggers/{id}` with `environment` binds one."""
    access = await project_access(request, session, user)
    return [
        DraftTriggerOut(
            id=x.trigger.id, kind=x.trigger.kind, enabled=x.trigger.enabled, workflow_id=x.workflow_id,
            workflow_name=x.workflow_name, project_id=x.project_id, project_name=x.project_name,
            environments=_served(x.environments),
        )
        for x in await draft_triggers.listed(session, user.org_id, access.project_filter())
    ]  # fmt: skip


class ListenIn(BaseModel):
    on: bool = True


@router.post("/triggers/{trigger_id}/listen", response_model=TriggerOut)
async def listen_trigger(
    trigger_id: str, body: ListenIn, request: Request, s: TriggerService = Depends(svc)
) -> TriggerOut:
    """Keep the webhook's next delivery, or the next e-mail, (for ten minutes) as a sample instead of running it, or
    stop listening."""
    trig = await s.listen(trigger_id, body.on)
    return TriggerOut(**{**_out(trig), **await _more(s, trig, request)})


@router.get("/triggers/{trigger_id}/sample", response_model=SampleOut)
async def trigger_sample(trigger_id: str, s: TriggerService = Depends(svc)) -> SampleOut:
    """The delivery "Listen" kept (for a day), and whether it is still listening."""
    trig = await s.require(trigger_id)
    out = _out(trig)
    return SampleOut(listening_until=out["listening_until"], **(await s.sample(trig) or {}))


class PollNowOut(BaseModel):
    polled: bool = Field(description="true: a poll as the schedule makes it (runs started for what is new); false: the "
                         "trigger is off, so only a sample was fetched")  # fmt: skip
    started: list[str] = Field(default_factory=list, description="the runs it started")
    found: int = Field(0, description="new items found (a switched-off trigger: items the app has now)")
    primed: bool = Field(False, description="it was the trigger's first poll: it noted where the app is, ran nothing")
    sample: bool = Field(False, description="the newest item was kept as the trigger's sample (GET .../sample)")
    skipped: list[str] = Field(default_factory=list, description="items not run, and why")
    error: str | None = Field(None, description="why the poll stopped, if it did")
    disabled: bool = Field(False, description="the trigger was switched off: its connection needs a person")


@router.post("/triggers/{trigger_id}/poll-now", response_model=PollNowOut)
async def poll_trigger_now(trigger_id: str, request: Request, s: TriggerService = Depends(svc)) -> PollNowOut:
    """An app trigger: poll its app now instead of waiting for the next poll (409 within seconds of the last). A
    switched-off trigger only fetches what the app has now and keeps the newest item as its sample, for mapping."""
    trig = await s.require(trigger_id)
    if trig.kind != "app":
        raise InvalidInput("only app triggers are polled")
    enabled = trig.enabled
    out = await request.app.state.app_triggers.poll_now(trigger_id)
    return PollNowOut(polled=enabled, **asdict(out))


@router.delete("/triggers/{trigger_id}", status_code=204)
async def delete_trigger(trigger_id: str, s: TriggerService = Depends(svc)) -> Response:
    await s.delete(trigger_id)
    return Response(status_code=204)


@public_router.post("/hooks/{trigger_id}", status_code=202, dependencies=[Depends(idempotency.accepts_key)])
async def webhook(trigger_id: str, request: Request, s: TriggerService = Depends(svc)) -> Any:
    """Start a run from a webhook delivery signed by AgentCanvas's signature or by the sending app's own (401 on a
    bad, stale or missing signature, before anything else happens). A delivery already received starts nothing: 409,
    or, for an app that takes that for a failure and sends it again, 200 with `duplicate: true`. Mailgun and Postmark
    take only 200 for received, so that is what they get instead of 202."""
    return await _deliver(trigger_id, None, request, s)


@public_router.post("/hooks/{trigger_id}/{token}", status_code=202, dependencies=[Depends(idempotency.accepts_key)])
async def webhook_token(trigger_id: str, token: str, request: Request, s: TriggerService = Depends(svc)) -> Any:
    """Start a run from a delivery to a webhook's secret address: anyone with the address may call it, so keep it
    like a password (401 for a wrong one, the same as an unknown trigger)."""
    return await _deliver(trigger_id, token, request, s)


async def _deliver(trigger_id: str, token: str | None, request: Request, s: TriggerService) -> Any:
    raw = await request.body()
    url = api_base(request) + request.url.path + (f"?{request.url.query}" if request.url.query else "")
    delivery = webhook_auth.Delivery(body=raw, headers=dict(request.headers), url=url)
    accepted = await s.authenticate(trigger_id, delivery, token)
    trig = accepted.trigger
    project = await s.project_of(trig)
    settings = await request.app.state.org_settings.for_project(request.app.state.settings, project)
    await request.app.state.ratelimit.hit(
        (f"hook:{trig.id}", settings.rate_limit_per_webhook),
        (f"project:{project}", settings.rate_limit_per_project),
    )
    await idempotency.begin(request, lambda: ScopeRepo(s.s).org_of("trigger", trig.id), f"hook:{trig.id}")
    p = accepted.preset
    out = await (_mail(request, s, trig, delivery) if trig.kind == "email" else _hook(request, s, accepted, delivery))
    if isinstance(out, dict) and p is not None:  # what the app takes for "received", or it sends the delivery again
        status = 200 if out.get("duplicate") else p.received_status
        return JSONResponse(out, status_code=status) if status != 202 else out
    return out


async def _hook(request: Request, s: TriggerService, accepted: Accepted, delivery: webhook_auth.Delivery) -> Any:
    """Start the run a webhook's delivery asks for, or say why not."""
    trig, p, raw = accepted.trigger, accepted.preset, delivery.body
    try:
        body = webhook_auth.parse_body(delivery, p.form_json_field if p else None)
    except ValueError as exc:
        if not trig.listen_until:
            raise InvalidInput(f"cannot read the webhook body: send JSON or a URL-encoded form ({exc})") from None
        body = None
    if p is not None and p.challenge == "slack" and isinstance(body, dict) and body.get("type") == "url_verification":
        return JSONResponse({"challenge": str(body.get("challenge", ""))}, status_code=200)  # Slack's URL check
    if source := trig.config.get("source"):  # an instant app trigger: its app's event, as the polled one gives it
        org_id = await ScopeRepo(s.s).org_of("trigger", trig.id)
        try:
            await connectors.setup(org_id or "", str(source["connector"]))  # 409 once an admin switched the app off
        except connectors.ConnectorOff as exc:
            await _refused(request, trig, exc)
            raise
        found = push_triggers.item(source, body, delivery.headers)
        if isinstance(found, str):
            return {"run_id": None, "thread_id": None, "ignored": found[:200]}
        body = found
    now = datetime.now(UTC)
    if trig.listen_until and trig.listen_until > now:
        kept = await s.keep_sample(trig, sample_of(body, raw, delivery.content_type, delivery.headers, now), now)
        if kept:
            return {"run_id": None, "thread_id": None, "sample": True}
    if body is None:
        raise InvalidInput("cannot read the webhook body: send JSON or a URL-encoded form")
    try:
        payload = map_input(
            trig.config.get("input_mapping"), body,
            keep_types=bool(trig.config.get("keep_types")), headers=public_headers(delivery.headers),
        )  # fmt: skip
    except (ValueError, ExpressionError) as exc:
        raise InvalidInput(f"cannot map the webhook body to the workflow input: {exc}") from None
    try:
        claim = await s.claim_delivery(trig, accepted.dedup, accepted.window_s)
    except Conflict:
        if p is None or p.repeats == "conflict":
            raise
        return {"run_id": None, "thread_id": None, "duplicate": True}
    try:
        wf, kw = await s.target(trig)
        h = await request.app.state.runner.start(wf, input=payload, origin="trigger", trigger_id=trig.id, **kw)
    except RunsHeld as exc:  # an admin holds new runs: the delivery is answered and skipped, not failed (SEC-10)
        await s.release_delivery(claim)  # the same delivery sent again after the hold starts its run
        await mark_skipped(request.app.state.db, trig.id, skipped(exc))
        await note_skipped(request.app.state.db, trig, {})
        return {"run_id": None, "thread_id": None, "skipped": outside.refusal(exc)[0]}
    except Exception as exc:
        await s.release_delivery(claim)
        await _refused(request, trig, exc)
        raise
    return {"run_id": h.run_id, "thread_id": h.thread_id}


async def _refused(request: Request, trig: Trigger, exc: Exception) -> None:
    """The sender of a refused delivery is told less than the organisation's members: the trigger says why."""
    if isinstance(exc, DomainError) and exc.outside is not None:
        await mark_skipped(request.app.state.db, trig.id, f"refused: {exc.detail}"[:500])


async def _mail(request: Request, s: TriggerService, trig: Trigger, delivery: webhook_auth.Delivery) -> Any:
    """An e-mail a mail service posted: read the way that service posts it, then run as every e-mail is. A
    redelivered e-mail (the same Message-ID) is answered as received, without a second run, so the service stops
    retrying."""
    from agentcanvas.services import mail_in

    try:
        body = webhook_auth.parse_body(delivery) if delivery.content_type == "application/json" else None
        mail = mail_in.from_delivery(str(trig.config.get("source")), delivery, body)
    except (ValueError, webhook_auth.Refused) as exc:
        raise InvalidInput(f"cannot read the e-mail: {exc}") from None
    max_bytes = int(request.app.state.settings.max_upload_mb * 1024 * 1024)
    out = await mail_in.handle(s, request.app.state.runner, request.app.state.db, trig, mail, datetime.now(UTC),
                               max_bytes)  # fmt: skip
    answer = out.answer()
    if str(getattr(out.skipped, "key", "")).startswith("held."):  # why new runs are held: the trigger tells members
        answer["skipped"] = i18n.t(str(RunsHeld.outside), i18n.DEFAULT)
    return answer
