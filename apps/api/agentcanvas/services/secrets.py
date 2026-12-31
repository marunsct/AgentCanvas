"""Project secrets (M5-T6): encrypted at rest, never returned by the API, resolved only when a run needs them."""

from __future__ import annotations

import asyncio
import base64
import functools
import hashlib
import json
import math
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, quote_plus

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import observability
from agentcanvas.db.models import Project, Secret
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.project_secrets import ProjectSecrets
from agentcanvas.runtime.masking import Prepared, mask_strings
from agentcanvas.security.kms import Keyring
from agentcanvas.services.secret_refs import RefError, Resolver

log = get_logger(__name__)

NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")


def _fernet(secret_key: str) -> Fernet:
    """The pre-envelope key (S10 and earlier): only reads secrets written before KMS envelope encryption."""
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret_key.encode()).digest()))


async def _org_of(session: AsyncSession, project_id: str) -> str:
    org_id = await session.scalar(select(Project.org_id).where(Project.id == project_id))
    if org_id is None:
        raise NotFound(f"project '{project_id}' not found")
    return org_id


ENVIRONMENT = re.compile(r"^[a-z][a-z0-9-]{0,30}$")  # as the organisation's environments are named
ALL = ""  # the key of every environment's values in the per-environment maps (`Secret.environment` NULL)
Scoped = dict[str, dict[str, str]]  # environment ("" every one) -> {name: value}


def check_environment(environment: str | None) -> str | None:
    """None (every environment) or an environment's name; raises InvalidInput for anything else."""
    if environment is None or environment == ALL:
        return None
    if not ENVIRONMENT.match(environment):
        raise InvalidInput("an environment is named in lower case, e.g. prod or staging")
    return environment


def _env_is(column: Any, environment: str | None) -> Any:
    return column.is_(None) if environment is None else column == environment


UNSET: Any = object()  # `put`: leave the secret's rotation reminder as it is


