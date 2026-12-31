"""Host side of the script sandbox: a child process (limits, no inherited secrets), a Docker container or a
LangSmith Sandbox (`agentcanvas.sandbox.langsmith`)."""

from __future__ import annotations

import asyncio
import json
import math
import os
import random
import socket
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from agentcanvas.log import get_logger
from agentcanvas.sandbox.policy import PolicyError, SandboxPolicy, load_policy
from agentcanvas.settings import Settings

log = get_logger(__name__)
_WARNED: set[tuple[str, str]] = set()  # (workspace, mode) pairs already told that sandbox.json network rules are idle

CHILD = Path(__file__).with_name("child.py")
CHILD_JS = Path(__file__).with_name("child.mjs")  # JavaScript code steps (DEV-10), run by Node.js
LANGUAGES = ("python", "javascript")
JS_MODES = ("docker", "remote")  # where JavaScript runs: a sandbox container, never the API's own machine
NODE_HEADROOM_MB = 1536  # address space Node.js reserves beyond 2 x its memory (its code range, for one)
MCP_CHILD = Path(__file__).with_name("mcp_child.py")  # starts a local app connector's server (`sandbox.mcp`)
TIMEOUT_S = 30.0
MEMORY_MB = 512


class ScriptError(RuntimeError):
    """The script raised, returned something invalid, or the sandbox failed."""


QUEUE_WAIT_S = 60  # how long a call may wait for a free sandbox (each runs one call at a time, S-2)
# how long a call waits at the sandbox replica it reached for that replica's slot, in seconds (the service's own
# limit is QUEUE_WAIT_S); the API sends 0: a busy replica says so at once and the API tries again, perhaps reaching a
# free one, instead of queueing behind the busy one while another is free (OPS-9)
WAIT_HEADER = "X-Sandbox-Wait"
BACKOFF_S = (0.1, 2.0)  # the first and the longest pause between tries for a free sandbox
# what the parent keeps of a child's output: the result line (stdout) up to MAX_STDOUT, else the child is stopped;
# of what its code printed (stderr), the last STDERR_TAIL bytes, for the error message
MAX_STDOUT = 32 * 1024 * 1024
STDERR_TAIL = 64 * 1024
CHUNK = 64 * 1024


def _jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_jsonable(x) for x in v]
    if hasattr(v, "model_dump"):
        return _jsonable(v.model_dump(exclude_none=True))
    return v if isinstance(v, str | int | float | bool) or v is None else str(v)


# processes and threads a call's code may start on top of what its user runs already: room for a thread per core
# (OpenBLAS, say) on a big node, not for a fork loop
PROCESSES = 256
MCP_PROCESSES = 512  # a local app connector's: a browser runs a process per page, each with dozens of threads


def _tasks_of_this_user() -> int | None:
    """Processes and threads running as this user (what RLIMIT_NPROC counts); None where /proc cannot tell."""
    uid, count = os.getuid(), 0
    try:
        entries = list(Path("/proc").iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid == uid:
                count += len(os.listdir(entry / "task"))
        except OSError:  # gone meanwhile
            pass
    return count or None


def _limits(memory_bytes: int, cpu_s: int, processes: int | None = None) -> Callable[[], None]:
    """The child's limits. `processes` caps what its user may run in all: a fork loop in the code stops there instead
    of using up the host's (or pod's) process table, which nothing else limits in a Kubernetes pod by default."""

    def apply() -> None:  # pragma: no cover - runs in the child before exec
        import resource

        clear_signal_mask()
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes * 2, memory_bytes * 2))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
        if processes is not None:
            hard = resource.getrlimit(resource.RLIMIT_NPROC)[1]
            cap = processes if hard == resource.RLIM_INFINITY else min(processes, hard)
            resource.setrlimit(resource.RLIMIT_NPROC, (cap, cap))

    return apply


def clear_signal_mask() -> None:  # pragma: no cover - runs in the child before exec
    """A child starts with no signal blocked, whatever its parent blocks: the sandbox service blocks the signals it
    stops on (`service.shield_from_children`), and a mask is inherited across fork and exec."""
    import signal

    signal.pthread_sigmask(signal.SIG_SETMASK, ())


