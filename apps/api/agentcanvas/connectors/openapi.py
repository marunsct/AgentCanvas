"""A connector made from an OpenAPI document (3.0 or 3.1): each operation becomes an action, the document's security
scheme its sign-in, and its server the one host the connector may call. An admin imports one with
`POST /v1/org/connectors/from-openapi`; it is kept as the organisation's own manifest (`org_connector.manifest`),
switched off until the admin reviews it and switches it on, like any connector.

The document is someone else's text, so it is read as data only: no remote `$ref` is followed (a reference must point
inside the document), schemas are copied keyword by keyword with a depth and size limit, names become identifiers,
and nothing from it is ever put into a template; a path whose text could be read as one is left out. What could not
be carried over (a cookie parameter, a file upload, an operation over the limit) is listed for the admin, never
guessed at.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import yaml

from agentcanvas import schema_check
from agentcanvas.connectors.manifest import HOST, ID, parse
from agentcanvas.errors import DomainError, InvalidInput

MAX_DOCUMENT_BYTES = 3_000_000  # a document larger than this is refused
MAX_ACTIONS = 60  # past this, the admin names the operations to keep
MAX_DEPTH = 8  # nested schemas deeper than this accept anything
MAX_SCHEMA_NODES = 2_000  # schema keywords copied for one action; past it the rest accept anything
METHODS = ("get", "post", "put", "patch", "delete")
_PATH = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@%/{}-]*$")
_PATH_PARAM = re.compile(r"\{([^{}/]+)\}")
_HEADER = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}$")
_FORBIDDEN_HEADERS = {"authorization", "host", "cookie", "proxy-authorization", "content-type", "content-length"}
_KEEP = (
    "type", "enum", "const", "description", "title", "default", "format", "pattern", "minimum", "maximum",
    "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength", "minItems", "maxItems",
    "uniqueItems", "minProperties", "maxProperties",
)  # fmt: skip


@dataclass
class Generated:
    manifest: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # operations left out, each with why


def _yaml(text: str) -> Any:
    """YAML's plain values (`safe_load`: no Python objects), without aliases: a small document cannot then stand for a
    huge one."""
    if "*" in text and any(isinstance(e, yaml.AliasEvent) for e in yaml.parse(text, Loader=yaml.SafeLoader)):
        raise yaml.YAMLError("the document uses YAML aliases (*name), which are not accepted")
    return yaml.safe_load(text)


def load(text: str | bytes) -> dict[str, Any]:
    """An OpenAPI document from its JSON or YAML text."""
    if len(text) > MAX_DOCUMENT_BYTES:
        raise InvalidInput(f"the OpenAPI document is larger than {MAX_DOCUMENT_BYTES // 1_000_000} MB")
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    try:
        doc = json.loads(text) if text.lstrip().startswith("{") else _yaml(text)
    except (ValueError, yaml.YAMLError) as exc:
        raise InvalidInput(f"the OpenAPI document is neither JSON nor YAML: {str(exc)[:200]}") from None
    except RecursionError:
        raise InvalidInput("the OpenAPI document is nested too deeply to read") from None
    return check(doc)


def check(doc: Any) -> dict[str, Any]:
    if not isinstance(doc, dict):
        raise InvalidInput("the OpenAPI document is not an object")
    version = str(doc.get("openapi") or "")
    if not re.match(r"^3\.[01]\.", version):
        if doc.get("swagger"):
            raise InvalidInput(
                "this is a Swagger 2.0 document: convert it to OpenAPI 3 first (e.g. converter.swagger.io)"
            )
        raise InvalidInput("not an OpenAPI 3.0 or 3.1 document (its 'openapi' field)")
    if not isinstance(doc.get("paths"), dict) or not doc["paths"]:
        raise InvalidInput("the OpenAPI document has no paths")
    return doc


# --- names and references ---------------------------------------------------------------------------------------------


def snake(text: str, limit: int = 64) -> str:
    """`listPets`, `list-pets`, `List pets` -> `list_pets` (an identifier templates and tools can use)."""
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)
    text = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()
    if not text or not text[0].isalpha():
        text = "op_" + text
    return text[:limit].rstrip("_")


def _unique(name: str, taken: set[str]) -> str:
    out, n = name, 2
    while out in taken:
        suffix = f"_{n}"
        out, n = name[: 64 - len(suffix)] + suffix, n + 1
    taken.add(out)
    return out


class _Refs:
    """Local `$ref`s (`#/components/...`) resolved, with a budget of schema keywords per action."""

    def __init__(self, doc: dict[str, Any]):
        self.doc = doc
        self.nodes = 0
        self.cut = False

    def resolve(self, value: Any, seen: tuple[str, ...] = ()) -> tuple[Any, tuple[str, ...]]:
        while isinstance(value, dict) and isinstance(value.get("$ref"), str):
            ref = value["$ref"]
            if not ref.startswith("#/"):
                raise _Skip(f"it refers to another document ({ref[:100]})")
            if ref in seen:
                return {}, seen  # a schema that holds itself: accept anything below
            seen = (*seen, ref)
            target: Any = self.doc
            for raw in ref[2:].split("/"):
                part = raw.replace("~1", "/").replace("~0", "~")
                target = target.get(part) if isinstance(target, dict) else None
            if target is None:
                raise _Skip(f"its reference {ref[:100]} points nowhere")
            value = target
        return value, seen

    def schema(self, value: Any, depth: int = 0, seen: tuple[str, ...] = ()) -> dict[str, Any]:
        """A JSON Schema (2020-12) copied from an OpenAPI schema: only validation keywords, OpenAPI 3.0's `nullable`
        and boolean exclusive limits turned into 3.1's, unknown keywords dropped."""
        value, seen = self.resolve(value, seen)
        if not isinstance(value, dict) or depth > MAX_DEPTH or self.nodes > MAX_SCHEMA_NODES:
            self.cut = self.cut or depth > MAX_DEPTH or self.nodes > MAX_SCHEMA_NODES
            return {}
        self.nodes += 1
        out: dict[str, Any] = {k: value[k] for k in _KEEP if k in value and _json_safe(value[k])}
        if isinstance(out.get("description"), str):
            out["description"] = out["description"][:500]
        if isinstance(out.get("title"), str):
            out["title"] = out["title"][:200]
        for bound, limit in (("exclusiveMinimum", "minimum"), ("exclusiveMaximum", "maximum")):
            if isinstance(out.get(bound), bool):  # OpenAPI 3.0: a flag on minimum/maximum
                if out.pop(bound) and limit in out:
                    out[bound] = out.pop(limit)
        if value.get("nullable") is True and isinstance(out.get("type"), str):
            out["type"] = [out["type"], "null"]
        if isinstance(value.get("properties"), dict):
            out["properties"] = {
                str(k)[:200]: self.schema(v, depth + 1, seen) for k, v in list(value["properties"].items())[:200]
            }
        if isinstance(value.get("required"), list):
            out["required"] = [str(r) for r in value["required"] if isinstance(r, str)][:200]
        if "items" in value:
            out["items"] = self.schema(value["items"], depth + 1, seen)
        if isinstance(value.get("additionalProperties"), bool):
            out["additionalProperties"] = value["additionalProperties"]
        elif isinstance(value.get("additionalProperties"), dict):
            out["additionalProperties"] = self.schema(value["additionalProperties"], depth + 1, seen)
        for key in ("anyOf", "oneOf", "allOf"):
            if isinstance(value.get(key), list) and value[key]:
                out[key] = [self.schema(v, depth + 1, seen) for v in value[key][:20]]
        if "pattern" in out and schema_check.pattern_problem(out["pattern"]):
            del out["pattern"]  # not one this server can check: the service that wrote it does
        if schema_check.problem(out):
            return {"description": out["description"]} if "description" in out else {}
        return out


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _media(content_type: str) -> str:
    return content_type.split(";")[0].strip().lower()


