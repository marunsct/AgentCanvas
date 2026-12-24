"""SharePoint and OneDrive (Microsoft Graph).

`upload_file` sends the file's text as the request's bytes (Graph's simple upload, `PUT …:/name:/content`).

A knowledge source follows a document library (a drive) or one folder in it:

- a whole library is listed with Graph's delta query (`/drives/<id>/root/delta`), which gives every file in the
  library, at any depth, a page at a time: its folders are left out (there is nothing to follow), and so is what it
  marks deleted;
- a folder is listed with its children (delta only covers a whole library on SharePoint), and its folders are marked
  `kind: folder`, so the sync lists them in turn (`knowledge.folders` in the manifest).

Graph says where the next page is with a whole address (`@odata.nextLink`); the token in it is kept as `next`, and the
manifest sends it back as `token` (delta) or `$skiptoken` (children), so the address itself is never followed.

Browsing for a library or folder to follow goes from the sites (no `path`) to a site's libraries (`path` is the
site's id, which has commas), a library's folders (`path` is the library's id) and a folder's folders
(`<library id>~<folder id>`): the folders' ids are given in that form here, so a click goes one level down.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from agentcanvas.connectors.executor import Raw

BUILT = {"upload_file"}
SHAPED: set[str] = set()  # no action's answer is reshaped: only a knowledge source's listing and browsing
_ID = re.compile(r"^[A-Za-z0-9!_-]{1,200}$")
_PATH_TOKEN = re.compile(r"\((?:token=)?'?([^')]+)'?\)")  # delta(token='…'), as some answers write it


def next_token(link: Any) -> str | None:
    """The page token in a `@odata.nextLink` address: its `token`, `$skiptoken` or `skiptoken` parameter, or the
    `(token='…')` of a delta function's path."""
    if not isinstance(link, str) or not link:
        return None
    parts = urlsplit(link)
    query = parse_qs(parts.query)
    for name in ("token", "$skiptoken", "skiptoken"):
        if query.get(name):
            return query[name][0]
    m = _PATH_TOKEN.search(unquote(parts.path))
    return m.group(1) if m else None


def _changes(body: dict[str, Any]) -> dict[str, Any]:
    delta = "@odata.deltaLink" in body or "/delta" in str(body.get("@odata.nextLink") or "")
    kept = []
    for item in body["value"]:
        if not isinstance(item, dict):
            continue
        if "folder" in item or "root" in item:
            if delta:
                continue  # the delta lists the files inside it too
            item["kind"] = "folder"
        kept.append(item)
    body["value"] = kept
    body["next"] = next_token(body.get("@odata.nextLink"))
    return body


def _browse(body: dict[str, Any]) -> dict[str, Any]:
    out = []
    for item in body["value"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        if "folder" in item:  # a folder of a library: `<library id>~<folder id>`
            drive = (item.get("parentReference") or {}).get("driveId")
            if isinstance(drive, str) and _ID.match(drive) and _ID.match(item["id"]):
                out.append({"id": f"{drive}~{item['id']}", "name": item.get("name") or item["id"]})
        elif "driveType" in item:  # a document library
            out.append({"id": item["id"], "name": item.get("name") or item["id"]})
        elif "," in item["id"]:  # a site
            out.append({"id": item["id"], "name": item.get("displayName") or item.get("name") or item["id"]})
    body["value"] = out
    return body


def shape(kind: str, name: str, body: Any) -> Any:
    if kind != "knowledge" or not isinstance(body, dict) or not isinstance(body.get("value"), list):
        return body
    if name == "changes":
        return _changes(body)
    if name == "browse":
        return _browse(body)
    return body


def build_body(action: str, args: dict[str, Any], body: Any) -> Any:
    if action != "upload_file":
        return body
    return Raw(str(args.get("content") or "").encode(), str(args.get("mime_type") or "text/plain"))
