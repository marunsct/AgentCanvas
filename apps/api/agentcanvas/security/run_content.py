"""Run content encrypted at rest with each organisation's data key (SEC-8).

What a run was given and what it made — its input and context, its answer and pauses, its events and recording, the
start arguments it waits with, the questions its approvals ask and the answers they got, a share link's transcript,
bulk-run rows, delivered events, experiment outputs, A2A replies, cached model answers, conversation titles and paused
state, the run search's text, and LangGraph checkpoints — is encrypted with the organisation's data key
(security/kms.py, AES-256-GCM) before it is stored, when the organisation's run content is encrypted:
`AGENTCANVAS_ENCRYPT_RUN_CONTENT` for every organisation, or the organisation's own `encrypt_run_content` setting
(Settings > Organisation, `limits`), which may switch it on but never off. Off by default: nothing changes then.

The columns are `db/sealed.py` `SealedJson` / `SealedText` (tests/test_run_encryption.py lists every column of the
schema that holds, or could hold, run content, and why each other one does not). Rows written before stay readable,
and are encrypted where they are by `python -m agentcanvas.security.run_content seal`, which goes through each table
in key order and remembers how far it got (`content_seal_progress`): stopped, it goes on from there.

**Whose key.** The organisation is `db/sealed.py` `CONTENT_ORG`: set by `db/rls.py` `scope` for a request (and
whatever it starts), by the runner for each run, and by jobs with `as_org`. A value written without one is kept plain
when only some organisations encrypt (and logged: `run_content.no_org`), and refused (503) when every organisation
does: never plain text in place of ciphertext the operator asked for.

**Keys at hand.** The column types are synchronous and never call a key service on their own: `ready` unwraps the
organisation's key before its run or request needs it (and makes the organisation's data key on its first use), and
every server reads all wrapped data keys at startup and every `REFRESH_S` (`refresh`), so background work can unwrap
one without the database (`kms.Keyring.cached`). A revoked organisation key (BYOK) fails closed: its run content cannot
be read or written (503) until access is restored, within `AGENTCANVAS_KMS_CACHE_S` on every server.

**What stays plain, and why** (the full list with reasons is in tests/test_run_encryption.py): ids, statuses, times,
token counts and costs (the run list, spending, queues), run `labels` (the API filters by them), error messages, scores
and reviewers' comments, embedding vectors (search ranks by them in SQL-free Python, but they are not the text),
workflow definitions, test cases and datasets (what builders write and curate), project data tables, knowledge
bases, Copilot chats, attached files' bytes (use the blob store's own encryption) and organisation exports (deleted
after AGENTCANVAS_ORG_EXPORT_KEEP_HOURS). A sealed column cannot be searched in SQL: the end-user lookup of
data-subject requests matches conversations by their `end_user`, and only conversations from before that column
existed by their runs' context text, which is never sealed (it predates encryption).
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any

from sqlalchemy import JSON, Table, Text, select, tuple_, type_coerce, update

from agentcanvas.db import sealed
from agentcanvas.db.models import Base, ContentSealProgress, Organization, Project, WorkflowRow
from agentcanvas.db.rls import TENANT_TABLES
from agentcanvas.db.sealed import CONTENT_ORG
from agentcanvas.log import get_logger
from agentcanvas.security.kms import Keyring, KeyUnavailable

log = get_logger(__name__)

SETTING = "encrypt_run_content"
REFRESH_S = 30.0  # how often a server reads which organisations encrypt, and every wrapped data key
WARN_EVERY_S = 60.0  # a value written without its organisation is logged at most this often


class Policy:
    """Who encrypts, and with which key (`db/sealed.py` `Sealer`)."""

    def __init__(self, keyring: Keyring | Callable[[], Keyring], *, server_on: bool, db: Any = None):
        # the keyring, or how to find it (the app's: tests and a BYOK change may replace it)
        self._keyring = keyring
        self.server_on, self.db = server_on, db
        self.orgs_on: set[str] = set()  # organisations that switched it on for themselves
        self._warned = 0.0

    @property
    def keyring(self) -> Keyring:
        return self._keyring if isinstance(self._keyring, Keyring) else self._keyring()

    # ------------------------------------------------------------------------------------- db/sealed.py ----
    def seals(self, org_id: str | None) -> bool:
        return org_id is not None and (self.server_on or org_id in self.orgs_on)

    def encrypt(self, org_id: str, data: bytes) -> str:
        return self.keyring.cached(org_id).encrypt(data).decode()

    def decrypt(self, org_id: str, token: str) -> bytes:
        return self.keyring.cached(org_id).decrypt(token)

    def unknown_org(self, column: str) -> None:
        if self.server_on:
            raise KeyUnavailable(
                "run content was written without knowing its organisation, and this server encrypts every "
                f"organisation's (AGENTCANVAS_ENCRYPT_RUN_CONTENT): refused rather than stored in clear ({column})"
            )
        if self.orgs_on and time.monotonic() - self._warned > WARN_EVERY_S:
            self._warned = time.monotonic()
            log.warning("run_content.no_org", column=column)

    # --------------------------------------------------------------------------------- organisations ----
    def note_org(self, org_id: str, own: dict[str, Any] | None) -> None:
        """An organisation's own setting, as just saved (this server knows at once; the others within REFRESH_S)."""
        if (own or {}).get(SETTING) is True:
            self.orgs_on.add(org_id)
        else:
            self.orgs_on.discard(org_id)

    async def refresh(self) -> None:
        """Read which organisations encrypt, and every wrapped data key (no key service is asked)."""
        if self.db is None:
            return
        async with self.db.sessionmaker() as s:
            rows = (await s.execute(select(Organization.id, Organization.settings))).all()
            self.orgs_on = {org for org, own in rows if isinstance(own, dict) and own.get(SETTING) is True}
            await self.keyring.load_wrapped(s)
            await s.commit()

    async def ready(self, org_id: str | None) -> None:
        """Make sure the organisation's data key is at hand for what is written next (made on its first use).
        Raises KeyUnavailable when it cannot be unwrapped (and the organisation encrypts)."""
        if org_id is None or not self.seals(org_id):
            return
        if self.keyring.known(org_id):  # unwrapped already (or known to be unavailable: the use says so)
            return
        if self.db is None:
            raise KeyUnavailable("run content is encrypted, and this process has no database to read its key")
        async with self.db.sessionmaker() as s:  # its own session: making a key commits
            await self.keyring.cipher(s, org_id)


