"""The gates that keep known-vulnerable packages and stale image layers out of a release: the locks hold fixed
versions, the audit script covers every npm tree that ships, CI builds the images the way the local script does, the
Dependabot file is one GitHub accepts, and the backup round trip is wired into both image jobs. Static checks only."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
API = ROOT / "apps" / "api"
CONNECTORS = API / "agentcanvas" / "sandbox" / "connectors"
MASTRA = API / "agentcanvas" / "adapters" / "mastra"


def version(text: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", text)[:3])


def test_the_api_lock_holds_the_releases_that_fix_the_published_advisories():
    """dnspython before 2.9.2 (CVE-2026-128089) and wcmatch before 11.2 (CVE-2026-132276) failed the audit job on
    every pull request."""
    packages = {p["name"]: p["version"] for p in tomllib.loads((API / "uv.lock").read_text())["package"]}
    assert version(packages["dnspython"]) >= (2, 9, 2)
    assert version(packages["wcmatch"]) >= (11, 2)


def test_the_mastra_lock_holds_a_hono_without_the_five_moderate_advisories():
    lock = json.loads((MASTRA / "package-lock.json").read_text())
    assert version(lock["packages"]["node_modules/hono"]["version"]) >= (4, 13, 16)


def test_the_audit_script_checks_the_sandbox_connectors_and_dependabot_watches_them():
    assert (CONNECTORS / "package-lock.json").is_file()
    script = (ROOT / "scripts" / "audit-deps.sh").read_text()
    assert "apps/api/agentcanvas/sandbox/connectors && npm audit" in script
    updates = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())["updates"]
    (entry,) = [u for u in updates if u.get("directory") == "/apps/api/agentcanvas/sandbox/connectors"]
    assert entry["package-ecosystem"] == "npm"
    assert entry["cooldown"]["default-days"] >= 7


def test_dependabot_cooldown_uses_only_the_keys_each_ecosystem_accepts():
    """GitHub rejected the whole file: semver-major-days is not supported for docker, docker-compose and
    github-actions, so none of the updates ran."""
    updates = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())["updates"]
    for u in updates:
        keys = set(u["cooldown"])
        if u["package-ecosystem"] in {"docker", "docker-compose", "github-actions"}:
            assert keys == {"default-days"}, u["package-ecosystem"]
        else:
            assert "semver-major-days" in keys, u["package-ecosystem"]


def test_ci_rebuilds_the_runtime_stage_of_both_images_like_the_local_script_does():
    """A cached `apt-get upgrade` layer from an earlier run would be scanned as if it were current."""
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())
    builds = [s for s in workflow["jobs"]["images"]["steps"] if str(s.get("uses", "")).startswith("docker/build-push")]
    assert len(builds) == 2
    for step in builds:
        assert step["with"]["no-cache-filters"] == "runtime", step["name"]
    assert "--no-cache-filter runtime" in (ROOT / "scripts" / "ci-images.sh").read_text()


def test_the_api_dockerignore_leaves_out_local_state_in_any_directory():
    lines = (ROOT / "infra" / "Dockerfile.api.dockerignore").read_text().split()
    assert {".e2e", ".hypothesis", ".import_linter_cache", "**/*.db", "**/*.db-*"} <= set(lines)
    assert "*.db" not in lines  # matches only at the context root


def test_the_backup_and_restore_round_trip_is_part_of_both_image_jobs():
    """restore.sh was last rehearsed before the API got its own database role: nothing ran it since."""
    local = (ROOT / "scripts" / "ci-images.sh").read_text()
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    for text in (local, ci):
        assert "infra/scripts/backup.sh" in text and "infra/scripts/restore.sh" in text
        assert "DROP TABLE ci_roundtrip" in text
        assert "readyz" in text.split("restore.sh", 1)[1]
    assert local.index("backup.sh") < local.index("prod down -v >/dev/null\n")
