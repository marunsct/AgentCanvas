"""The organisation's approved models and connectors (AIQ-01): two lists an admin keeps in Settings > Policies.

- **Models**: `provider:model` names (`anthropic:claude-sonnet-5-5`), or a prefix ending in `*` (`anthropic:*`,
  `openai:gpt-5*`). Every model a workflow may call counts: each AI model block's model, its backup models and the
  models it may pick the cheapest of.
- **Connectors**: app connectors (MCP servers) and business connectors, by the gallery's or the connector's id
  (`github`, `slack`), or by the host an app connector's address names (`mcp.example.com`, `*.example.com`). A local
  (stdio) app connector is approved only by the id of the gallery entry it starts.

An empty list approves everything of its kind (today's behaviour). The editor shows what is not on a list (E098 for
models, E099 for connectors), publishing refuses it, and every run start checks it (services/policy_gate.py), as
`mode` says: `block` refuses the run, `warn` lets it go on and notes it (W098, W099 in the editor).

The lists live in the organisation's settings (`Organization.settings["run_policy"]`).
"""

from __future__ import annotations

import fnmatch
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError

from agentcanvas.ir.models import Workflow
from agentcanvas.registry import gallery_connector, load_gallery
from agentcanvas.validation.engine import Diagnostic

KEY = "run_policy"
MODEL_NOT_ALLOWED, CONNECTOR_NOT_APPROVED = "E098", "E099"
CODES = {MODEL_NOT_ALLOWED, CONNECTOR_NOT_APPROVED, "W098", "W099"}
MAX_ENTRIES = 200


class AllowLists(BaseModel):
    """What the organisation approves; an empty list approves everything of its kind."""

    models: list[str] = Field(default_factory=list, max_length=MAX_ENTRIES)
    connectors: list[str] = Field(default_factory=list, max_length=MAX_ENTRIES)
    mode: Literal["warn", "block"] = "block"

    @property
    def empty(self) -> bool:
        return not self.models and not self.connectors


def of(org_settings: dict[str, Any] | None) -> AllowLists:
    """The lists an organisation's settings hold (none: everything approved). A damaged value approves nothing less
    than before: it reads as empty, never as a crash at every run start."""
    raw = (org_settings or {}).get(KEY)
    if not isinstance(raw, dict):
        return AllowLists()
    try:
        return AllowLists.model_validate(raw)
    except ValidationError:
        return AllowLists()


def model_allowed(model: str, patterns: list[str]) -> bool:
    """Whether `model` is on the list (exact, or a prefix ending in `*`); an empty list allows every model."""
    if not patterns:
        return True
    model = model.strip().lower()
    for pattern in patterns:
        p = pattern.strip().lower()
        if (p.endswith("*") and model.startswith(p[:-1])) or model == p:
            return True
    return False


def _host(url: Any) -> str:
    try:
        return (urlsplit(str(url)).hostname or "").lower()
    except ValueError:
        return ""


def connector_names(config: dict[str, Any]) -> set[str]:
    """What an app connector (MCP server) block is known by: the gallery entry it is (an address or a command the
    gallery lists) and the host of its address."""
    names: set[str] = set()
    if config.get("transport", "http") == "stdio":
        entry = gallery_connector(config)
        if entry is not None:
            names.add(str(entry["id"]).lower())
        return names
    host = _host(config.get("url"))
    if host:
        names.add(host)
        for c in load_gallery()["connectors"]:
            if c["config"].get("transport") != "stdio" and _host(c["config"].get("url")) == host:
                names.add(str(c["id"]).lower())
    return names


def connector_approved(names: set[str], entries: list[str]) -> bool:
    """Whether one of a connector's `names` is on the list (ids and hosts exactly, `*.example.com` for subdomains);
    an empty list approves every connector."""
    if not entries:
        return True
    for entry in entries:
        e = entry.strip().lower()
        for n in names:
            if n == e or (e.startswith("*.") and fnmatch.fnmatchcase(n, e)):
                return True
    return False


def _models(config: dict[str, Any]) -> list[tuple[str, str]]:
    """(the setting, the model) of every model a model block may call."""
    out = [("config.model", str(config["model"]))] if config.get("model") else []
    for key in ("fallbacks", "cheapest_of"):
        found = config.get(key)
        if isinstance(found, list):
            out += [(f"config.{key}", str(m)) for m in found if m]
    return out


def check_lists(wf: Workflow, lists: AllowLists, *, anchor: str | None = None, path: str = "") -> list[Diagnostic]:
    """A diagnostic for every model and connector the lists do not approve, subgraphs included (they point at the
    subgraph step and name the inner block "outer/inner")."""
    if lists.empty:
        return []
    severity: Literal["error", "warning"] = "error" if lists.mode == "block" else "warning"
    prefix = "E" if severity == "error" else "W"
    out: list[Diagnostic] = []
    for r in wf.resources:
        name = path + r.name
        if r.type.startswith("model.") and lists.models:
            for setting, model in _models(r.config):
                if not model_allowed(model, lists.models):
                    out.append(Diagnostic(
                        code=prefix + MODEL_NOT_ALLOWED[1:], severity=severity, node_id=anchor or r.id,
                        path=setting if anchor is None else None,
                        message=f"'{name}' uses the model '{model}', which is not one of the organisation's "
                        "approved models",
                        hint="pick an approved model, or ask an admin to add it in Settings > Policies",
                    ))  # fmt: skip
        elif r.type == "mcp.server" and lists.connectors:
            if not connector_approved(connector_names(r.config), lists.connectors):
                what = r.config.get("url") or r.config.get("command") or "its program"
                out.append(Diagnostic(
                    code=prefix + CONNECTOR_NOT_APPROVED[1:], severity=severity, node_id=anchor or r.id,
                    message=f"'{name}' connects to {what}, which is not on the organisation's approved connectors",
                    hint="use an approved connector, or ask an admin to add it in Settings > Policies",
                ))  # fmt: skip
    for n in wf.nodes:
        if n.type != "core.subgraph" or n.disabled:
            continue
        try:
            inner = wf.subworkflow(n)
        except ValidationError:  # reported by the subgraph rule (E018)
            continue
        out += check_lists(inner, lists, anchor=anchor or n.id, path=f"{path}{n.name}/")
    return out
