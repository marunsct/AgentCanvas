"""Connector pack A (Gmail, Google Sheets, Google Drive, Jira Cloud, HubSpot) beyond the scripted conformance cases:
the code in their hooks (Gmail's MIME message and decoded answers, a sheet's numbered rows, Drive's multipart upload,
Jira's site choice), HubSpot's note time, what an export keeps of them, and a user-guide page for every connector."""

from __future__ import annotations

import base64
import email
import json
from datetime import UTC, datetime
from email.policy import default as default_policy
from pathlib import Path

import httpx
import pytest
from connector_kit import cclient, connect, enable, provider_for, settings  # noqa: F401 - fixtures
from sqlalchemy import select

from agentcanvas.connectors import executor, hooks
from agentcanvas.connectors import lower as lowering
from agentcanvas.connectors.executor import Calls, Credential
from agentcanvas.connectors.hooks import gmail, google_drive, google_sheets, jira
from agentcanvas.connectors.manifest import builtin, parse
from agentcanvas.db.models import OAuthClient
from agentcanvas.errors import InvalidInput

DOCS = Path(__file__).parents[3] / "docs" / "user-guide" / "connectors"


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


# --- Gmail ------------------------------------------------------------------------------------------------------------


def test_gmail_builds_one_mime_message_with_its_headers_and_both_versions():
    args = {"to": ["ana@example.com", "bo@example.com"], "cc": ["cy@example.com"], "bcc": ["di@example.com"],
            "subject": "Olá — invoice", "text": "Plain body ✓", "html": "<p>HTML body ✓</p>",
            "in_reply_to": "<abc@mail.example.com>"}  # fmt: skip
    body = gmail.build_body("send_email", args, {"raw": "", "threadId": "t1"})
    assert body["threadId"] == "t1"
    raw = base64.urlsafe_b64decode(body["raw"] + "=" * (-len(body["raw"]) % 4))
    msg = email.message_from_bytes(raw, policy=default_policy)
    assert msg["To"] == "ana@example.com, bo@example.com" and msg["Cc"] == "cy@example.com"
    assert msg["Bcc"] == "di@example.com" and msg["Subject"] == "Olá — invoice"
    assert msg["In-Reply-To"] == msg["References"] == "<abc@mail.example.com>"
    assert msg.get_content_type() == "multipart/alternative"
    assert msg.get_body(("plain",)).get_content().strip() == "Plain body ✓"
    assert msg.get_body(("html",)).get_content().strip() == "<p>HTML body ✓</p>"
    assert gmail.message(args) == gmail.message(args)  # the same bytes each time: no random boundary


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"subject": "Hi\r\nBcc: everyone@example.com"}, "subject is one line"),
        ({"to": ["ana@example.com, eve@example.com"]}, "not one e-mail address"),
        ({"to": ["ana@example.com\r\nBcc: eve@example.com"]}, "not one e-mail address"),
        ({"cc": ["not-an-address"]}, "not one e-mail address"),
        ({"in_reply_to": "<a@b>\nX-Evil: 1"}, "in_reply_to is one line"),
        ({"to": []}, "at least one address"),
    ],
)
def test_gmail_refuses_header_injection_and_bad_addresses(change, why):
    args = {"to": ["ana@example.com"], "subject": "Hi", "text": "x", **change}
    with pytest.raises(InvalidInput, match=why):
        gmail.build_body("send_email", args, {})


def test_gmail_leaves_other_actions_bodies_alone():
    assert gmail.build_body("search_emails", {}, None) is None
    assert gmail.shape("action", "search_emails", {"messages": []}) == {"messages": []}


def test_gmail_reads_nested_parts_and_cuts_very_long_text():
    long = "a" * (gmail.MAX_TEXT + 10)
    body = {"id": "m1", "payload": {"mimeType": "multipart/mixed", "parts": [
        {"mimeType": "multipart/related", "parts": [
            {"mimeType": "multipart/alternative", "parts": [
                {"mimeType": "text/plain", "body": {"data": _b64(long)}}]}]},
        {"mimeType": "image/png", "filename": "logo.png", "body": {"size": 10, "attachmentId": "A1"}}]}}  # fmt: skip
    got = gmail.read(body)
    assert len(got["text"]) == gmail.MAX_TEXT and got["truncated"] is True
    assert got["attachments"] == [{"filename": "logo.png", "mime_type": "image/png", "size": 10, "attachment_id": "A1"}]