def _ref(arg: str) -> str:
    """The template of an argument; `arg` is an identifier this module made (`snake`), never the document's text."""
    return "{{ args." + arg + " }}"


class _Skip(Exception):
    """This operation cannot be carried over; the message says why."""


def _json_safe(value: Any) -> bool:
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return False
    return True


# --- the document's server and sign-in --------------------------------------------------------------------------------


def _server(doc: dict[str, Any], chosen: str | None, source_url: str | None) -> str:
    if chosen:
        url = chosen
    else:
        servers = [s for s in doc.get("servers") or [] if isinstance(s, dict) and isinstance(s.get("url"), str)]
        candidates = []
        for s in servers:
            url = s["url"]
            for name, var in (s.get("variables") or {}).items():
                default = var.get("default") if isinstance(var, dict) else None
                if isinstance(default, str):
                    url = url.replace("{" + str(name) + "}", default)
            candidates.append(urljoin(source_url, url) if source_url else url)
        url = next((c for c in candidates if c.startswith("https://")), "")
        if not url:
            raise InvalidInput(
                "the document names no https server: give the address of the API (server) with the import"
            )
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.port not in (None, 443) or parts.username or parts.password:
        raise InvalidInput(f"the API's address must be https on the usual port (not {url[:200]})")
    if not HOST.match(host):
        raise InvalidInput(f"the API's address must name a host (not an IP address): {host[:100]}")
    if parts.query or parts.fragment or any(c in url for c in "{}%<>\"' "):
        raise InvalidInput(f"the API's address must be a plain https address: {url[:200]}")
    return f"https://{host}{parts.path.rstrip('/')}"


