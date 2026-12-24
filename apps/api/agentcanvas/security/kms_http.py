"""Master keys behind an HTTP API: Azure Key Vault (wrapKey / unwrapKey) and HashiCorp Vault's Transit engine.

Both are reached with `httpx` (no vendor SDK). Credentials come from the environment, with the names the vendors'
own tools use:

| Azure Key Vault (`azure:https://<vault>.vault.azure.net/keys/<name>`) | |
|---|---|
| client secret | `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` |
| workload identity (AKS) | `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_FEDERATED_TOKEN_FILE` |
| managed identity | none of the above (the instance metadata service; `AZURE_CLIENT_ID` picks a user-assigned one) |

| HashiCorp Vault Transit (`vault:<mount>/<key>`, e.g. `vault:transit/agentcanvas`) | |
|---|---|
| address | `VAULT_ADDR` (and `VAULT_NAMESPACE`, `VAULT_CACERT` when used) |
| token | `VAULT_TOKEN` |
| Kubernetes auth | `VAULT_K8S_ROLE` (and `VAULT_K8S_AUTH_PATH`, default `kubernetes`; `VAULT_K8S_TOKEN_FILE`) |

Errors name the operation and the service's status or error code, never a token or the key material.
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

TIMEOUT_S = 10.0
AZURE_API_VERSION = "7.4"
AZURE_ALG = "RSA-OAEP-256"
# Key Vault and Managed HSM hosts in the public and sovereign clouds: an `azure:` key must live on one of them, so a
# key reference (an organisation admin may give one) never sends the server's Azure token anywhere else
AZURE_HOSTS = (
    ".vault.azure.net", ".vault.azure.cn", ".vault.usgovcloudapi.net", ".vault.microsoftazure.de",
    ".managedhsm.azure.net", ".managedhsm.azure.cn", ".managedhsm.usgovcloudapi.net",
)  # fmt: skip
IMDS = "http://169.254.169.254/metadata/identity/oauth2/token"
K8S_TOKEN = "/var/run/secrets/kubernetes.io/serviceaccount/token"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


class KeyServiceError(RuntimeError):
    """A key service refused or failed a call; the message is safe to show (status and error code only)."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _client(transport: httpx.BaseTransport | None, verify: Any = True) -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, transport=transport, verify=verify)


def _failed(what: str, r: httpx.Response, code: str | None = None) -> KeyServiceError:
    return KeyServiceError(f"{what} answered {r.status_code}" + (f" ({code[:80]})" if code else ""))


def _json(r: httpx.Response) -> dict[str, Any]:
    try:
        body = r.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


# ---------------------------------------------------------------------------------------------- Azure Key Vault ----
def azure_key_url(ref: str) -> tuple[str, str | None]:
    """`https://<vault>.vault.azure.net/keys/<name>[/<version>]` -> (the key's address without version, version)."""
    parts = urlsplit(ref)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host.endswith(AZURE_HOSTS) or parts.port not in (None, 443):
        raise ValueError("an azure: key is https://<vault>.vault.azure.net/keys/<name> (a Key Vault or Managed HSM)")
    if parts.query or parts.fragment or parts.username or parts.password:
        raise ValueError("an azure: key address has no query, fragment or user name")
    segments = [p for p in parts.path.split("/") if p]
    if len(segments) not in (2, 3) or segments[0] != "keys" or not all(_NAME.fullmatch(p) for p in segments[1:]):
        raise ValueError("an azure: key is https://<vault>.vault.azure.net/keys/<name>[/<version>]")
    return f"https://{host}/keys/{segments[1]}", segments[2] if len(segments) == 3 else None


