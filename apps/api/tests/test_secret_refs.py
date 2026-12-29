"""SEC-7b: secrets read from a secret manager (Vault, Azure Key Vault, AWS and Google Secret Manager) through the
pinned client, only where the server allows, kept for a TTL and masked like stored secrets; rotation reminders for
secrets, API tokens and deployment keys. Every provider is a fake transport: nothing reaches a real one."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update
from test_secrets import P, events, script_wf

from agentcanvas.db.models import DeploymentKey, PersonalToken, Secret
from agentcanvas.services import secret_refs
from agentcanvas.services.secret_refs import RefError, Resolver, allowed, parse

ORG = "org_default"
VALUE = "s3cr3t-from-vault-42"


# ------------------------------------------------------------------------------------------------- parsing ----
@pytest.mark.parametrize(
    "text",
    [
        "vault://secret/app/db#password",
        "azurekv://myvault/db-password",
        "azurekv://myvault.vault.azure.net/db-password/0123abcd",
        "awssm://eu-west-1/prod/app/db#password",
        "gcpsm://my-project/db-password/3#password",
    ],
)
def test_references_of_each_provider_parse(text):
    assert parse(text).scheme == text.split(":")[0]


@pytest.mark.parametrize(
    "text",
    [
        "vault://secret/../sys/raw#x",  # another Vault API with the server's token
        "vault://secret/%2e%2e/sys#x",
        "vault://secret//app",
        "vault://secret/app?list=true",
        "vault://secret",
        "file:///etc/passwd",
        "https://example.com/x",
        "azurekv://evil.example.com/name",  # the server's Azure token to another host
        "azurekv://myvault.vault.azure.net.evil.com/name",
        "awssm://not-a-region/x",
        "awssm://eu-west-1.evil.com/x",
        "gcpsm://my-project/secret/../x",
        "gcpsm://my-project/secret/v1",
        "vault://secret/app#bad key",
    ],
)
def test_references_that_could_reach_elsewhere_are_refused(text):
    with pytest.raises(ValueError):
        parse(text)


def test_the_allow_list_names_each_organisation_its_own_corner():
    entries = ["vault://secret/agentcanvas/{org}", "awssm://eu-west-1/shared/", "azurekv://teamvault/"]
    assert allowed(parse("vault://secret/agentcanvas/org_1/db#pw"), entries, "org_1")
    assert allowed(parse("vault://secret/agentcanvas/org_1#pw"), entries, "org_1")
    assert not allowed(parse("vault://secret/agentcanvas/org_10/db#pw"), entries, "org_1")  # at a boundary
    assert not allowed(parse("vault://secret/agentcanvas/org_2/db#pw"), entries, "org_1")
    assert allowed(parse("awssm://eu-west-1/shared/db"), entries, "org_1")
    assert not allowed(parse("awssm://eu-west-2/shared/db"), entries, "org_1")
    assert allowed(parse("azurekv://teamvault.vault.azure.net/key"), entries, "org_1")  # a short name is its host
    assert not allowed(parse("gcpsm://p-1/s"), entries, "org_1")
    assert not allowed(parse("vault://secret/x#y"), [], "org_1")


# ------------------------------------------------------------------------------------------------ the fakes ----
class Fake:
    """Every provider's API: answers from `answers` (url path -> response), records each request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answers: dict[str, httpx.Response] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        for path, answer in self.answers.items():
            if request.url.path == path:
                return answer
        return httpx.Response(404, json={"errors": ["no such path"]})

    def client(self, kind: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


def resolver(fake: Fake, allow: list[str] | None = None, env: dict[str, str] | None = None, ttl: float = 300):
    r = Resolver(allow if allow is not None else ["vault://", "awssm://", "gcpsm://", "azurekv://"], ttl, env=env or {
        "VAULT_ADDR": "https://vault.internal:8200", "VAULT_TOKEN": "hvs.server-token"
    })  # fmt: skip
    r.client = fake.client
    return r


def vault(data: dict) -> httpx.Response:
    return httpx.Response(200, json={"data": {"data": data, "metadata": {"version": 3}}})


async def test_vault_kv2_is_read_with_the_server_token_at_its_own_address():
    fake = Fake()
    fake.answers["/v1/secret/data/app/db"] = vault({"password": VALUE, "user": "app"})
    r = resolver(fake, env={"VAULT_ADDR": "https://vault.internal:8200", "VAULT_TOKEN": "hvs.t",
                            "VAULT_NAMESPACE": "team"})  # fmt: skip
    assert await r.resolve(ORG, "vault://secret/app/db#password") == VALUE
    sent = fake.requests[0]
    assert sent.url.host == "vault.internal" and sent.headers["x-vault-token"] == "hvs.t"
    assert sent.headers["x-vault-namespace"] == "team"
    with pytest.raises(RefError, match="2 fields"):
        await r.resolve(ORG, "vault://secret/app/db")
    fake.answers["/v1/secret/data/one"] = vault({"token": VALUE})
    assert await r.resolve(ORG, "vault://secret/one") == VALUE  # one field: no need to name it


async def test_vault_kubernetes_auth_logs_in_and_again_when_refused(tmp_path):
    jwt = tmp_path / "token"
    jwt.write_text("k8s-jwt")
    logins = []

    def login(request: httpx.Request) -> httpx.Response:
        logins.append(json.loads(request.content))
        return httpx.Response(200, json={"auth": {"client_token": f"hvs.k8s{len(logins)}", "lease_duration": 3600}})

    def read(request: httpx.Request) -> httpx.Response:
        if request.headers["x-vault-token"] == "hvs.k8s1":
            return httpx.Response(403, json={"errors": ["permission denied"]})
        return vault({"key": VALUE})

    def handler(request: httpx.Request) -> httpx.Response:
        return login(request) if request.url.path == "/v1/auth/kubernetes/login" else read(request)

    r = Resolver(["vault://"], env={"VAULT_ADDR": "http://vault:8200", "VAULT_K8S_ROLE": "agentcanvas",
                                    "VAULT_K8S_TOKEN_FILE": str(jwt)})  # fmt: skip
    r.client = lambda kind: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert await r.resolve(ORG, "vault://kv/app") == VALUE
    assert logins == [{"role": "agentcanvas", "jwt": "k8s-jwt"}] * 2


async def test_aws_secrets_manager_is_signed_and_a_json_key_picked():
    from botocore.credentials import Credentials

    fake = Fake()
    fake.answers["/"] = httpx.Response(200, json={"SecretString": json.dumps({"password": VALUE}), "Name": "prod/db"})
    r = resolver(fake)
    r.aws_credentials = lambda: Credentials("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG", "session-token")
    assert await r.resolve(ORG, "awssm://eu-west-1/prod/db#password") == VALUE
    sent = fake.requests[0]
    assert sent.url.host == "secretsmanager.eu-west-1.amazonaws.com"
    assert sent.headers["x-amz-target"] == "secretsmanager.GetSecretValue"
    assert sent.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/")
    assert "/eu-west-1/secretsmanager/aws4_request" in sent.headers["authorization"]
    assert json.loads(sent.content) == {"SecretId": "prod/db"}
    fake.answers["/"] = httpx.Response(400, json={"__type": "com.amazonaws#ResourceNotFoundException",
                                                  "message": "Secrets Manager can't find prod/gone"})  # fmt: skip
    with pytest.raises(RefError) as refused:
        await r.resolve(ORG, "awssm://eu-west-1/prod/gone")
    assert str(refused.value) == "AWS Secrets Manager answered 400 (ResourceNotFoundException)"
    assert refused.value.refused
    with pytest.raises(RefError, match="no text field 'missing'"):
        fake.answers["/"] = httpx.Response(200, json={"SecretString": json.dumps({"password": VALUE})})
        await r.resolve(ORG, "awssm://eu-west-1/prod/db#missing")


async def test_google_secret_manager_reads_the_latest_version():
    fake = Fake()
    path = "/v1/projects/my-project/secrets/db-password/versions/latest:access"
    fake.answers[path] = httpx.Response(200, json={"payload": {"data": base64.b64encode(VALUE.encode()).decode()}})
    r = resolver(fake)
    r.gcp_token = lambda: "ya29.fake"
    assert await r.resolve(ORG, "gcpsm://my-project/db-password") == VALUE
    sent = fake.requests[0]
    assert sent.url.host == "secretmanager.googleapis.com" and sent.headers["authorization"] == "Bearer ya29.fake"


async def test_azure_key_vault_reads_with_an_entra_token():
    from agentcanvas.security.kms_http import AzureCredential

    fake = Fake()
    fake.answers["/secrets/db-password"] = httpx.Response(200, json={"value": VALUE, "id": "x"})
    asked = []

    def entra(request: httpx.Request) -> httpx.Response:
        asked.append(dict(httpx.QueryParams(request.content.decode())))
        return httpx.Response(200, json={"access_token": "entra-token", "expires_in": 3600})

    r = resolver(fake)
    env = {"AZURE_TENANT_ID": "t1", "AZURE_CLIENT_ID": "c1", "AZURE_CLIENT_SECRET": "cs"}
    r.azure = AzureCredential(env=env, transport=httpx.MockTransport(entra))
    assert await r.resolve(ORG, "azurekv://myvault/db-password") == VALUE
    sent = fake.requests[0]
    assert sent.url.host == "myvault.vault.azure.net" and sent.headers["authorization"] == "Bearer entra-token"
    assert asked[0]["scope"] == "https://vault.azure.net/.default"


# ----------------------------------------------------------------------------------- caching and failures ----
async def test_a_value_is_kept_for_the_ttl_and_a_down_provider_keeps_the_last_one(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(secret_refs.time, "monotonic", lambda: clock[0])
    fake = Fake()
    fake.answers["/v1/secret/data/app"] = vault({"key": VALUE})
    r = resolver(fake, ttl=60)
    ref = "vault://secret/app"
    assert await r.resolve(ORG, ref) == VALUE
    assert await r.resolve(ORG, ref) == VALUE and len(fake.requests) == 1  # from memory
    clock[0] += 61
    fake.answers["/v1/secret/data/app"] = vault({"key": "rotated-value-43"})
    assert await r.resolve(ORG, ref) == "rotated-value-43" and len(fake.requests) == 2  # read again: rotated
    clock[0] += 61
    fake.answers["/v1/secret/data/app"] = httpx.Response(503, json={"errors": ["Vault is sealed"]})
    assert await r.resolve(ORG, ref) == "rotated-value-43"  # an outage keeps the last value
    assert r.error(ORG, ref) == "Vault answered 503 (Vault is sealed)"
    clock[0] += secret_refs.RETRY_S + 1
    fake.answers["/v1/secret/data/app"] = httpx.Response(403, json={"errors": ["permission denied"]})
    with pytest.raises(RefError, match="403"):  # a refusal (access revoked) drops it
        await r.resolve(ORG, ref)
    with pytest.raises(RefError):  # and is remembered for a while, not asked on every read
        await r.resolve(ORG, ref)
    assert len(fake.requests) == 4


async def test_a_value_too_short_to_mask_is_refused():
    fake = Fake()
    fake.answers["/v1/secret/data/app"] = vault({"pin": "1234"})
    with pytest.raises(RefError, match="fewer than 6 characters"):
        await resolver(fake).resolve(ORG, "vault://secret/app")


async def test_the_server_allow_list_is_checked_on_every_read():
    fake = Fake()
    fake.answers["/v1/secret/data/org_default/app"] = vault({"key": VALUE})
    r = resolver(fake, allow=["vault://secret/{org}/"])
    assert await r.resolve(ORG, "vault://secret/org_default/app") == VALUE
    with pytest.raises(RefError, match="does not allow"):
        await r.resolve("org_other", "vault://secret/org_default/app")
    r.allow = []  # the operator turned references off
    with pytest.raises(RefError, match="AGENTCANVAS_SECRET_REFS"):
        await r.resolve(ORG, "vault://secret/org_default/app")
    assert len(fake.requests) == 1


async def test_the_real_client_never_reaches_the_metadata_address():
    """The default client is the pinned one: a VAULT_ADDR (or a name resolving to it) on the cloud metadata address is
    refused before anything is sent."""
    r = Resolver(["vault://"], env={"VAULT_ADDR": "http://169.254.169.254", "VAULT_TOKEN": "hvs.t"})
    with pytest.raises(RefError) as refused:
        await r.resolve(ORG, "vault://secret/app")
    assert "link-local or cloud metadata" in str(refused.value) and not refused.value.refused
    for kind, public_only in (("cloud", True), ("cloud", False), ("vault", False)):  # every client is the pinned one
        client = secret_refs.default_client(kind, public_only, {})
        pool = client._transport._pool  # type: ignore[attr-defined]
        backend = pool._network_backend
        assert type(backend).__name__ == "PublicOnly" and backend.private is not public_only, kind
        await client.aclose()


# ------------------------------------------------------------------------------------------------- the API ----
@pytest.fixture
def refs_settings(settings):
    settings.secret_refs = ["vault://secret/agentcanvas/{org}/"]
    return settings


@pytest.fixture
async def vault_app(refs_settings):
    from agentcanvas.api.main import create_app

    app = create_app(refs_settings)
    async with app.router.lifespan_context(app):
        fake = Fake()
        app.state.secret_refs.client = fake.client
        app.state.secret_refs.env = {"VAULT_ADDR": "https://vault.internal", "VAULT_TOKEN": "hvs.t"}
        app.state.fake_vault = fake
        yield app


@pytest.fixture
async def vclient(vault_app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=vault_app), base_url="http://test") as c:
        yield c


REF = "vault://secret/agentcanvas/org_default/crm#token"
PATH = "/v1/secret/data/agentcanvas/org_default/crm"


async def test_a_referenced_secret_is_used_by_runs_masked_and_never_stored(vault_app, vclient):
    vault_app.state.fake_vault.answers[PATH] = vault({"token": VALUE})
    r = await vclient.put(f"{P}/secrets/CRM_TOKEN", json={"reference": REF})
    assert r.status_code == 204, r.text
    listed = (await vclient.get(f"{P}/secrets")).json()
    assert listed == [{**listed[0], "name": "CRM_TOKEN", "reference": REF, "reference_error": None}]
    assert VALUE not in json.dumps(listed)
    async with vault_app.state.db.sessionmaker() as s:
        row = await s.scalar(select(Secret).where(Secret.name == "CRM_TOKEN"))
        assert row is not None and row.ciphertext is None and row.reference == REF
    leaks = await script_wf(
        vclient, "leaks_ref",
        "from agentcanvas.sdk import secret\n\n\ndef run(state):\n    return {'out': 'value ' + secret('CRM_TOKEN')}\n",
    )  # fmt: skip
    stream = (await vclient.post(f"/v1/workflows/{leaks}/runs/stream", json={"thread_id": "th_ref"})).text
    assert VALUE not in stream and events(stream)[-1]["output"]["out"] == "value ***"  # read, and masked
    from agentcanvas.log import hide_secret_values

    line = hide_secret_values(None, "error", {"event": "call failed", "exception": f"401 for {VALUE}"})
    assert line["exception"] == "401 for ***"  # in log lines too


async def test_a_reference_is_refused_unless_the_server_allows_it_and_it_can_be_read(vault_app, vclient):
    other = "vault://secret/agentcanvas/org_other/crm#token"
    r = await vclient.put(f"{P}/secrets/CRM_TOKEN", json={"reference": other})
    assert r.status_code == 422 and "does not allow" in r.text
    r = await vclient.put(f"{P}/secrets/CRM_TOKEN", json={"reference": "vault://secret/agentcanvas/org_default/../x"})
    assert r.status_code == 422
    r = await vclient.put(f"{P}/secrets/CRM_TOKEN", json={"reference": REF})  # the fake has no such secret
    assert r.status_code == 422 and "Vault answered 404" in r.text
    r = await vclient.put(f"{P}/secrets/CRM_TOKEN", json={"reference": REF, "value": "and-a-value"})
    assert r.status_code == 422
    assert (await vclient.get(f"{P}/secrets")).json() == []


async def test_references_are_off_by_default(api_client):
    r = await api_client.put(f"{P}/secrets/CRM_TOKEN", json={"reference": REF})
    assert r.status_code == 422 and "AGENTCANVAS_SECRET_REFS" in r.text


@pytest.mark.parametrize("way", ["round", "run"])
async def test_a_rotated_value_is_picked_up_after_the_ttl(vault_app, vclient, monkeypatch, way):
    """By the round every server makes, or by a run's start before it."""
    secrets = vault_app.state.secrets
    read = secrets.sync if way == "round" else lambda: secrets.refresh("prj_default")
    fake = vault_app.state.fake_vault
    fake.answers[PATH] = vault({"token": VALUE})
    assert (await vclient.put(f"{P}/secrets/CRM_TOKEN", json={"reference": REF})).status_code == 204
    cache = vault_app.state.projects.secrets["prj_default"]
    assert cache["CRM_TOKEN"] == VALUE
    fake.answers[PATH] = vault({"token": "rotated-in-vault-7"})
    await read()
    assert cache["CRM_TOKEN"] == VALUE  # not due yet: nothing asked
    later = secret_refs.time.monotonic() + vault_app.state.secret_refs.ttl_s + 1
    monkeypatch.setattr(secret_refs.time, "monotonic", lambda: later)
    monkeypatch.setattr("agentcanvas.services.secrets.time.monotonic", lambda: later)
    await read()
    assert cache["CRM_TOKEN"] == "rotated-in-vault-7"
    assert "rotated-in-vault-7" in secrets.all_values()  # what traces and logs mask


async def test_a_stored_value_replaces_a_reference(vault_app, vclient):
    vault_app.state.fake_vault.answers[PATH] = vault({"token": VALUE})
    assert (await vclient.put(f"{P}/secrets/CRM_TOKEN", json={"reference": REF})).status_code == 204
    assert (await vclient.put(f"{P}/secrets/CRM_TOKEN", json={"value": "plain-value-9"})).status_code == 204
    assert (await vclient.get(f"{P}/secrets")).json()[0]["reference"] is None
    assert vault_app.state.projects.secrets["prj_default"]["CRM_TOKEN"] == "plain-value-9"


# ----------------------------------------------------------------------------------------- rotation reminders ----
async def _backdate(app, days: int) -> None:
    past = datetime.now(UTC) - timedelta(days=days)
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Secret).values(last_rotated_at=past, created_at=past))
        await s.execute(update(PersonalToken).values(created_at=past))
        await s.execute(update(DeploymentKey).values(created_at=past))
        await s.commit()


