"""The canvas blocks of business connectors, framework-neutral: what the runtime, the validator, the system record and
the export all read from a block's settings.

* `connector.app` (a resource) gives an agent some of a connector's actions as tools, one per action, named
  `<block>_<action>`. Each tool runs `run_action`. Write actions ask a person first by default (`approval: writes`):
  `approval_names` lists the tools an agent must pause before, which the runtime adds to the agent's own list.
* `connector.action` (a step) runs one action with templated fields (`arguments`), a value per field.

`run_action` is the one seam to the connector framework (`connectors.execute`): a flow-action registry can call it as
its provider for connector actions without these blocks changing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agentcanvas.connectors.manifest import Action, Manifest, builtin

APP = "connector.app"
STEP = "connector.action"
TYPES = (APP, STEP)
IDENTITIES = ("starter", "service")


def manifest_of(connector_id: Any) -> Manifest | None:
    """The built-in manifest of a block's connector (None: no such connector, or an organisation's own, which only
    the running server knows)."""
    return builtin().get(connector_id) if isinstance(connector_id, str) else None


def tool_name(block: str, action: str) -> str:
    """The name the model sees for a `connector.app` block's action (block names are identifiers, so is this)."""
    return f"{block}_{action}"


def identity_of(config: dict[str, Any]) -> str:
    who = config.get("identity", "starter")
    return who if who in IDENTITIES else "starter"


def chosen(config: dict[str, Any], manifest: Manifest | None = None) -> list[Action]:
    """The actions a `connector.app` block offers: those it lists (in the manifest's order), or every action."""
    m = manifest or manifest_of(config.get("connector"))
    if m is None:
        return []
    wanted = config.get("actions") or []
    return [a for a in m.actions if not wanted or a.name in wanted]


def unknown_actions(config: dict[str, Any], manifest: Manifest) -> list[str]:
    names = {a.name for a in manifest.actions}
    return [str(a) for a in config.get("actions") or [] if a not in names]


def needs_approval(config: dict[str, Any], action: Action) -> bool:
    """Whether an agent pauses for a person before this action: every write by default (`approval: writes`)."""
    policy = config.get("approval", "writes")
    if policy == "none":
        return False
    return policy == "all" or action.effect == "write"


@dataclass(frozen=True)
class ToolSpec:
    """One action of a `connector.app` block, as a tool."""

    name: str
    description: str
    schema: dict[str, Any]
    connector: str
    action: str
    effect: str
    identity: str
    needs_approval: bool


def tool_specs(block: str, config: dict[str, Any], manifest: Manifest | None = None) -> list[ToolSpec]:
    m = manifest or manifest_of(config.get("connector"))
    if m is None:
        return []
    who = identity_of(config)
    return [
        ToolSpec(
            name=tool_name(block, a.name),
            description=f"{m.title}: {a.title}. {a.description}"
            + (" It changes something in the app." if a.effect == "write" else ""),
            schema=a.input_schema or {"type": "object", "properties": {}},
            connector=m.id,
            action=a.name,
            effect=a.effect,
            identity=who,
            needs_approval=needs_approval(config, a),
        )
        for a in chosen(config, m)
    ]


def approval_names(block: str, config: dict[str, Any]) -> list[str]:
    """The tools of a `connector.app` block an agent must ask a person before calling."""
    return [s.name for s in tool_specs(block, config) if s.needs_approval]


def write_tools(block: str, config: dict[str, Any]) -> list[str]:
    """The tools of a `connector.app` block that change something in the app."""
    return [s.name for s in tool_specs(block, config) if s.effect == "write"]


def approvals(approve_tools: list[str] | None, wired: list[tuple[str, str, dict[str, Any]]]) -> list[str]:
    """An agent's own list of tools that need approval, with the `connector.app` tools that need it by default.
    `wired`: (type, name, config) of what is plugged into its tools input."""
    out = [t for t in approve_tools or [] if isinstance(t, str)]
    for type_, name, config in wired:
        if type_ == APP:
            out += [t for t in approval_names(name, config) if t not in out]
    return out


async def run_action(connector: str, action: str, args: dict[str, Any], identity: str = "starter") -> dict[str, Any]:
    """Run one connector action for whoever the current run acts for (the seam to the connector framework)."""
    from agentcanvas import connectors

    return await connectors.execute(connector, action, args, identity)


def coerce(schema: dict[str, Any] | None, rendered: dict[str, str]) -> dict[str, Any]:
    """A step's rendered fields as the action takes them: a field the schema types as a number, a yes/no, a list or an
    object is read as JSON when it parses as one; an empty field is left out (an optional field not filled in)."""
    props = (schema or {}).get("properties") or {}
    out: dict[str, Any] = {}
    for key, text in rendered.items():
        if text == "":
            continue
        want = (props.get(key) or {}).get("type") if isinstance(props.get(key), dict) else None
        types = set(want) if isinstance(want, list) else {want}
        if types & {"integer", "number", "boolean", "array", "object"} and "string" not in types:
            try:
                out[key] = json.loads(text)
                continue
            except ValueError:
                pass  # left as text: the action's own check says what it wanted
        out[key] = text
    return out


def result_text(result: Any, limit: int = 20_000) -> str:
    """An action's result as a tool answer for a model (JSON, cut to `limit` characters)."""
    text = json.dumps(result, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + "…"
