"""The sandbox service (`script_execution = "remote"`): workspace code runs in a container of its own."""

from __future__ import annotations

import asyncio
import base64
import io
import os
import sys
import tarfile
from pathlib import Path

import httpx
import pytest

from agentcanvas.sandbox import runners
from agentcanvas.sandbox.runners import SandboxRunner, ScriptError
from agentcanvas.sandbox.service import (
    WorkspaceTooLarge,
    create_service,
    pack_workspace,
    unpack_workspace,
)
from agentcanvas.settings import Settings

TOKEN = "t" * 32


@pytest.fixture
def remote(tmp_path, monkeypatch):
    """A SandboxRunner in remote mode talking to an in-process service."""
    ws = tmp_path / "ws"
    (ws / "scripts").mkdir(parents=True)
    (ws / "scripts" / "hi.py").write_text("def run(state):\n    return {'out': 'hi ' + state['who']}\n")
    (ws / "scripts" / "peek.py").write_text(
        "import os\n"
        "def run(state):\n"
        "    return {'out': sorted(os.listdir('/'))[:0] or [os.environ.get('SECRET', 'no secret'), "
        "os.path.exists('/data/workspaces')]}\n"
    )
    (ws / "scripts" / "slow.py").write_text("import time\ndef run(state):\n    time.sleep(30)\n")
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("[core]\n")
    service = create_service(TOKEN)
    monkeypatch.setattr(runners, "REMOTE_TRANSPORT", httpx.ASGITransport(app=service))
    settings = Settings(script_execution="remote", sandbox_url="http://sandbox", sandbox_token=TOKEN)
    return SandboxRunner(settings, ws, {}), ws, settings, service


async def test_a_script_runs_in_the_service(remote):
    runner, *_ = remote
    assert await runner("scripts.hi:run")({"who": "Ada"}) == {"out": "hi Ada"}


async def test_the_service_sees_only_what_it_was_sent(remote, monkeypatch):
    runner, *_ = remote
    monkeypatch.setenv("SECRET", "top-secret")  # the API's environment never reaches the child
    out = await runner("scripts.peek:run")({})
    assert out == {"out": ["no secret", False]}


async def test_errors_and_timeouts_come_back(remote):
    runner, ws, *_ = remote
    (ws / "sandbox.json").write_text('{"timeout_s": 1}')
    with pytest.raises(TimeoutError, match="ran longer than 1 s"):
        await runner("scripts.slow:run")({})
    with pytest.raises(ScriptError, match="not found"):
        await runner("scripts.nope:run")({})


async def test_the_token_is_checked(remote, monkeypatch):
    _, ws, settings, _ = remote
    bad = SandboxRunner(settings.model_copy(update={"sandbox_token": "x" * 32}), ws, {})
    with pytest.raises(ScriptError, match="answered 401"):
        await bad("scripts.hi:run")({"who": "x"})


async def test_remote_mode_needs_its_settings(remote):
    _, ws, settings, _ = remote
    bare = SandboxRunner(settings.model_copy(update={"sandbox_url": None}), ws, {})
    with pytest.raises(ScriptError, match="SANDBOX_URL"):
        await bare("scripts.hi:run")({"who": "x"})


async def test_an_unreachable_service_is_a_script_error(remote, monkeypatch):
    """After the wait for a free sandbox: a refused connection is also what every replica busy looks like in
    Kubernetes (none is ready), so it is tried again for QUEUE_WAIT_S first (test_sandbox_capacity)."""
    _, ws, settings, _ = remote

    def refuse(request):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(runners, "QUEUE_WAIT_S", 0.3)
    monkeypatch.setattr(runners, "REMOTE_TRANSPORT", httpx.MockTransport(refuse))
    with pytest.raises(ScriptError, match="not reachable"):
        await SandboxRunner(settings, ws, {})("scripts.hi:run")({"who": "x"})


def test_the_service_refuses_to_start_without_a_token():
    with pytest.raises(RuntimeError, match="SANDBOX_TOKEN"):
        create_service("short")


