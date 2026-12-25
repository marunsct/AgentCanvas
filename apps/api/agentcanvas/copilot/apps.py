"""What the Copilot sees of the project's connections and the organisation's business apps (FIX-10), and how a trigger
it proposes is checked. It reads what the person reading Settings > Connectors sees: names, kinds and states; never a
credential, an address or anything inside an app. It connects nothing and switches nothing on."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from sqlalchemy import select

from agentcanvas import connectors
from agentcanvas.connectors import auth
from agentcanvas.connectors.manifest import Action, Manifest, Trigger
from agentcanvas.db.models import Connection, OrgConnector
from agentcanvas.db.models import Trigger as TriggerRow
from agentcanvas.errors import DomainError, InvalidInput, NotFound
from agentcanvas.services import app_states, app_triggers
from agentcanvas.services.triggers import CronConfig, FormConfig, map_input

KINDS = ("app", "cron", "form")  # triggers with nothing secret to show once: the person makes the others
TRIGGER_ERRORS = (DomainError, ValidationError, ValueError)


class AppsAccess:
    """The project's connections and apps for one conversation; each read has a session of its own (the stream
    outlives the request's)."""

    def __init__(self, db: Any, org_id: str, user_id: str, project_id: str, wf_id: str, enabled: bool) -> None:
        self.db, self.org_id, self.user_id = db, org_id, user_id
        self.project_id, self.wf_id, self.enabled = project_id, wf_id, enabled

    async def connections(self) -> dict[str, Any]:
        """The project's connections, what starts the workflow now, and the apps that are switched on."""
        async with self.db.sessionmaker() as s:
            rows = await s.scalars(
                select(Connection).where(Connection.project_id == self.project_id).order_by(Connection.name)
            )
            found = [
                {"name": c.name, "kind": c.kind, "last_test": c.status, "environment": c.environment} for c in rows
            ]
            triggers = await s.scalars(select(TriggerRow).where(TriggerRow.workflow_id == self.wf_id))
            starts = [
                {"kind": t.kind, "on": t.enabled,
                 **{k: t.config[k] for k in ("connector", "trigger", "schedule", "timezone") if t.config.get(k)}}
                for t in triggers
            ]  # fmt: skip
        return {
            "connections": [{k: v for k, v in c.items() if v is not None} for c in found],
            "triggers": starts,
            "apps": [a for a in await self.apps() if a["switched_on"]],
        }

    async def apps(self) -> list[dict[str, Any]]:
        """Every app this server or the organisation has, with its state for the organisation and for the person."""
        if not self.enabled:
            return []
        async with self.db.sessionmaker() as s:
            rows = {r.connector_id: r for r in await s.scalars(self._own())}
            mine = await auth.states(s, self.org_id, self.user_id)
        out = []
        for m, row in self._manifests(rows):
            state = mine.get(m.id, {})
            out.append({
                "app": m.id, "title": m.title, "switched_on": bool(row and row.enabled),
                "organisation_connection": state.get("service") or "none",
                "your_connection": state.get("you") or "none",
                "actions": [a.name for a in m.actions], "triggers": [t.name for t in m.triggers],
            })  # fmt: skip
        return out

    async def app(self, cid: str) -> dict[str, Any]:
        """One app: what each action and trigger takes, with the names a step and a trigger use."""
        if not self.enabled:
            raise NotFound("business apps are switched off on this server")
        async with self.db.sessionmaker() as s:
            row = await s.get(OrgConnector, (self.org_id, cid))
            m = connectors.manifest_for(cid, row)
            state = (await app_states.states(s, self.org_id, [cid]))[cid]
            ask = await app_states.who_to_ask(s, self.org_id) if state.problem else []
        out: dict[str, Any] = {
            "app": m.id, "title": m.title, "state": state.why,
            "actions": [
                {**_named(m, a), "effect": a.effect, **({"only_when_listed": True} if a.opt_in else {})}
                for a in m.actions
            ],
            "triggers": [{**_named(m, t), "item": t.sample} for t in m.triggers],
        }  # fmt: skip
        if state.problem:
            out["who_fixes_it"] = app_states.asking(ask)
        return out

    def _own(self) -> Any:
        return select(OrgConnector).where(OrgConnector.org_id == self.org_id)

    def _manifests(self, rows: dict[str, OrgConnector]) -> list[tuple[Manifest, OrgConnector | None]]:
        shipped = connectors.catalogue()
        out: list[tuple[Manifest, OrgConnector | None]] = [(m, rows.get(m.id)) for m in shipped]
        for cid, row in sorted(rows.items()):
            if row.manifest is not None and cid not in {m.id for m in shipped}:
                try:
                    out.append((connectors.manifest_for(cid, row), row))
                except DomainError:  # one this version no longer accepts
                    continue
        return out

    async def checked(self, kind: str, config: dict[str, Any]) -> tuple[dict[str, Any], str]:
        """A proposed trigger's config, checked as the Triggers page checks it, and what it does in plain words. An
        app trigger's mapping is tried on the item its app would send."""
        if kind not in KINDS:
            raise InvalidInput(f"a proposed trigger is one of {', '.join(KINDS)}; the person adds a webhook or an "
                               "e-mail address under Publish > Triggers, where its secret is shown")  # fmt: skip
        if kind == "cron":
            c = CronConfig.model_validate(config)
            return c.model_dump(), f"On a schedule: {c.schedule} ({c.timezone})"
        if kind == "form":
            f = FormConfig.model_validate(config)
            return f.model_dump(), f"A form{f' “{f.title}”' if f.title else ''} people fill in"
        if not self.enabled:
            raise InvalidInput("business apps are switched off on this server")
        async with self.db.sessionmaker() as s:
            cfg = await app_triggers.checked_config(s, self.wf_id, config)
            m = connectors.manifest_for(cfg["connector"], await s.get(OrgConnector, (self.org_id, cfg["connector"])))
        t = m.trigger(cfg["trigger"])
        assert t is not None  # checked_config found it
        if cfg["input_mapping"] and t.sample is not None:
            map_input(cfg["input_mapping"], t.sample)
        return cfg, f"{m.title}: {t.title}"


def _named(m: Manifest, of: Action | Trigger) -> dict[str, Any]:
    out: dict[str, Any] = {"name": of.name, "title": of.title, "description": of.description}
    schema = of.input_schema or {}
    required = set(schema.get("required") or [])
    fields = {}
    for name, p in (schema.get("properties") or {}).items():
        about = {"type": p.get("type", "any"), "description": p.get("description"), "one_of": p.get("enum")}
        fields[name] = {k: v for k, v in about.items() if v is not None} | (
            {"required": True} if name in required else {}
        )
    out["fields"] = fields
    if picked := [f for f, p in m.picking(of).items() if not p.get("typed")]:
        out["chosen_from_a_list"] = picked  # an id only the person can choose, in the step's or the trigger's panel
    return out
