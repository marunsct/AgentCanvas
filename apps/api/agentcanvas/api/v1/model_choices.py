"""Which models are set up to answer here, for every place that offers a choice (Settings > Models by purpose, the
Copilot's model menu, knowledge bases): a model is offered only when it can answer, so no menu offers a model that
fails for want of a key or a running server.

- a hosted model when its provider's key is a project secret or a server variable;
- a model in your own cloud account (AWS Bedrock, Google Vertex AI) when it has credentials and the server a default
  region;
- a local model (Ollama, LM Studio, vLLM, llama.cpp) when its server lists it right now;
- the project's OpenAI-compatible model when it has a base URL.

Local servers do not say which of their models embed, so a model's name decides (`EMBEDDING_NAME`): embedding models
are offered for knowledge bases and left out of chat choices. The demo server answers every model, so it offers the
whole catalogue.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
from collections.abc import Callable, Iterable
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import cloudmodels
from agentcanvas.api.deps import CurrentUser, current_user, get_session, if_match
from agentcanvas.api.v1 import setup
from agentcanvas.api.v1.setup import list_server_models
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.errors import Conflict
from agentcanvas.i18n import said
from agentcanvas.registry import ProviderInfo, Registry, default_registry, installed_providers
from agentcanvas.security import outbound_errors
from agentcanvas.services import model_defaults, org_models
from agentcanvas.services.secrets import redact
from agentcanvas.services.workflows import WorkflowService
from agentcanvas.validation.allow_lists import AllowLists

router = APIRouter(tags=["catalog"])
LOCAL_LIST_TIMEOUT_S = 3.0  # a local model server that does not answer this fast is left out


class ModelOption(BaseModel):
    id: str = Field(description="provider:model, or 'builtin' for the built-in embedding")
    label: str
    provider: str = Field(description="the provider's name, e.g. LM Studio (local)")
    local: bool = False


BaseUrlFor = Callable[[str], Any]  # provider id -> the base URL the project reaches it at, if it has its own


def project_base_url(project_settings: dict[str, Any]) -> BaseUrlFor:
    """The project model's base URL for its own provider (an LM Studio model beside the project's LM Studio model is
    on the same server)."""
    default = project_settings.get("default_model") or {}
    return lambda pid: default.get("base_url") if str(default.get("model", "")).partition(":")[0] == pid else None


def _providers() -> dict[str, ProviderInfo]:
    return {p.id: p for p in installed_providers() if p.installed}


def _has_key(p: ProviderInfo, secrets: dict[str, str]) -> bool:
    return bool(p.key_env and (p.key_env in secrets or os.environ.get(p.key_env)))


def _cloud_ready(model: str, secrets: dict[str, str], hosted: bool) -> bool:
    """A model in your own cloud account answers with credentials (the project's, or the server's identity outside
    the hosted edition) and the server's default region (a menu sets no region of its own)."""
    return not cloudmodels.credentials_problem(model, secrets, hosted=hosted) and not cloudmodels.region_problem(
        model, {}
    )


async def _served(
    request: Request, providers: dict[str, ProviderInfo], secrets: dict[str, str], base_url_for: BaseUrlFor
) -> list[tuple[ProviderInfo, str]]:
    """Every model the local servers list right now, asked in parallel."""

    async def listed(p: ProviderInfo) -> list[tuple[ProviderInfo, str]]:
        name = p.optional_key_env
        key = (secrets.get(name) or os.environ.get(name)) if name else None
        base = str(base_url_for(p.id) or p.base_url)
        found = await list_server_models(request, p, base, key, timeout=LOCAL_LIST_TIMEOUT_S)
        return [(p, m) for m in found.models] if found.ok else []

    lists = await asyncio.gather(*(listed(p) for p in providers.values() if p.local and p.base_url))
    return [item for found in lists for item in found]


