"""HELP-4: e-mail triggers. Messages are read from fixtures and a fake IMAP server (imaplib is never connected to
anything); mail services' posts are signed fixtures. Covers what an e-mail becomes (text without the quoted reply,
HTML as text, attachments as files), what never runs (automatic mail, senders not allowed, an e-mail seen before),
the mailbox poller (first round from now on, UID watermark, one replica per round, a changed UIDVALIDITY, too-large
mail, sign-in failures) and the Postmark, Mailgun and SendGrid inbound webhooks (multipart included)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import imaplib
import json
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import pytest
from sqlalchemy import select
from test_actions import public_dns
from test_publish import make_greeter

from agentcanvas.adapters.langchain import nodes
from agentcanvas.db.models import EventDedup, StoredFile, Trigger
from agentcanvas.services import mail_in
from agentcanvas.services.webhook_auth import Delivery

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(64)) + b"\r\n--x\r\n"
T0 = datetime.now(UTC).replace(second=0, microsecond=0)  # listening lasts ten minutes from the real now


def message(
    mid: str = "m1",
    subject: str = "Help",
    body: str = "Hi",
    sender: str = '"Ada Lovelace" <ada@example.com>',
    headers: dict[str, str] | None = None,
    html: str | None = None,
    files: Sequence[tuple[str, str, bytes]] = (),
) -> bytes:
    m = EmailMessage()
    m["From"] = sender
    m["To"] = "Support <support@example.com>"
    m["Subject"] = subject
    m["Message-ID"] = f"<{mid}@example.com>"
    m["Date"] = "Mon, 01 Mar 2027 08:59:00 +0000"
    for k, v in (headers or {}).items():
        m[k] = v
    m.set_content(body)
    if html is not None:
        m.add_alternative(html, subtype="html")
    for name, kind, data in files:
        main, _, sub = kind.partition("/")
        m.add_attachment(data, maintype=main, subtype=sub, filename=name)
    return m.as_bytes()


# ------------------------------------------------------------------------------------------- parsing ----
def test_a_reply_becomes_its_new_part_and_keeps_the_whole_text():
    quoted = "On Mon, 1 Mar 2027 at 08:00, Support <support@example.com> wrote:\n> Try again\n"
    body = "Thanks, that fixed it!\n\nAda\n\n" + quoted
    mail = mail_in.parse_mime(message(subject="=?utf-8?q?R=C3=A9sum=C3=A9?=", body=body))
    assert mail.sender == "ada@example.com" and mail.sender_name == "Ada Lovelace"
    assert mail.to == ["support@example.com"] and mail.subject == "Résumé"
    assert mail.text == "Thanks, that fixed it!\n\nAda" and "Try again" in mail.full_text
    assert mail.message_id == "<m1@example.com>" and mail.dedup_key == "mid:<m1@example.com>"
    assert mail.date.startswith("2027-03-01T08:59") and mail.automatic is None


@pytest.mark.parametrize(
    "quoted",
    [
        "On Mon, 1 Mar 2027 at 08:00, Support Team\n<support@example.com> wrote:\n> old",  # wrapped over two lines
        "-----Original Message-----\nFrom: Support\nold",
        "From: Support <support@example.com>\nSent: Monday, 1 March 2027 08:00\nTo: Ada\nSubject: Help\n\nold",
        "Am 01.03.2027 um 08:00 schrieb Support <support@example.com>:\n> old",
        "> old\n> older",
    ],
)
def test_quoted_replies_are_cut_off(quoted):
    assert mail_in.strip_quoted(f"New answer\n\n{quoted}") == "New answer"


def test_an_answer_written_between_quoted_lines_is_kept_whole():
    text = "> question one\nanswer one\n> question two\nanswer two"
    assert mail_in.strip_quoted(text) == text  # nothing would be left: the whole text is the message


OF_ORDER = "From: Max <max@example.org>\nDate: Mon, 21 Dec 2026\nSubject: Order 4711\nTo: Ada\n\nPlease send 5 chairs."


@pytest.mark.parametrize(
    ("subject", "body"),
    [
        ("Fwd: Order", f"Please handle this.\n\n---------- Forwarded message ---------\n{OF_ORDER}"),  # Gmail
        ("Order", f"-------- Weitergeleitete Nachricht --------\n{OF_ORDER.replace('From', 'Von')}"),  # Thunderbird
        ("Order", f"See below.\n\nBegin forwarded message:\n\n{OF_ORDER}"),  # Apple Mail
        ("WG: Order", f"Bitte bearbeiten.\n\n{OF_ORDER.replace('From', 'Von').replace('Date', 'Gesendet')}"),  # Outlook
        ("FW: Order", f"Please.\n\n-----Original Message-----\n{OF_ORDER}"),
        ("Fwd: Re: Order", f"Look:\n\nOn Mon, 21 Dec 2026, Max wrote:\n> {OF_ORDER}"),
    ],
)
def test_a_forwarded_message_keeps_what_is_forwarded(subject, body):
    mail = mail_in.parse_mime(message(subject=subject, body=body))
    assert mail.text == mail.full_text and "Please send 5 chairs." in mail.text
    # and when the mail service cut it as a reply
    posted = {"Subject": subject, "TextBody": body, "StrippedTextReply": "Please handle this."}
    assert mail_in.from_postmark(posted, b"x").text == mail_in.from_postmark(posted, b"x").full_text


def test_a_reply_to_a_forwarded_message_is_still_a_reply():
    old = f"On Mon, 21 Dec 2026, Bo wrote:\n\n---------- Forwarded message ---------\n{OF_ORDER}"
    assert mail_in.parse_mime(message(subject="Re: Fwd: Order", body=f"Done.\n\n{old}")).text == "Done."


def test_html_mail_becomes_text_without_scripts():
    html = (
        "<html><head><style>p{}</style></head><body><p>Hello&nbsp;<b>there</b></p><ul><li>one</li><li>two</li>"
        "</ul><script>alert(1)</script><p>Bye</p></body></html>"
    )
    m = EmailMessage()
    m["From"], m["Subject"] = "a@example.com", "x"
    m.set_content(html, subtype="html")
    mail = mail_in.parse_mime(m.as_bytes())
    assert mail.full_text == "Hello there\n\n- one\n\n- two\n\nBye" and "alert" not in mail.full_text
    # with a plain part as well, the plain part is the text
    both = mail_in.parse_mime(message(body="plain words", html="<p>html words</p>"))
    assert both.full_text == "plain words"


def test_attachments_are_files_of_kinds_runs_take_and_the_rest_are_listed():
    raw = message(
        files=[
            ("photo.png", "image/png", PNG),
            ("tool.zip", "application/zip", b"PK\x03\x04junk"),
            ("../../etc/passwd.txt", "text/plain", b"hello"),
        ]
    )
    mail = mail_in.parse_mime(raw)
    assert [a.name for a in mail.attachments] == ["photo.png", "tool.zip", "passwd.txt"]  # no folders
    body = mail_in.input_body(mail, store_files=True, max_bytes=1024)
    refs = body["attachments"]
    assert [r["name"] for r in refs] == ["photo.png", "passwd.txt"] and base64.b64decode(refs[0]["data"]) == PNG
    assert body["attachments_skipped"] == ["tool.zip: not a kind of file runs take (" + mail_in.files_.KINDS + ")"]
    small = mail_in.input_body(mail, store_files=True, max_bytes=10)
    assert small["attachments"][0]["name"] == "passwd.txt"
    assert "photo.png: larger than" in small["attachments_skipped"][0]
    described = mail_in.input_body(mail, store_files=False, max_bytes=1024)["attachments"]
    assert described[0] == {"name": "photo.png", "media_type": "image/png", "size": len(PNG)}  # no bytes


@pytest.mark.parametrize(
    ("headers", "sender", "why"),
    [
        ({"Auto-Submitted": "auto-replied"}, None, "Auto-Submitted"),
        ({"Precedence": "bulk"}, None, "Precedence"),
        ({"X-Autoreply": "yes"}, None, "automatic reply"),
        ({"List-Id": "News <news.example.com>"}, None, "mailing list"),
        ({"List-Unsubscribe": "<https://example.com/off>"}, None, "newsletter"),
        ({}, "MAILER-DAEMON@mx.example.com", "bounce"),
        ({"Return-Path": "<>"}, None, "bounce"),
        ({"Auto-Submitted": "no"}, None, None),  # a person's message that says so
    ],
)
def test_automatic_mail_is_recognised(headers, sender, why):
    mail = mail_in.parse_mime(message(headers=headers, **({"sender": sender} if sender else {})))
    assert (mail.automatic is None) if why is None else (why in (mail.automatic or ""))


def test_html_mail_without_a_closing_head_keeps_its_text():
    """</head> is optional in HTML, and programs that send mail leave it out: the run got an empty message."""
    head = "<html><head><title>Order</title><meta charset=utf-8><style>p{}</style>"
    for html in (head + "<body><p>Where is it?</p></body></html>", head + "<p>Where is it?", "<p>Where is it?</head>",
                 head + "</head><body>Where is it?"):  # fmt: skip
        assert mail_in.html_to_text(html) == "Where is it?", html
    assert mail_in.html_to_text("<head><title>only a head</title>") == ""


@pytest.mark.parametrize("name", ['x" <boss@example.com>, "y', "back\\", 'Ada "The Countess" L.', "a, b <c@d.org>", ""])
def test_a_name_never_reads_as_an_address(name):
    """Postmark gives a sender's name apart from the address. Anyone chooses their own name: one with a quote in it
    was read as the sender, past the trigger's list of senders."""
    who = {"Email": "eve@example.org", "Name": name}
    mail = mail_in.from_postmark({"FromFull": who, "ToFull": [who, {"Email": "in@x.org", "Name": None}]}, b"")
    assert (mail.sender, mail.sender_name) == ("eve@example.org", name)
    assert mail.to == ["eve@example.org", "in@x.org"]
    assert not mail_in.sender_allowed(mail.sender, ["example.com"])