def test_gmail_history_is_one_item_per_new_message_and_a_partial_page_gives_no_next_cursor():
    page = {"history": [
        {"id": "7", "messagesAdded": [{"message": {"id": "m1", "threadId": "t"}}, {"message": {"id": "m2"}}]},
        {"id": "8", "messagesAdded": [{"message": {"id": "m1"}}]},  # seen in this page already
        {"id": "nope", "messagesAdded": [{"message": {"id": "m3"}}]},
    ], "historyId": "20"}  # fmt: skip
    got = gmail.new_messages(page)
    assert [(m["id"], m["history_id"]) for m in got["messages"]] == [("m1", 7), ("m2", 7)]
    assert got["history_id"] == 20
    assert "history_id" not in gmail.new_messages({**page, "nextPageToken": "x"})


def _message(raw: str) -> email.message.EmailMessage:
    return email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=default_policy)


def _received(labels: list[str] | None = None, **headers: str) -> dict:
    rows = [{"name": k.replace("_", "-"), "value": v} for k, v in headers.items()]
    return {"id": "m1", "threadId": "t1", "labelIds": labels or ["INBOX"], "payload": {"headers": rows}}


def test_a_gmail_reply_goes_where_the_e_mail_asks_and_keeps_its_conversation():
    asked = _received(From='"Lee, Ana" <ana@example.com>', Reply_To="Desk <desk@example.com>", Subject="RE: Hello",
                      Message_ID="<b@x.example>", References="<a@x.example> <b@x.example> junk")  # fmt: skip
    body = gmail.build_body("reply", {"id": "m1", "text": "Thanks"}, {"raw": "", "original": asked})
    assert set(body) == {"raw", "threadId"} and body["threadId"] == "t1"  # what was read is not sent
    msg = _message(body["raw"])
    assert msg["To"] == "desk@example.com" and msg["Subject"] == "RE: Hello"
    assert msg["In-Reply-To"] == "<b@x.example>" and msg["References"] == "<a@x.example> <b@x.example>"
    mine = _received(["SENT"], From="me@example.com", To="ana@example.com, bo@example.com", Subject="Hello")
    msg = _message(gmail.build_body("reply", {"text": "One more thing"}, {"original": mine})["raw"])
    assert msg["To"] == "ana@example.com, bo@example.com" and msg["Subject"] == "Re: Hello"
    assert msg["In-Reply-To"] is None


def test_an_e_mail_cannot_put_headers_into_its_reply():
    hostile = _received(From="ana@example.com", Subject="Hi\r\nBcc: eve@example.com",
                        Message_ID="<a@b>\r\nX-Evil: 1", References="<c@d>\r\nBcc: eve@example.com")  # fmt: skip
    msg = _message(gmail.build_body("reply", {"text": "x"}, {"original": hostile})["raw"])
    assert msg["Bcc"] is None and msg["X-Evil"] is None and msg["Subject"] == "Re: Hi Bcc: eve@example.com"
    with pytest.raises(InvalidInput, match="nobody to answer"):
        gmail.build_body("reply", {"text": "x"}, {"original": _received(From="undisclosed-recipients:;")})


async def test_an_action_that_looks_something_up_sends_nothing_when_that_fails():
    m = builtin()["gmail"]
    sent: list[str] = []

    def answer(r: httpx.Request) -> httpx.Response:
        sent.append(r.method)
        return httpx.Response(200, json=[])

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        calls = Calls(m, {}, Credential("oauth2", "t"), client)
        with pytest.raises(executor.ConnectorError, match="needs to know first"):
            await calls.action(m.action("reply"), {"id": "m1", "text": "Hi"})
    assert sent == ["GET"]
    shown = Calls(m, {}, None).build(m.action("reply").request, Calls(m, {}, None).names(args={"text": "Hi"}),
                                     action="reply")  # fmt: skip
    assert shown.body == {"raw": "<the reply, once the e-mail it answers is read>"}  # a preview asks nothing