def test_packing_skips_git_and_unpacking_refuses_escapes(tmp_path):
    ws = tmp_path / "ws"
    (ws / "a").mkdir(parents=True)
    (ws / "a" / "x.py").write_text("x = 1\n")
    (ws / ".git").mkdir()
    (ws / ".git" / "HEAD").write_text("ref")
    (ws / "link").symlink_to("/etc/passwd")
    packed = pack_workspace(ws)
    out = tmp_path / "out"
    out.mkdir()
    unpack_workspace(packed, out)
    assert [p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()] == ["a/x.py"]

    def tarball(name: str, kind: bytes = tarfile.REGTYPE, link: str = "") -> bytes:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            info = tarfile.TarInfo(name)
            info.type = kind
            info.linkname = link
            data = b"x" if kind == tarfile.REGTYPE else b""
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        return buf.getvalue()

    for bad in (tarball("../evil.py"), tarball("/abs.py"), tarball("l", tarfile.SYMTYPE, "/etc/passwd")):
        with pytest.raises(ValueError, match="plain file"):
            unpack_workspace(bad, out)
    assert not (tmp_path / "evil.py").exists()
    with pytest.raises(WorkspaceTooLarge):
        pack_workspace(ws, limit=1)


async def test_the_service_rejects_a_bad_workspace(remote):
    *_, service = remote
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=service), base_url="http://s", headers={"Authorization": f"Bearer {TOKEN}"}
    ) as c:
        body = {"import_path": "scripts.hi:run", "payload": {}, "workspace": base64.b64encode(b"not a tar").decode()}
        assert (await c.post("/run", json=body)).status_code == 422
        assert (await c.post("/run", json={**body, "import_path": "../../etc:x"})).status_code == 422
        assert (await c.get("/healthz")).json() == {"status": "ok"}
        assert (await c.get("/docs")).status_code == 404


async def test_a_call_whose_caller_went_away_stops_its_code(remote, tmp_path):
    """The API cancelled its run and dropped the connection: the service notices and stops the code, rather than
    leaving it to its time limit with nobody waiting."""
    import json

    *_, ws, _, service = remote
    pid_file = tmp_path / "pid"
    (ws / "scripts" / "sleepy.py").write_text(
        f"import os, pathlib, time\ndef run(state):\n    pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
        "    time.sleep(60)\n"
    )
    body = json.dumps({"import_path": "scripts.sleepy:run", "payload": {"state": {}},
                       "workspace": base64.b64encode(pack_workspace(ws)).decode()}).encode()  # fmt: skip
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": "/run",
             "raw_path": b"/run", "query_string": b"", "scheme": "http", "server": ("sandbox", 80),
             "headers": [(b"authorization", f"Bearer {TOKEN}".encode()),
                         (b"content-type", b"application/json")]}  # fmt: skip
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        while not pid_file.exists():  # the caller hangs up once the code is running
            await asyncio.sleep(0.05)
        return {"type": "http.disconnect"}

    async def send(message):
        pass

    await asyncio.wait_for(service(scope, receive, send), 20)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)


SWEEP_PROBE = """
import os, subprocess, sys, time
from pathlib import Path
from agentcanvas.sandbox import service

service._become_subreaper()
tmp = Path(sys.argv[1])
started = time.time()
(tmp / "left-behind.txt").write_text("another project's data")
(tmp / "backdated.txt").write_text("another project's data")
os.utime(tmp / "backdated.txt", (1, 1))  # M1: the code sets its files' times; the sweep must not trust them
# code that forks a daemon away (double fork): without a subreaper it would belong to init and live on
child = subprocess.Popen([sys.executable, "-c",
    "import os, subprocess, sys; subprocess.Popen(['sleep', '300'], start_new_session=True,"
    " stdout=open(sys.argv[1], 'w')); os._exit(0)", str(tmp / 'pid')])
child.wait()
time.sleep(0.3)
orphans = service._descendants(os.getpid())
killed, removed = service.sweep(tmp)
time.sleep(0.2)
print(len(orphans), killed, removed, len(service._descendants(os.getpid())),
      (tmp / "left-behind.txt").exists() or (tmp / "backdated.txt").exists())
"""