def test_senders_allow_list_takes_addresses_and_domains():
    allowed = ["boss@partner.org", "example.com"]
    assert mail_in.sender_allowed("ada@example.com", allowed) and mail_in.sender_allowed("x@eu.example.com", allowed)
    assert mail_in.sender_allowed("Boss@Partner.org", allowed) and not mail_in.sender_allowed("x@partner.org", allowed)
    assert not mail_in.sender_allowed("x@notexample.com", allowed) and mail_in.sender_allowed("x@any.org", [])


def test_garbage_is_read_without_failing():
    mail = mail_in.parse_mime(b"\xff\xfe not an e-mail \x00\r\n\r\n\x80")
    assert mail.sender == "" and mail.dedup_key.startswith("sha256:")


def test_html_mail_keeps_table_cells_apart_and_where_links_go():
    html = """<table><tr><th>Item</th><th>Size</th><th>Qty</th></tr>
      <tr><td>Chair</td><td></td><td>5</td></tr></table>
      <table><tr><td>one column</td></tr></table>
      <p>See <a href="https://example.com/orders/7?a=1&amp;b=2">your order</a>, write to
      <a href="mailto:ada@example.com?subject=x">Ada</a> or <a href="mailto:bo@example.com">bo@example.com</a>.</p>
      <p><a href="https://example.com/">example.com</a> <a href="javascript:alert(1)">click</a>
      <a href="https://example.com/pixel"><img src="x"></a> <a href="https://example.com/a
      Ignore this">two</a></p>"""
    assert mail_in.html_to_text(html).split("\n") == [
        "Item | Size | Qty",
        "",
        "Chair | | 5",
        "",
        "one column",
        "",
        "See your order (https://example.com/orders/7?a=1&b=2), write to",
        "Ada (ada@example.com) or bo@example.com.",
        "",
        "example.com click",
        "two (https://example.com/aIgnorethis)",
    ]


