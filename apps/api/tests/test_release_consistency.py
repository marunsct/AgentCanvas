"""The release train (OPS-1): one version in every file (scripts/release.py check), a cut that moves it everywhere and
the Unreleased changes into the release's CHANGELOG section, release notes that say how to verify the signatures, a
workflow that publishes only from a v* tag, and a dry run on every pull request. Nothing here publishes or tags."""

from __future__ import annotations

import datetime as dt
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _release() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_script", ROOT / "scripts" / "release.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["release_script"] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


release = _release()


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """The files a release touches, copied: `cut` is never run on the repository."""
    paths = {p.path for p in release.PLACES} | {release.CHART, release.CHANGELOG, f"{release.UPGRADE_NOTES}/index.md"}
    for path in paths:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / path, tmp_path / path)
    return tmp_path


def test_every_file_names_the_same_version():
    assert release.check(ROOT) == []
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "release.py"), "check"], capture_output=True,
                          text=True, check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr


def test_a_file_left_behind_is_named(copy: Path):
    web = copy / "apps" / "web" / "package.json"
    web.write_text(web.read_text().replace(f'"version": "{release.current(copy)}"', '"version": "9.9.9"', 1))
    problems = release.check(copy)
    assert len(problems) == 1 and "apps/web/package.json" in problems[0] and "9.9.9" in problems[0]
    assert release.main(["--root", str(copy), "check"]) == 1


def test_a_tag_must_be_the_files_version_and_have_its_changelog_section(copy: Path):
    version = release.current(copy)
    assert any("not the version" in p for p in release.check(copy, "v99.0.0"))
    assert any("not v<major>" in p for p in release.check(copy, "release-1"))
    chart = copy / release.CHART
    chart.write_text(release.CHART_VERSION.sub(f"version: {version}", chart.read_text()))
    assert release.check(copy, f"v{version}") == []  # CHANGELOG.md has its section


def test_a_cut_moves_the_version_everywhere_and_the_unreleased_changes_into_its_section(copy: Path):
    before = (copy / release.CHANGELOG).read_text()
    unreleased = before.split("## Unreleased\n", 1)[1].split("\n## v", 1)[0].strip()
    changed = release.cut(copy, "99.1.0", dt.date(2027, 1, 15), "A test release")
    assert set(changed) >= {p.path for p in release.PLACES} | {release.CHART, release.CHANGELOG}
    assert release.current(copy) == "99.1.0"
    assert release.check(copy, "v99.1.0") == []  # the chart's own version too
    after = (copy / release.CHANGELOG).read_text()
    assert "## Unreleased\n\n## v99.1.0 — A test release (2027-01-15)\n" in after
    assert release.section(after, "99.1.0") == unreleased
    notes = copy / release.UPGRADE_NOTES / "v99.1.0.md"
    assert notes.is_file() and "# Upgrading to v99.1.0" in notes.read_text()
    assert "| [v99.1.0](v99.1.0.md) | 2027-01-15 |" in (copy / release.UPGRADE_NOTES / "index.md").read_text()
    for refused in ["99.1.0", "99.0.9", "1.2"]:
        with pytest.raises(release.ReleaseError):
            release.cut(copy, refused)


def test_release_candidates_are_cut_in_their_order(copy: Path):
    for version in ["99.0.0-beta", "99.0.0-rc", "99.0.0-rc.9", "99.0.0-rc.10", "99.0.0"]:
        release.cut(copy, version, dt.date(2027, 1, 15))  # rc.10 was "not newer than" rc.9
    for refused in ["99.0.0-rc.11", "98.9.9"]:
        with pytest.raises(release.ReleaseError, match="not newer"):
            release.cut(copy, refused)


def test_a_cut_refuses_files_that_already_disagree(copy: Path):
    docker = copy / "infra" / "Dockerfile.web"
    docker.write_text(docker.read_text().replace('ARG VERSION="', 'ARG VERSION="0.0.1-', 1))
    with pytest.raises(release.ReleaseError, match="disagree"):
        release.cut(copy, "99.0.0")
    assert release.current(copy) != "99.0.0"  # nothing written


def test_the_release_notes_are_the_changelog_section_and_say_how_to_verify():
    version = release.current(ROOT)
    text = release.notes(ROOT, version)
    assert release.section((ROOT / release.CHANGELOG).read_text(), version) in text
    assert f"cosign verify ghcr.io/marunsct/agentcanvas-api:{version}" in text
    assert "release.yml@refs/tags/v" in text and "gh attestation verify" in text
    with pytest.raises(release.ReleaseError):
        release.notes(ROOT, "0.0.0")


