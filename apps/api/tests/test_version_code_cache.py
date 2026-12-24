"""The files of a version's commit, taken from the workspace's history (`workspace/versions.py`): only plain files,
only inside the folder, read-only, checked, held while in use, cleaned up past the limit."""

from __future__ import annotations

import os
import subprocess
import threading

import pytest

from agentcanvas.errors import Unavailable
from agentcanvas.workspace import Workspace, versions
from agentcanvas.workspace.versions import NONE, CodeCache, CodeMissing, uses_code

P = "prj_a"


@pytest.fixture
def ws(tmp_path) -> Workspace:
    return Workspace(tmp_path / "live").ensure()


@pytest.fixture
def cache(tmp_path) -> CodeCache:
    return CodeCache(tmp_path / "versions")


def git(ws: Workspace, *args: str, data: bytes | None = None) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}  # fmt: skip
    done = subprocess.run(["git", *args], cwd=ws.root, input=data, capture_output=True, env=env, check=True)
    return done.stdout.decode().strip()


def commit_of(ws: Workspace, name: str, text: str) -> str:
    ws.write(name, text)
    return ws.head() or ""


def tree_commit(ws: Workspace, *lines: tuple[str, str, str, bytes]) -> str:
    """A commit of a hand-made tree: what a crafted import or a rewritten history could hold."""
    raw = b""
    for mode, _, oid, name in lines:
        raw += mode.lstrip("0").encode() + b" " + name + b"\0" + bytes.fromhex(oid)
    tree = git(ws, "hash-object", "-t", "tree", "-w", "--stdin", "--literally", data=raw)
    return git(ws, "commit-tree", tree, "-m", "made by hand")


def test_a_version_has_its_own_files_and_the_live_ones_go_on(ws, cache):
    one = commit_of(ws, "scripts/say.py", "A = 1\n")
    two = commit_of(ws, "scripts/say.py", "A = 2\n")
    a, b = cache.lease(ws.root, P, one), cache.lease(ws.root, P, two)
    ws.write("scripts/say.py", "A = 3\n")
    assert (a.code.root / "scripts/say.py").read_text() == "A = 1\n"
    assert (b.code.root / "scripts/say.py").read_text() == "A = 2\n"
    assert not (a.code.root / ".git").exists()
    assert {p.name for p in cache.root.iterdir()} == {P}


@pytest.mark.skipif(os.getuid() == 0, reason="root may write anywhere")
def test_the_files_are_read_only(ws, cache):
    root = cache.lease(ws.root, P, commit_of(ws, "scripts/say.py", "A = 1\n")).code.root
    with pytest.raises(PermissionError):
        (root / "scripts/say.py").write_text("A = 9\n")
    with pytest.raises(PermissionError):
        (root / "scripts/new.py").write_text("")


def test_links_submodules_and_hidden_folders_are_left_out(ws, cache, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("the server's own")
    os.symlink(secret, ws.root / "leak.txt")
    os.symlink(tmp_path, ws.root / "out")
    git(ws, "add", "-A")
    git(ws, "update-index", "--add", "--cacheinfo", f"160000,{ws.head()},vendored")
    blob = git(ws, "hash-object", "-w", "--stdin", data=b"hooks\n")
    git(ws, "update-index", "--add", "--cacheinfo", f"100644,{blob},.venv/x.py")
    git(ws, "commit", "-q", "-m", "links")
    root = cache.lease(ws.root, P, ws.head()).code.root
    assert (root / "scripts/example.py").is_file()
    assert not [n for n in ("leak.txt", "out", "vendored", ".venv") if os.path.lexists(root / n)]


@pytest.mark.parametrize("name", [b"..", b"../up.py", b"/abs.py", b"a\\..\\b.py", b".", b"a//b.py"])
def test_a_path_out_of_the_folder_is_refused(ws, cache, tmp_path, name):
    blob = git(ws, "hash-object", "-w", "--stdin", data=b"x\n")
    if name in (b"..", b"."):  # a folder of that name, with a file in it
        inner = git(ws, "mktree", data=f"100644 blob {blob}\tup.py\n".encode())
        commit = tree_commit(ws, ("40000", "tree", inner, name))
    else:
        commit = tree_commit(ws, ("100644", "blob", blob, name))
    with pytest.raises(CodeMissing, match="outside the workspace"):
        cache.lease(ws.root, P, commit)
    assert not list(tmp_path.rglob("up.py")) and not list((cache.root / P).glob("[!.]*"))


def test_a_commit_the_history_does_not_have_is_refused(ws, cache):
    with pytest.raises(CodeMissing, match="publish the workflow again"):
        cache.lease(ws.root, P, "0" * 40)
    for bad in ("HEAD", "--help", "../x", "", "main"):
        with pytest.raises(CodeMissing):
            cache.lease(ws.root, P, bad)
    with pytest.raises(ValueError, match="project"):
        cache.lease(ws.root, "../other", "0" * 40)
    assert cache._held == {}


def test_replaced_objects_are_not_followed(ws, cache):
    one, two = commit_of(ws, "scripts/say.py", "A = 1\n"), commit_of(ws, "scripts/say.py", "A = 2\n")
    git(ws, "replace", one, two)
    assert (cache.lease(ws.root, P, one).code.root / "scripts/say.py").read_text() == "A = 1\n"


@pytest.mark.parametrize("again", ["same process", "another process"])
def test_a_changed_copy_is_thrown_away_and_built_again(ws, cache, again):
    commit = commit_of(ws, "scripts/say.py", "A = 1\n")
    lease = cache.lease(ws.root, P, commit)
    lease.release()
    f = lease.code.root / "scripts/say.py"
    st = f.stat()
    os.chmod(f.parent, 0o755)
    os.chmod(f, 0o644)
    f.write_text("A = 9\n")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))  # the same size and time: only its content tells
    other = cache if again == "same process" else CodeCache(cache.root)
    assert (other.lease(ws.root, P, commit).code.root / "scripts/say.py").read_text() == "A = 1\n"