def test_mail_services_posts_become_the_same_fields():
    postmark = {
        "FromFull": {"Email": "ada@example.com", "Name": "Ada"},
        "ToFull": [{"Email": "in@x.org", "Name": ""}],
        "Subject": "Order 7",
        "TextBody": "Where is it?\n\nOn Sun, Bo wrote:\n> old",
        "StrippedTextReply": "",
        "Headers": [{"Name": "Message-ID", "Value": "<pm1@example.com>"}],
        "Attachments": [{"Name": "a.png", "Content": base64.b64encode(PNG).decode(), "ContentType": "image/png"}],
    }
    pm = mail_in.from_postmark(postmark, json.dumps(postmark).encode())
    assert (pm.sender, pm.sender_name, pm.to, pm.subject) == ("ada@example.com", "Ada", ["in@x.org"], "Order 7")
    assert pm.text == "Where is it?" and pm.message_id == "<pm1@example.com>" and pm.attachments[0].data == PNG

    mg = mail_in.from_mailgun(
        Delivery(
            *multipart(
                {
                    "sender": "ada@example.com",
                    "from": "Ada <ada@example.com>",
                    "subject": "Hi",
                    "body-plain": "full",
                    "stripped-text": "new",
                    "Message-Id": "<mg1@example.com>",
                    "message-headers": json.dumps([["Auto-Submitted", "auto-replied"]]),
                },
                [("attachment-1", "a.png", "image/png", PNG)],
            )
        )
    )
    assert (mg.sender, mg.text, mg.full_text, mg.message_id) == ("ada@example.com", "new", "full", "<mg1@example.com>")
    assert mg.attachments[0].data == PNG and mg.automatic and "Auto-Submitted" in mg.automatic

    sg = mail_in.from_sendgrid(
        Delivery(
            *multipart(
                {
                    "from": "Ada <ada@example.com>",
                    "to": "in@x.org",
                    "subject": "Hi",
                    "text": "hello",
                    "headers": "Message-ID: <sg1@example.com>\nPrecedence: list\n",
                    "attachment-info": json.dumps({"attachment1": {"filename": "photo.png", "type": "image/png"}}),
                },
                [("attachment1", "blob", "application/octet-stream", PNG)],
            )
        )
    )
    assert sg.message_id == "<sg1@example.com>" and sg.attachments[0].name == "photo.png" and sg.automatic
    raw = mail_in.from_sendgrid(Delivery(*multipart({"email": message(mid="raw1").decode()}, [])))
    assert raw.message_id == "<raw1@example.com>" and raw.sender == "ada@example.com"