class SecretService:
    """Values are encrypted with the project's organisation data key (`Keyring`, envelope encryption). A secret
    has a value for every environment (`environment` None), and may have its own value in any environment (DEV-2).
    A secret may instead name where its value lives in a secret manager (`reference`, SEC-7b): `refs` reads it."""

    def __init__(self, session: AsyncSession, keyring: Keyring, refs: Resolver | None = None):
        self.s = session
        self.keys = keyring
        self.refs = refs
        # after `values`: organisations whose data key could not be unwrapped (org id -> why), and their projects
        self.key_errors: dict[str, str] = {}
        self.unreadable: set[str] = set()
        # after `scoped` (and `read_references`): the names set but not readable, per project and environment (or "")
        self.unread: dict[str, dict[str, set[str]]] = {}
        # after `scoped`: references still to read (project, environment or "", name, org, reference), and after
        # `read_references`, when each project's references are to be read again (monotonic)
        self.pending: list[tuple[str, str, str, str, str]] = []
        self.ref_due: dict[str, float] = {}
        self.key_due: dict[str, float] = {}  # project id -> when what its organisation's data key decrypted is too old

    def _not_read(self, project_id: str, environment: str, name: str) -> None:
        self.unread.setdefault(project_id, {}).setdefault(environment, set()).add(name)

    async def names(self, project_id: str) -> list[Secret]:
        """Every value's row (names, environments; never values), by name, every environment's first."""
        q = select(Secret).where(Secret.project_id == project_id)
        rows = list((await self.s.scalars(q)).all())
        return sorted(rows, key=lambda r: (r.name, r.environment or ""))

    async def put(
        self, project_id: str, name: str, value: str | None, user_id: str | None, environment: str | None = None,
        *, reference: str | None = None, rotate_after_days: int | None = UNSET,
    ) -> None:  # fmt: skip
        """Set the value, or the `reference` to read it from (checked: allowed here, and read once now), or only the
        rotation reminder (neither given, the secret set already)."""
        if not NAME.match(name):
            raise InvalidInput("secret names are UPPER_SNAKE_CASE, e.g. OPENAI_API_KEY")
        if value is not None and reference is not None:
            raise InvalidInput("a secret has a value or a reference, not both")
        if value is not None and len(value) < MIN_SECRET:  # it could not be masked where a run's output shows it
            raise InvalidInput(f"a secret needs at least {MIN_SECRET} characters, so outputs can hide it")
        environment = check_environment(environment)
        org_id = await _org_of(self.s, project_id)
        row = await self.s.scalar(
            select(Secret).where(
                Secret.project_id == project_id, Secret.name == name, _env_is(Secret.environment, environment)
            )
        )
        token: bytes | None = None
        if value is not None:
            token = (await self.keys.cipher(self.s, org_id)).encrypt(value.encode())
        elif reference is not None:
            reference = await self.check_reference(org_id, reference)
        elif row is None or rotate_after_days is UNSET:
            raise InvalidInput("give the secret's value, or a reference to read it from")
        now = datetime.now(UTC)
        if row is None:
            row = Secret(
                id=new_id("sec"), project_id=project_id, name=name, org_key=True, created_by=user_id,
                environment=environment,
            )  # fmt: skip
            self.s.add(row)
        if value is not None or reference is not None:
            row.ciphertext, row.reference, row.org_key, row.last_rotated_at = token, reference, True, now
        if rotate_after_days is not UNSET:
            row.rotate_after_days = rotate_after_days
        await self._changed(project_id)
        await self.s.commit()

    async def check_reference(self, org_id: str, reference: str) -> str:
        """The reference as stored, once this server allows it for the organisation and has read it: a mistake shows
        when it is saved, not at the first run. The value read is kept only in memory."""
        if self.refs is None:
            raise InvalidInput("this server does not read secrets from a secret manager (AGENTCANVAS_SECRET_REFS)")
        try:
            ref = self.refs.check(org_id, reference)
        except ValueError as e:
            raise InvalidInput(str(e)) from e
        try:
            await self.refs.resolve(org_id, ref.text, fresh=True)
        except RefError as e:
            raise InvalidInput(f"could not read {ref.location}: {e}") from e
        return ref.text

    async def delete(self, project_id: str, name: str, environment: str | None = None) -> None:
        environment = check_environment(environment)
        res: Any = await self.s.execute(
            delete(Secret).where(
                Secret.project_id == project_id, Secret.name == name, _env_is(Secret.environment, environment)
            )
        )
        if not res.rowcount:
            where = f" in {environment}" if environment else ""
            raise NotFound(f"secret '{name}'{where} not found")
        await self._changed(project_id)
        await self.s.commit()

    async def _changed(self, project_id: str) -> None:
        """Every instance's copy of this project's secrets (and variables) is now stale (`SecretCache`)."""
        await changed(self.s, project_id)

    async def values(self, project_id: str | None = None) -> dict[str, dict[str, str]]:
        """Decrypted values for every environment per project (for the runtime resolver only); the environments'
        own values are left out (`scoped`)."""
        return {p: by_env.get(ALL, {}) for p, by_env in (await self.scoped(project_id)).items()}

    async def scoped(self, project_id: str | None = None, read: bool = True) -> dict[str, Scoped]:
        """Decrypted values per project and environment ("" for every environment's): for the runtime resolver.
        References are read too, or with `read` False left in `pending` for `read_references` (so a caller can
        let go of its database connection before reaching the secret managers)."""
        q = select(Secret, Project.org_id).join(Project, Project.id == Secret.project_id)
        if project_id is not None:
            q = q.where(Secret.project_id == project_id)
        out: dict[str, Scoped] = {}
        for row, org_id in (await self.s.execute(q)).all():
            if row.reference is not None:  # read from its secret manager (SEC-7b), never stored
                if self.refs is not None:
                    self.pending.append((row.project_id, row.environment or ALL, row.name, org_id, row.reference))
                else:
                    self._not_read(row.project_id, row.environment or ALL, row.name)
                continue
            if org_id in self.key_errors:
                self.unreadable.add(row.project_id)
                self._not_read(row.project_id, row.environment or ALL, row.name)
                continue
            try:  # one organisation's unreadable data key (a rotated secret key, a KMS outage) is its alone
                f = await self.keys.cipher(self.s, org_id) if row.org_key else self.keys.legacy
            except Exception as exc:  # noqa: BLE001 - RuntimeError, InvalidToken or the KMS client's own errors
                self.key_errors[org_id] = f"{type(exc).__name__}: {exc}"
                self.unreadable.add(row.project_id)
                self._not_read(row.project_id, row.environment or ALL, row.name)
                continue
            if row.org_key:  # what is decrypted with the data key is good for as long as the data key is
                self.key_due[row.project_id] = self.keys.due(org_id)
            try:
                value = f.decrypt(row.ciphertext or b"").decode()
            except InvalidToken:  # encrypted with another key: unusable, never crash startup
                log.warning("secret.undecryptable", project_id=row.project_id, name=row.name)
                self._not_read(row.project_id, row.environment or ALL, row.name)
                continue
            out.setdefault(row.project_id, {}).setdefault(row.environment or ALL, {})[row.name] = value
        if read:
            await self.read_references(out)
        return out

    async def read_references(self, out: dict[str, Scoped]) -> None:
        """Read the `pending` references into `out` (concurrently, each from memory while it is fresh). One that
        cannot be read is left out and named in `unread`; `Resolver.error` says why."""
        pending, self.pending = self.pending, []
        if not pending or self.refs is None:
            return
        refs = self.refs
        read = await asyncio.gather(*(refs.resolve(org, ref) for _, _, _, org, ref in pending), return_exceptions=True)
        for (project_id, env, name, org_id, ref), value in zip(pending, read, strict=True):
            if isinstance(value, str):
                out.setdefault(project_id, {}).setdefault(env, {})[name] = value
            else:
                self._not_read(project_id, env, name)
                if not isinstance(value, RefError):  # a bug, not a provider's answer: say so, keep the others
                    log.error("secret.reference_failed", project_id=project_id, name=name, error=type(value).__name__)
            due = refs.due(org_id, ref)
            if due is not None:
                self.ref_due[project_id] = min(self.ref_due.get(project_id, math.inf), due)


