#!/usr/bin/env python3
"""The release train's bookkeeping: one version number everywhere, a CHANGELOG section per release, release notes.

    scripts/release.py check                 # every file names the same version (CI, every pull request)
    scripts/release.py check --tag v1.2.3    # ... and it is the tag's, and CHANGELOG.md has its section (release.yml)
    scripts/release.py cut 1.2.3             # write 1.2.3 everywhere, move "Unreleased" into "## v1.2.3 — <date>",
                                             # start the release's upgrade notes; review, commit, tag v1.2.3, push
    scripts/release.py notes 1.2.3           # the GitHub release's text: its CHANGELOG section and how to verify it

Only the standard library: it runs before anything is installed. `--root` points it at another checkout (tests).
The owner cuts and tags releases; pushing the tag runs .github/workflows/release.yml, which publishes.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?$")
REPOSITORY = "marunsct/AgentCanvas"
REGISTRY = "ghcr.io/marunsct"  # images: <registry>/agentcanvas-api, -web; chart: oci://<registry>/charts/agentcanvas


@dataclass(frozen=True)
class Place:
    """A file that names the release, and the pattern whose group 2 is the version (groups 1 and 3 are kept)."""

    path: str
    pattern: re.Pattern[str]
    what: str


def _p(regex: str) -> re.Pattern[str]:
    return re.compile(regex, re.M)


V = r"(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)"
PLACES = (
    Place("apps/api/pyproject.toml", _p(r'(^\[project\][^\[]*?^version = ")' + V + r'(")'), "the API package"),
    Place("apps/api/uv.lock", _p(r'(^name = "agentcanvas"\nversion = ")' + V + r'(")'), "the API's lock file"),
    Place("apps/web/package.json", _p(r'(^  "version": ")' + V + r'(")'), "the web app"),
    Place("infra/helm/agentcanvas/Chart.yaml", _p(r'(^appVersion: ")' + V + r'(")'), "the Helm chart's appVersion"),
    Place("infra/Dockerfile.api", _p(r'(^ARG VERSION=")' + V + r'(")'), "the API image's label"),
    Place("infra/Dockerfile.web", _p(r'(^ARG VERSION=")' + V + r'(")'), "the web image's label"),
    Place("packages/ir-schema/openapi.json", _p(r'(^    "version": ")' + V + r'(")'), "the published API description"),
    Place("infra/.env.prod.example", _p(r"(^API_IMAGE=\S+:)" + V + r"()$"), "compose prod's API image"),
    Place("infra/.env.prod.example", _p(r"(^WEB_IMAGE=\S+:)" + V + r"()$"), "compose prod's web image"),
    Place("docs/user-guide/index.md", _p(r"(as of \*\*v)" + V + r"(\*\*)"), "the user guide's version"),
    Place("packages/cli/pyproject.toml", _p(r'(^\[project\][^\[]*?^version = ")' + V + r'(")'), "the command line"),
    Place("packages/cli/pyproject.toml", _p(r'(^dependencies = \["agentcanvas-client==)' + V + r'(")'), "its client"),
    Place("packages/cli/agentcanvas_cli/__init__.py", _p(r'(^__version__ = ")' + V + r'(")'), "the CLI's --version"),
)
CHART = "infra/helm/agentcanvas/Chart.yaml"
CHART_VERSION = _p(r"(^version: )" + V + r"()$")  # the chart's own version: set to the release's by `cut`
CHANGELOG = "CHANGELOG.md"
UPGRADE_NOTES = "docs/user-guide/upgrade-notes"


class ReleaseError(Exception):
    pass


def found_versions(root: Path) -> list[tuple[Place, str | None]]:
    out = []
    for place in PLACES:
        file = root / place.path
        match = place.pattern.search(file.read_text()) if file.is_file() else None
        out.append((place, match.group(2) if match else None))
    return out


def current(root: Path) -> str:
    """The release the files name (the API package's version is the source)."""
    return found_versions(root)[0][1] or "0.0.0"


def section(changelog: str, version: str) -> str | None:
    """The CHANGELOG section of `version` ("## v1.2.3 — ..." up to the next "## "), without its heading."""
    match = re.search(rf"^## v{re.escape(version)}(?: — [^\n]*)?\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    return match.group(1).strip() if match else None


def check(root: Path, tag: str | None = None) -> list[str]:
    """Problems that stop a release (empty: none)."""
    problems = []
    found = found_versions(root)
    expected = found[0][1]
    for place, version in found:
        if version is None:
            problems.append(f"{place.path}: no version found ({place.what})")
        elif version != expected:
            problems.append(f"{place.path}: {place.what} is {version}, the API package is {expected}")
    chart = (root / CHART).read_text()
    if not (m := CHART_VERSION.search(chart)) or not SEMVER.match(m.group(2)):
        problems.append(f"{CHART}: the chart's version is not semver")
    if tag is not None:
        version = tag.removeprefix("v")
        if not tag.startswith("v") or not SEMVER.match(version):
            problems.append(f"tag {tag} is not v<major>.<minor>.<patch>")
        if version != expected:
            problems.append(f"tag {tag} is not the version the files name ({expected}): run scripts/release.py cut")
        if section((root / CHANGELOG).read_text(), version) is None:
            problems.append(f"{CHANGELOG} has no '## v{version}' section")
        if m and m.group(2) != version:
            problems.append(f"{CHART}: the chart's version is {m.group(2)}, not {version}")
    return problems


def _key(version: str) -> tuple[int, int, int, int, list[tuple[int, int, str]]]:
    """Semver's order: a pre-release sorts before its release, and its numbers as numbers (rc.9 before rc.10)."""
    major, minor, patch = (int(x) for x in version.split("-", 1)[0].split("."))
    pre = version.partition("-")[2]
    parts = [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".") if p]
    return major, minor, patch, 0 if pre else 1, parts


def _sub(text: str, pattern: re.Pattern[str], version: str, path: str) -> str:
    new, n = pattern.subn(lambda m: f"{m.group(1)}{version}{m.group(3)}", text, count=1)
    if n != 1:
        raise ReleaseError(f"{path}: the version was not found where expected")
    return new


def cut(root: Path, version: str, date: dt.date | None = None, title: str = "") -> list[str]:
    """Write `version` into every place, move the Unreleased changes into its CHANGELOG section and start its upgrade
    notes. Returns the files changed. Refuses a version that is not newer, or files that disagree already."""
    if not SEMVER.match(version):
        raise ReleaseError(f"{version} is not <major>.<minor>.<patch>")
    if problems := check(root):
        raise ReleaseError("the files disagree before the cut:\n  " + "\n  ".join(problems))
    if _key(version) <= _key(current(root)):
        raise ReleaseError(f"{version} is not newer than {current(root)}")
    changelog = (root / CHANGELOG).read_text()
    if section(changelog, version) is not None:
        raise ReleaseError(f"{CHANGELOG} already has a v{version} section")
    if not re.search(r"^## Unreleased\n", changelog, re.M):
        raise ReleaseError(f"{CHANGELOG} has no '## Unreleased' section to release")
    texts: dict[str, str] = {}

    def edit(path: str, change: Callable[[str], str]) -> None:
        texts[path] = change(texts.get(path, (root / path).read_text()))

    for place in PLACES:
        edit(place.path, lambda t, p=place: _sub(t, p.pattern, version, p.path))
    edit(CHART, lambda t: _sub(t, CHART_VERSION, version, CHART))
    day = (date or dt.datetime.now(dt.UTC).date()).isoformat()
    heading = f"## v{version} — {title or day}"
    if title:
        heading += f" ({day})"
    edit(CHANGELOG, lambda t: re.sub(r"^## Unreleased\n", f"## Unreleased\n\n{heading}\n", t, count=1, flags=re.M))
    notes = f"{UPGRADE_NOTES}/v{version}.md"
    if not (root / notes).exists():
        texts[notes] = (
            f"# Upgrading to v{version}\n\n"
            "Read this before `helm upgrade` or `docker compose pull` (see [Releases](../releases.md)).\n\n"
            "- **Migrations:** run as usual (the Helm hook Job, compose's `migrate` service).\n"
            "- **Settings:** nothing removed or renamed.\n"
            "- **Breaking changes:** none.\n"
        )
        edit(f"{UPGRADE_NOTES}/index.md", lambda t: _add_index_row(t, version, day))
    for path, text in texts.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    return sorted(texts)


def _add_index_row(index: str, version: str, day: str) -> str:
    row = f"| [v{version}](v{version}.md) | {day} |\n"
    marker = "|---|---|\n"
    if marker not in index:
        raise ReleaseError(f"{UPGRADE_NOTES}/index.md has no table to add the release to")
    return index.replace(marker, marker + row, 1)  # newest first


def notes(root: Path, version: str) -> str:
    """The GitHub release's text."""
    body = section((root / CHANGELOG).read_text(), version)
    if body is None:
        raise ReleaseError(f"{CHANGELOG} has no '## v{version}' section")
    upgrade = f"{UPGRADE_NOTES}/v{version}.md"
    link = f"https://github.com/{REPOSITORY}/blob/v{version}/{upgrade}"
    upgrade_line = f"**Upgrading:** read [the upgrade notes]({link}) first.\n\n" if (root / upgrade).exists() else ""
    image = f"{REGISTRY}/agentcanvas-api:{version}"
    return (
        f"{body}\n\n{upgrade_line}"
        "**Install:** images `" + f"{REGISTRY}/agentcanvas-api:{version}`, `{REGISTRY}/agentcanvas-web:{version}` "
        f"(linux/amd64, linux/arm64); Helm chart `oci://{REGISTRY}/charts/agentcanvas --version {version}`; the "
        f"air-gap bundle `agentcanvas-{version}-airgap.tar` (for linux/arm64 `-airgap-arm64.tar`) below."
        "\n\n"
        "**Clients and command line** (files below, not on PyPI or npm; docs/user-guide/clients.md#from-a-release): "
        f"`agentcanvas_client-{version}-py3-none-any.whl`, `agentcanvas_cli-{version}-py3-none-any.whl`, "
        f"`agentcanvas-client-{version}.tgz`.\n\n"
        "**Verify** (docs/user-guide/releases.md): every image and the chart are signed with Sigstore (keyless, this "
        "repository's release workflow) and carry SLSA build provenance and a CycloneDX bill of materials:\n\n"
        "```bash\n"
        f"cosign verify {image} \\\n"
        f"  --certificate-identity-regexp '^https://github.com/{REPOSITORY}/.github/workflows/release.yml@refs/tags/v' \\\n"
        "  --certificate-oidc-issuer https://token.actions.githubusercontent.com\n"
        f"gh attestation verify oci://{image} --repo {REPOSITORY}\n"
        f"gh attestation verify agentcanvas_client-{version}-py3-none-any.whl --repo {REPOSITORY}\n"
        "sha256sum -c SHA256SUMS --ignore-missing\n"
        "```\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/release.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="every file names the same version")
    c.add_argument("--tag", help="also: the version is this tag's (v1.2.3) and CHANGELOG.md has its section")
    k = sub.add_parser("cut", help="write a new version everywhere and move Unreleased into its section")
    k.add_argument("version")
    k.add_argument("--title", default="", help="the CHANGELOG heading's words (default: the date)")
    k.add_argument("--date", type=dt.date.fromisoformat, help="the release date (default: today, UTC)")
    n = sub.add_parser("notes", help="the GitHub release's text")
    n.add_argument("version")
    sub.add_parser("version", help="the version the files name")
    args = parser.parse_args(argv)
    root: Path = args.root
    try:
        if args.command == "check":
            problems = check(root, args.tag)
            for p in problems:
                print(f"release: {p}", file=sys.stderr)
            if not problems:
                print(f"release: every file names {current(root)}" + (f", the tag's ({args.tag})" if args.tag else ""))
            return 1 if problems else 0
        if args.command == "cut":
            changed = cut(root, args.version, args.date, args.title)
            print("\n".join(changed))
            print(
                f"\nNext: write the upgrade notes ({UPGRADE_NOTES}/v{args.version}.md), run `make schema` and "
                f"`cd apps/web && pnpm gen`, review, commit, then `git tag -s v{args.version} && git push origin "
                f"v{args.version}` (the release workflow publishes)."
            )
            return 0
        if args.command == "notes":
            print(notes(root, args.version))
            return 0
        print(current(root))
        return 0
    except ReleaseError as exc:
        print(f"release: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
