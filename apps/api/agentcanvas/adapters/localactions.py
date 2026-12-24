"""Steps that act (Send email, HTTP request, Post message, Add row) in a flow exported to another framework.

The flow's host (`src/<package>/host.py`) takes `LocalHost`, which runs the same code as AgentCanvas does
(adapters/langchain/actions.py): connections and the mail server come from the environment, a table is a CSV file, a
run makes at most its cap of actions, and nothing reaches an internal address. A test or a demo run (a host given
scripted model replies) only says what it would send, and so does what continues one.

**Once.** Each send is claimed under a key made of the run and the step before it leaves. The claims are kept where
the paused runs are, because only a paused run is ever continued, and only trying a failed continuation again could
repeat a step: in Postgres with DATABASE_URL, so that every copy of the service sees them, else as files in RUNS_DIR
(`actions/`). Without a place to write, they are kept in memory: then no run can be continued from there either.

This module is shipped with exported projects: it imports nothing from the server.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any

from agentcanvas.adapters.langchain import actions as acts

log = logging.getLogger("agentcanvas.actions")
KEEP_DAYS = 90  # how long a claim is kept: longer than anybody takes to try a failed continuation again
PREVIEW = "preview-"  # how a run that only previews names itself (its steps' `task`), also when it is continued


class FlowActions(acts.LocalActions):
    """An exported flow's gateway: `LocalActions`, with claims that outlive the process."""

    swept = False

    @property
    def _database(self) -> str:
        """Where the paused runs are too; "" without one, or for a project that keeps them as files whatever is set."""
        url = self.env.get("DATABASE_URL", "").strip()
        if importlib.util.find_spec("psycopg") is None:
            return ""
        return "" if url.lower() in ("", "unset", "none") else url.replace("postgresql+psycopg://", "postgresql://")

    @property
    def _folder(self) -> Path:
        default = Path("data/runs") if Path("data/runs").is_dir() else Path(".runs")  # the service's, or the runner's
        return Path(self.env.get("RUNS_DIR") or default) / "actions"

    async def _sql(self, sql: str, *args: Any) -> list[Any]:
        import psycopg

        try:
            async with await psycopg.AsyncConnection.connect(self._database, autocommit=True) as conn:
                cur = await conn.execute(sql, args or None)  # type: ignore[arg-type]
                return await cur.fetchall() if cur.description else []
        except psycopg.Error as exc:  # whether it was sent before cannot be told: it is not sent
            raise acts.ActionError(f"the database did not answer, so nothing was sent ({type(exc).__name__})") from None

    async def claim(self, key: str, run_id: str | None) -> bool:
        if not await super().claim(key, run_id):
            return False
        if not self._database:
            return self._claim_file(key)
        try:
            if not self.swept:  # the lock: copies of the service that start together make the table once
                await self._sql(
                    "SELECT pg_advisory_xact_lock(7203141); CREATE TABLE IF NOT EXISTS agentcanvas_actions "
                    "(key text PRIMARY KEY, claimed_at timestamptz NOT NULL DEFAULT now())"
                )
                old = "DELETE FROM agentcanvas_actions WHERE claimed_at < now() - make_interval(days => %s)"
                await self._sql(old, KEEP_DAYS)
                self.swept = True
            sql = "INSERT INTO agentcanvas_actions (key) VALUES (%s) ON CONFLICT DO NOTHING RETURNING key"
            return bool(await self._sql(sql, key))
        except acts.ActionError:
            await super().release(key)  # nothing was sent: trying again may
            raise

    def _claim_file(self, key: str) -> bool:
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            self._sweep()
            os.close(os.open(self._folder / key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            return False
        except OSError as exc:
            log.warning("claims are kept in memory only: %s cannot be written (%s)", self._folder, exc)
        return True

    def _sweep(self) -> None:
        if self.swept:
            return
        self.swept = True
        for old in self._folder.iterdir():
            if old.stat().st_mtime < time.time() - KEEP_DAYS * 86400:
                old.unlink(missing_ok=True)

    async def release(self, key: str) -> None:
        await super().release(key)
        if self._database:
            await self._sql("DELETE FROM agentcanvas_actions WHERE key = %s", key)
        else:
            (self._folder / key).unlink(missing_ok=True)


GATEWAY = FlowActions()


def _tell(event: dict[str, Any]) -> None:
    """One line per action in the log: no audit log here, and never the text that was sent."""
    log.info("%s: %s (%s)", event.get("node"), event.get("summary"), event.get("status"))


class LocalHost:
    """What a flow's host needs to run steps that act. `preview`: only say what they would send."""

    preview: bool = False
    _run: str | None = None  # names this start or continuation: the cap counts its actions

    async def action(
        self, node_id: str, name: str, type_: str, config: dict[str, Any], state: dict[str, Any], *, task: str
    ) -> dict[str, Any]:
        self._run = self._run or uuid.uuid4().hex
        ctx = acts.ActionContext(
            node_id=node_id, name=name, gateway=GATEWAY,
            mode="preview" if self.preview or task.startswith(PREVIEW) else "live",
            run_id=self._run, thread_id="flow", task=task, emit=_tell,
        )  # fmt: skip
        return await acts.act(type_, config, acts.flow_state(state), ctx)