class AzureCredential:
    """Bearer tokens for Key Vault from the environment, cached until a minute before they expire."""

    def __init__(self, env: Mapping[str, str] | None = None, transport: httpx.BaseTransport | None = None):
        self.env = os.environ if env is None else env
        self.transport = transport
        self._tokens: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def token(self, scope: str) -> str:
        with self._lock:
            found = self._tokens.get(scope)
            if found and found[1] > time.time() + 60:
                return found[0]
            value, expires_in = self._fetch(scope)
            self._tokens[scope] = (value, time.time() + expires_in)
            return value

    def _fetch(self, scope: str) -> tuple[str, float]:
        env = self.env
        tenant, client_id = env.get("AZURE_TENANT_ID", ""), env.get("AZURE_CLIENT_ID", "")
        authority = env.get("AZURE_AUTHORITY_HOST", "https://login.microsoftonline.com").rstrip("/")
        form: dict[str, str] | None = None
        if tenant and client_id and env.get("AZURE_CLIENT_SECRET"):
            form = {"client_secret": env["AZURE_CLIENT_SECRET"]}
        elif tenant and client_id and env.get("AZURE_FEDERATED_TOKEN_FILE"):  # workload identity: read each time
            assertion = Path(env["AZURE_FEDERATED_TOKEN_FILE"]).read_text().strip()
            form = {
                "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                "client_assertion": assertion,
            }
        with _client(self.transport) as http:
            if form is not None:
                form |= {"grant_type": "client_credentials", "client_id": client_id, "scope": scope}
                r = http.post(f"{authority}/{tenant}/oauth2/v2.0/token", data=form)
                what = "Microsoft Entra ID (token)"
            else:  # managed identity
                params = {"api-version": "2018-02-01", "resource": scope.removesuffix("/.default")}
                if client_id:
                    params["client_id"] = client_id
                r = http.get(IMDS, params=params, headers={"Metadata": "true"})
                what = "the Azure instance metadata service (managed identity)"
        body = _json(r)
        if r.status_code != 200 or not isinstance(body.get("access_token"), str):
            raise _failed(what, r, str(body.get("error") or "") or None)
        return body["access_token"], float(body.get("expires_in") or 300)


class AzureKeyVaultKey:
    """A key in Azure Key Vault or Managed HSM: the data key is wrapped with RSA-OAEP-256 by the vault (the private
    key never leaves it). The wrapped blob records the key version that wrapped it, so a rotated key still unwraps."""

    def __init__(
        self, ref: str, credential: AzureCredential | None = None, transport: httpx.BaseTransport | None = None
    ):
        self.key_url, self.version = azure_key_url(ref)
        self.id = "azure:" + self.key_url
        host = urlsplit(self.key_url).hostname or ""
        self.scope = "https://" + host.split(".", 1)[1] + "/.default"  # vault.azure.net, managedhsm.azure.net…
        self.transport = transport
        self.credential = credential or AzureCredential(transport=transport)

    def _call(self, url: str, op: str, value: bytes) -> dict[str, Any]:
        token = self.credential.token(self.scope)
        with _client(self.transport) as http:
            r = http.post(
                f"{url}/{op}", params={"api-version": AZURE_API_VERSION},
                json={"alg": AZURE_ALG, "value": _b64url(value)}, headers={"authorization": f"Bearer {token}"},
            )  # fmt: skip
        body = _json(r)
        if r.status_code != 200 or not isinstance(body.get("value"), str):
            error = body.get("error")
            raise _failed(f"Azure Key Vault ({op})", r, error.get("code") if isinstance(error, dict) else None)
        return body

    def wrap(self, data_key: bytes) -> bytes:
        url = self.key_url + (f"/{self.version}" if self.version else "")
        body = self._call(url, "wrapkey", data_key)
        kid = body.get("kid") if isinstance(body.get("kid"), str) else url
        return json.dumps({"kid": kid, "value": body["value"]}).encode()

    def unwrap(self, blob: bytes) -> bytes:
        try:
            stored = json.loads(blob)
            kid, value = stored["kid"], stored["value"]
        except (ValueError, KeyError, TypeError) as e:
            raise KeyServiceError("this data key was not wrapped by Azure Key Vault") from e
        if not isinstance(kid, str) or not (kid == self.key_url or kid.startswith(self.key_url + "/")):
            raise KeyServiceError(f"this data key was wrapped by another Azure key, not {self.key_url}")
        return _unb64url(self._call(kid, "unwrapkey", _unb64url(value))["value"])


# --------------------------------------------------------------------------------------- HashiCorp Vault Transit ----
def vault_key(ref: str) -> tuple[str, str]:
    """`<mount>/<key>` (the mount may have several parts: `kv/team/transit/<key>`) -> (mount, key)."""
    mount, _, name = ref.strip("/").rpartition("/")
    if not mount or not _NAME.fullmatch(name) or not all(_NAME.fullmatch(p) for p in mount.split("/")):
        raise ValueError("a vault: key is <transit mount>/<key name>, e.g. vault:transit/agentcanvas")
    return mount, name