@pytest.mark.parametrize("change", [{"lookup": {"method": "POST", "path": "/x"}}, {"paginate": {"style": "link"}}])
def test_a_lookup_is_one_get_before_an_action_that_is_not_a_list(change):
    doc = builtin()["gmail"].model_dump(mode="json", exclude_none=True)
    next(a for a in doc["actions"] if a["name"] == "reply").update(change)
    with pytest.raises(InvalidInput, match="lookup is one GET"):
        parse(doc)


def test_gmail_cuts_each_message_of_a_conversation():
    part = {"mimeType": "text/plain", "body": {"data": _b64("a" * (gmail.MAX_THREAD_TEXT + 1))}}
    got = gmail.shape("action", "read_thread", {"id": "t1", "messages": [{"id": "m1", "payload": part}]})
    assert len(got["messages"][0]["text"]) == gmail.MAX_THREAD_TEXT and got["messages"][0]["truncated"] is True


# --- Google Sheets ----------------------------------------------------------------------------------------------------


def test_sheet_rows_are_numbered_from_where_the_range_starts():
    values = [["Name", "Name", ""], ["Ana", "x"], [""], ["Bo"]]
    got = google_sheets.rows({"range": "'Q4 leads'!B3:E9", "values": values})
    assert got["header"] == ["Name", "column_2", "column_3"]
    assert [r["row"] for r in got["rows"]] == [4, 6] and got["last_row"] == 6
    assert got["rows"][1]["fields"] == {"Name": "Bo", "column_2": "", "column_3": ""}
    assert google_sheets.rows({"range": "Sheet1!A1:Z1000"})["last_row"] == 1


# --- Google Drive -----------------------------------------------------------------------------------------------------


def test_drive_upload_is_one_multipart_related_body_drive_can_read():
    raw = google_drive.upload({"name": "réport.csv", "content": "a,b\r\n1,2\r\n", "mime_type": "text/csv",
                               "folder_id": "F1", "convert": True})  # fmt: skip
    head = f"Content-Type: {raw.content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode()
    msg = email.message_from_bytes(head + raw.content, policy=default_policy)
    meta, content = list(msg.iter_parts())
    assert msg.get_content_type() == "multipart/related"
    assert json.loads(meta.get_content()) == {"name": "réport.csv", "parents": ["F1"],
                                              "mimeType": "application/vnd.google-apps.spreadsheet"}  # fmt: skip
    assert content.get_content_type() == "text/csv" and content.get_content() == "a,b\r\n1,2\r\n"
    same = {"name": "n", "content": "x"}
    assert google_drive.upload(same).content == google_drive.upload(dict(same)).content
    with pytest.raises(InvalidInput):
        google_drive.upload({"name": "two\nlines", "content": "x"})


# --- Jira -------------------------------------------------------------------------------------------------------------

JIRA = ["read:jira-work", "write:jira-work"]
SITES = [
    {"id": "11111111-aaaa", "url": "https://acme.atlassian.net", "name": "acme", "scopes": JIRA},
    {"id": "22222222-bbbb", "url": "https://acme-labs.atlassian.net", "name": "acme-labs", "scopes": JIRA},
    {"id": "33333333-cccc", "url": "https://acme.atlassian.net", "name": "acme", "scopes": ["read:confluence-space"]},
    {"id": "../../evil", "url": "https://evil.atlassian.net", "name": "evil", "scopes": JIRA},
]


def test_jira_keeps_the_only_jira_site_or_the_one_an_admin_named():
    assert jira.pick_site(SITES[:1] + SITES[2:], None)["cloud_id"] == "11111111-aaaa"  # Confluence and a bad id skipped
    assert jira.pick_site(SITES, "acme-labs") == {"cloud_id": "22222222-bbbb", "site_url": "https://acme-labs.atlassian.net",
                                                  "site_name": "acme-labs"}  # fmt: skip
    with pytest.raises(InvalidInput, match="several Jira sites"):
        jira.pick_site(SITES, None)
    with pytest.raises(InvalidInput, match=r"cannot reach the Jira site https://other\.atlassian\.net"):
        jira.pick_site(SITES, "other")
    with pytest.raises(InvalidInput, match="no Jira site"):
        jira.pick_site(SITES[2:3], None)
    with pytest.raises(InvalidInput, match="no Jira site"):
        jira.pick_site({"not": "a list"}, None)


