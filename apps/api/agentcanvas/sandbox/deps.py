"""A project's Python packages in the sandbox (AGENTCANVAS_SANDBOX_DEPENDENCIES): `requirements.txt` at the workspace
root, installed where the code runs (the sandbox service, or a Docker container), never in the API process.

What a project may list is narrow on purpose, so that an install reaches nothing but the operator's index and runs
no code:

- one package a line, pinned to one version (`name==1.2.3`), optionally with `--hash=sha256:<hex>` (one or more,
  on the line or on `\\`-continued lines, as `uv pip compile --generate-hashes` writes them); every line hashed or
  none, and all of them when AGENTCANVAS_SANDBOX_DEPS_REQUIRE_HASHES says so;
- no options (`-r`, `--index-url`, `-e` ...), URLs, paths, extras or environment markers;
- wheels only (no source build runs a package's setup code) and no dependency resolution (`--no-deps`): what is
  installed is exactly what is listed, so the organisation's allow-list sees every package.

The installer is `uv pip install --target` (or `python -m pip` where the image has pip and no uv), with the index
the server names (AGENTCANVAS_SANDBOX_PACKAGE_INDEX) and only it. Over https it goes through the egress proxy with a
credential that admits the index's host and AGENTCANVAS_SANDBOX_PACKAGE_HOSTS, nothing else; a `file:` index is a
folder of wheels the sandbox reads, with no network at all.

Installed packages are kept, by a hash of what was asked (`Spec.key`), so the next call with the same list starts at
once. The sandbox service keeps them in its temporary folder (`DepsCache`), checked before each use and after each
call: code runs as the service's own user, so it could change files there, and a changed set is thrown away rather
than handed to another project (`fingerprint` notices any write, even one that puts the old modification time back,
by the files' change times). The Docker mode mounts each set read-only.

Standard library only: the sandbox service imports it.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import stat
import sys
import tempfile
import uuid
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

REQUIREMENTS_FILE = "requirements.txt"
MAX_PACKAGES = 200
MAX_LINE = 4000
INSTALL_TIMEOUT_S = 300.0  # one install, on top of the call's own time
OUTPUT_TAIL = 2000  # what of the installer's output an error message keeps
DEPS_DIR = ".ac-deps"  # the service's cache, in its temporary folder (spared by the sweep, checked instead)
KEEP = 4  # package sets the sandbox service keeps; the least recently used goes first

_COMMENT = re.compile(r"(?:^|\s)#")  # where one starts; it runs to the end of the line
_NAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")
_VERSION = re.compile(r"^[0-9][A-Za-z0-9.+!_-]*$")
_HASH = re.compile(r"^--hash[=:]sha256:([0-9a-fA-F]{64})$")
_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:\d{1,5})?$")


class DepsError(ValueError):
    """requirements.txt asks for something the sandbox does not install, or the install failed."""


def normalize(name: str) -> str:
    """A package name as indexes compare it (PEP 503): `Foo_Bar.baz` is `foo-bar-baz`."""
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass(frozen=True)
class Requirement:
    name: str  # normalised
    version: str
    hashes: tuple[str, ...] = ()

    def line(self) -> str:
        return f"{self.name}=={self.version}" + "".join(f" --hash=sha256:{h}" for h in self.hashes)


def _logical_lines(text: str) -> Iterable[tuple[int, str]]:
    """(first line number, text) with comments removed and `\\` continuations joined."""
    start, parts = 0, []
    for number, raw in enumerate(text.splitlines(), 1):
        comment = _COMMENT.search(raw)
        line = (raw[: comment.start()] if comment else raw).rstrip()
        if not parts:
            start = number
        if line.endswith("\\"):
            parts.append(line[:-1])
            continue
        parts.append(line)
        joined = " ".join(p.strip() for p in parts).strip()
        parts = []
        if joined:
            yield start, joined
    if parts and (joined := " ".join(p.strip() for p in parts).strip()):
        yield start, joined


def parse(text: str) -> list[Requirement]:
    """The packages `requirements.txt` lists, or DepsError naming the first line the sandbox will not install."""
    out: list[Requirement] = []
    seen: set[str] = set()
    for number, line in _logical_lines(text):
        where = f"line {number}"
        if len(line) > MAX_LINE:
            raise DepsError(f"{where} is too long")
        tokens = line.split()
        first = tokens[0]
        if first.startswith("-"):
            raise DepsError(
                f"{where}: options such as '{first}' are not taken: packages come from the server's package index"
            )
        if "://" in line or first.startswith((".", "/", "~")) or " @ " in f" {line} " or "@" in first:
            raise DepsError(f"{where}: URLs and paths are not taken: name a package and its version (name==1.2.3)")
        if ";" in line:
            raise DepsError(f"{where}: environment markers (;) are not taken: list the packages this sandbox needs")
        if "[" in first:
            raise DepsError(f"{where}: extras ([...]) are not taken: list each package the extra brings, pinned")
        name, sep, version = first.partition("==")
        if not sep or not _NAME.match(name) or not _VERSION.match(version) or "*" in version:
            raise DepsError(f"{where}: '{first}' must pin one version, as name==1.2.3")
        hashes = []
        for token in tokens[1:]:
            m = _HASH.match(token)
            if not m:
                raise DepsError(f"{where}: '{token[:60]}' is not taken (only --hash=sha256:<hex>)")
            hashes.append(m.group(1).lower())
        key = normalize(name)
        if key in seen:
            raise DepsError(f"{where}: '{name}' is listed twice")
        seen.add(key)
        out.append(Requirement(key, version, tuple(dict.fromkeys(hashes))))
        if len(out) > MAX_PACKAGES:
            raise DepsError(f"more than {MAX_PACKAGES} packages")
    if out and len({bool(r.hashes) for r in out}) > 1:
        bare = next(r for r in out if not r.hashes)
        raise DepsError(f"'{bare.name}' has no --hash: give every package its hashes, or none")
    return out


def read(root: Path) -> list[Requirement]:
    """The workspace's packages ([] without a requirements.txt); DepsError when the file is not taken."""
    path = root / REQUIREMENTS_FILE
    if not path.is_file() or path.is_symlink():
        return []
    return parse(path.read_text(errors="replace"))


