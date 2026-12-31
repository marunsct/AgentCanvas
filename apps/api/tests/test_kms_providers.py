"""SEC-7a: AES-256-GCM for new values, Azure Key Vault and Vault Transit master keys (faked over HTTP), a bounded
cache with a time limit, and an organisation's own key (BYOK) that, once revoked, makes its secrets unreadable."""

from __future__ import annotations

import base64
import json
import os
import time

import httpx
import pytest
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db.models import OrgDataKey, Secret
from agentcanvas.security import kms
from agentcanvas.security.kms import DataCipher, Keyring, KeyUnavailable, LocalKey, master_key, org_master_key
from agentcanvas.security.kms_http import AzureCredential, AzureKeyVaultKey, KeyServiceError, VaultTransitKey
from agentcanvas.services import secrets as secrets_service
from agentcanvas.services.secrets import SecretService

P = "/v1/projects/prj_default"
MASTER = LocalKey("server-master-key-" + "m" * 32)


# ---------------------------------------------------------------------------------------------- the cipher ----
def test_new_values_are_aes_256_gcm_and_fernet_values_still_read():
    data_key = Fernet.generate_key()
    cipher = DataCipher(data_key)
    sealed = cipher.encrypt(b"hello")
    assert sealed.startswith(b"g1:") and b"hello" not in sealed and sealed.decode().isascii()
    assert cipher.decrypt(sealed) == b"hello" and cipher.decrypt(sealed.decode()) == b"hello"
    assert cipher.encrypt(b"hello") != sealed  # a fresh nonce each time
    assert cipher.decrypt(Fernet(data_key).encrypt(b"before")) == b"before"  # written before AES-256-GCM
    tampered = sealed[:-2] + (b"A" if sealed[-2:-1] != b"A" else b"B") + sealed[-1:]
    for bad in (tampered, b"g1:not base64!", b"g1:", DataCipher(Fernet.generate_key()).encrypt(b"x")):
        with pytest.raises(InvalidToken):
            cipher.decrypt(bad)


async def test_a_saved_secret_is_sealed_with_aes_256_gcm(app, api_client):
    assert (await api_client.put(f"{P}/secrets/API_TOKEN", json={"value": "token-1"})).status_code == 204
    async with app.state.db.sessionmaker() as s:
        row = await s.scalar(select(Secret).where(Secret.name == "API_TOKEN"))
    assert row is not None and row.ciphertext.startswith(b"g1:")


# --------------------------------------------------------------------------------------- Azure Key Vault ----
VAULT = "https://acme.vault.azure.net/keys/agentcanvas"


class FakeAzure:
    """Entra ID's token endpoint, the instance metadata service and a Key Vault key (wrap = reverse + version tag)."""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.denied = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        url = str(request.url)
        if url.startswith("https://login.microsoftonline.com/"):
            form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
            assert form["scope"] == "https%3A%2F%2Fvault.azure.net%2F.default"
            return httpx.Response(200, json={"access_token": "entra-token", "expires_in": 3600})
        if url.startswith("http://169.254.169.254/"):
            assert request.headers["metadata"] == "true"
            return httpx.Response(200, json={"access_token": "imds-token", "expires_in": "3600"})
        assert request.headers["authorization"] in ("Bearer entra-token", "Bearer imds-token")
        if self.denied:
            return httpx.Response(403, json={"error": {"code": "Forbidden", "message": "secret details"}})
        body = json.loads(request.content)
        assert body["alg"] == "RSA-OAEP-256" and request.url.params["api-version"] == "7.4"
        value = body["value"]
        if request.url.path.endswith("/wrapkey"):
            return httpx.Response(200, json={"kid": f"{VAULT}/v2", "value": "w" + value[::-1]})
        assert request.url.path == "/keys/agentcanvas/v2/unwrapkey"
        return httpx.Response(200, json={"kid": f"{VAULT}/v2", "value": value[1:][::-1]})


def test_azure_key_vault_wraps_with_a_client_secret_and_unwraps_with_the_version_that_wrapped():
    fake = FakeAzure()
    transport = httpx.MockTransport(fake)
    env = {"AZURE_TENANT_ID": "t", "AZURE_CLIENT_ID": "c", "AZURE_CLIENT_SECRET": "s3cret"}
    key = AzureKeyVaultKey(VAULT, AzureCredential(env, transport), transport)
    assert key.id == "azure:" + VAULT
    blob = key.wrap(b"data-key-bytes")
    assert json.loads(blob)["kid"] == f"{VAULT}/v2" and key.unwrap(blob) == b"data-key-bytes"
    assert sum("login.microsoftonline.com" in str(c.url) for c in fake.calls) == 1  # the token is reused

    fake.denied = True
    with pytest.raises(KeyServiceError, match=r"answered 403 \(Forbidden\)") as e:
        key.unwrap(blob)
    assert "secret details" not in str(e.value)  # the service's message is not echoed


