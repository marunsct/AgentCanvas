"""The canvas blocks of business connectors, framework-neutral: what the runtime, the validator, the system record and
the export all read from a block's settings.

* `connector.app` (a resource) gives an agent some of a connector's actions as tools, one per action, named
  `<block>_<action>`. Each tool runs `run_action`. Write actions ask a person first by default (`approval: writes`):
  `approval_names` lists the tools an agent must pause before, which the runtime adds to the agent's own list.
* `connector.action` (a step) runs one action with templated fields (`arguments`), a value per field.

`run_action` is the one seam to the connector framework (`connectors.execute`). A `connector.action` step that
changes something runs it through the flow-action provider `connector` (`ConnectorAction`, registered here with the
flow steps that act, adapters/langchain/actions.py): test runs preview it, a retried run does not repeat it, it counts
towards the run's cap of actions, the kill switch stops it and each one is audited, as for Send email. A step that
only reads runs as before. Any app's "Add row" (a spreadsheet, a base) is an action of its connector, the same way.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agentcanvas.adapters.langchain import actions as acts
from agentcanvas.connectors import own
from agentcanvas.connectors.manifest import Action, Manifest, builtin

APP = "connector.app"
STEP = "connector.action"
TYPES = (APP, STEP)
IDENTITIES = ("starter", "service", "auto")  # what each means: `connectors.whose`


def manifest_of(connector_id: Any) -> Manifest | None:
    """The manifest of a block's connector: a built-in one, or one of its own that the organisation being worked for
    has switched on (named with `own.using`). None: no such connector here; `own.why_not` says why."""
    if not isinstance(connector_id, str):
        return None
    return builtin().get(connector_id) or own.find(connector_id)


def tool_name(block: str, action: str) -> str:
    """The name the model sees for a `connector.app` block's action (block names are identifiers, so is this)."""
    return f"{block}_{action}"


def identity_of(config: dict[str, Any]) -> str:
    who = config.get("identity", "starter")
    return who if who in IDENTITIES else "starter"


def unattended_problem(config: dict[str, Any], service: str | None) -> str | None:
    """Why a block's identity cannot work in a run no person starts (a schedule, a trigger), or None: `starter`
    (nobody started it), `missing` or `reconnect` (the organisation's service connection). `service`: that
    connection's state there (None: there is none)."""
    if identity_of(config) == "starter":
        return "starter"
    if service == "active":
        return None
    return "reconnect" if service else "missing"


def connection_of(config: dict[str, Any]) -> str | None:
    """The organisation's service connection a block (or app trigger) names; None: the default one."""
    name = config.get("connection")
    return name if isinstance(name, str) and name else None


def chosen(config: dict[str, Any], manifest: Manifest | None = None) -> list[Action]:
    """The actions a `connector.app` block offers: those it lists (in the manifest's order), or every action but
    those offered only by name (`opt_in`: added since, and they change something)."""
    m = manifest or manifest_of(config.get("connector"))
    if m is None:
        return []
    wanted = config.get("actions") or []
    return [a for a in m.actions if (a.name in wanted if wanted else not a.opt_in)]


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
    connection: str | None = None  # the service connection it uses, by name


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
            connection=connection_of(config),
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


async def run_action(
    connector: str, action: str, args: dict[str, Any], identity: str = "starter", connection: str | None = None
) -> dict[str, Any]:
    """Run one connector action for whoever the current run acts for (the seam to the connector framework)."""
    from agentcanvas import connectors

    # named only when the block names one: what stands in for `execute` in tests and extensions need not know of it
    which: dict[str, Any] = {"connection": connection} if connection else {}
    return await connectors.execute(connector, action, args, identity, **which)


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


def writes(config: dict[str, Any]) -> bool:
    """Whether a `connector.action` step changes something in its app (an action it cannot find counts as one)."""
    m = manifest_of(config.get("connector"))
    act = m.action(str(config.get("action"))) if m else None
    return act is None or act.effect == "write"


class ConnectorAction(acts.ActionProvider):
    """One action of a business app, as a flow action (the step renders and checks its fields first). Its output is
    the app's answer (`result`)."""

    kind, label = "connector", "Do something in an app"
    answers = ("result",)

    def prepare(self, config: dict[str, Any], state: Any, ctx: acts.ActionContext) -> acts.Prepared:
        m = manifest_of(config.get("connector"))
        act = m.action(str(config.get("action"))) if m else None
        if m is None:
            raise acts.ActionError(f"'{ctx.name}': {own.why_not(config.get('connector'))}")
        if act is None:
            raise acts.ActionError(f"'{ctx.name}': this server has no app action '{config.get('connector')}."
                                   f"{config.get('action')}'")  # fmt: skip
        args = dict(config.get("args") or {})
        title = act.title[:1].lower() + act.title[1:]
        name = connection_of(config) if identity_of(config) != "starter" else None
        named = {"connection": name} if name else {}
        return acts.Prepared(
            params={"connector": m.id, "action": act.name, "args": args, "identity": identity_of(config), **named},
            shown=acts.shown({"app": m.title, "action": act.title, "fields": args, **named}),
            summary=f"{title} in {m.title}",
        )

    def preview(self, prepared: acts.Prepared, connection: acts.Connection | None) -> dict[str, Any]:
        return {"fields": prepared.shown["fields"]}

    async def send(
        self, prepared: acts.Prepared, connection: acts.Connection | None, ctx: acts.ActionContext
    ) -> dict[str, Any]:
        from agentcanvas.connectors.executor import ConnectorError
        from agentcanvas.errors import DomainError

        p = prepared.params
        try:
            result = await run_action(
                p["connector"],
                p["action"],
                p["args"],
                p["identity"],
                *([p["connection"]] if p.get("connection") else []),
            )
        except ConnectorError as exc:  # the app answered: a refusal (4xx) took nothing; else it is not known
            status = exc.provider_status
            raise acts.ActionError(str(exc), sent=False if status and 400 <= status < 500 else None) from None
        except DomainError as exc:  # not switched on, no connection, a field it refused, too many calls: nothing sent
            raise acts.ActionError(str(exc), sent=False) from None
        return {"result": result}


if ConnectorAction.kind not in acts.PROVIDERS:
    acts.register(ConnectorAction())