def check(
    root: Path, *, setting: str, mode: str, index: str, require_hashes: bool = False,
    allowed: list[str] | None = None,
) -> list[dict[str, str]]:  # fmt: skip
    """Workspace problems of `requirements.txt` while the server installs packages (`setting` not "off"): E087 a
    line the sandbox does not take (or no hash where the server needs them), E088 this server cannot install them
    (its script execution mode, no index), E089 a package the organisation does not approve (`allowed`, with
    `setting` "allowlist"). With the setting off the file only goes into exports, so nothing is said."""
    if setting == "off" or not (root / REQUIREMENTS_FILE).is_file():
        return []
    try:
        found = read(root)
    except DepsError as exc:
        return [{"path": REQUIREMENTS_FILE, "code": "E087", "message": f"{exc}; code that runs with it is refused"}]
    if not found:
        return []
    out = []
    if require_hashes and not all(r.hashes for r in found):
        out.append({
            "path": REQUIREMENTS_FILE, "code": "E087",
            "message": "this server installs only packages with their --hash=sha256:... (uv pip compile "
            "--generate-hashes writes them)",
        })  # fmt: skip
    if mode not in ("docker", "remote"):
        out.append({
            "path": REQUIREMENTS_FILE, "code": "E088",
            "message": f"script execution '{mode}' does not install packages, so code that runs with this file is "
            "refused: the server needs docker or remote",
        })  # fmt: skip
    elif not index:
        out.append({
            "path": REQUIREMENTS_FILE, "code": "E088",
            "message": "this server names no package index to install from (AGENTCANVAS_SANDBOX_PACKAGE_INDEX)",
        })  # fmt: skip
    if setting == "allowlist" and allowed is not None:
        out += [
            {"path": REQUIREMENTS_FILE, "code": "E089",
             "message": f"'{p}' is not one of the organisation's approved Python packages (Settings > Policies)"}
            for p in not_allowed(found, allowed)
        ]  # fmt: skip
    return out