async def changed(session: AsyncSession, project_id: str) -> None:
    """The project's secrets or variables changed: every instance's copy is stale (`SecretCache`)."""
    await session.execute(
        update(Project).where(Project.id == project_id).values(secrets_version=Project.secrets_version + 1)
    )


async def variable_values(session: AsyncSession, project_id: str | None = None) -> dict[str, Scoped]:
    """Project variables per project and environment ("" for every environment's)."""
    from agentcanvas.db.models import Variable

    q = select(Variable.project_id, Variable.environment, Variable.name, Variable.value)
    if project_id is not None:
        q = q.where(Variable.project_id == project_id)
    out: dict[str, Scoped] = {}
    for pid, env, name, value in (await session.execute(q)).all():
        out.setdefault(pid, {}).setdefault(env or ALL, {})[name] = value
    return out


class SecretCache:
    """This instance's decrypted copy of the project secrets: `cache` (project id -> {name: value}) holds the
    dicts the project resolvers read, so they are updated in place; `keyring` returns the instance's current one.
    `environments` (project id -> environment -> {name: value}) holds the environments' own values and `variables`
    (project id -> environment or "" -> {name: value}) the project variables (DEV-2); `on_change(project_id)` is
    called after a project's copy changed (the registry rebuilds its per-environment views in place).
    Another instance may change a secret: a project's `secrets_version` says when the copy is behind. It is
    checked for the run's project when a run starts, and for every project every `interval_s` (what the API lists
    and masks). A project whose secrets name references (`refs`, SEC-7b) is also reloaded once a value read from a
    secret manager is due to be read again (`AGENTCANVAS_SECRET_REF_TTL_S`); the values read are held, and masked,
    like decrypted ones. Decrypted values are held no longer than the data key that decrypted them
    (`AGENTCANVAS_KMS_CACHE_S`): the key is then unwrapped again, once per
    organisation, and when that is refused (a revoked key) the values are dropped until access is restored."""

    def __init__(
        self, db: Any, keyring: Callable[[], Keyring], cache: dict[str, dict[str, str]], interval_s: float = 10.0,
        *, environments: dict[str, Scoped] | None = None, variables: dict[str, Scoped] | None = None,
        on_change: Callable[[str], None] | None = None, refs: Resolver | None = None,
    ):  # fmt: skip
        self.db, self.keyring, self.cache, self.interval_s = db, keyring, cache, interval_s
        self.refs = refs
        self.ref_due: dict[str, float] = {}  # project id -> when (monotonic) its references are to be read again
        self.environments: dict[str, Scoped] = environments if environments is not None else {}
        self.variables: dict[str, Scoped] = variables if variables is not None else {}
        # project id -> environment or "" -> the names set there that cannot be read just now: no server variable may
        # stand in for them (agentcanvas/project_secrets.py)
        self.unread: dict[str, dict[str, set[str]]] = {}
        self.on_change = on_change
        self.versions: dict[str, int] = {}
        self._masked: Prepared | None = None  # every value's encoded forms, ready to mask with; None: to work out
        self._masked_count = 0  # how many values `_masked` was worked out from
        self._task: asyncio.Task | None = None
        self.key_due: dict[str, float] = {}  # project id -> when its values are too old to use without asking the key
        self.refused: set[str] = set()  # projects whose secrets the organisation's key keeps unreadable just now
        self._reported: set[str] = set()  # organisations whose unreadable data key was logged

    async def sync(self) -> None:
        """Reload the projects whose secrets changed since they were read (every project at startup), or whose values
        are as old as they may be. A project whose organisation's data key cannot be unwrapped has no secrets, and is
        tried again on the next sync."""
        async with self.db.sessionmaker() as s:
            rows = (await s.execute(select(Project.id, Project.secrets_version))).all()
            versions: dict[str, int] = {project_id: version for project_id, version in rows}
            for due in (self.ref_due, self.key_due):
                for gone in [p for p in due if p not in versions]:  # a deleted project's
                    del due[gone]
            stale = [p for p, v in versions.items() if self.versions.get(p) != v or self._due(p)]
            if not stale:
                return
            one = stale[0] if len(stale) == 1 else None
            svc = SecretService(s, self.keyring(), self.refs)
            values = await svc.scoped(one, read=False)
            variables = await variable_values(s, one)
        await svc.read_references(values)  # the database connection is back in the pool meanwhile
        self._report(svc)
        for project_id in stale:
            self._read(project_id, versions[project_id], values.get(project_id, {}), variables.get(project_id, {}), svc)

    def _read(self, project_id: str, version: int, values: Scoped, variables: Scoped, svc: SecretService) -> None:
        """Take over what was read, or nothing when the organisation's data key was refused (tried again next time)."""
        refused = project_id in svc.unreadable
        self._set(project_id, version, {} if refused else values, variables, svc.unread.get(project_id))
        if refused:
            self.versions.pop(project_id, None)
            self.refused.add(project_id)
        else:
            self.refused.discard(project_id)
        self._due_at(project_id, svc)

    def _due(self, project_id: str) -> bool:
        now = time.monotonic()
        return self.ref_due.get(project_id, math.inf) <= now or self.key_due.get(project_id, math.inf) <= now

    def _due_at(self, project_id: str, svc: SecretService) -> None:
        for mine, read in ((self.ref_due, svc.ref_due), (self.key_due, svc.key_due)):
            if read.get(project_id, math.inf) < math.inf:
                mine[project_id] = read[project_id]
            else:
                mine.pop(project_id, None)

    def _wait(self) -> float:
        """Until the next look: `interval_s`, or sooner when a project's values become too old."""
        first = min(self.key_due.values(), default=math.inf) - time.monotonic()
        return min(self.interval_s, max(first, 1.0))

    def _report(self, svc: SecretService) -> None:
        for org_id, why in svc.key_errors.items():
            if org_id not in self._reported:
                self._reported.add(org_id)
                log.error(
                    "secret.org_key_unreadable", org_id=org_id, error=why,
                    hint="the master key that wrapped this organisation's data key is not AGENTCANVAS_KMS_KEY or in "
                    "AGENTCANVAS_KMS_PREVIOUS_KEYS (with AGENTCANVAS_KMS_KEY empty it is derived from "
                    "AGENTCANVAS_SECRET_KEY): its secrets stay unavailable until that key is back",
                )  # fmt: skip

    def start(self) -> None:
        observability.job_started("secrets")
        self._task = asyncio.create_task(self._loop(), name="secrets")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self._wait())
            try:
                with observability.job_round("secrets"):
                    await self.sync()
            except Exception:
                log.exception("secrets.sync_failed")

    async def refresh(self, project_id: str) -> None:
        """Reload the project's secrets when another change was saved since they were read (one indexed read when
        nothing changed)."""
        async with self.db.sessionmaker() as s:
            version = await s.scalar(select(Project.secrets_version).where(Project.id == project_id))
            if version is None or (self.versions.get(project_id) == version and not self._due(project_id)):
                return
            svc = SecretService(s, self.keyring(), self.refs)
            scoped = await svc.scoped(project_id, read=False)
            variables = (await variable_values(s, project_id)).get(project_id, {})
        await svc.read_references(scoped)
        self._report(svc)
        self._read(project_id, version, scoped.get(project_id, {}), variables, svc)

    def _set(
        self, project_id: str, version: int, values: Scoped, variables: Scoped | None = None,
        unread: dict[str, set[str]] | None = None,
    ) -> None:  # fmt: skip
        current = self.cache.setdefault(project_id, ProjectSecrets())
        default = values.get(ALL, {})
        own = {env: v for env, v in values.items() if env != ALL and v}
        moved = current != default or self.environments.get(project_id, {}) != own
        if current != default:
            current.clear()
            current.update(default)
        if own:
            self.environments[project_id] = own
        else:
            self.environments.pop(project_id, None)
        if moved:
            self._masked = None
        variables = {env: v for env, v in (variables or {}).items() if v}
        moved = moved or self.variables.get(project_id, {}) != variables
        if variables:
            self.variables[project_id] = variables
        else:
            self.variables.pop(project_id, None)
        unread = unread or {}
        moved = moved or self.unread.get(project_id, {}) != unread
        if unread:
            self.unread[project_id] = unread
        else:
            self.unread.pop(project_id, None)
        if isinstance(current, ProjectSecrets):
            current.unread = frozenset(unread.get(ALL, ()))
        self.versions[project_id] = version
        if moved and self.on_change is not None:
            self.on_change(project_id)

    def all_values(self) -> list[str]:
        """Every secret value of every project, every environment's and each environment's own."""
        out = [v for values in self.cache.values() for v in values.values()]
        out += [v for by_env in self.environments.values() for values in by_env.values() for v in values.values()]
        return out

    def masked(self) -> Prepared:
        """Every project's secret values (each environment's too) in all their encoded forms, longest first, for
        masking traces (S-9): worked out again only after a change (`_set`, or values added or removed some other
        way), not on every masking call."""
        values = self.all_values()
        if self._masked is None or self._masked_count != len(values):
            forms = (f for v in values for f in encoded_forms(v))
            self._masked, self._masked_count = Prepared.of(forms), len(values)
        return self._masked


