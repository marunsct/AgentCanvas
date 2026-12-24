"""A name with an IPv6 and an IPv4 address of which only one is reachable from here (Docker Desktop's
host.docker.internal, a server without an IPv6 route): every client that connects to an address it checked first tries
the others too, as a client given the name would. Each address is still checked, and one refused address refuses all."""

from __future__ import annotations

import asyncio
import http.server
import socket
import threading

import pytest

from agentcanvas.adapters.langchain import nodes, pinned
from agentcanvas.security import addresses

DEAD = "::1"  # the server below listens on 127.0.0.1 only, so its port refuses here


@pytest.fixture
def server():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "text/plain")
            self.end_headers()
            self.wfile.write(self.headers["Host"].encode())

        do_POST = do_GET

        def log_message(self, *a):
            pass

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()


def _infos(port, *ips):
    return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]


@pytest.fixture
def dns(monkeypatch):
    """box.example answers `answers`, in the resolver's order."""
    answers = [DEAD, "127.0.0.1"]

    async def getaddrinfo(host, port, *a, **k):
        return _infos(port, *(answers if host == "box.example" else [host]))

    monkeypatch.setattr(asyncio.base_events.BaseEventLoop, "getaddrinfo", lambda self, h, p, *a, **k: getaddrinfo(h, p))
    system = socket.getaddrinfo
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda h, p, *a, **k: _infos(p, *answers) if h == "box.example" else system(h, p, *a, **k),
    )  # fmt: skip
    return answers


async def test_model_and_connector_clients_reach_the_address_that_answers(dns, server):
    async with pinned.no_metadata_async_client(timeout=5) as client:
        r = await client.get(f"http://box.example:{server.server_port}/v1/models")
    assert r.status_code == 200 and r.text == f"box.example:{server.server_port}"


async def test_mcp_clients_reach_the_address_that_answers(dns, server):
    async with pinned.no_metadata_mcp_client_factory() as client:
        assert (await client.get(f"http://box.example:{server.server_port}/")).status_code == 200


def test_the_trace_exporter_reaches_the_address_that_answers(dns, server):
    r = pinned.public_requests_session(private=True).post(f"http://box.example:{server.server_port}/", timeout=5)
    assert r.status_code == 200 and r.text == f"box.example:{server.server_port}"


async def test_web_request_steps_and_tools_reach_the_address_that_answers(dns, server):
    answer = await nodes.http_request(
        "GET", f"http://box.example:{server.server_port}/", allowed=["box.example"], who="t", private_ok=True
    )
    assert answer.status_code == 200


async def test_notices_and_event_webhooks_reach_the_address_that_answers(dns, server):
    from agentcanvas.services import notifier

    await notifier.post(f"http://box.example:{server.server_port}/", b"{}", {}, allow_private=True)


async def test_mail_servers_and_the_audit_receiver_get_the_address_that_answers(dns, server):
    from agentcanvas.adapters.langchain import actions
    from agentcanvas.services import audit_sink

    got = await actions.smtp_address("box.example", server.server_port, trusted=False, public_only=False)
    assert got == "127.0.0.1"
    _, writer = await audit_sink._open("box.example", server.server_port, None, None)
    writer.close()


async def test_an_exported_web_tool_reaches_the_address_that_answers(dns, server):
    from agentcanvas.designs.kit import canvas_tools

    tool = canvas_tools.http_tool("t", {"url": f"http://box.example:{server.server_port}/",
                                        "allowed_domains": ["box.example"], "allow_private_network": True})  # fmt: skip
    assert await tool(args={}) == f"box.example:{server.server_port}"


async def test_a_knowledge_page_reaches_the_address_that_answers(dns, server, monkeypatch):
    from agentcanvas.services import knowledge

    monkeypatch.setattr(knowledge, "is_public", lambda a: True)
    assert (await knowledge._get(f"http://box.example:{server.server_port}/"))[3].startswith(b"box.example")


async def test_one_refused_address_still_refuses_the_name(dns, server):
    """The checks do not loosen: a metadata address among the answers refuses the name, whatever else it has."""
    dns[:] = ["127.0.0.1", "169.254.169.254"]
    async with pinned.no_metadata_async_client(timeout=5) as client:
        with pytest.raises(Exception, match="metadata"):
            await client.get(f"http://box.example:{server.server_port}/")
    with pytest.raises(Exception, match="metadata"):
        await nodes._connect_address("box.example", server.server_port, private_ok=True)


async def test_when_no_address_answers_the_error_is_the_connection_s(dns, server):
    import httpx

    server.shutdown()
    server.server_close()
    async with pinned.no_metadata_async_client(timeout=5) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get(f"http://box.example:{server.server_port}/")


async def test_an_address_that_never_answers_gives_way_within_the_timeout(monkeypatch):
    tried: list[tuple[str, float]] = []
    backend = pinned._backend(__import__("httpcore"), private=True)

    async def connect_tcp(ip, port, timeout=None, **kw):
        tried.append((ip, timeout))
        if len(tried) == 1:
            raise __import__("httpcore").ConnectTimeout("silent")
        return "stream"

    async def answers(host, port, private=False):
        return ["fd00::1", "10.0.0.5"]

    monkeypatch.setattr(backend.inner, "connect_tcp", connect_tcp)
    monkeypatch.setattr(pinned, "public_addresses", answers)
    assert await backend.connect_tcp("box.example", 443, timeout=30.0) == "stream"
    assert [ip for ip, _ in tried] == ["fd00::1", "10.0.0.5"]
    assert tried[0][1] == addresses.TRY_S and 25 < tried[1][1] <= 30  # the rest of the time is the last one's


def test_the_order_keeps_the_resolvers_and_takes_the_families_in_turn():
    v6 = [f"2001:db8::{n}" for n in range(1, 7)]
    assert addresses.in_turn([*v6, "192.0.2.1", v6[0]]) == [v6[0], "192.0.2.1", v6[1], v6[2]]
    assert addresses.in_turn(["192.0.2.1", "192.0.2.1"]) == ["192.0.2.1"]


async def test_a_name_with_one_kind_of_address_is_not_probed(monkeypatch):
    async def refuse(*a, **k):
        raise AssertionError("no extra connection")

    monkeypatch.setattr(asyncio, "open_connection", refuse)
    assert await addresses.answering(["192.0.2.1", "192.0.2.2"], 443) == "192.0.2.1"