def not_allowed(requirements: Iterable[Requirement], allowed: Iterable[str]) -> list[str]:
    """`name==version` of each requirement the allow-list does not name. Entries: `name` (any version) or
    `name==version`; an empty list allows nothing."""
    names: set[str] = set()
    pinned: set[tuple[str, str]] = set()
    for entry in allowed:
        name, sep, version = entry.strip().partition("==")
        if sep:
            pinned.add((normalize(name.strip()), version.strip()))
        elif name.strip():
            names.add(normalize(name.strip()))
    return [f"{r.name}=={r.version}" for r in requirements if r.name not in names and (r.name, r.version) not in pinned]


def check_index(url: str) -> None:
    """ValueError unless `url` is an https index (no query or fragment) or a `file:` folder."""
    parts = urlsplit(url)
    if parts.scheme == "file":
        if not parts.path.startswith("/") or parts.netloc not in ("", "localhost"):
            raise ValueError(f"package index '{url}': a folder of wheels is file:///absolute/path")
        return
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError(f"package index '{url}' must be an https:// address (or file:///path to a folder of wheels)")
    if parts.query or parts.fragment:
        raise ValueError(f"package index '{url}' takes no query or fragment")


def index_hosts(url: str, extra: Iterable[str] = ()) -> list[str]:
    """The egress allow-list an install from `url` needs: the index's host (and port) and the extra hosts."""
    parts = urlsplit(url)
    if parts.scheme == "file" or not parts.hostname:
        return []
    host = parts.hostname + (f":{parts.port}" if parts.port else ":443")
    out = [host]
    for entry in extra:
        h = entry.strip().lower()
        if not _HOST.match(h):
            raise ValueError(f"package host '{h}' is not a host or host:port")
        out.append(h if ":" in h else f"{h}:443")
    return list(dict.fromkeys(out))


def wheels_folder(index: str) -> str | None:
    """The folder of a `file:` index, else None."""
    parts = urlsplit(index)
    return parts.path if parts.scheme == "file" else None


@dataclass(frozen=True)
class Spec:
    """What to install: the checked requirements and where from (`to_json` is what the API sends the service)."""

    requirements: tuple[Requirement, ...]
    index: str
    max_mb: int = 200

    @property
    def require_hashes(self) -> bool:
        return bool(self.requirements) and all(r.hashes for r in self.requirements)

    def lines(self) -> list[str]:
        return [r.line() for r in self.requirements]

    def key(self, *where: str) -> str:
        """Names the installed set: the same list from the same index into the same interpreter."""
        body = json.dumps([sorted(self.lines()), self.index, *where], separators=(",", ":"))
        return hashlib.sha256(body.encode()).hexdigest()[:32]

    def to_json(self) -> dict:
        return {"requirements": self.lines(), "index": self.index, "max_mb": self.max_mb}

    @classmethod
    def from_json(cls, lines: list[str], index: str, max_mb: int) -> Spec:
        """Checked again where it is installed: the lines become the installer's input."""
        check_index(index)
        return cls(tuple(parse("\n".join(lines))), index, max_mb)


# ------------------------------------------------------------------------------------------- installing ----
def installer() -> tuple[str, str]:
    """("uv", its path) or ("pip", this Python); DepsError when the image has neither."""
    if found := shutil.which("uv"):
        return "uv", found
    if importlib.util.find_spec("pip") is not None:
        return "pip", sys.executable
    raise DepsError("the sandbox has no package installer (uv or pip)")


