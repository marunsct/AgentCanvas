"""Checking a connector manifest the way a reviewer would, beyond what loading it checks (`manifest.parse`): writes are
not GETs, templates use only declared arguments, OAuth actions name their scopes, and it reaches a handful of hosts.
The conformance suite (tests/test_connector_conformance.py) holds every built-in connector to it; `make
connector-check` runs it on the built-in ones, or on files:

    uv run python -m agentcanvas.connectors.check                       # every built-in manifest
    uv run python -m agentcanvas.connectors.check my_app.json           # your own manifest file(s)
    uv run python -m agentcanvas.connectors.check --openapi api.yaml --id my_app > my_app.json
                                                                        # a first manifest from an OpenAPI document
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from agentcanvas.connectors.manifest import Action, Manifest, builtin, parse
from agentcanvas.errors import InvalidInput

# OAuth providers with no scopes: what a connection reaches is what the person picks when they connect
NO_SCOPES = {"notion": "Notion grants the pages each person shares at sign-in, and has no scopes"}
# a read whose filters go in a POST body: HubSpot's and Notion's searches, a Notion database query, Google's free/busy
READ_POSTS = ("/search", "/query", "/freeBusy")
MAX_HOSTS = 3
# a field that takes the id of something in the app, by its name: a person cannot be expected to know one by heart
ID_NAME = re.compile(r"(^|_)(id|ids|sid|gid|ts)$")
ID_NOUNS = {
    "assigned_to", "assignee", "assignment_group", "base", "board", "calendar", "calendars", "channel", "customer",
    "database", "dealstage", "drive", "folder", "group", "issue", "issue_type", "label", "library", "number", "object",
    "owner", "pipeline", "project", "repo", "repository", "sheet", "site", "space", "stage", "table", "task", "team",
    "timestamp", "view", "workbook", "worksheet", "workspace",
}  # fmt: skip


def id_like(name: str, schema: Any) -> bool:
    """Whether a field takes the id (or the exact name) of something in the app, going by its name and description."""
    if not isinstance(schema, dict) or schema.get("type") == "boolean" or schema.get("enum"):
        return False
    said = str(schema.get("description") or "")
    return bool(ID_NAME.search(name) or name in ID_NOUNS or re.search(r"\b(id|ID)\b", said))


def _strings(value: Any) -> Any:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _always(m: Manifest) -> set[tuple[str, str]]:
    """The headers every action of the connector's own API sends (Notion refuses a call without its version)."""
    sent = [set(a.request.headers.items()) for a in m.actions if a.request.url is None]
    return set.intersection(*sent) if sent else set()


def review(m: Manifest) -> list[str]:
    """What a reviewer would send back about `m` (nothing: it passes)."""
    problems: list[str] = []
    for a in [*m.actions, *m.lists, *m.triggers]:
        declared = set(a.input_schema.get("properties", {}))
        asked = [a.request.model_dump(), a.lookup.model_dump() if isinstance(a, Action) and a.lookup else None]
        used = {u for s in _strings(asked) for u in re.findall(r"args\.([A-Za-z0-9_]+)", s)}
        if used - declared:
            problems.append(f"{a.name} uses arguments it does not declare: {', '.join(sorted(used - declared))}")
        if m.auth.type == "oauth2" and a.name != m.test and m.id not in NO_SCOPES and not a.scopes:
            problems.append(f"{a.name} names no OAuth scope")
    for a in [*m.actions, *m.lists]:
        target = a.request.path or a.request.url or ""
        if a.effect == "write" and a.request.method == "GET":
            problems.append(f"{a.name} changes something with GET")
        reads = (
            a.request.method == "GET"
            or a.request.graphql is not None
            or (a.request.method == "POST" and target.endswith(READ_POSTS))
        )
        if a.effect == "read" and not reads:
            problems.append(f"{a.name} reads with {a.request.method}: a read is a GET (or a search, query or GraphQL)")
    for a in [*m.actions, *m.triggers]:
        picked = m.picking(a)
        for name, schema in (a.input_schema.get("properties") or {}).items():
            if name not in picked and id_like(name, schema):
                problems.append(f"{a.name}: '{name}' takes the id of something in the app: name the list it is chosen "
                                "from (options_from), or say why there is none (typed)")  # fmt: skip
    always = _always(m)
    for a in [*m.lists, *m.triggers]:
        if a.request.url is None and (lost := always - set(a.request.headers.items())):
            problems.append(f"{a.name} does not send {', '.join(sorted(k for k, _ in lost))}, which every action sends")
    for a in m.lists:
        if m.auth.type == "oauth2" and m.id not in NO_SCOPES and not a.scopes:
            problems.append(f"{a.name} names no OAuth scope")
        if a.name not in {p.action for p in m.pickers.values()}:
            problems.append(f"{a.name} is a list no picker uses")
    if m.id in NO_SCOPES and m.scopes():
        problems.append("it is listed as having no scopes, but names some")
    if len(m.allowed_hosts) > MAX_HOSTS:
        problems.append(
            f"it reaches {len(m.allowed_hosts)} hosts: a connector reaches a handful ({MAX_HOSTS}), not the internet"
        )
    return problems


def check_file(path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        return [f"cannot read it: {exc}"]
    try:
        return review(parse(data))
    except InvalidInput as exc:
        return [str(exc)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m agentcanvas.connectors.check", description=(__doc__ or "").split("\n\n")[0]
    )
    ap.add_argument("files", nargs="*", type=Path, help="manifest files (default: every built-in connector)")
    ap.add_argument("--openapi", type=Path, help="print a manifest made from this OpenAPI document (JSON or YAML)")
    ap.add_argument("--id", help="with --openapi: the connector's id")
    ap.add_argument("--operations", help="with --openapi: the operationIds to keep, comma-separated")
    ap.add_argument("--server", help="with --openapi: the API's https address, when the document's is not it")
    args = ap.parse_args(argv)
    if args.openapi is not None:
        from agentcanvas.connectors import openapi

        if not args.id:
            ap.error("--openapi needs --id")
        try:
            made = openapi.generate(
                openapi.load(args.openapi.read_bytes()), connector_id=args.id, server=args.server,
                operations=[o.strip() for o in args.operations.split(",") if o.strip()] if args.operations else None,
            )  # fmt: skip
        except InvalidInput as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        for line in made.warnings:
            print(f"warning: {line}", file=sys.stderr)
        for line in made.skipped:
            print(f"skipped: {line}", file=sys.stderr)
        print(json.dumps(made.manifest, indent=2, ensure_ascii=False))
        return 0
    found = 0
    if args.files:
        targets = [(str(f), check_file(f)) for f in args.files]
    else:
        targets = [(f"registry/connectors/{cid}.json", review(m)) for cid, m in sorted(builtin().items())]
    for name, problems in targets:
        for p in problems:
            print(f"{name}: {p}")
        found += len(problems)
    print(f"{len(targets)} manifest(s) checked, {found} problem(s)", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