async def test_jira_after_connect_asks_atlassian_with_the_new_token():
    seen = []

    async def call(method, url, **kw):
        seen.append((method, url))
        return executor.Answer(200, httpx.Headers(), b"", SITES[:1])

    got = await jira.after_connect(hooks.HookContext("jira", {}, call))
    assert got["cloud_id"] == "11111111-aaaa" and seen == [("GET", jira.RESOURCES)]

    async def refused(method, url, **kw):
        return executor.Answer(401, httpx.Headers(), b"", {"message": "Unauthorized"})

    with pytest.raises(executor.ConnectorError, match="401"):
        await jira.after_connect(hooks.HookContext("jira", {}, refused))


async def test_jira_requests_go_to_the_site_found_when_connecting_and_its_id_stays_in_its_segment():
    m = builtin()["jira"]
    seen = []

    def handler(r):
        seen.append(r.url.raw_path)
        return httpx.Response(200, json={"accountId": "x"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        c = Calls(m, {}, Credential("oauth2", "t", None, {"cloud_id": "abc/../../x"}), client)
        await c.action(m.action("who_am_i"), {})
    assert seen == [b"/ex/jira/abc%2F..%2F..%2Fx/rest/api/2/myself"]


# --- HubSpot ----------------------------------------------------------------------------------------------------------


async def test_a_hubspot_note_is_dated_now():
    m = builtin()["hubspot"]
    seen = []

    def handler(r):
        seen.append(json.loads(r.content))
        return httpx.Response(201, json={"id": "n1"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        c = Calls(m, {}, Credential("oauth2", "t"), client)
        await c.action(m.action("add_note_to_contact"), {"contact_id": "51", "body": "hi"})
    stamp = seen[0]["properties"]["hs_timestamp"]
    when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    assert stamp.endswith("Z") and abs((datetime.now(UTC) - when).total_seconds()) < 60


# --- export -----------------------------------------------------------------------------------------------------------


def _exported(cid: str, action: str) -> tuple[dict | None, list[str]]:
    m = builtin()[cid]
    notes: list[str] = []
    return lowering._http_config(m, m.action(action), {}, notes, where="Agent"), notes


def test_an_export_keeps_plain_requests_and_says_what_it_cannot_carry():
    assert _exported("gmail", "send_email")[0] is None  # its MIME message is built in code
    assert _exported("gmail", "search_emails")[0] is not None
    assert _exported("gmail", "reply")[0] is None and _exported("gmail", "create_draft")[0] is None
    config, notes = _exported("gmail", "read_email")
    assert config is not None and any("raw answer" in n for n in notes)
    config, notes = _exported("jira", "create_issue")
    assert config is None and any("when you connect" in n for n in notes)
    assert _exported("google_drive", "upload_file")[0] is None
    assert _exported("google_drive", "search_files")[0] is not None
    assert _exported("google_sheets", "append_row")[0] is not None
    assert _exported("hubspot", "create_contact")[0] is not None


# --- docs -------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("cid", sorted(builtin()))
def test_every_connector_has_a_user_guide_page_with_its_set_up_and_scopes(cid):
    page = DOCS / f"{cid}.md"
    assert page.exists(), f"docs/user-guide/connectors/{cid}.md is missing"
    text = page.read_text()
    m = builtin()[cid]
    assert text.startswith(f"# {m.title}")
    for a in m.actions:
        assert a.title in text, f"{cid}: the page does not list the action '{a.title}'"
    for t in m.triggers:
        assert t.title in text, f"{cid}: the page does not list the trigger '{t.title}'"
    for scope in m.scopes():
        assert scope in text, f"{cid}: the page does not list the scope {scope}"
    assert cid in (DOCS / "index.md").read_text()


async def test_one_google_client_serves_gmail_sheets_and_drive(app, cclient, monkeypatch):  # noqa: F811
    for cid in ("gmail", "google_sheets", "google_drive"):
        await enable(cclient, cid)
    async with app.state.db.sessionmaker() as s:
        row = await s.scalar(select(OAuthClient).where(OAuthClient.issuer == "https://accounts.google.com"))
    assert row is not None
    assert row.resources == ["connector:gmail", "connector:google_drive", "connector:google_sheets"]
    for cid in ("gmail", "google_sheets", "google_drive"):  # each signs in with it
        await connect(cclient, provider_for(monkeypatch, cid), cid, service=True)