_policy: Policy | None = None


def configure(policy: Policy | None) -> None:
    """Install the policy (api/main.py at startup), or remove it (None, at shutdown)."""
    global _policy  # noqa: PLW0603 - one policy per process, chosen by the server
    _policy = policy
    sealed.install(policy)


def policy() -> Policy | None:
    return _policy


def seals(org_id: str | None) -> bool:
    return _policy is not None and _policy.seals(org_id)


async def ready(org_id: str | None, *, quiet: bool = False) -> None:
    """`Policy.ready` when a policy is installed. `quiet`: a request that may not touch run content at all is not
    refused because the key is unavailable (the column types refuse what does)."""
    if _policy is None:
        return
    try:
        await _policy.ready(org_id)
    except KeyUnavailable:
        if not quiet:
            raise


def keeps_org[**P, R](fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """A coroutine that sets `CONTENT_ORG` for what it does (the runner's `start`) and gives its caller's back."""

    @functools.wraps(fn)
    async def kept(*args: P.args, **kwargs: P.kwargs) -> R:
        before = CONTENT_ORG.get()
        try:
            return await fn(*args, **kwargs)
        finally:
            CONTENT_ORG.set(before)

    return kept


@contextlib.contextmanager
def as_org(org_id: str | None) -> Iterator[None]:
    """Write (and read) run content as the organisation's inside the block; the caller's is back afterwards."""
    token = CONTENT_ORG.set(org_id)
    try:
        yield
    finally:
        CONTENT_ORG.reset(token)


async def org_of_project(s: Any, project_id: str | None) -> str | None:
    if not project_id:
        return None
    return await s.scalar(select(Project.org_id).where(Project.id == project_id))


async def org_of_workflow(s: Any, workflow_id: str | None) -> str | None:
    if not workflow_id:
        return None
    q = select(Project.org_id).join(WorkflowRow, WorkflowRow.project_id == Project.id)
    return await s.scalar(q.where(WorkflowRow.id == workflow_id))


@contextlib.asynccontextmanager
async def for_org(org_id: str | None) -> AsyncIterator[None]:
    """`as_org` with the key made ready first (a job writing one organisation's run content)."""
    await ready(org_id)
    with as_org(org_id):
        yield


async def refresher(stop: asyncio.Event) -> None:
    """Keep `Policy.refresh` current until `stop` (api/main.py)."""
    while not stop.is_set():
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), REFRESH_S)
        if stop.is_set() or _policy is None:
            return
        try:
            await _policy.refresh()
        except Exception:
            log.exception("run_content.refresh_failed")


# ------------------------------------------------------------------------------------- backfill (the CLI) ----
def sealed_columns() -> dict[str, list[str]]:
    """Every table with run content, and its sealed columns (`db/sealed.py` types), from the models."""
    out: dict[str, list[str]] = {}
    for table in Base.metadata.sorted_tables:
        cols = [c.name for c in table.columns if isinstance(c.type, sealed.SealedJson | sealed.SealedText)]
        if cols:
            out[table.name] = cols
    return out


def _owner(table: Table) -> tuple[Any, Any]:
    """`table` joined up to the column that names its organisation (db/rls.py TENANT_TABLES' chain)."""
    joined: Any = table
    here, name = table, table.name
    while True:
        column, parent = TENANT_TABLES[name]
        if parent is None:
            return joined, here.c[column]
        up = Base.metadata.tables[parent].alias(f"owner_{parent}")
        joined = joined.join(up, up.c.id == here.c[column])
        here, name = up, parent