def _auth(doc: dict[str, Any], base: str, warnings: list[str]) -> tuple[dict[str, Any], str | None]:
    """The connector's sign-in from the document's security schemes (its first required one), and that scheme's
    name (whose scopes operations ask for)."""
    schemes = ((doc.get("components") or {}).get("securitySchemes")) or {}
    schemes = {k: v for k, v in schemes.items() if isinstance(v, dict)} if isinstance(schemes, dict) else {}
    wanted = [n for req in doc.get("security") or [] if isinstance(req, dict) for n in req]
    order = [n for n in wanted if n in schemes] + [n for n in schemes if n not in wanted]
    for name in order:
        s = schemes[name]
        kind = s.get("type")
        if kind == "http" and str(s.get("scheme", "")).lower() == "bearer":
            return {"type": "api_key", "header": "Authorization", "prefix": "Bearer ", "help": _help(s)}, name
        if kind == "http" and str(s.get("scheme", "")).lower() == "basic":
            return {"type": "basic", "help": _help(s)}, name
        if kind == "apiKey" and s.get("in") in ("header", "query") and isinstance(s.get("name"), str):
            if s["in"] == "header":
                if not _HEADER.match(s["name"]) or s["name"].lower() in ("host", "cookie"):
                    continue
                prefix = "" if s["name"].lower() != "authorization" else "Bearer "
                return {"type": "api_key", "header": s["name"], "prefix": prefix, "help": _help(s)}, name
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", s["name"]):
                warnings.append(f"the key goes in the address (query parameter {s['name']}), where logs may keep it")
                return {"type": "api_key", "query": s["name"], "help": _help(s)}, name
        if kind == "oauth2":
            flow = ((s.get("flows") or {}).get("authorizationCode")) or {}
            authorize, token = flow.get("authorizationUrl"), flow.get("tokenUrl")
            if isinstance(authorize, str) and isinstance(token, str):
                authorize, token = urljoin(base + "/", authorize), urljoin(base + "/", token)
                refresh = flow.get("refreshUrl")
                if isinstance(refresh, str) and urljoin(base + "/", refresh) != token:
                    warnings.append(
                        "the document names a separate refresh address; tokens are renewed at its token address"
                    )
                for u in (authorize, token):
                    if not u.startswith("https://") or any(c in u for c in "{}<>\"' "):
                        raise InvalidInput(f"the sign-in addresses must be plain https addresses (not {u[:200]})")
                issuer = f"https://{urlsplit(authorize).hostname}"
                return {"type": "oauth2", "issuer": issuer, "authorize_url": authorize, "token_url": token,
                        "help": _help(s)}, name  # fmt: skip
        warnings.append(f"the security scheme {str(name)[:60]} ({kind}) is not supported")
    warnings.append("the document names no supported sign-in: people paste a key, sent as Authorization: Bearer <key>")
    return {"type": "api_key", "header": "Authorization", "prefix": "Bearer ", "help": ""}, None