@pytest.mark.skipif(not __import__("sys").platform.startswith("linux"), reason="the sweep reads /proc")
def test_the_sweep_after_a_call_leaves_nothing_for_the_next(tmp_path):
    """S-2: calls of different projects share the sandbox container's user. One call at a time, and after each the
    service kills what the code left running (a daemon included) and removes what it wrote to the temporary folder."""
    import subprocess
    import sys

    probe = subprocess.run([sys.executable, "-c", SWEEP_PROBE, str(tmp_path)], capture_output=True, text=True,
                           timeout=30, check=False)  # fmt: skip
    assert probe.returncode == 0, probe.stderr
    orphans, killed, removed, left, file_left = probe.stdout.split()
    assert int(orphans) >= 1 and int(killed) >= 1 and left == "0"  # the daemon was this service's, and is gone
    assert int(removed) >= 2 and file_left == "False"


# H2: code that forks a new process and exits, over and over, is never in the list a one-pass sweep read. Each
# process sleeps a little and counts itself in memory shared with the probe, which so knows whether the chain still
# runs without reading /proc (where it is easily missed: the very thing under test). The chain shares one process
# group, which the probe kills at the end whatever the sweep did.
FORK_RUNNER = """
import mmap, os, signal, struct, sys, time
from pathlib import Path
from agentcanvas.sandbox import service

service._become_subreaper()
shared = mmap.mmap(-1, 8)


def count():
    return struct.unpack("q", shared[:8])[0]


chain = os.fork()
if chain == 0:
    os.setsid()
    for i in range(20000):
        time.sleep(0.002)
        if os.fork():
            os._exit(0)
        shared[:8] = struct.pack("q", i + 1)
    os._exit(0)
time.sleep(0.3)
started = count() > 0
gave_up = []
service.sweep(Path(sys.argv[1]), give_up=gave_up.append)
after = count()
time.sleep(0.5)
print(os.getpid() == 1, started, bool(gave_up), count() > after)
try:
    os.killpg(chain, signal.SIGKILL)
except ProcessLookupError:
    pass
"""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the sweep reads /proc")
def test_the_sweep_is_not_outrun_by_code_that_keeps_forking(tmp_path):
    """The sweep never reports a clean end while such a chain runs on: a one-pass sweep found nothing to kill and said
    so. Outside its own container (here) the service mostly cannot end the chain and gives up (restarting the
    replica); on a busy machine the chain is slow enough to be caught, and then it is gone."""
    import subprocess

    probe = subprocess.run([sys.executable, "-c", FORK_RUNNER, str(tmp_path)], capture_output=True, text=True,
                           timeout=60, check=False)  # fmt: skip
    assert probe.returncode == 0, probe.stderr
    is_pid_1, started, gave_up, still_running = (word == "True" for word in probe.stdout.split())
    assert not is_pid_1 and started, probe.stdout
    assert gave_up or not still_running, "the sweep reported a clean end, and the chain runs on"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the sweep reads /proc")
def test_the_sandbox_containers_pid_1_ends_a_forking_chain(tmp_path):
    """As its container's PID 1 (here a PID namespace of its own), the service ends the chain and goes on."""
    import shutil
    import subprocess

    unshare = shutil.which("unshare")
    namespace = [unshare, "-rpf", "--mount-proc"] if unshare else []
    if not namespace or subprocess.run([*namespace, "true"], capture_output=True, check=False).returncode:
        if os.environ.get("SANDBOX_TESTS_NEED_NAMESPACES"):  # CI: the PID 1 behaviour must be tested, not skipped
            pytest.fail("no unprivileged PID namespaces here (kernel.apparmor_restrict_unprivileged_userns?)")
        pytest.skip("no unprivileged PID namespaces here")
    probe = subprocess.run([*namespace, sys.executable, "-c", FORK_RUNNER, str(tmp_path)],
                           capture_output=True, text=True, timeout=60, check=False)  # fmt: skip
    assert probe.returncode == 0, probe.stderr
    # PID 1, the chain ran, the sweep did not give up, and nothing of the chain runs on
    assert probe.stdout.split() == ["True", "True", "False", "False"], probe.stdout