async def test_secrets_are_marked_due_for_rotation(app, api_client):
    assert (await api_client.put(f"{P}/secrets/OLD_KEY", json={"value": "old-value-1"})).status_code == 204
    await _backdate(app, 40)
    secret = (await api_client.get(f"{P}/secrets")).json()[0]
    assert secret["rotation_due_at"] is None and not secret["rotation_due"]  # no reminders by default
    r = await api_client.put("/v1/org/settings", json={"limits": {"rotation_reminder_days": 30}})
    assert r.status_code == 200, r.text
    secret = (await api_client.get(f"{P}/secrets")).json()[0]
    assert secret["rotation_due"] and secret["rotation_due_at"]
    # its own period; only the reminder changes (the value stays)
    r = await api_client.put(f"{P}/secrets/OLD_KEY", json={"rotate_after_days": 90})
    assert r.status_code == 204, r.text
    secret = (await api_client.get(f"{P}/secrets")).json()[0]
    assert secret["rotate_after_days"] == 90 and not secret["rotation_due"]
    assert app.state.projects.secrets["prj_default"]["OLD_KEY"] == "old-value-1"
    r = await api_client.put(f"{P}/secrets/OLD_KEY", json={"value": "new-value-2", "rotate_after_days": 7})
    secret = (await api_client.get(f"{P}/secrets")).json()[0]
    assert not secret["rotation_due"] and secret["last_rotated_at"]  # set again: counted from now
    r = await api_client.put(f"{P}/secrets/MISSING", json={"rotate_after_days": 7})
    assert r.status_code == 422  # a reminder alone needs a secret that is set


