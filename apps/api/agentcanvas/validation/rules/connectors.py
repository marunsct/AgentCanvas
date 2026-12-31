"""Business app blocks (`connector.app`, `connector.action`): the app and actions they name exist, a step fills in what
its action needs, and an app block is plugged into something that uses it.

* E060 error — the block names an app this server does not have, or a connector of the organisation's own that is
  switched off, removed or unreadable (`connectors/own.py`).
* E061 error — it names an action the app does not have (or a step names none).
* E062 error — a step leaves out a field its action requires, or fills in one the action does not take.
* W038 warning — Google Sheets, Add a row: a sheet named like a cell (Q4) without quotes is read as that cell of the
  first sheet, so the row lands there. The list writes the quotes now; steps set up before hold the bare name.
* W061 warning — a Business app block is not plugged into any agent, so nothing can use its actions.

W060 (an agent may take an action that changes something without a person's approval) is checked with the other
approvals (`rules/agents.py`); W062 (the app is not switched on, or not connected) needs the organisation's set-up and
is checked by the workflow service, and so are E063 and W063 (the service connection a block names is not one the
project may use).
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from agentcanvas.connectors import blocks, own
from agentcanvas.validation.engine import Diagnostic, ValidationContext, error, rule, warning

_CELL = re.compile(r"[A-Za-z]{1,3}[1-9]\d{0,6}")


@rule
def connector_blocks(ctx: ValidationContext) -> Iterator[Diagnostic]:
    wired = {e.source.node for e in ctx.wf.edges if e.kind == "wiring"}
    for el in [*ctx.wf.resources, *ctx.wf.nodes]:
        if el.type not in blocks.TYPES:
            continue
        cfg = el.config
        connector = cfg.get("connector")
        m = blocks.manifest_of(connector)
        if m is None:
            if connector:
                yield error(
                    "E060", f"'{el.name}': {own.why_not(connector)}", node_id=el.id,
                    path="config.connector", hint="pick an app from the list (Settings > Connectors shows them all)",
                )  # fmt: skip
            continue
        if el.type == blocks.APP:
            for name in blocks.unknown_actions(cfg, m):
                yield error("E061", f"'{el.name}': {m.title} has no action '{name}'", node_id=el.id,
                            path="config.actions", hint="untick it in the block's actions")  # fmt: skip
            if el.id not in wired:
                yield warning(
                    "W061", f"'{el.name}' is not plugged into an agent, so nothing uses its {m.title} actions",
                    node_id=el.id, hint="drag from its tools dot to an agent's tools input, or delete the block",
                )  # fmt: skip
            continue
        act = m.action(str(cfg.get("action") or ""))
        if act is None:
            what = f"has no action '{cfg['action']}'" if cfg.get("action") else "needs an action"
            yield error("E061", f"'{el.name}': {m.title} {what}", node_id=el.id, path="config.action",
                        hint="pick what the step does in the app")  # fmt: skip
            continue
        given = {k for k, v in (cfg.get("arguments") or {}).items() if isinstance(v, str) and v.strip()}
        props = (act.input_schema or {}).get("properties") or {}
        for field in act.input_schema.get("required") or []:
            if field not in given:
                yield error(
                    "E062", f"'{el.name}': {act.title} needs the field '{field}'", node_id=el.id,
                    path=f"config.arguments.{field}", hint="fill it in, or insert data with {{ state.<field> }}",
                )  # fmt: skip
        if act.input_schema.get("additionalProperties") is False:
            for field in sorted(set(cfg.get("arguments") or {}) - set(props)):
                yield error("E062", f"'{el.name}': {act.title} takes no field '{field}'", node_id=el.id,
                            path=f"config.arguments.{field}", hint="remove it")  # fmt: skip
        sheet = str((cfg.get("arguments") or {}).get("range") or "").strip()
        if (m.id, act.name) == ("google_sheets", "append_row") and _CELL.fullmatch(sheet):
            yield warning(
                "W038", f"'{el.name}': Google reads {sheet} as a cell of the first sheet, so the row is added there",
                node_id=el.id, path="config.arguments.range",
                hint=f"if {sheet} is a sheet's name, choose it again from the list, or write '{sheet}' in quotes",
            )  # fmt: skip
