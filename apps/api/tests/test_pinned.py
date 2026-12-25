"""S-5: in the hosted edition, model and MCP clients reach public addresses only, checked when they connect, so a
DNS answer that changes between a check and the connection (rebinding) cannot reach the cloud metadata service."""

from __future__ import annotations

import asyncio
import socket

import pytest

from agentcanvas.adapters.langchain import pinned


def _answers(monkeypatch, ip: str) -> list[str]:
    asked: list[str] = []

    async def getaddrinfo(host, port, *a, **k):
        asked.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", getaddrinfo)
    return asked


@pytest.mark.parametrize("make", ["model", "mcp"])
async def test_a_name_resolving_to_an_internal_address_is_refused_when_connecting(monkeypatch, make):
    _answers(monkeypatch, "169.254.169.254")
    client = pinned.public_async_client() if make == "model" else pinned.public_mcp_client_factory()
    async with client:
        with pytest.raises(Exception, match="private or internal address"):
            await client.get("http://rebinding.example/latest/meta-data/")


async def test_the_connection_goes_to_the_address_that_was_checked(monkeypatch):
    asked = _answers(monkeypatch, "93.184.215.14")
    connected: list[str] = []
    backend = pinned._backend(__import__("httpcore"))

    async def connect_tcp(host, port, **kw):
        connected.append(host)
        raise OSError("stop here")

    monkeypatch.setattr(backend.inner, "connect_tcp", connect_tcp)
    with pytest.raises(OSError, match="stop here"):
        await backend.connect_tcp("api.example.com", 443)
    assert asked == ["api.example.com"] and connected == ["93.184.215.14"]  # by address: no second lookup


def test_the_hosted_edition_wires_them_in():
    from agentcanvas.adapters.langchain.nodes import Resources, mcp_target

    transport = mcp_target({"url": "https://mcp.example.com/mcp"}, public_only=True)
    assert transport.httpx_client_factory is pinned.public_mcp_client_factory
    res = Resources(secrets={"OPENAI_COMPATIBLE_API_KEY": "k" * 8})
    res.public_only = True
    model = res.model("m", {"model": "openai_compatible:x", "base_url": "https://llm.example.com/v1",
                            "api_key": {"$secret": "OPENAI_COMPATIBLE_API_KEY"}})  # fmt: skip
    inner = model
    while hasattr(inner, "model") and not hasattr(inner, "async_client"):  # the gateway wraps the client
        inner = inner.model
    backend = inner.http_async_client._transport._pool._network_backend
    assert type(backend).__name__ == "PublicOnly"


def test_the_mcp_client_may_ask_for_redirects_and_does_not_get_them():
    """The MCP client calls its factory with `follow_redirects=True`, which the hosted factory did not accept."""
    client = pinned.public_mcp_client_factory(headers={"X": "y"}, auth=None, follow_redirects=True)
    assert client.follow_redirects is False and client.headers["X"] == "y"


def test_the_trace_exporters_session_connects_to_public_addresses_only(monkeypatch):
    """The OpenTelemetry exporter uses requests: its session checks each connection, a redirect's too, and connects to
    the address it checked (no second lookup)."""
    import requests
    import urllib3.connection

    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254" if host == "rebinding.example"
                                                     else "93.184.215.14", port))])  # fmt: skip
    connected: list[tuple[str, int]] = []

    def create_connection(address, *a, **k):
        connected.append(address)
        raise OSError("stop here")

    monkeypatch.setattr(urllib3.connection.connection, "create_connection", create_connection)
    session = pinned.public_requests_session()
    for url in ("http://rebinding.example/v1/traces", "http://127.0.0.1:9/v1/traces", "https://[::1]/v1/traces"):
        with pytest.raises(requests.ConnectionError, match="private or internal address"):
            session.post(url, data=b"x", timeout=2)
    assert connected == []
    with pytest.raises(requests.ConnectionError, match="stop here"):
        session.post("https://collector.example.com/v1/traces", data=b"x", timeout=2)
    assert connected == [("93.184.215.14", 443)]


