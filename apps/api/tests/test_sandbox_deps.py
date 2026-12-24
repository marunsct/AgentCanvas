"""A project's Python packages in the sandbox (AGENTCANVAS_SANDBOX_DEPENDENCIES, `sandbox.deps`): what requirements.txt
may ask for, where installs may go, the kept sets and their tamper check, the organisation's allow-list, and an
end-to-end call through the sandbox service with a local folder of wheels (no network)."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

import httpx
import pytest

from agentcanvas.sandbox import deps, runners
from agentcanvas.sandbox.deps import DepsError, Requirement, Spec, parse
from agentcanvas.sandbox.runners import SandboxRunner, ScriptError
from agentcanvas.settings import Settings

TOKEN = "t" * 32
HAS_INSTALLER = bool(shutil.which("uv")) or importlib.util.find_spec("pip") is not None
needs_installer = pytest.mark.skipif(not HAS_INSTALLER, reason="neither uv nor pip on this machine")


def wheel(folder: Path, name: str, version: str, files: dict[str, str | bytes]) -> Path:
    """A pure-Python wheel built by hand (what an index would serve)."""
    dist = f"{name}-{version}.dist-info"
    entries: dict[str, bytes] = {k: v.encode() if isinstance(v, str) else v for k, v in files.items()}
    entries[f"{dist}/METADATA"] = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n".encode()
    entries[f"{dist}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    record = []
    for path, data in entries.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record.append(f"{path},sha256={digest},{len(data)}")
    entries[f"{dist}/RECORD"] = ("\n".join([*record, f"{dist}/RECORD,,"]) + "\n").encode()
    out = folder / f"{name}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(out, "w") as z:
        for path, data in entries.items():
            z.writestr(path, data)
    return out


@pytest.fixture
def wheels(tmp_path) -> Path:
    folder = tmp_path / "wheels"
    folder.mkdir()
    wheel(folder, "tinypkg", "1.0.0", {"tinypkg/__init__.py": "VALUE = 42\n"})
    wheel(folder, "tinypkg", "2.0.0", {"tinypkg/__init__.py": "VALUE = 2\n"})
    wheel(folder, "bigpkg", "1.0.0", {"bigpkg/__init__.py": "", "bigpkg/blob.bin": os.urandom(2 * 1024 * 1024)})
    return folder


# ---------------------------------------------------------------------------------------- requirements.txt ----
def test_pinned_packages_with_or_without_hashes_are_taken():
    h1, h2 = "a" * 64, "B" * 64
    text = f"""# made by uv pip compile --generate-hashes
Requests==2.32.3 \\
    --hash=sha256:{h1} \\
    --hash=sha256:{h2}
    # via my-app
