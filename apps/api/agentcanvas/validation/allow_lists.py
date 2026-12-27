"""The organisation's approved models and connectors (AIQ-01): two lists an admin keeps in Settings > Policies.

- **Models**: `provider:model` names (`anthropic:claude-sonnet-5-5`), or a prefix ending in `*` (`anthropic:*`,
  `openai:gpt-5*`). Every model a workflow may call counts: each AI model block's model, its backup models and the
  models it may pick the cheapest of.
- **Connectors**: app connectors (MCP servers) and business connectors, by the gallery's or the connector's id
  (`github`, `slack`), or by the host an app connector's address names (`mcp.example.com`, `*.example.com`). A local
  (stdio) app connector is approved only by the id of the gallery entry it starts.

- **Blocked models**: refused even when the models list approves them (a prefix such as `openai:*` with one
  exception), or when no models list is kept. Same patterns.
- **Python packages**: what a project's requirements.txt may install into the sandbox when the server approves
  packages one by one (AGENTCANVAS_SANDBOX_DEPENDENCIES=allowlist, `sandbox.deps`). Empty approves none.

Settings > Models (the organisation's model registry, services/org_models.py) approves and blocks one model at a
time: it edits these same lists, so there is one list of approved models, whichever page changed it.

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
Severity = Literal["error", "warning"]


class AllowLists(BaseModel):
    """What the organisation approves; an empty list approves everything of its kind."""

    models: list[str] = Field(default_factory=list, max_length=MAX_ENTRIES)
    connectors: list[str] = Field(default_factory=list, max_length=MAX_ENTRIES)
    blocked: list[str] = Field(default_factory=list, max_length=MAX_ENTRIES)  # models refused whatever else says
    mode: Literal["warn", "block"] = "block"
    # Python packages a project may install into the sandbox when the server allows only approved ones
    # (AGENTCANVAS_SANDBOX_DEPENDENCIES=allowlist; `sandbox.deps`): `name` or `name==version`. Unlike the other
    # lists, empty approves nothing, and `mode` does not apply: a package not on it is never installed
    python_packages: list[str] = Field(default_factory=list, max_length=MAX_ENTRIES)

    @property
    def empty(self) -> bool:
        return not self.models and not self.connectors and not self.blocked and not self.python_packages

    def model_refusal(self, model: str) -> str | None:
        """Why the organisation does not allow `model` (blocked, or not on its approved list); None when it does."""
        if self.blocked and _matches(model, self.blocked):
            return f"the organisation blocks the model '{model}'"
        if not model_allowed(model, self.models):
            return f"the model '{model}' is not one of the organisation's approved models"
        return None

    def refuses(self, model: str) -> str | None:
        """`model_refusal` when the lists refuse (mode `block`), else None: what Copilot, judges and Test connection
        check before they call a model."""
        return self.model_refusal(model) if self.mode == "block" else None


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
    return not patterns or _matches(model, patterns)


def matching(model: str, patterns: list[str]) -> str | None:
    """The first entry of `patterns` naming `model` (exact, or a prefix ending in `*`); None: none."""
    model = model.strip().lower()
    for pattern in patterns:
        p = pattern.strip().lower()
        if (p.endswith("*") and model.startswith(p[:-1])) or model == p:
            return pattern
    return None


def _matches(model: str, patterns: list[str]) -> bool:
    return matching(model, patterns) is not None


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


def app_approved(connector_id: Any, lists: AllowLists) -> bool:
    """Whether the lists approve this business app, known by its connector's id."""
    return connector_approved({str(connector_id or "").strip().lower()}, lists.connectors)


def _app(config: dict[str, Any], lists: AllowLists, name: str, severity: Severity) -> Diagnostic | None:
    """What is wrong with a business app's block (`connector.app`, `connector.action`); one that names no app yet is
    the connector rules' to report."""
    if not config.get("connector") or app_approved(config["connector"], lists):
        return None
    return Diagnostic(
        code=("E" if severity == "error" else "W") + CONNECTOR_NOT_APPROVED[1:], severity=severity,
        message=f"'{name}' uses the app '{config['connector']}', which is not on the organisation's approved "
        "connectors",
        hint="use an approved connector, or ask an admin to add it in Settings > Policies",
    )  # fmt: skip


def check_lists(wf: Workflow, lists: AllowLists, *, anchor: str | None = None, path: str = "") -> list[Diagnostic]:
    """A diagnostic for every model and connector the lists do not approve, subgraphs included (they point at the
    subgraph step and name the inner block "outer/inner")."""
    if lists.empty:
        return []
    severity: Severity = "error" if lists.mode == "block" else "warning"
    prefix = "E" if severity == "error" else "W"
    out: list[Diagnostic] = []
    for r in wf.resources:
        name = path + r.name
        if r.type.startswith("model.") and (lists.models or lists.blocked):
            for setting, model in _models(r.config):
                if lists.blocked and _matches(model, lists.blocked):
                    out.append(Diagnostic(
                        code=prefix + MODEL_NOT_ALLOWED[1:], severity=severity, node_id=anchor or r.id,
                        path=setting if anchor is None else None,
                        message=f"'{name}' uses the model '{model}', which the organisation blocks",
                        hint="pick another model; Settings > Models says which the organisation approves",
                    ))  # fmt: skip
                elif not model_allowed(model, lists.models):
                    out.append(Diagnostic(
                        code=prefix + MODEL_NOT_ALLOWED[1:], severity=severity, node_id=anchor or r.id,
                        path=setting if anchor is None else None,
                        message=f"'{name}' uses the model '{model}', which is not one of the organisation's "
                        "approved models",
                        hint="pick an approved model, or ask an admin to approve it in Settings > Models",
                    ))  # fmt: skip
        elif r.type == "mcp.server" and lists.connectors:
            if not connector_approved(connector_names(r.config), lists.connectors):
                what = r.config.get("url") or r.config.get("command") or "its program"
                out.append(Diagnostic(
                    code=prefix + CONNECTOR_NOT_APPROVED[1:], severity=severity, node_id=anchor or r.id,
                    message=f"'{name}' connects to {what}, which is not on the organisation's approved connectors",
                    hint="use an approved connector, or ask an admin to add it in Settings > Policies",
                ))  # fmt: skip
        elif r.type == "connector.app" and (d := _app(r.config, lists, path + r.name, severity)) is not None:
            out.append(d.model_copy(update={"node_id": anchor or r.id}))
    for n in wf.nodes:
        if n.disabled:
            continue
        if n.type == "connector.action" and (d := _app(n.config, lists, path + n.name, severity)) is not None:
            out.append(d.model_copy(update={"node_id": anchor or n.id}))
        if n.type != "core.subgraph":
            continue
        try:
            inner = wf.subworkflow(n)
        except ValidationError:  # reported by the subgraph rule (E018)
            continue
        out += check_lists(inner, lists, anchor=anchor or n.id, path=f"{path}{n.name}/")
    return out
