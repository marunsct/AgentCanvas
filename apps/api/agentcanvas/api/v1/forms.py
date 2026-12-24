"""A form trigger's public page (HELP-4): what the form asks for, and sending it, which starts a run. No sign-in: the
link's token is the capability (it is kept as its hash, and masked in access logs). An unknown, wrong or
switched-off link gets the same 404. Sending is limited per client network and per form (on top of the webhook and
project limits a trigger has), and a filled-in hidden field (`website`, which people do not see) is answered as if
sent, without a run."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.api.deps import get_session
from agentcanvas.api.public import client_network
from agentcanvas.db.models import Trigger
from agentcanvas.errors import Unavailable
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.services import forms, networks
from agentcanvas.services.run_hold import RunsHeld
from agentcanvas.services.triggers import FormConfig, TriggerService, mark_skipped, note_skipped, skipped

log = get_logger(__name__)
public_router = APIRouter(tags=["forms"])


class TriggerFormField(BaseModel):
    name: str
    label: str | None = Field(None, description="what people see; the field's name when none is set")
    description: str | None = Field(None, description="a line under the field, for the person who fills it in")
    type: dict[str, Any] = Field(description="the field's JSON Schema (`title`: its label)")
    input: str | None = Field(
        None, description="text fields: line, email or text (a longer text, also when none is set)"
    )
    required: bool = Field(False, description="it must be filled in: a form sent without it is refused")
    reducer: str = Field("replace", description="add_messages: a conversation's field, sent as one message")
    file: bool = False
    accept: str | None = Field(None, description="file fields: the kinds of file it takes, e.g. image/*")
    multiple: bool = False


class FormInfo(BaseModel):
    title: str
    description: str
    submit_label: str
    fields: list[TriggerFormField]
    locale: str = Field(
        "en", description="the page's language: the organisation's default, or the visitor's browser's when it is auto"
    )


class FormSubmit(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict, description="field -> value; files as [{name, data}]")
    website: str = Field("", max_length=500, description="leave empty: a field people do not see")


class FormSent(BaseModel):
    message: str


def _wording(trig: Trigger, locale: str) -> FormConfig:
    """The form's settings, with the button and the thank-you line nobody reworded (left out, or saved as the English
    default) in the page's language."""
    cfg = FormConfig.model_validate({k: v for k, v in trig.config.items() if k in FormConfig.model_fields})
    for name, key in (("submit_label", "form.submit"), ("success_message", "form.thanks")):
        if getattr(cfg, name) == FormConfig.model_fields[name].default:
            setattr(cfg, name, i18n.t(key, locale))
    return cfg


async def _open(
    request: Request, session: AsyncSession, token: str, *, sending: bool
) -> tuple[TriggerService, Trigger, Workflow, dict[str, Any]]:
    s = TriggerService(session, request.app.state.keyring)
    trig = await s.open_form(token)
    project = await s.project_of(trig)
    # the organisation's network allow-list, as for its deployments' keys and share links; a form of the draft too
    await networks.check_project(request, session, project, "form")
    org = await request.app.state.org_settings.for_project(request.app.state.settings, project)
    client = client_network(request)
    if sending:
        await request.app.state.ratelimit.hit(
            (f"form:{trig.id}:{client}", org.rate_limit_per_form_client),
            (f"hook:{trig.id}", org.rate_limit_per_webhook),
            (f"project:{project}", org.rate_limit_per_project),
        )
    else:
        await request.app.state.ratelimit.hit((f"form-page:{trig.id}:{client}", org.rate_limit_per_share_client))
    wf, kw = await s.target(trig)
    return s, trig, wf, kw


@public_router.get("/forms/{token}", response_model=FormInfo)
async def get_form(token: str, request: Request, session: AsyncSession = Depends(get_session)) -> FormInfo:
    """What a form asks for: its title, wording and fields (each with its label and type)."""
    s, trig, wf, _ = await _open(request, session, token, sending=False)
    locale = await i18n.page_locale(request, await s.project_of(trig))
    cfg = _wording(trig, locale)
    return FormInfo(
        title=cfg.title or wf.name, description=cfg.description, submit_label=cfg.submit_label,
        fields=[TriggerFormField(**f) for f in forms.fields(wf, trig.config)], locale=locale,
    )  # fmt: skip


@public_router.post("/forms/{token}", response_model=FormSent, status_code=202)
async def submit_form(
    token: str, body: FormSubmit, request: Request, session: AsyncSession = Depends(get_session)
) -> FormSent:
    """Send a form: its fields start a run of the workflow (the answer says only that it was received)."""
    s, trig, wf, kw = await _open(request, session, token, sending=True)
    cfg = _wording(trig, await i18n.page_locale(request, await s.project_of(trig)))
    if body.website.strip():  # a robot filled in what people never see: answered, not run
        log.info("form.honeypot", trigger=trig.id)
        return FormSent(message=cfg.success_message)
    asked = forms.fields(wf, trig.config)
    names = {f["name"] for f in asked}
    payload = forms.left_empty([c for c in wf.state.channels if c.name in names], forms.submission(asked, body.values))
    try:
        h = await request.app.state.runner.start(wf, input=payload, origin="trigger", trigger_id=trig.id, **kw)
    except RunsHeld as exc:  # an admin holds new runs: the visitor is told to come back (SEC-10)
        await mark_skipped(request.app.state.db, trig.id, skipped(exc))
        await note_skipped(request.app.state.db, trig, {})
        raise Unavailable("this form is not taking answers right now: try again later", retry_after=300) from None
    await s.started(trig.id, h.run_id)
    return FormSent(message=cfg.success_message)