def _raw(column: Any) -> Any:
    """A sealed column as stored (an envelope stays one)."""
    plain = Text() if isinstance(column.type, sealed.SealedText) else JSON(none_as_null=True)
    return type_coerce(column, plain).label(column.name)


async def seal_existing(
    db: Any, *, org_id: str | None = None, batch: int = 200, again: bool = False, dry_run: bool = False
) -> dict[str, int]:
    """Encrypt run content written in clear, in the tables of `sealed_columns`, for every organisation that encrypts
    (or only `org_id`). Goes through each table in primary key order and keeps how far it got in
    `content_seal_progress` after every `batch` rows, so it can be stopped and run again (`again`: from the start).
    Rows of organisations that do not encrypt stay as they are. Returns the rows encrypted, by table."""
    if _policy is None:
        raise RuntimeError("no run content policy is installed")
    found: dict[str, int] = {}
    for name, columns in sealed_columns().items():
        table = Base.metadata.tables[name]
        key = list(table.primary_key.columns)
        joined, org_col = _owner(table)
        progress_name = name if org_id is None else f"{name}@{org_id}"
        async with db.sessionmaker() as s:
            progress = await s.get(ContentSealProgress, progress_name)
            if progress is None:
                progress = ContentSealProgress(name=progress_name)
                s.add(progress)
            elif again:
                progress.last_key, progress.done, progress.sealed = None, False, 0
            if not dry_run:
                await s.commit()
            last = json.loads(progress.last_key) if progress.last_key else None
            done = progress.done
        count = 0
        # the columns a write would touch on its own (a conversation's `updated_at`): kept as they are
        unchanged = {c.name: c for c in table.columns if c.onupdate is not None}
        while not done:
            async with db.sessionmaker() as s:
                q = select(*key, org_col.label("_org"), *[_raw(table.c[c]) for c in columns]).select_from(joined)
                if org_id is not None:
                    q = q.where(org_col == org_id)
                if last is not None:
                    q = q.where(tuple_(*key) > tuple_(*last))
                rows = (await s.execute(q.order_by(*key).limit(batch))).all()
                this_batch = 0
                for row in rows:
                    org = row._mapping["_org"]
                    if not seals(org):
                        continue
                    plain = {
                        c: row._mapping[c]
                        for c in columns
                        if row._mapping[c] is not None
                        and not sealed.is_envelope(row._mapping[c])
                        and not sealed.is_sealed_text(row._mapping[c])
                    }
                    if not plain:
                        continue
                    this_batch += 1
                    if dry_run:
                        continue
                    await _policy.ready(org)
                    with as_org(org):
                        where = [c == row._mapping[c.name] for c in key]
                        await s.execute(update(table).where(*where).values(**plain, **unchanged))
                if rows:
                    last = [rows[-1]._mapping[c.name] for c in key]
                done = len(rows) < batch
                if not dry_run:
                    kept = await s.get(ContentSealProgress, progress_name)
                    assert kept is not None
                    kept.last_key = json.dumps(last, default=str) if last is not None else None
                    kept.done, kept.sealed = done, kept.sealed + this_batch
                    await s.commit()
                count += this_batch
        found[name] = count
    return found


async def _main(argv: list[str]) -> int:
    import argparse

    from agentcanvas.db.session import Database
    from agentcanvas.settings import get_settings

    parser = argparse.ArgumentParser(prog="python -m agentcanvas.security.run_content")
    parser.add_argument("command", choices=["seal"])
    parser.add_argument("--org", help="only this organisation's rows")
    parser.add_argument("--batch", type=int, default=200, help="rows read at a time (and between saved progress)")
    parser.add_argument("--again", action="store_true", help="start over, not where the last run stopped")
    parser.add_argument("--dry-run", action="store_true", help="count what would be encrypted, change nothing")
    args = parser.parse_args(argv)
    settings = get_settings()
    db = Database(settings.database_url)
    keyring = Keyring.from_settings(settings)
    configure(Policy(keyring, server_on=settings.encrypt_run_content, db=db))
    try:
        assert _policy is not None
        await _policy.refresh()
        if not _policy.server_on and not _policy.orgs_on:
            print("no organisation encrypts its run content (AGENTCANVAS_ENCRYPT_RUN_CONTENT, encrypt_run_content)")
            return 0
        found = await seal_existing(db, org_id=args.org, batch=args.batch, again=args.again, dry_run=args.dry_run)
    finally:
        configure(None)
        await db.dispose()
    verb = "would encrypt" if args.dry_run else "encrypted"
    for name, n in found.items():
        print(f"{name}: {verb} {n} row(s)")
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(asyncio.run(_main(sys.argv[1:])))