async def migrate_legacy(session: AsyncSession, keyring: Keyring) -> int:
    """Re-encrypt secrets written before envelope encryption with their organisation's data key."""
    moved = 0
    q = (
        select(Secret, Project.org_id)
        .join(Project, Project.id == Secret.project_id)
        .where(Secret.org_key.is_(False), Secret.ciphertext.is_not(None))
    )
    for row, org_id in (await session.execute(q)).all():
        try:
            value = keyring.legacy.decrypt(row.ciphertext or b"")
        except InvalidToken:
            log.warning("secret.undecryptable", project_id=row.project_id, name=row.name)
            continue
        row.ciphertext = (await keyring.fernet(session, org_id)).encrypt(value)
        row.org_key = True
        moved += 1
    await session.commit()
    return moved


def to_hide(resources: Any) -> dict[str, str]:
    """The secret values to mask in what a run of `resources` (a project's resolver) wrote or shows: its own and
    every other value of the project, each environment's included (DEV-2), so a conversation a prod deployment had
    is masked as well when the draft's resolver shows it."""
    own: dict[str, str] = getattr(resources, "_secrets", None) or {}
    more: Callable[[], dict[str, str]] | None = getattr(resources, "mask_values", None)
    return {**own, **{f"{k}#": v for k, v in more().items()}} if callable(more) else own


