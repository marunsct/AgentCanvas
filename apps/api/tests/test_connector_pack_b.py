"""Connector pack B (COMP-7: Outlook mail, Excel, Microsoft Teams, SharePoint and OneDrive, Salesforce, ServiceNow,
Zendesk) beyond the scripted conformance cases: Outlook's message, Salesforce's instance found when connecting and its
trimmed field list, Microsoft's tenant setting and one Entra app for the four Microsoft connectors, and what an export
keeps of them. SharePoint as a knowledge source is in test_knowledge_sync_sharepoint.py."""

from __future__ import annotations

import httpx
import pytest
from connector_kit import ALICE, cclient, connect, enable, provider_for, settings  # noqa: F401 - fixtures
from sqlalchemy import select

from agentcanvas.connectors import executor, hooks
from agentcanvas.connectors import lower as lowering
from agentcanvas.connectors.executor import Calls, Credential
from agentcanvas.connectors.hooks import outlook, salesforce
from agentcanvas.connectors.manifest import builtin
from agentcanvas.db.models import OAuthClient
from agentcanvas.errors import InvalidInput

MICROSOFT = ("outlook", "excel", "microsoft_teams", "sharepoint")
TENANT = {"tenant": "contoso.onmicrosoft.com"}


def test_the_pack_ships_and_brings_the_catalogue_to_fifteen_connectors():
    assert {*MICROSOFT, "salesforce", "servicenow", "zendesk"} <= set(builtin())
    assert len(builtin()) >= 15
    triggers = {(cid, t.name) for cid, m in builtin().items() for t in m.triggers}
    assert {("outlook", "new_email"), ("servicenow", "new_incident"), ("zendesk", "new_ticket"),
            ("salesforce", "new_record")} <= triggers  # fmt: skip
    assert builtin()["sharepoint"].knowledge is not None


# --- Outlook ----------------------------------------------------------------------------------------------------------


def test_outlook_sends_one_message_with_its_recipients_as_graph_takes_them():
    body = outlook.build_body("send_email", {"to": ["ana@example.com"], "bcc": ["di@example.com"], "subject": "Hi",
                                             "body": "Plain ✓"}, {"message": {}})  # fmt: skip
    assert body == {"message": {"subject": "Hi", "body": {"contentType": "Text", "content": "Plain ✓"},
                                "toRecipients": [{"emailAddress": {"address": "ana@example.com"}}],
                                "bccRecipients": [{"emailAddress": {"address": "di@example.com"}}]},
                    "saveToSentItems": True}  # fmt: skip
    html = outlook.message({"to": ["a@b.c"], "subject": "s", "body": "<p>x</p>", "html": True})
    assert html["message"]["body"]["contentType"] == "HTML" and "ccRecipients" not in html["message"]
    assert outlook.build_body("reply", {"text": "x"}, {"comment": "x"}) == {"comment": "x"}


@pytest.mark.parametrize("bad", ["ana@example.com, eve@example.com", "Ana <ana@example.com>", "ana", "a@b\r\nBcc: e"])
def test_outlook_takes_one_plain_address_per_recipient(bad):
    with pytest.raises(InvalidInput):
        executor.check_args(builtin()["outlook"].action("send_email"), {"to": [bad], "subject": "s", "body": "b"})


# --- Microsoft sign-in ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("tenant", ["evil.example.com/x", "contoso.onmicrosoft.com?x=1", "../common", ""])
async def test_a_tenant_setting_cannot_steer_the_sign_in_elsewhere(cclient, tenant):  # noqa: F811
    body = {"enabled": True, "params": {"tenant": tenant}, "client_id": "c", "client_secret": "s"}
    r = await cclient.put("/v1/org/connectors/outlook", headers=ALICE, json=body)
    assert r.status_code in (409, 422) and "Tenant" in r.text, r.text