def test_azure_workload_identity_and_managed_identity(tmp_path):
    fake = FakeAzure()
    transport = httpx.MockTransport(fake)
    (tmp_path / "token").write_text("federated-jwt\n")
    env = {"AZURE_TENANT_ID": "t", "AZURE_CLIENT_ID": "c", "AZURE_FEDERATED_TOKEN_FILE": str(tmp_path / "token")}
    AzureKeyVaultKey(VAULT, AzureCredential(env, transport), transport).wrap(b"k")
    form = fake.calls[0].content.decode()
    assert "client_assertion=federated-jwt" in form and "jwt-bearer" in form and "client_secret" not in form

    fake.calls.clear()
    AzureKeyVaultKey(VAULT, AzureCredential({}, transport), transport).wrap(b"k")
    assert fake.calls[0].url.host == "169.254.169.254"
    assert fake.calls[0].url.params["resource"] == "https://vault.azure.net"


def test_an_azure_key_is_a_key_vault_address_and_a_blob_cannot_redirect_the_token():
    bad_refs = [
        "http://acme.vault.azure.net/keys/k",
        "https://evil.example/keys/k",
        "https://acme.vault.azure.net/x",
        "https://acme.vault.azure.net.evil.example/keys/k",
        "https://acme.vault.azure.net:8443/keys/k",
    ]
    for bad in bad_refs:
        with pytest.raises(ValueError):
            AzureKeyVaultKey(bad, AzureCredential({}))
    fake = FakeAzure()
    key = AzureKeyVaultKey(VAULT, AzureCredential({}, httpx.MockTransport(fake)), httpx.MockTransport(fake))
    forged = json.dumps({"kid": "https://evil.example/keys/agentcanvas/v2", "value": "x"}).encode()
    with pytest.raises(KeyServiceError, match="another Azure key"):
        key.unwrap(forged)
    assert fake.calls == []  # nothing sent, so the token went nowhere


# --------------------------------------------------------------------------------------- Vault Transit ----
class FakeVault:
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.tokens = {"root-token", "k8s-token-1", "k8s-token-2"}
        self.logins = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        body = json.loads(request.content)
        if request.url.path == "/v1/auth/kubernetes/login":
            assert body == {"role": "agentcanvas", "jwt": "sa-jwt"}
            self.logins += 1
            auth = {"client_token": f"k8s-token-{self.logins}", "lease_duration": 3600}
            return httpx.Response(200, json={"auth": auth})
        if request.headers.get("x-vault-token") not in self.tokens:
            return httpx.Response(403, json={"errors": ["permission denied"]})
        assert request.headers["x-vault-namespace"] == "team"
        if request.url.path == "/v1/transit/encrypt/agentcanvas":
            return httpx.Response(200, json={"data": {"ciphertext": "vault:v1:" + body["plaintext"][::-1]}})
        assert request.url.path == "/v1/transit/decrypt/agentcanvas"
        return httpx.Response(200, json={"data": {"plaintext": body["ciphertext"].removeprefix("vault:v1:")[::-1]}})


def test_vault_transit_with_a_token():
    fake = FakeVault()
    env = {"VAULT_ADDR": "https://vault.internal:8200", "VAULT_TOKEN": "root-token", "VAULT_NAMESPACE": "team"}
    key = VaultTransitKey("transit/agentcanvas", env, httpx.MockTransport(fake))
    assert key.id == "vault:transit/agentcanvas"
    blob = key.wrap(b"dek")
    assert blob.startswith(b"vault:v1:") and key.unwrap(blob) == b"dek"
    fake.tokens.clear()
    with pytest.raises(KeyServiceError, match=r"answered 403 \(permission denied\)"):
        key.unwrap(blob)


def test_vault_transit_with_kubernetes_auth_logs_in_again_when_its_token_is_refused(tmp_path):
    fake = FakeVault()
    (tmp_path / "sa").write_text("sa-jwt")
    env = {"VAULT_ADDR": "https://vault.internal:8200", "VAULT_K8S_ROLE": "agentcanvas",
           "VAULT_K8S_TOKEN_FILE": str(tmp_path / "sa"), "VAULT_NAMESPACE": "team"}  # fmt: skip
    key = VaultTransitKey("transit/agentcanvas", env, httpx.MockTransport(fake))
    blob = key.wrap(b"dek")
    assert key.unwrap(blob) == b"dek" and fake.logins == 1
    fake.tokens.discard("k8s-token-1")  # revoked early
    assert key.unwrap(blob) == b"dek" and fake.logins == 2


