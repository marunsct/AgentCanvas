"""The organisation's model registry (AIQ-06a, services/org_models.py): Settings > Models. Everyone in the organisation
reads it; admins add models of their own, set prices, dates, regions and zero retention, approve and block models,
and say how a model without a price is counted.

Approving and blocking edit the organisation's approved lists (`/org/run-policy`): the same list, so the two pages
never disagree. A change is seen by the next run start on this server, within a few seconds on the others."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import AppUser, Organization, OrgModel, WorkflowRow
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.registry import ModelInfo, Unpriced, default_registry
from agentcanvas.services import model_stats, org_models, retiring_models
from agentcanvas.validation import allow_lists

router = APIRouter(prefix="/org", tags=["organisation models"])
# a name may hold spaces inside, as a local server's does: "lmstudio:Qwen4 35B"
MODEL_ID = r"^[a-z0-9_\-]+:[^\s]+( +[^\s]+)*$"
ModelId = Annotated[
    str,
    BeforeValidator(lambda v: v.strip().lower() if isinstance(v, str) else v),  # before the pattern: OpenAI:X is fine
    StringConstraints(max_length=300, pattern=MODEL_ID),
]
Price = Annotated[float, Field(ge=0, le=100_000)]


class OrgModelIn(BaseModel):
    """A model of the organisation's own, or what it says of a catalogue model. The whole entry: a field left out
    (or null) keeps the catalogue's value (for a model of its own: unknown)."""

    model_id: ModelId = Field(description="provider:model, e.g. openai:gpt-5.5 or ollama:my-finetune")
    label: str | None = Field(None, max_length=200, description="the name people see")
    price_in_per_mtok: Price | None = Field(None, description="USD per million input tokens; 0 for your own hardware")
    price_out_per_mtok: Price | None = Field(None, description="USD per million output tokens")
    price_cache_read_per_mtok: Price | None = None
    price_cache_write_per_mtok: Price | None = None
    context_window: int | None = Field(None, ge=1, le=100_000_000)
    vision: bool | None = None
    tools: bool | None = None
    reasoning: bool | None = None
    retires: date | None = Field(None, description="the day the organisation stops using it (W023 from then on)")
    replacement: ModelId | None = Field(None, description="the model to move to once it retires")
    region: str | None = Field(None, max_length=100, description="where it serves requests, e.g. eu or us-east-1")
    zero_retention: bool | None = Field(None, description="true: the provider keeps no prompts or answers")
    notes: str = Field("", max_length=2000)

    @model_validator(mode="after")
    def _prices_in_pairs(self) -> OrgModelIn:
        if (self.price_in_per_mtok is None) != (self.price_out_per_mtok is None):
            raise ValueError("give both prices, input and output, or neither")
        if self.replacement and self.replacement == self.model_id:
            raise ValueError("a model cannot replace itself")
        return self


class ApprovalIn(BaseModel):
    model_id: ModelId
    approved: bool | None = Field(None, description="true: on the approved list; false: off it; null: unchanged")
    blocked: bool | None = Field(None, description="true: refused whatever the list says; null: unchanged")


class RegistrySettingsIn(BaseModel):
    unpriced: Unpriced | None = Field(
        None,
        description="a model without a price: ignore (its calls count nothing), price (charge unpriced_price), "
        "refuse (a run under a USD limit that may call it is refused)",
    )
    unpriced_price: tuple[Price, Price] | None = Field(None, description="[input, output] USD per million tokens")


class OwnValues(BaseModel):
    """What the organisation's entry itself says (null: the catalogue's value applies), for editing it."""

    label: str | None = None
    price_in_per_mtok: float | None = None
    price_out_per_mtok: float | None = None
    price_cache_read_per_mtok: float | None = None
    price_cache_write_per_mtok: float | None = None
    context_window: int | None = None
    vision: bool | None = None
    tools: bool | None = None
    reasoning: bool | None = None
    retires: date | None = None
    replacement: str | None = None
    region: str | None = None
    zero_retention: bool | None = None
    notes: str = ""


