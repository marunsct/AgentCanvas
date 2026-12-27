"""Which model a project uses for what (Settings > Models): one rule, written down, used everywhere.

A block or evaluator that names its model uses it. Otherwise the project's default for that purpose, then the
project's model (first-run setup), else nothing, with a sentence saying what to choose. Purposes:

- `chat`: model blocks and the Playground (the project's model);
- `judge`: LLM-as-judge and pairwise evaluators;
- `simulated_user`: the user a multi-turn experiment simulates;
- `embedding`: knowledge bases (the server's built-in offline embedding when nothing is chosen).

A default is applied when something is saved without a model (an evaluator, an experiment, a knowledge base), so
results say which model produced them and changing the default later does not change them. The Copilot has its own
setting (`copilot/settings.py`), which follows the same order with the workflow's own models in between.

**Where the call goes.** A judge, a simulated user, a red team's attacker, a reranker and the model that writes
examples are saved as a model id alone. The project's model may be on a server of the project's own (a base URL and a
key, saved together in Settings > Models), so every call made with such an id, outside a workflow's blocks, asks
`endpoint` first: a model of the same provider as the project's goes to the project's address with the project's key,
any other to its provider's own. Neither the key nor the address is ever used for another provider's model.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from agentcanvas.db.models import Project
from agentcanvas.registry import Registry, default_registry

Purpose = Literal["chat", "judge", "simulated_user", "embedding"]
PURPOSES: dict[str, str] = {
    "chat": "model blocks and the Playground",
    "judge": "judge evaluators",
    "simulated_user": "simulated users in experiments",
    "embedding": "knowledge bases",
}
KEY = "model_defaults"  # in the project's settings: {purpose: "provider:model"}
BUILTIN_EMBEDDING = "builtin"
# hosted embedding models offered when their provider's key is set (the catalogue lists chat models only)
HOSTED_EMBEDDINGS: dict[str, str] = {
    "openai:text-embedding-3-small": "text-embedding-3-small",
    "openai:text-embedding-3-large": "text-embedding-3-large",
    "mistralai:mistral-embed": "Mistral Embed",
    "google_genai:models/gemini-embedding-001": "Gemini Embedding",
}
# a local server's model that embeds, by its name (servers do not say which of their models are embedding models):
# nomic-embed-text, mxbai-embed-large, text-embedding-nomic-embed-text-v1.5, bge-m3, all-minilm, e5-large, gte-base
EMBEDDING_NAME = re.compile(r"embed|bge|minilm|(^|[/_:-])(multilingual-)?e5[-_]|(^|[/_:-])gte[-_]", re.IGNORECASE)


class Resolved(BaseModel):
    purpose: str
    model: str | None = Field(description="provider:model, or null when nothing is chosen")
    origin: str = Field(description="where the choice comes from, in the person's words")
    problem: str | None = Field(None, description="what to choose when there is no model")


def stored(project_settings: dict[str, Any] | None) -> dict[str, str]:
    raw = (project_settings or {}).get(KEY) or {}
    return {k: v for k, v in raw.items() if k in PURPOSES and isinstance(v, str) and v}


def resolve(project_settings: dict[str, Any] | None, purpose: str) -> Resolved:
    own = stored(project_settings).get(purpose)
    if own and purpose != "chat":
        return Resolved(
            purpose=purpose, model=own, origin=f"the project's default for {PURPOSES[purpose]}", problem=None
        )
    if purpose == "embedding":
        return Resolved(
            purpose=purpose, model=BUILTIN_EMBEDDING, origin="the server's built-in embedding (offline)", problem=None
        )
    project_model = ((project_settings or {}).get("default_model") or {}).get("model")
    if project_model:
        return Resolved(
            purpose=purpose, model=project_model, origin="the project's model (Settings > Models)", problem=None
        )
    what = "a model for the project" if purpose == "chat" else f"a model for {PURPOSES[purpose]}"
    return Resolved(purpose=purpose, model=None, origin="none", problem=f"choose {what} in Settings > Models")


def require(project_settings: dict[str, Any] | None, purpose: str) -> str:
    """The model for `purpose`, or InvalidInput saying what to choose."""
    from agentcanvas.errors import InvalidInput

    r = resolve(project_settings, purpose)
    if r.model is None:
        raise InvalidInput(f"no model was given and the project has none for {PURPOSES[purpose]}: {r.problem}")
    return r.model


def endpoint_of(project_settings: dict[str, Any] | None, model: str) -> dict[str, Any]:
    """The address and key (`base_url`, `api_key`: a secret's name) `model` is called with, given by its id alone: the
    project's when it is of the same provider as the project's model, else none (its provider's own)."""
    default = (project_settings or {}).get("default_model") or {}
    if str(default.get("model", "")).partition(":")[0] != model.partition(":")[0]:
        return {}
    return {k: v for k, v in default.items() if k in ("base_url", "api_key") and v}


async def endpoint(db: Any, project_id: str | None, model: str) -> dict[str, Any]:
    """`endpoint_of` with the project's settings as they are now."""
    if db is None or not project_id:
        return {}
    async with db.sessionmaker() as s:
        return endpoint_of(await s.scalar(select(Project.settings).where(Project.id == project_id)), model)


def problem(project_settings: dict[str, Any] | None, model: str, registry: Registry | None = None) -> str | None:
    """Why `model`, given by its id alone, cannot be called in the project; None: it can."""
    registry = registry or default_registry()
    if registry.usable_model(model):
        return None
    if not registry.known_model(model):
        return f"'{model}' is not a catalog model or a known provider's model"
    if endpoint_of(project_settings, model).get("base_url"):
        return None
    p = registry.provider(model.partition(":")[0])
    return (
        f"'{model}' needs its server's address: make a model of '{p.label if p else model}' the project's model, with "
        "its base URL, in Settings > Models"
    )