def test_built_again_it_is_the_same_to_whatever_compares_times(ws, cache):
    commit = commit_of(ws, "scripts/say.py", "A = 1\n")
    lease = cache.lease(ws.root, P, commit)
    before = Workspace(lease.code.root).revision()
    lease.release()
    cache.forget(P)
    assert not lease.code.root.exists()
    assert Workspace(cache.lease(ws.root, P, commit).code.root).revision() == before


def test_the_clean_up_never_takes_a_version_in_use(ws, cache):
    commits = [commit_of(ws, "scripts/data.json", f"{i}" * 500_000) for i in range(4)]
    leases = [cache.lease(ws.root, P, c) for c in commits]
    cache.max_bytes = 900_000  # room for one of them
    assert cache.clean() == 0
    for i, lease in enumerate(leases[:3]):
        lease.release()
        lease.release()  # twice is once
        os.utime(cache._lockfile(P, commits[i]), (i, i))
    elsewhere = CodeCache(cache.root).lease(ws.root, P, commits[0])  # another process runs the oldest
    os.utime(cache._lockfile(P, commits[0]), (0, 0))
    told: list[str] = []
    cache.on_evict.append(lambda _p, commit, _root: told.append(commit))
    assert cache.clean() == 2
    assert told == commits[1:3] and leases[3].code.root.is_dir() and elsewhere.code.root.is_dir()
    assert not leases[1].code.root.exists() and not cache._lockfile(P, commits[1]).exists()
    again = cache.lease(ws.root, P, commits[1])  # and one that went is simply built again
    assert (again.code.root / "scripts/data.json").read_text().startswith("1")


def test_many_at_once_get_one_folder(ws, cache):
    commit = commit_of(ws, "scripts/say.py", "A = 1\n")
    caches = [cache, CodeCache(cache.root)]  # two processes, several runs each
    got: list[versions.Lease] = []
    threads = [threading.Thread(target=lambda c=caches[i % 2]: got.append(c.lease(ws.root, P, commit)))
               for i in range(12)]  # fmt: skip
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(got) == 12 and len({g.code.root for g in got}) == 1
    assert (got[0].code.root / "scripts/say.py").read_text() == "A = 1\n"
    assert not list((cache.root / P).glob(".part-*"))
    [g.release() for g in got]
    assert cache._held == {} and caches[1]._held == {}


def test_a_version_too_large_for_the_limit_is_refused(ws, cache):
    commit = commit_of(ws, "scripts/data.json", "1" * 500_000)
    cache.max_bytes = 1000
    with pytest.raises(Unavailable, match="AGENTCANVAS_VERSION_CODE_MAX_MB"):
        cache.lease(ws.root, P, commit)


def test_a_folder_of_somebody_else_is_not_used(ws, cache, tmp_path):
    cache.root.mkdir()
    os.chmod(cache.root, 0o777)
    with pytest.raises(Unavailable, match="others may write"):
        cache.lease(ws.root, P, ws.head())
    cache.root.rmdir()
    (tmp_path / "theirs").mkdir()
    os.symlink(tmp_path / "theirs", cache.root)
    with pytest.raises(Unavailable):
        cache.lease(ws.root, P, ws.head())


def test_the_empty_folder_needs_no_history(cache, tmp_path):
    root = cache.lease(tmp_path / "nothing here", P, NONE).code.root
    assert root.is_dir() and not list(root.iterdir())


def test_which_workflows_use_workspace_code():
    def ir(node: dict, resources: list | None = None) -> dict:
        return {"nodes": [node], "resources": resources or []}

    plain = {"type": "core.set", "config": {"values": {"out": "run the scripts: now"}}}
    assert not uses_code(ir(plain))
    assert uses_code(ir({"type": "core.script", "config": {"import_path": "scripts.say:run"}}))
    assert uses_code(ir({"type": "acme.custom", "config": {}}))
    inner = {"type": "acme.custom", "config": {}}
    assert uses_code(ir({"type": "core.subgraph", "config": {"workflow": ir(inner)}}))
    assert not uses_code(ir({"type": "core.subgraph", "config": {"workflow": ir(plain)}}))
    assert uses_code(ir(plain, [{"kind": "tool", "config": {"import_path": "org.tools.crm:find"}}]))
    assert uses_code(ir(plain, [{"kind": "mcp", "config": {"transport": "stdio", "command": "npx"}}]))
    assert not uses_code(ir(plain, [{"kind": "mcp", "config": {"transport": "http", "url": "https://x.example"}}]))


def test_a_snapshot_keeps_files_changed_outside_the_editor(ws):
    before = ws.head()
    assert ws.snapshot() == before  # nothing changed: no new commit
    (ws.root / "scripts/say.py").write_text("A = 1\n")
    after = ws.snapshot()
    assert after != before and "A = 1" in git(ws, "show", f"{after}:scripts/say.py")
