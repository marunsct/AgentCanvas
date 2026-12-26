"""E-mail triggers (HELP-4): each e-mail that arrives starts a run.

Mail arrives in one of two ways (`EmailConfig.source`):

- **A mailbox** (`imap`): a project connection of kind `imap` (services/actions.py) names the server and the user
  that signs in. `MailPoller` looks at each enabled trigger's folder about once a minute (`AGENTCANVAS_MAIL_POLL_S`),
  claiming the round in one conditional UPDATE of the trigger's `last_fired`, as the schedules do, so one replica
  polls it at a time. The first round starts at the mail that arrives from then on; the trigger keeps the folder's
  UIDVALIDITY and the last UID it read in its `config` ("mailbox"), and a changed UIDVALIDITY (the folder was made
  again) starts afresh. Messages are read with `BODY.PEEK[]`: they stay unread and in place. imaplib blocks, so it
  runs in a thread; the server's address is resolved and checked once (never a link-local or cloud metadata
  address; only a public one in the hosted edition) and the connection goes to that address, TLS checking the
  server's name.
- **A mail service's inbound webhook** (`mailgun` route, `sendgrid` Inbound Parse, `postmark` inbound): the service
  posts each e-mail to the trigger's address, checked the way HELP-3 checks that service's webhooks (Mailgun's
  signature, Postmark's user name and password; SendGrid's Inbound Parse does not sign, so it gets a secret address).
  Multipart bodies are read (services/webhook_auth.py), so attachments arrive.

Other ways to read a mailbox (Gmail's API, Microsoft Graph: COMP connectors) register a `MailSource` with
`register_source`; the poller treats them like IMAP.

Every e-mail becomes the same input, whatever brought it (`Mail.fields`): `from`, `from_name`, `to`, `cc`,
`reply_to`, `subject`, `text` (the new part of a reply: quoted text and "On … wrote:" cut off; HTML turned into
text), `full_text`, `message_id` (for a Send email step's "reply to message"), `in_reply_to`, `date` and
`attachments` (stored as the project's files, `services/files.py`: only the kinds it keeps, at most
`MAX_ATTACHMENTS`, each no larger than an upload may be; the others are listed in `attachments_skipped`). A mapping
(`input_mapping`, templates over `body`, as for webhooks) picks what fills each input field.

What is never run: an automatic message (`Auto-Submitted` other than `no`, `Precedence: bulk/junk/list/auto_reply`, a
mailing list's or newsletter's `List-Id`, `List-Post` or `List-Unsubscribe`, auto-reply markers, bounces and delivery
reports), so a workflow that answers mail never answers a robot (and two robots never answer each other for ever);
mail from senders outside `senders`, when it is set (a filter, not a proof: a From line can be forged); and an e-mail
seen before (its Message-ID, else its bytes' hash, remembered for 30 days in the events' dedup table, so a second
replica or a service's retry does not run it twice).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import hashlib
import imaplib
import json
import re
import socket
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser, HeaderParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, ClassVar, Protocol

import structlog
from sqlalchemy import select, update

from agentcanvas import observability
from agentcanvas.adapters.langchain.actions import ActionError, Connection
from agentcanvas.db.models import Connection as ConnectionRow
from agentcanvas.db.models import Project, Trigger, WorkflowRow
from agentcanvas.errors import Conflict, DomainError, InvalidInput, Unavailable
from agentcanvas.expr import ExpressionError
from agentcanvas.security.kms import Keyring
from agentcanvas.services import files as files_
from agentcanvas.services import skipped_mail
from agentcanvas.services.approvers import STARTED_BY, member_with
from agentcanvas.services.run_hold import RunsHeld
from agentcanvas.services.webhook_auth import Delivery, decoded

log = structlog.get_logger()

MAX_TEXT = 100_000  # characters of a message's text kept
MAX_LINK = 500  # characters of a link's address
MAX_SUBJECT = 1000
MAX_ADDRESSES = 50  # of each kind (to, cc, reply-to)
MAX_ATTACHMENTS = 10
MAX_HTML = 2 * 1024 * 1024  # the most HTML turned into text
DEDUP_WINDOW_S = 30 * 86400  # how long an e-mail's Message-ID is remembered
IMAP_TIMEOUT_S = 30.0
PUSH_SOURCES = {"mailgun": ("preset", "mailgun"), "postmark": ("preset", "postmark"), "sendgrid": ("token", None)}
SOURCE_LABELS = {
    "imap": "a mailbox (IMAP)",
    "mailgun": "a Mailgun route",
    "sendgrid": "SendGrid Inbound Parse",
    "postmark": "Postmark inbound",
}


class MailError(Exception):
    """A mailbox could not be read (said plainly: it becomes the trigger's last error)."""


# ------------------------------------------------------------------------------------------- the mail ----
@dataclass
class Attachment:
    name: str
    content_type: str  # what the sender says it is (files.sniff decides)
    data: bytes


@dataclass
class Mail:
    """An e-mail as every source hands it on."""

    sender: str = ""
    sender_name: str = ""
    to: list[str] = field(default_factory=list)
    cc: list[str] = field(default_factory=list)
    reply_to: list[str] = field(default_factory=list)
    subject: str = ""
    text: str = ""  # the new part (a reply's quoted text cut off)
    full_text: str = ""
    message_id: str = ""
    in_reply_to: str = ""
    date: str = ""
    attachments: list[Attachment] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # attachments left out, and why
    automatic: str | None = None  # why it is an automatic message (an auto-reply, a bounce), if it is one
    raw_hash: str = ""

    @property
    def dedup_key(self) -> str:
        return ("mid:" + self.message_id.strip()[:300]) if self.message_id.strip() else ("sha256:" + self.raw_hash)

    def fields(self) -> dict[str, Any]:
        """The input fields an e-mail gives, without its attachments."""
        return {
            "from": self.sender, "from_name": self.sender_name, "to": self.to, "cc": self.cc,
            "reply_to": self.reply_to, "subject": self.subject, "text": self.text, "full_text": self.full_text,
            "message_id": self.message_id, "in_reply_to": self.in_reply_to, "date": self.date,
        }  # fmt: skip

    def described(self) -> dict[str, Any]:
        """The e-mail as a sample shows it: its fields, and its attachments' names, types and sizes."""
        return {
            **self.fields(),
            "attachments": [
                {"name": a.name, "media_type": a.content_type, "size": len(a.data)} for a in self.attachments
            ],
            "attachments_skipped": self.skipped,
        }


# the input fields an e-mail fills, with what they hold in plain words (the trigger's field pickers)
FIELDS: dict[str, str] = {
    "from": "Sender's address",
    "from_name": "Sender's name",
    "subject": "Subject",
    "text": "Message (without quoted replies)",
    "full_text": "Whole message text",
    "to": "To addresses",
    "cc": "Cc addresses",
    "reply_to": "Reply-to addresses",
    "message_id": "Message id (to reply in the same thread)",
    "in_reply_to": "Message it replies to",
    "date": "Date sent",
    "attachments": "Attachments (files)",
}


class _Text(HTMLParser):
    """HTML to plain text: blocks on lines of their own, list items marked, a table row's cells apart, a link's
    address after its words (as text: nothing opens it), scripts and styles left out."""

    CELL: ClassVar = "\x1f"  # between two cells, until `html_to_text` writes it

    BLOCK: ClassVar = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "hr"}
    SKIP: ClassVar = {"script", "style", "head", "title", "noscript", "template"}
    IN_HEAD: ClassVar = SKIP | {"meta", "link", "base"}  # anything else starts the body: </head> is optional

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skipping = 0
        self.in_head = False
        self.link: tuple[str, int] | None = None  # the open link's address, and where its words start in `out`

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if self.in_head and tag not in self.IN_HEAD:
            self.in_head, self.skipping = False, 0
        if tag == "head":
            self.in_head = True
        elif tag in self.SKIP:
            self.skipping += 1
        elif tag == "a":
            self._end_link()
            if shown := _shown_link(dict(attrs).get("href")):
                self.link = (shown, len(self.out))
        elif tag in ("td", "th"):
            self.out.append(self.CELL)
        elif tag in self.BLOCK:
            self.out.append("\n")
            if tag == "li":
                self.out.append("- ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head, self.skipping = False, 0
        elif tag in self.SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag == "a":
            self._end_link()
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipping and not self.in_head:
            self.out.append(data.replace(self.CELL, " "))

    def _end_link(self) -> None:
        if self.link is None:
            return
        (address, start), self.link = self.link, None
        words = "".join("".join(self.out[start:]).split())
        if (
            words
            and address not in words
            and words.rstrip("/") not in (address, address.partition("://")[2].rstrip("/"))
        ):
            self.out.append(f" ({address})")


def _shown_link(href: str | None) -> str | None:
    """A link's address as a mail's text shows it: a web address, or a mailto link's e-mail address."""
    href = "".join(c for c in (href or "") if c.isprintable() and not c.isspace())[:MAX_LINK]
    if href[:7].lower() == "mailto:":
        return href[7:].partition("?")[0] or None
    return href if href[:8].lower().startswith(("http://", "https://")) else None


def html_to_text(html: str) -> str:
    parser = _Text()
    try:
        parser.feed(html[:MAX_HTML])
        parser.close()
    except Exception:  # noqa: BLE001 - a broken page still gives what was read
        pass
    parser._end_link()
    lines = [" ".join(_row(line).split()) for line in "".join(parser.out).splitlines()]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _row(line: str) -> str:
    cells = [c.strip() for c in line.split(_Text.CELL)]
    return " | ".join(cells).strip(" |") if len(cells) > 1 else line


# where the quoted part of a reply starts: "On … wrote:" (and its translations), Outlook's separators and header
# blocks; a line of its own, or wrapped over two
_REPLY_HEADER = [
    re.compile(r"^\s*On\b.{0,300}\bwrote:\s*$", re.I),
    re.compile(r"^\s*Am\b.{0,300}\bschrieb\b.{0,300}:\s*$", re.I),
    re.compile(r"^\s*Le\b.{0,300}\ba écrit\s*:\s*$", re.I),
    re.compile(r"^\s*El\b.{0,300}\bescribió\s*:\s*$", re.I),
    re.compile(r"^\s*Op\b.{0,300}\bschreef\b.{0,300}:\s*$", re.I),
    re.compile(r"^\s*-{2,}\s*(Original Message|Ursprüngliche Nachricht|Message d'origine)\s*-{2,}\s*$", re.I),
    re.compile(r"^\s*_{20,}\s*$"),
]
_OUTLOOK_FROM = re.compile(r"^\s*\**(From|Von|De|Van|Da)\**\s*:\s*\S", re.I)
_OUTLOOK_NEXT = re.compile(r"^\s*\**(Sent|Date|Gesendet|Datum|Envoyé|Enviado|Verzonden|To|An|À)\**\s*:", re.I)


# a forwarded message: the marker mail programs write above it, or (Outlook writes none) how the subject starts
_FORWARDED = re.compile(
    r"^\s*(-{2,}\s*(Forwarded message|Weitergeleitete Nachricht|Message transféré|Mensaje reenviado|"
    r"Doorgestuurd bericht|Messaggio inoltrato)\s*-{2,}|Begin forwarded message:|Anfang der weitergeleiteten "
    r"(Nachricht|E-Mail):|Début du message (transféré|réexpédié)\s*:|Inicio del mensaje reenviado:|"
    r"Begin doorgestuurd bericht:|Inizio messaggio inoltrato:)\s*$",
    re.I,
)
_FORWARD_SUBJECT = re.compile(r"^\s*(Fwd?|WG|TR|RV|ENC|Doorst)\s*:", re.I)


def _quote_starts(text: str, subject: str) -> int | None:
    """The line the quoted part of a reply starts at (past the last one: nothing is quoted); None for a forwarded
    message: who forwards an e-mail sends what is in it."""
    if _FORWARD_SUBJECT.match(subject):
        return None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if _FORWARDED.match(line):
            return None
        joined = line + " " + (lines[i + 1] if i + 1 < len(lines) else "")
        if any(p.match(line) or p.match(joined) for p in _REPLY_HEADER):
            return i
        if _OUTLOOK_FROM.match(line) and any(_OUTLOOK_NEXT.match(n) for n in lines[i + 1 : i + 4]):
            return i
    return len(lines)


def strip_quoted(text: str, subject: str = "") -> str:
    """The new part of a reply: up to where the quoted message starts (a reply header, an Outlook header block, or
    the `>` lines that end it). The whole text of a forwarded message, and when nothing is left (an answer written
    between quoted lines)."""
    cut = _quote_starts(text, subject)
    if cut is None:
        return text.strip()
    kept = text.splitlines()[:cut]
    while kept and (not kept[-1].strip() or kept[-1].lstrip().startswith(">")):
        kept.pop()
    out = "\n".join(kept).strip()
    return out or text.strip()


Header = Callable[[str], str]


def automatic(header: Header, sender: str, content_type: str = "") -> str | None:
    """Why an e-mail is an automatic one (RFC 3834's Auto-Submitted, bulk precedence, a mailing list's or a
    newsletter's own headers, auto-reply markers, a bounce or a delivery report), or None for one a person sent."""
    auto = header("auto-submitted").strip().lower()
    if auto and auto != "no":
        return f"it is an automatic message (Auto-Submitted: {auto[:40]})"
    precedence = header("precedence").strip().lower()
    if precedence in ("bulk", "junk", "list", "auto_reply"):
        return f"it is an automatic message (Precedence: {precedence})"
    if header("list-id") or header("list-unsubscribe") or header("list-post"):  # RFC 2919, RFC 2369
        return "it is from a mailing list or a newsletter"
    if header("x-autoreply") or header("x-autorespond") or header("x-auto-reply"):
        return "it is an automatic reply"
    local = sender.lower().partition("@")[0]
    if local in ("mailer-daemon", "postmaster") or header("return-path").strip() == "<>":
        return "it is a bounce (a message about mail that could not be delivered)"
    if content_type.lower().startswith("multipart/report"):
        return "it is a delivery report"
    return None


def _addresses(*values: str) -> list[tuple[str, str]]:
    try:
        found = getaddresses([v for v in values if v])
    except Exception:  # noqa: BLE001 - a header no parser reads gives no address
        return []
    return [(n.strip()[:200], a.strip()[:320]) for n, a in found if a and "@" in a][:MAX_ADDRESSES]


def _one_line(value: str, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def build(
    header: Header,
    *,
    text: str = "",
    html: str = "",
    stripped: str | None = None,
    attachments: list[Attachment] | None = None,
    skipped: list[str] | None = None,
    raw_hash: str,
    content_type: str = "",
    sender: str | None = None,
) -> Mail:
    """A `Mail` from what a source read: its headers (`header(name)` gives "" for one it lacks), its plain text or
    HTML, and its attachments (kept to `MAX_ATTACHMENTS`)."""
    first = _addresses(sender or header("from"))
    name, address = first[0] if first else ("", "")
    full = (text or html_to_text(html)).replace("\r\n", "\n").strip()[:MAX_TEXT]
    subject = _one_line(header("subject"), MAX_SUBJECT)
    # the mail service's own cut, but never of a forwarded message
    cut = stripped.strip() if stripped and _quote_starts(full, subject) is not None else ""
    new = (cut or strip_quoted(full, subject))[:MAX_TEXT]
    mail = Mail(
        sender=address, sender_name=name,
        to=[a for _, a in _addresses(header("to"))], cc=[a for _, a in _addresses(header("cc"))],
        reply_to=[a for _, a in _addresses(header("reply-to"))],
        subject=subject, text=new, full_text=full,
        message_id=_one_line(header("message-id"), 300), in_reply_to=_one_line(header("in-reply-to"), 300),
        date=_date(header("date")), raw_hash=raw_hash, skipped=list(skipped or []),
    )  # fmt: skip
    for a in attachments or []:
        if len(mail.attachments) >= MAX_ATTACHMENTS:
            mail.skipped.append(f"{a.name}: more than {MAX_ATTACHMENTS} attachments")
            continue
        mail.attachments.append(a)
    mail.automatic = automatic(header, address, content_type)
    return mail


def _date(value: str) -> str:
    if not value.strip():
        return ""
    try:
        return parsedate_to_datetime(value).isoformat()
    except (TypeError, ValueError, IndexError):
        return _one_line(value, 100)


def _getter(pairs: list[tuple[str, str]]) -> Header:
    seen: dict[str, str] = {}
    for k, v in pairs:
        seen.setdefault(str(k).lower(), str(v))
    return lambda name: seen.get(name.lower(), "")


def parse_mime(raw: bytes) -> Mail:
    """An e-mail as it was sent (RFC 5322 bytes: IMAP's BODY[], SendGrid's raw mode, Mailgun's body-mime)."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    assert isinstance(msg, EmailMessage)

    def header(name: str) -> str:
        try:
            value = msg.get(name)
            return "" if value is None else str(value)
        except Exception:  # noqa: BLE001 - a header the parser cannot read is left out
            return ""

    text = html = ""
    for kind in ("plain", "html"):
        try:
            part = msg.get_body(preferencelist=(kind,))
        except Exception:  # noqa: BLE001
            part = None
        if part is not None and not part.is_attachment():
            content = _content(part)
            if kind == "plain":
                text = content
            else:
                html = content
    attachments, skipped = [], []
    try:
        parts = list(msg.iter_attachments()) if msg.is_multipart() else []
    except Exception:  # noqa: BLE001
        parts = []
    for part in parts:
        name = files_.safe_name(part.get_filename() or "attachment")
        data = part.get_payload(decode=True)
        if not isinstance(data, bytes) or not data:
            skipped.append(f"{name}: not a file (an attached message, or empty)")
            continue
        attachments.append(Attachment(name, part.get_content_type(), data))
    return build(
        header, text=text, html="" if text else html, attachments=attachments, skipped=skipped,
        raw_hash=hashlib.sha256(raw).hexdigest(), content_type=msg.get_content_type(),
    )  # fmt: skip


def _content(part: Any) -> str:
    try:
        content = part.get_content()
        return content if isinstance(content, str) else ""
    except Exception:  # noqa: BLE001 - an unknown charset: read as UTF-8, replacing what is not
        data = part.get_payload(decode=True)
        return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else ""


def _mailbox(given: dict[str, Any]) -> str:
    """`"Name" <address>` of a name and address given apart, the name quoted: one with a `"` or a `<` in it must not
    read as another address."""
    name = str(given.get("Name") or "").replace("\\", "\\\\").replace('"', '\\"')
    return f'"{name}" <{given.get("Email") or ""}>'


def from_postmark(body: Any, raw: bytes) -> Mail:
    """Postmark's inbound webhook: JSON with the message's parts (Postmark has already cut the quoted reply)."""
    if not isinstance(body, dict):
        raise InvalidInput("Postmark sends a JSON object")
    pairs = [(h.get("Name", ""), h.get("Value", "")) for h in body.get("Headers") or [] if isinstance(h, dict)]
    given = body.get("FromFull")
    full: dict[str, Any] = given if isinstance(given, dict) else {}

    def joined(key: str, plain: str) -> str:
        found = body.get(key)
        if isinstance(found, list):
            return ", ".join(_mailbox(x) for x in found if isinstance(x, dict))
        return str(body.get(plain) or "")

    known = {
        "from": _mailbox(full) if full.get("Email") else str(body.get("From") or ""),
        "to": joined("ToFull", "To"), "cc": joined("CcFull", "Cc"), "reply-to": str(body.get("ReplyTo") or ""),
        "subject": str(body.get("Subject") or ""), "date": str(body.get("Date") or ""),
    }  # fmt: skip
    header = _getter([*known.items(), *pairs])
    attachments, skipped = [], []
    for a in body.get("Attachments") or []:
        if not isinstance(a, dict):
            continue
        name = files_.safe_name(str(a.get("Name") or "attachment"))
        try:
            data = base64.b64decode(str(a.get("Content") or ""), validate=True)
        except (binascii.Error, ValueError):
            skipped.append(f"{name}: could not be read")
            continue
        attachments.append(Attachment(name, str(a.get("ContentType") or ""), data))
    return build(
        header, text=str(body.get("TextBody") or ""), html=str(body.get("HtmlBody") or ""),
        stripped=str(body.get("StrippedTextReply") or "") or None, attachments=attachments, skipped=skipped,
        raw_hash=hashlib.sha256(raw).hexdigest(),
    )  # fmt: skip


def _form_files(d: Delivery) -> list[Attachment]:
    return [Attachment(files_.safe_name(f.filename or f.field), f.content_type, f.data) for f in d.files() if f.data]


def from_mailgun(d: Delivery) -> Mail:
    """A Mailgun route's post (forward()): the message's parts as form fields, its headers as a JSON list, and
    attachments as files. A route to a URL ending in `mime` posts the whole message (`body-mime`) instead."""
    form = dict(d.form())
    if form.get("body-mime"):
        return parse_mime(d.raw("body-mime") or form["body-mime"].encode())  # its bytes: a part names its own set
    try:
        listed = json.loads(form.get("message-headers") or "[]")
    except ValueError:
        listed = []
    pairs = [(str(p[0]), str(p[1])) for p in listed if isinstance(p, list) and len(p) == 2]
    known = [(k, form[k]) for k in ("From", "To", "Cc", "Subject", "Date", "Message-Id", "In-Reply-To", "Reply-To")
             if form.get(k)]  # fmt: skip
    header = _getter([*known, *pairs, ("from", form.get("from", "")), ("subject", form.get("subject", ""))])
    return build(
        header, text=form.get("body-plain", ""), html=form.get("body-html", ""),
        stripped=form.get("stripped-text") or None, attachments=_form_files(d),
        raw_hash=hashlib.sha256(d.body).hexdigest(), sender=header("from") or form.get("sender", ""),
    )  # fmt: skip


def _object(text: str | None) -> dict[str, Any]:
    """A form field that holds a JSON object ({} when it does not)."""
    try:
        found = json.loads(text or "{}")
    except (ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def from_sendgrid(d: Delivery) -> Mail:
    """SendGrid Inbound Parse: the whole message (`email`, with "POST the raw, full MIME message") or its parts, the
    headers as one block of text, and attachments as files. Each part comes in the character set the sender wrote it
    in, which only the `charsets` field names."""
    form = dict(d.form())
    if form.get("email"):
        return parse_mime(d.raw("email") or form["email"].encode())
    for name, charset in _object(form.get("charsets")).items():
        if name in form and isinstance(charset, str) and (data := d.raw(name)) is not None:
            form[name] = decoded(data, charset)
    parsed = HeaderParser(policy=policy.compat32).parsestr(form.get("headers") or "")
    pairs = [(k, str(v)) for k, v in parsed.items()]
    known = [(k, form[k]) for k in ("from", "to", "cc", "subject") if form.get(k)]
    header = _getter([*known, *pairs])
    info = _object(form.get("attachment-info"))
    attachments = []
    for f in d.files():
        found = info.get(f.field)
        meta: dict[str, Any] = found if isinstance(found, dict) else {}
        name = files_.safe_name(str(meta.get("filename") or f.filename or f.field))
        attachments.append(Attachment(name, str(meta.get("type") or f.content_type), f.data))
    return build(
        header, text=form.get("text", ""), html=form.get("html", ""), attachments=attachments,
        raw_hash=hashlib.sha256(d.body).hexdigest(),
    )  # fmt: skip


def from_delivery(source: str, d: Delivery, body: Any) -> Mail:
    """The e-mail a mail service's inbound webhook posted."""
    if source == "postmark":
        return from_postmark(body, d.body)
    if source == "mailgun":
        return from_mailgun(d)
    if source == "sendgrid":
        return from_sendgrid(d)
    raise InvalidInput(f"'{source}' does not post e-mail")


def sender_allowed(sender: str, allowed: list[str] | None) -> bool:
    """Whether `sender` is one of `allowed` (addresses, or domains as `example.com` or `@example.com`, which take
    their subdomains); anyone when the list is empty."""
    if not allowed:
        return True
    sender = sender.strip().lower()
    domain = sender.rpartition("@")[2]
    for entry in allowed:
        e = entry.strip().lower()
        if "@" in e and not e.startswith("@"):
            if sender == e:
                return True
            continue
        e = e.lstrip("@")
        if e and (domain == e or domain.endswith("." + e)):
            return True
    return False


# ---------------------------------------------------------------------------------------- to a run ----
def wants_files(trig_config: dict[str, Any], channels: list[str]) -> bool:
    """Whether the run reads the attachments (a mapping names them, or, without one, the workflow has an
    `attachments` field): only then are they stored as the project's files."""
    mapping = trig_config.get("input_mapping")
    if mapping is None:
        return "attachments" in channels
    return any("attachments" in str(t) for t in mapping.values())


def input_body(mail: Mail, *, store_files: bool, max_bytes: int) -> dict[str, Any]:
    """What the mapping reads (`body`): the e-mail's fields, and its attachments as file references whose bytes the
    run stores (only kinds the project keeps, each at most `max_bytes`; the others are listed as skipped)."""
    body = mail.fields()
    skipped = list(mail.skipped)
    refs: list[dict[str, Any]] = []
    for a in mail.attachments:
        if not store_files:
            refs.append({"name": a.name, "media_type": a.content_type, "size": len(a.data)})
            continue
        if len(a.data) > max_bytes:
            skipped.append(f"{a.name}: larger than {max_bytes / (1024 * 1024):.3g} MB")
            continue
        try:
            files_.sniff(a.name, a.data)
        except InvalidInput:
            skipped.append(f"{a.name}: not a kind of file runs take ({files_.KINDS})")
            continue
        refs.append({"kind": "file", "name": a.name, "data": base64.b64encode(a.data).decode()})
    body["attachments"] = refs
    body["attachments_skipped"] = skipped
    return body


@dataclass
class Outcome:
    run_id: str | None = None
    thread_id: str | None = None
    sample: bool = False
    duplicate: bool = False
    skipped: str | None = None
    why: str = ""  # which kind of skip (services/skipped_mail.py)

    def answer(self) -> dict[str, Any]:
        out: dict[str, Any] = {"run_id": self.run_id, "thread_id": self.thread_id}
        if self.sample:
            out["sample"] = True
        if self.duplicate:
            out["duplicate"] = True
        if self.skipped:
            out["skipped"] = self.skipped
        return out


async def handle(svc: Any, runner: Any, db: Any, trig: Trigger, mail: Mail, now: datetime, max_bytes: int) -> Outcome:
    """What an e-mail asks for (`_handle`); one that is not run is remembered, so its trigger shows it and why."""
    try:
        out = await _handle(svc, runner, db, trig, mail, now, max_bytes)
    except DomainError as exc:
        if not isinstance(exc, Unavailable):  # a passing failure is tried again
            await skipped_mail.note(svc, trig, mail, skipped_mail.REFUSED, str(exc) or type(exc).__name__, now)
        raise
    if out.skipped:
        await skipped_mail.note(svc, trig, mail, out.why, out.skipped.removeprefix("not run: "), now)
    return out


async def _handle(svc: Any, runner: Any, db: Any, trig: Trigger, mail: Mail, now: datetime, max_bytes: int) -> Outcome:
    """Start the run an e-mail asks for (or keep it as the listened-for sample, or skip it: an automatic message, a
    sender not allowed, one seen before). `svc`: a `TriggerService`. Raises what the run's start raised (the claim
    on the e-mail is given back first, so it is tried again)."""
    from agentcanvas.services.triggers import map_input, mark_skipped, note_skipped, sample_of, skipped

    if trig.listen_until and _aware(trig.listen_until) > now:
        sample = sample_of(mail.described(), b"", "message/rfc822", {}, now)
        if await svc.keep_sample(trig, sample, now):
            return Outcome(sample=True)
    if mail.automatic and trig.config.get("skip_automatic", True):
        log.info("mail.automatic", trigger=trig.id, why=mail.automatic)
        return Outcome(skipped=f"not run: {mail.automatic}", why=skipped_mail.AUTOMATIC)
    if not sender_allowed(mail.sender, trig.config.get("senders")):
        log.info("mail.sender_refused", trigger=trig.id)
        return Outcome(skipped="not run: the sender is not one this trigger takes mail from", why=skipped_mail.SENDER)
    wf, kw = await svc.target(trig)
    channels = [c.name for c in wf.state.channels]
    body = input_body(mail, store_files=wants_files(trig.config, channels), max_bytes=max_bytes)
    try:
        payload = map_input(trig.config.get("input_mapping"), body, keep_types=True)
    except (ValueError, ExpressionError) as exc:
        raise InvalidInput(f"cannot map the e-mail to the workflow input: {exc}") from None
    try:
        claim = await svc.claim_delivery(trig, mail.dedup_key, DEDUP_WINDOW_S)
    except Conflict:
        return Outcome(duplicate=True)
    try:
        # who wrote it, for steps they may not decide themselves; the address is only the sender's word
        member = await member_with(svc.s, mail.sender)
        labels = {STARTED_BY: member} if member else None
        h = await runner.start(wf, input=payload, origin="trigger", trigger_id=trig.id, labels=labels, **kw)
    except RunsHeld as exc:  # an admin holds new runs: this e-mail is skipped, as a schedule's minute is (SEC-10)
        await svc.release_delivery(claim)
        await mark_skipped(db, trig.id, skipped(exc))
        await note_skipped(db, trig, {"message_id": mail.message_id})
        return Outcome(skipped=exc.detail, why=skipped_mail.HELD)
    except BaseException:
        await svc.release_delivery(claim)
        raise
    return Outcome(run_id=h.run_id, thread_id=h.thread_id)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


# -------------------------------------------------------------------------------------- mailboxes ----
@dataclass
class Fetched:
    """A message a mailbox gave: its bytes (None: larger than may be read, `size` says how large), and the mailbox
    state to keep once it is handled."""

    raw: bytes | None
    state: dict[str, Any]
    size: int = 0


class MailSource(Protocol):
    """A way to read a mailbox (IMAP here; Gmail or Microsoft Graph from COMP connectors). `fetch` returns the
    messages that arrived since `state` (oldest first, at most `limit`) and the state to keep when there were none;
    the first call (an empty state) starts from now. Raises `MailError`."""

    label: str
    connection_kinds: tuple[str, ...]

    async def fetch(
        self, conn: Connection, config: dict[str, Any], state: dict[str, Any], *, limit: int, max_bytes: int,
        public_only: bool,
    ) -> tuple[list[Fetched], dict[str, Any]]: ...  # fmt: skip


SOURCES: dict[str, MailSource] = {}


def register_source(name: str, source: MailSource, *, replace: bool = False) -> MailSource:
    """Make a way to read a mailbox available to e-mail triggers (`EmailConfig.source`)."""
    if name in SOURCES and not replace:
        raise ValueError(f"a mail source '{name}' is already registered")
    if name in PUSH_SOURCES:
        raise ValueError(f"'{name}' is a mail service that posts e-mail, not a mailbox")
    SOURCES[name] = source
    return source


class _PinnedIMAP4(imaplib.IMAP4):
    """IMAP to an address checked beforehand (no second DNS answer can move it)."""

    def __init__(self, name: str, address: str, port: int, timeout: float) -> None:
        self._address = address
        super().__init__(name, port, timeout=timeout)

    def _create_socket(self, timeout: float | None = None) -> socket.socket:
        return socket.create_connection((self._address, self.port), timeout)


class _PinnedIMAP4SSL(imaplib.IMAP4_SSL):
    def __init__(self, name: str, address: str, port: int, timeout: float, context: ssl.SSLContext) -> None:
        self._address = address
        super().__init__(name, port, ssl_context=context, timeout=timeout)

    def _create_socket(self, timeout: float | None = None) -> socket.socket:
        sock = socket.create_connection((self._address, self.port), timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


def imap_connect(name: str, address: str, port: int, security: str, timeout: float) -> imaplib.IMAP4:
    """An IMAP session with `name`'s server at `address`, encrypted (tests replace this)."""
    context = ssl.create_default_context()
    if security == "tls":
        return _PinnedIMAP4SSL(name, address, port, timeout, context)
    session = _PinnedIMAP4(name, address, port, timeout)
    session.starttls(ssl_context=context)
    return session


def utf7(name: str) -> str:
    """A folder's name as IMAP writes it (RFC 3501's modified UTF-7): `Aufträge` is `Auftr&AOQ-ge`."""
    out, other = [], ""

    def flush() -> None:
        nonlocal other
        if other:
            coded = base64.b64encode(other.encode("utf-16-be", "surrogatepass")).decode().rstrip("=")
            out.append(f"&{coded.replace('/', ',')}-")
            other = ""

    for c in name:
        if " " <= c <= "~":
            flush()
            out.append("&-" if c == "&" else c)
        else:
            other += c
    flush()
    return "".join(out)


def _is_utf7(name: str) -> bool:
    """Whether a name is written IMAP's way already (copied from a mail server's own list)."""

    def read(m: re.Match[str]) -> str:
        coded = m[1].replace(",", "/")
        return base64.b64decode(coded + "=" * (-len(coded) % 4)).decode("utf-16-be") if coded else "&"

    try:
        return utf7(re.sub(r"&([^-]*)-", read, name)) == name
    except ValueError:  # not base64, not UTF-16
        return False


def _quoted(folder: str) -> str:
    folder = folder if _is_utf7(folder) else utf7(folder)
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _login(session: imaplib.IMAP4, conn: Connection) -> None:
    user, password = str(conn.config.get("username") or ""), str(conn.secret.get("password") or "")
    if user.isascii() and password.isascii():
        session.login(user, password)
    else:  # LOGIN takes ASCII only
        session.authenticate("PLAIN", lambda _: f"\0{user}\0{password}".encode())


_STATUS = re.compile(rb"(UIDNEXT|UIDVALIDITY)\s+(\d+)", re.I)


def _status(session: imaplib.IMAP4, folder: str) -> tuple[int, int]:
    typ, data = session.status(_quoted(folder), "(UIDNEXT UIDVALIDITY)")
    if typ != "OK":
        raise MailError(f"the folder '{folder}' cannot be read: {_said(data)}")
    found = {k.upper(): int(v) for k, v in _STATUS.findall(b" ".join(d for d in data if isinstance(d, bytes)))}
    if b"UIDNEXT" not in found or b"UIDVALIDITY" not in found:
        raise MailError(f"the mail server did not say what is in '{folder}'")
    return found[b"UIDNEXT"], found[b"UIDVALIDITY"]


def _said(data: Any) -> str:
    if isinstance(data, list) and data and isinstance(data[0], bytes):
        return data[0].decode(errors="replace")[:200]
    return str(data)[:200]


class ImapSource:
    label = "IMAP"
    connection_kinds: tuple[str, ...] = ("imap",)

    async def fetch(
        self, conn: Connection, config: dict[str, Any], state: dict[str, Any], *, limit: int, max_bytes: int,
        public_only: bool,
    ) -> tuple[list[Fetched], dict[str, Any]]:  # fmt: skip
        host, port, security = _server(conn)
        address = await _address(host, port, public_only)
        folder = str(config.get("folder") or "INBOX")

        def read() -> tuple[list[Fetched], dict[str, Any]]:
            try:
                session = imap_connect(host, address, port, security, IMAP_TIMEOUT_S)
            except (OSError, imaplib.IMAP4.error, ssl.SSLError) as exc:
                raise MailError(f"could not reach the mail server: {type(exc).__name__}: {str(exc)[:200]}") from None
            try:
                _login(session, conn)
                uidnext, validity = _status(session, folder)
                last = state.get("last_uid") if state.get("uidvalidity") == validity else None
                if not isinstance(last, int):  # the first round, or the folder was made again: from now on
                    return [], {"uidvalidity": validity, "last_uid": uidnext - 1}
                if uidnext - 1 <= last:
                    return [], state
                typ, _ = session.select(_quoted(folder), readonly=True)
                if typ != "OK":
                    raise MailError(f"the folder '{folder}' cannot be opened")
                typ, data = session.uid("SEARCH", "UID", f"{last + 1}:*")
                if typ != "OK":
                    raise MailError(f"the mail server refused to list '{folder}': {_said(data)}")
                uids = sorted({int(u) for u in (data[0] or b"").split() if u.isdigit() and int(u) > last})[:limit]
                out = []
                for uid in uids:
                    size = _size(session, uid)
                    raw = None if size > max_bytes else _body(session, uid)
                    out.append(Fetched(raw, {"uidvalidity": validity, "last_uid": uid}, size))
                return out, ({"uidvalidity": validity, "last_uid": uids[-1]} if uids else state)
            except imaplib.IMAP4.error as exc:
                raise MailError(f"the mail server: {str(exc)[:200]}") from None
            except (OSError, ssl.SSLError) as exc:
                raise MailError(f"the mail server: {type(exc).__name__}: {str(exc)[:200]}") from None
            finally:
                with contextlib.suppress(Exception):
                    session.logout()

        return await asyncio.to_thread(read)


def _size(session: imaplib.IMAP4, uid: int) -> int:
    typ, data = session.uid("FETCH", str(uid), "(RFC822.SIZE)")
    m = re.search(rb"RFC822\.SIZE\s+(\d+)", b" ".join(d for d in data if isinstance(d, bytes))) if typ == "OK" else None
    return int(m.group(1)) if m else 0


def _body(session: imaplib.IMAP4, uid: int) -> bytes:
    typ, data = session.uid("FETCH", str(uid), "(BODY.PEEK[])")
    if typ != "OK":
        raise MailError(f"the mail server did not give message {uid}")
    for item in data:
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], bytes):
            return item[1]
    raise MailError(f"the mail server did not give message {uid}")


def _server(conn: Connection) -> tuple[str, int, str]:
    host = str(conn.config.get("host") or "")
    if not host:
        raise MailError("the mailbox connection has no server")
    security = str(conn.config.get("security") or "tls")
    return host, int(conn.config.get("port") or (993 if security == "tls" else 143)), security


async def _address(host: str, port: int, public_only: bool) -> str:
    from agentcanvas.adapters.langchain.actions import smtp_address

    try:
        return await smtp_address(host, port, trusted=False, public_only=public_only)
    except ActionError as exc:
        raise MailError(str(exc)) from None


async def test_imap(conn: Connection, *, public_only: bool) -> None:
    """Sign in and open the inbox, reading nothing (a connection's Test button). Raises `ActionError`."""
    try:
        host, port, security = _server(conn)
        address = await _address(host, port, public_only)
    except MailError as exc:
        raise ActionError(str(exc)) from None

    def check() -> None:
        try:
            session = imap_connect(host, address, port, security, IMAP_TIMEOUT_S)
        except (OSError, imaplib.IMAP4.error, ssl.SSLError) as exc:
            raise ActionError(f"{type(exc).__name__}: {str(exc)[:200]}") from None
        try:
            _login(session, conn)
            _status(session, "INBOX")
        except (imaplib.IMAP4.error, OSError, ssl.SSLError, MailError) as exc:
            raise ActionError(f"the mail server: {str(exc)[:200]}") from None
        finally:
            with contextlib.suppress(Exception):
                session.logout()

    await asyncio.to_thread(check)


register_source("imap", ImapSource())


# ----------------------------------------------------------------------------------------- the poller ----
POLL_CONCURRENCY = 4  # mailboxes read at once per replica
MINUTE = "%Y-%m-%dT%H:%M"


class MailPoller:
    """Reads each enabled mailbox trigger's new mail about every `interval_s` (see the module's docstring)."""

    def __init__(self, db: Any, runner: Any, keyring: Keyring, settings: Any, interval_s: float = 60.0):
        self.db, self.runner, self.keyring, self.settings = db, runner, keyring, settings
        self.interval_s = max(60.0, float(interval_s))  # rounds are claimed by the minute
        self._task: asyncio.Task | None = None

    @property
    def limit(self) -> int:
        return int(getattr(self.settings, "mail_per_poll", 20))

    @property
    def max_bytes(self) -> int:
        return int(float(getattr(self.settings, "mail_max_mb", 10)) * 1024 * 1024)

    @property
    def max_file_bytes(self) -> int:
        return int(float(getattr(self.settings, "max_upload_mb", 10)) * 1024 * 1024)

    def start(self) -> None:
        observability.job_started("mail")
        self._task = asyncio.create_task(self._loop(), name="mail-poller")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("mail"):
                    await self.tick(datetime.now(UTC))
            except Exception:
                log.exception("mail.tick_failed")
            await asyncio.sleep(min(15.0, self.interval_s / 4))

    def slot(self, now: datetime) -> str:
        """The round `now` falls in: the minute it starts, as a trigger's `last_fired` keeps it."""
        start = int(now.timestamp() // self.interval_s * self.interval_s)
        return datetime.fromtimestamp(start, UTC).strftime(MINUTE)

    async def tick(self, now: datetime) -> list[str]:
        """Read every enabled mailbox trigger whose round is due (one replica each); returns the runs started."""
        async with self.db.sessionmaker() as s:
            rows = (await s.scalars(select(Trigger).where(Trigger.kind == "email", Trigger.enabled))).all()
        due = [t for t in rows if (t.config or {}).get("source") in SOURCES]
        gate = asyncio.Semaphore(POLL_CONCURRENCY)
        slot = self.slot(now)
        done = await asyncio.gather(*(self._poll(t, slot, now, gate) for t in due), return_exceptions=True)
        out: list[str] = []
        for trig, got in zip(due, done, strict=True):
            if isinstance(got, BaseException):
                log.warning("mail.poll_failed", trigger=trig.id, error=str(got) or type(got).__name__)
            else:
                out += got
        return out

    async def _poll(self, trig: Trigger, slot: str, now: datetime, gate: asyncio.Semaphore) -> list[str]:
        from agentcanvas.services.triggers import CronScheduler

        async with gate:
            async with self.db.sessionmaker() as s:
                if not await CronScheduler._claim(s, trig.id, slot):
                    return []  # another replica reads this mailbox this round
            state = dict(trig.config.get("mailbox") or {})
            try:
                conn = await self._connection(trig)
                source = SOURCES[str(trig.config["source"])]
                fetched, final = await source.fetch(
                    conn, trig.config, state, limit=self.limit, max_bytes=self.max_bytes,
                    public_only=self.settings.edition == "hosted",
                )  # fmt: skip
            except Exception as exc:
                if not isinstance(exc, MailError):  # nobody foresaw it: whoever made the trigger is told all the same
                    log.warning("mail.poll_failed", trigger=trig.id, exc_info=True)
                    exc = MailError(f"reading the mailbox failed: {type(exc).__name__}: {str(exc)[:300]}")
                await self._outcome(trig.id, {"last_error": str(exc)[:500], "failures": Trigger.failures + 1})
                return []
            started: list[str] = []
            keep = final
            notes: list[str] = []
            for i, msg in enumerate(fetched):
                if msg.raw is None:
                    notes.append(f"an e-mail of {msg.size / (1024 * 1024):.1f} MB was larger than may be read")
                    await self._too_large(trig, notes[-1], now)
                    continue
                try:
                    out = await self._one(trig, msg.raw, now)
                except Exception as exc:  # noqa: BLE001
                    if isinstance(exc, Unavailable) or not isinstance(exc, DomainError):
                        # a passing failure (a restart, the database): read from this e-mail again next round
                        keep = fetched[i - 1].state if i else state
                        log.warning("mail.start_deferred", trigger=trig.id, error=str(exc)[:200])
                        break
                    notes.append(str(exc)[:300] or type(exc).__name__)  # a refusal: this e-mail is done
                    await self._outcome(trig.id, {"last_error": notes[-1], "failures": Trigger.failures + 1})
                    continue
                if out.run_id:
                    started.append(out.run_id)
                    await self._outcome(trig.id, {"last_run_id": out.run_id, "last_error": None, "failures": 0})
                elif out.skipped:
                    notes.append(out.skipped)
            if keep != state:
                await self._keep_state(trig.id, keep)
            if notes and not started:
                await self._outcome(trig.id, {"last_error": notes[-1][:500]})
            if not fetched and trig.last_error and state:  # read again without trouble
                await self._outcome(trig.id, {"last_error": None, "failures": 0})
            return started

    async def _too_large(self, trig: Trigger, detail: str, now: datetime) -> None:
        from agentcanvas.services.triggers import TriggerService

        async with self.db.sessionmaker() as s:
            await skipped_mail.note(TriggerService(s, self.keyring), trig, None, skipped_mail.TOO_LARGE, detail, now)

    async def _one(self, trig: Trigger, raw: bytes, now: datetime) -> Outcome:
        from agentcanvas.services.triggers import TriggerService

        mail = parse_mime(raw)
        async with self.db.sessionmaker() as s:
            fresh = await s.get(Trigger, trig.id)  # listening, its mapping: as they are now
            if fresh is None or not fresh.enabled:
                return Outcome(skipped="the trigger was switched off")
            return await handle(TriggerService(s, self.keyring), self.runner, self.db, fresh, mail, now,
                                self.max_file_bytes)  # fmt: skip

    async def _connection(self, trig: Trigger) -> Connection:
        from agentcanvas.services import actions

        conn_id = trig.config.get("connection_id")
        async with self.db.sessionmaker() as s:
            found = (await s.execute(
                select(ConnectionRow, Project.org_id)
                .join(WorkflowRow, WorkflowRow.project_id == ConnectionRow.project_id)
                .join(Project, Project.id == ConnectionRow.project_id)
                .where(ConnectionRow.id == conn_id, WorkflowRow.id == trig.workflow_id)
            )).first()  # fmt: skip
            if found is None:
                raise MailError("the mailbox connection no longer exists: choose another one")
            row, org_id = found
            source = SOURCES[str(trig.config["source"])]
            if row.kind not in source.connection_kinds:
                raise MailError(f"the connection '{row.name}' is not a mailbox")
            secret = await actions.decrypt(s, self.keyring, org_id, row)
        return Connection(name=row.name, kind=row.kind, config=dict(row.config or {}), secret=secret, id=row.id)

    async def _keep_state(self, trigger_id: str, state: dict[str, Any]) -> None:
        try:
            async with self.db.sessionmaker() as s:
                row = await s.get(Trigger, trigger_id)
                if row is not None:
                    row.config = {**row.config, "mailbox": state}
                    await s.commit()
        except Exception:  # read again next round: the e-mails seen are remembered, so none runs twice
            log.warning("mail.state_not_saved", trigger=trigger_id, exc_info=True)

    async def _outcome(self, trigger_id: str, values: dict[str, Any]) -> None:
        try:
            async with self.db.sessionmaker() as s:
                await s.execute(update(Trigger).where(Trigger.id == trigger_id).values(**values))
                await s.commit()
        except Exception:
            log.warning("mail.outcome_not_saved", trigger=trigger_id, exc_info=True)