def _help(scheme: dict[str, Any]) -> str:
    text = scheme.get("description")
    return re.sub(r"\s+", " ", text).strip()[:500] if isinstance(text, str) else ""


# --- operations -------------------------------------------------------------------------------------------------------


def _operation(
    refs: _Refs, path: str, method: str, op: dict[str, Any], shared: list[Any], scheme: str | None, taken: set[str]
) -> dict[str, Any]:
    if not _PATH.match(path) or "{{" in path or "{%" in path or "{#" in path:
        raise _Skip("its path has characters a connector does not send")
    params: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in [*shared, *(op.get("parameters") or [])]:  # an operation's own parameter replaces the path's
        p, _ = refs.resolve(raw)
        if (
            isinstance(p, dict)
            and isinstance(p.get("name"), str)
            and p.get("in") in ("path", "query", "header", "cookie")
        ):
            params[(p["in"], p["name"])] = p
    props: dict[str, Any] = {}
    required: list[str] = []
    args_taken: set[str] = set()
    query: dict[str, str] = {}
    headers: dict[str, str] = {}
    renamed: dict[str, str] = {}
    for (where, pname), p in params.items():
        need = bool(p.get("required")) or where == "path"
        if where == "cookie":
            if need:
                raise _Skip(f"it needs the cookie {pname[:60]}")
            continue
        if where == "header" and (not _HEADER.match(pname) or pname.lower() in _FORBIDDEN_HEADERS or not need):
            if need:
                raise _Skip(f"it needs the header {pname[:60]}, which a connector does not set this way")
            continue  # an optional header: left out
        arg = _unique(snake(pname, 60), args_taken)
        schema = refs.schema(p.get("schema") or {})
        if isinstance(p.get("description"), str) and "description" not in schema:
            schema["description"] = re.sub(r"\s+", " ", p["description"]).strip()[:500]
        props[arg] = schema
        if need:
            required.append(arg)
        ref = _ref(arg)
        if where == "path":
            renamed[pname] = arg
        elif where == "query":
            query[pname] = ref
        else:
            headers[pname] = ref
    rendered = path
    for found in _PATH_PARAM.findall(path):
        if found not in renamed:
            raise _Skip(f"its path names {{{found[:60]}}}, which no parameter describes")
        rendered = rendered.replace("{" + found + "}", _ref(renamed[found]))
    if "{" in _PATH_PARAM.sub("", path) or "}" in _PATH_PARAM.sub("", path):
        raise _Skip("its path has a brace that is not a parameter")
    request: dict[str, Any] = {"method": method.upper(), "path": rendered}
    if query:
        request["query"] = query
    if headers:
        request["headers"] = headers
    body, _ = refs.resolve(op.get("requestBody"))
    if isinstance(body, dict) and method != "get":
        content = _obj(body.get("content"))
        kind = next((k for k in content if _media(k) in ("application/json", "application/x-www-form-urlencoded")
                     or _media(k).endswith("+json")), None)  # fmt: skip
        if kind is None:
            if body.get("required"):
                raise _Skip(
                    f"its body is {', '.join(list(content)[:3]) or 'not described'} (only JSON and forms are sent)"
                )
        else:
            media = _obj(content[kind])
            schema = refs.schema(media.get("schema") or {})
            if _media(kind) == "application/x-www-form-urlencoded":
                request["body_type"] = "form"
            if schema.get("type") == "object" and isinstance(schema.get("properties"), dict) and schema["properties"]:
                fields: dict[str, str] = {}
                inner = set(schema.get("required") or [])
                for key, sub in schema["properties"].items():
                    arg = _unique(snake(key, 60) if snake(key, 60) not in args_taken else snake("body_" + key, 60),
                                  args_taken)  # fmt: skip
                    props[arg] = sub
                    fields[key] = _ref(arg)
                    if key in inner and body.get("required"):
                        required.append(arg)
                request["body"] = fields
            else:
                arg = _unique("body", args_taken)
                props[arg] = schema
                request["body"] = _ref(arg)
                if body.get("required"):
                    required.append(arg)
    ident = op.get("operationId")
    base_name = snake(ident) if isinstance(ident, str) and ident.strip() else snake(f"{method}_{path}")
    name = _unique(base_name, taken)
    summary = op.get("summary") if isinstance(op.get("summary"), str) else None
    text = op.get("description") if isinstance(op.get("description"), str) else summary
    action: dict[str, Any] = {
        "name": name,
        "title": re.sub(r"\s+", " ", summary or name.replace("_", " ").capitalize()).strip()[:100],
        "description": re.sub(r"\s+", " ", text or f"{method.upper()} {path}").strip()[:1000],
        "effect": "read" if method == "get" else "write",
        "input_schema": {
            "type": "object",
            "properties": props,
            "required": list(dict.fromkeys(required)),
            "additionalProperties": False,
        },
        "request": request,
    }
    if not action["input_schema"]["required"]:
        del action["input_schema"]["required"]
    scopes = _scopes(op, scheme)
    if scopes:
        action["scopes"] = scopes
    return action


