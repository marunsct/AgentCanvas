"""External secret references (SEC-7b): a project secret whose value lives in a secret manager, read when the
server loads the project's secrets and again every `AGENTCANVAS_SECRET_REF_TTL_S`. The value is never stored: only
the reference is (`Secret.reference`), and the value is held in memory like a decrypted secret, so it is masked in
runs, traces and logs the same way.

| reference | where the value is read |
|---|---|
| `vault://<mount>/<path>#<field>` | HashiCorp Vault KV version 2 at the server's `VAULT_ADDR` |
| `azurekv://<vault>/<name>[/<version>]` | Azure Key Vault (`<vault>.vault.azure.net`, or a full Key Vault host name) |
| `awssm://<region>/<name>[#<key>]` | AWS Secrets Manager (`GetSecretValue`; the name may have slashes) |
| `gcpsm://<project>/<secret>[/<version>][#<key>]` | Google Secret Manager (version `latest` unless named) |

`#<key>` picks one field of a value that is a JSON object (a Vault secret always is: with one field, it may be left
out). Credentials are the server's, from the environment, with the names the vendors' tools use (as for the master
keys, `security/kms_http.py`): `VAULT_TOKEN` or `VAULT_K8S_ROLE` (with `VAULT_NAMESPACE`, `VAULT_CACERT`); Azure's
`AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and a secret, workload identity or managed identity; AWS's credential chain
(botocore, in the API image); Google's application default credentials (google-auth, in the API image).

**Which references are allowed.** The server's credentials may read far more than one organisation's secrets, so a
reference is refused unless it starts with one of `AGENTCANVAS_SECRET_REFS` (empty, the default: references are
off). `{org}` in an entry stands for the organisation's id, so one server can give each organisation its own corner:
`vault://secret/agentcanvas/{org}/`. An entry that does not end in `/` matches itself and what lies under it. Every
read checks the list again, so narrowing it takes effect at the next read.

**Where it connects.** Vault is the operator's own address (`VAULT_ADDR`), never part of a reference; the cloud
hosts are fixed (`secretsmanager.<region>.amazonaws.com`, `secretmanager.googleapis.com`, `<vault>.vault.azure.net`
and the sovereign clouds' Key Vault hosts). Each request goes through the pinned-address HTTP client
(`adapters/langchain/pinned.py`): never a link-local or cloud metadata address, and only public addresses for the
cloud services in the hosted edition. Tokens come from the identity endpoints the vendors' own libraries use.

**When a read fails.** A refusal (the provider answered 4xx: no access, no such secret) drops the value: runs that
need it fail as for a secret that is not set, and the Secrets page says why. A provider that is down or slow (5xx,
no answer) keeps the last value read for up to `STALE_MAX_S`, so an outage does not stop every run at once. A
failure is tried again after `RETRY_S`. Errors name the service and its status or error code, never the value or a
token.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import ssl
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from agentcanvas.log import get_logger

log = get_logger(__name__)

SCHEMES = ("vault", "azurekv", "awssm", "gcpsm")
NAMES = {
    "vault": "HashiCorp Vault", "azurekv": "Azure Key Vault", "awssm": "AWS Secrets Manager",
    "gcpsm": "Google Secret Manager",
}  # fmt: skip
TIMEOUT_S = 10.0
RETRY_S = 30.0  # a failed read is tried again after this
STALE_MAX_S = 3600.0  # a provider that is down: the last value read is used for at most this long
MAX_REFERENCE = 1000
MAX_VALUE = 65536  # as a stored secret
MAX_BODY = 1 << 20
MIN_VALUE = 6  # services/secrets.py MIN_SECRET: shorter values could not be masked in outputs
MAX_CACHED = 10_000
CONCURRENCY = 8  # reads in flight at once

_SEGMENT = re.compile(r"[A-Za-z0-9_.+=@-]{1,256}")
_KEY = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_AWS_REGION = re.compile(r"[a-z]{2}(-[a-z]+)+-\d{1,2}")
_GCP_PROJECT = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_GCP_SECRET = re.compile(r"[A-Za-z0-9_-]{1,255}")
_GCP_VERSION = re.compile(r"latest|[0-9]{1,20}")
_AZURE_VAULT = re.compile(r"[A-Za-z][A-Za-z0-9-]{1,22}[A-Za-z0-9]")
_AZURE_NAME = re.compile(r"[A-Za-z0-9-]{1,127}")
# the Key Vault hosts of the public and sovereign clouds (secrets: not the Managed HSM ones, which hold keys only)
AZURE_VAULT_HOSTS = (".vault.azure.net", ".vault.azure.cn", ".vault.usgovcloudapi.net", ".vault.microsoftazure.de")
GCP_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
K8S_TOKEN = "/var/run/secrets/kubernetes.io/serviceaccount/token"


class RefError(Exception):
    """A reference could not be read; the message is safe to show (service, status, error code). `refused`: the
    provider answered that it will not give it (4xx), as opposed to being unreachable or failing."""

    def __init__(self, message: str, refused: bool = True):
        super().__init__(message)
        self.refused = refused


@dataclass(frozen=True)
class Ref:
    scheme: str
    parts: tuple[str, ...]
    key: str | None = None

    @property
    def location(self) -> str:
        """The reference without its `#key`: what the allow-list is matched against."""
        return f"{self.scheme}://{'/'.join(self.parts)}"

    @property
    def text(self) -> str:
        return self.location + (f"#{self.key}" if self.key else "")


def _azure_host(vault: str) -> str:
    """A vault's name (`myvault`) or a Key Vault host name -> the host name; ValueError for any other host."""
    vault = vault.lower()
    if "." not in vault:
        if not _AZURE_VAULT.fullmatch(vault):
            raise ValueError("an Azure Key Vault's name has 3 to 24 letters, digits and hyphens")
        return vault + ".vault.azure.net"
    name, _, _ = vault.partition(".")
    if not vault.endswith(AZURE_VAULT_HOSTS) or not _AZURE_VAULT.fullmatch(name) or vault.count(".") != 3:
        raise ValueError("an azurekv: reference names a Key Vault: <vault> or <vault>.vault.azure.net")
    return vault