async def resolve_proxy(address: str) -> str:
    """`host:port` with the host as an IPv4 address, so a sandbox with no DNS (its network policy allows only the
    proxy) can still reach the proxy. The API resolves it, per call: a Service's ClusterIP stays put while it exists,
    and a replaced Service is picked up by the next call."""
    import socket

    host, _, port = address.rpartition(":")
    try:
        socket.inet_aton(host)
        return address  # already an address
    except OSError:
        pass
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, int(port), family=socket.AF_INET,
                                                             type=socket.SOCK_STREAM)  # fmt: skip
    except (OSError, ValueError) as exc:
        raise ScriptError(f"the egress proxy {address} cannot be resolved: {exc}") from None
    return f"{infos[0][4][0]}:{port}"


def proxy_env(proxy: str | None) -> dict[str, str]:
    """The variables HTTP clients (requests, httpx, urllib) read to send everything through the egress proxy."""
    if not proxy:
        return {}
    return {name: proxy for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY")} | {
        "NO_PROXY": "", "no_proxy": ""
    }  # fmt: skip


def node_binary() -> str | None:
    """Node.js for JavaScript code steps: AGENTCANVAS_NODE, else `node` on the PATH, else the image's Mastra one."""
    import shutil

    found = os.environ.get("AGENTCANVAS_NODE") or shutil.which("node")
    if not found and Path("/opt/mastra/bin/node").is_file():
        found = "/opt/mastra/bin/node"
    return found


def node_flags(workspace: str, child: str, memory_mb: int) -> list[str]:
    """Node.js's permission model: the code reads the workspace and nothing else, and may not write files, start
    programs or workers, or load native addons. What keeps it off the network is the sandbox's own (no interface, or
    one whose only way out refuses it); it never gets the egress proxy's credential."""
    return [
        "--permission", f"--allow-fs-read={workspace}", f"--allow-fs-read={workspace}/*", f"--allow-fs-read={child}",
        "--no-addons", f"--max-old-space-size={max(16, memory_mb * 3 // 4)}",
    ]  # fmt: skip


def subprocess_command(
    workspace: Path, import_path: str, language: str = "python", memory_mb: int = MEMORY_MB
) -> tuple[list[str], dict[str, str], Path]:
    # the proxy (with its signed credential) goes to the child on stdin, not in its environment (`_exchange`)
    env = {"PATH": "/usr/bin:/bin", "AC_BLOCK_NETWORK": "1", "PYTHONDONTWRITEBYTECODE": "1", "HOME": "/tmp"}
    if language == "javascript":
        node = node_binary()
        if not node:
            raise ScriptError(f"{import_path} failed: JavaScript code steps need Node.js 22.13 or later in the sandbox")
        flags = node_flags(str(workspace.resolve()), str(CHILD_JS), memory_mb)
        return [node, *flags, str(CHILD_JS), import_path], {"HOME": "/tmp"}, workspace
    return [sys.executable, "-I", str(CHILD), import_path], env, workspace


SECCOMP_PROFILE = Path(__file__).with_name("seccomp.json")  # AGENTCANVAS_SANDBOX_DOCKER_SECCOMP=agentcanvas


def docker_options(settings: Settings) -> list[str]:
    """What AGENTCANVAS_SANDBOX_DOCKER_RUNTIME and _SECCOMP add to each sandbox container (SEC-9): another runtime
    (gVisor's runsc, Kata) and a seccomp profile other than Docker's default (`agentcanvas`: the one shipped here,
    which also refuses ptrace, reading other processes' memory and io_uring)."""
    out = ["--runtime", settings.sandbox_docker_runtime] if settings.sandbox_docker_runtime else []
    if profile := settings.sandbox_docker_seccomp:
        path = SECCOMP_PROFILE if profile == "agentcanvas" else Path(profile)
        out += ["--security-opt", f"seccomp={path}"]
    return out