async def ready_chat_models(
    request: Request,
    project_id: str,
    project_settings: dict[str, Any],
    registry: Registry | None = None,
    configured: Iterable[str] = (),
    base_url_for: BaseUrlFor | None = None,
    lists: AllowLists | None = None,
) -> list[ModelOption]:
    """Chat models set up to answer: the catalogue's (the organisation's own models among them, when `registry` has
    them) and the `configured` ones (the project's, the Copilot's, a workflow's), and what local servers list. A
    model the organisation's approved lists refuse (`lists`, mode block) is left out."""
    registry = registry or default_registry()
    base_url_for = base_url_for or project_base_url(project_settings)
    providers = _providers()
    secrets = request.app.state.projects.secrets.get(project_id, {})
    demo = bool(getattr(request.app.state, "demo_models", False))
    hosted = request.app.state.settings.edition == "hosted"
    ready: list[str] = []
    listed = [m.id for m in registry.models() if m.retires is None]  # a retiring model is not offered for new work
    for model in dict.fromkeys(listed + [m for m in configured if m]):
        p = providers.get(model.partition(":")[0])
        if p is None or (p.local and not demo):
            continue
        if cloudmodels.cloud_of(model):
            if demo or _cloud_ready(model, secrets, hosted):
                ready.append(model)
        elif demo or _has_key(p, secrets) or (p.base_url_required and base_url_for(p.id)):
            ready.append(model)
    if not demo:
        served = await _served(request, providers, secrets, base_url_for)
        ready += [f"{p.id}:{m}" for p, m in served if not model_defaults.EMBEDDING_NAME.search(m)]
    options = []
    for model in dict.fromkeys(ready):
        if lists is not None and lists.refuses(model):
            continue
        info, p = registry.model(model), providers[model.partition(":")[0]]
        label = info.label if info else model.partition(":")[2]
        options.append(ModelOption(id=model, label=label, provider=p.label, local=p.local))
    return options


async def ready_embedding_models(
    request: Request, project_id: str, project_settings: dict[str, Any]
) -> list[ModelOption]:
    """Embedding models set up to answer: the built-in offline one, hosted ones whose key is set, and the embedding
    models local servers list."""
    providers = _providers()
    secrets = request.app.state.projects.secrets.get(project_id, {})
    out = [ModelOption(id=model_defaults.BUILTIN_EMBEDDING, label="Built-in (offline)", provider="AgentCanvas",
                       local=True)]  # fmt: skip
    for model, label in model_defaults.HOSTED_EMBEDDINGS.items():
        p = providers.get(model.partition(":")[0])
        if p and _has_key(p, secrets):
            out.append(ModelOption(id=model, label=label, provider=p.label))
    served = await _served(request, providers, secrets, project_base_url(project_settings))
    out += [
        ModelOption(id=f"{p.id}:{m}", label=m, provider=p.label, local=True)
        for p, m in served
        if model_defaults.EMBEDDING_NAME.search(m)
    ]
    return out


