"""Google Drive: `upload_file` sends one multipart/related request (the file's details as JSON, then its content), as
Drive's upload endpoint takes it. A knowledge source's listing marks the Google Docs, Sheets and Slides files with
the format they are exported in (`export`): they have no bytes of their own, so the fetch asks for that export.

Who may read a file (permission mirroring, COMP-8) is its permissions list, inherited ones included: a person or a
group by address, and a whole domain or anyone only where the file can be found by them (`allowFileDiscovery`).
"Anyone with the link" grants no one here: who holds the link cannot be known."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from agentcanvas.connectors.executor import Raw
from agentcanvas.errors import InvalidInput

BUILT = {"upload_file"}
SHAPED: set[str] = set()  # no action's answer is reshaped: only a knowledge source's listing
# Google's own formats, as the text a knowledge base reads (Docs keep their headings as Markdown)
EXPORTS = {
    "application/vnd.google-apps.document": "text/markdown",
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "text/plain",
}
GOOGLE = {"text/csv": "application/vnd.google-apps.spreadsheet"}  # what a converted upload becomes; else a Doc
_NAME = re.compile(r"^[^\x00-\x1f\x7f]{1,255}$")


def upload(args: dict[str, Any]) -> Raw:
    name = str(args.get("name") or "")
    if not _NAME.match(name):
        raise InvalidInput("upload_file: name is 1 to 255 characters on one line")
    mime = str(args.get("mime_type") or "text/plain")
    meta: dict[str, Any] = {"name": name}
    if args.get("folder_id"):
        meta["parents"] = [args["folder_id"]]
    if args.get("convert"):
        meta["mimeType"] = GOOGLE.get(mime, "application/vnd.google-apps.document")
    content = str(args.get("content") or "").encode()
    head = json.dumps(meta, ensure_ascii=False).encode()
    boundary = "ac_" + hashlib.sha256(head + b"\0" + content).hexdigest()[:40]
    if boundary.encode() in content:  # cannot happen by chance; refuse rather than send a broken body
        raise InvalidInput("upload_file: the content cannot be sent as it is")
    b = boundary.encode()
    body = (
        b"--" + b + b"\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n" + head + b"\r\n"
        + b"--" + b + b"\r\nContent-Type: " + mime.encode() + b"; charset=UTF-8\r\n\r\n" + content + b"\r\n"
        + b"--" + b + b"--\r\n"
    )  # fmt: skip
    return Raw(body, f"multipart/related; boundary={boundary}")


def build_body(action: str, args: dict[str, Any], body: Any) -> Any:
    return upload(args) if action == "upload_file" else body


def permissions(body: dict[str, Any]) -> list[str]:
    """A file's permissions as principals (`services/knowledge_acl.py`)."""
    out = []
    for p in body.get("permissions") or []:
        if not isinstance(p, dict) or p.get("deleted"):
            continue
        kind, found = p.get("type"), p.get("allowFileDiscovery") is True
        if kind in ("user", "group") and isinstance(p.get("emailAddress"), str):
            out.append(f"{kind}:{p['emailAddress']}")
        elif kind == "domain" and found and isinstance(p.get("domain"), str):
            out.append(f"domain:{p['domain']}")
        elif kind == "anyone" and found:
            out.append("anyone")
    return out


def shape(kind: str, name: str, body: Any) -> Any:
    if kind == "knowledge" and name == "permissions" and isinstance(body, dict):
        return {"principals": permissions(body)}
    if kind == "knowledge" and name == "changes" and isinstance(body, dict) and isinstance(body.get("files"), list):
        for f in body["files"]:
            if isinstance(f, dict) and (export := EXPORTS.get(str(f.get("mimeType")))):
                f["export"] = export
    return body