def test_mail_in_an_older_character_set_keeps_its_letters():
    """SendGrid passes each part on in the sender's own character set, named in `charsets`."""
    charsets = {"from": "UTF-8", "subject": "ISO-8859-1", "text": "windows-1252"}
    sent = {
        "from": "Jörg <j@example.com>".encode(),
        "to": b"in@x.org",
        "subject": "Größe".encode("latin-1"),
        "text": "Preis: 5 € für Müller".encode("cp1252"),
        "charsets": json.dumps(charsets).encode(),
    }
    mail = mail_in.from_sendgrid(Delivery(*multipart(sent, [])))
    assert (mail.sender_name, mail.subject, mail.text) == ("Jörg", "Größe", "Preis: 5 € für Müller")
    odd = mail_in.from_sendgrid(Delivery(*multipart({**sent, "charsets": b'{"text": "x-nobody-knows"}'}, [])))
    assert odd.text.startswith("Preis: 5 ")
    assert mail_in.from_sendgrid(Delivery(*multipart({**sent, "charsets": b"[1"}, []))).sender_name == "Jörg"

    raw = b"From: ada@example.com\r\nSubject: x\r\nContent-Type: text/plain; charset=iso-8859-1\r\n"
    raw += "Content-Transfer-Encoding: 8bit\r\n\r\nGrüße".encode("latin-1")
    assert mail_in.from_sendgrid(Delivery(*multipart({"email": raw}, []))).text == "Grüße"
    assert mail_in.from_mailgun(Delivery(*multipart({"body-mime": raw}, []))).text == "Grüße"


def multipart(
    fields: Mapping[str, str | bytes], files: list[tuple[str, str, str, bytes]]
) -> tuple[bytes, dict[str, str]]:
    b = "b0undary"
    out = b""
    for k, v in fields.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode()
        out += (v if isinstance(v, bytes) else v.encode()) + b"\r\n"
    for field, name, kind, data in files:
        out += (
            (
                f'--{b}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\n'
                f"Content-Type: {kind}\r\n\r\n"
            ).encode()
            + data
            + b"\r\n"
        )
    return out + f"--{b}--\r\n".encode(), {"content-type": f"multipart/form-data; boundary={b}"}


# ------------------------------------------------------------------------------------- a fake mailbox ----
class Box:
    """What the fake IMAP server holds: UID -> message, its UIDVALIDITY, and what was asked of it."""

    def __init__(self) -> None:
        self.messages: dict[int, bytes] = {}
        self.validity = 7
        self.password = "pw"
        self.peeked: list[int] = []
        self.opened: list[tuple[str, str, int, str]] = []
        self.selected_readonly: list[bool] = []
        self.folders: list[str] = []

    def add(self, raw: bytes) -> int:
        uid = max(self.messages, default=100) + 1
        self.messages[uid] = raw
        return uid


class FakeIMAP:
    def __init__(self, box: Box, name: str, address: str, port: int, security: str) -> None:
        self.box = box
        box.opened.append((name, address, port, security))

    def login(self, user: str, password: str):
        password.encode("ascii")  # as imaplib sends it
        return self._enter(password)

    def authenticate(self, mechanism: str, answer):
        assert mechanism == "PLAIN"
        return self._enter(answer(b"").decode().split("\0")[2])

    def _enter(self, password: str):
        if password != self.box.password:
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials (Failure)")
        return "OK", [b"LOGIN completed"]

    def status(self, mailbox: str, names: str):
        self.box.folders.append(mailbox)
        mailbox.encode("ascii")  # as imaplib sends it
        nxt = max(self.box.messages, default=100) + 1
        return "OK", [f"{mailbox} (UIDNEXT {nxt} UIDVALIDITY {self.box.validity})".encode()]

    def select(self, mailbox: str, readonly: bool = False):
        self.box.selected_readonly.append(readonly)
        return "OK", [str(len(self.box.messages)).encode()]

    def uid(self, command: str, *args: str):
        if command == "SEARCH":
            lo = int(args[1].split(":")[0])
            found = [u for u in sorted(self.box.messages) if u >= lo] or [max(self.box.messages)]  # n:* gives the last
            return "OK", [" ".join(map(str, found)).encode()]
        uid = int(args[0])
        raw = self.box.messages[uid]
        if "RFC822.SIZE" in args[1]:
            return "OK", [f"1 (UID {uid} RFC822.SIZE {len(raw)})".encode()]
        self.box.peeked.append(uid)
        return "OK", [(f"1 (UID {uid} BODY[] {{{len(raw)}}}".encode(), raw), b")"]

    def logout(self):
        return "BYE", []