def test_a_sweep_that_cannot_end_a_process_restarts_the_replica(monkeypatch, tmp_path):
    """H2: rather than hand the container to the next call with a process of the last one still running."""
    from agentcanvas.sandbox import service as svc

    monkeypatch.setattr(svc, "_descendants", lambda root: [4242])  # never goes away
    monkeypatch.setattr(svc, "_state", lambda pid: "S")
    monkeypatch.setattr(svc, "_reap", lambda me, wait_s: None)
    sent: list[tuple[int, int]] = []
    monkeypatch.setattr(svc.os, "kill", lambda pid, sig: sent.append((pid, sig)))
    gave_up: list[list[int]] = []
    svc.sweep(tmp_path, give_up=gave_up.append)
    assert gave_up == [[4242]]
    assert (4242, svc.signal.SIGSTOP) in sent and (4242, svc.signal.SIGKILL) in sent


async def test_a_busy_sandbox_says_so_instead_of_hanging(monkeypatch):
    """One call at a time per sandbox (S-2): a call that cannot get the slot in time is answered 503, which the API
    reports as "every sandbox was busy", rather than waiting past the API's own timeout."""
    from agentcanvas.sandbox import service as svc

    monkeypatch.setattr(svc, "QUEUE_WAIT_S", 0.2)
    gate = asyncio.Event()

    async def slow(*args, **kwargs):
        await gate.wait()
        return {"ok": True, "update": {}}

    app = create_service(TOKEN, run=slow)
    body = {"import_path": "scripts.hi:run", "payload": {"state": {}}, "workspace": base64.b64encode(
        pack_workspace(__import__("pathlib").Path(__file__).parent / "importers")).decode()}  # fmt: skip
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://s",
                                 headers={"Authorization": f"Bearer {TOKEN}"}) as c:  # fmt: skip
        first = asyncio.create_task(c.post("/run", json=body))
        await asyncio.sleep(0.05)
        second = await c.post("/run", json=body)
        gate.set()
        assert second.status_code == 503 and (await first).status_code == 200


@pytest.mark.skipif(sys.platform != "linux", reason="/proc and prctl are Linux's")
def test_workspace_code_cannot_read_the_services_token_from_proc(tmp_path):
    """Workspace code runs as the sandbox service's own user, and the service is PID 1 of its container: it could read
    AGENTCANVAS_SANDBOX_TOKEN from /proc/1/environ (its own environment has the token removed, the service's not).
    The service makes itself non-dumpable, so its /proc files belong to root."""
    import subprocess

    child = tmp_path / "workspace_code.py"
    child.write_text(
        "import os\n"
        "try:\n"
        "    seen = open(f'/proc/{os.getppid()}/environ').read()\n"
        "    print('READ' if 'AGENTCANVAS_SANDBOX_TOKEN' in seen else 'EMPTY')\n"
        "except PermissionError:\n"
        "    print('DENIED')\n"
    )
    script = tmp_path / "service.py"
    script.write_text(
        "import subprocess, sys\n"
        "from agentcanvas.sandbox import service\n"
        "service.hide_from_children()\n"
        f"print(subprocess.run([sys.executable, {str(child)!r}], capture_output=True, text=True).stdout.strip())\n"
    )
    env = {**os.environ, "AGENTCANVAS_SANDBOX_TOKEN": TOKEN}
    done = subprocess.run(
        [sys.executable, str(script)], env=env, capture_output=True, text=True, timeout=60, check=False
    )
    assert done.stdout.strip() == "DENIED", (done.stdout, done.stderr[-500:])


# ------------------------------------------------------------------------------- SEC-9: hardening ----
@pytest.mark.skipif(sys.platform != "linux", reason="System V IPC and /proc/sysvipc are Linux's")
def test_the_sweep_removes_what_a_call_left_in_shared_memory_and_message_queues(tmp_path):
    """Shared memory segments, semaphore sets and message queues outlive the processes that made them: the next call
    (perhaps another project's, the same user) could read them. The sweep removes them, and the files of /dev/shm and
    /dev/mqueue. Here only the objects this test made are listed, so nothing else of this machine's is touched."""
    import ctypes

    from agentcanvas.sandbox import service as svc

    libc = ctypes.CDLL(None, use_errno=True)
    made = {
        "shm": libc.shmget(0, 4096, 0o1000 | 0o600),  # IPC_PRIVATE, IPC_CREAT
        "sem": libc.semget(0, 1, 0o1000 | 0o600),
        "msg": libc.msgget(0, 0o1000 | 0o600),
    }
    if min(made.values()) < 0:
        pytest.skip("System V IPC is not available here")
    listed = tmp_path / "sysvipc"
    listed.mkdir()
    for kind, ident in made.items():
        (listed / kind).write_text(f"       key      id perms\n         0 {ident:>7}   600\n")
    shm = tmp_path / "shm"
    shm.mkdir()
    (shm / "sem.left-behind").write_bytes(b"x")
    (shm / "psm_secret").write_bytes(b"a secret")
    (shm / "folder").mkdir()
    try:
        assert svc.clear_ipc([shm, tmp_path / "no-mqueue-here"], listed) == 6
        assert list(shm.iterdir()) == []
        for kind, ident in made.items():
            ids = [row.split()[1] for row in Path(f"/proc/sysvipc/{kind}").read_text().splitlines()[1:]]
            assert str(ident) not in ids, kind
    finally:  # had it failed
        libc.shmctl(made["shm"], 0, None)
        libc.semctl(made["sem"], 0, 0)
        libc.msgctl(made["msg"], 0, None)