@router.get("/projects/{project_id}/chat-models", response_model=list[ModelOption])
async def chat_models(
    project_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> list[ModelOption]:
    """The chat models set up to answer in this project (judges, simulated users, AI blocks): the organisation's own
    models among them, and none it does not allow (Settings > Models)."""
    settings = (await ProjectRepo(session).require(project_id)).settings or {}
    default = (settings.get("default_model") or {}).get("model")
    overlay, lists = await org_models.load_for_project(session, project_id)
    registry = overlay.registry(None) if overlay.models else None
    return await ready_chat_models(
        request, project_id, settings, registry, configured=[default] if default else [], lists=lists
    )


@router.get("/projects/{project_id}/embedding-models", response_model=list[ModelOption])
async def embedding_models(
    project_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> list[ModelOption]:
    """The embedding models a knowledge base can use here (chat models cannot embed, so they are left out)."""
    settings = (await ProjectRepo(session).require(project_id)).settings or {}
    return await ready_embedding_models(request, project_id, settings)


# ---------------------------------------------------------------------------------------------- model health ----
# "Can this model answer here?", for the project's model on Home and in Settings > Models, and for a model block. A
# hosted model is ready when its provider's key is set (no call is made: a call costs money); a model in your own
# cloud account when it has credentials and a region; a local or OpenAI-compatible server when it answers its model
# list. Only that list is asked, never a completion: a local server busy with queued requests still answers it, and
# a slow answer is not a failure. Answers are kept a short while, so pages that ask often do not ask the server.

HealthStatus = Literal["ready", "no_key", "unreachable", "unknown", "not_set"]
HEALTH_TTL_S = 30.0
HEALTH_LIST_TIMEOUT_S = 5.0
_health: dict[tuple[str, ...], tuple[float, ModelHealth]] = {}


class ModelHealth(BaseModel):
    model: str | None = Field(default=None, description="provider:model; None when the project has no model yet")
    status: HealthStatus
    detail: str = Field(description="why, in a sentence: the key looked for, the server asked, what it said")
    provider: str | None = Field(default=None, description="the provider's name, e.g. LM Studio (local)")
    local: bool = False
    base_url: str | None = Field(default=None, description="the server asked (local and OpenAI-compatible models)")


class ModelTestIn(BaseModel):
    model: str = Field(pattern=r"^[a-z0-9_\-]+:.+$", max_length=300)
    base_url: str | None = Field(None, max_length=500)
    api_key: dict[str, str] | None = Field(None, description='{"$secret": NAME}: the key the block names')


async def model_health(
    request: Request,
    project_id: str,
    model: str | None,
    base_url: str | None = None,
    own_key: bool = False,
) -> ModelHealth:
    """Whether `model` can answer in this project now (see above). `base_url`: the provider's own address or the one
    saved with the project's model, where its stored key may go. `own_key`: the block names a key of its own."""
    if not model:
        return ModelHealth(status="not_set", detail=said("model.notSet"))
    p = default_registry().provider(model.partition(":")[0])
    if p is None:
        return ModelHealth(
            model=model, status="unknown", detail=said("model.unknownProvider", provider=model.partition(":")[0])
        )
    out = ModelHealth(model=model, status="unknown", detail="", provider=p.label, local=p.local)
    installed = next((x for x in installed_providers() if x.id == p.id), p)
    if not installed.installed:
        return out.model_copy(update={"detail": said("model.notInstalled", provider=p.label, package=p.package)})
    if getattr(request.app.state, "demo_models", False):
        return out.model_copy(update={"status": "ready", "detail": said("model.demo")})
    secrets = request.app.state.projects.secrets.get(project_id, {})
    hosted = request.app.state.settings.edition == "hosted"
    if cloudmodels.cloud_of(model):
        problem = cloudmodels.credentials_problem(model, secrets, hosted=hosted)
        problem = problem or cloudmodels.region_problem(model, {})
        detail = problem or said("model.cloudReady")
        return out.model_copy(update={"status": "no_key" if problem else "ready", "detail": detail})
    if p.key_env and not (p.local or p.base_url_required):
        if own_key or _has_key(p, secrets):
            detail = said("model.ownKey") if own_key else said("model.keySet", name=p.key_env)
            return out.model_copy(update={"status": "ready", "detail": detail})
        detail = said("model.noKey", name=p.key_env)
        return out.model_copy(update={"status": "no_key", "detail": detail})
    base = (base_url or "").strip() or installed.base_url
    if not base:
        return out.model_copy(update={"status": "unknown", "detail": said("model.needsUrl", provider=p.label)})
    name = p.optional_key_env or (setup.COMPATIBLE_KEY if p.base_url_required else None)
    key = (secrets.get(name) or os.environ.get(name)) if name else None
    cache = (project_id, model, base, hashlib.sha256((key or "").encode()).hexdigest()[:12])
    now = time.monotonic()
    if (hit := _health.get(cache)) and now - hit[0] < HEALTH_TTL_S:
        return hit[1]
    found = await list_server_models(request, installed, base, key, timeout=HEALTH_LIST_TIMEOUT_S)
    wanted = model.partition(":")[2]
    if not found.ok:
        status, detail = "unreachable", said("model.noAnswer", url=base, error=found.error)
    elif found.models and wanted not in found.models:
        listed = ", ".join(found.models[:5]) + ("…" if len(found.models) > 5 else "")
        status, detail = "unknown", said("model.notListed", model=wanted, listed=listed)
    else:
        status, detail = "ready", said("model.answers", url=base)
    result = out.model_copy(update={"status": status, "base_url": base, "detail": detail})
    _health[cache] = (now, result)
    while len(_health) > 500:  # projects by models asked: bounded
        _health.pop(next(iter(_health)))
    return result


@router.get("/projects/{project_id}/model-health", response_model=ModelHealth)
async def project_model_health(
    project_id: str,
    request: Request,
    model: str | None = Query(None, max_length=300, description="another model than the project's"),
    session: AsyncSession = Depends(get_session),
) -> ModelHealth:
    """Whether the project's model (or `model`, at its provider's own address or the project model's) can answer
    here now: ready, no_key, unreachable, unknown or not_set. A block's own address is tried with Test connection."""
    project = await ProjectRepo(session).require(project_id)
    default = (project.settings or {}).get("default_model") or {}
    model = model or default.get("model")
    same = model == default.get("model") or str(model).partition(":")[0] == str(default.get("model")).partition(":")[0]
    return await model_health(request, project_id, model, default.get("base_url") if same else None)


@router.post("/projects/{project_id}/model-health/test", response_model=setup.TestOut)
async def test_model_block(
    project_id: str,
    body: ModelTestIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> setup.TestOut:
    """Test connection on a model block: one short message with the block's model, address and key (a project
    secret it names), as a run would send it. Nothing is saved. A slow answer from a busy local server is reported
    as such, not as a failure."""
    await ProjectRepo(session).require(project_id)
    await setup.before_test(request, project_id, user.id, body.model, session)
    projects = request.app.state.projects
    secrets = projects.secrets.get(project_id, {})
    config: dict[str, Any] = {k: v for k, v in {"base_url": body.base_url, "api_key": body.api_key}.items() if v}
    resources = projects.adapter.new_resources(secrets=secrets, resources_class=projects.resources_class)
    try:
        reply = await asyncio.wait_for(
            request.app.state.models.complete(
                resources, body.model, "You are a connection test.", "Reply with: OK", config=config
            ),
            setup.TEST_TIMEOUT_S,
        )
    except TimeoutError:
        return setup.TestOut(ok=False, error=f"no answer within {setup.TEST_TIMEOUT_S} s: a busy local server may "
                             "still be working through its queue (runs wait for it)")  # fmt: skip
    except Exception as exc:  # noqa: BLE001 - any provider error is the answer to "does this work?"
        hidden = [v for v in secrets.values() if len(v) >= 6]
        return setup.TestOut(ok=False, error=redact(outbound_errors.describe(exc, "model test"), hidden)[:300])
    return setup.TestOut(ok=True, reply=reply[:200])


# ------------------------------------------------------------------------------- follow the project's model ----
class UsedProjectModel(BaseModel):
    workflows: int = Field(description="workflows changed (each saved as an edit: a new draft version)")
    blocks: int = Field(description="model blocks that now follow the project's model")
    version: int | None = Field(default=None, description="the workflow's new draft version (one workflow)")


def _workflows(request: Request, session: AsyncSession) -> WorkflowService:
    return WorkflowService(session, request.app.state.settings, request.app.state.projects.registry)


@router.post("/workflows/{wf_id}/use-project-model", response_model=UsedProjectModel)
async def workflow_uses_project_model(
    wf_id: str, request: Request, version: int = Depends(if_match), session: AsyncSession = Depends(get_session)
) -> UsedProjectModel:
    """Every model block of this workflow follows the project's model (Settings > Models) from now on."""
    view, blocks = await _workflows(request, session).use_project_model(wf_id, version)
    return UsedProjectModel(workflows=int(blocks > 0), blocks=blocks, version=view.row.version)


@router.post("/projects/{project_id}/use-project-model", response_model=UsedProjectModel)
async def project_uses_project_model(
    project_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> UsedProjectModel:
    """Every model block of every workflow of the project follows the project's model from now on (offered when the
    project's model changes). Each workflow is saved as an edit; one edited meanwhile is retried at its new version."""
    svc = _workflows(request, session)
    workflows = blocks = 0
    cursor: str | None = None
    while True:
        ids = [row.id for row in await svc.list(project_id, 200, cursor)]  # saving expires the rows: ids first
        for wf_id in ids:
            try:
                _, changed = await svc.use_project_model(wf_id)
            except Conflict:  # edited at that moment: once more, at the version it has now
                await session.rollback()
                _, changed = await svc.use_project_model(wf_id)
            workflows, blocks = workflows + int(changed > 0), blocks + changed
        if len(ids) < 200:
            return UsedProjectModel(workflows=workflows, blocks=blocks)
        cursor = ids[-1]