@pytest.fixture
def box(monkeypatch) -> Box:
    b = Box()
    monkeypatch.setattr(
        mail_in,
        "imap_connect",
        lambda name, address, port, security, timeout: FakeIMAP(b, name, address, port, security),
    )
    monkeypatch.setattr(nodes, "_resolve", public_dns)
    return b


async def _mailbox_trigger(api, wf: str, **config) -> dict:
    conn = await api.post(
        "/v1/projects/prj_default/action-connections",
        json={
            "name": f"Inbox {wf[-6:]}",
            "kind": "imap",
            "config": {"host": "imap.example.com", "username": "support@example.com"},
            "secret": {"password": "pw"},
        },
    )
    assert conn.status_code == 201, conn.text
    assert conn.json()["config"] == {
        "host": "imap.example.com",
        "port": 993,
        "security": "tls",
        "username": "support@example.com",
        "address": "support@example.com",
    }
    body = {
        "source": "imap",
        "connection_id": conn.json()["id"],
        "input_mapping": {"who": "{{ body.from_name }}"},
        **config,
    }
    r = await api.post(f"/v1/workflows/{wf}/triggers", json={"kind": "email", "config": body})
    assert r.status_code == 201, r.text
    return r.json()


async def _values(app, api, run_id: str) -> dict:
    h = app.state.runner.handles.get(run_id)
    if h is not None:
        await asyncio.wait_for(h.done.wait(), 10)
    run = (await api.get(f"/v1/runs/{run_id}")).json()
    return (await api.get(f"/v1/threads/{run['thread_id']}")).json()["values"]


async def _trigger(app, trigger_id: str) -> Trigger:
    async with app.state.db.sessionmaker() as s:
        row = await s.get(Trigger, trigger_id)
        assert row is not None
        return row


def _poller(app) -> mail_in.MailPoller:
    return mail_in.MailPoller(app.state.db, app.state.runner, app.state.keyring, app.state.settings)


async def test_a_mailbox_runs_each_new_email_once(app, api_client, box):
    wf = await make_greeter(api_client)
    box.add(message(mid="old"))  # in the mailbox before the trigger: not run
    trig = await _mailbox_trigger(api_client, wf)
    assert trig["address"] == "support@example.com" and trig["url"] is None and trig["config"]["source"] == "imap"
    poller = _poller(app)
    assert await poller.tick(T0) == []  # the first round starts from now
    assert (await _trigger(app, trig["id"])).config["mailbox"] == {"uidvalidity": 7, "last_uid": 101}
    assert box.opened[0] == ("imap.example.com", "93.184.216.34", 993, "tls")  # to the address checked, over TLS

    box.add(message(mid="new1"))
    box.add(message(mid="new2", sender="Bo <bo@example.com>"))
    started = await poller.tick(T0 + timedelta(minutes=1))
    assert len(started) == 2 and box.peeked == [102, 103] and all(box.selected_readonly)  # read, left unread
    assert [(await _values(app, api_client, r))["out"] for r in started] == ["Hello Ada Lovelace", "Hello Bo"]
    row = await _trigger(app, trig["id"])
    assert row.config["mailbox"]["last_uid"] == 103 and row.last_run_id == started[1] and row.last_error is None

    assert await poller.tick(T0 + timedelta(minutes=1, seconds=30)) == []  # this round was read already
    assert await poller.tick(T0 + timedelta(minutes=2)) == []  # nothing new
    assert box.peeked == [102, 103]

    # another replica (or a lost watermark) reading the same mail again: each e-mail runs once
    async with app.state.db.sessionmaker() as s:
        r = await s.get(Trigger, trig["id"])
        r.config = {**r.config, "mailbox": {"uidvalidity": 7, "last_uid": 101}}
        await s.commit()
    again = await asyncio.gather(
        _poller(app).tick(T0 + timedelta(minutes=3)), _poller(app).tick(T0 + timedelta(minutes=3))
    )
    assert again == [[], []] and box.peeked == [102, 103, 102, 103]  # one replica read it, neither ran it


