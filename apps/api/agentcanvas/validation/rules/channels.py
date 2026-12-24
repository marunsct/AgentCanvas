"""Data field (state channel) rules: unknown fields, unused fields, settings references. Messages say "data field",
the word the editor uses."""

from __future__ import annotations

from collections.abc import Iterator

from agentcanvas.validation.analysis import iter_formatted
from agentcanvas.validation.engine import Diagnostic, ValidationContext, error, rule, warning


@rule
def channels_exist(ctx: ValidationContext) -> Iterator[Diagnostic]:
    declared = {c.name for c in ctx.wf.state.channels}
    for n in ctx.wf.nodes:
        m = ctx.manifest(n)
        if m is None:
            continue
        for ch in sorted(ctx.writes.get(n.id, set()) - declared):
            yield error(
                "E021",
                f"'{n.name}' writes '{ch}', which is not a data field of this workflow",
                node_id=n.id,
                hint="click empty canvas and add it with + Data field, or pick an existing field in the step",
            )
        for ch in sorted(ctx.reads.get(n.id, set()) - declared):
            yield error("E023", f"'{n.name}' reads '{ch}', which is not a data field of this workflow", node_id=n.id)
        optional = set(m.config_schema.get("properties", {})) - set(m.config_schema.get("required", []))
        for path, fmt, value in iter_formatted(m.config_schema, n.config):
            if value == "" and path.removeprefix("config.") in optional:
                continue  # an optional field cleared in the inspector: nothing is written
            if fmt == "channel" and value not in declared:
                yield error(
                    "E021",
                    f"'{n.name}' uses '{value}', which is not a data field of this workflow",
                    node_id=n.id,
                    path=path,
                )
    s = ctx.wf.settings
    for key, chans in (("input_channels", s.input_channels), ("output_channels", s.output_channels)):
        for ch in sorted(set(chans or []) - declared):
            yield error("E021", f"settings.{key} lists '{ch}', which is not a data field", path=f"settings.{key}")


@rule
def unused_private_channels(ctx: ValidationContext) -> Iterator[Diagnostic]:
    written = set().union(*ctx.writes.values()) if ctx.writes else set()
    read = set().union(*ctx.reads.values()) if ctx.reads else set()
    for c in ctx.wf.state.channels:
        if c.io == "private" and c.name in written and c.name not in read:
            yield warning("W003", f"the private data field '{c.name}' is written but never read")