def _workflow(name: str) -> dict:
    loaded = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text())
    loaded["on"] = loaded.pop(True, loaded.get("on"))  # YAML 1.1 reads the key `on` as true
    return loaded


def test_the_release_workflow_publishes_only_from_a_tag_and_signs_what_it_publishes():
    wf = _workflow("release.yml")
    assert wf["on"]["push"] == {"tags": ["v*"]} and "pull_request" not in wf["on"]
    assert wf["on"]["workflow_dispatch"]["inputs"]["dry_run"]["default"] is True
    assert wf["permissions"] == {"contents": "read"}  # each job asks for what it needs
    jobs = wf["jobs"]
    check = "\n".join(s.get("run", "") for s in jobs["check"]["steps"])
    assert "scripts/release.py check --tag" in check
    for name in ("publish", "github-release"):
        assert jobs[name]["if"] == "needs.check.outputs.publish == 'true'", name
    pushing = [s for s in jobs["build"]["steps"] if "build-push-action" in s.get("uses", "")]
    assert pushing and "push=${{ needs.check.outputs.publish }}" in pushing[0]["with"]["outputs"]
    assert {e["runner"] for e in jobs["build"]["strategy"]["matrix"]["include"]} == {
        "ubuntu-latest",
        "ubuntu-24.04-arm",
    }
    publish = yaml.safe_dump(jobs["publish"])
    assert "cosign sign --yes" in publish and "attest-build-provenance" in publish
    assert "cosign attest --yes --type cyclonedx" in publish
    assert jobs["publish"]["permissions"]["id-token"] == "write"
    chart = yaml.safe_dump(jobs["chart"])
    assert "helm push" in chart and 'cosign sign --yes "$REGISTRY/charts/agentcanvas@$digest"' in chart
    assert "airgap-bundle.sh" in yaml.safe_dump(jobs["bundle"])
    # a bundle for each architecture the images are built for, and the release takes both
    built = {e["arch"]: e["runner"] for e in jobs["build"]["strategy"]["matrix"]["include"]}
    assert {e["arch"]: e["runner"] for e in jobs["bundle"]["strategy"]["matrix"]["include"]} == built
    names = [s["with"] for s in jobs["bundle"]["steps"] if "upload-artifact" in s.get("uses", "")]
    assert names[0]["name"] == "bundle-${{ matrix.arch }}" and "bundle-*" in yaml.safe_dump(jobs["github-release"])
    assert "scripts/release.py notes" in yaml.safe_dump(jobs["github-release"])


def test_the_release_attaches_the_clients_and_the_command_line_and_publishes_them_to_no_registry():
    jobs = _workflow("release.yml")["jobs"]
    steps = jobs["packages"]["steps"]
    assert "if" not in jobs["packages"]  # a dry run builds them too
    assert any(s.get("run") == "scripts/build-packages.sh --out dist/packages" for s in steps)
    attested = next(s for s in steps if "attest-build-provenance" in s.get("uses", ""))
    assert attested["with"]["subject-path"] == "dist/packages/*"
    assert attested["if"] == "needs.check.outputs.publish == 'true'"
    kept = next(s for s in steps if "upload-artifact" in s.get("uses", ""))["with"]["name"]
    release_job = jobs["github-release"]
    download = next(s for s in release_job["steps"] if "download-artifact" in s.get("uses", ""))
    assert kept in download["with"]["pattern"].strip("{}").split(",") and "packages" in release_job["needs"]
    everything = (ROOT / ".github/workflows/release.yml").read_text() + (ROOT / "scripts/build-packages.sh").read_text()
    for publishing in ("npm publish", "uv publish", "twine", "pypi-publish"):
        assert publishing not in everything, publishing
    names = release.notes(ROOT, version := release.current(ROOT))
    for file in (f"agentcanvas_client-{version}", f"agentcanvas_cli-{version}", f"agentcanvas-client-{version}.tgz"):
        assert file in names, file


def test_pull_requests_run_the_release_dry_run_and_lint_the_workflows():
    job = _workflow("ci.yml")["jobs"]["release-dry-run"]
    assert any(s.get("run") == "scripts/ci-release.sh" for s in job["steps"])
    script = (ROOT / "scripts" / "ci-release.sh").read_text()
    for needed in ("release.py check", "release.py notes", "airgap-bundle.sh", "build-packages.sh", "actionlint"):
        assert needed in script, needed
    assert "s_release() { scripts/ci-release.sh; }" in (ROOT / "scripts" / "ci-local.sh").read_text()


