"""Tools designed on AgentCanvas, as plain Python functions any agent framework can use.

Shipped with every single-agent export (S21). A function's name, docstring and type hints tell the model what the tool
does; `agent_tools.py` lists the agent's tools. Web API tools only reach their allowed domains, MCP tools are asked
from their server when the agent starts, and tools marked for approval ask on the terminal before they run.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import typing
from collections.abc import Callable
from typing import Any, Literal
from urllib.parse import quote, urlsplit

_TYPES: dict[str, Any] = {"string": str, "integer": int, "number": float, "boolean": bool}


def _type(prop: Any) -> Any:
    if not isinstance(prop, dict):
        return Any
    if prop.get("enum") and all(isinstance(v, str) for v in prop["enum"]):
        return Literal[tuple(prop["enum"])]  # type: ignore[valid-type]
    t = prop.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), None)
    if t in _TYPES:
        return _TYPES[t]
    if t == "array":
        return list[_type(prop.get("items") or {})]  # type: ignore[misc]
    if t == "object":
        return dict[str, Any]
    return Any


def function(name: str, description: str, schema: dict[str, Any] | None, call: Callable[[dict], Any]) -> Callable:
    """An async function called `name` whose keyword arguments follow the JSON Schema `schema`."""
    schema = schema or {}
    props: dict[str, Any] = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    params, notes = [], []
    for arg in sorted(props, key=lambda a: a not in required):
        hint = _type(props[arg])
        if arg in required:
            params.append(inspect.Parameter(arg, inspect.Parameter.KEYWORD_ONLY, annotation=hint))
        else:
            params.append(inspect.Parameter(arg, inspect.Parameter.KEYWORD_ONLY, annotation=hint | None, default=None))
        if props[arg].get("description"):
            notes.append(f"    {arg}: {props[arg]['description']}")

    async def fn(**kwargs: Any) -> str:
        out = call({k: v for k, v in kwargs.items() if v is not None or k in required})
        if inspect.isawaitable(out):
            out = await out
        return out if isinstance(out, str) else json.dumps(out, default=str)

    fn.__name__ = fn.__qualname__ = re.sub(r"\W", "_", name)
    fn.__doc__ = description + ("\n\nArgs:\n" + "\n".join(notes) if notes else "")
    fn.__signature__ = inspect.Signature(params, return_annotation=str)  # type: ignore[attr-defined]
    fn.__annotations__ = {p.name: p.annotation for p in params} | {"return": str}
    return fn


def secret(value: Any) -> str:
    """A header value, or the environment variable a `{"$secret": NAME}` reference names."""
    if isinstance(value, dict) and "$secret" in value:
        name = value["$secret"]
        if name not in os.environ:
            raise RuntimeError(f"set the environment variable {name} (see .env.example)")
        return os.environ[name]
    return str(value)


def _allowed(host: str, domains: list[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d.lower() or host.endswith("." + d.lower()) for d in domains)


_METADATA = ("fd00:ec2::254", "100.100.100.200")  # cloud metadata addresses that are not link-local


def _refusal(address: str, allow_private: bool) -> str | None:
    """Why an address may not be called (as the canvas refuses it), or None. An IPv6 form of an IPv4 address
    (mapped, NAT64, 6to4, Teredo) counts as that address too."""
    import ipaddress

    ip = ipaddress.ip_address(address.split("%", 1)[0])
    seen = [ip]
    if isinstance(ip, ipaddress.IPv6Address):
        nat64 = ip in ipaddress.ip_network("64:ff9b::/96") or ip in ipaddress.ip_network("64:ff9b:1::/48")
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        inner = inner or (ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF) if nat64 else None)
        seen += [inner] if inner else []
    for a in seen:
        if a.is_link_local or a.is_unspecified or str(a) in _METADATA:
            return "a link-local or cloud metadata address"
        if not allow_private and (not a.is_global or a.is_multicast):
            return "a private or local address"
    return None


async def _address(host: str, port: int, allow_private: bool) -> str:
    """The address to connect to: `host` resolved once, every answer checked, the first one used (of a name
    with IPv6 and IPv4 addresses the first that answers). The request then goes to that address, so a second lookup
    cannot answer another one (DNS rebinding)."""
    import socket

    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    answers = [str(info[4][0]) for info in infos]
    if not answers:
        raise OSError(f"'{host}' does not resolve")
    for a in answers:
        if why := _refusal(a, allow_private):
            raise PermissionError(f"'{host}' is {why}")
    first = {":" in a: a for a in reversed(answers)}  # the first of each family
    for a in sorted(first.values(), key=answers.index) if len(first) > 1 else ():
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(a, port), 2)
        except OSError:  # this family is not reachable from here
            continue
        writer.close()
        return a
    return answers[0]


def http_tool(name: str, config: dict[str, Any]) -> Callable:
    """A web API tool: the URL may use the tool's arguments as {{ args.name }}; other hosts are refused."""
    import httpx

    method = str(config.get("method", "GET")).upper()
    send = config.get("send_args", "auto")
    if send == "auto":
        send = "none" if method in ("GET", "DELETE") else "json"
    limit = int(config.get("max_response_chars", 20_000))

    async def call(args: dict[str, Any]) -> str:
        url = re.sub(r"{{\s*args\.(\w+)\s*}}", lambda m: quote(str(args.get(m.group(1), "")), safe=""), config["url"])
        host = urlsplit(url).hostname or ""
        if not _allowed(host, list(config.get("allowed_domains") or [])):
            return f"Error: '{host}' is not an allowed domain for {name}"
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return f"Error: {name} calls http(s) addresses only"
        port = parts.port or (443 if parts.scheme == "https" else 80)
        try:
            ip = await _address(host, port, bool(config.get("allow_private_network")))
        except PermissionError as exc:
            return f"Error: {exc}; {name} may not call it"
        except OSError:
            return f"Error: cannot resolve '{host}'"
        headers = {
            "Host": parts.netloc.rsplit("@", 1)[-1],
            **{k: secret(v) for k, v in (config.get("headers") or {}).items()},
        }
        pinned = parts._replace(netloc=f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}").geturl()
        async with httpx.AsyncClient(timeout=float(config.get("timeout", 30))) as client:  # no redirects followed
            r = await client.request(
                method,
                pinned,
                headers=headers,
                params=args if send == "query" else None,
                json=args if send == "json" else None,
                extensions={"sni_hostname": host},
            )  # TLS still checks the certificate against the name
        if r.status_code >= 400:
            return f"Error: HTTP {r.status_code}: {r.text[:500]}"
        return r.text[:limit]

    return function(name, config.get("description") or name, config.get("args_schema"), call)