def install_argv(
    tool: str, program: str, python: str, spec: Spec, target: str, requirements: str, proxy: str | None = None,
    wheels: str | None = None,
) -> list[str]:  # fmt: skip
    """The installer's command line: `target` gets exactly the listed wheels, from `spec.index` (or the `wheels`
    folder, with no index), and nothing is built or resolved."""
    if wheels is None:
        wheels = wheels_folder(spec.index)
    source = ["--no-index", "--find-links", wheels] if wheels else ["--index-url", spec.index]
    hashes = ["--require-hashes"] if spec.require_hashes else []
    if tool == "uv":
        return [
            program, "pip", "install", "--python", python, "--target", target, "--no-deps",
            "--no-build", "--no-config", "--no-cache", "--link-mode", "copy", "--quiet", *source, *hashes,
            "-r", requirements,
        ]  # fmt: skip
    return [
        program, "-m", "pip", "install", "--isolated", "--no-input", "--disable-pip-version-check", "--no-cache-dir",
        "--target", target, "--no-deps", "--only-binary=:all:", *source, *hashes,
        *(["--proxy", proxy] if proxy and not wheels else []), "-r", requirements,
    ]  # fmt: skip


def size_mb(root: Path) -> float:
    total = 0
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(dirpath, f)).st_size
    return total / (1024 * 1024)


def seal(root: Path) -> None:
    """Read-only for everyone (a write by mistake fails instead of changing what the next call gets)."""
    for dirpath, dirs, files in os.walk(root, topdown=False):
        for f in files:
            p = os.path.join(dirpath, f)
            if not os.path.islink(p):
                os.chmod(p, 0o444 | (0o111 if os.stat(p).st_mode & 0o100 else 0))
        for d in dirs:
            p = os.path.join(dirpath, d)
            if not os.path.islink(p):
                os.chmod(p, 0o555)
    os.chmod(root, 0o555)


def remove(path: Path) -> None:
    """Delete a set, read-only folders included."""
    if path.is_symlink() or path.is_file():
        with contextlib.suppress(OSError):
            path.unlink()
        return
    if not path.exists():
        return
    for dirpath, _dirs, _files in os.walk(path):  # top down: each folder writable before its entries go
        with contextlib.suppress(OSError):
            # the owner alone, and only until the folder is deleted (0644 would not let it be entered)
            os.chmod(dirpath, 0o700)  # nosemgrep: insecure-file-permissions
    shutil.rmtree(path, ignore_errors=True)


def fingerprint(root: Path) -> str:
    """Changes with any change under `root`: a file written, added, removed, renamed, its mode or times set. A
    file's change time (ctime) cannot be set back by the code that changed it."""
    h = hashlib.sha256()
    for dirpath, dirs, files in os.walk(root):
        dirs.sort()
        for name in [".", *sorted(dirs), *sorted(files)]:
            p = os.path.join(dirpath, name)
            try:
                st = os.lstat(p)
            except OSError:
                h.update(b"?")
                continue
            rel = os.path.relpath(p, root)
            h.update(f"{rel}\0{st.st_ino}\0{st.st_mode}\0{st.st_size}\0{st.st_mtime_ns}\0{st.st_ctime_ns}\n".encode())
    return h.hexdigest()


async def run_installer(argv: list[str], env: dict[str, str], timeout: float, cwd: str | None = None) -> None:
    """Run an install to its end; DepsError with the end of its output when it fails or takes too long."""
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env=env, cwd=cwd, start_new_session=True,
    )  # fmt: skip
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
        raise DepsError(f"installing the packages took longer than {timeout:g} s") from None
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await asyncio.shield(proc.wait())
        raise
    if proc.returncode:
        said = out.decode(errors="replace").strip()[-OUTPUT_TAIL:]
        raise DepsError(f"installing the packages failed: {said or f'exit {proc.returncode}'}")


