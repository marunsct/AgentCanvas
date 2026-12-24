"""The sandbox service: runs workspace code for the API from a container of its own (`script_execution = "remote"`).

The API sends one request per call: the project's workspace (a tar.gz), the function to run and its input. This
service unpacks the workspace into a fresh temporary directory, runs the sandbox child with limits and no network
(`runners.subprocess_command`), or only the egress proxy when the call carries an egress list, returns the child's
result and deletes the directory. It holds no database credentials, no API keys and no other project's files, and its
container should have no route to the network but the egress proxy, so the code it runs can reach nothing beyond the
files it was sent and the hosts its project allows. Run it as:

    AGENTCANVAS_SANDBOX_TOKEN=... uvicorn agentcanvas.sandbox.service:app --host 0.0.0.0 --port 8090

`/mcp` (a WebSocket) runs a local (stdio) app connector's server for as long as the connection lasts
(`agentcanvas.sandbox.mcp`): the first message says what to start, then binary frames carry its stdin and stdout.
It takes the same slot as a call, so a connector and other code never share this container at the same moment.

`/readyz` answers 503 while the slot is taken, so Kubernetes sends new calls only to replicas that can take them at
once, and a busy replica answers a call that may not wait (`X-Sandbox-Wait: 0`, as the API sends) with 503 at once:
the API tries again, perhaps reaching a free one (OPS-9). With AGENTCANVAS_SANDBOX_METRICS_PORT, Prometheus reads the
slots on that port (`agentcanvas_sandbox_slots_busy`), which the chart's autoscaler follows.

A call may list the project's Python packages (`dependencies`, `sandbox.deps`): they are installed into this service's
temporary folder before the call, from the index the API names and through the egress proxy with a credential for
that index only, and kept for later calls with the same list. JavaScript code steps (`language`) run under Node.js
with its permission model and no network (`runners.node_flags`).

Only the standard library, FastAPI, prometheus_client, `runners` and `deps` are used: no settings, no database.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hmac
import io
import math
import os
import shutil
import signal
import sys
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
from pydantic import BaseModel, Field, ValidationError

from agentcanvas.log import get_logger
from agentcanvas.sandbox import deps
from agentcanvas.sandbox.runners import (
    MCP_CHILD,
    MCP_PROCESSES,
    MEMORY_MB,
    QUEUE_WAIT_S,
    TIMEOUT_S,
    WAIT_HEADER,
    ScriptError,
    _exchange,
    _tasks_of_this_user,
    clear_signal_mask,
)

log = get_logger(__name__)

MAX_WORKSPACE_BYTES = 20 * 1024 * 1024  # packed
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_FILES = 5000
SKIP = {".git", "__pycache__", ".venv", "node_modules", ".mypy_cache", ".ruff_cache"}


class WorkspaceTooLarge(ValueError):
    pass


def pack_workspace(root: Path, limit: int = MAX_WORKSPACE_BYTES) -> bytes:
    """The workspace's files as a tar.gz (no git history, caches or virtual environments)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        count = 0
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if SKIP & set(rel.parts) or path.is_symlink() or not path.is_file():
                continue
            count += 1
            if count > MAX_FILES:
                raise WorkspaceTooLarge(f"the workspace has more than {MAX_FILES} files")
            tar.add(path, arcname=rel.as_posix(), recursive=False)
    data = buf.getvalue()
    if len(data) > limit:
        raise WorkspaceTooLarge(
            f"the workspace is {len(data) // 1024 // 1024} MB packed; the sandbox takes {limit // 1024 // 1024} MB"
        )
    return data


def unpack_workspace(data: bytes, dest: Path) -> None:
    """Extract a tar.gz made by `pack_workspace`, refusing anything that could write outside `dest`: absolute or
    `..` paths, links, devices, too many files or too many bytes."""
    root = dest.resolve()
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        members = tar.getmembers()
        if len(members) > MAX_FILES:
            raise ValueError("too many files in the workspace")
        for m in members:
            target = (root / m.name).resolve()
            if not m.isfile() or not target.is_relative_to(root) or target == root:
                raise ValueError(f"'{m.name}' is not a plain file inside the workspace")
            total += m.size
            if total > MAX_UNPACKED_BYTES:
                raise ValueError("the workspace is too large unpacked")
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tar.extractfile(m)
            assert src is not None
            with open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            target.chmod(0o644)