# ------------------------------------------------------------------ M2/M3: the other editions ----
@pytest.fixture
def local_server():
    """An HTTP server on 127.0.0.1 (a model server on the company's network or the host): `/models` answers, `/hop`
    redirects to the cloud metadata address."""
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/hop":
                self.send_response(302)
                self.send_header("location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"data": [{"id": "local-model"}]}')

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.mark.parametrize("make", ["model", "mcp"])
async def test_elsewhere_a_private_address_works_and_a_metadata_one_never(local_server, make):
    """M2: the dev edition (compose.prod and Helm's default) connected anywhere; a local model server must keep
    working (http://host.docker.internal:2001), the metadata address and redirects to it must not."""
    client = pinned.no_metadata_async_client() if make == "model" else pinned.no_metadata_mcp_client_factory()
    async with client:
        assert (await client.get(f"{local_server}/models")).json()["data"][0]["id"] == "local-model"
        for url in ("http://169.254.169.254/latest/meta-data/", "http://[fe80::1]/", "http://100.100.100.200/",
                    f"{local_server}/hop"):  # fmt: skip
            with pytest.raises(Exception, match="link-local or cloud metadata address; refused") as caught:
                await client.get(url, follow_redirects=True)
            assert "(" not in str(caught.value)  # the address a name resolved to is not repeated


async def test_elsewhere_a_name_resolving_to_the_metadata_address_is_refused_when_connecting(monkeypatch):
    _answers(monkeypatch, "169.254.169.254")
    async with pinned.no_metadata_async_client() as client:
        with pytest.raises(Exception, match=r"'rebinding\.example' is a link-local or cloud metadata address"):
            await client.get("http://rebinding.example/latest/meta-data/")


def test_elsewhere_the_operators_proxy_is_kept_and_its_address_checked(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.corp.example:3128")
    monkeypatch.setenv("NO_PROXY", "models.internal")
    client = pinned.no_metadata_async_client()
    proxied = client._transport_for_url(__import__("httpx").URL("https://api.example.com/v1"))
    assert proxied is not client._transport and proxied._pool._network_backend.private
    assert client._transport_for_url(__import__("httpx").URL("https://models.internal/v1")) is client._transport
    hosted = pinned.public_async_client()  # the hosted edition: no proxy, the address connected to is checked
    assert hosted._transport_for_url(__import__("httpx").URL("https://api.example.com/v1")) is hosted._transport


def test_the_server_wires_them_in_elsewhere_too():
    from agentcanvas.adapters.langchain.nodes import Resources, knowledge_embedder, mcp_target

    transport = mcp_target({"url": "http://10.0.0.5/mcp"}, guard_metadata=True)
    assert transport.httpx_client_factory is pinned.no_metadata_mcp_client_factory
    assert mcp_target({"url": "http://10.0.0.5/mcp"}).httpx_client_factory is None  # exports: as before
    res = Resources(secrets={})
    res.guard_metadata = True
    model = res.model("m", {"model": "openai_compatible:x", "base_url": "http://host.docker.internal:2001/v1"})
    inner = model
    while hasattr(inner, "model") and not hasattr(inner, "async_client"):
        inner = inner.model
    assert inner.http_async_client._transport._pool._network_backend.private
    ollama = res.model("o", {"model": "ollama:llama3.3", "base_url": "http://192.168.1.20:11434"})
    while hasattr(ollama, "model") and not hasattr(ollama, "async_client_kwargs"):
        ollama = ollama.model
    assert ollama.async_client_kwargs["transport"]._pool._network_backend.private
    for config in ({"model": "ollama:llama3.3", "base_url": "http://169.254.169.254:11434"},
                   {"model": "anthropic:claude-haiku-5-5", "base_url": "http://metadata.google.internal/",
                    "api_key": "k"},
                   {"model": "anthropic:claude-haiku-5-5", "anthropic_api_url": "http://[fd00:ec2::254]/",
                    "api_key": "k"}):  # fmt: skip
        with pytest.raises(ValueError, match="link-local or cloud metadata address; refused"):
            res.model("x", config)
    with pytest.raises(ValueError, match="link-local or cloud metadata"):
        knowledge_embedder({"model": "ollama:nomic-embed-text", "base_url": "http://169.254.169.254"}, {},
                           guard_metadata=True)  # fmt: skip


async def test_the_servers_outgoing_clients_refuse_the_metadata_address_elsewhere():
    """M3: run callbacks, OAuth discovery, deployments' token issuers and trace export used a plain client. Run
    callbacks, event webhooks and run messages now share the outbox's client; later services build their own."""
    from agentcanvas.services import (
        audit_sink,
        callbacks,
        deployment_oauth,
        knowledge_rerank,
        mcp_registry,
        oauth,
        outbox,
        packs,
        trace_export,
        workload_identity,
    )

    assert callbacks.client_factory is outbox.default_client
    factories = {
        "outbox": outbox.default_client, "oauth": oauth._default_client,
        "deployment_oauth": deployment_oauth._default_client, "workload_identity": workload_identity._default_client,
        "mcp_registry": mcp_registry._default_client, "packs": packs._default_client,
        "knowledge_rerank": knowledge_rerank.client, "audit_sink": lambda _: audit_sink.http_client(),
    }  # fmt: skip
    for name, factory in factories.items():
        client = factory(False)
        async with client:
            assert client._transport._pool._network_backend.private, name
            with pytest.raises(Exception, match="link-local or cloud metadata"):
                await client.get("http://169.254.169.254/latest/meta-data/")
    import requests

    session = trace_export._session(False)
    with pytest.raises(requests.ConnectionError, match="link-local or cloud metadata"):
        session.post("http://169.254.169.254/v1/traces", data=b"x", timeout=2)