def parse(text: str) -> Ref:
    """A reference as a person typed it -> `Ref`; ValueError (a message to show) for anything else."""
    text = text.strip()
    if len(text) > MAX_REFERENCE:
        raise ValueError(f"a reference is at most {MAX_REFERENCE} characters")
    scheme, sep, rest = text.partition("://")
    if not sep or scheme not in SCHEMES:
        raise ValueError("a reference starts with vault://, azurekv://, awssm:// or gcpsm://")
    location, _, key = rest.partition("#")
    if key and not _KEY.fullmatch(key):
        raise ValueError("the part after # is a field name: letters, digits, '_', '.' and '-'")
    parts = location.split("/")
    if any(p in (".", "..") or not _SEGMENT.fullmatch(p) for p in parts):
        raise ValueError("each part of a reference's path is letters, digits and _ . + = @ - (no empty parts)")
    if scheme == "vault":
        if len(parts) < 2:
            raise ValueError(
                "a vault: reference is vault://<mount>/<path>#<field>, e.g. vault://secret/app/db#password"
            )
    elif scheme == "azurekv":
        if len(parts) not in (2, 3) or not all(_AZURE_NAME.fullmatch(p) for p in parts[1:]):
            raise ValueError("an azurekv: reference is azurekv://<vault>/<secret name>[/<version>]")
        parts = [_azure_host(parts[0]), *parts[1:]]
    elif scheme == "awssm":
        if len(parts) < 2 or not _AWS_REGION.fullmatch(parts[0]):
            raise ValueError("an awssm: reference is awssm://<region>/<secret name>, e.g. awssm://eu-west-1/prod/db")
    else:
        if (
            len(parts) not in (2, 3) or not _GCP_PROJECT.fullmatch(parts[0]) or not _GCP_SECRET.fullmatch(parts[1])
            or (len(parts) == 3 and not _GCP_VERSION.fullmatch(parts[2]))
        ):  # fmt: skip
            raise ValueError("a gcpsm: reference is gcpsm://<project>/<secret>[/<version or latest>]")
    return Ref(scheme, tuple(parts), key or None)


def _pattern(entry: str, org_id: str) -> str:
    entry = entry.strip().replace("{org}", org_id)
    if entry.startswith("azurekv://"):  # a vault's short name means its host, as in a reference
        head, sep, tail = entry.removeprefix("azurekv://").partition("/")
        try:
            entry = "azurekv://" + _azure_host(head) + sep + tail if head else entry
        except ValueError:
            pass
    return entry