class DepsIn(BaseModel):
    """A project's packages (`sandbox.deps`): checked again here, installed before the call, kept for the next."""

    requirements: list[str] = Field(min_length=1, max_length=deps.MAX_PACKAGES)
    index: str = Field(min_length=8, max_length=2000)
    max_mb: int = Field(default=200, ge=1, le=4096)
    proxy: str | None = Field(
        None, max_length=8000, pattern=r"^http://[^/\s]+$",
        description="the egress proxy with a credential for the index's hosts only; None for a folder of wheels",
    )  # fmt: skip


class RunIn(BaseModel):
    import_path: str = Field(min_length=3, max_length=300, pattern=r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")
    language: Literal["python", "javascript"] = "python"
    dependencies: DepsIn | None = None
    payload: dict[str, Any]
    workspace: str = Field(description="the workspace as a base64 tar.gz")
    timeout_s: float = Field(default=TIMEOUT_S, gt=0, le=600)
    memory_mb: int = Field(default=MEMORY_MB, ge=32, le=4096)
    egress_proxy: str | None = Field(
        None, max_length=8000, pattern=r"^http://[^/\s]+$",
        description="the call's egress proxy with its signed allow-list (sandbox.json egress); None = no network",
    )  # fmt: skip


DISCONNECT_POLL_S = 0.5  # how soon a call whose caller went away is stopped


class McpStartIn(BaseModel):
    """What a connector session starts (the first message on `/mcp`)."""

    command: str = Field(min_length=1, max_length=300, pattern=r"^\S+$")
    args: list[str] = Field(default_factory=list, max_length=200)
    env: dict[str, str] = Field(default_factory=dict, max_length=200)
    workspace: str = Field(description="the workspace as a base64 tar.gz")
    memory_mb: int = Field(default=1024, ge=128, le=16384)
    lifetime_s: float = Field(default=1800, gt=0, le=4 * 3600)
    egress_proxy: str | None = Field(None, max_length=8000, pattern=r"^http://[^/\s]+$")


MCP_MAX_LINE = 32 * 1024 * 1024
MEMORY_POLL_S = 1.0  # how often a connector's memory is measured
# what of the service's environment a connector's server gets: where programs are and how npm, uv, Node.js and
# Playwright are set up in the image (never the service's token)
PASS_ENV = ("PATH", "LANG", "LC_ALL", "TZ", "AC_MCP_SERVERS")
PASS_PREFIXES = ("npm_config_", "NPM_CONFIG_", "PLAYWRIGHT_", "UV_", "NODE_")


def _connector_env(body: McpStartIn, home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k in PASS_ENV or k.startswith(PASS_PREFIXES)}
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", **env, "HOME": str(home), **body.env}
    env.pop("AGENTCANVAS_SANDBOX_TOKEN", None)
    if body.egress_proxy:
        env["AC_EGRESS_UPSTREAM"] = body.egress_proxy  # `mcp_child` relays to it; the server never sees it
    return env


def _connector_limits(cpu_s: int, processes: int | None) -> Callable[[], None]:
    """A connector's limits: CPU seconds (per process) and processes; no address-space cap, which Node.js and
    Chromium reserve far beyond what they use (memory is measured instead, `_memory_mb`)."""

    def apply() -> None:  # pragma: no cover - runs in the child before exec
        import resource

        clear_signal_mask()
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
        resource.setrlimit(resource.RLIMIT_NOFILE, (4096, 4096))
        if processes is not None:
            hard = resource.getrlimit(resource.RLIMIT_NPROC)[1]
            cap = processes if hard == resource.RLIM_INFINITY else min(processes, hard)
            resource.setrlimit(resource.RLIMIT_NPROC, (cap, cap))

    return apply


def _memory_mb(root: int) -> float:
    """Memory of a process and everything it started (Linux; 0 elsewhere): proportional set sizes, so pages a
    browser's processes share count once, not once per process; resident size where the kernel has no rollup."""
    if sys.platform != "linux":
        return 0.0
    page = os.sysconf("SC_PAGE_SIZE")
    total = 0
    for pid in [root, *_descendants(root)]:
        try:
            rollup = Path(f"/proc/{pid}/smaps_rollup").read_text()
            total += next(int(ln.split()[1]) * 1024 for ln in rollup.splitlines() if ln.startswith("Pss:"))
            continue
        except (OSError, ValueError, IndexError, StopIteration):
            pass
        try:
            total += int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * page
        except (OSError, ValueError, IndexError):
            pass
    return total / (1024 * 1024)


def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    pids = _descendants(proc.pid) if sys.platform == "linux" else []
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)  # its own process group (start_new_session)
    for pid in pids:  # and whatever left the group
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)