def docker_command(
    image: str,
    workspace: Path,
    import_path: str,
    memory_mb: int = 512,
    name: str | None = None,
    proxy: str | None = None,
    options: list[str] | tuple[str, ...] = (),
    site: Path | None = None,
    language: str = "python",
) -> list[str]:
    """`docker create` for one call: `_exchange` starts it attached and removes it however the call ends (a
    `docker run --rm` killed while it was still creating the container could leave it running, RT-19). `options`
    come from `docker_options`; `site` is the project's installed packages (`deps_docker`), mounted read-only."""
    # no network at all; with an egress allow-list, the internal network whose only way out is the egress proxy
    from agentcanvas.sandbox.docker_egress import NETWORK

    if language == "javascript":  # never the egress network: JavaScript gets no network
        return [
            "docker", "create", "-i", *(["--name", name] if name else []), "--user", "65534:65534",
            "--network", "none", "--memory", f"{memory_mb + 256}m", "--cpus", "1", "--pids-limit", "64",
            "--read-only", "--tmpfs", "/tmp:size=16m", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--ipc", "private", *options,
            "-v", f"{workspace}:/ws:ro", "-v", f"{CHILD_JS}:/sandbox/child.mjs:ro", "-w", "/ws",
            image, "node", *node_flags("/ws", "/sandbox/child.mjs", memory_mb), "/sandbox/child.mjs", import_path,
        ]  # fmt: skip
    env = [arg for k, v in proxy_env(proxy).items() for arg in ("-e", f"{k}={v}")]
    deps = ["-v", f"{site}:/deps:ro"] if site else []
    return [
        "docker", "create", "-i", *(["--name", name] if name else []),
        "--user", "65534:65534",  # nobody: never root inside the sandbox (S2)
        "--network", NETWORK if proxy else "none", *env,
        "--memory", f"{memory_mb}m", "--cpus", "1", "--pids-limit", "64",
        "--read-only", "--tmpfs", "/tmp:size=16m", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--ipc", "private",  # its own shared memory and message queues, whatever the daemon's default (SEC-9)
        *options,
        "-v", f"{workspace}:/ws:ro", "-v", f"{CHILD}:/sandbox/child.py:ro", *deps, "-w", "/ws",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        image, "python", "-I", "/sandbox/child.py", import_path,
    ]  # fmt: skip


def relay_events(result: dict) -> None:
    """Emit, into the run that called the sandbox, the events its code emitted (`agentcanvas.sdk.emit` there only
    records them): they show on the canvas and reach the project's handlers as if the code had run in-process."""
    events = result.get("events") or []
    if not events:
        return
    from langgraph.config import get_stream_writer

    try:
        write = get_stream_writer()
    except RuntimeError:  # not inside a run (a tool tried on its own): nothing to show them in
        return
    for e in events:
        if isinstance(e, dict) and isinstance(e.get("type"), str):
            write({"ac_event": e["type"], "data": e.get("data") if isinstance(e.get("data"), dict) else {}})


def _parse(import_path: str, stdout: str, stderr: str, exit_code: int | None) -> dict:
    """The child's result line (the last line on stdout)."""
    lines = [ln for ln in stdout.split("\n") if ln.strip()]  # JavaScript writes U+2028 as it is: no splitlines()
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError):
        raise ScriptError(f"{import_path} crashed (exit {exit_code}): {stderr[-500:]}") from None
    if not result.get("ok"):
        raise ScriptError(f"{import_path} failed: {result.get('error')}")
    return result


async def _exchange(
    mode: str,
    workspace: Path,
    import_path: str,
    payload: dict[str, Any],
    image: str,
    timeout: float,
    memory_mb: int = MEMORY_MB,
    proxy: str | None = None,
    options: list[str] | tuple[str, ...] = (),
    *,
    site: Path | None = None,
    language: str = "python",
) -> dict:
    """One call in a child process (`subprocess`: here; the sandbox service calls it so too) or a container.
    `site`: the folder of the project's installed packages; `language`: python, or javascript (Node.js)."""
    name = f"ac-sbx-{uuid.uuid4().hex[:12]}"
    if language not in LANGUAGES:
        raise ScriptError(f"{import_path} failed: unknown language '{language}'")
    if language == "javascript":
        proxy, site = None, None  # no network and no Python packages for JavaScript
    if mode != "docker":
        if site:
            payload = {**payload, "site": str(site)}
        command = subprocess_command(workspace, import_path, language, memory_mb)
        return await _attached(mode, command, payload, timeout, memory_mb, import_path, name, proxy, language)
    if site:
        payload = {**payload, "site": "/deps"}
    try:
        argv = docker_command(image, workspace, import_path, memory_mb, name, proxy, options, site, language)
        created = await _docker("create", argv)
        if created:
            raise ScriptError(f"{import_path} failed: the sandbox container was not created: {created[-500:]}")
        start = (["docker", "start", "-ai", name], None, None)
        return await _attached(mode, start, payload, timeout, memory_mb, import_path, name, proxy, language)
    finally:  # however the call ended (even cancelled while creating), the container goes
        await asyncio.shield(_docker("rm", ["docker", "rm", "-f", name]))


