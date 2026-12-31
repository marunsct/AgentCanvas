"""Envelope encryption for secrets (S11, carried over from S10).

Each organisation has a random **data key**; project secrets, webhook signing secrets, app and action connections
and every other stored credential are encrypted with it. New values use AES-256-GCM (`g1:` + nonce + ciphertext);
values written before that are Fernet tokens and stay readable. The data key is stored only **wrapped** by a master
key, which lives outside the database:

| `AGENTCANVAS_KMS_KEY` | master key |
|---|---|
| empty (dev) | derived from `AGENTCANVAS_SECRET_KEY` |
| `file:/run/secrets/master.key` | a local key file (any 32+ random characters) |
| `aws:arn:aws:kms:…:key/…` | AWS KMS (extra `kms-aws`: boto3; credentials from the environment) |
| `gcp:projects/…/cryptoKeys/…` | Google Cloud KMS (extra `kms-gcp`: google-cloud-kms) |
| `azure:https://<vault>.vault.azure.net/keys/<name>` | Azure Key Vault or Managed HSM (`kms_http.py`) |
| `vault:<mount>/<key>` | HashiCorp Vault Transit at `VAULT_ADDR` (`kms_http.py`) |

The API image installs the AWS and Google clients; Azure and Vault need nothing extra.

**An organisation's own key (BYOK).** An admin may name a key of their own (`PUT /v1/org/encryption-key`): the
organisation's data key is then wrapped by that key, reached with the server's cloud credentials (the customer grants
them wrap and unwrap on it). Revoking that access makes the organisation's secrets unreadable: requests that need
them answer 503 until access is restored. `file:` keys are never accepted from an organisation.

**Cache.** Unwrapped data keys are kept in memory for `AGENTCANVAS_KMS_CACHE_S` (default 300 s), for at most
`MAX_CACHED` organisations; a failure is remembered for `NEGATIVE_TTL_S` so a revoked key is not asked on every
request. A revoked key therefore stops working on every instance within the cache time.

**Rotation without downtime:** deploy with the new key in `AGENTCANVAS_KMS_KEY` and the old one in
`AGENTCANVAS_KMS_PREVIOUS_KEYS` (instances unwrap with either), run `python -m agentcanvas.security.kms rewrap`,
then drop the old key. Re-wrapping changes only the wrapped data keys; secrets are not re-encrypted. The same
command moves secrets written before envelope encryption onto their organisation's data key, and share links kept
in clear (before SEC-10) onto their hashed and encrypted form.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import os
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import OrgDataKey
from agentcanvas.errors import Unavailable
from agentcanvas.log import get_logger

log = get_logger(__name__)

GCM_PREFIX = b"g1:"
MAX_CACHED = 4096  # organisations whose data key is kept unwrapped in memory (least recently used dropped first)
NEGATIVE_TTL_S = 30.0
ORG_KINDS = ("aws", "gcp", "azure", "vault")  # what an organisation may name as its own key (never file:)


class MasterKey(Protocol):
    id: str

    def wrap(self, data_key: bytes) -> bytes: ...
    def unwrap(self, blob: bytes) -> bytes: ...


class KeyUnavailable(Unavailable):
    """An organisation's data key cannot be unwrapped: its master key is unknown here, or the key service refused or
    failed (a revoked customer key). 503: nothing that needs the organisation's secrets works until it is back."""


def _derived(material: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(material.encode()).digest()))