def test_vault_and_azure_specs(monkeypatch):
    monkeypatch.setenv("VAULT_ADDR", "https://vault.internal:8200")
    assert master_key("vault:transit/agentcanvas", "dev").id == "vault:transit/agentcanvas"
    assert master_key(f"azure:{VAULT}", "dev").id == f"azure:{VAULT}"
    with pytest.raises(ValueError, match="mount"):
        master_key("vault:agentcanvas", "dev")
    monkeypatch.delenv("VAULT_ADDR")
    with pytest.raises(ValueError, match="VAULT_ADDR"):
        master_key("vault:transit/agentcanvas", "dev")


# ------------------------------------------------------------------------------------------------ cache ----
class CountingKey:
    def __init__(self, inner: LocalKey):
        self.inner, self.id, self.unwraps, self.revoked = inner, inner.id, 0, False

    def wrap(self, data_key: bytes) -> bytes:
        if self.revoked:
            raise KeyServiceError("Fake KMS answered 403 (revoked)")
        return self.inner.wrap(data_key)

    def unwrap(self, blob: bytes) -> bytes:
        self.unwraps += 1
        if self.revoked:
            raise KeyServiceError("Fake KMS answered 403 (revoked)")
        return self.inner.unwrap(blob)


async def test_data_keys_are_cached_for_a_while_and_failures_briefly(app, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(kms.time, "monotonic", lambda: clock[0])
    key = CountingKey(MASTER)
    async with app.state.db.sessionmaker() as s:
        await Keyring(key).cipher(s, "org_default")  # creates the data key
        keyring = Keyring(key, cache_s=300)
        await keyring.cipher(s, "org_default")
        await keyring.cipher(s, "org_default")
        assert key.unwraps == 1
        clock[0] += 301
        await keyring.cipher(s, "org_default")
        assert key.unwraps == 2  # asked again after the cache time

        key.revoked = True
        clock[0] += 301
        for _ in range(3):
            with pytest.raises(KeyUnavailable, match="revoked"):
                await keyring.cipher(s, "org_default")
        assert key.unwraps == 3  # the failure is remembered, not asked on every request
        key.revoked = False
        clock[0] += kms.NEGATIVE_TTL_S + 1
        await keyring.cipher(s, "org_default")
        assert key.unwraps == 4


async def test_the_cache_keeps_a_bounded_number_of_organisations(app, monkeypatch):
    from agentcanvas.db.models import Organization

    monkeypatch.setattr(kms, "MAX_CACHED", 2)
    keyring = Keyring(MASTER)
    async with app.state.db.sessionmaker() as s:
        for org in ("org_a", "org_b", "org_c"):
            s.add(Organization(id=org, name=org))
        await s.commit()
        for org in ("org_a", "org_b", "org_c"):
            await keyring.cipher(s, org)
    assert list(keyring._cache) == ["org_b", "org_c"]


# --------------------------------------------------------------------------------- an organisation's key ----
class FakeOrgKeys:
    """The organisation keys a test's key service has: each spec -> a CountingKey (`revoke` one to revoke it)."""

    def __init__(self) -> None:
        self.keys: dict[str, CountingKey] = {}

    def __call__(self, spec: str, org_id: str) -> CountingKey:
        if not spec.startswith("aws:arn:aws:kms:"):
            raise ValueError("an organisation's key starts with aws:")
        found = self.keys.setdefault(spec, CountingKey(LocalKey(spec.ljust(40, "x"))))
        found.id = "aws:" + spec.removeprefix("aws:")
        return found


ARN = "aws:arn:aws:kms:eu-west-1:123456789012:key/acme"


@pytest.fixture
def org_keys(app) -> FakeOrgKeys:
    fake = FakeOrgKeys()
    app.state.keyring = Keyring(MASTER, legacy_secret_key=app.state.settings.secret_key, org_master=fake)
    return fake


async def test_an_admin_uses_the_organisations_own_key_and_secrets_stay_readable(app, api_client, org_keys):
    assert (await api_client.put(f"{P}/secrets/API_TOKEN", json={"value": "token-1"})).status_code == 204
    before = (await api_client.get("/v1/org/encryption-key")).json()
    assert before["kind"] == "server" and before["available"] and before["wrapped_by"] == MASTER.id

    r = await api_client.put("/v1/org/encryption-key", json={"key": ARN})
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "aws" and r.json()["key"] == ARN and r.json()["cipher"] == "AES-256-GCM"
    async with app.state.db.sessionmaker() as s:
        row = await s.get(OrgDataKey, "org_default")
        assert row is not None and row.master_spec == ARN and row.rotated_at is not None
        # another process (a fresh keyring) unwraps it with the organisation's key, not the server's
        fresh = Keyring(MASTER, org_master=org_keys)
        values = await SecretService(s, fresh).values()
        assert values["prj_default"]["API_TOKEN"] == "token-1"
        assert await fresh.rewrap(s) == 0  # the server's rotation leaves an organisation's own key alone
    assert org_keys.keys[ARN].unwraps >= 2  # the probe, then the data key

    # rotate: the newest version wraps the data key
    assert (await api_client.post("/v1/org/encryption-key/rewrap")).status_code == 200

    # back to the server's key
    r = await api_client.delete("/v1/org/encryption-key")
    assert r.status_code == 200 and r.json()["kind"] == "server"
    async with app.state.db.sessionmaker() as s:
        row = await s.get(OrgDataKey, "org_default")
        assert row is not None and row.master_spec is None and row.master_key_id == MASTER.id
    assert (await api_client.get(f"{P}/secrets")).status_code == 200


async def test_a_revoked_key_takes_the_secrets_back_from_a_running_server(app, api_client, org_keys, monkeypatch):
    """The runs' copy of the values was kept until a secret changed: a run went on with them after the revocation."""
    from agentcanvas.db.models import Organization, Project

    async with app.state.db.sessionmaker() as s:
        s.add(Organization(id="org_b", name="B"))
        await s.flush()
        s.add(Project(id="prj_b", org_id="org_b", name="B"))
        await s.commit()
        await SecretService(s, app.state.keyring).put("prj_b", "B_TOKEN", "token-b", None)
    held, clock = app.state.secrets, [time.monotonic()]
    await held.sync()
    assert (await api_client.put(f"{P}/secrets/API_TOKEN", json={"value": "token-1"})).status_code == 204
    assert (await api_client.put("/v1/org/encryption-key", json={"key": ARN})).status_code == 200
    res = app.state.projects.resources("prj_default", "production")
    token = {"$secret": "API_TOKEN"}
    assert res.resolve(token) == "token-1"
    clock[0] = time.monotonic()  # after the setup, however long that took
    monkeypatch.setattr(secrets_service.time, "monotonic", lambda: clock[0])

    clock[0] += app.state.keyring.cache_s + 1
    asked = org_keys.keys[ARN].unwraps
    for _ in range(3):
        await held.refresh("prj_default")  # as each run's start does
    assert res.resolve(token) == "token-1" and org_keys.keys[ARN].unwraps == asked + 1  # one call, not one per run

    org_keys.keys[ARN].revoked = True
    await held.refresh("prj_default")
    assert res.resolve(token) == "token-1"  # still within the time the docs give
    assert 0 < held._wait() <= held.interval_s
    clock[0] += app.state.keyring.cache_s + 1
    await held.sync()  # the background job; a run's start finds the same
    assert app.state.projects.secrets["prj_default"] == {} and "token-1" not in held.all_values()
    with pytest.raises(PermissionError, match="encryption key is not available"):
        res.resolve(token)
    assert app.state.projects.secrets["prj_b"] == {"B_TOKEN": "token-b"}  # another organisation's stay

    org_keys.keys[ARN].revoked = False
    clock[0] += kms.NEGATIVE_TTL_S + 1
    await held.refresh("prj_default")
    assert res.resolve(token) == "token-1"


async def test_a_key_that_does_not_work_changes_nothing(app, api_client, org_keys):
    await api_client.put(f"{P}/secrets/API_TOKEN", json={"value": "token-1"})
    org_keys(ARN, "org_default").revoked = True
    r = await api_client.put("/v1/org/encryption-key", json={"key": ARN})
    assert r.status_code == 422 and "could not be used" in r.json()["detail"]
    r = await api_client.put("/v1/org/encryption-key", json={"key": "file:/etc/passwd"})
    assert r.status_code == 422
    async with app.state.db.sessionmaker() as s:
        row = await s.get(OrgDataKey, "org_default")
        assert row is not None and row.master_spec is None


async def test_a_key_whose_client_cannot_be_made_is_refused_with_the_reason(app, api_client, org_keys):
    class NoCredentials(Exception):
        """A cloud SDK's own error, no ValueError: it was a 500."""

    def fails(spec: str, org_id: str):
        raise NoCredentials("secret detail")

    app.state.keyring.org_master = fails
    r = await api_client.put("/v1/org/encryption-key", json={"key": ARN})
    assert r.status_code == 422 and r.json()["detail"] == "the key service failed (NoCredentials)"
    assert (await api_client.get("/v1/org/encryption-key")).json()["kind"] == "server"


def test_an_organisation_never_names_a_key_file_and_the_server_chooses_which_kinds():
    with pytest.raises(ValueError, match="aws:, gcp:, azure:, vault:"):
        org_master_key("file:/etc/passwd", "org_a")
    with pytest.raises(ValueError, match="does not allow"):
        org_master_key(ARN, "org_a", allowed=[])
    with pytest.raises(ValueError, match="arn:aws:kms:"):
        org_master_key("aws:something-else", "org_a")
    with pytest.raises(ValueError):
        org_master_key("azure:https://evil.example/keys/k", "org_a")


def test_an_organisations_aws_key_carries_its_id_as_encryption_context():
    seen: list[dict] = []

    class FakeKms:
        def encrypt(self, **kw):
            seen.append(kw)
            return {"CiphertextBlob": b"c"}

        def decrypt(self, **kw):
            seen.append(kw)
            return {"Plaintext": b"p"}

    key = kms.AwsKmsKey("arn:aws:kms:eu-west-1:1:key/k", client=FakeKms(), context={"agentcanvas:org": "org_a"})
    key.unwrap(key.wrap(b"p"))
    assert all(kw["EncryptionContext"] == {"agentcanvas:org": "org_a"} for kw in seen)
    plain = kms.AwsKmsKey("arn:aws:kms:eu-west-1:1:key/k", client=FakeKms())
    plain.wrap(b"p")
    assert "EncryptionContext" not in seen[-1]  # the server's own key: as before


async def test_a_revoked_organisation_key_makes_its_secrets_unreadable_with_a_clear_503(app, api_client, org_keys):
    await api_client.put(f"{P}/secrets/API_TOKEN", json={"value": "token-1"})
    assert (await api_client.put("/v1/org/encryption-key", json={"key": ARN})).status_code == 200
    org_keys.keys[ARN].revoked = True
    app.state.keyring.forget()  # the cache time has passed
    r = await api_client.put(f"{P}/secrets/OTHER", json={"value": "other-value"})
    assert r.status_code == 503
    assert r.headers["content-type"].startswith("application/problem+json")
    assert "revoked" in r.json()["detail"] and "org_default" in r.json()["detail"]
    status = (await api_client.get("/v1/org/encryption-key")).json()
    assert status["available"] is False and "revoked" in status["error"]

    org_keys.keys[ARN].revoked = False  # access restored
    app.state.keyring.forget()
    assert (await api_client.put(f"{P}/secrets/OTHER", json={"value": "other-value"})).status_code == 204


async def test_members_see_which_kind_of_key_but_only_admins_see_the_key_or_change_it(app, api_client, org_keys):
    assert (await api_client.put("/v1/org/encryption-key", json={"key": ARN})).status_code == 200
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        id="usr_dev", org_id="org_default", role="builder", memberships={"org_default": "builder"}
    )
    try:
        out = (await api_client.get("/v1/org/encryption-key")).json()
        assert out["kind"] == "aws" and out["key"] is None and out["wrapped_by"] is None
        assert (await api_client.delete("/v1/org/encryption-key")).status_code == 403
        assert (await api_client.put("/v1/org/encryption-key", json={"key": ARN})).status_code == 403
        assert (await api_client.post("/v1/org/encryption-key/rewrap")).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user)


async def test_changing_the_key_is_in_the_audit_log(app, api_client, org_keys):
    from agentcanvas.db.models import AuditLog

    await api_client.put("/v1/org/encryption-key", json={"key": ARN})
    async with app.state.db.sessionmaker() as s:
        rows = list(await s.scalars(select(AuditLog).where(AuditLog.action.like("%encryption_key"))))
    assert rows and rows[-1].detail["key"] == ARN and rows[-1].detail["previous"] == "server"


def test_random_bytes_round_trip_through_every_fake():  # the probe a new key gets
    dek = base64.urlsafe_b64encode(os.urandom(32))
    fake = FakeVault()
    env = {"VAULT_ADDR": "https://v:8200", "VAULT_TOKEN": "root-token", "VAULT_NAMESPACE": "team"}
    vault = VaultTransitKey("transit/agentcanvas", env, httpx.MockTransport(fake))
    assert vault.unwrap(vault.wrap(dek)) == dek