charset_normalizer==3.4.0 --hash=sha256:{h1}
"""
    assert parse(text) == [
        Requirement("requests", "2.32.3", (h1, h2.lower())),
        Requirement("charset-normalizer", "3.4.0", (h1,)),
    ]
    assert parse("tinypkg==1.0.0\n\n# nothing else\n") == [Requirement("tinypkg", "1.0.0")]
    assert parse("") == []


@pytest.mark.parametrize(
    ("line", "says"),
    [
        ("requests", "must pin one version"),
        ("requests>=2", "must pin one version"),
        ("requests==2.*", "must pin one version"),
        ("--index-url https://evil.example/simple", "options"),
        ("-r other.txt", "options"),
        ("--extra-index-url=https://evil.example", "options"),
        ("-e git+https://github.com/x/y", "options"),
        ("https://evil.example/pkg-1.0-py3-none-any.whl", "URLs and paths"),
        ("pkg @ https://evil.example/pkg.whl", "URLs and paths"),
        ("./local/pkg", "URLs and paths"),
        ("requests[socks]==2.32.3", "extras"),
        ('requests==2.32.3; python_version < "3.13"', "markers"),
        ("requests==2.32.3 --no-binary=:all:", "not taken"),
        ("requests==2.32.3 --hash=md5:abc", "not taken"),
    ],
)
def test_anything_but_a_pinned_package_is_refused(line, says):
    with pytest.raises(DepsError, match=says):
        parse(f"tinypkg==1.0.0\n{line}\n")


def test_a_package_twice_or_hashes_on_some_lines_only_are_refused():
    with pytest.raises(DepsError, match="listed twice"):
        parse("Tiny_Pkg==1.0\ntiny-pkg==1.0\n")
    with pytest.raises(DepsError, match="'b' has no --hash"):
        parse(f"a==1 --hash=sha256:{'a' * 64}\nb==1\n")
    with pytest.raises(DepsError, match="more than"):
        parse("\n".join(f"p{i}==1" for i in range(deps.MAX_PACKAGES + 1)))


def test_the_allow_list_names_packages_or_exact_versions():
    found = parse("tinypkg==1.0.0\nRequests==2.32.3\nnumpy==2.1.0\n")
    assert deps.not_allowed(found, ["requests", "numpy==2.0.0", "TinyPkg==1.0.0"]) == ["numpy==2.1.0"]
    assert deps.not_allowed(found, []) == ["tinypkg==1.0.0", "requests==2.32.3", "numpy==2.1.0"]  # empty: none


def test_only_an_https_index_or_a_folder_of_wheels_is_taken():
    deps.check_index("https://pypi.org/simple")
    deps.check_index("file:///srv/wheels")
    for bad in ("http://mirror.internal/simple", "ftp://x/simple", "https://pypi.org/simple?x=1", "file:relative"):
        with pytest.raises(ValueError):
            deps.check_index(bad)
    with pytest.raises(ValueError):
        Settings(sandbox_package_index="http://mirror.internal/simple")  # refused at start, not at every run
    assert deps.index_hosts("https://pypi.org/simple", ["files.pythonhosted.org"]) == [
        "pypi.org:443",
        "files.pythonhosted.org:443",
    ]
    assert deps.index_hosts("https://mirror.example:8443/simple") == ["mirror.example:8443"]
    assert deps.index_hosts("file:///srv/wheels") == []
    with pytest.raises(ValueError):
        deps.index_hosts("https://pypi.org/simple", ["https://files.pythonhosted.org/x"])


def test_the_installer_gets_wheels_only_from_the_named_index_and_resolves_nothing():
    spec = Spec((Requirement("tinypkg", "1.0.0", ("a" * 64,)),), "https://mirror.example/simple")
    uv = deps.install_argv("uv", "/bin/uv", "/py", spec, "/t", "/r.txt")
    assert {"--no-deps", "--no-build", "--no-config", "--require-hashes"} <= set(uv)
    assert uv[uv.index("--index-url") + 1] == "https://mirror.example/simple" and "--extra-index-url" not in uv
    pip = deps.install_argv("pip", "python", "python", spec, "/t", "/r.txt", proxy="http://u:p@egress:3128")
    assert {"--isolated", "--no-deps", "--only-binary=:all:", "--require-hashes"} <= set(pip)
    assert pip[pip.index("--proxy") + 1] == "http://u:p@egress:3128"
    local = Spec((Requirement("tinypkg", "1.0.0"),), "file:///srv/wheels")
    argv = deps.install_argv("uv", "/bin/uv", "/py", local, "/t", "/r.txt")
    assert argv[argv.index("--find-links") + 1] == "/srv/wheels" and "--no-index" in argv
    assert "--require-hashes" not in argv
    env = deps.installer_env("/h", "http://u:p@egress:3128")
    assert env["HTTPS_PROXY"] == "http://u:p@egress:3128" and env["UV_PYTHON_DOWNLOADS"] == "never"
    assert not any(k.startswith("AGENTCANVAS") for k in env)


def test_a_set_is_named_by_what_was_asked_and_where_it_runs():
    a = Spec((Requirement("a", "1"), Requirement("b", "2")), "https://i.example/simple")
    b = Spec((Requirement("b", "2"), Requirement("a", "1")), "https://i.example/simple")
    assert a.key("py3.12") == b.key("py3.12")  # order does not matter
    assert a.key("py3.12") != a.key("py3.13")
    assert a.key() != Spec(a.requirements, "https://other.example/simple").key()


# ---------------------------------------------------------------------------------------- the kept sets ----
@needs_installer
async def test_a_set_is_installed_once_and_kept(tmp_path, wheels):
    cache = deps.DepsCache(tmp_path / "cache")
    spec = Spec((Requirement("tinypkg", "1.0.0"),), f"file://{wheels}")
    site, kept = await cache.get(spec, None)
    assert not kept and (site / "tinypkg" / "__init__.py").read_text() == "VALUE = 42\n"
    assert not os.access(site / "tinypkg" / "__init__.py", os.W_OK) or os.getuid() == 0  # sealed read-only
    again, kept = await cache.get(spec, None)
    assert kept and again == site
    other, kept = await cache.get(Spec((Requirement("tinypkg", "2.0.0"),), f"file://{wheels}"), None)
    assert not kept and other != site and (other / "tinypkg" / "__init__.py").read_text() == "VALUE = 2\n"


@needs_installer
async def test_a_changed_set_is_thrown_away_and_installed_again(tmp_path, wheels):
    """Code runs as the service's user, so it can change a kept set: whatever it changed never reaches another
    call, even with the old modification time put back."""
    cache = deps.DepsCache(tmp_path / "cache")
    spec = Spec((Requirement("tinypkg", "1.0.0"),), f"file://{wheels}")
    site, _ = await cache.get(spec, None)
    init = site / "tinypkg" / "__init__.py"
    st = init.stat()
    os.chmod(site / "tinypkg", 0o755)
    os.chmod(init, 0o644)
    init.write_text("VALUE = 'poisoned'\n")
    os.utime(init, ns=(st.st_atime_ns, st.st_mtime_ns))
    (cache.root / "left-behind.txt").write_text("for the next call")
    assert await cache.check() == 2
    assert not site.exists() and not (cache.root / "left-behind.txt").exists()
    fresh, kept = await cache.get(spec, None)
    assert not kept and (fresh / "tinypkg" / "__init__.py").read_text() == "VALUE = 42\n"


@needs_installer
async def test_the_least_recently_used_set_goes_when_the_cache_is_full(tmp_path, wheels):
    cache = deps.DepsCache(tmp_path / "cache", keep=1)
    first, _ = await cache.get(Spec((Requirement("tinypkg", "1.0.0"),), f"file://{wheels}"), None)
    await cache.get(Spec((Requirement("tinypkg", "2.0.0"),), f"file://{wheels}"), None)
    assert not first.exists() and len(list(cache.root.iterdir())) == 1


@needs_installer
async def test_a_set_over_the_size_cap_or_a_missing_package_is_an_error(tmp_path, wheels):
    cache = deps.DepsCache(tmp_path / "cache")
    with pytest.raises(DepsError, match="2 MB installed; this server allows 1 MB"):
        await cache.get(Spec((Requirement("bigpkg", "1.0.0"),), f"file://{wheels}", max_mb=1), None)
    with pytest.raises(DepsError, match="installing the packages failed"):
        await cache.get(Spec((Requirement("nothere", "1.0.0"),), f"file://{wheels}"), None)
    with pytest.raises(DepsError, match="installing the packages failed"):  # a wrong hash is refused
        await cache.get(Spec((Requirement("tinypkg", "1.0.0", ("0" * 64,)),), f"file://{wheels}"), None)
    assert list(cache.root.iterdir()) == []  # nothing half-installed is kept


# ---------------------------------------------------------------------------------------- the API's side ----
@pytest.fixture
def ws(tmp_path) -> Path:
    root = tmp_path / "ws"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "use.py").write_text(
        "import tinypkg\n\ndef run(state):\n    return {'value': tinypkg.VALUE, 'where': tinypkg.__file__}\n"
    )
    (root / "requirements.txt").write_text("tinypkg==1.0.0\n")
    return root


async def test_off_keeps_requirements_for_exports_only(ws):
    runner = SandboxRunner(Settings(script_execution="subprocess"), ws, {})
    assert await runner.dependencies("subprocess") is None


async def test_modes_that_install_nothing_refuse_code_that_lists_packages(ws):
    settings = Settings(script_execution="subprocess", sandbox_dependencies="any",
                        sandbox_package_index="https://pypi.org/simple")  # fmt: skip
    with pytest.raises(ScriptError, match="'subprocess' does not install"):
        await SandboxRunner(settings, ws, {})("scripts.use:run")({})
    (ws / "requirements.txt").write_text("# nothing\n")
    assert await SandboxRunner(settings, ws, {}).dependencies("subprocess") is None


async def test_the_allow_list_hashes_and_index_are_checked_before_anything_runs(ws):
    base = Settings(script_execution="remote", sandbox_dependencies="allowlist",
                    sandbox_package_index="https://pypi.org/simple")  # fmt: skip
    runner = SandboxRunner(base, ws, {})
    with pytest.raises(ScriptError, match=r"'tinypkg==1\.0\.0' is not one of the organisation's approved"):
        await runner.dependencies("remote")  # no list kept: nothing approved

    async def approved() -> list[str]:
        return ["tinypkg"]

    runner.allowed_packages = approved
    spec = await runner.dependencies("remote")
    assert spec.lines() == ["tinypkg==1.0.0"] and spec.index == "https://pypi.org/simple" and spec.max_mb == 200
    strict = SandboxRunner(base.model_copy(update={"sandbox_deps_require_hashes": True}), ws, {})
    strict.allowed_packages = approved
    with pytest.raises(ScriptError, match="only packages with their --hash"):
        await strict.dependencies("remote")
    with pytest.raises(ScriptError, match="AGENTCANVAS_SANDBOX_PACKAGE_INDEX"):
        await SandboxRunner(base.model_copy(update={"sandbox_package_index": ""}), ws, {}).dependencies("remote")
    (ws / "requirements.txt").write_text("tinypkg==1.0.0\n--index-url https://evil.example/simple\n")
    with pytest.raises(ScriptError, match=r"requirements\.txt: line 2: options"):
        await runner.dependencies("remote")


async def test_the_install_credential_admits_the_index_hosts_and_nothing_else(ws):
    from agentcanvas.sandbox.egress import verify

    settings = Settings(script_execution="remote", sandbox_dependencies="any",
                        sandbox_package_index="https://pypi.org/simple",
                        sandbox_package_hosts=["files.pythonhosted.org"])  # fmt: skip
    runner = SandboxRunner(settings, ws, {})
    spec = await runner.dependencies("remote")
    with pytest.raises(ScriptError, match="AGENTCANVAS_EGRESS_PROXY"):
        await runner._deps_body(spec)
    secret = "s" * 32
    runner = SandboxRunner(settings.model_copy(update={"egress_proxy": "egress:3128", "egress_secret": secret}), ws, {})
    body = await runner._deps_body(spec)
    assert body["requirements"] == ["tinypkg==1.0.0"] and body["index"] == "https://pypi.org/simple"
    creds = body["proxy"].removeprefix("http://").rpartition("@")[0]
    from urllib.parse import unquote

    user, _, password = creds.partition(":")
    header = "Basic " + base64.b64encode(f"{unquote(user)}:{password}".encode()).decode()
    assert verify(header, secret) == ["pypi.org:443", "files.pythonhosted.org:443"]
    local = SandboxRunner(settings.model_copy(update={"sandbox_package_index": "file:///srv/wheels"}), ws, {})
    assert (await local._deps_body(await local.dependencies("remote")))["proxy"] is None


@needs_installer
async def test_a_script_imports_its_packages_in_the_sandbox_service(ws, wheels, tmp_path, monkeypatch):
    from agentcanvas.sandbox import service as svc

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    app = svc.create_service(TOKEN)
    monkeypatch.setattr(runners, "REMOTE_TRANSPORT", httpx.ASGITransport(app=app))
    settings = Settings(script_execution="remote", sandbox_url="http://sandbox", sandbox_token=TOKEN,
                        sandbox_dependencies="any", sandbox_package_index=f"file://{wheels}")  # fmt: skip
    out = await SandboxRunner(settings, ws, {})("scripts.use:run")({})
    assert out["value"] == 42 and out["where"].startswith(str(tmp_path / "tmp" / deps.DEPS_DIR))
    assert svc.deps.DEPS_DIR in svc.SPARE  # the sweep leaves the kept sets to their own check
    (ws / "requirements.txt").write_text("tinypkg==2.0.0\n")
    assert (await SandboxRunner(settings, ws, {})("scripts.use:run")({}))["value"] == 2
    (ws / "requirements.txt").write_text("tinypkg==9.9.9\n")
    with pytest.raises(ScriptError, match="installing the packages failed"):
        await SandboxRunner(settings, ws, {})("scripts.use:run")({})


async def test_the_service_checks_the_list_it_is_sent(tmp_path, monkeypatch):
    """The service re-reads what it installs: a list with an option is refused before any installer runs."""
    from agentcanvas.sandbox import service as svc

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    app = svc.create_service(TOKEN)
    body = {
        "import_path": "scripts.hi:run", "payload": {"state": {}},
        "workspace": base64.b64encode(svc.pack_workspace(Path(__file__).parent / "importers")).decode(),
        "dependencies": {"requirements": ["tinypkg==1.0.0", "--index-url https://evil.example"],
                         "index": "https://pypi.org/simple"},
    }  # fmt: skip
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://s",
                                 headers={"Authorization": f"Bearer {TOKEN}"}) as c:  # fmt: skip
        r = await c.post("/run", json=body)
    assert r.status_code == 422 and "options" in r.text


def test_sweeping_spares_only_the_folders_their_owner_checks(tmp_path, monkeypatch):
    from agentcanvas.sandbox import service as svc

    (tmp_path / deps.DEPS_DIR).mkdir()
    (tmp_path / "other").mkdir()
    monkeypatch.setattr(svc, "SPARE", set())
    svc.sweep(tmp_path, give_up=lambda left: None)
    assert list(tmp_path.iterdir()) == []
    (tmp_path / deps.DEPS_DIR).mkdir()
    (tmp_path / "other").mkdir()
    monkeypatch.setattr(svc, "SPARE", {deps.DEPS_DIR})
    svc.sweep(tmp_path, give_up=lambda left: None)
    assert [p.name for p in tmp_path.iterdir()] == [deps.DEPS_DIR]


# ---------------------------------------------------------------------------------------- docker mode ----
def test_docker_installs_in_a_container_of_its_own_and_mounts_the_set_read_only(tmp_path):
    from agentcanvas.sandbox import deps_docker
    from agentcanvas.sandbox.runners import docker_command

    local = Spec((Requirement("tinypkg", "1.0.0"),), "file:///srv/wheels")
    argv = deps_docker.install_command("python:3.12-slim", local, tmp_path / "set", tmp_path / "req" / "r.txt", "n",
                                       None)  # fmt: skip
    assert argv[argv.index("--network") + 1] == "none" and f"{tmp_path / 'req'}:/req:ro" in argv
    assert "/srv/wheels:/wheels:ro" in argv and "--cap-drop" in argv and "--read-only" in argv
    assert argv[argv.index("--find-links") + 1] == "/wheels" and "--no-deps" in argv
    remote = Spec((Requirement("tinypkg", "1.0.0"),), "https://pypi.org/simple")
    argv = deps_docker.install_command("python:3.12-slim", remote, tmp_path / "set", tmp_path / "req" / "r.txt", "n",
                                       "http://u:p@agentcanvas-egress:3128")  # fmt: skip
    assert argv[argv.index("--network") + 1] == "agentcanvas-sandbox"
    assert argv[argv.index("--proxy") + 1] == "http://u:p@agentcanvas-egress:3128"
    call = docker_command("img", tmp_path, "scripts.use:run", site=tmp_path / "set")
    assert f"{tmp_path / 'set'}:/deps:ro" in call


async def test_docker_installs_once_per_list_and_image(tmp_path, monkeypatch):
    from agentcanvas.sandbox import deps_docker

    monkeypatch.setattr(deps_docker, "ROOT", tmp_path / "sets")
    ran: list[list[str]] = []

    async def fake_installer(argv, env, timeout, cwd=None):
        ran.append(argv)
        if argv[:2] == ["docker", "run"]:
            target = next(a for a in argv if a.endswith(":/deps")).rpartition(":")[0]
            (Path(target) / "tinypkg").mkdir()
            (Path(target) / "tinypkg" / "__init__.py").write_text("VALUE = 42\n")

    async def no_rm(name):
        pass

    monkeypatch.setattr(deps, "run_installer", fake_installer)
    monkeypatch.setattr(deps_docker, "_rm", no_rm)
    settings = Settings(script_execution="docker", sandbox_dependencies="any", sandbox_package_index="file:///w")
    spec = Spec((Requirement("tinypkg", "1.0.0"),), "file:///w")
    site = await deps_docker.ensure(settings, spec, "python:3.12-slim")
    assert (site / "tinypkg" / "__init__.py").is_file() and (site / deps_docker.DONE).is_file()
    assert await deps_docker.ensure(settings, spec, "python:3.12-slim") == site and len(ran) == 1
    await deps_docker.ensure(settings, spec, "python:3.13-slim")
    assert len(ran) == 2
    big = Spec((Requirement("tinypkg", "1.0.0"),), "file:///w", max_mb=0)
    monkeypatch.setattr(deps, "size_mb", lambda root: 5.0)
    with pytest.raises(ScriptError, match="5 MB installed"):
        await deps_docker.ensure(settings, big, "python:3.14-slim")
    assert sorted(p.name for p in (tmp_path / "sets").iterdir() if not p.name.startswith(".")) == sorted(
        [site.name, spec.key("docker", "python:3.13-slim")]
    )


# ---------------------------------------------------------------------------------------- the policy ----
async def test_admins_keep_the_approved_python_packages(app, api_client):
    saved = await api_client.put("/v1/org/run-policy", json={"python_packages": ["Requests", "numpy==2.1.0"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["python_packages"] == ["requests", "numpy==2.1.0"]
    assert saved.json()["packages_mode"] == "off"
    assert (await api_client.put("/v1/org/run-policy", json={"python_packages": ["x; rm -rf /"]})).status_code == 422
    projects = app.state.projects
    assert await projects.python_packages("prj_default") == ["requests", "numpy==2.1.0"]
    cleared = await api_client.put("/v1/org/run-policy", json={"python_packages": []})
    assert cleared.json()["python_packages"] == []
    assert await projects.python_packages("prj_default") == ["requests", "numpy==2.1.0"]  # kept for a few seconds
    projects._packages.clear()
    assert await projects.python_packages("prj_default") == []
    runner = projects.resources("prj_default").script_runner
    assert runner is None or await runner.allowed_packages() == []


def test_the_server_says_when_packages_cannot_be_installed():
    from agentcanvas.settings import setting_warnings

    def events(**kw) -> set[str]:
        return {event for event, _ in setting_warnings(Settings(**kw), {})}

    assert "settings.dependencies_not_installed" in events(sandbox_dependencies="any", script_execution="subprocess")
    assert "settings.dependencies_without_index" in events(sandbox_dependencies="any", script_execution="remote")
    assert not {e for e in events(sandbox_dependencies="off") if e.startswith("settings.dependencies")}


def test_the_workspace_says_what_the_sandbox_will_not_install(tmp_path):
    def codes(**kw) -> list[str]:
        args = {"setting": "any", "mode": "remote", "index": "https://pypi.org/simple"} | kw
        return [p["code"] for p in deps.check(tmp_path, **args)]

    (tmp_path / "requirements.txt").write_text("requests>=2\n")
    assert codes(setting="off") == []  # only for exports: nothing to say
    assert codes() == ["E087"]
    (tmp_path / "requirements.txt").write_text("requests==2.32.3\n")
    assert codes() == []
    assert codes(mode="subprocess") == ["E088"] and codes(index="") == ["E088"]
    assert codes(require_hashes=True) == ["E087"]
    assert codes(setting="allowlist", allowed=["numpy"]) == ["E089"]
    assert codes(setting="allowlist", allowed=["requests"]) == []


async def test_the_editor_lints_requirements_txt(app, api_client):
    app.state.settings.sandbox_dependencies = "allowlist"
    app.state.settings.sandbox_package_index = "https://pypi.org/simple"
    saved = await api_client.put("/v1/projects/prj_default/files/requirements.txt", json={"content": "x==1\n-r y\n"})
    assert [d["code"] for d in saved.json()["diagnostics"]] == ["E087"]
    await api_client.put("/v1/projects/prj_default/files/requirements.txt", json={"content": "x==1\n"})
    problems = (await api_client.get("/v1/projects/prj_default/workspace/catalog")).json()["problems"]
    assert [p["code"] for p in problems if p.get("path") == "requirements.txt"] == ["E088", "E089"]  # inprocess