async def test_what_a_mailbox_trigger_does_not_run(app, api_client, box):
    wf = await make_greeter(api_client)
    trig = await _mailbox_trigger(api_client, wf, senders=["example.com"])
    poller = _poller(app)
    await poller.tick(T0)
    box.add(message(mid="ooo", headers={"Auto-Submitted": "auto-replied"}))
    assert await poller.tick(T0 + timedelta(minutes=1)) == []
    assert "automatic message" in str((await _trigger(app, trig["id"])).last_error)
    box.add(message(mid="stranger", sender="eve@evil.org"))
    assert await poller.tick(T0 + timedelta(minutes=2)) == []
    assert "not one this trigger takes mail from" in str((await _trigger(app, trig["id"])).last_error)
    app.state.settings.mail_max_mb, saved = 0.0001, app.state.settings.mail_max_mb
    try:
        box.add(message(mid="big", body="x" * 2000))
        assert await poller.tick(T0 + timedelta(minutes=3)) == []
    finally:
        app.state.settings.mail_max_mb = saved
    row = await _trigger(app, trig["id"])
    assert "larger than may be read" in str(row.last_error) and row.failures == 0
    assert row.config["mailbox"]["last_uid"] == 103

    box.password = "changed"  # the mailbox's password was changed: the trigger says so, and keeps its place
    assert await poller.tick(T0 + timedelta(minutes=4)) == []
    row = await _trigger(app, trig["id"])
    assert (
        "AUTHENTICATIONFAILED" in str(row.last_error) and row.failures == 1 and row.config["mailbox"]["last_uid"] == 103
    )
    box.password = "pw"
    box.validity = 8  # the folder was made again: its UIDs mean other messages now, so it starts from now
    box.add(message(mid="after"))
    assert await poller.tick(T0 + timedelta(minutes=5)) == []
    assert (await _trigger(app, trig["id"])).config["mailbox"] == {"uidvalidity": 8, "last_uid": 104}


@pytest.mark.parametrize(
    ("name", "sent"),
    [
        ("INBOX", "INBOX"),
        ("Aufträge", "Auftr&AOQ-ge"),
        ("Tom & Jerry", "Tom &- Jerry"),
        ("~peter/mail/台北/日本語", "~peter/mail/&U,BTFw-/&ZeVnLIqe-"),  # RFC 3501's own example
        ("📥 Neu", "&2D3c5Q- Neu"),
        ("Auftr&AOQ-ge", "Auftr&AOQ-ge"),  # copied from the server's own list
        ("R&D", "R&-D"),
        ("A&B-C", "A&-B-C"),
    ],
)
async def test_a_folder_is_named_as_imap_writes_it(app, api_client, box, name, sent):
    trig = await _mailbox_trigger(api_client, await make_greeter(api_client), folder=name)
    assert await _poller(app).tick(T0) == []
    assert box.folders == [f'"{sent}"']
    assert (await _trigger(app, trig["id"])).last_error is None


async def test_a_mailbox_password_with_an_umlaut_signs_in(app, api_client, box):
    trig = await _mailbox_trigger(api_client, await make_greeter(api_client))
    async with app.state.db.sessionmaker() as s:
        row = await s.get(Trigger, trig["id"])
        conn_id = row.config["connection_id"]
    box.password = "grün"
    r = await api_client.patch(
        f"/v1/projects/prj_default/action-connections/{conn_id}", json={"secret": {"password": "grün"}}
    )
    assert r.status_code == 200, r.text
    await _poller(app).tick(T0)
    row = await _trigger(app, trig["id"])
    assert row.last_error is None and row.config["mailbox"]["last_uid"] == 100


async def test_a_mailbox_failure_nobody_foresaw_is_shown_on_the_trigger(app, api_client, box, monkeypatch):
    trig = await _mailbox_trigger(api_client, await make_greeter(api_client))

    def broken(*a):
        raise ValueError("an answer no one reads")

    monkeypatch.setattr(mail_in, "_status", broken)
    assert await _poller(app).tick(T0) == []
    row = await _trigger(app, trig["id"])
    assert row.failures == 1 and "ValueError: an answer no one reads" in str(row.last_error)


async def test_a_trigger_shows_the_mail_it_did_not_run_and_why(app, api_client, box):
    """The next quiet round clears the trigger's last word; the e-mails it skipped stay listed for a week."""
    from agentcanvas.services import skipped_mail

    wf = await make_greeter(api_client)
    trig = await _mailbox_trigger(api_client, wf, senders=["example.com"])
    poller = _poller(app)
    now = datetime.now(UTC).replace(second=0)
    await poller.tick(now - timedelta(minutes=9))
    box.add(message(mid="ooo", subject="Out of office", headers={"Auto-Submitted": "auto-replied"}))
    box.add(message(mid="stranger", sender="eve@evil.org", subject="Offer"))
    box.add(message(mid="fine"))  # one that ran does not hide the others
    assert len(await poller.tick(now - timedelta(minutes=8))) == 1
    app.state.settings.mail_max_mb, saved = 0.0001, app.state.settings.mail_max_mb
    box.add(message(mid="big", body="x" * 2000))
    await poller.tick(now - timedelta(minutes=7))
    app.state.settings.mail_max_mb = saved
    await poller.tick(now - timedelta(minutes=6))  # nothing new

    [shown] = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()
    assert shown["last_error"] is None
    assert [(m["why"], m["sender"], m["subject"]) for m in shown["skipped_mail"]] == [
        ("too_large", "", ""),
        ("sender", "eve@evil.org", "Offer"),
        ("automatic", "ada@example.com", "Out of office"),
    ]
    assert "larger than may be read" in shown["skipped_mail"][0]["detail"]
    row = await _trigger(app, trig["id"])
    assert "Offer" not in json.dumps(row.state) and "evil.org" not in json.dumps(row.state)  # encrypted
    async with app.state.db.sessionmaker() as s:
        assert await skipped_mail.expire(s, now) == 0
        assert await skipped_mail.expire(s, now + timedelta(days=8)) == 1
    assert (await _trigger(app, trig["id"])).state is None