class OrgModelOut(BaseModel):
    id: str = Field(description="provider:model")
    label: str
    provider: str
    provider_label: str
    custom: bool = Field(description="a model of the organisation's own (not in the catalogue)")
    entry_id: str | None = Field(description="the organisation's entry for it; null: as the catalogue has it")
    price_in_per_mtok: float | None
    price_out_per_mtok: float | None
    price_cache_read_per_mtok: float | None
    price_cache_write_per_mtok: float | None
    priced_by: str | None = Field(description="catalogue, organisation, or null: no price")
    context_window: int | None
    vision: bool
    tools: bool
    reasoning: bool
    retires: date | None
    retired: bool = Field(description="its retirement day has come")
    replacement: str | None
    region: str | None
    zero_retention: bool | None
    notes: str
    approved: bool = Field(description="the approved list allows it (no list: every model is approved)")
    approved_by: str | None = Field(description="the list entry that approves it (the model, or a prefix*)")
    blocked: bool
    blocked_by: str | None
    own: OwnValues | None = Field(description="the organisation's entry as it was saved; null: none")
    updated_at: datetime | None


class ModelApprovalOut(BaseModel):
    listed: bool = Field(description="the organisation keeps an approved list (false: every model is approved)")
    models: list[str] = Field(description="the approved list's entries, as Settings > Policies shows them")
    blocked: list[str]
    mode: str = Field(description="block: runs using a model not allowed are refused; warn: they note it")


class OrgModelsOut(BaseModel):
    models: list[OrgModelOut]
    approval: ModelApprovalOut
    settings: org_models.RegistrySettings
    ignore_allowed: bool = Field(
        True, description="false: this server lets no call of a model without a price go uncounted (enterprise profile)"
    )


def _out(info: ModelInfo, row: OrgModel | None, lists: allow_lists.AllowLists) -> OrgModelOut:
    catalogue = default_registry().model(info.id)
    provider = default_registry().provider(info.provider)
    approved_by = allow_lists.matching(info.id, lists.models) if lists.models else None
    blocked_by = allow_lists.matching(info.id, lists.blocked) if lists.blocked else None
    own_price = row is not None and row.price_in_per_mtok is not None
    priced_by = "organisation" if own_price else ("catalogue" if org_models.priced(catalogue) else None)
    return OrgModelOut(
        id=info.id, label=info.label, provider=info.provider,
        provider_label=provider.label if provider else info.provider,
        custom=catalogue is None, entry_id=row.id if row else None,
        price_in_per_mtok=info.price_in_per_mtok, price_out_per_mtok=info.price_out_per_mtok,
        price_cache_read_per_mtok=info.price_cache_read_per_mtok,
        price_cache_write_per_mtok=info.price_cache_write_per_mtok, priced_by=priced_by,
        context_window=info.context_window, vision=info.vision, tools=info.tools, reasoning=info.reasoning,
        retires=info.retires, retired=info.retires is not None and info.retires <= datetime.now(UTC).date(),
        replacement=info.replacement, region=info.region, zero_retention=info.zero_retention,
        notes=row.notes if row else "",
        approved=not lists.models or approved_by is not None, approved_by=approved_by,
        blocked=blocked_by is not None, blocked_by=blocked_by, updated_at=row.updated_at if row else None,
        own=OwnValues.model_validate(row, from_attributes=True) if row else None,
    )  # fmt: skip


async def _org(session: AsyncSession, org_id: str, lock: bool = False) -> Organization:
    org = await session.get(Organization, org_id, with_for_update=lock, populate_existing=lock)
    if org is None:
        raise NotFound(f"organisation '{org_id}' not found")
    return org