class VaultTransitKey:
    """A key in HashiCorp Vault's Transit engine (`/v1/<mount>/encrypt|decrypt/<key>`). The address is the server's
    `VAULT_ADDR`, never part of the key reference, so a reference cannot send the server's token elsewhere."""

    def __init__(self, ref: str, env: Mapping[str, str] | None = None, transport: httpx.BaseTransport | None = None):
        self.mount, self.name = vault_key(ref)
        self.id = f"vault:{self.mount}/{self.name}"
        self.env = os.environ if env is None else env
        addr = self.env.get("VAULT_ADDR", "").rstrip("/")
        if not addr.startswith(("https://", "http://")):
            raise ValueError("a vault: master key needs VAULT_ADDR (the Vault server's address)")
        self.addr, self.transport = addr, transport
        self._token: tuple[str, float] | None = None
        self._lock = threading.Lock()

    def _headers(self, token: str | None = None) -> dict[str, str]:
        headers = {"X-Vault-Request": "true"}
        if token:
            headers["X-Vault-Token"] = token
        if ns := self.env.get("VAULT_NAMESPACE"):
            headers["X-Vault-Namespace"] = ns
        return headers

    def _http(self) -> httpx.Client:
        return _client(self.transport, self.env.get("VAULT_CACERT") or True)

    def _login(self, fresh: bool = False) -> str:
        if token := self.env.get("VAULT_TOKEN"):
            return token
        role = self.env.get("VAULT_K8S_ROLE")
        if not role:
            raise KeyServiceError("a vault: master key needs VAULT_TOKEN or VAULT_K8S_ROLE (Kubernetes auth)")
        with self._lock:
            if not fresh and self._token and self._token[1] > time.time() + 30:
                return self._token[0]
            jwt = Path(self.env.get("VAULT_K8S_TOKEN_FILE", K8S_TOKEN)).read_text().strip()
            path = self.env.get("VAULT_K8S_AUTH_PATH", "kubernetes").strip("/")
            with self._http() as http:
                r = http.post(f"{self.addr}/v1/auth/{path}/login", json={"role": role, "jwt": jwt},
                              headers=self._headers())  # fmt: skip
            auth = _json(r).get("auth")
            if r.status_code != 200 or not isinstance(auth, dict) or not isinstance(auth.get("client_token"), str):
                raise _failed("Vault (Kubernetes login)", r, self._error(r))
            self._token = (auth["client_token"], time.time() + float(auth.get("lease_duration") or 300))
            return self._token[0]

    @staticmethod
    def _error(r: httpx.Response) -> str | None:
        errors = _json(r).get("errors")
        return str(errors[0]) if isinstance(errors, list) and errors else None

    def _call(self, op: str, body: dict[str, str]) -> dict[str, Any]:
        url = f"{self.addr}/v1/{self.mount}/{op}/{self.name}"
        for attempt in (0, 1):
            with self._http() as http:
                r = http.post(url, json=body, headers=self._headers(self._login(fresh=attempt == 1)))
            if r.status_code == 403 and attempt == 0 and not self.env.get("VAULT_TOKEN"):
                continue  # a Kubernetes-auth token expired early (revoked, or its lease cut): log in once more
            data = _json(r).get("data")
            if r.status_code != 200 or not isinstance(data, dict):
                raise _failed(f"Vault Transit ({op})", r, self._error(r))
            return data
        raise AssertionError("unreachable")  # pragma: no cover

    def wrap(self, data_key: bytes) -> bytes:
        ciphertext = self._call("encrypt", {"plaintext": base64.b64encode(data_key).decode()}).get("ciphertext")
        if not isinstance(ciphertext, str) or not ciphertext.startswith("vault:"):
            raise KeyServiceError("Vault Transit (encrypt) answered without a ciphertext")
        return ciphertext.encode()

    def unwrap(self, blob: bytes) -> bytes:
        plaintext = self._call("decrypt", {"ciphertext": blob.decode()}).get("plaintext")
        if not isinstance(plaintext, str):
            raise KeyServiceError("Vault Transit (decrypt) answered without a plaintext")
        return base64.b64decode(plaintext)