def hide_secrets(payload: Any, secrets: dict[str, str]) -> Any:
    """`payload` with every secret value (6+ characters) masked: state a run wrote can hold a value a tool or
    script read, and thread state, history and explanations return it (S12)."""
    return hide_values(payload, [v for v in secrets.values() if len(v) >= MIN_SECRET])


MIN_SECRET = 6  # shorter values cannot be masked in outputs without masking ordinary text too


@functools.lru_cache(maxsize=4096)
def encoded_forms(value: str) -> tuple[str, ...]:
    """A secret as it may appear in an output: as is, base64 (standard and URL-safe, with or without padding),
    URL-encoded, and JSON-escaped. A provider's error can echo a key in any of these (S-9)."""
    raw = value.encode()
    forms = {
        value, base64.b64encode(raw).decode(), base64.b64encode(raw).decode().rstrip("="),
        base64.urlsafe_b64encode(raw).decode().rstrip("="), quote(value, safe=""), quote_plus(value),
        json.dumps(value)[1:-1],
    }  # fmt: skip
    return tuple(sorted((f for f in forms if len(f) >= MIN_SECRET), key=len, reverse=True))


def _all_forms(values: list[str]) -> list[str]:
    return sorted({f for v in values for f in encoded_forms(v)}, key=len, reverse=True)