class DataCipher:
    """An organisation's data key. Encrypts with AES-256-GCM (a key derived from the data key with HKDF-SHA256, a
    random 96-bit nonce per value) and decrypts both that and the Fernet tokens written before it. Same calls as
    `Fernet`: `encrypt(bytes) -> bytes` (ASCII, so it can be kept as text) and `decrypt(bytes | str) -> bytes`,
    raising `cryptography.fernet.InvalidToken` for anything it cannot read."""

    def __init__(self, data_key: bytes):
        self._fernet = Fernet(data_key)
        raw = base64.urlsafe_b64decode(data_key)
        hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"agentcanvas data key: aes-256-gcm v1")
        self._gcm = AESGCM(hkdf.derive(raw))

    def encrypt(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return GCM_PREFIX + base64.urlsafe_b64encode(nonce + self._gcm.encrypt(nonce, data, GCM_PREFIX))

    def decrypt(self, token: bytes | str) -> bytes:
        raw = token.encode() if isinstance(token, str) else bytes(token)
        if not raw.startswith(GCM_PREFIX):
            return self._fernet.decrypt(raw)  # written before AES-256-GCM
        try:
            sealed = base64.urlsafe_b64decode(raw[len(GCM_PREFIX) :])
            return self._gcm.decrypt(sealed[:12], sealed[12:], GCM_PREFIX)
        except (InvalidTag, ValueError, binascii.Error) as e:
            raise InvalidToken from e


class LocalKey:
    """A master key from key material (a key file, or AGENTCANVAS_SECRET_KEY in development)."""

    def __init__(self, material: str):
        if len(material) < 32:
            raise ValueError("a local master key needs at least 32 characters")
        self.id = "local:" + hashlib.sha256(material.encode()).hexdigest()[:16]
        self._f = _derived("agentcanvas-master:" + material)

    def wrap(self, data_key: bytes) -> bytes:
        return self._f.encrypt(data_key)

    def unwrap(self, blob: bytes) -> bytes:
        return self._f.decrypt(blob)


def _client_missing(setting: str, spec: str, extra: str, package: str, error: ImportError) -> RuntimeError:
    """The server cannot start without its master key: say which setting needs which package."""
    kind = spec.partition(":")[0]
    return RuntimeError(
        f"{setting} names a {kind}: master key, but the {package} package is not installed ({error}). "
        f"Use the AgentCanvas API image (it includes it), or install the '{extra}' extra: uv sync --extra {extra}"
    )


class AwsKmsKey:
    """`context`: an encryption context sent with every call (an organisation's own key carries its id, so the key
    policy can require it: `kms:EncryptionContext:agentcanvas:org`)."""

    def __init__(self, arn: str, client: Any = None, context: dict[str, str] | None = None):
        if client is None:
            import boto3  # type: ignore[import-not-found]  # the kms-aws extra

            # the region the key is in (arn:aws:kms:<region>:…), so the server needs no AWS_REGION, or another one
            parts = arn.split(":")
            client = boto3.client("kms", region_name=(parts[3] if len(parts) > 3 else "") or None)
        self.id, self.arn, self._kms = "aws:" + arn, arn, client
        self._extra: dict[str, Any] = {"EncryptionContext": context} if context else {}

    def wrap(self, data_key: bytes) -> bytes:
        return self._kms.encrypt(KeyId=self.arn, Plaintext=data_key, **self._extra)["CiphertextBlob"]

    def unwrap(self, blob: bytes) -> bytes:
        return self._kms.decrypt(KeyId=self.arn, CiphertextBlob=blob, **self._extra)["Plaintext"]


class GcpKmsKey:
    """`aad`: additional authenticated data bound to every wrapped key (an organisation's own key: its id)."""

    def __init__(self, name: str, client: Any = None, aad: bytes = b""):
        if client is None:
            from google.cloud import kms  # type: ignore[import-not-found]  # the kms-gcp extra

            client = kms.KeyManagementServiceClient()
        self.id, self.name, self._kms = "gcp:" + name, name, client
        self._extra: dict[str, Any] = {"additional_authenticated_data": aad} if aad else {}

    def wrap(self, data_key: bytes) -> bytes:
        return self._kms.encrypt(request={"name": self.name, "plaintext": data_key, **self._extra}).ciphertext

    def unwrap(self, blob: bytes) -> bytes:
        return self._kms.decrypt(request={"name": self.name, "ciphertext": blob, **self._extra}).plaintext


def master_key(spec: str, secret_key: str, setting: str = "AGENTCANVAS_KMS_KEY") -> MasterKey:
    """`AGENTCANVAS_KMS_KEY` (or an entry of `AGENTCANVAS_KMS_PREVIOUS_KEYS`, named by `setting`) -> the master key."""
    if not spec:
        return LocalKey(secret_key.ljust(32, "\0"))  # development default; short dev keys are padded
    kind, _, ref = spec.partition(":")
    if kind == "file":
        return LocalKey(Path(ref).read_text().strip())
    if kind in ("aws", "gcp"):
        return _cloud_key(kind, ref, setting, spec)
    if kind == "azure":
        from agentcanvas.security.kms_http import AzureKeyVaultKey

        return AzureKeyVaultKey(ref)
    if kind == "vault":
        from agentcanvas.security.kms_http import VaultTransitKey

        return VaultTransitKey(ref)
    raise ValueError(f"{setting} must start with file:, aws:, gcp:, azure: or vault: (got '{kind}:…')")


def _cloud_key(kind: str, ref: str, setting: str, spec: str, org_id: str = "") -> MasterKey:
    try:
        if kind == "aws":
            return AwsKmsKey(ref, context={"agentcanvas:org": org_id} if org_id else None)
        return GcpKmsKey(ref, aad=org_id.encode())
    except ImportError as e:
        extra, package = ("kms-aws", "boto3") if kind == "aws" else ("kms-gcp", "google-cloud-kms")
        raise _client_missing(setting, spec, extra, package, e) from e


def org_master_key(spec: str, org_id: str, allowed: tuple[str, ...] | list[str] = ORG_KINDS) -> MasterKey:
    """An organisation's own key (BYOK) from what its admin typed: `aws:`, `gcp:`, `azure:` or `vault:` (as far as
    `allowed`, the server's `AGENTCANVAS_KMS_ORG_KEYS`, permits). Never `file:` (a path on the server). AWS and
    Google calls carry the organisation's id (encryption context / additional authenticated data)."""
    spec = spec.strip()
    kind, _, ref = spec.partition(":")
    if kind not in ORG_KINDS or kind not in allowed or not ref:
        kinds = ", ".join(f"{k}:" for k in ORG_KINDS if k in allowed) or "none (this server does not allow it)"
        raise ValueError(f"an organisation's key starts with {kinds}")
    if len(spec) > 500:
        raise ValueError("an organisation's key reference is at most 500 characters")
    if kind in ("aws", "gcp"):
        prefix = "arn:aws:kms:" if kind == "aws" else "projects/"
        if not ref.startswith(prefix) or any(c.isspace() for c in ref):
            raise ValueError(f"a {kind}: key is {prefix}…")
        return _cloud_key(kind, ref, "the organisation's key", spec, org_id)
    if kind == "azure":
        from agentcanvas.security.kms_http import AzureKeyVaultKey

        return AzureKeyVaultKey(ref)
    from agentcanvas.security.kms_http import VaultTransitKey

    return VaultTransitKey(ref)


def describe(exc: BaseException) -> str:
    """Why a key could not be used, in words safe to show an admin: our own messages, a cloud SDK's error code."""
    from agentcanvas.security.kms_http import KeyServiceError

    if isinstance(exc, KeyServiceError | ValueError | KeyUnavailable):
        return str(exc)[:300]
    response = getattr(exc, "response", None)  # botocore's ClientError
    if isinstance(response, dict) and isinstance(response.get("Error"), dict):
        return f"AWS KMS refused it ({response['Error'].get('Code', 'error')})"
    if isinstance(exc, InvalidToken):
        return "the key could not unwrap the organisation's data key (another key wrapped it)"
    return f"the key service failed ({type(exc).__name__})"


@dataclass(frozen=True)
class _Wrapped:
    """An organisation's data key as `org_data_key` keeps it (wrapped by a master key)."""

    org_id: str
    master_key_id: str
    master_spec: str | None
    wrapped_key: bytes


@dataclass
class _Cached:
    cipher: DataCipher | None
    error: str | None
    until: float


class Keyring:
    """Organisation data keys: created on first use, unwrapped and cached for `cache_s` seconds."""

    def __init__(
        self,
        current: MasterKey,
        previous: list[MasterKey] | None = None,
        legacy_secret_key: str = "",
        cache_s: float = 300.0,
        org_kinds: tuple[str, ...] | list[str] = ORG_KINDS,
        org_master: Callable[[str, str], MasterKey] | None = None,
    ):
        self.current = current
        self.masters = {k.id: k for k in [*(previous or []), current]}
        # secrets written before envelope encryption (S10 and earlier): Fernet from AGENTCANVAS_SECRET_KEY
        self.legacy = _derived(legacy_secret_key)
        self.cache_s, self.org_kinds = cache_s, tuple(org_kinds)
        # (spec, org id) -> the organisation's own key; tests replace it with fakes
        self.org_master = org_master or (lambda spec, org_id: org_master_key(spec, org_id, self.org_kinds))
        self._org_masters: dict[tuple[str, str], MasterKey] = {}
        self._cache: OrderedDict[str, _Cached] = OrderedDict()
        self._locks: dict[str, asyncio.Lock] = {}
        # organisations' data keys as stored (wrapped, so nothing secret): what `cached` unwraps without the database
        self._wrapped: dict[str, _Wrapped] = {}

    @classmethod
    def from_settings(cls, settings: Any) -> Keyring:
        older = "AGENTCANVAS_KMS_PREVIOUS_KEYS"
        previous = [master_key(spec, settings.secret_key, older) for spec in settings.kms_previous_keys]
        return cls(
            master_key(settings.kms_key, settings.secret_key), previous, settings.secret_key,
            cache_s=float(getattr(settings, "kms_cache_s", 300)),
            org_kinds=tuple(getattr(settings, "kms_org_keys", ORG_KINDS)),
        )  # fmt: skip

    # ------------------------------------------------------------------------------------------ the cache ----
    def forget(self, org_id: str | None = None) -> None:
        """Drop cached data keys (one organisation's, or all): the next use unwraps again."""
        if org_id is None:
            self._cache.clear()
        else:
            self._cache.pop(org_id, None)

    def _cached(self, org_id: str) -> _Cached | None:
        found = self._cache.get(org_id)
        if found is None:
            return None
        if found.until <= time.monotonic():
            self._cache.pop(org_id, None)
            return None
        self._cache.move_to_end(org_id)
        return found

    def _keep(self, org_id: str, entry: _Cached) -> None:
        self._cache[org_id] = entry
        self._cache.move_to_end(org_id)
        while len(self._cache) > MAX_CACHED:
            self._cache.popitem(last=False)
        if len(self._locks) > MAX_CACHED:  # locks of organisations no longer cached and not being unwrapped
            for k in [k for k, lock in self._locks.items() if k not in self._cache and not lock.locked()]:
                del self._locks[k]

    @staticmethod
    def _hit(entry: _Cached) -> DataCipher:
        if entry.cipher is None:
            raise KeyUnavailable(entry.error or "the organisation's data key cannot be unwrapped")
        return entry.cipher

    def due(self, org_id: str) -> float:
        """When (monotonic) what this organisation's data key decrypted must not be used any more without unwrapping the
        key again: when it leaves the cache (whoever wraps it: another server may just have changed that)."""
        entry = self._cache.get(org_id)
        return entry.until if entry is not None else time.monotonic()

    # -------------------------------------------------------------------------------------- master keys ----
    def master_of(self, row: OrgDataKey | _Wrapped) -> MasterKey:
        """The master key that wrapped this data key (raises KeyUnavailable when this server does not have it)."""
        if row.master_spec:
            found = self._org_masters.get((row.master_spec, row.org_id))
            if found is None:
                try:
                    found = self.org_master(row.master_spec, row.org_id)
                except Exception as e:  # a bad reference or a missing client: the key is unusable
                    raise KeyUnavailable(
                        f"the encryption key of organisation '{row.org_id}' cannot be used here: {describe(e)}"
                    ) from e
                self._org_masters[(row.master_spec, row.org_id)] = found
            return found
        master = self.masters.get(row.master_key_id)
        if master is None:
            raise KeyUnavailable(
                f"the data key of organisation '{row.org_id}' is wrapped by '{row.master_key_id}', which is neither "
                "AGENTCANVAS_KMS_KEY nor in AGENTCANVAS_KMS_PREVIOUS_KEYS"
            )
        return master

    async def _unwrap(self, row: OrgDataKey) -> bytes:
        self._remember(row)
        master = self.master_of(row)
        try:
            return await asyncio.to_thread(master.unwrap, row.wrapped_key)
        except Exception as e:  # InvalidToken, a KMS client's own errors, HTTP
            own = " (the organisation's own key: has its access been revoked?)" if row.master_spec else ""
            raise KeyUnavailable(
                f"the data key of organisation '{row.org_id}' could not be unwrapped by {master.id}{own}: {describe(e)}"
            ) from e

    # ----------------------------------------------------------------------------------------- data keys ----
    async def cipher(self, session: AsyncSession, org_id: str) -> DataCipher:
        """The organisation's data key (created and wrapped by the server's master key on first use). Raises
        KeyUnavailable (503) when it cannot be unwrapped."""
        if (entry := self._cached(org_id)) is not None:
            return self._hit(entry)
        lock = self._locks.setdefault(org_id, asyncio.Lock())
        async with lock:
            if (entry := self._cached(org_id)) is not None:
                return self._hit(entry)
            try:
                data_key = await self._data_key(session, org_id)
            except KeyUnavailable as e:
                log.warning("kms.data_key_unavailable", org_id=org_id, error=str(e))
                self._keep(org_id, _Cached(None, str(e), time.monotonic() + min(NEGATIVE_TTL_S, self.cache_s)))
                raise
            entry = _Cached(DataCipher(data_key), None, time.monotonic() + self.cache_s)
            self._keep(org_id, entry)
            return self._hit(entry)

    fernet = cipher  # the name callers used before AES-256-GCM: same object, same calls

    # ------------------------------------------------------------- without waiting (SEC-8: run content) ----
    def _remember(self, row: OrgDataKey) -> None:
        self._wrapped[row.org_id] = _Wrapped(row.org_id, row.master_key_id, row.master_spec, bytes(row.wrapped_key))

    def known(self, org_id: str) -> bool:
        """The organisation's data key is in the cache (unwrapped, or known to be unavailable for a while)."""
        return self._cached(org_id) is not None

    def cached(self, org_id: str) -> DataCipher:
        """The organisation's data key, without awaiting: for the column types that encrypt run content, which run
        inside the database driver's synchronous code. From the cache; else unwrapped here, blocking, from the
        wrapped key this server read before (`load_wrapped`, `cipher`). Raises KeyUnavailable when it has neither,
        or when the key cannot be unwrapped (a revoked organisation key)."""
        if (entry := self._cached(org_id)) is not None:
            return self._hit(entry)
        row = self._wrapped.get(org_id)
        if row is None:
            raise KeyUnavailable(f"the data key of organisation '{org_id}' has not been read on this server yet")
        try:
            master = self.master_of(row)
            data_key = master.unwrap(row.wrapped_key)
        except Exception as e:
            own = " (the organisation's own key: has its access been revoked?)" if row.master_spec else ""
            error = f"the data key of organisation '{org_id}' could not be unwrapped{own}: {describe(e)}"
            log.warning("kms.data_key_unavailable", org_id=org_id, error=error)
            self._keep(org_id, _Cached(None, error, time.monotonic() + min(NEGATIVE_TTL_S, self.cache_s)))
            raise KeyUnavailable(error) from e
        entry = _Cached(DataCipher(data_key), None, time.monotonic() + self.cache_s)
        self._keep(org_id, entry)
        return self._hit(entry)

    async def load_wrapped(self, session: AsyncSession) -> int:
        """Read every organisation's wrapped data key (no key service is asked): `cached` can then unwrap any of them.
        Returns how many. Background work reads run content of any organisation."""
        rows = (await session.scalars(select(OrgDataKey))).all()
        for row in rows:
            self._remember(row)
        return len(rows)

    async def _data_key(self, session: AsyncSession, org_id: str) -> bytes:
        row = await session.get(OrgDataKey, org_id, populate_existing=True)
        if row is not None:
            return await self._unwrap(row)
        data_key = Fernet.generate_key()
        wrapped = await asyncio.to_thread(self.current.wrap, data_key)
        try:
            async with session.begin_nested():
                session.add(OrgDataKey(org_id=org_id, master_key_id=self.current.id, wrapped_key=wrapped))
            await session.commit()
        except IntegrityError:  # another instance created it first: use theirs
            row = await session.get(OrgDataKey, org_id, populate_existing=True)
            assert row is not None
            return await self._unwrap(row)
        self._wrapped[org_id] = _Wrapped(org_id, self.current.id, None, bytes(wrapped))
        return data_key

    # ------------------------------------------------------------------- an organisation's own key (BYOK) ----
    async def use_org_key(self, session: AsyncSession, org_id: str, spec: str | None) -> OrgDataKey:
        """Wrap the organisation's data key with its own key (`spec`), or with the server's master key again (None).
        The key is tried first (wrap and unwrap a random value): a key that does not work changes nothing (raises
        ValueError saying why). The data key itself stays the same, so nothing needs re-encrypting."""
        await self.cipher(session, org_id)  # make sure a data key exists, and that it can be unwrapped now
        row = await session.get(OrgDataKey, org_id, populate_existing=True)
        assert row is not None
        data_key = await self._unwrap(row)
        if spec is None:
            target: MasterKey = self.current
        else:
            try:
                target = self.org_master(spec, org_id)
            except Exception as e:  # what we refuse, or a cloud client that cannot be made (no credentials, no region)
                raise ValueError(describe(e)) from e
        await self._probe(target)
        try:
            row.wrapped_key = await asyncio.to_thread(target.wrap, data_key)
        except Exception as e:
            raise ValueError(f"the key could not wrap the organisation's data key: {describe(e)}") from e
        row.master_spec = spec.strip() if spec else None
        row.master_key_id, row.rotated_at = target.id, datetime.now(UTC)
        await session.commit()
        self._org_masters = {k: v for k, v in self._org_masters.items() if k[1] != org_id}
        self._remember(row)
        self.forget(org_id)
        return row

    async def rewrap_org(self, session: AsyncSession, org_id: str) -> OrgDataKey:
        """Wrap the organisation's data key again with the key it uses (its newest version, after a rotation)."""
        row = await session.get(OrgDataKey, org_id, populate_existing=True)
        if row is None:
            await self.cipher(session, org_id)
            row = await session.get(OrgDataKey, org_id, populate_existing=True)
            assert row is not None
        data_key = await self._unwrap(row)
        target = self.master_of(row) if row.master_spec else self.current
        try:
            row.wrapped_key = await asyncio.to_thread(target.wrap, data_key)
        except Exception as e:
            raise KeyUnavailable(f"{target.id} could not wrap the organisation's data key: {describe(e)}") from e
        row.master_key_id, row.rotated_at = target.id, datetime.now(UTC)
        await session.commit()
        self._remember(row)
        self.forget(org_id)
        return row

    @staticmethod
    async def _probe(key: MasterKey) -> None:
        probe = os.urandom(32)
        try:
            back = await asyncio.to_thread(key.unwrap, await asyncio.to_thread(key.wrap, probe))
        except Exception as e:  # whatever the key service said, said safely
            raise ValueError(f"the key could not be used: {describe(e)}") from e
        if back != probe:
            raise ValueError("the key could not be used: unwrapping did not give back what was wrapped")

    async def rewrap(self, session: AsyncSession) -> int:
        """Wrap every data key the server's master key wraps with the current one; returns how many changed.
        Organisations with their own key keep it (an admin re-wraps those in Settings or the API)."""
        changed = 0
        for row in (await session.scalars(select(OrgDataKey))).all():
            if row.master_spec or row.master_key_id == self.current.id:
                continue
            data_key = await self._unwrap(row)
            row.wrapped_key = await asyncio.to_thread(self.current.wrap, data_key)
            row.master_key_id, row.rotated_at = self.current.id, datetime.now(UTC)
            self._remember(row)
            changed += 1
        await session.commit()
        return changed


async def _main(argv: list[str]) -> int:
    from agentcanvas.db.session import Database
    from agentcanvas.services.secrets import migrate_legacy
    from agentcanvas.services.share import migrate_tokens
    from agentcanvas.settings import get_settings

    if argv != ["rewrap"]:
        print("usage: python -m agentcanvas.security.kms rewrap")
        return 2
    settings = get_settings()
    keyring, db = Keyring.from_settings(settings), Database(settings.database_url)
    try:
        async with db.sessionmaker() as s:
            moved = await migrate_legacy(s, keyring)
            rewrapped = await keyring.rewrap(s)
            links = await migrate_tokens(s, keyring)
    finally:
        await db.dispose()
    print(
        f"re-wrapped {rewrapped} organisation key(s) with {keyring.current.id}; moved {moved} legacy secret(s); "
        f"moved {links} share link(s) kept in clear"
    )
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(asyncio.run(_main(sys.argv[1:])))
