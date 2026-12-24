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
from agentcanvas.db.models import AppUser, Organization, OrgModel
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.registry import ModelInfo, Unpriced, default_registry
from agentcanvas.services import org_models
from agentcanvas.validation import allow_lists

router = APIRouter(prefix="/org", tags=["organisation models"])
MODEL_ID = r"^[a-z0-9_\-]+:[^\s]+$"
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
        settings=org_models.settings_of(org.settings),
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
    if own.unpriced == "price" and own.unpriced_price is None:
        raise InvalidInput("charging a price for models without one needs that price: unpriced_price [input, output]")
    rest = {k: v for k, v in (org.settings or {}).items() if k != org_models.KEY}
    default = org_models.RegistrySettings()
    org.settings = {**rest, org_models.KEY: own.model_dump(mode="json")} if own != default else (rest or None)
    await session.commit()
    _changed(request, user.org_id)
    note(request, unpriced=own.unpriced, unpriced_price=list(own.unpriced_price) if own.unpriced_price else None)
    return await _page(session, user.org_id)
