"""Gmail: the MIME message `send_email`, `create_draft` and `reply` send (Gmail takes it base64url-encoded in `raw`;
a reply's addresses, subject and thread headers come from the e-mail it answers), a message's parts decoded into plain
fields for `read_email` and `read_thread`, and the mailbox history flattened into one item per new message for the
`new_email` trigger (the first poll reads the mailbox's profile, which says only where history stands now)."""

from __future__ import annotations

import base64
import hashlib
import html
import re
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import getaddresses
from typing import Any

from agentcanvas.errors import InvalidInput

BUILT = {"send_email", "create_draft", "reply"}  # the actions whose body this module builds (an export leaves them out)
SHAPED = {"read_email", "read_thread"}
MAX_TEXT = 100_000  # characters of a message's text given back; the rest is cut (an agent reads, it does not archive)
MAX_THREAD_TEXT = 20_000  # the same, for each message of a conversation
MAX_REFERENCES = 20  # Message-IDs a reply names: the first and the latest ones (RFC 5322 lets a long list be cut)
_ADDRESS = re.compile(r"^[^\s@<>,;:\"()\[\]\\]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9-]+)+$")

_MESSAGE_ID = re.compile(r"^<[^<>\s]{1,900}>$")


def _addresses(args: dict[str, Any], key: str) -> list[str]:
    value = args.get(key) or []
    if isinstance(value, str):
        value = [value]
    for a in value:
        if not isinstance(a, str) or not _ADDRESS.match(a):
            raise InvalidInput(f"send_email: {key}: {str(a)[:80]!r} is not one e-mail address")
    return list(value)


def _line(args: dict[str, Any], key: str) -> str:
    value = str(args.get(key) or "")
    if "\r" in value or "\n" in value:
        raise InvalidInput(f"send_email: {key} is one line")
    return value


def message(args: dict[str, Any]) -> bytes:
    """The MIME message for `send_email`, the same bytes for the same arguments (no Date or Message-ID: Gmail adds
    them), so a test can check it."""
    to, cc, bcc = _addresses(args, "to"), _addresses(args, "cc"), _addresses(args, "bcc")
    if not to:
        raise InvalidInput("send_email: to names at least one address")
    msg = EmailMessage(policy=SMTP)
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    if bcc:
        msg["Bcc"] = ", ".join(bcc)  # Gmail delivers to Bcc and takes the header out
    msg["Subject"] = _line(args, "subject")
    if reply_to := _line(args, "in_reply_to"):
        msg["In-Reply-To"] = reply_to
        msg["References"] = _line(args, "references") or reply_to
    text = str(args.get("text") or "")
    msg.set_content(text)
    if args.get("html"):
        msg.add_alternative(str(args["html"]), subtype="html")
        seed = hashlib.sha256((text + "\0" + str(args["html"])).encode()).hexdigest()[:32]
        msg.set_boundary(f"==ac_{seed}==")
    return msg.as_bytes()


def _headers(payload: Any) -> dict[str, str]:
    rows = payload.get("headers") if isinstance(payload, dict) else None
    return {str(h.get("name", "")).lower(): str(h.get("value") or "") for h in rows or [] if isinstance(h, dict)}