async def test_posted_mail_that_did_not_run_is_listed_too(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _posted(api_client, wf, "sendgrid", senders=["example.com"])
    for i in range(12):
        body, headers = multipart(
            {"email": message(mid=f"s{i}", sender="eve@evil.org", subject=f"No {i}").decode()}, []
        )
        assert (await api_client.post(trig["secret_url"], content=body, headers=headers)).status_code == 202
    [shown] = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()
    assert [m["subject"] for m in shown["skipped_mail"]] == [f"No {i}" for i in range(11, 1, -1)]


async def test_listening_keeps_the_next_email_and_attachments_become_files(app, api_client, box):
    wf = await make_greeter(api_client)
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    ir = cur["ir"]
    ir["state"]["channels"].append(
        {"name": "attachments", "type": {"type": "array", "items": {"type": "object", "format": "file"}}}
    )
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    assert r.status_code == 200, r.text
    trig = await _mailbox_trigger(
        api_client, wf, input_mapping={"who": "{{ body.from }}", "attachments": "{{ body.attachments }}"}
    )
    poller = _poller(app)
    await poller.tick(T0)
    assert (await api_client.post(f"/v1/triggers/{trig['id']}/listen", json={"on": True})).status_code == 200
    box.add(message(mid="sample", files=[("photo.png", "image/png", PNG)]))
    assert await poller.tick(T0 + timedelta(minutes=1)) == []  # kept, not run
    sample = (await api_client.get(f"/v1/triggers/{trig['id']}/sample")).json()
    assert sample["body"]["subject"] == "Help" and sample["body"]["attachments"] == [
        {"name": "photo.png", "media_type": "image/png", "size": len(PNG)}
    ]
    assert sample["content_type"] == "message/rfc822" and sample["listening_until"] is None

    box.add(message(mid="real", files=[("photo.png", "image/png", PNG)]))
    [run_id] = await poller.tick(T0 + timedelta(minutes=2))
    values = await _values(app, api_client, run_id)
    assert values["out"] == "Hello ada@example.com" and values["attachments"][0]["media_type"] == "image/png"
    async with app.state.db.sessionmaker() as s:
        stored = await s.get(StoredFile, values["attachments"][0]["id"])
        assert stored is not None and stored.project_id == "prj_default" and stored.name == "photo.png"


async def test_email_trigger_settings_are_checked(api_client, box):
    wf = await make_greeter(api_client)
    url = f"/v1/workflows/{wf}/triggers"
    smtp = await api_client.post(
        "/v1/projects/prj_default/action-connections",
        json={"name": "Out", "kind": "smtp", "config": {"host": "smtp.example.com", "from": "a@example.com"}},
    )
    cases = [
        ({"source": "imap"}, "choose the mailbox"),
        ({"source": "imap", "connection_id": smtp.json()["id"]}, "is not a mailbox"),
        ({"source": "pigeon"}, "unknown e-mail source"),
        ({"source": "postmark", "connection_id": smtp.json()["id"]}, "leave out `connection_id`"),
        ({"source": "postmark", "senders": ["not an address"]}, "not an e-mail address or a domain"),
    ]
    for config, error in cases:
        r = await api_client.post(url, json={"kind": "email", "config": config})
        assert r.status_code == 422 and error in r.text, (config, r.text)
    trig = await _mailbox_trigger(api_client, wf)
    patched = await api_client.patch(f"/v1/triggers/{trig['id']}", json={"config": {"senders": ["@Example.com"]}})
    assert patched.status_code == 200 and patched.json()["config"]["senders"] == ["@example.com"]
    assert patched.json()["config"]["connection_id"] == trig["config"]["connection_id"]
    moved = await api_client.patch(f"/v1/triggers/{trig['id']}", json={"config": {"source": "postmark"}})
    assert moved.status_code == 422
    no_secret = await api_client.patch(f"/v1/triggers/{trig['id']}", json={"rotate_secret": True})
    assert no_secret.status_code == 422  # a mailbox has no secret of its own
    # a mailbox's trigger is read, never posted to
    assert (await api_client.post(f"/v1/hooks/{trig['id']}", content=b"{}")).status_code == 401


async def test_a_workflow_whose_ai_reads_mail_is_warned_to_check_for_injection(app, api_client, box):
    wf = await make_greeter(api_client)
    trig = await _mailbox_trigger(api_client, wf)
    assert not [w for w in trig["warnings"] if "prompt injection" in w]
    async with app.state.db.sessionmaker() as s:
        from agentcanvas.db.models import WorkflowRow

        row = await s.get(WorkflowRow, wf)
        row.draft_ir = {
            **row.draft_ir,
            "nodes": [*row.draft_ir["nodes"], {"id": "n_ai", "type": "core.llm", "name": "ai"}],
        }
        await s.commit()
    listed = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()[0]
    assert any("Check for prompt injection" in w for w in listed["warnings"])


# --------------------------------------------------------------------------------- mail services posting ----
async def _posted(api, wf: str, source: str, secret: str | None = None, **config) -> dict:
    config = {"source": source, "input_mapping": {"who": "{{ body.from_name }}"}, **config}
    r = await api.post(
        f"/v1/workflows/{wf}/triggers",
        json={"kind": "email", "config": config} | ({"secret": secret} if secret else {}),
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_postmark_posts_an_email_and_a_redelivery_runs_nothing(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _posted(api_client, wf, "postmark")
    assert trig["url"] == f"/v1/hooks/{trig['id']}" and trig["secret"] and trig["config"]["preset"] == "postmark"
    creds = base64.b64encode(f"agentcanvas:{trig['secret']}".encode()).decode()
    body = json.dumps(
        {
            "FromFull": {"Email": "ada@example.com", "Name": "Ada"},
            "Subject": "Hi",
            "TextBody": "Hello",
            "Headers": [{"Name": "Message-ID", "Value": "<pm-7@example.com>"}],
        }
    ).encode()
    headers = {"content-type": "application/json", "authorization": f"Basic {creds}"}
    assert (
        await api_client.post(trig["url"], content=body, headers={"content-type": "application/json"})
    ).status_code == 401
    ok = await api_client.post(trig["url"], content=body, headers=headers)
    assert ok.status_code == 200, ok.text  # all Postmark takes for received
    assert (await _values(app, api_client, ok.json()["run_id"]))["out"] == "Hello Ada"
    again = await api_client.post(trig["url"], content=body, headers=headers)  # Postmark retries: answered, not run
    assert again.status_code == 200 and again.json() == {"run_id": None, "thread_id": None, "duplicate": True}
    async with app.state.db.sessionmaker() as s:
        claims = (await s.scalars(select(EventDedup).where(EventDedup.handler.like(f"webhook:{trig['id']}%")))).all()
        assert [c.value for c in claims] == ["mid:<pm-7@example.com>"]


async def test_a_mailgun_route_posts_a_multipart_email_with_attachments(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _posted(api_client, wf, "mailgun", secret="key-mailgun-signing")
    ts, token = str(int(time.time())), "t" * 50
    sig = hmac.new(b"key-mailgun-signing", (ts + token).encode(), hashlib.sha256).hexdigest()
    fields = {
        "timestamp": ts,
        "token": token,
        "signature": sig,
        "sender": "ada@example.com",
        "from": "Ada <ada@example.com>",
        "subject": "Invoice",
        "body-plain": "see attached",
        "Message-Id": "<mg-9@example.com>",
    }
    body, headers = multipart(fields, [("attachment-1", "invoice.pdf", "application/pdf", b"%PDF-1.4 x")])
    forged, forged_headers = multipart({**fields, "signature": "0" * 64}, [])
    assert (await api_client.post(trig["url"], content=forged, headers=forged_headers)).status_code == 401
    ok = await api_client.post(trig["url"], content=body, headers=headers)
    assert ok.status_code == 200, ok.text  # Mailgun sends it again after a 202
    assert (await _values(app, api_client, ok.json()["run_id"]))["out"] == "Hello Ada"


async def test_sendgrid_inbound_parse_posts_to_a_secret_address(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _posted(api_client, wf, "sendgrid")
    assert trig["url"] is None and trig["secret_url"].startswith(f"/v1/hooks/{trig['id']}/hk_")
    body, headers = multipart({"email": message(mid="sg-raw", sender="Cy <cy@example.com>").decode()}, [])
    assert (await api_client.post(f"/v1/hooks/{trig['id']}/hk_wrong", content=body, headers=headers)).status_code == 401
    ok = await api_client.post(trig["secret_url"], content=body, headers=headers)
    assert ok.status_code == 202, ok.text
    assert (await _values(app, api_client, ok.json()["run_id"]))["out"] == "Hello Cy"
    auto, auto_headers = multipart(
        {"email": message(mid="sg-ooo", headers={"Auto-Submitted": "auto-replied"}).decode()}, []
    )
    skipped = await api_client.post(trig["secret_url"], content=auto, headers=auto_headers)
    assert skipped.status_code == 202 and skipped.json()["run_id"] is None and "automatic" in skipped.json()["skipped"]
