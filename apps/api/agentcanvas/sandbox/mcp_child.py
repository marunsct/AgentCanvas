"""Starts one local (stdio) MCP server inside the sandbox and gets out of its way.

Standard library only (it runs inside the connector image and in the sandbox service):

    AC_EGRESS_UPSTREAM=http://user:password@egress:3128  python -I mcp_child.py npx -y @playwright/mcp@0.0.83

The server's stdin and stdout are this process's, so the MCP messages pass straight through. Without
`AC_EGRESS_UPSTREAM` the server gets no proxy (and the sandbox has no network). With it, the server gets a relay on
127.0.0.1 as its HTTP(S) proxy, which adds the signed credential to every request on its way to the egress proxy:
browsers (Chromium reads the proxy from the environment but sends no credential in it) and Node.js reach the hosts
of the project's egress list like any client, and the credential never enters the server's environment.

`npx <package>@<version>` starts the copy the image installed under `AC_MCP_SERVERS` (the browser image's
/opt/mcp-servers), when that exact version is there: npx would otherwise want the registry and a writable cache.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import signal
import subprocess
import sys
import threading
from urllib.parse import unquote, urlsplit

HEAD_LIMIT = 16 * 1024
NPX_FLAGS = ("-y", "--yes", "-q", "--quiet")
PACKAGE = re.compile(r"^(@[a-z0-9][\w.-]*/)?[a-z0-9][\w.-]*$")


def installed(argv: list[str], servers: str) -> list[str]:
    """`npx [-y] <package>@<version> args...` as `node <its program> args...` when `servers` has that version
    installed (node_modules/<package>), else `argv` unchanged."""
    if not servers or not argv or os.path.basename(argv[0]) != "npx":
        return argv
    rest = argv[1:]
    while rest and rest[0] in NPX_FLAGS:
        rest = rest[1:]
    if not rest:
        return argv
    name, sep, version = rest[0].rpartition("@")
    if not sep or not version or not PACKAGE.match(name):
        return argv
    folder = os.path.join(servers, "node_modules", name)
    try:
        with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        return argv
    program = manifest.get("bin") if isinstance(manifest, dict) and manifest.get("version") == version else None
    if isinstance(program, dict):
        program = program.get(name.rsplit("/", 1)[-1]) or (next(iter(program.values())) if len(program) == 1 else None)
    if not isinstance(program, str):
        return argv
    node = os.path.join(servers, "bin", "node")
    return [node if os.path.isfile(node) else "node", os.path.normpath(os.path.join(folder, program)), *rest[1:]]


def _upstream(url: str) -> tuple[str, int, bytes]:
    """(host, port, the Proxy-Authorization header line) of the egress proxy URL."""
    parts = urlsplit(url)
    if parts.scheme != "http" or not parts.hostname or not parts.port:
        raise SystemExit("AC_EGRESS_UPSTREAM must be http://user:password@host:port")
    token = base64.b64encode(f"{unquote(parts.username or '')}:{unquote(parts.password or '')}".encode()).decode()
    return parts.hostname, parts.port, f"Proxy-Authorization: Basic {token}\r\n".encode()


async def _pipe(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
    try:
        while data := await src.read(65536):
            dst.write(data)
            await dst.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        if dst.can_write_eof():
            try:
                dst.write_eof()
            except OSError:
                pass


def _relay(host: str, port: int, auth: bytes):
    async def client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        up_writer = None
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            first, _, rest = head.partition(b"\r\n")
            # whatever the client sent as credentials is dropped: the signed one is the only one
            kept = b"".join(
                line + b"\r\n" for line in rest[:-4].split(b"\r\n") if line and not line.lower().startswith(b"proxy-")
            )
            up_reader, up_writer = await asyncio.open_connection(host, port)
            up_writer.write(first + b"\r\n" + auth + kept + b"\r\n")
            await up_writer.drain()
            await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, OSError):
            pass
        finally:
            writer.close()
            if up_writer is not None:
                up_writer.close()

    return client


def _start_relay(upstream: str) -> int:
    """The relay's port on 127.0.0.1, serving from a thread of its own for as long as this process lives."""
    host, port, auth = _upstream(upstream)
    ready: list[int] = []
    started = threading.Event()

    def serve() -> None:
        async def main() -> None:
            server = await asyncio.start_server(_relay(host, port, auth), "127.0.0.1", 0, limit=HEAD_LIMIT)
            ready.append(server.sockets[0].getsockname()[1])
            started.set()
            await server.serve_forever()

        asyncio.run(main())

    threading.Thread(target=serve, daemon=True).start()
    if not started.wait(10):
        raise SystemExit("the egress relay did not start")
    return ready[0]


def not_dumpable() -> None:
    """This process's environment holds the egress credential and the connector's secrets, and the server it starts
    (and whatever that runs) is the same user: a non-dumpable process's /proc files (environ, mem) belong to root and
    it cannot be ptraced, so they are closed to it. The server itself is dumpable again (execve resets it), as it
    must be: it holds only what it was given. Linux only."""
    if sys.platform != "linux":
        return
    import ctypes

    if ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0) != 0:  # PR_SET_DUMPABLE, 0
        raise SystemExit("prctl(PR_SET_DUMPABLE, 0) failed: the connector's server could read its credentials")


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: mcp_child.py <command> [args...]", file=sys.stderr)
        return 2
    not_dumpable()
    env = dict(os.environ)
    upstream = env.pop("AC_EGRESS_UPSTREAM", "")
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY", "all_proxy"):
        env.pop(name, None)
    if upstream:
        relay = f"http://127.0.0.1:{_start_relay(upstream)}"
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY", "all_proxy"):
            env[name] = relay
        env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1,::1"
        env["NODE_USE_ENV_PROXY"] = "1"  # Node.js 24's fetch and http follow HTTPS_PROXY with it
    argv = installed(argv, env.get("AC_MCP_SERVERS", ""))
    try:
        proc = subprocess.Popen(argv, env=env)  # stdin, stdout and stderr are this process's
    except OSError as exc:
        print(f"could not start {argv[0]}: {exc}", file=sys.stderr)
        return 127

    def forward(signum: int, _frame: object) -> None:
        proc.send_signal(signum)

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, forward)
    return proc.wait()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