def allowed(ref: Ref, entries: list[str], org_id: str) -> bool:
    """`ref` starts with one of the server's `AGENTCANVAS_SECRET_REFS` entries (`{org}`: the organisation's id), at
    a boundary between parts: `vault://secret/org_1` does not let `vault://secret/org_10/x` through."""
    location = ref.location
    for entry in entries:
        pattern = _pattern(entry, org_id)
        if not pattern or "://" not in pattern:
            continue
        if pattern.endswith("/") and location.startswith(pattern):
            return True
        if location == pattern or location.startswith(pattern + "/"):
            return True
    return False


def _json(r: httpx.Response) -> dict[str, Any]:
    if len(r.content) > MAX_BODY:
        return {}
    try:
        body = r.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _failed(what: str, r: httpx.Response, code: Any = None) -> RefError:
    code = str(code)[:80] if code else None
    refused = 400 <= r.status_code < 500 and r.status_code not in (408, 429)  # throttled or slow: try again
    return RefError(f"{what} answered {r.status_code}" + (f" ({code})" if code else ""), refused)


def _pick(raw: str, key: str | None, what: str) -> str:
    """The value, or one field of it when it is a JSON object and `key` names it."""
    if key is None:
        return raw
    try:
        obj = json.loads(raw)
    except ValueError:
        obj = None
    if not isinstance(obj, dict):
        raise RefError(f"{what}: the value is not a JSON object, so it has no field '{key}'")
    return _field(obj, key, what)


def _field(obj: dict[str, Any], key: str, what: str) -> str:
    value = obj.get(key)
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise RefError(f"{what}: the secret has no text field '{key}'")
    return str(value)


def _checked(value: str, ref: Ref) -> str:
    if len(value) < MIN_VALUE:
        raise RefError(f"{ref.location}: the value has fewer than {MIN_VALUE} characters, so outputs could not hide it")
    if len(value) > MAX_VALUE:
        raise RefError(f"{ref.location}: the value is longer than 64 KB")
    return value


@dataclass
class _Entry:
    value: str | None
    error: str | None
    until: float  # monotonic: read again from then
    read_at: float  # monotonic: when the value was last read


def default_client(kind: str, public_only: bool, env: Mapping[str, str]) -> httpx.AsyncClient:
    """The pinned-address client a read goes through: `kind` "vault" (the operator's VAULT_ADDR: any address but a
    link-local or metadata one, with VAULT_CACERT when set) or "cloud" (public addresses only in the hosted edition,
    never a metadata one elsewhere, where private endpoints such as AWS PrivateLink are common). No redirects."""
    from agentcanvas.adapters.langchain import pinned

    if kind == "vault" and (cafile := env.get("VAULT_CACERT")):
        import httpcore

        context = ssl.create_default_context(cafile=cafile)
        transport = pinned._transport(httpx, httpcore, True, verify=context)
        return httpx.AsyncClient(transport=transport, timeout=TIMEOUT_S, follow_redirects=False)
    if kind == "cloud" and public_only:
        return pinned.public_async_client(timeout=TIMEOUT_S, follow_redirects=False)
    return pinned.no_metadata_async_client(timeout=TIMEOUT_S, follow_redirects=False)