async def _docker(what: str, argv: list[str]) -> str:
    """Run a docker command to its end; returns its error output when it failed, else ''."""
    proc = await asyncio.create_subprocess_exec(
        *argv, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
    )
    try:
        _, err = await proc.communicate()
    except BaseException:  # cancelled: a `create` cut short may still make the container, so let it end first
        await asyncio.shield(proc.wait())
        raise
    if proc.returncode and what != "rm":
        return err.decode(errors="replace") or f"exit {proc.returncode}"
    return ""


async def _attached(
    mode: str,
    command: tuple[list[str], dict[str, str] | None, Path | None],
    payload: dict[str, Any],
    timeout: float,
    memory_mb: int,
    import_path: str,
    name: str,
    proxy: str | None,
    language: str = "python",
) -> dict:
    argv, env, cwd = command
    if proxy and mode != "docker":  # the child reads it from stdin; another process cannot read it from /proc
        payload = {**payload, "egress_proxy": proxy}
    running = await asyncio.to_thread(_tasks_of_this_user) if mode == "subprocess" and sys.platform == "linux" else None
    # Node.js reserves address space far beyond its heap (its heap is capped with --max-old-space-size instead)
    space = memory_mb + NODE_HEADROOM_MB // 2 if language == "javascript" else memory_mb  # RLIMIT_AS is 2 x this
    limits = _limits(space * 1024 * 1024, math.ceil(timeout), running + PROCESSES if running else None)
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        cwd=cwd,
        preexec_fn=limits if mode == "subprocess" and os.name == "posix" else None,
    )
    try:
        out, err = await asyncio.wait_for(_communicate(proc, json.dumps(payload).encode(), import_path), timeout)
    except TimeoutError:
        await asyncio.shield(_stop(proc, mode, name))
        raise TimeoutError(f"{import_path} ran longer than {timeout:g} s") from None
    except BaseException:  # the run was cancelled (or its time budget ran out): its code must not live on
        await asyncio.shield(_stop(proc, mode, name))
        raise
    return _parse(import_path, out.decode(errors="replace"), err.decode(errors="replace"), proc.returncode)


async def _read_capped(stream: asyncio.StreamReader, limit: int, import_path: str) -> bytes:
    buf = bytearray()
    while chunk := await stream.read(CHUNK):
        buf += chunk
        if len(buf) > limit:
            raise ScriptError(f"{import_path} returned more than {limit // (1024 * 1024)} MB; stopped")
    return bytes(buf)


async def _read_tail(stream: asyncio.StreamReader, keep: int) -> bytes:
    buf = bytearray()
    while chunk := await stream.read(CHUNK):
        buf += chunk
        if len(buf) > keep:
            del buf[:-keep]
    return bytes(buf)


async def _communicate(proc: asyncio.subprocess.Process, data: bytes, import_path: str) -> tuple[bytes, bytes]:
    """`proc.communicate(data)` with bounded memory: a child printing without end cannot fill the API's (RT-5)."""
    stdin, stdout, stderr = proc.stdin, proc.stdout, proc.stderr
    assert stdin is not None and stdout is not None and stderr is not None

    async def feed() -> None:
        try:
            stdin.write(data)
            await stdin.drain()
        except (BrokenPipeError, ConnectionResetError):  # it exited without reading its input
            pass
        finally:
            stdin.close()

    tasks = [
        asyncio.ensure_future(feed()),
        asyncio.ensure_future(_read_capped(stdout, MAX_STDOUT, import_path)),
        asyncio.ensure_future(_read_tail(stderr, STDERR_TAIL)),
    ]
    try:
        _, out, err = await asyncio.gather(*tasks)
    except BaseException:  # too much output, a timeout or a cancel: the caller stops the child
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    await proc.wait()
    return out, err


async def _discard(stream: asyncio.StreamReader | None) -> None:
    while stream is not None and await stream.read(CHUNK):
        pass