async def _page(session: AsyncSession, org_id: str) -> OrgModelsOut:
    org = await _org(session, org_id)
    rows = {r.model_id: r for r in (await session.scalars(select(OrgModel).where(OrgModel.org_id == org_id))).all()}
    lists = allow_lists.of(org.settings)
    overlay = org_models.overlay_of(list(rows.values()), org.settings)
    infos = {m.id: m for m in default_registry().models()} | overlay.models
    ordered = sorted(infos.values(), key=lambda m: (m.provider, m.label.lower(), m.id))
    return OrgModelsOut(
        models=[_out(m, rows.get(m.id), lists) for m in ordered],
        approval=ModelApprovalOut(
            listed=bool(lists.models), models=lists.models, blocked=lists.blocked, mode=lists.mode
        ),
        settings=org_models.in_force(org.settings),
        ignore_allowed=org_models.ignore_allowed(),
    )


def _changed(request: Request, org_id: str) -> None:
    """This server uses the change at the next run start (the others within a few seconds)."""
    for name in ("org_models", "policy_gate"):
        svc = getattr(request.app.state, name, None)
        if svc is not None:
            svc.forget(org_id)


@router.get("/models", response_model=OrgModelsOut)
async def list_org_models(
    session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> OrgModelsOut:
    """Every model the organisation can use: the catalogue's, as the organisation changed them, and its own; with
    prices, dates, regions, and whether each is approved or blocked."""
    return await _page(session, user.org_id)


@router.put("/models", response_model=OrgModelOut)
async def put_org_model(
    body: OrgModelIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> OrgModelOut:
    """Add a model of the organisation's own, or set what it says of a catalogue model (admins). The body is the
    whole entry: what it leaves out keeps the catalogue's value."""
    provider = default_registry().provider(org_models.provider_of(body.model_id))
    if provider is None:
        known = ", ".join(sorted(p.id for p in default_registry().providers()))
        raise InvalidInput(f"'{org_models.provider_of(body.model_id)}' is not a known provider ({known})")
    org = await _org(session, user.org_id, lock=True)  # one change at a time per organisation
    row = await session.scalar(select(OrgModel).where(OrgModel.org_id == org.id, OrgModel.model_id == body.model_id))
    me = user.id if await session.get(AppUser, user.id) else None
    if row is None:
        row = OrgModel(id=new_id("omd"), org_id=org.id, model_id=body.model_id, created_by=me)
        session.add(row)
    values: dict[str, Any] = body.model_dump(exclude={"model_id"})
    for k, v in values.items():
        setattr(row, k, v)
    row.custom = default_registry().model(body.model_id) is None
    row.updated_by = me
    await session.commit()
    await session.refresh(row)
    _changed(request, org.id)
    note(request, model=row.model_id, custom=row.custom, priced=row.price_in_per_mtok is not None,
         retires=str(row.retires) if row.retires else None, region=row.region,
         zero_retention=row.zero_retention)  # fmt: skip
    return _out(org_models.info_of(row), row, allow_lists.of(org.settings))


async def _entry(session: AsyncSession, org_id: str, entry_id: str) -> OrgModel:
    row = await session.get(OrgModel, entry_id)
    if row is None or row.org_id != org_id:
        raise NotFound(f"model entry '{entry_id}' not found")
    return row


@router.delete("/models/{org_model_id}", status_code=204)
async def delete_org_model(
    org_model_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Remove the organisation's entry (admins): a catalogue model is as the catalogue has it again, a model of its
    own is gone. Its place on the approved or blocked list is left as it is (Settings > Policies shows it)."""
    row = await _entry(session, user.org_id, org_model_id)
    model = row.model_id
    await session.delete(row)
    await session.commit()
    _changed(request, user.org_id)
    note(request, model=model)
    return Response(status_code=204)


@router.put("/models/approval", response_model=OrgModelsOut)
async def put_model_approval(
    body: ApprovalIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> OrgModelsOut:
    """Approve or block one model (admins), on the organisation's approved lists. Approving the first model starts a
    list: from then on only approved models are allowed. Taking off the last one would approve every model again,
    so it is refused (clear the list in Settings > Policies to mean that)."""
    org = await _org(session, user.org_id, lock=True)
    lists = allow_lists.of(org.settings)
    models, blocked = list(lists.models), list(lists.blocked)
    model = body.model_id
    if body.approved is True and not (models and allow_lists.matching(model, models)):
        models.append(model)
    elif body.approved is False:
        if model in models:
            models.remove(model)
            if not models:
                raise Conflict(
                    f"'{model}' is the only approved model: without it every model would be approved. Approve "
                    "another first, block it instead, or clear the list in Settings > Policies"
                )
        if models and (pattern := allow_lists.matching(model, models)):
            raise Conflict(f"'{model}' is approved by the entry '{pattern}': change it in Settings > Policies, or "
                           "block this model")  # fmt: skip
        if not lists.models:
            raise Conflict("no approved list is kept, so every model is approved: approve the models you want "
                           "instead, or block this one")  # fmt: skip
    if body.blocked is True and model not in blocked:
        blocked.append(model)
    elif body.blocked is False:
        if model in blocked:
            blocked.remove(model)
        elif pattern := allow_lists.matching(model, blocked):
            raise Conflict(f"'{model}' is blocked by the entry '{pattern}': change it in Settings > Policies")
    if len(models) > allow_lists.MAX_ENTRIES or len(blocked) > allow_lists.MAX_ENTRIES:
        raise InvalidInput(f"a list keeps at most {allow_lists.MAX_ENTRIES} entries: use a prefix ending in *")
    lists = lists.model_copy(update={"models": models, "blocked": blocked})
    rest = {k: v for k, v in (org.settings or {}).items() if k != allow_lists.KEY}
    org.settings = {**rest, allow_lists.KEY: lists.model_dump()} if not lists.empty or lists.mode != "block" else (
        rest or None)  # fmt: skip
    await session.commit()
    _changed(request, user.org_id)
    note(request, model=model, approved=body.approved, blocked=body.blocked, models=lists.models,
         blocked_models=lists.blocked)  # fmt: skip
    return await _page(session, user.org_id)


@router.put("/models/settings", response_model=OrgModelsOut)
async def put_model_registry_settings(
    body: RegistrySettingsIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> OrgModelsOut:
    """How a model without a price is counted (admins): ignore, price (at `unpriced_price`) or refuse. A field left
    out keeps its value."""
    org = await _org(session, user.org_id, lock=True)
    own = org_models.settings_of(org.settings)
    changes = body.model_dump(include=body.model_fields_set, exclude_none=True)
    if "unpriced_price" in body.model_fields_set and body.unpriced_price is None:
        changes["unpriced_price"] = None
    own = own.model_copy(update=changes)
    if own.unpriced == "ignore" and "unpriced" in changes and not org_models.ignore_allowed():
        raise InvalidInput("this server runs in the enterprise profile, which counts every model call: choose price "
                           "(with unpriced_price) or refuse")  # fmt: skip
    if own.unpriced == "price" and own.unpriced_price is None:
        raise InvalidInput("charging a price for models without one needs that price: unpriced_price [input, output]")
    rest = {k: v for k, v in (org.settings or {}).items() if k != org_models.KEY}
    default = org_models.RegistrySettings()
    org.settings = {**rest, org_models.KEY: own.model_dump(mode="json")} if own != default else (rest or None)
    await session.commit()
    _changed(request, user.org_id)
    note(request, unpriced=own.unpriced, unpriced_price=list(own.unpriced_price) if own.unpriced_price else None)
    return await _page(session, user.org_id)


# ------------------------------------------------------------------------------------- measured (AIQ-06b) ----
class ModelMeasureOut(BaseModel):
    model: str
    calls: int = Field(description=f"model calls runs made in the last {model_stats.LATENCY_DAYS} days")
    latency_ms: float | None = Field(description="the average timed call, in milliseconds")
    timed: int = Field(description="of those calls, the ones whose duration is known (LangGraph runs time them)")
    scores: int = Field(description=f"scores of deployment runs it answered, last {model_stats.QUALITY_DAYS} days")
    pass_rate: float | None = Field(
        description="the share of those scores that passed, over all workflows: models that did "
        "different work cannot be compared by it"
    )
    compared: list[str] = Field(
        description="what a block compares of these numbers: fastest (`best_quality` compares within one workflow)"
    )


class ModelMeasuresOut(BaseModel):
    latency_days: int
    quality_days: int
    min_calls: int = Field(description="timed calls before a model's speed is compared")
    min_scores: int = Field(description="scores in one workflow before a model's rating is compared")
    models: list[ModelMeasureOut]


@router.get("/models/stats", response_model=ModelMeasuresOut)
async def org_model_stats(
    session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> ModelMeasuresOut:
    """What the organisation measured of each model lately: how many calls its runs made and how long they took,
    and how its deployment runs were rated. A model block whose 'Pick by' is fastest compares the times; one whose is
    best_quality compares its models' scores within its own workflow, by the same evaluators, not these."""
    found = await model_stats.load(session, user.org_id)
    return ModelMeasuresOut(
        latency_days=model_stats.LATENCY_DAYS, quality_days=model_stats.QUALITY_DAYS,
        min_calls=model_stats.MIN_CALLS, min_scores=model_stats.MIN_SCORES,
        models=[
            ModelMeasureOut(
                model=m.model, calls=m.calls, latency_ms=round(m.latency_ms, 1) if m.latency_ms is not None else None,
                timed=m.timed, scores=m.scores, pass_rate=m.pass_rate,
                compared=[k for k, v in (("fastest", m.speed),) if v is not None],
            )
            for m in sorted(found.values(), key=lambda m: m.model)
        ],
    )  # fmt: skip


# ------------------------------------------------------------------------------- retiring models (AIQ-06b) ----
class RetiringUseOut(BaseModel):
    workflow_id: str
    workflow_name: str
    project_id: str
    project_name: str
    blocks: list[str] = Field(description="the model blocks of the draft that use it (and how: backup, to pick from)")
    follows_project_model: bool = Field(
        description="a block uses it as the project's model: change the project's model, not the workflow"
    )
    environments: list[str] = Field(description="deployments whose published version uses it: publish again")


class RetiringProjectOut(BaseModel):
    project_id: str
    name: str


class RetiringModelOut(BaseModel):
    model: str
    label: str
    retires: date
    retired: bool = Field(description="its retirement day has come: calls to it fail")
    replacement: str | None = Field(description="the model to move to (the organisation's, else the catalogue's)")
    workflows: list[RetiringUseOut]
    projects: list[RetiringProjectOut] = Field(description="projects whose model it is")


class RetiringReportOut(BaseModel):
    workflows: int = Field(description="workflows that use a retiring model (draft or published)")
    models: list[RetiringModelOut]


@router.get("/models/retiring", response_model=RetiringReportOut)
async def retiring_models_report(
    session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> RetiringReportOut:
    """Which workflows of every project use a model that retires (admins): their drafts, their published versions,
    and the projects whose model it is; soonest first."""
    overlay, _ = await org_models.load(session, user.org_id)
    found = await retiring_models.report(session, user.org_id, overlay)
    models = [
        RetiringModelOut(
            model=r.info.id, label=r.info.label, retires=r.info.retires, retired=r.retired,  # type: ignore[arg-type]
            replacement=r.info.replacement,
            workflows=[RetiringUseOut(**vars(u)) for u in sorted(r.workflows.values(), key=lambda u: (
                u.project_name, u.workflow_name))],
            projects=[RetiringProjectOut(project_id=i, name=n) for i, n in r.projects],
        )
        for r in found
    ]  # fmt: skip
    return RetiringReportOut(workflows=len({w.workflow_id for m in models for w in m.workflows}), models=models)


class ReplaceModelIn(BaseModel):
    model: ModelId = Field(description="the retiring model")
    replacement: ModelId | None = Field(
        None, description="the model to use instead; default: the one the registry names"
    )
    workflow_ids: list[str] | None = Field(
        None, max_length=1000, description="only these workflows; default: every workflow whose draft uses it"
    )


class ReplaceSkippedOut(BaseModel):
    workflow_id: str
    reason: str


class ReplaceModelOut(BaseModel):
    model: str
    replacement: str
    workflows: int = Field(description="drafts changed, each saved as an edit (a new draft version)")
    blocks: int = Field(description="model blocks changed")
    following: int = Field(description="blocks left as they are: they follow their project's model")
    skipped: list[ReplaceSkippedOut]


@router.post("/models/retiring/replace", response_model=ReplaceModelOut)
async def replace_retiring_model(
    body: ReplaceModelIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ReplaceModelOut:
    """Replace a retiring model in the drafts of the organisation's workflows (admins): as their model, a backup
    model or one to pick from. Each draft is saved as an edit; what is published changes when it is published
    again. Blocks that follow their project's model are left alone."""
    from agentcanvas.services.workflows import WorkflowService

    overlay, lists = await org_models.load(session, user.org_id)
    registry = overlay.registry(default_registry()) if overlay.models else default_registry()
    info = registry.model(body.model)
    replacement = body.replacement or (info.replacement if info else None)
    if not replacement:
        raise InvalidInput(f"name the model to use instead of '{body.model}': the registry names none")
    if replacement == body.model:
        raise InvalidInput("a model cannot replace itself")
    if registry.provider(org_models.provider_of(replacement)) is None:
        raise InvalidInput(f"'{org_models.provider_of(replacement)}' is not a known provider")
    new = registry.model(replacement)
    if new is not None and new.retires is not None and new.retires <= datetime.now(UTC).date():
        raise InvalidInput(f"'{replacement}' has retired too: pick another model")
    if why := lists.model_refusal(replacement):
        raise InvalidInput(f"'{replacement}' cannot replace it: {why}")
    only = set(body.workflow_ids) if body.workflow_ids is not None else None
    ids = await retiring_models.using(session, user.org_id, body.model, only)
    svc = WorkflowService(session, request.app.state.settings, request.app.state.projects.registry)
    workflows = blocks = following = 0
    skipped = [ReplaceSkippedOut(workflow_id=w, reason="not found, or its draft does not use the model")
               for w in sorted((only or set()) - set(ids))]  # fmt: skip
    for wf_id in ids:
        for attempt in (1, 2):  # edited at that moment: once more, at the version it has now
            row = await session.get(WorkflowRow, wf_id, populate_existing=True)
            if row is None:
                break
            doc, changed, left = retiring_models.replaced(row.draft_ir, body.model, replacement)
            try:
                if changed:
                    await svc.replace(wf_id, doc, row.version)
            except Conflict:
                await session.rollback()
                if attempt == 2:
                    skipped.append(ReplaceSkippedOut(workflow_id=wf_id, reason="edited meanwhile: try again"))
                continue
            except InvalidInput as exc:
                await session.rollback()
                skipped.append(ReplaceSkippedOut(workflow_id=wf_id, reason=str(exc)[:300]))
            else:
                workflows, blocks, following = workflows + int(changed > 0), blocks + changed, following + left
            break
    note(request, model=body.model, replacement=replacement, workflows=workflows, blocks=blocks,
         skipped=[s.workflow_id for s in skipped])  # fmt: skip
    return ReplaceModelOut(model=body.model, replacement=replacement, workflows=workflows, blocks=blocks,
                           following=following, skipped=skipped)  # fmt: skip
