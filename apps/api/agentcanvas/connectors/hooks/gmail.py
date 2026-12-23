"""Gmail: the MIME message `send_email` sends (Gmail takes it base64url-encoded in `raw`), a message's parts decoded
into plain fields for `read_email`, and the mailbox history flattened into one item per new message for the
`new_email` trigger (the first poll reads the mailbox's profile, which says only where history stands now)."""

from __future__ import annotations

import base64
import hashlib
import html
import re
from email.message import EmailMessage
from email.policy import SMTP
from typing import Any

from agentcanvas.errors import InvalidInput

BUILT = {"send_email"}  # the actions whose body this module builds (an export leaves them out)
SHAPED = {"read_email"}
MAX_TEXT = 100_000  # characters of a message's text given back; the rest is cut (an agent reads, it does not archive)
_ADDRESS = re.compile(r"^[^\s@<>,;:\"()\[\]\\]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9-]+)+$")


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
        msg["References"] = reply_to
    text = str(args.get("text") or "")
    msg.set_content(text)
    if args.get("html"):
        msg.add_alternative(str(args["html"]), subtype="html")
        seed = hashlib.sha256((text + "\0" + str(args["html"])).encode()).hexdigest()[:32]
        msg.set_boundary(f"==ac_{seed}==")
    return msg.as_bytes()


def build_body(action: str, args: dict[str, Any], body: Any) -> Any:
    if action != "send_email":
        return body
    raw = base64.urlsafe_b64encode(message(args)).decode().rstrip("=")
    return {**(body or {}), "raw": raw}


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


def read(body: dict[str, Any]) -> dict[str, Any]:
    """A message in `format=full` as fields an agent can read."""
    payload = body.get("payload") or {}
    headers = {str(h.get("name", "")).lower(): h.get("value") for h in payload.get("headers") or []}
    found: dict[str, Any] = {"text": "", "html": "", "attachments": []}
    _walk(payload, found)
    text = found["text"] or _plain(found["html"])
    return {
        "id": body.get("id"), "thread_id": body.get("threadId"), "label_ids": body.get("labelIds") or [],
        "from": headers.get("from"), "to": headers.get("to"), "cc": headers.get("cc"),
        "subject": headers.get("subject"), "date": headers.get("date"), "message_id": headers.get("message-id"),
        "snippet": html.unescape(body.get("snippet") or ""), "text": text[:MAX_TEXT],
        "truncated": len(text) > MAX_TEXT, "attachments": found["attachments"],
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
    if kind == "trigger" and name == "new_email":
        return new_messages(body)
    return body
