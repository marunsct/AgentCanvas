"""A project's Python packages in the `docker` script mode (`sandbox.deps`): installed once per list and image by a
container of their own, into a folder on this machine that each call's container mounts read-only.

The install container runs the image's pip with the same limits as a call (no capabilities, read-only root), on the
sandbox network whose only way out is the egress proxy, with a credential that admits the index's hosts and nothing
else; a `file:` index is mounted read-only and the container has no network. It runs as this process's user, so the
folder it fills belongs to this process and calls' containers (user nobody) can only read it.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
import uuid
from pathlib import Path

from agentcanvas.sandbox import deps
from agentcanvas.sandbox.runners import QUEUE_WAIT_S, ScriptError
from agentcanvas.settings import Settings

ROOT = Path(tempfile.gettempdir()) / "agentcanvas-sandbox-deps"
DONE = ".ac-installed"  # written last: a set without it is an install that did not finish
_locks: dict[str, asyncio.Lock] = {}


def install_command(
    image: str, spec: deps.Spec, target: Path, requirements: Path, name: str, proxy: str | None,
    options: list[str] | tuple[str, ...] = (),
) -> list[str]:  # fmt: skip
    """`docker run` for one install (`--rm`; `ensure` removes it by name when the install is cut short)."""
    from agentcanvas.sandbox.docker_egress import NETWORK

    wheels = deps.wheels_folder(spec.index)
    mounts = ["-v", f"{target}:/deps", "-v", f"{requirements.parent}:/req:ro"]
    if wheels:
        mounts += ["-v", f"{wheels}:/wheels:ro"]
    env = [a for k, v in deps.installer_env("/tmp", proxy).items() if k != "PATH" for a in ("-e", f"{k}={v}")]
    pip = deps.install_argv("pip", "python", "python", spec, "/deps", f"/req/{requirements.name}", proxy,
                            "/wheels" if wheels else None)  # fmt: skip
    return [
        "docker", "run", "--rm", "--name", name, "--user", f"{os.getuid()}:{os.getgid()}",
        "--network", "none" if wheels or not proxy else NETWORK, *env,
        "--memory", "1024m", "--cpus", "1", "--pids-limit", "64", "--read-only", "--tmpfs", "/tmp:size=1024m",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--ipc", "private", *options, *mounts,
        image, *pip,
    ]  # fmt: skip


async def _proxy(settings: Settings, spec: deps.Spec) -> str | None:
    if deps.wheels_folder(spec.index):
        return None
    from agentcanvas.sandbox import docker_egress
    from agentcanvas.sandbox.egress import proxy_url

    try:
        hosts = deps.index_hosts(spec.index, settings.sandbox_package_hosts)
        address = settings.egress_proxy or await docker_egress.ensure(settings)
    except ValueError as exc:
        raise ScriptError(str(exc)) from None
    except docker_egress.EgressUnavailable as exc:
        raise ScriptError(f"{deps.REQUIREMENTS_FILE} lists packages, but {exc}") from None
    return proxy_url(address, hosts, docker_egress.secret(settings), deps.INSTALL_TIMEOUT_S + QUEUE_WAIT_S + 10)


async def ensure(settings: Settings, spec: deps.Spec, image: str, options: list[str] | tuple[str, ...] = ()) -> Path:
    """The folder holding `spec`'s packages for `image`, installed now when this machine has none yet."""
    key = spec.key("docker", image)
    target = ROOT / key
    if (target / DONE).is_file():
        return target
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        if (target / DONE).is_file():
            return target
        ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        part = ROOT / f".{key}.{uuid.uuid4().hex[:8]}"
        req = ROOT / f".req-{uuid.uuid4().hex[:8]}"
        part.mkdir()
        req.mkdir()
        name = f"ac-pip-{uuid.uuid4().hex[:12]}"
        try:
            (req / "requirements.txt").write_text("\n".join(spec.lines()) + "\n")
            argv = install_command(image, spec, part, req / "requirements.txt", name, await _proxy(settings, spec),
                                   options)  # fmt: skip
            try:
                await deps.run_installer(argv, {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                                         deps.INSTALL_TIMEOUT_S)  # fmt: skip
            except deps.DepsError as exc:
                raise ScriptError(f"{deps.REQUIREMENTS_FILE}: {exc}") from None
            finally:  # however it ended, the install container goes
                await asyncio.shield(_rm(name))
            used = await asyncio.to_thread(deps.size_mb, part)
            if used > spec.max_mb:
                raise ScriptError(
                    f"{deps.REQUIREMENTS_FILE}: the packages take {used:.0f} MB installed; this server allows "
                    f"{spec.max_mb} MB"
                )
            (part / DONE).write_text(key)
            await asyncio.to_thread(deps.seal, part)
            if target.exists():
                await asyncio.to_thread(deps.remove, target)
            part.rename(target)
        finally:
            shutil.rmtree(req, ignore_errors=True)
            if part.exists():
                await asyncio.to_thread(deps.remove, part)
    return target


async def _rm(name: str) -> None:
    proc = await asyncio.create_subprocess_exec(
        "docker", "rm", "-f", name, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
    )
    await proc.wait()