async def _run_connector(ws: WebSocket, body: McpStartIn, work: Path) -> None:
    """Start the server and relay its stdio until either side ends, its time is up or it uses too much memory."""
    home = work / ".home"
    home.mkdir()
    running = await asyncio.to_thread(_tasks_of_this_user) if sys.platform == "linux" else None
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", str(MCP_CHILD), body.command, *body.args,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env=_connector_env(body, home), cwd=work, limit=MCP_MAX_LINE, start_new_session=True,
            preexec_fn=_connector_limits(math.ceil(body.lifetime_s), running + MCP_PROCESSES if running else None)
            if os.name == "posix" else None,
        )  # fmt: skip
    except OSError as exc:
        await ws.send_json({"error": f"could not start it: {exc}"})
        return
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    stdin, stdout, stderr = proc.stdin, proc.stdout, proc.stderr
    tail = bytearray()
    await ws.send_json({"ready": True})

    async def up() -> str:  # the API -> the server
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                return "the caller went away"
            data = msg.get("bytes") or (msg.get("text") or "").encode()
            stdin.write(data)
            await stdin.drain()

    async def down() -> str:  # the server -> the API
        try:
            while line := await stdout.readline():
                await ws.send_bytes(line)
        except ValueError:
            return f"it sent a message over {MCP_MAX_LINE // (1024 * 1024)} MB"
        await proc.wait()
        return f"it exited ({proc.returncode})"

    async def errors() -> str:
        while chunk := await stderr.read(65536):
            tail.extend(chunk)
            del tail[:-16384]
        await asyncio.Event().wait()  # never the reason it ended
        return ""

    async def limits() -> str:
        deadline = time.monotonic() + body.lifetime_s
        while time.monotonic() < deadline:
            await asyncio.sleep(MEMORY_POLL_S)
            if await asyncio.to_thread(_memory_mb, proc.pid) > body.memory_mb:
                return f"it used more than {body.memory_mb} MB of memory and was stopped"
        return f"it ran for {body.lifetime_s:g} s, its time limit, and was stopped"

    tasks = [asyncio.ensure_future(t()) for t in (up, down, errors, limits)]
    reason = "stopped"
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        first = next(iter(done))
        reason = first.result() if not first.cancelled() and first.exception() is None else "the relay failed"
    finally:
        _kill_tree(proc)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), 5)
    said = bytes(tail).decode(errors="replace").strip()[-500:]
    with contextlib.suppress(Exception):  # the caller may be gone already
        await ws.send_json({"exit": proc.returncode, "error": reason + (f": {said}" if said else "")})
        await ws.close()


def _become_subreaper() -> None:
    """Linux: processes a call's code starts and abandons (a daemon that forks away) become this service's
    children rather than init's, so `sweep` finds them."""
    if sys.platform != "linux":
        return
    try:
        import ctypes

        ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0)  # PR_SET_CHILD_SUBREAPER
    except (OSError, AttributeError):
        pass


