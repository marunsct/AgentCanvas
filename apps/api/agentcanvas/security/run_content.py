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
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any

from sqlalchemy import select

from agentcanvas.db import sealed
from agentcanvas.db.models import Organization, Project, WorkflowRow
from agentcanvas.db.sealed import CONTENT_ORG
from agentcanvas.log import get_logger
from agentcanvas.security.kms import Keyring, KeyUnavailable

log = get_logger(__name__)

SETTING = "encrypt_run_content"
REFRESH_S = 30.0  # how often a server reads which organisations encrypt, and every wrapped data key
WARN_EVERY_S = 60.0  # a value written without its organisation is logged at most this often


class Policy:
    """Who encrypts, and with which key (`db/sealed.py` `Sealer`)."""

    def __init__(self, keyring: Keyring, *, server_on: bool, db: Any = None):
        self.keyring, self.server_on, self.db = keyring, server_on, db
        self.orgs_on: set[str] = set()  # organisations that switched it on for themselves
        self._warned = 0.0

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