async def test_the_service_clears_ipc_after_a_call_only_as_its_containers_pid_1(monkeypatch):
    """As PID 1 the service has a container of its own, with its own IPC namespace; anywhere else (a developer's
    machine) shared memory and queues are the machine's, and are left alone."""
    from agentcanvas.sandbox import service as svc

    swept: list[bool] = []
    monkeypatch.setattr(svc, "sweep", lambda ipc=False: swept.append(ipc))
    monkeypatch.setattr(svc, "_become_subreaper", lambda: None)
    monkeypatch.setenv("AGENTCANVAS_SANDBOX_SWEEP", "1")
    body = {"import_path": "scripts.hi:run", "payload": {"state": {}}, "workspace": base64.b64encode(
        pack_workspace(Path(__file__).parent / "importers")).decode()}  # fmt: skip

    async def ok(*args, **kwargs):
        return {"ok": True, "update": {}}

    for pid_1 in (True, False):
        monkeypatch.setattr(svc, "_is_pid_1", lambda pid_1=pid_1: pid_1)
        app = create_service(TOKEN, run=ok)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://s",
                                     headers={"Authorization": f"Bearer {TOKEN}"}) as c:  # fmt: skip
            assert (await c.post("/run", json=body)).status_code == 200
    assert swept == [True, False]


SIGNAL_PROBE = """
import os, signal, subprocess, sys, time
from agentcanvas.sandbox import runners, service

service.shield_from_children()
stopped = []
signal.signal(signal.SIGTERM, lambda signo, frame: stopped.append(signo))  # as uvicorn does
signal.signal(signal.SIGINT, lambda signo, frame: stopped.append(signo))
code = (
    "import os, signal\\n"
    "blocked = [l for l in open('/proc/self/status') if l.startswith('SigBlk:')][0].split()[1]\\n"
    "os.kill(os.getppid(), signal.SIGTERM); os.kill(os.getppid(), signal.SIGINT)\\n"
    "print(int(blocked, 16))\\n"
)
limits = runners._limits(1 << 30, 10)  # what a call's child gets, the signal mask cleared first
child = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, preexec_fn=limits)
time.sleep(0.5)
print("RESULT", "stopped" if stopped else "alive", child.stdout.strip() or child.stderr[-300:], flush=True)
deadline = time.monotonic() + 20
while not stopped and time.monotonic() < deadline:
    time.sleep(0.02)
print("RESULT stopped by", stopped, flush=True)
"""


@pytest.mark.skipif(sys.platform != "linux", reason="sigwaitinfo and /proc are Linux's")
def test_workspace_code_cannot_stop_the_service_with_a_signal(tmp_path):
    """SEC-9: the code runs as the service's user and could send it SIGTERM, which stopped the replica. The service
    ignores the signals it stops on unless they come from outside its container (the kubelet), its parent or itself;
    the code it starts begins with no signal blocked."""
    import signal
    import subprocess

    probe = subprocess.Popen([sys.executable, "-c", SIGNAL_PROBE], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True)  # fmt: skip
    try:
        assert probe.stdout is not None and probe.stderr is not None
        logged = []  # the log goes to stdout too
        while (line := probe.stdout.readline()) and not line.startswith("RESULT"):
            logged.append(line)
        assert line.split() == ["RESULT", "alive", "0"], (line, probe.stderr.read() if probe.poll() is not None else "")
        assert sum("sandbox.signal_ignored" in ln for ln in logged) == 2, logged  # SIGTERM and SIGINT, both ignored
        probe.send_signal(signal.SIGTERM)  # its parent: as the kubelet's, it stops the service
        out, err = probe.communicate(timeout=30)
    finally:
        probe.kill()
    assert out.strip().splitlines()[-1] == f"RESULT stopped by [{int(signal.SIGTERM)}]", (out, err[-500:])