async def test_admins_see_every_credential_due_for_rotation(app, api_client):
    from test_publish import make_greeter

    wf = await make_greeter(api_client)
    dep = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()["deployment"]["id"]
    assert (await api_client.post(f"/v1/deployments/{dep}/keys", json={"name": "ci"})).status_code in (200, 201)
    assert (await api_client.post("/v1/me/tokens", json={"name": "laptop"})).status_code in (200, 201)
    assert (await api_client.put(f"{P}/secrets/OLD_KEY", json={"value": "old-value-1"})).status_code == 204
    out = (await api_client.get("/v1/org/rotation")).json()
    assert out == {"days": 0, "items": []}
    await _backdate(app, 100)
    await api_client.put("/v1/org/settings", json={"limits": {"rotation_reminder_days": 90}})
    out = (await api_client.get("/v1/org/rotation")).json()
    kinds = {(i["kind"], i["name"]) for i in out["items"]}
    assert out["days"] == 90 and ("secret", "OLD_KEY") in kinds and ("token", "laptop") in kinds
    assert ("deployment_key", "ci") in kinds
    assert "old-value-1" not in json.dumps(out)
    async with app.state.db.sessionmaker() as s:  # revoked: no longer due
        await s.execute(update(PersonalToken).values(revoked_at=datetime.now(UTC)))
        await s.commit()
    kinds = {i["kind"] for i in (await api_client.get("/v1/org/rotation")).json()["items"]}
    assert "token" not in kinds

    from agentcanvas.services.digest import DigestJob, DigestMessage

    job = DigestJob(app.state.db, 3600, settings=app.state.settings)
    async with app.state.db.sessionmaker() as s:
        due = await job._rotation_due(s, "prj_default", datetime.now(UTC))
    # the key publishing made ("default") and the one made after; never a token (they are not a project's)
    assert {(d["kind"], d["name"]) for d in due} == {("secret", "OLD_KEY"), ("deployment_key", "ci"),
                                                    ("deployment_key", "default")}  # fmt: skip
    due = [d for d in due if d["name"] != "default"]
    message = DigestMessage(
        digest_id="rdg_1", org_id=ORG, project_id="prj_default", project_name="Default", week_start=datetime.now(UTC),
        summary={"runs": 1, "failed": 0, "failure_rate": 0, "cost_usd": 0, "rotation_due": due}, link="http://x/runs",
    )  # fmt: skip
    line = message.lines()[-1]
    assert line.startswith("Due for rotation: 1 secret (OLD_KEY), 1 deployment key (ci in ")


