"""Write the API reference pages of the documentation site from the OpenAPI document.

    uv run python scripts/gen_api_reference.py          # writes docs/user-guide/api-reference/ (make schema runs it)
    uv run python scripts/gen_api_reference.py --check  # exits 1 and names the pages that differ, writing nothing

Reads packages/ir-schema/openapi.json (which scripts/export_ir_schema.py writes from the app), the client names of
scripts/gen_clients.py and the permission each route needs (security/permissions.py), so every endpoint the server
has is on the site with what signs in to it and the client method that calls it. The pages are in a folder of their
own: the Copilot's copy of the user guide takes the top-level pages only, and this reference would drown them.
tests/test_api_reference.py fails when the committed pages are not what this writes.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
OPENAPI = ROOT / "packages" / "ir-schema" / "openapi.json"
OUT = ROOT / "docs" / "user-guide" / "api-reference"
MARK = (
    "<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). "
    "Do not edit. -->"
)


def _clients() -> Any:
    """scripts/gen_clients.py, for the clients' names of each operation and schema (one naming, two places)."""
    if "gen_clients" in sys.modules:
        return sys.modules["gen_clients"]
    spec = importlib.util.spec_from_file_location("gen_clients", Path(__file__).with_name("gen_clients.py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_clients"] = module
    spec.loader.exec_module(module)
    return module


gen = _clients()

METHODS = ("get", "post", "put", "patch", "delete")
# headers every signed-in call takes, described once on the index rather than under each endpoint
COMMON_HEADERS = {"authorization", "x-org-id"}
# what signs in to the routes that take no bearer token of a person or service account (first match wins)
OWN_SIGN_IN: list[tuple[str, str]] = [
    (r"^/v1/deployments/\{dep_id\}/(a2a/\.well-known/|mcp/server-card$)", "none: public, for discovery"),
    (
        r"^/v1/deployments/\{dep_id\}/",
        "the deployment's key (`Authorization: Bearer <key>`), or a person signed in "
        "with the deployment's own OAuth sign-in",
    ),
    (r"^/v1/hooks/", "the webhook's signature, or the token in its address"),
    (r"^/v1/share/", "the share link's token, in the address"),
    (r"^/v1/forms/", "the form link's token, in the address"),
    (r"^/v1/form-status$", "the status link's token, in the body"),
    (r"^/v1/(exports|run-summaries)/", "the link's token, in the address"),
    (r"^/v1/approval-links/", "the approval link's token, in the body"),
    (r"^/v1/channels/slack/", "Slack's request signature"),
    (r"^/v1/channels/teams/", "Microsoft Teams' signed request"),
    (r"^/scim/", "the organisation's SCIM token"),
    (r"^/v1/auth/token-exchange$", "the workload's own identity token, in the body"),
    (r"^/v1/auth/", "none: part of signing in"),
    (r"^/(healthz|livez|readyz)$|^/v1/status$|^/v1/oauth/client-metadata\.json$", "none: public"),
]


def slug(tag: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", tag.lower()).strip("-")


def text(s: str, *, cell: bool = False) -> str:
    """Server text as Markdown: `<` and `>` outside code kept as text (not HTML), and in a table cell one line with
    its `|` escaped."""
    parts = re.split(r"(`[^`]*`)", s.strip())
    out = []
    for i, part in enumerate(parts):
        plain = part
        if i % 2 == 0:
            plain = plain.replace("<", "&lt;").replace(">", "&gt;")
            if cell:
                plain = plain.replace("|", "\\|")
        out.append(plain)
    joined = "".join(out)
    return re.sub(r"\s*\n\s*", " ", joined) if cell else joined


class Reference:
    def __init__(self, doc: dict[str, Any]) -> None:
        self.doc = doc
        self.schemas: dict[str, Any] = doc["components"]["schemas"]
        self.names: dict[str, str] = gen.type_names(self.schemas)
        anchors = [n.lower() for n in self.names.values()]
        if len(set(anchors)) != len(anchors):
            raise gen.GenerationError("two schemas differ only in case: their anchors would collide")
        self.ops = gen.operations(doc)
        self.by_key = {(o.method, o.path): o for o in self.ops}

    # ------------------------------------------------------------------------------------------- types ----
    def link(self, raw: str, page: str) -> str:
        name = self.names[raw]
        target = "" if page == "schemas.md" else "schemas.md"
        return f"[`{name}`]({target}#{name.lower()})"

    def type_of(self, s: dict[str, Any], page: str) -> str:
        if not s:
            return "any"
        if ref := gen._ref(s):
            return self.link(ref, page)
        for key in ("anyOf", "oneOf"):
            if key in s:
                parts: list[str] = []
                for sub in s[key]:
                    t = self.type_of(sub, page)
                    if t not in parts:
                        parts.append(t)
                return " or ".join(parts)
        if "allOf" in s and len(s["allOf"]) == 1:
            return self.type_of(s["allOf"][0], page)
        if "const" in s:
            return f"`{json.dumps(s['const'])}`"
        if "enum" in s:
            return "one of " + ", ".join(f"`{json.dumps(v)}`" for v in s["enum"])
        kind = s.get("type")
        if isinstance(kind, list):
            return " or ".join(str(k) for k in kind)
        if kind == "array":
            return "array of " + self.type_of(s.get("items", {}), page)
        if kind == "object":
            extra = s.get("additionalProperties")
            if isinstance(extra, dict) and extra:
                return "object of " + self.type_of(extra, page)
            return "object"
        if kind == "string" and s.get("format"):
            return f"string ({s['format']})"
        return str(kind or "any")

    def fields(self, raw: str, page: str) -> list[str]:
        """A table of a schema's fields (one level: a field of another schema links to it)."""
        schema = self.schemas[raw]
        props: dict[str, Any] = schema.get("properties", {})
        if not props:
            return ["Any fields." if schema.get("additionalProperties") else "No fields."]
        required = set(schema.get("required", []))
        rows = ["| Field | Type | Required | Description |", "|---|---|---|---|"]
        for name, prop in props.items():
            about = text(prop.get("description", ""), cell=True)
            default = prop.get("default")
            if default is not None and not isinstance(default, dict | list) and name not in required:
                about = (about + " " if about else "") + f"Default `{json.dumps(default)}`."
            if prop.get("deprecated"):
                about = "**Deprecated.** " + about
            rows.append(f"| `{name}` | {self.type_of(prop, page)} | {'yes' if name in required else ''} | {about} |")
        return rows

    # ------------------------------------------------------------------------------------------ sign-in ----
    def sign_in(self, method: str, path: str, op: dict[str, Any]) -> str:
        from agentcanvas.security import permissions

        if "security" not in op:
            own = next((what for pattern, what in OWN_SIGN_IN if re.search(pattern, path)), None)
            return own or "its own, as the description says (not a person's or service account's token)"
        if path.startswith("/v1/operator/"):
            return "an operator of the service: an operator's own API token with the scope `operator`"
        perm = permissions.required(method.upper(), path)
        if perm is None:
            return "any signed-in person or token, for themselves"
        return f"permission `{perm}` (built-in roles from {permissions.level(perm)} up)"

    # ------------------------------------------------------------------------------------------- pages ----
    def operation(self, path: str, method: str, op: dict[str, Any], page: str) -> list[str]:
        o = self.by_key[(method, path)]
        lines = [f"## `{method.upper()} {path}` {{ #{o.name} }}", ""]
        if op.get("deprecated"):
            since = op.get("x-deprecated-since")
            note = "**Deprecated**" + (f" since {since}" if since else "")
            if use := op.get("x-replaced-by"):
                note += f": use `{use}`"
            if sunset := op.get("x-sunset"):
                note += f". It stops working on {sunset}"
            lines += [note + ". See the [deprecation policy](../api.md#versioning-and-deprecation).", ""]
        lines += [text(op.get("description") or op.get("summary", "")), ""]
        clients = f"Python `{o.name}`"
        if o.page:
            clients += f" (every page: `iter_{o.name}`)"
        clients += f", TypeScript `{gen.camel(o.name)}`"
        lines += [
            f"- **Sign-in:** {self.sign_in(method, path, op)}",
            f"- **Clients:** {clients}",
        ]
        if o.stream:
            lines.append("- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream")
        if o.keyed:
            lines.append("- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))")
        if o.page:
            how = "`X-Next-Cursor` and `Link` headers" if o.page == "header" else "`next_cursor` in the body"
            lines.append(f"- **Pages:** `limit` and `cursor`; the next page's cursor is in {how}")
        lines.append("")
        params = [p for p in op.get("parameters", []) if p["name"].lower() not in COMMON_HEADERS]
        if params:
            lines += ["| Parameter | In | Type | Required | Description |", "|---|---|---|---|---|"]
            for p in params:
                about = text(p.get("description", ""), cell=True)
                if p.get("deprecated"):
                    about = "**Deprecated.** " + about
                lines.append(
                    f"| `{p['name']}` | {p['in']} | {self.type_of(p.get('schema', {}), page)} | "
                    f"{'yes' if p.get('required') else ''} | {about} |"
                )
            lines.append("")
        if body := op.get("requestBody"):
            for ct, media in sorted(body.get("content", {}).items()):
                schema = media.get("schema", {})
                ref = gen._ref(schema)
                lines.append(f"**Body** (`{ct}`{', required' if body.get('required') else ''}): "
                             f"{self.type_of(schema, page)}")  # fmt: skip
                lines.append("")
                if ref and self.schemas[ref].get("properties"):
                    lines += [*self.fields(ref, page), ""]
        lines += ["| Answer | Meaning | Body |", "|---|---|---|"]
        for status, resp in sorted(op.get("responses", {}).items()):
            if status == "default":
                continue
            content = resp.get("content", {})
            if o.stream and status.startswith("2"):
                body_t = "server-sent events"
            elif content:
                body_t = "; ".join(
                    (self.type_of(m.get("schema", {}), page) + ("" if ct == "application/json" else f" (`{ct}`)"))
                    for ct, m in sorted(content.items())
                )
            else:
                body_t = ""
            meaning = text(resp.get("description", ""), cell=True)
            if headers := resp.get("headers"):
                meaning += " Headers: " + ", ".join(f"`{h}`" for h in sorted(headers)) + "."
            lines.append(f"| `{status}` | {meaning} | {body_t} |")
        lines.append("")
        return lines

    def tags(self) -> dict[str, list[tuple[str, str, dict[str, Any]]]]:
        out: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
        for path, item in sorted(self.doc["paths"].items()):
            for method in METHODS:
                if (op := item.get(method)) is not None:
                    out.setdefault((op.get("tags") or ["other"])[0], []).append((path, method, op))
        return dict(sorted(out.items(), key=lambda kv: kv[0].lower()))

    def tag_page(self, tag: str, ops: list[tuple[str, str, dict[str, Any]]]) -> str:
        page = slug(tag) + ".md"
        lines = [MARK, "", f"# API reference: {tag}", ""]
        lines += [
            f"The {len(ops)} endpoint{'s' if len(ops) != 1 else ''} of this area, as the server of this release "
            "describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate "
            "limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.",
            "",
        ]
        lines += ["| Endpoint | Python client |", "|---|---|"]
        for path, method, _ in ops:
            o = self.by_key[(method, path)]
            lines.append(f"| [`{method.upper()} {path}`](#{o.name}) | `{o.name}` |")
        lines.append("")
        for path, method, op in ops:
            lines += self.operation(path, method, op, page)
        return "\n".join(lines).rstrip() + "\n"

    def schemas_page(self) -> str:
        lines = [MARK, "", "# API reference: schemas", ""]
        lines += [
            "Every request and answer body of the API, by the name the generated clients give it (Python "
            "`agentcanvas_client.models`, TypeScript `@agentcanvas/client`). A field may be added to any of them in "
            "a later release: read the fields you need and ignore the others ([API conventions](../api.md)).",
            "",
        ]
        for raw in sorted(self.schemas, key=lambda r: self.names[r].lower()):
            name = self.names[raw]
            lines += [f"## {name} {{ #{name.lower()} }}", ""]
            if about := self.schemas[raw].get("description"):
                lines += [text(about), ""]
            lines += [*self.fields(raw, "schemas.md"), ""]
        return "\n".join(lines).rstrip() + "\n"

    def deprecated_page(self) -> str:
        lines = [MARK, "", "# API reference: deprecated", ""]
        lines += [
            "What the API still answers but is to go away, with what replaces it. The rules are in the "
            "[deprecation policy](../api.md#versioning-and-deprecation).",
            "",
        ]
        tag_of = {(p, m): slug(t) for t, ops in self.tags().items() for p, m, _ in ops}
        ops_rows, param_rows = [], []
        for path, item in sorted(self.doc["paths"].items()):
            for method in METHODS:
                if (op := item.get(method)) is None:
                    continue
                where = f"[`{method.upper()} {path}`]({tag_of[(path, method)]}.md#{self.by_key[(method, path)].name})"
                if op.get("deprecated"):
                    ops_rows.append(
                        f"| {where} | {op.get('x-deprecated-since', '')} | "
                        f"{('`' + op['x-replaced-by'] + '`') if op.get('x-replaced-by') else ''} | "
                        f"{op.get('x-sunset', 'not set')} |"
                    )
                for p in op.get("parameters", []):
                    if p.get("deprecated"):
                        param_rows.append(f"| {where} | `{p['name']}` | {text(p.get('description', ''), cell=True)} |")
        lines += ["## Endpoints", ""]
        if ops_rows:
            lines += ["| Endpoint | Deprecated since | Use instead | Stops working |", "|---|---|---|---|", *ops_rows]
        else:
            lines.append("None: every endpoint of this release is current.")
        lines += ["", "## Parameters", ""]
        if param_rows:
            lines += ["| Endpoint | Parameter | What to use |", "|---|---|---|", *param_rows]
        else:
            lines.append("None.")
        return "\n".join(lines).rstrip() + "\n"

    def index_page(self) -> str:
        info = self.doc.get("info", {})
        tags = self.tags()
        total = sum(len(v) for v in tags.values())
        lines = [MARK, "", "# API reference", ""]
        lines += [
            f"Every endpoint of the AgentCanvas API, release {info.get('version', '')}: {total} endpoints in "
            f"{len(tags)} areas, and the [schemas](schemas.md) of their bodies. These pages are made from the "
            "server's OpenAPI document (`packages/ir-schema/openapi.json`, or `GET /v1/openapi.json` on your "
            "server), so they describe the release they come with.",
            "",
            "- **Before you start:** [API conventions](../api.md) (addresses, sign-in, errors, pages, retries, rate "
            "limits and the deprecation policy), [client libraries](../clients.md) and the [cookbook](../cookbook.md).",
            "- **Sign-in.** Each endpoint says what signs in to it. Most take `Authorization: Bearer <token>` (a "
            "personal API token `act_…`, a service account's `acs_…`, or the identity provider's access token) and "
            "need a permission; a token limited to some permissions only reaches endpoints whose permission it "
            "holds. Those calls may also send `X-Org-Id` to act in another of your organisations (by default, the "
            "one you used last). The roles are in [Organisations, roles and policies](../accounts.md#roles).",
            "- **Errors.** Every error answers a problem document ([Errors](../api.md#errors)); the tables below "
            "list the statuses an endpoint declares; the others of that page's table (`401`, `403`, `404`, `429`, "
            "`500`…) can come from any endpoint.",
            "- **Clients.** Each endpoint names its method in the generated Python client (`agentcanvas_client`) "
            "and TypeScript client (`@agentcanvas/client`).",
            "- [Deprecated](deprecated.md) lists what is to go away and what replaces it.",
            "",
            "| Area | Endpoints |",
            "|---|---|",
        ]
        for tag, ops in tags.items():
            lines.append(f"| [{tag}]({slug(tag)}.md) | {len(ops)} |")
        return "\n".join(lines).rstrip() + "\n"


def render(doc: dict[str, Any] | None = None) -> dict[Path, str]:
    """Every page and its text, from the document (the committed one by default)."""
    source: dict[str, Any] = doc if doc is not None else json.loads(OPENAPI.read_text())
    ref = Reference(source)
    files = {OUT / "index.md": ref.index_page(), OUT / "schemas.md": ref.schemas_page()}
    files[OUT / "deprecated.md"] = ref.deprecated_page()
    for tag, ops in ref.tags().items():
        name = slug(tag) + ".md"
        if OUT / name in files:
            raise gen.GenerationError(f"the area {tag!r} would overwrite {name}")
        files[OUT / name] = ref.tag_page(tag, ops)
    return files


def stale(files: dict[Path, str]) -> list[str]:
    out = [str(p.relative_to(ROOT)) for p, t in files.items() if not p.exists() or p.read_text() != t]
    out += [f"{p.relative_to(ROOT)} (no longer generated)" for p in OUT.glob("*.md") if p not in files]
    return sorted(out)


def main(argv: list[str]) -> int:
    try:
        files = render()
    except gen.GenerationError as e:
        print(f"gen_api_reference: {e}", file=sys.stderr)
        return 2
    if "--check" in argv:
        if bad := stale(files):
            print("the API reference differs from packages/ir-schema/openapi.json; run `make schema`:", *bad,
                  sep="\n  ")  # fmt: skip
            return 1
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for p in OUT.glob("*.md"):
        if p not in files:
            p.unlink()
    for p, t in files.items():
        if not p.exists() or p.read_text() != t:
            p.write_text(t)
    print(f"wrote {len(files)} pages in {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
