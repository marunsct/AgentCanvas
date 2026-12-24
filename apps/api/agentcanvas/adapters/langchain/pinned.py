"""HTTP clients that reach public addresses only, checked at the moment they connect (the hosted edition, S-5), or
any address but a link-local or cloud metadata one (the other editions, M2: a model on the company's network or the
host, http://host.docker.internal:2001, keeps working; 169.254.169.254 hands out the node's cloud credentials).

Checking a host name and then letting the client resolve it again leaves a gap: a DNS server can answer a public
address to the check and the cloud metadata address (or the cluster's) to the connection ("DNS rebinding"). The
network backend here resolves the name itself, refuses it if any answer is not a global address, and connects to the
address it checked. TLS still verifies the certificate against the name. It plugs into httpx (model clients) and
httpx2 (the MCP client) through their connection pools' `network_backend`, and into requests (the OpenTelemetry trace
exporter) through urllib3's connection class. Every connection is checked, a redirect's included.

The hosted edition's clients ignore proxy variables (the proxy would be the address connected to). The others keep
the operator's proxies: the proxy's own address is what is checked, and the proxy decides where it connects.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any

from agentcanvas.security.addresses import is_metadata, is_public


class RefusedAddress(OSError):
    """The host resolves to a private, loopback, link-local (cloud metadata), reserved or multicast address (or, where
    private addresses are allowed, to a link-local or metadata one)."""


def _literal(host: str) -> list[str] | None:
    try:
        return [str(ipaddress.ip_address(host.strip("[]")))]
    except ValueError:
        return None


async def public_address(host: str, port: int, private: bool = False) -> str:
    """The address to connect to for `host`: every answer checked, the first used. `private`: private addresses
    are allowed too, link-local and metadata ones never."""
    answers = _literal(host)
    if answers is None:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        answers = [str(info[4][0]) for info in infos]
    return _checked(host, answers, private)


def public_address_sync(host: str, port: int, private: bool = False) -> str:
    """`public_address` for blocking clients (requests, in a worker thread)."""
    answers = _literal(host)
    if answers is None:
        answers = [str(info[4][0]) for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    return _checked(host, answers, private)


def _checked(host: str, answers: list[str], private: bool = False) -> str:
    for a in answers:
        if private and is_metadata(a):  # the address is not repeated: the caller learns no more than the refusal
            raise RefusedAddress(f"'{host}' is a link-local or cloud metadata address; refused")
        if not private and not is_public(a):  # NAT64 and other IPv6 forms of a private IPv4 address too (RT-15)
            raise RefusedAddress(f"'{host}' resolves to a private or internal address ({a}); refused")
    if not answers:
        raise RefusedAddress(f"'{host}' does not resolve")
    return answers[0]


def _backend(core: Any, private: bool = False) -> Any:
    class PublicOnly(core.AsyncNetworkBackend):
        def __init__(self) -> None:
            self.inner = core.AnyIOBackend()
            self.private = private  # private addresses allowed (never a metadata one)

        async def connect_tcp(
            self, host: str, port: int, timeout: float | None = None, local_address: str | None = None,
            socket_options: Any = None,
        ) -> Any:  # fmt: skip
            ip = await public_address(host, port, private)
            return await self.inner.connect_tcp(ip, port, timeout=timeout, local_address=local_address,
                                                socket_options=socket_options)  # fmt: skip

        async def connect_unix_socket(self, path: str, timeout: float | None = None, socket_options: Any = None) -> Any:
            raise RefusedAddress("unix sockets are not reachable from here")

        async def sleep(self, seconds: float) -> None:
            await self.inner.sleep(seconds)

    return PublicOnly()


def _transport(httpx_module: Any, core: Any, private: bool = False, verify: Any = True) -> Any:
    """`verify`: an `ssl.SSLContext` of the caller's (a server's own CA, e.g. VAULT_CACERT) or True."""
    transport = httpx_module.AsyncHTTPTransport(verify=verify)
    ssl_context = getattr(transport._pool, "_ssl_context", None)  # keep the transport's certificate checks
    transport._pool = core.AsyncConnectionPool(ssl_context=ssl_context, network_backend=_backend(core, private))
    return transport


def _proxies(httpx_module: Any, core: Any) -> dict[str, Any]:
    """The operator's proxy variables as an httpx client's mounts (which a client given its own transport does not
    read itself), each proxy connected to through the checked backend; hosts NO_PROXY names go direct."""
    try:
        found = httpx_module._utils.get_environment_proxies()
    except AttributeError:  # pragma: no cover - a release without it: no proxies, as the hosted edition
        return {}
    mounts: dict[str, Any] = {}
    for pattern, proxy in found.items():
        if proxy is None:
            mounts[pattern] = None  # the client's own (checked) transport
            continue
        transport = httpx_module.AsyncHTTPTransport(proxy=proxy)
        transport._pool._network_backend = _backend(core, True)
        mounts[pattern] = transport
    return mounts


def _client(httpx_module: Any, core: Any, private: bool, **kwargs: Any) -> Any:
    mounts = _proxies(httpx_module, core) if private else {}
    return httpx_module.AsyncClient(transport=_transport(httpx_module, core, private), mounts=mounts, **kwargs)


def public_async_client(**kwargs: Any) -> Any:
    """An `httpx.AsyncClient` (OpenAI-compatible model clients) that connects to public addresses only."""
    import httpcore
    import httpx

    return _client(httpx, httpcore, False, **kwargs)


def no_metadata_async_client(**kwargs: Any) -> Any:
    """An `httpx.AsyncClient` that connects to any address but a link-local or cloud metadata one (M2)."""
    import httpcore
    import httpx

    return _client(httpx, httpcore, True, **kwargs)


def no_metadata_transport() -> Any:
    """`no_metadata_async_client`'s transport, for a client made by a library (Ollama's), without proxies."""
    import httpcore
    import httpx

    return _transport(httpx, httpcore, True)


def public_transport() -> Any:
    """`public_async_client`'s transport (public addresses only), for a client made elsewhere (an S3 bucket's)."""
    import httpcore
    import httpx

    return _transport(httpx, httpcore, False)


def public_mcp_client_factory(
    headers: dict[str, str] | None = None, timeout: Any = None, auth: Any = None, **_asked: Any
) -> Any:
    """The MCP client's `httpx_client_factory`, connecting to public addresses only. It asks for `follow_redirects=True`
    among other things; a redirect could lead anywhere, so none is followed whatever it asks."""
    import httpcore2
    import httpx2

    timeout = timeout or httpx2.Timeout(30.0, read=300.0)  # the MCP client's own defaults (long-lived streams)
    return httpx2.AsyncClient(headers=headers, timeout=timeout, auth=auth, follow_redirects=False,
                              transport=_transport(httpx2, httpcore2))  # fmt: skip


def no_metadata_mcp_client_factory(
    headers: dict[str, str] | None = None, timeout: Any = None, auth: Any = None, **_asked: Any
) -> Any:
    """The MCP client's `httpx_client_factory` where private addresses are allowed: never a link-local or metadata
    one. Redirects are followed, as the MCP client asks: every connection, a redirect's too, is checked."""
    import httpcore2
    import httpx2

    timeout = timeout or httpx2.Timeout(30.0, read=300.0)
    return _client(httpx2, httpcore2, True, headers=headers, timeout=timeout, auth=auth, follow_redirects=True)