def test_docker_sandboxes_get_their_own_ipc_and_the_configured_runtime_and_seccomp_profile():
    from agentcanvas.sandbox.mcp import McpPolicy, McpServer, docker_mcp_command
    from agentcanvas.sandbox.runners import SECCOMP_PROFILE, docker_command, docker_options

    plain = docker_command("python:3.12-slim", Path("/ws"), "m:f")
    assert plain[plain.index("--ipc") + 1] == "private" and "--runtime" not in plain
    assert not any(a.startswith("seccomp=") for a in plain)  # Docker's default profile, as before
    assert docker_options(Settings()) == []
    hardened = docker_options(Settings(sandbox_docker_runtime="runsc", sandbox_docker_seccomp="agentcanvas"))
    assert hardened == ["--runtime", "runsc", "--security-opt", f"seccomp={SECCOMP_PROFILE}"]
    own = docker_options(Settings(sandbox_docker_seccomp="/etc/agentcanvas/seccomp.json"))
    assert own == ["--security-opt", "seccomp=/etc/agentcanvas/seccomp.json"]
    argv = docker_command("img", Path("/ws"), "m:f", options=hardened)
    assert argv.index("--runtime") < argv.index("img") and f"seccomp={SECCOMP_PROFILE}" in argv
    connector = docker_mcp_command("img", "n", Path("/ws"), McpServer("x", "npx", (), ()), McpPolicy(), "/env",
                                   online=False, options=hardened)  # fmt: skip
    assert connector[connector.index("--ipc") + 1] == "private"
    assert connector.index("--runtime") < connector.index("img")


def test_the_shipped_seccomp_profile_refuses_what_workspace_code_never_needs():
    """Docker's default allow-list for a container without capabilities, less: ptrace and reading or writing
    another process's memory, io_uring, personality changes, new namespaces (clone flags, unshare, setns, clone3)
    and sockets to the host or hypervisor (AF_VSOCK). Anything not listed is refused."""
    import json

    from agentcanvas.sandbox.runners import SECCOMP_PROFILE

    profile = json.loads(SECCOMP_PROFILE.read_text())
    assert profile["defaultAction"] == "SCMP_ACT_ERRNO"
    allowed = {n for rule in profile["syscalls"] if rule["action"] == "SCMP_ACT_ALLOW" and "args" not in rule
               for n in rule["names"]}  # fmt: skip
    for refused in ("ptrace", "process_vm_readv", "process_vm_writev", "io_uring_setup", "io_uring_enter",
                    "personality", "unshare", "setns", "mount", "bpf", "keyctl", "userfaultfd", "kexec_load",
                    "init_module", "perf_event_open", "open_by_handle_at", "pidfd_getfd", "clone",
                    "clone3"):  # fmt: skip
        assert refused not in allowed, refused
    for needed in ("read", "write", "openat", "mmap", "futex", "execve", "wait4", "rt_sigprocmask", "epoll_pwait",
                   "socketpair", "shmget", "prctl", "getrandom", "rseq", "statx", "close_range"):  # fmt: skip
        assert needed in allowed, needed
    by_name = {rule["names"][0]: rule for rule in profile["syscalls"] if "args" in rule or "errnoRet" in rule}
    assert by_name["clone"]["args"] == [{"index": 0, "value": 0x7E020000, "valueTwo": 0, "op": "SCMP_CMP_MASKED_EQ"}]
    assert by_name["clone3"] == {"names": ["clone3"], "action": "SCMP_ACT_ERRNO", "errnoRet": 38}  # ENOSYS
    assert by_name["socket"]["args"] == [{"index": 0, "value": 40, "op": "SCMP_CMP_NE"}]
