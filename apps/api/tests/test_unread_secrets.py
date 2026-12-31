"""A project's secret that is set but cannot be read: the server's key of the same name never stands in for it (the
wrong account would pay for the project's calls and see its prompts)."""

from __future__ import annotations

import pytest
from sqlalchemy import update

from agentcanvas import cloudmodels
from agentcanvas.adapters.langchain.nodes import SecretsRefused, chat_model_args, knowledge_embedder
from agentcanvas.db.models import Secret
from agentcanvas.project_secrets import ProjectSecrets, or_servers
from agentcanvas.security.kms import Keyring, LocalKey
from agentcanvas.services.workflows import missing_keys

P = "/v1/projects/prj_default"
MODEL = "anthropic:claude-haiku-5-5"
KEY = "ANTHROPIC_API_KEY"


@pytest.fixture
def server_key(monkeypatch) -> None:
    monkeypatch.setenv(KEY, "sk-the-servers-own")


async def _garble(app, name: str = KEY, environment: str | None = None) -> None:
    """The stored value was encrypted with a key this server does not have."""
    async with app.state.db.sessionmaker() as s:
        where = Secret.environment.is_(None) if environment is None else Secret.environment == environment
        await s.execute(update(Secret).where(Secret.name == name, where).values(ciphertext=b"not-ours"))
        await s.commit()
    app.state.secrets.versions.clear()
    await app.state.secrets.sync()


async def test_a_key_that_cannot_be_decrypted_is_not_replaced_by_the_servers(app, api_client, server_key):
    projects = app.state.projects
    res = projects.adapter.new_resources(secrets=projects.secrets_for("prj_default"))
    before = res.secrets_fingerprint()
    assert chat_model_args(MODEL, {}, projects.secrets_for("prj_default"))  # no key of its own: the server's
    await api_client.put(f"{P}/secrets/{KEY}", json={"value": "sk-the-projects"})
    await _garble(app)
    with pytest.raises(SecretsRefused, match="is set for this project but cannot be read"):
        res.model("m", {"model": MODEL})
    with pytest.raises(SecretsRefused):
        res.resolve({"$secret": KEY})
    assert res.secrets_fingerprint() != before  # no client made with the server's key is used again
    doc = {"type": "model.chat", "name": "m", "config": {"model": MODEL}}
    assert missing_keys(doc, projects.secrets_for("prj_default"))  # the editor and the checklist say so (W033)

    await api_client.put(f"{P}/secrets/{KEY}", json={"value": "sk-set-again"})
    assert chat_model_args(MODEL, {}, projects.secrets_for("prj_default"))[1]["api_key"] == "sk-set-again"
    await _garble(app)
    assert (await api_client.delete(f"{P}/secrets/{KEY}")).status_code == 204  # taken away on purpose
    assert "api_key" not in chat_model_args(MODEL, {}, projects.secrets_for("prj_default"))[1]


async def test_an_environments_unreadable_key_is_replaced_by_no_other(app, api_client, server_key):
    projects = app.state.projects
    prod = projects.secrets_for("prj_default", "production")
    await api_client.put(f"{P}/secrets/{KEY}", json={"value": "sk-everywhere"})
    r = await api_client.put(f"{P}/secrets/{KEY}?environment=production", json={"value": "sk-production"})
    assert r.status_code == 204 and prod[KEY] == "sk-production", r.text
    await _garble(app, environment="production")
    assert KEY not in prod and prod.unread == {KEY}
    assert projects.secrets_for("prj_default")[KEY] == "sk-everywhere"  # the draft has its own
    with pytest.raises(SecretsRefused):
        chat_model_args(MODEL, {}, prod)


async def test_an_environments_own_key_stands_when_the_shared_one_cannot_be_read(app, api_client, server_key):
    prod = app.state.projects.secrets_for("prj_default", "production")
    await api_client.put(f"{P}/secrets/{KEY}", json={"value": "sk-everywhere"})
    await api_client.put(f"{P}/secrets/{KEY}?environment=production", json={"value": "sk-production"})
    await _garble(app)
    assert chat_model_args(MODEL, {}, prod)[1]["api_key"] == "sk-production"


async def test_an_organisation_whose_encryption_key_is_gone_does_not_use_the_servers(app, api_client, server_key):
    await api_client.put(f"{P}/secrets/{KEY}", json={"value": "sk-the-projects"})
    mine = app.state.projects.secrets_for("prj_default")
    app.state.keyring = Keyring(LocalKey("another-master-key-" + "c" * 32), legacy_secret_key="x")
    app.state.secrets.versions.clear()
    await app.state.secrets.sync()
    assert mine == {} and "prj_default" in app.state.secrets.refused
    with pytest.raises(SecretsRefused):
        chat_model_args(MODEL, {}, mine)
    assert chat_model_args("openai:gpt-5", {"api_key": "own"}, mine)  # a model with a key of its own goes on


def test_every_way_to_a_servers_key_asks_first(monkeypatch):
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "LMSTUDIO_API_KEY", "OPENAI_API_KEY", KEY):
        monkeypatch.setenv(name, "servers-key")
    for model, name in (("google_genai:gemini-2.5-flash", "GEMINI_API_KEY"), ("lmstudio:qwen", "LMSTUDIO_API_KEY")):
        with pytest.raises(SecretsRefused, match=name):
            chat_model_args(model, {}, ProjectSecrets(unread=[name]))
    with pytest.raises(SecretsRefused):
        knowledge_embedder({"model": "openai:text-embedding-3-small"}, ProjectSecrets(unread=["OPENAI_API_KEY"]))
    assert or_servers(KEY, {}) == "servers-key" and or_servers(KEY, ProjectSecrets(unread=[KEY])) is None
    kept = ProjectSecrets({"A": "b"}, [KEY]).copy()
    assert kept == {"A": "b"} and kept.unread == {KEY}  # the connection test and the playground work on a copy


def test_a_project_key_under_the_sdks_other_name_is_used(monkeypatch):
    """Gemini's SDK reads GEMINI_API_KEY too, but from the server's variables: the project's was never handed over."""
    monkeypatch.setenv("GOOGLE_API_KEY", "servers-key")
    args = chat_model_args("google_genai:gemini-2.5-flash", {}, {"GEMINI_API_KEY": "the-projects"})[1]
    assert args["api_key"] == "the-projects"


def test_the_servers_cloud_identity_does_not_stand_in_either(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-central-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "the-servers")
    model = "bedrock_converse:anthropic.claude-haiku-5-5"
    lost = ProjectSecrets(unread=["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"])
    with pytest.raises(SecretsRefused, match="AWS_ACCESS_KEY_ID"):
        chat_model_args(model, {}, lost)
    assert "cannot be read" in (cloudmodels.credentials_problem(model, lost) or "")
    assert chat_model_args(model, {}, {})  # none of its own: the server's identity, as before
    bearer = ProjectSecrets({"AWS_BEARER_TOKEN_BEDROCK": "abc"}, lost.unread)
    assert chat_model_args(model, {}, bearer)[1]["api_key"] == "abc"