def public_requests_session(private: bool = False) -> Any:
    """A `requests.Session` (the OpenTelemetry trace exporter's) that connects to public addresses only (`private`:
    to any but a link-local or metadata one). Every new connection, a redirect's too, is checked and made to the
    address checked; the Host header and TLS keep the name. Proxy variables are ignored for public addresses only
    (the proxy would be the address connected to); with `private` the operator's proxy is used as before."""
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.connection import HTTPConnection, HTTPSConnection
    from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
    from urllib3.exceptions import NewConnectionError

    def pinned(conn: Any, connect: Any) -> Any:
        name = conn._dns_host
        try:
            ip = public_address_sync(name, conn.port, private)
        except OSError as exc:
            raise NewConnectionError(conn, str(exc)) from exc
        conn._dns_host = ip  # only for opening the socket: the request and TLS are made with the name
        try:
            return connect()
        finally:
            conn._dns_host = name

    class PinnedHTTP(HTTPConnection):
        def _new_conn(self) -> Any:
            return pinned(self, super()._new_conn)

    class PinnedHTTPS(HTTPSConnection):
        def _new_conn(self) -> Any:
            return pinned(self, super()._new_conn)

    class HTTPPool(HTTPConnectionPool):
        ConnectionCls = PinnedHTTP  # pyright: ignore[reportAssignmentType] - its stubs refuse urllib3's own class too

    class HTTPSPool(HTTPSConnectionPool):
        ConnectionCls = PinnedHTTPS  # pyright: ignore[reportAssignmentType]

    class PublicOnly(HTTPAdapter):
        def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
            super().init_poolmanager(*args, **kwargs)
            self.poolmanager.pool_classes_by_scheme = {"http": HTTPPool, "https": HTTPSPool}

    session = requests.Session()
    session.trust_env = private
    session.mount("http://", PublicOnly())
    session.mount("https://", PublicOnly())
    return session