async def test_one_entra_app_serves_the_four_microsoft_connectors(app, cclient, monkeypatch):  # noqa: F811
    for cid in MICROSOFT:
        await enable(cclient, cid, TENANT)
    async with app.state.db.sessionmaker() as s:
        row = await s.scalar(select(OAuthClient).where(
            OAuthClient.issuer == "https://login.microsoftonline.com/contoso.onmicrosoft.com/v2.0"))  # fmt: skip
    assert row is not None and row.resources == sorted(f"connector:{c}" for c in MICROSOFT)
    for cid in MICROSOFT:  # each signs in with it, at the tenant's own sign-in address
        fake = provider_for(monkeypatch, cid, TENANT)
        r = await cclient.post(f"/v1/connectors/{cid}/authorize", json={"service": True}, headers=ALICE)
        url = r.json()["authorization_url"]
        assert url.startswith("https://login.microsoftonline.com/contoso.onmicrosoft.com/oauth2/v2.0/authorize?")
        await connect(cclient, fake, cid, service=True)


# --- Salesforce -------------------------------------------------------------------------------------------------------

INFO = {"user_id": "0055g00000XyZaBCDE", "organization_id": "00D5g000004AbCdEAA",
        "urls": {"rest": "https://acme--uat.sandbox.my.salesforce.com/services/data/v{version}/"}}  # fmt: skip


def test_salesforce_keeps_the_instance_userinfo_names():
    host = "acme--uat.sandbox.my.salesforce.com"
    want = {"instance_host": host, "organization_id": "00D5g000004AbCdEAA", "user_id": "0055g00000XyZaBCDE"}
    assert salesforce.instance(INFO) == want


@pytest.mark.parametrize(
    "rest",
    [
        "https://evil.example.com/services/data/",
        "https://salesforce.com.evil.example.com/x",
        "http://acme.my.salesforce.com/services/data/",
        "https://acme.my.salesforce.com:8443/services/data/",
        "https://user@acme.my.salesforce.com/services/data/",
        None,
    ],
)
def test_salesforce_refuses_an_instance_that_is_not_an_https_salesforce_host(rest):
    with pytest.raises(InvalidInput, match="which instance"):
        salesforce.instance({**INFO, "urls": {"rest": rest}})


async def test_salesforce_asks_the_sign_in_domain_the_admin_set():
    seen = []

    async def call(method, url, **kw):
        seen.append(url)
        return executor.Answer(200, httpx.Headers(), b"", INFO)

    got = await salesforce.after_connect(hooks.HookContext("salesforce", {"login": "test"}, call))
    assert seen == ["https://test.salesforce.com/services/oauth2/userinfo"] and got["instance_host"].endswith(".com")

    async def refused(method, url, **kw):
        return executor.Answer(403, httpx.Headers(), b"", {"error": "insufficient_scope"})

    with pytest.raises(executor.ConnectorError, match="403"):
        await salesforce.after_connect(hooks.HookContext("salesforce", {}, refused))


async def test_a_tampered_salesforce_instance_cannot_take_requests_elsewhere():
    m = builtin()["salesforce"]

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))) as client:
        c = Calls(m, {}, Credential("oauth2", "t", None, {"instance_host": "evil.example.com/x"}), client)
        with pytest.raises(InvalidInput, match="may not call"):
            await c.action(m.action("query"), {"soql": "SELECT Id FROM Account"})


# --- exports ----------------------------------------------------------------------------------------------------------


def _exported(cid: str, action: str) -> tuple[dict | None, list[str]]:
    m = builtin()[cid]
    notes: list[str] = []
    return lowering._http_config(m, m.action(action), {}, notes, where="Agent"), notes


def test_an_export_keeps_plain_requests_and_says_what_it_cannot_carry():
    assert _exported("outlook", "send_email")[0] is None  # its message is built in code
    assert _exported("outlook", "search_emails")[0] is not None
    assert _exported("microsoft_teams", "post_message")[0] is not None
    assert _exported("excel", "add_table_rows")[0] is not None
    assert _exported("sharepoint", "upload_file")[0] is None
    config, notes = _exported("salesforce", "create_record")
    assert config is None and any("when you connect" in n for n in notes)
    assert _exported("servicenow", "create_incident")[0] is not None
    assert _exported("zendesk", "create_ticket")[0] is not None