def hide_values(payload: Any, values: list[str]) -> Any:
    """`payload` as JSON values with each of `values` (longest first, and their encoded forms) masked inside its
    strings. Masking the strings, not the JSON text, also finds values with characters JSON escapes."""
    return _hide(payload, _all_forms(values)) if values else payload


def masker(values: list[str]) -> Callable[[Any], Any]:
    """`hide_values` with `values` fixed, their encoded forms worked out once: for a run's every event."""
    forms = _all_forms([v for v in values if len(v) >= MIN_SECRET])
    return (lambda payload: _hide(payload, forms)) if forms else (lambda payload: payload)


def sizing_masker(values: list[str]) -> Callable[[Any], tuple[Any, int]]:
    """`masker` that also says how long the payload is as JSON text (characters): the length it measures anyway,
    so a run's events are written out once to be masked and counted, not twice. A masked payload is no longer."""
    forms = _all_forms([v for v in values if len(v) >= MIN_SECRET])

    def hide(payload: Any) -> tuple[Any, int]:
        text = json.dumps(payload, default=str, ensure_ascii=False)
        return _hide(payload, forms, text) if forms else payload, len(text)

    return hide


def _hide(payload: Any, values: list[str], text: str | None = None) -> Any:
    text = json.dumps(payload, default=str, ensure_ascii=False) if text is None else text
    if not any(v in text for v in values):  # the usual case (a token, a step event): one pass, no copy (F-1)
        return payload
    plain = json.loads(text)
    masked = mask_strings(plain, values)
    return payload if masked == plain else masked


def redact(text: str, values: list[str]) -> str:
    for v in _all_forms(values):
        text = text.replace(v, "***")
    return text