def _descendants(root: int) -> list[int]:
    children: dict[int, list[int]] = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            ppid = int((entry / "stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        children.setdefault(ppid, []).append(int(entry.name))
    out, stack = [], list(children.get(root, []))
    while stack:
        pid = stack.pop()
        out.append(pid)
        stack.extend(children.get(pid, []))
    return out


# folders of the temporary folder the sweep leaves, because their owner checks them after each call instead (the
# installed packages, `deps.DepsCache.check`): added when that owner starts
SPARE: set[str] = set()
SWEEP_ROUNDS = 20  # tries to end what a call left running before the replica gives up and restarts
SWEEP_GENTLE = 3  # rounds of freezing and killing what /proc shows, before the container's PID 1 ends every process


def _state(pid: int) -> str:
    """A process's state letter ("Z" for a zombie: dead, waiting to be collected), "" when it is gone."""
    try:
        return (Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return ""


def _restart(left: list[int]) -> None:
    """The sweep could not end every process a call left: this replica stops at once, and its container (PID 1,
    restarted by compose or Kubernetes) comes back empty, the kernel killing what was left with it."""
    log.error("sandbox.sweep_failed", processes=len(left), action="the sandbox replica exits to restart clean")
    os._exit(70)


def sweep(
    tmp: Path | None = None, give_up: Callable[[list[int]], None] = _restart, ipc: bool = False
) -> tuple[int, int]:
    """After a call (one at a time): kill every process it left behind and remove everything in the temporary
    folder, and with `ipc` what it left in shared memory and message queues (`clear_ipc`), so the next call, perhaps
    another project's, finds nothing of it (2026-10-29 review, S-2; SEC-9). Returns (processes killed, entries
    removed).

    Round after round until no process of the call is left, dead or alive: the processes /proc shows are frozen
    (SIGSTOP: a frozen process cannot fork) and then killed, and the dead are collected (this service is their
    subreaper). Code that forks a new process and exits, over and over, is never in the list read: after a few
    rounds the service, when it is its container's PID 1 (as in the compose files and the Helm chart), has the
    kernel end every other process of the container at once (kill -1), forks in progress included. If processes
    still live after `SWEEP_ROUNDS`, `give_up` (the replica restarts). Everything in the folder goes, whatever its
    time: a file's modification time is the code's to set."""
    me = os.getpid()
    killed: set[int] = set()
    for attempt in range(SWEEP_ROUNDS):
        _reap(me, 0.05)
        if not _descendants(me):
            break
        if attempt >= SWEEP_GENTLE and me == 1:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(-1, signal.SIGKILL)  # every process this one may signal, but itself and init (itself)
            continue
        frozen: set[int] = set()
        for _ in range(SWEEP_ROUNDS):  # until a read finds none not frozen yet
            new = [p for p in _descendants(me) if p not in frozen and _state(p) not in ("", "Z")]
            if not new:
                break
            for pid in new:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.kill(pid, signal.SIGSTOP)
                frozen.add(pid)
        for pid in frozen:
            try:
                os.kill(pid, signal.SIGKILL)
                killed.add(pid)
            except (ProcessLookupError, PermissionError):
                pass
    _reap(me, 1.0)
    if left := _descendants(me):
        give_up(left)
    removed = 0
    tmp = tmp or Path(tempfile.gettempdir())
    for entry in tmp.iterdir() if tmp.is_dir() else []:
        if entry.name in SPARE and entry.is_dir() and not entry.is_symlink():  # checked by its owner instead
            continue
        try:
            shutil.rmtree(entry) if entry.is_dir() and not entry.is_symlink() else entry.unlink()
            removed += 1
        except OSError:
            pass
    if ipc:
        removed += clear_ipc()
    return len(killed), removed


SHARED_DIRS = (Path("/dev/shm"), Path("/dev/mqueue"))
SYSV_IPC = Path("/proc/sysvipc")
IPC_RMID = 0


def clear_ipc(dirs: Iterable[Path] = SHARED_DIRS, sysvipc: Path = SYSV_IPC) -> int:
    """What a call left that outlives its processes, removed (SEC-9): POSIX shared memory and named semaphores
    (/dev/shm), POSIX message queues (/dev/mqueue) and System V shared memory, semaphore sets and message queues (as
    `ipcrm` does; Linux). The service does it only as its container's PID 1, where the container has an IPC
    namespace of its own (Docker, compose and Kubernetes give it one; the chart sets hostIPC false): elsewhere these
    belong to the whole machine. Returns the objects removed."""
    removed = 0
    for folder in dirs:
        for entry in folder.iterdir() if folder.is_dir() else []:
            try:
                shutil.rmtree(entry) if entry.is_dir() and not entry.is_symlink() else entry.unlink()
                removed += 1
            except OSError:
                pass
    if sys.platform != "linux":
        return removed
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    remove = {
        "shm": lambda ident: libc.shmctl(ident, IPC_RMID, None),
        "sem": lambda ident: libc.semctl(ident, 0, IPC_RMID),
        "msg": lambda ident: libc.msgctl(ident, IPC_RMID, None),
    }
    for kind, rmid in remove.items():
        try:  # a header line, then one object a line: key, id, ...
            rows = (sysvipc / kind).read_text().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            fields = row.split()
            if len(fields) > 1 and fields[1].isdigit() and rmid(int(fields[1])) == 0:
                removed += 1
    return removed


def _reap(me: int, wait_s: float) -> None:
    """Collect the dead: orphans became this process's children (subreaper), and would stay zombies. Killed processes
    die a moment later, and their own dead children are handed to this process as they do."""
    deadline = time.monotonic() + wait_s
    while pids := _descendants(me):
        for pid in pids:
            with contextlib.suppress(ChildProcessError):
                os.waitpid(pid, os.WNOHANG)
        if time.monotonic() >= deadline:
            return
        time.sleep(0.005)


def hide_from_children() -> None:
    """Workspace code runs as this service's own user, and the service is the container's PID 1: without this, that
    code could read AGENTCANVAS_SANDBOX_TOKEN from /proc/1/environ (its own environment has it removed) or ptrace
    this process. A non-dumpable process's /proc files belong to root, so they are closed to it. Linux only."""
    if sys.platform != "linux":
        return
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(4, 0, 0, 0, 0) != 0:  # PR_SET_DUMPABLE, 0
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_DUMPABLE, 0) failed: the service would expose its token")


SHIELDED = (signal.SIGTERM, signal.SIGINT)  # what the service (uvicorn) stops on


def shield_from_children() -> None:
    """Workspace code runs as this service's own user, so it may signal this process: a SIGTERM to PID 1 stopped the
    replica (SEC-9). The signals the service stops on are blocked in every thread and taken by one thread of their
    own, which passes on only those sent from outside the container (the kubelet, `docker stop`: a sender not in this
    PID namespace is pid 0 here), by the service's parent or by itself; any other sender, which is code the service
    runs, is logged and ignored. Signals the service has no handler for, SIGKILL and SIGSTOP included, never reach a
    container's PID 1 from inside it (the kernel's rule): the service must be its container's PID 1, with no init
    before it. Each child starts with no signal blocked (`runners.clear_signal_mask`). Call it before any thread
    starts; Linux only."""
    if sys.platform != "linux":
        return
    signal.pthread_sigmask(signal.SIG_BLOCK, SHIELDED)
    threading.Thread(target=_take_signals, args=(os.getpid(),), name="sandbox-signals", daemon=True).start()


def _take_signals(me: int) -> None:
    while True:
        info = signal.sigwaitinfo(SHIELDED)
        if info.si_pid in (0, me, os.getppid()):
            _pass_on(info.si_signo)
        else:
            log.warning("sandbox.signal_ignored", signal=signal.Signals(info.si_signo).name, sender=info.si_pid)


def _pass_on(signo: int) -> None:
    """What the signal would have done: the main thread's handler (uvicorn's: stop taking calls, finish the running
    one, exit), else the default (exit)."""
    import _thread

    handler = signal.getsignal(signo)
    if handler is signal.SIG_IGN:
        return
    if callable(handler):
        _thread.interrupt_main(signal.Signals(signo))
    else:
        os._exit(128 + signo)


def _is_pid_1() -> bool:
    return os.getpid() == 1


class Slots:
    """The calls (or connectors) this replica runs at once (AGENTCANVAS_SANDBOX_CONCURRENCY, 1 by default), and what
    Prometheus reads of them: slots in use, how long calls waited for one here, calls answered busy."""

    def __init__(self, size: int, registry: CollectorRegistry) -> None:
        self.size, self.used = size, 0
        self._free = asyncio.Semaphore(size)
        self._busy = Gauge("agentcanvas_sandbox_slots_busy", "Slots of this sandbox replica in use", registry=registry)
        Gauge("agentcanvas_sandbox_slots", "Calls this sandbox replica runs at once", registry=registry).set(size)
        self._waited = Histogram(
            "agentcanvas_sandbox_slot_wait_seconds", "How long a call waited here for this replica's slot",
            buckets=(0.01, 0.1, 0.5, 1, 5, 15, 30, 60), registry=registry,
        )  # fmt: skip
        self._rejected = Counter(
            "agentcanvas_sandbox_rejections_total", "Calls this replica answered busy (the API tries again)",
            registry=registry,
        )  # fmt: skip

    def free(self) -> bool:
        return not self._free.locked()

    async def take(self, wait_s: float) -> bool:
        """A slot, waiting up to `wait_s` for one (0: only if one is free now); False when none came."""
        started = time.monotonic()
        try:
            if wait_s <= 0:
                if self._free.locked():
                    raise TimeoutError
                await self._free.acquire()
            else:
                await asyncio.wait_for(self._free.acquire(), wait_s)
        except TimeoutError:
            self._rejected.inc()
            return False
        self.used += 1
        self._busy.set(self.used)
        self._waited.observe(time.monotonic() - started)
        return True

    def release(self) -> None:
        self.used -= 1
        self._busy.set(self.used)
        self._free.release()


def _wait_of(headers: Mapping[str, str]) -> float:
    """How long a call waits here for the slot: what it asks (WAIT_HEADER; the API asks 0 and tries again), never
    more than QUEUE_WAIT_S, which is also the wait of a caller that does not say (an API from before it asked)."""
    try:
        asked = float(headers.get(WAIT_HEADER.lower(), QUEUE_WAIT_S))
    except ValueError:
        asked = QUEUE_WAIT_S
    return min(max(asked, 0.0), QUEUE_WAIT_S) if math.isfinite(asked) else QUEUE_WAIT_S


def create_service(token: str | None = None, run: Callable[..., Any] = _exchange) -> FastAPI:
    secret = token if token is not None else os.environ.get("AGENTCANVAS_SANDBOX_TOKEN", "")
    if len(secret) < 16:
        raise RuntimeError(
            "AGENTCANVAS_SANDBOX_TOKEN (16+ characters) is required: it is what lets the API call this service"
        )
    # one call at a time by default: calls of different projects then never run side by side as the same user, and
    # the sweep after each (AGENTCANVAS_SANDBOX_SWEEP, set in the containers) leaves nothing for the next to find
    concurrency = int(os.environ.get("AGENTCANVAS_SANDBOX_CONCURRENCY", "1"))
    registry = CollectorRegistry()
    slots = Slots(concurrency, registry)
    sweeping = os.environ.get("AGENTCANVAS_SANDBOX_SWEEP") == "1" and concurrency == 1
    if sweeping:
        _become_subreaper()
    ipc = sweeping and _is_pid_1()  # the container's own IPC namespace (`clear_ipc`)
    app = FastAPI(title="AgentCanvas sandbox", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.metrics = registry
    app.state.slots = slots
    app.state.deps = None  # the installed packages (`deps.DepsCache`), made on the first call that lists some

    def packages() -> deps.DepsCache:
        if app.state.deps is None:
            root = Path(tempfile.gettempdir()) / deps.DEPS_DIR
            SPARE.add(root.name)
            app.state.deps = deps.DepsCache(root)
        return app.state.deps

    async def install(body: RunIn) -> Path | None:
        """The call's packages, installed (or kept from an earlier call); None when it lists none. A list this
        service does not take is a 422; a failed install is the call's error (DepsError)."""
        if body.dependencies is None or body.language != "python":
            return None
        wanted = body.dependencies
        try:
            spec = deps.Spec.from_json(wanted.requirements, wanted.index, wanted.max_mb)
        except ValueError as exc:
            raise HTTPException(422, f"dependencies: {exc}") from None
        started = time.monotonic()
        site, kept = await packages().get(spec, wanted.proxy)
        log.info("sandbox.packages", packages=len(spec.requirements), kept=kept,
                 seconds=round(time.monotonic() - started, 3))  # fmt: skip
        return site

    def authorised(request: Request) -> None:
        sent = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(sent.encode(), secret.encode()):
            raise HTTPException(401, "unauthorised")

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """Liveness: the service answers, busy or not."""
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        """Readiness: a slot is free. Kubernetes takes a busy replica out of its Service until the call ends, so new
        calls go to replicas that can take them at once (OPS-9)."""
        if slots.free():
            return JSONResponse({"status": "ready"})
        return JSONResponse({"status": "busy"}, status_code=503)

    @app.websocket("/mcp")
    async def mcp_session(ws: WebSocket) -> None:
        """A local app connector's server, for as long as this connection lasts (`agentcanvas.sandbox.mcp`)."""
        sent = ws.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(sent.encode(), secret.encode()):
            await ws.close(code=1008)
            return
        await ws.accept()
        try:
            body = McpStartIn.model_validate_json(await ws.receive_text())
            packed = base64.b64decode(body.workspace, validate=True)
            if len(packed) > MAX_WORKSPACE_BYTES:
                raise ValueError("the workspace is too large")
        except (ValidationError, ValueError, WebSocketDisconnect, KeyError) as exc:
            with contextlib.suppress(Exception):
                await ws.send_json({"error": f"bad request: {str(exc)[:300]}"})
                await ws.close(code=1003)
            return
        wait = _wait_of(ws.headers)
        if not await slots.take(wait):  # one call or connector at a time, like /run
            with contextlib.suppress(Exception):
                await ws.send_json({"error": f"busy: no free slot within {wait:g} s", "busy": True})
                await ws.close(code=1013)
            return
        work = Path(tempfile.mkdtemp(prefix="ac-mcp-"))
        try:
            try:
                await asyncio.to_thread(unpack_workspace, packed, work)
            except (ValueError, tarfile.TarError, OSError) as exc:
                await ws.send_json({"error": f"bad workspace: {exc}"})
                await ws.close(code=1003)
                return
            await _run_connector(ws, body, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
            if sweeping:
                await asyncio.to_thread(sweep, ipc=ipc)
            if app.state.deps is not None:
                await app.state.deps.check()
            slots.release()

    @app.post("/run", dependencies=[Depends(authorised)])
    async def run_script(body: RunIn, request: Request) -> dict[str, Any]:
        """The child's result (`{"ok": true, "update": …}`), or `{"ok": false, "error": …, "timeout": bool}`.
        When the API stops waiting (its run was cancelled), the code is stopped too."""
        try:
            packed = base64.b64decode(body.workspace, validate=True)
            if len(packed) > MAX_WORKSPACE_BYTES:
                raise ValueError("the workspace is too large")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        wait = _wait_of(request.headers)
        if not await slots.take(wait):  # one call at a time: busy, the API tries again (perhaps another replica)
            raise HTTPException(503, f"busy: no free slot within {wait:g} s")
        try:
            work = Path(tempfile.mkdtemp(prefix="ac-run-"))
            job: asyncio.Future[Any] | None = None
            try:
                try:
                    await asyncio.to_thread(unpack_workspace, packed, work)
                except (ValueError, tarfile.TarError, OSError) as exc:
                    raise HTTPException(422, f"bad workspace: {exc}") from None
                try:
                    site = await install(body)
                except deps.DepsError as exc:
                    return {"ok": False, "error": f"{body.import_path} failed: {deps.REQUIREMENTS_FILE}: {exc}"}
                extra: dict[str, Any] = {"site": site} if site else {}
                if body.language != "python":
                    extra["language"] = body.language
                job = running = asyncio.ensure_future(run(
                    "subprocess", work, body.import_path, body.payload, "", body.timeout_s, body.memory_mb,
                    body.egress_proxy, **extra,
                ))  # fmt: skip
                try:
                    while not running.done():
                        await asyncio.wait([running], timeout=DISCONNECT_POLL_S)
                        if not running.done() and await request.is_disconnected():
                            raise HTTPException(499, "the caller went away")
                    return running.result()
                except TimeoutError:
                    return {"ok": False, "timeout": True, "error": f"ran longer than {body.timeout_s:g} s"}
                except ScriptError as exc:
                    return {"ok": False, "error": str(exc)}
            finally:
                if job is not None and not job.done():  # the caller went away, or this handler was cancelled
                    job.cancel()  # `_exchange` kills the child on the way out
                    await asyncio.gather(job, return_exceptions=True)
                shutil.rmtree(work, ignore_errors=True)
                if sweeping:
                    await asyncio.to_thread(sweep, ipc=ipc)
                if app.state.deps is not None:  # what the call changed of the kept packages goes, never to the next
                    await app.state.deps.check()
        finally:
            slots.release()

    return app


def serve_metrics(app: FastAPI, port: int, addr: str = "0.0.0.0") -> Any:
    """The replica's metrics for Prometheus on a port of their own (AGENTCANVAS_SANDBOX_METRICS_PORT), which a
    NetworkPolicy can open to the scraper without opening /run; nothing there but the slots' figures."""
    from prometheus_client import start_http_server

    return start_http_server(port, addr=addr, registry=app.state.metrics)


def __getattr__(name: str) -> Any:  # `uvicorn agentcanvas.sandbox.service:app` builds the app on first use
    if name == "app":
        hide_from_children()  # the service itself (tests build theirs with create_service)
        shield_from_children()  # before any thread starts: each inherits the blocked signals
        app = create_service()
        if port := os.environ.get("AGENTCANVAS_SANDBOX_METRICS_PORT"):
            serve_metrics(app, int(port))
        globals()["app"] = app
        return app
    raise AttributeError(name)