async def test_rotation_list_is_for_admins_only():
    from agentcanvas.api.deps import required_role
    from agentcanvas.security.permissions import required

    assert required_role("GET", "/v1/org/rotation") == "admin"
    assert required("GET", "/v1/org/rotation") == "tokens.manage"


async def test_a_secret_manager_that_does_not_answer_gives_the_servers_key_no_way_in(vault_app, vclient, monkeypatch):
    from agentcanvas.adapters.langchain.nodes import SecretsRefused, chat_model_args

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-the-servers-own")
    fake, secrets = vault_app.state.fake_vault, vault_app.state.secrets
    fake.answers[PATH] = vault({"token": VALUE})
    assert (await vclient.put(f"{P}/secrets/ANTHROPIC_API_KEY", json={"reference": REF})).status_code == 204
    mine = vault_app.state.projects.secrets_for("prj_default")
    assert chat_model_args("anthropic:claude-haiku-5-5", {}, mine)[1]["api_key"] == VALUE
    fake.answers[PATH] = httpx.Response(403, json={"errors": ["permission denied"]})
    later = secret_refs.time.monotonic() + vault_app.state.secret_refs.ttl_s + 1
    monkeypatch.setattr(secret_refs.time, "monotonic", lambda: later)
    monkeypatch.setattr("agentcanvas.services.secrets.time.monotonic", lambda: later)
    await secrets.refresh("prj_default")
    assert mine.unread == {"ANTHROPIC_API_KEY"}
    with pytest.raises(SecretsRefused):
        chat_model_args("anthropic:claude-haiku-5-5", {}, mine)