def installer_env(home: str, proxy: str | None) -> dict[str, str]:
    """What the installer sees: no credentials of the service, the proxy (when the index is reached through it), and
    no Python downloads or config files of its own."""
    env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": home, "LANG": "C.UTF-8",
           "UV_PYTHON_DOWNLOADS": "never", "UV_NO_CONFIG": "1", "PIP_CONFIG_FILE": os.devnull}  # fmt: skip
    if proxy:
        env |= {name: proxy for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY")}
        env |= {"NO_PROXY": "", "no_proxy": ""}
    return env


async def install(spec: Spec, target: Path, *, proxy: str | None, timeout: float = INSTALL_TIMEOUT_S) -> None:
    """Install `spec` into the new folder `target` with this machine's installer and Python, then check its size and
    make it read-only. On any failure `target` is gone."""
    tool, program = installer()
    work = Path(tempfile.mkdtemp(prefix="ac-pip-"))
    try:
        req = work / "requirements.txt"
        req.write_text("\n".join(spec.lines()) + "\n")
        target.mkdir(parents=True)
        argv = install_argv(tool, program, sys.executable, spec, str(target), str(req), proxy)
        await run_installer(argv, installer_env(str(work), proxy), timeout, cwd=str(work))
        used = await asyncio.to_thread(size_mb, target)
        if used > spec.max_mb:
            raise DepsError(f"the packages take {used:.0f} MB installed; this server allows {spec.max_mb} MB")
        await asyncio.to_thread(seal, target)
    except BaseException:
        await asyncio.to_thread(remove, target)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


def where() -> tuple[str, ...]:
    """What else an installed set depends on: the Python it was installed for, and the machine."""
    return (f"{sys.implementation.name}{sys.version_info[0]}.{sys.version_info[1]}", platform.machine(), sys.platform)


class DepsCache:
    """The sandbox service's installed sets, in `root` (in its temporary folder), each checked against the
    fingerprint taken when it was installed; anything else in `root` is removed (`check`)."""

    def __init__(self, root: Path, keep: int = KEEP):
        self.root, self.keep = root, keep
        self._sets: OrderedDict[str, str] = OrderedDict()  # key -> fingerprint, least recently used first
        self._lock = asyncio.Lock()
        self._root_id: tuple[int, int] | None = None
        self._reset()

    def _reset(self) -> None:
        if self.root.is_symlink() or self.root.exists():
            remove(self.root)
        self.root.mkdir(mode=0o700, parents=True)
        st = self.root.lstat()
        self._root_id = (st.st_dev, st.st_ino)
        self._sets.clear()

    async def check(self) -> int:
        """Throw away what changed since it was installed, and whatever else is in the folder; returns how many
        entries went. A replaced folder starts again empty. The sandbox service calls it after every call."""
        async with self._lock:
            return await asyncio.to_thread(self._check)

    def _check(self) -> int:
        try:
            st = self.root.lstat()
            same = stat.S_ISDIR(st.st_mode) and (st.st_dev, st.st_ino) == self._root_id
        except OSError:
            same = False
        if not same:
            gone = len(self._sets)
            self._reset()
            return gone or 1
        gone = 0
        for entry in list(self.root.iterdir()):
            if entry.name not in self._sets:
                remove(entry)
                gone += 1
        for key, print_ in list(self._sets.items()):
            if not print_:  # being installed
                continue
            path = self.root / key
            if not path.is_dir() or path.is_symlink() or fingerprint(path) != print_:
                remove(path)
                del self._sets[key]
                gone += 1
        return gone

    async def get(self, spec: Spec, proxy: str | None, timeout: float = INSTALL_TIMEOUT_S) -> tuple[Path, bool]:
        """The folder holding `spec`'s packages (installed now when it is not kept already), and whether it was
        kept."""
        key = spec.key(*where())
        async with self._lock:
            await asyncio.to_thread(self._check)
            if key in self._sets:
                self._sets.move_to_end(key)
                return self.root / key, True
            while len(self._sets) >= self.keep:
                old, _ = self._sets.popitem(last=False)
                await asyncio.to_thread(remove, self.root / old)
            part = self.root / f"{key}.{uuid.uuid4().hex[:8]}"
            self._sets[part.name] = ""  # spared by `check` while it installs
            try:
                await install(spec, part, proxy=proxy, timeout=timeout)
                path = self.root / key
                part.rename(path)
            finally:
                self._sets.pop(part.name, None)
            self._sets[key] = await asyncio.to_thread(fingerprint, path)
            return path, False
