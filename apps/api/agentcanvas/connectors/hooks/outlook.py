"""Outlook mail (Microsoft Graph): `send_email` is one `sendMail` request whose recipients Graph takes as objects
(`{"emailAddress": {"address": ...}}`), built here from the plain addresses an action is given. The addresses were
checked by the action's schema (one address each, no commas or angle brackets), and Graph takes JSON, so nothing
given can add a header or a recipient."""

from __future__ import annotations

from typing import Any

BUILT = {"send_email"}
SHAPED: set[str] = set()


def _people(addresses: Any) -> list[dict[str, Any]]:
    return [{"emailAddress": {"address": str(a)}} for a in addresses or []]


def message(args: dict[str, Any]) -> dict[str, Any]:
    msg: dict[str, Any] = {
        "subject": str(args.get("subject") or ""),
        "body": {"contentType": "HTML" if args.get("html") else "Text", "content": str(args.get("body") or "")},
        "toRecipients": _people(args.get("to")),
    }
    for key, field in (("cc", "ccRecipients"), ("bcc", "bccRecipients")):
        if args.get(key):
            msg[field] = _people(args[key])
    return {"message": msg, "saveToSentItems": True}


def build_body(action: str, args: dict[str, Any], body: Any) -> Any:
    return message(args) if action == "send_email" else body