class Resolver:
    """Reads references and keeps each value for `ttl_s` (per organisation and reference). `allow`: the server's
    `AGENTCANVAS_SECRET_REFS`. Tests replace `client` (a factory of HTTP clients), `azure`, `aws_credentials` and
    `gcp_token` with fakes; nothing here reaches a real provider unless the server is configured for one."""

    def __init__(
        self, allow: list[str], ttl_s: float = 300.0, public_only: bool = False, env: Mapping[str, str] | None = None,
    ):  # fmt: skip
        self.allow, self.ttl_s, self.public_only = list(allow), ttl_s, public_only
        self.env: Mapping[str, str] = os.environ if env is None else env
        self.client: Callable[[str], httpx.AsyncClient] = lambda kind: default_client(kind, self.public_only, self.env)
        self.azure: Any = None  # kms_http.AzureCredential, made on first use
        self.aws_credentials: Callable[[], Any] | None = None  # botocore credentials; None: botocore's own chain
        self.gcp_token: Callable[[], str] | None = None  # an access token; None: application default credentials
        self._cache: dict[tuple[str, str], _Entry] = {}
        self._vault_token: tuple[str, float] | None = None
        self._aws: Any = None
        self._gcp: Any = None
        self._lock = threading.Lock()
        self._semaphore: asyncio.Semaphore | None = None

    @property
    def enabled(self) -> bool:
        return any(e.strip() for e in self.allow)

    def check(self, org_id: str, text: str) -> Ref:
        """The parsed reference if this organisation may use it; ValueError (a message to show) otherwise."""
        ref = parse(text)
        if not self.enabled:
            raise ValueError(
                "this server does not read secrets from a secret manager: its operator lists the references it "
                "allows in AGENTCANVAS_SECRET_REFS"
            )
        if not allowed(ref, self.allow, org_id):
            raise ValueError(
                f"this server does not allow references to {ref.location}: the ones it allows are listed in "
                "AGENTCANVAS_SECRET_REFS (ask its operator)"
            )
        return ref

    def due(self, org_id: str, text: str) -> float | None:
        """When (monotonic) the reference is to be read again; None: never read here."""
        entry = self._cache.get((org_id, text))
        return entry.until if entry else None

    def error(self, org_id: str, text: str) -> str | None:
        """Why the last read here failed (None: it worked, or it was not read yet)."""
        entry = self._cache.get((org_id, text))
        return entry.error if entry else None

    async def resolve(self, org_id: str, text: str, fresh: bool = False) -> str:
        """The reference's value: from memory while it is fresh, else read (`fresh`: read now, keep no stale value).
        Raises RefError (a refused or invalid reference included)."""
        try:
            ref = self.check(org_id, text)
        except ValueError as e:
            raise RefError(str(e)) from e
        key, now = (org_id, text), time.monotonic()
        entry = self._cache.get(key)
        if not fresh and entry is not None and entry.until > now:
            if entry.value is not None:
                return entry.value
            raise RefError(entry.error or "not read yet")
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(CONCURRENCY)
        try:
            async with self._semaphore:
                value = _checked(await self._read(ref), ref)
        except Exception as exc:  # a client library's own errors too: never the value
            failure = exc if isinstance(exc, RefError) else RefError(_describe(exc, ref), refused=False)
            why = str(failure)
            if entry is None or entry.error != why:
                log.warning("secret.reference_unread", scheme=ref.scheme, reference=ref.location, error=why)
            stale = entry is not None and entry.value is not None and not fresh and not failure.refused
            if stale and entry is not None and now - entry.read_at < STALE_MAX_S:
                self._remember(key, _Entry(entry.value, why, now + RETRY_S, entry.read_at))
                return entry.value  # type: ignore[return-value]
            self._remember(key, _Entry(None, why, now + RETRY_S, now))
            raise failure from exc
        self._remember(key, _Entry(value, None, now + self.ttl_s, now))
        return value

    def _remember(self, key: tuple[str, str], entry: _Entry) -> None:
        self._cache.pop(key, None)
        self._cache[key] = entry
        while len(self._cache) > MAX_CACHED:
            self._cache.pop(next(iter(self._cache)))

    async def _read(self, ref: Ref) -> str:
        if ref.scheme == "vault":
            return await self._vault(ref)
        if ref.scheme == "azurekv":
            return await self._azure(ref)
        if ref.scheme == "awssm":
            return await self._aws_read(ref)
        return await self._gcp_read(ref)

    # ------------------------------------------------------------------------------------------ Vault (KV v2) ----
    def _vault_headers(self, token: str | None) -> dict[str, str]:
        headers = {"X-Vault-Request": "true"}
        if token:
            headers["X-Vault-Token"] = token
        if ns := self.env.get("VAULT_NAMESPACE"):
            headers["X-Vault-Namespace"] = ns
        return headers

    async def _vault_login(self, addr: str, fresh: bool) -> str:
        if token := self.env.get("VAULT_TOKEN"):
            return token
        role = self.env.get("VAULT_K8S_ROLE")
        if not role:
            raise RefError("vault: references need VAULT_TOKEN or VAULT_K8S_ROLE (Kubernetes auth) on the server")
        if not fresh and self._vault_token and self._vault_token[1] > time.time() + 30:
            return self._vault_token[0]
        path = self.env.get("VAULT_K8S_TOKEN_FILE", K8S_TOKEN)
        jwt = (await asyncio.to_thread(Path(path).read_text)).strip()
        mount = self.env.get("VAULT_K8S_AUTH_PATH", "kubernetes").strip("/")
        async with self.client("vault") as http:
            r = await http.post(f"{addr}/v1/auth/{mount}/login", json={"role": role, "jwt": jwt},
                                headers=self._vault_headers(None))  # fmt: skip
        auth = _json(r).get("auth")
        if r.status_code != 200 or not isinstance(auth, dict) or not isinstance(auth.get("client_token"), str):
            raise _failed("Vault (Kubernetes login)", r, _vault_error(r))
        self._vault_token = (auth["client_token"], time.time() + float(auth.get("lease_duration") or 300))
        return self._vault_token[0]

    async def _vault(self, ref: Ref) -> str:
        addr = self.env.get("VAULT_ADDR", "").rstrip("/")
        if not addr.startswith(("https://", "http://")):
            raise RefError("vault: references need VAULT_ADDR (the Vault server's address) on the server")
        mount, path = ref.parts[0], "/".join(ref.parts[1:])
        url = f"{addr}/v1/{mount}/data/{path}"
        r: httpx.Response | None = None
        for attempt in (0, 1):
            token = await self._vault_login(addr, fresh=attempt == 1)
            async with self.client("vault") as http:
                r = await http.get(url, headers=self._vault_headers(token))
            if r.status_code == 403 and attempt == 0 and not self.env.get("VAULT_TOKEN"):
                continue  # a Kubernetes-auth token expired early: log in once more
            break
        assert r is not None
        if r.status_code != 200:
            raise _failed("Vault", r, _vault_error(r))
        data = _json(r).get("data")
        fields = data.get("data") if isinstance(data, dict) else None
        if not isinstance(fields, dict):
            raise RefError("Vault answered without a secret (is the mount a KV version 2 engine?)")
        if ref.key is not None:
            return _field(fields, ref.key, ref.location)
        if len(fields) != 1:
            raise RefError(f"{ref.location} has {len(fields)} fields: name one after #, e.g. #password")
        return _field(fields, next(iter(fields)), ref.location)

    # ---------------------------------------------------------------------------------------- Azure Key Vault ----
    async def _azure(self, ref: Ref) -> str:
        if self.azure is None:
            from agentcanvas.security.kms_http import AzureCredential

            self.azure = AzureCredential(env=self.env)
        host = ref.parts[0]
        scope = "https://" + host.split(".", 1)[1] + "/.default"
        from agentcanvas.security.kms_http import KeyServiceError

        try:
            token = await asyncio.to_thread(self.azure.token, scope)
        except KeyServiceError as e:  # its message says the status and error code, never a token
            raise RefError(str(e)[:200], refused=False) from e
        url = f"https://{host}/secrets/" + "/".join(ref.parts[1:])
        async with self.client("cloud") as http:
            r = await http.get(url, params={"api-version": "7.4"}, headers={"authorization": f"Bearer {token}"})
        body = _json(r)
        if r.status_code != 200 or not isinstance(body.get("value"), str):
            error = body.get("error")
            raise _failed("Azure Key Vault", r, error.get("code") if isinstance(error, dict) else None)
        return _pick(body["value"], ref.key, ref.location)

    # ------------------------------------------------------------------------------------ AWS Secrets Manager ----
    def _aws_signed(self, url: str, body: bytes, headers: dict[str, str], region: str) -> dict[str, str]:
        try:
            from botocore.auth import SigV4Auth  # type: ignore[import-not-found]  # the kms-aws extra (API image)
            from botocore.awsrequest import AWSRequest  # type: ignore[import-not-found]
        except ImportError as e:
            raise RefError("awssm: references need botocore (the API image has it; or uv sync --extra kms-aws)") from e
        with self._lock:
            if self.aws_credentials is not None:
                credentials = self.aws_credentials()
            else:
                if self._aws is None:
                    import botocore.session  # type: ignore[import-not-found]

                    self._aws = botocore.session.get_session().get_credentials()
                credentials = self._aws
        if credentials is None:
            raise RefError("awssm: references need AWS credentials on the server (none were found)")
        frozen = credentials.get_frozen_credentials() if hasattr(credentials, "get_frozen_credentials") else credentials
        request = AWSRequest(method="POST", url=url, data=body, headers=headers)
        SigV4Auth(frozen, "secretsmanager", region).add_auth(request)
        return dict(request.headers.items())

    async def _aws_read(self, ref: Ref) -> str:
        region, name = ref.parts[0], "/".join(ref.parts[1:])
        host = f"secretsmanager.{region}.amazonaws.com" + (".cn" if region.startswith("cn-") else "")
        url = f"https://{host}/"
        body = json.dumps({"SecretId": name}).encode()
        headers = {"Content-Type": "application/x-amz-json-1.1", "X-Amz-Target": "secretsmanager.GetSecretValue"}
        signed = await asyncio.to_thread(self._aws_signed, url, body, headers, region)
        async with self.client("cloud") as http:
            r = await http.post(url, content=body, headers=signed)
        answer = _json(r)
        if r.status_code != 200:
            code = str(answer.get("__type") or "").rpartition("#")[2] or None
            raise _failed("AWS Secrets Manager", r, code)
        if isinstance(answer.get("SecretString"), str):
            raw = answer["SecretString"]
        elif isinstance(answer.get("SecretBinary"), str):
            raw = _text(answer["SecretBinary"], "AWS Secrets Manager")
        else:
            raise RefError("AWS Secrets Manager answered without a value")
        return _pick(raw, ref.key, ref.location)

    # ---------------------------------------------------------------------------------- Google Secret Manager ----
    def _gcp_access_token(self) -> str:
        if self.gcp_token is not None:
            return self.gcp_token()
        with self._lock:
            try:
                import google.auth  # type: ignore[import-not-found]  # with google-cloud-kms (API image)
                import google.auth.transport.requests  # type: ignore[import-not-found]
            except ImportError as e:
                raise RefError("gcpsm: references need google-auth (the API image has it; or --extra kms-gcp)") from e
            if self._gcp is None:
                self._gcp, _ = google.auth.default(scopes=[GCP_SCOPE])
            if not self._gcp.valid:
                self._gcp.refresh(google.auth.transport.requests.Request())
            return self._gcp.token

    async def _gcp_read(self, ref: Ref) -> str:
        project, secret = ref.parts[0], ref.parts[1]
        version = ref.parts[2] if len(ref.parts) == 3 else "latest"
        token = await asyncio.to_thread(self._gcp_access_token)
        url = f"https://secretmanager.googleapis.com/v1/projects/{project}/secrets/{secret}/versions/{version}:access"
        async with self.client("cloud") as http:
            r = await http.get(url, headers={"authorization": f"Bearer {token}"})
        body = _json(r)
        payload = body.get("payload")
        if r.status_code != 200 or not isinstance(payload, dict) or not isinstance(payload.get("data"), str):
            error = body.get("error")
            raise _failed("Google Secret Manager", r, error.get("status") if isinstance(error, dict) else None)
        return _pick(_text(payload["data"], "Google Secret Manager"), ref.key, ref.location)


def _text(data: str, what: str) -> str:
    try:
        return base64.b64decode(data, validate=True).decode()
    except (ValueError, UnicodeDecodeError) as e:
        raise RefError(f"{what} answered a value that is not text") from e


def _vault_error(r: httpx.Response) -> str | None:
    errors = _json(r).get("errors")
    return str(errors[0]) if isinstance(errors, list) and errors else None


def _describe(exc: BaseException, ref: Ref) -> str:
    """A failure that is not the provider's answer (no connection, a refused address, a timeout), in safe words."""
    from agentcanvas.adapters.langchain.pinned import RefusedAddress

    what = NAMES[ref.scheme]
    if isinstance(exc, RefusedAddress) or isinstance(exc.__cause__ or exc.__context__, RefusedAddress):
        return f"{what}: {exc}"[:300]
    if isinstance(exc, httpx.TimeoutException):
        return f"{what} did not answer within {TIMEOUT_S:g} s"
    if isinstance(exc, httpx.TransportError):
        return f"{what} could not be reached ({type(exc).__name__})"
    return f"{what} failed ({type(exc).__name__})"