def test_the_chart_and_compose_example_default_to_the_released_images():
    values = yaml.safe_load((ROOT / "infra" / "helm" / "agentcanvas" / "values.yaml").read_text())
    for image in ("api", "web"):
        assert values["image"][image]["repository"] == f"{release.REGISTRY}/agentcanvas-{image}"
        assert values["image"][image]["tag"] == ""  # the chart's appVersion: the release's
    env = (ROOT / "infra" / ".env.prod.example").read_text()
    assert f"API_IMAGE={release.REGISTRY}/agentcanvas-api:{release.current(ROOT)}" in env


@pytest.mark.skipif(shutil.which("helm") is None and shutil.which("docker") is None, reason="needs helm or docker")
def test_the_airgap_bundle_holds_every_image_the_chart_and_compose_run(tmp_path: Path):
    version = release.current(ROOT)
    done = subprocess.run([str(ROOT / "scripts" / "airgap-bundle.sh"), version, "--dry-run", "--out", str(tmp_path)],
                          capture_output=True, text=True, timeout=120, check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr
    compose = yaml.safe_load((ROOT / "infra" / "compose.prod.yml").read_text())
    postgres = compose["services"]["postgres"]["image"].split(":-", 1)[1].rstrip("}").split("@")[0]
    for image in (
        f"agentcanvas-api:{version}",
        f"agentcanvas-web:{version}",
        postgres,
        "postgres:17-alpine",
        "edoburu/pgbouncer:",
    ):
        assert "  image  " in done.stdout and image in done.stdout, image
    assert f"chart  agentcanvas-{version}.tgz" in done.stdout
    assert not list(tmp_path.iterdir())  # a dry run writes nothing


FAKE_DOCKER = """#!/bin/sh
echo "$*" >> "$CALLS"
case "$*" in
  "image inspect"*) cat "$ARCH_FILE" ;;
  "pull --platform linux/"*) [ -n "$STUCK" ] || echo "${3#linux/}" > "$ARCH_FILE" ;;
  "save -o "*) echo images > "$3" ;;
esac
"""


@pytest.mark.skipif(shutil.which("helm") is None, reason="needs helm")
def test_the_arm64_bundle_holds_arm64_images_only(tmp_path: Path):
    """On a machine whose images are amd64: each is pulled for arm64, and one that has none stops the bundle."""
    version, arch = release.current(ROOT), tmp_path / "arch"
    (tmp_path / "docker").write_text(FAKE_DOCKER)
    (tmp_path / "docker").chmod(0o755)
    arch.write_text("amd64\n")
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "CALLS": str(tmp_path / "calls"),
           "ARCH_FILE": str(arch), "STUCK": ""}  # fmt: skip
    script = [str(ROOT / "scripts" / "airgap-bundle.sh"), version, "--arch", "arm64", "--out", str(tmp_path / "out")]
    refused = subprocess.run(script, env={**env, "STUCK": "1"}, capture_output=True, text=True, check=False)
    assert refused.returncode == 1 and "is for 'amd64', not arm64" in refused.stderr
    done = subprocess.run(script, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    name = f"agentcanvas-{version}-airgap-arm64.tar"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [name, f"{name}.sha256"]
    subprocess.run(["tar", "-xf", str(tmp_path / "out" / name), "-C", str(tmp_path)], check=True)
    folder = tmp_path / f"agentcanvas-{version}"
    assert (folder / "platform.txt").read_text() == "linux/arm64\n"
    # load.sh: refused on a machine of the other architecture, unless it only passes the images on to a registry
    (tmp_path / "uname").write_text("#!/bin/sh\necho x86_64\n")
    (tmp_path / "uname").chmod(0o755)
    here = subprocess.run([str(folder / "load.sh")], env=env, capture_output=True, text=True, check=False)
    assert here.returncode == 1 and "would not run here" in here.stderr
    there = subprocess.run([str(folder / "load.sh"), "registry.example/ac"], env={**env, "TAG_SUFFIX": "-arm64"},
                           capture_output=True, text=True, check=False)  # fmt: skip
    assert there.returncode == 0, there.stderr
    assert f"push registry.example/ac/agentcanvas-api:{version}-arm64" in (tmp_path / "calls").read_text()


def test_the_guides_say_how_to_verify_install_offline_and_what_is_supported():
    nav = (ROOT / "mkdocs.yml").read_text()
    for page in ("user-guide/releases.md", "user-guide/support-policy.md", "user-guide/upgrade-notes/index.md"):
        assert page in nav and (ROOT / "docs" / page).is_file(), page
    releases = (ROOT / "docs" / "user-guide" / "releases.md").read_text()
    assert "cosign verify" in releases and "./load.sh" in releases and "gh attestation verify" in releases
    policy = (ROOT / "docs" / "user-guide" / "support-policy.md").read_text()
    assert "N-1" in policy and "12 months" in policy and "not offered yet" in policy
    assert "support-policy.md" in (ROOT / ".github" / "SECURITY.md").read_text()
