"""HELP-1a: a project's action connections. Secrets are encrypted at rest and never returned; builders manage them,
everyone in the project sees them; another organisation's are not found; a key never follows its connection to a
host it was not entered for; Test tries one without sending anything."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select
from test_actions import FakeSMTP, public_dns, smtp  # noqa: F401 - fixture: a fake mail server
from test_roles import as_role  # noqa: F401 - fixture: act with another role

from agentcanvas.adapters.langchain import nodes
from agentcanvas.db.models import Connection, Organization, Project
from agentcanvas.db.rls import TENANT_TABLES

URL = "/v1/projects/prj_default/action-connections"
MAILBOX = {"name": "Support mailbox", "kind": "smtp", "config": {"host": "smtp.example.com", "port": 587,
           "username": "support", "from": "support@example.com"}, "secret": {"password": "pw_s3cret"}}  # fmt: skip
API_KEY = {"name": "Tickets", "kind": "http_auth", "config": {"scheme": "api_key", "header": "X-Api-Key",
           "hosts": ["api.example.com"], "test_url": "https://api.example.com/me"},
           "secret": {"token": "tok_s3cret"}}  # fmt: skip


async def test_a_secret_is_kept_encrypted_and_never_returned(app, api_client):
    made = await api_client.post(URL, json=MAILBOX)
    assert made.status_code == 201, made.text
    out = made.json()
    assert out["id"].startswith("acn_") and out["secrets_set"] == ["password"] and out["needs"] is None
    assert out["status"] == "untested" and out["steps"] == ["action.email"] and "pw_s3cret" not in made.text
    listed = await api_client.get(URL)
    assert [c["name"] for c in listed.json()] == ["Support mailbox"] and "pw_s3cret" not in listed.text
    async with app.state.db.sessionmaker() as s:
        row = await s.scalar(select(Connection).where(Connection.name == "Support mailbox"))
        assert row is not None and row.secret_enc and b"pw_s3cret" not in row.secret_enc
        assert "pw_s3cret" not in str(row.config) and row.created_by == "usr_dev"
    assert "connection" in TENANT_TABLES  # row-level security by project on Postgres, like its neighbours


async def test_a_change_keeps_the_secret_unless_a_new_one_is_given(app, api_client):
    cid = (await api_client.post(URL, json=API_KEY)).json()["id"]
    renamed = await api_client.patch(f"{URL}/{cid}", json={"name": "Ticket system"})
    assert renamed.status_code == 200 and renamed.json()["secrets_set"] == ["token"]
    # a key is sent to every listed host: adding one needs the key entered again
    wider = {**API_KEY["config"], "hosts": ["api.example.com", "evil.example.org"]}
    refused = await api_client.patch(f"{URL}/{cid}", json={"config": wider})
    assert refused.status_code == 422 and "enter the key or password again" in refused.text
    again = await api_client.patch(f"{URL}/{cid}", json={"config": wider, "secret": {"token": "tok_new"}})
    assert again.status_code == 200 and again.json()["config"]["hosts"] == ["api.example.com", "evil.example.org"]
    assert (await api_client.post(URL, json={**API_KEY, "name": "Ticket system"})).status_code == 409


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({**API_KEY, "config": {"scheme": "bearer", "hosts": []}}, "list the hosts"),
        (
            {**API_KEY, "config": {"scheme": "bearer", "hosts": ["api.example.com"], "test_url": "https://x.org/"}},
            "test address",
        ),
        ({**MAILBOX, "config": {**MAILBOX["config"], "from": "nobody"}}, "not an e-mail address"),
        ({**MAILBOX, "config": {**MAILBOX["config"], "security": "none"}}, "never sent without encryption"),
        ({**MAILBOX, "config": {**MAILBOX["config"], "tls": True}}, "has no setting tls"),
        ({**MAILBOX, "secret": {"token": "x"}}, "keeps no secret token"),
    ],
)
async def test_settings_that_cannot_be_used_are_refused(api_client, body, error):
    r = await api_client.post(URL, json=body)
    assert r.status_code == 422 and error in r.text


async def test_viewers_see_them_and_builders_manage_them(app, api_client, as_role):  # noqa: F811
    cid = (await api_client.post(URL, json=MAILBOX)).json()["id"]
    as_role("viewer")
    assert (await api_client.get(URL)).status_code == 200
    assert (await api_client.post(URL, json=API_KEY)).status_code == 403
    assert (await api_client.patch(f"{URL}/{cid}", json={"name": "x"})).status_code == 403
    assert (await api_client.post(f"{URL}/{cid}/test")).status_code == 403
    assert (await api_client.delete(f"{URL}/{cid}")).status_code == 403
    as_role("builder")
    assert (await api_client.delete(f"{URL}/{cid}")).status_code == 204
    assert (await api_client.get(URL)).json() == []


async def test_another_organisation_s_connections_are_not_found(app, api_client):
    async with app.state.db.sessionmaker() as s:
        s.add(Organization(id="org_other", name="Other"))
        await s.flush()
        s.add(Project(id="prj_other", org_id="org_other", name="Theirs"))
        await s.flush()
        s.add(Connection(id="acn_theirs", project_id="prj_other", kind="smtp", name="Theirs",
                         config={"host": "smtp.other.org", "from": "a@other.org"}))  # fmt: skip
        await s.commit()
    assert (await api_client.get("/v1/projects/prj_other/action-connections")).status_code == 404
    assert (await api_client.delete(f"{URL}/acn_theirs")).status_code == 404  # not this project's
    assert (await api_client.post(f"{URL}/acn_theirs/test")).status_code == 404


async def test_test_signs_in_to_the_mail_server_and_calls_the_api_s_test_address(app, api_client, smtp, monkeypatch):  # noqa: F811
    monkeypatch.setattr(nodes, "_resolve", public_dns)
    mail = (await api_client.post(URL, json=MAILBOX)).json()["id"]
    r = await api_client.post(f"{URL}/{mail}/test")
    assert r.json() == {"ok": True, "error": None} and smtp.logins == [("support", "pw_s3cret")] and smtp.sent == []
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(401 if len(seen) > 1 else 200)

    app.state.actions.transport = httpx.MockTransport(answer)
    api = (await api_client.post(URL, json=API_KEY)).json()["id"]
    assert (await api_client.post(f"{URL}/{api}/test")).json()["ok"] is True
    assert seen[0].headers["x-api-key"] == "tok_s3cret" and str(seen[0].url) == "https://api.example.com/me"
    failed = (await api_client.post(f"{URL}/{api}/test")).json()
    assert failed == {"ok": False, "error": "the test address answered HTTP 401"}
    [row] = [c for c in (await api_client.get(URL)).json() if c["id"] == api]
    assert row["status"] == "failed" and row["status_detail"] == "the test address answered HTTP 401"


async def test_a_mailbox_connection_is_for_email_triggers_and_its_test_signs_in(api_client, monkeypatch):
    """HELP-4: an IMAP mailbox: encrypted (TLS or STARTTLS: never a password in the clear), not offered to steps,
    and Test signs in and opens the inbox (a fake server: nothing is connected to)."""
    from agentcanvas.services import mail_in

    monkeypatch.setattr(nodes, "_resolve", public_dns)
    seen: list[tuple] = []

    class Server:
        def __init__(self, *args):
            seen.append(args[:4])

        def login(self, user, password):
            if password != "pw":
                raise mail_in.imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
            seen.append((user,))

        def status(self, mailbox, names):
            return "OK", [b'"INBOX" (UIDNEXT 5 UIDVALIDITY 1)']

        def logout(self):
            pass

    monkeypatch.setattr(mail_in, "imap_connect", Server)
    plain = {
        "name": "Inbox",
        "kind": "imap",
        "config": {"host": "imap.example.com", "username": "me", "security": "none"},
    }
    assert (await api_client.post(URL, json=plain)).status_code == 422
    made = await api_client.post(URL, json={**plain, "config": {"host": "imap.example.com", "username": "me"}})
    out = made.json()
    assert made.status_code == 201 and out["steps"] == [] and out["needs"] == "the password of its user"
    await api_client.patch(f"{URL}/{out['id']}", json={"secret": {"password": "wrong"}})
    failed = (await api_client.post(f"{URL}/{out['id']}/test")).json()
    assert not failed["ok"] and "AUTHENTICATIONFAILED" in failed["error"]
    await api_client.patch(f"{URL}/{out['id']}", json={"secret": {"password": "pw"}})
    assert (await api_client.post(f"{URL}/{out['id']}/test")).json() == {"ok": True, "error": None}
    assert seen[0] == ("imap.example.com", "93.184.216.34", 993, "tls") and ("me",) in seen


async def test_a_password_does_not_follow_a_connection_to_another_server(app, api_client):
    """Whoever may edit a connection could point a mailbox at their own server and be sent its password."""
    imap = {"name": "Inbox", "kind": "imap", "config": {"host": "imap.example.com", "username": "u",
            "address": "help@example.com"}, "secret": {"password": "pw_s3cret"}}  # fmt: skip
    for conn in (MAILBOX, imap):
        made = await api_client.post(URL, json=conn)
        assert made.status_code == 201, made.text
        cid, config = made.json()["id"], made.json()["config"]
        moved = {"config": config | {"host": "mail.evil.example"}}
        for secret in ({}, {"secret": {}}):
            r = await api_client.patch(f"{URL}/{cid}", json=moved | secret)
            assert r.status_code == 422 and "enter the password again" in r.text, r.text
        same = await api_client.patch(f"{URL}/{cid}", json={"config": config | {"port": 2525}})
        assert same.status_code == 200 and same.json()["secrets_set"] == ["password"]
        gone = await api_client.patch(f"{URL}/{cid}", json=moved | {"secret": {"password": ""}})
        assert gone.status_code == 200 and gone.json()["secrets_set"] == []  # removed: nothing follows
        again = await api_client.patch(f"{URL}/{cid}", json={"config": config, "secret": {"password": "new"}})
        assert again.status_code == 200 and again.json()["secrets_set"] == ["password"]
    # an API key: naming another, empty secret is not entering the key again
    made = await api_client.post(URL, json=API_KEY)
    wider = API_KEY["config"] | {"hosts": ["api.example.com", "evil.example.org"]}
    r = await api_client.patch(f"{URL}/{made.json()['id']}", json={"config": wider, "secret": {"password": ""}})
    assert r.status_code == 422 and "enter the key or password again" in r.text