def reply_to(original: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    """`message`'s arguments for an answer to `original` (a message in `format=metadata`): to whoever sent it (or
    where they asked for answers; for one this mailbox sent itself, to those it went to), in its conversation."""
    headers = _headers(original.get("payload"))
    sent = "SENT" in (original.get("labelIds") or [])
    whom = headers.get("to") if sent else headers.get("reply-to") or headers.get("from")
    to = [a for _, a in getaddresses([whom or ""]) if _ADDRESS.match(a)]
    if not to:
        raise InvalidInput("reply: the e-mail names nobody to answer")
    subject = " ".join((headers.get("subject") or "").split())
    ids = [i for i in (headers.get("message-id") or "").split() if _MESSAGE_ID.match(i)][:1]
    before = [i for i in (headers.get("references") or "").split() if _MESSAGE_ID.match(i) and i not in ids]
    if len(before) >= MAX_REFERENCES:
        before = [before[0], *before[-(MAX_REFERENCES - 2) :]]
    return {
        "to": to, "subject": subject if subject.lower().startswith("re:") else f"Re: {subject}".strip(),
        "text": args.get("text"), "html": args.get("html"),
        **({"in_reply_to": ids[0], "references": " ".join([*before, *ids])} if ids else {}),
    }  # fmt: skip


def build_body(action: str, args: dict[str, Any], body: Any) -> Any:
    if action not in BUILT:
        return body
    out = dict(body or {})
    if action == "reply":
        original = out.pop("original", None)
        if not isinstance(original, dict):  # a preview: the e-mail answered is not read
            return {**out, "raw": "<the reply, once the e-mail it answers is read>"}
        args = reply_to(original, args)
        out["threadId"] = original.get("threadId")
    raw = base64.urlsafe_b64encode(message(args)).decode().rstrip("=")
    if action == "create_draft":
        return {"message": {**(out.get("message") or {}), "raw": raw}}
    return {**out, "raw": raw}


# --- answers ---------------------------------------------------------------------------------------------------------


def _decode(data: str | None) -> str:
    if not data:
        return ""
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")
    except (ValueError, TypeError):
        return ""


def _walk(part: dict[str, Any], found: dict[str, Any]) -> None:
    mime = str(part.get("mimeType") or "").lower()
    body = part.get("body") or {}
    if part.get("filename"):
        found["attachments"].append({
            "filename": part["filename"], "mime_type": mime, "size": body.get("size"),
            "attachment_id": body.get("attachmentId"),
        })  # fmt: skip
    elif mime == "text/plain" and not found["text"]:
        found["text"] = _decode(body.get("data"))
    elif mime == "text/html" and not found["html"]:
        found["html"] = _decode(body.get("data"))
    for child in part.get("parts") or []:
        if isinstance(child, dict):
            _walk(child, found)


def _plain(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", markup)
    text = html.unescape(re.sub(r"<[^>]+>", "", markup))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def read(body: dict[str, Any], limit: int = MAX_TEXT) -> dict[str, Any]:
    """A message in `format=full` as fields an agent can read."""
    payload = body.get("payload") or {}
    headers = _headers(payload)
    found: dict[str, Any] = {"text": "", "html": "", "attachments": []}
    _walk(payload, found)
    text = found["text"] or _plain(found["html"])
    return {
        "id": body.get("id"), "thread_id": body.get("threadId"), "label_ids": body.get("labelIds") or [],
        "from": headers.get("from"), "to": headers.get("to"), "cc": headers.get("cc"),
        "subject": headers.get("subject"), "date": headers.get("date"), "message_id": headers.get("message-id"),
        "snippet": html.unescape(body.get("snippet") or ""), "text": text[:limit],
        "truncated": len(text) > limit, "attachments": found["attachments"],
    }  # fmt: skip


def _history_id(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def new_messages(body: dict[str, Any]) -> dict[str, Any]:
    """The profile (first poll) or a history page as `{messages: [{id, thread_id, label_ids, history_id}],
    history_id}`. A page with more after it gives no `history_id`: the cursor then stays at its last item, so the
    rest is read next time instead of skipped."""
    out: dict[str, Any] = {"messages": []}
    if "nextPageToken" not in body and (current := _history_id(body.get("historyId"))) is not None:
        out["history_id"] = current
    seen: set[str] = set()
    for record in body.get("history") or []:
        hid = _history_id(record.get("id")) if isinstance(record, dict) else None
        if hid is None:
            continue
        for added in record.get("messagesAdded") or []:
            msg = added.get("message") if isinstance(added, dict) else None
            if not isinstance(msg, dict) or not msg.get("id") or msg["id"] in seen:
                continue
            seen.add(msg["id"])
            out["messages"].append({"id": msg["id"], "thread_id": msg.get("threadId"),
                                    "label_ids": msg.get("labelIds") or [], "history_id": hid})  # fmt: skip
    return out


def shape(kind: str, name: str, body: Any) -> Any:
    if not isinstance(body, dict):
        return body
    if kind == "action" and name == "read_email":
        return read(body)
    if kind == "action" and name == "read_thread":
        found = [read(m, MAX_THREAD_TEXT) for m in body.get("messages") or [] if isinstance(m, dict)]
        return {"id": body.get("id"), "messages": found}
    if kind == "trigger" and name == "new_email":
        return new_messages(body)
    return body