async def mcp_tools(url: str, headers: dict[str, Any] | None = None, only: list[str] | None = None) -> list[Callable]:
    """The tools of an MCP server (streamable HTTP), each opening a short session when it is called."""
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    sent = {k: secret(v) for k, v in (headers or {}).items()}

    def client() -> Client:
        return Client(StreamableHttpTransport(url, headers=sent or None))

    async with client() as c:
        listed = await c.list_tools()
    found = []
    for t in listed:
        if only and t.name not in only:
            continue

        async def call(args: dict[str, Any], tool: str = t.name) -> str:
            async with client() as c:
                result = await c.call_tool(tool, args, raise_on_error=False)
            text = "\n".join(getattr(part, "text", "") for part in result.content)
            failed = getattr(result, "is_error", None) or getattr(result, "isError", False)
            return f"Error: {text}" if failed else text

        schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None)  # mcp 2 / mcp 1
        found.append(function(t.name, t.description or t.name, schema, call))
    return found


def approval(fn: Callable) -> Callable:
    """`fn`, asking on the terminal before each call (as the canvas would ask in its inbox)."""

    async def ask(args: dict[str, Any]) -> Any:
        question = f"Allow {fn.__name__}({json.dumps(args)})? [y/N] "
        answer = await asyncio.to_thread(input, question)
        if answer.strip().lower() not in ("y", "yes"):
            return "A person rejected this tool call. Do not try it again."
        out = fn(**args)
        return await out if inspect.isawaitable(out) else out

    wrapped = function(fn.__name__, fn.__doc__ or fn.__name__, None, ask)
    wrapped.__signature__ = inspect.signature(fn, eval_str=True)  # type: ignore[attr-defined]
    wrapped.__annotations__ = typing.get_type_hints(fn)
    return wrapped