def _scopes(op: dict[str, Any], scheme: str | None) -> list[str]:
    found: list[str] = []
    for req in op.get("security") or []:
        if isinstance(req, dict) and scheme in req and isinstance(req[scheme], list):
            found += [str(s) for s in req[scheme] if isinstance(s, str) and re.fullmatch(r"[\x21-\x7e]{1,200}", s)]
    return list(dict.fromkeys(found))


# what a damaged document (a list where an object belongs, an address no parser reads) fails with somewhere below
_DAMAGED = (AttributeError, KeyError, TypeError, ValueError, IndexError, OverflowError, RecursionError)


def generate(
    doc: dict[str, Any], *, connector_id: str, title: str | None = None, operations: list[str] | None = None,
    server: str | None = None, test: str | None = None, source_url: str | None = None,
) -> Generated:  # fmt: skip
    """A connector manifest (as a dict, already checked) for the operations of `doc` (those named in `operations`,
    by operationId or by the action name made from it; every one without)."""
    try:
        return _generate(doc, connector_id, title, operations, server, test, source_url)
    except DomainError:
        raise
    except _DAMAGED as exc:
        raise InvalidInput(f"the OpenAPI document could not be read ({type(exc).__name__}: {str(exc)[:200]})") from exc


def _generate(
    doc: dict[str, Any], connector_id: str, title: str | None, operations: list[str] | None, server: str | None,
    test: str | None, source_url: str | None,
) -> Generated:  # fmt: skip
    doc = check(doc)
    if not re.fullmatch(ID, connector_id):
        raise InvalidInput("a connector's id is 2 to 41 lower-case letters, digits and _, starting with a letter")
    warnings: list[str] = []
    skipped: list[str] = []
    base = _server(doc, server, source_url)
    auth, scheme = _auth(doc, base, warnings)
    top_scopes = _scopes({"security": doc.get("security")}, scheme)
    wanted = {snake(o) for o in operations} if operations else None
    actions: list[dict[str, Any]] = []
    taken: set[str] = set()
    cut: list[str] = []
    matched: set[str] = set()
    for path, item in doc["paths"].items():
        if not isinstance(item, dict) or not isinstance(path, str):
            continue
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            label = f"{method.upper()} {path[:150]}"
            ident = op.get("operationId")
            key = snake(ident) if isinstance(ident, str) and ident.strip() else snake(f"{method}_{path}")
            if wanted is not None and key not in wanted:
                continue
            matched.add(key)
            if op.get("deprecated") is True and wanted is None:
                skipped.append(f"{label}: deprecated")
                continue
            refs = _Refs(doc)
            try:
                action = _operation(refs, path, method, op, list(item.get("parameters") or []), scheme, taken)
            except _Skip as why:
                skipped.append(f"{label}: {why}")
                continue
            if refs.cut:
                cut.append(action["name"])
            if "scopes" not in action and top_scopes and op.get("security") is None:
                action["scopes"] = top_scopes
            actions.append(action)
    if wanted is not None and wanted - matched:
        warnings.append(f"no operation is named {', '.join(sorted(wanted - matched)[:10])}")
    if not actions:
        raise InvalidInput(
            "no operation of the document could become an action" + (f": {skipped[0]}" if skipped else "")
        )
    if len(actions) > MAX_ACTIONS:
        raise InvalidInput(
            f"the document has {len(actions)} operations; a connector takes at most {MAX_ACTIONS}: name the ones to "
            "keep (operations)"
        )
    if cut:
        warnings.append(
            f"large or deeply nested inputs were simplified (accept anything below a point): {', '.join(cut[:10])}"
        )
    test_name = _test(actions, test)
    info = _obj(doc.get("info"))
    name = title or _text(info.get("title")) or connector_id
    about = re.sub(r"\s+", " ", _text(info.get("description"))).strip()
    docs = _text(_obj(doc.get("externalDocs")).get("url"))
    version = _text(info.get("version")) or "1.0.0"
    host = urlsplit(base).hostname or ""
    if auth["type"] == "oauth2":
        auth["scopes"] = top_scopes
    else:  # scopes are OAuth's: a key or a password has none
        for a in actions:
            a.pop("scopes", None)
    manifest: dict[str, Any] = {
        "id": connector_id, "title": re.sub(r"\s+", " ", name).strip()[:100],
        "description": (about[:300] or f"Made from the OpenAPI document of {name[:100]}."),
        "category": "Custom", "icon": "plug", "version": version[:40], "auth": auth, "base_url": base,
        "allowed_hosts": [host], "test": test_name, "actions": actions,
    }  # fmt: skip
    if docs.startswith("https://") and len(docs) < 500:
        manifest["docs"] = docs
    parse(manifest)  # whatever came out is a manifest every other check accepts
    return Generated(manifest, warnings, skipped)


def _test(actions: list[dict[str, Any]], chosen: str | None) -> str:
    """The read action that checks a connection: the one named, or the first read that needs no input."""
    if chosen:
        name = snake(chosen)
        found = next((a for a in actions if a["name"] == name), None)
        if found is None or found["effect"] != "read":
            raise InvalidInput(f"'{chosen[:100]}' is not one of the connector's read actions (GET operations)")
        if found["input_schema"].get("required"):
            raise InvalidInput(f"'{chosen[:100]}' needs inputs: the connection check runs with none")
        return name
    for a in actions:
        if a["effect"] == "read" and not a["input_schema"].get("required"):
            return a["name"]
    raise InvalidInput(
        "a connector checks its connection with a GET operation that needs no input, and this document (or the "
        "operations kept) has none: keep one (operations) and name it (test)"
    )