async def _stop(proc: asyncio.subprocess.Process, mode: str, name: str) -> None:
    if proc.returncode is None:
        proc.kill()
        # `wait()` ends only once both pipes are closed, and a pipe whose reader was cancelled with a full buffer is
        # paused, so its end is never seen: read what is left (and drop it) while waiting
        await asyncio.gather(proc.wait(), _discard(proc.stdout), _discard(proc.stderr))
    if mode == "docker":  # killing the client leaves the container running: stop the container itself
        await _docker("rm", ["docker", "rm", "-f", name])


async def run_in_sandbox(
    mode: str,
    workspace: Path,
    import_path: str,
    state: dict[str, Any],
    *,
    image: str,
    timeout: float = TIMEOUT_S,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run `import_path(state)` in a local sandbox (subprocess or docker) and return its channel update."""
    payload = {"state": _jsonable(state), "config": _jsonable(config) if config is not None else None}
    try:
        result = await _exchange(mode, workspace, import_path, payload, image, timeout)
    except TimeoutError as exc:
        raise TimeoutError(f"script {exc}") from None
    except ScriptError as exc:
        raise ScriptError(f"script {exc}") from None
    relay_events(result)
    return result.get("update") or {}


# tests point the remote mode at an in-process service
REMOTE_TRANSPORT: Any = None


class SandboxBusy(Exception):
    """The replica reached had no free slot, or no replica took the connection (Kubernetes takes a busy one out of its
    Service, so with every one busy there is none to connect to): try again."""

    def __init__(self, unreachable: str | None = None):
        super().__init__(unreachable or "busy")
        self.unreachable = unreachable  # the connection's error, when there was no answer at all


def _name_unknown(exc: BaseException | None) -> bool:
    """The sandbox's host name does not resolve: a wrong AGENTCANVAS_SANDBOX_URL, not a busy sandbox."""
    while exc is not None:
        if isinstance(exc, socket.gaierror):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


async def until_free[T](attempt: Callable[[], Awaitable[T]]) -> T:
    """`attempt()` again, after a growing pause, while it raises SandboxBusy, for up to QUEUE_WAIT_S in all; then
    SandboxBusy. Each try asks the replica it reaches to answer busy at once (WAIT_HEADER 0), so a call never queues
    at a busy replica while another is free; the API's metrics say how long calls waited and how many gave up."""
    from agentcanvas import observability as obs

    started = time.monotonic()
    pause = BACKOFF_S[0]
    while True:
        tried = time.monotonic()
        try:
            result = await attempt()
        except SandboxBusy:
            left = started + QUEUE_WAIT_S - time.monotonic()
            if left <= 0:
                obs.SANDBOX_WAIT.observe(time.monotonic() - started)
                obs.SANDBOX_GAVE_UP.inc()
                raise
            obs.SANDBOX_WAITING.inc()
            try:
                await asyncio.sleep(min(left, pause * random.uniform(0.5, 1.0)))
            finally:
                obs.SANDBOX_WAITING.dec()
            pause = min(pause * 2, BACKOFF_S[1])
            continue
        obs.SANDBOX_WAIT.observe(tried - started)
        return result


def busy_message(exc: SandboxBusy) -> str:
    if exc.unreachable:
        return f"the sandbox service is not reachable ({exc.unreachable})"
    return f"every sandbox was busy for {QUEUE_WAIT_S:g} s; add sandbox replicas"


async def _remote_exchange(
    settings: Settings,
    workspace: Path,
    import_path: str,
    payload: dict[str, Any],
    timeout: float,
    memory_mb: int,
    proxy: str | None = None,
    *,
    dependencies: dict[str, Any] | None = None,
    language: str = "python",
) -> dict:
    """Run one call in the sandbox service (`script_execution = "remote"`): its own container, with no database
    credentials, keys or other projects' files. The workspace travels with each call; a busy replica answers at once
    and the call is tried again (`until_free`), on a new connection, which may reach another replica.
    `dependencies`: the project's packages, which the service installs (or finds kept) before the call (`deps`)."""
    import base64

    import httpx

    from agentcanvas.sandbox.deps import INSTALL_TIMEOUT_S
    from agentcanvas.sandbox.service import WorkspaceTooLarge, pack_workspace

    if not settings.sandbox_url or not settings.sandbox_token:
        raise ScriptError("script execution 'remote' needs AGENTCANVAS_SANDBOX_URL and AGENTCANVAS_SANDBOX_TOKEN")
    try:
        packed = await asyncio.to_thread(pack_workspace, workspace)
    except WorkspaceTooLarge as exc:
        raise ScriptError(f"{import_path} failed: {exc}") from None
    body = {
        "import_path": import_path, "payload": payload, "workspace": base64.b64encode(packed).decode(),
        "timeout_s": timeout, "memory_mb": memory_mb, "egress_proxy": proxy,
    }  # fmt: skip
    if dependencies:
        body["dependencies"] = dependencies
    if language != "python":
        body["language"] = language
    headers = {"Authorization": f"Bearer {settings.sandbox_token}", WAIT_HEADER: "0"}
    installing = INSTALL_TIMEOUT_S if dependencies else 0

    async def attempt() -> httpx.Response:
        try:  # a client per try: a kept-alive connection would reach the same (busy) replica again
            async with httpx.AsyncClient(
                base_url=settings.sandbox_url or "", transport=REMOTE_TRANSPORT, headers=headers,
                timeout=httpx.Timeout(timeout + installing + QUEUE_WAIT_S + 10, connect=10),
            ) as client:  # fmt: skip
                r = await client.post("/run", json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:  # nothing was sent: no replica took it
            if _name_unknown(exc):
                raise
            raise SandboxBusy(type(exc).__name__) from None
        if r.status_code == 503:
            raise SandboxBusy()
        return r

    try:
        r = await until_free(attempt)
    except SandboxBusy as exc:
        raise ScriptError(f"{import_path} failed: {busy_message(exc)}") from None
    except httpx.HTTPError as exc:
        raise ScriptError(
            f"{import_path} failed: the sandbox service is not reachable ({type(exc).__name__})"
        ) from None
    if r.status_code != 200:
        raise ScriptError(f"{import_path} failed: the sandbox service answered {r.status_code}")
    result = r.json()
    if result.get("timeout"):
        raise TimeoutError(f"{import_path} ran longer than {timeout:g} s")
    if not result.get("ok"):
        raise ScriptError(str(result.get("error") or f"{import_path} failed"))
    return result


class SandboxRunner:
    """Sandboxed execution of one project's workspace code in the configured mode.

    `runner(import_path, config=None)` is an async graph node; `await runner.handle(import_path, event)` runs an
    event handler and returns the actions it recorded (FR-X-22). Limits and egress come from the project's
    `sandbox.json` (FR-X-08). Secrets are never passed into the sandbox (FR-SCR-03); in the LangSmith mode the auth
    proxy injects them into outbound requests instead.
    """

    def __init__(
        self,
        settings: Settings,
        workspace: Path,
        secrets: dict[str, str],
        langsmith_client: Callable[[Settings], Any] | None = None,
    ):
        self.settings, self.workspace, self.secrets = settings, workspace, secrets
        self._langsmith_client = langsmith_client
        self._box: Any = None
        # the organisation's approved Python packages (Settings > Policies), for AGENTCANVAS_SANDBOX_DEPENDENCIES
        # =allowlist; the project registry sets it (`services.projects`). None: no list, so nothing is approved
        self.allowed_packages: Callable[[], Awaitable[list[str]]] | None = None

    def __call__(self, import_path: str, config: dict[str, Any] | None = None, language: str = "python") -> Callable:
        async def run(state: Any) -> dict:
            payload = {"state": _jsonable(dict(state)), "config": _jsonable(config) if config is not None else None}
            try:
                result = await self.exchange(import_path, payload, language)
            except TimeoutError as exc:
                raise TimeoutError(f"script {exc}") from None
            except ScriptError as exc:
                raise ScriptError(f"script {exc}") from None
            relay_events(result)
            return result.get("update") or {}

        run.__name__ = import_path.rpartition(":")[2] or "script"
        return run

    async def handle(self, import_path: str, event: dict[str, Any]) -> list[dict]:
        result = await self.exchange(import_path, {"event": _jsonable(event)})
        return list(result.get("actions") or [])

    async def exchange(self, import_path: str, payload: dict[str, Any], language: str = "python") -> dict:
        try:
            policy = load_policy(self.workspace)
        except PolicyError as exc:
            raise ScriptError(str(exc)) from None
        mode = self.settings.script_execution
        if language == "javascript":  # in a sandbox container only, with no network and no Python packages
            if mode not in JS_MODES:
                raise ScriptError(
                    f"{import_path} failed: JavaScript code steps run only in a sandbox container (script execution "
                    f"docker or remote), and this server runs code with '{mode}'"
                )
            proxy, spec = None, None
        else:
            proxy = await self.egress(policy, mode)
            spec = await self.dependencies(mode)
        if mode == "remote":
            return await _remote_exchange(
                self.settings, self.workspace, import_path, payload, policy.timeout_s, policy.memory_mb, proxy,
                dependencies=await self._deps_body(spec) if spec else None, language=language,
            )  # fmt: skip
        if mode != "langsmith":
            image = self.settings.sandbox_image
            if language == "javascript":
                image = self.settings.sandbox_js_image or image
            options = docker_options(self.settings) if mode == "docker" else []
            site = None
            if spec is not None:
                from agentcanvas.sandbox import deps_docker

                site = await deps_docker.ensure(self.settings, spec, image, options)
            return await _exchange(
                mode, self.workspace, import_path, payload, image, policy.timeout_s, policy.memory_mb, proxy, options,
                site=site, language=language,
            )  # fmt: skip
        if self._box is None:
            from agentcanvas.sandbox.langsmith import LangSmithBox

            self._box = LangSmithBox(self.settings, self.workspace, self.secrets, self._langsmith_client)
        try:
            out, err, code = await self._box.exchange(import_path, json.dumps(payload).encode(), policy)
        except PolicyError as exc:
            raise ScriptError(str(exc)) from None
        return _parse(import_path, out, err, code)

    async def dependencies(self, mode: str) -> Any:
        """The project's packages to install for its code (`deps.Spec`), or None: AGENTCANVAS_SANDBOX_DEPENDENCIES is
        off, or requirements.txt lists none. Raises ScriptError when they cannot be installed here: the mode installs
        nothing, no index is set, the file asks for what the sandbox does not install, or (allowlist) a package is
        not one the organisation approves."""
        from agentcanvas.sandbox import deps

        settings = self.settings
        if settings.sandbox_dependencies == "off":
            return None
        try:
            found = await asyncio.to_thread(deps.read, self.workspace)
        except deps.DepsError as exc:
            raise ScriptError(f"{deps.REQUIREMENTS_FILE}: {exc}") from None
        if not found:
            return None
        if mode not in ("docker", "remote"):
            raise ScriptError(
                f"{deps.REQUIREMENTS_FILE} lists packages, which script execution '{mode}' does not install: use "
                "docker or remote, or empty the file"
            )
        if not settings.sandbox_package_index:
            raise ScriptError(
                f"{deps.REQUIREMENTS_FILE} lists packages, and this server names no package index to install them "
                "from (AGENTCANVAS_SANDBOX_PACKAGE_INDEX)"
            )
        if settings.sandbox_deps_require_hashes and not all(r.hashes for r in found):
            raise ScriptError(
                f"{deps.REQUIREMENTS_FILE}: this server installs only packages with their --hash=sha256:...; "
                "uv pip compile --generate-hashes writes them"
            )
        if settings.sandbox_dependencies == "allowlist":
            allowed = await self.allowed_packages() if self.allowed_packages is not None else []
            if refused := deps.not_allowed(found, allowed):
                raise ScriptError(
                    f"{deps.REQUIREMENTS_FILE}: '{refused[0]}' is not one of the organisation's approved Python "
                    "packages; an admin adds it in Settings > Policies"
                )
        return deps.Spec(tuple(found), settings.sandbox_package_index, settings.sandbox_deps_max_mb)

    async def _deps_body(self, spec: Any) -> dict[str, Any]:
        """What the sandbox service needs to install `spec`: the list, and a proxy credential that admits the
        index's hosts and nothing else (none for a folder of wheels)."""
        from agentcanvas.sandbox import deps

        proxy = None
        if not deps.wheels_folder(spec.index):
            if not self.settings.egress_proxy or not self.settings.egress_secret:
                raise ScriptError(
                    f"{deps.REQUIREMENTS_FILE} lists packages, and script execution 'remote' downloads them through "
                    "the egress proxy: set AGENTCANVAS_EGRESS_PROXY and AGENTCANVAS_EGRESS_SECRET"
                )
            from agentcanvas.sandbox import docker_egress
            from agentcanvas.sandbox.egress import proxy_url

            try:
                hosts = deps.index_hosts(spec.index, self.settings.sandbox_package_hosts)
            except ValueError as exc:
                raise ScriptError(str(exc)) from None
            address = self.settings.egress_proxy
            if self.settings.egress_proxy_resolve:
                address = await resolve_proxy(address)
            ttl = deps.INSTALL_TIMEOUT_S + QUEUE_WAIT_S + 10
            proxy = proxy_url(address, hosts, docker_egress.secret(self.settings), ttl)
        return {**spec.to_json(), "proxy": proxy}

    def mcp_transport(self, label: str, command: str, args: list[str], env: dict[str, str]) -> Any:
        """An MCP client transport that starts this stdio server in the sandbox (docker or remote), with the
        project's egress list and the `mcp` limits of its `sandbox.json` (`agentcanvas.sandbox.mcp`)."""
        from agentcanvas.sandbox.mcp import McpServer, SandboxTransport, open_connector

        server = McpServer(label, command, tuple(args), tuple(sorted(env.items())))
        return SandboxTransport(lambda: open_connector(self, server), label)

    async def egress(self, policy: SandboxPolicy, mode: str, ttl_s: float | None = None) -> str | None:
        """The proxy URL that lets this call reach the policy's allow-list, or None for no network at all; its
        credential expires after `ttl_s` (default: one call's time).

        `docker` and `remote` enforce the list through the egress proxy. `inprocess` and `subprocess` cannot: in
        staging and production a list there is refused (the code would get no network, or all of it, silently);
        in development it is logged once and the code runs with no network (`subprocess`) or the API's own."""
        allow = policy.allow_list()
        if not allow or mode == "langsmith":  # LangSmith's own auth proxy applies the list
            return None
        if mode in ("docker", "remote"):
            if only := policy.langsmith_only():  # the proxy would match nothing: say so instead of failing quietly
                raise ScriptError(
                    f"sandbox.json: egress entry '{only[0]}' is LangSmith's syntax; with '{mode}' list hosts, "
                    "host:port or *.domain"
                )
            from agentcanvas.sandbox import docker_egress
            from agentcanvas.sandbox.egress import proxy_url

            secret = docker_egress.secret(self.settings)
            if mode == "remote":
                if not self.settings.egress_proxy or not self.settings.egress_secret:
                    raise ScriptError(
                        "sandbox.json allows network access, and script execution 'remote' reaches it through the "
                        "egress proxy: set AGENTCANVAS_EGRESS_PROXY and AGENTCANVAS_EGRESS_SECRET"
                    )
                address = self.settings.egress_proxy
                if self.settings.egress_proxy_resolve:
                    address = await resolve_proxy(address)
            else:
                try:
                    address = self.settings.egress_proxy or await docker_egress.ensure(self.settings)
                except docker_egress.EgressUnavailable as exc:
                    raise ScriptError(f"sandbox.json allows network access, but {exc}") from None
            # valid while the call may wait for a sandbox and run, and no longer (S-7); the call id is for the log
            return proxy_url(address, allow, secret, ttl_s or policy.timeout_s + QUEUE_WAIT_S + 10)
        if self.settings.env in ("staging", "prod"):
            raise ScriptError(
                f"sandbox.json allows network access, which script execution '{mode}' cannot restrict; "
                "use AGENTCANVAS_SCRIPT_EXECUTION=docker, remote or langsmith, or empty the egress list"
            )
        if (key := (str(self.workspace), mode)) not in _WARNED:
            _WARNED.add(key)  # once per workspace: sandbox.json allows a network that this mode cannot restrict
            log.warning(
                "sandbox.egress_not_enforced", mode=mode, workspace=str(self.workspace),
                hint="egress rules in sandbox.json are enforced with AGENTCANVAS_SCRIPT_EXECUTION=docker, remote or "
                "langsmith; here the code has " + ("the API's network" if mode == "inprocess" else "no network"),
            )  # fmt: skip
        return None

    async def aclose(self) -> None:
        if self._box is not None:
            await self._box.aclose()
