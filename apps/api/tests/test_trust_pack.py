"""The trust pack (docs/trust) names controls by the files, tests, settings, endpoints, commands and Helm values that
carry them out. Each reference must exist, so a page cannot keep pointing at a test that was renamed, a setting that
was dropped or a command that lost its flag. The pack claims no certification it does not have, and the hardening
checklist and `python -m agentcanvas.doctor --security` name the same checks."""

from __future__ import annotations

import importlib.util
import json
import re
import typing
from pathlib import Path

import pytest
import yaml

from agentcanvas import doctor
from agentcanvas.settings import Settings, known_env

ROOT = Path(__file__).resolve().parents[3]
TRUST = ROOT / "docs" / "trust"
PAGES = sorted(TRUST.rglob("*.md"))
NAMES = [str(p.relative_to(TRUST)) for p in PAGES]
# the shorthands the pages use for the API package and its tests (said at the top of each page)
PREFIXES = {"agentcanvas/": ROOT / "apps/api/agentcanvas", "tests/": ROOT / "apps/api/tests"}
TOP = ("apps/", "infra/", "docs/", ".github/", "packages/")
PATH = re.compile(r"`((?:agentcanvas|tests|apps|infra|docs|\.github|packages)/[^`\s<>]*)`")
ENDPOINT = re.compile(r"`(GET|POST|PUT|PATCH|DELETE) (/(?:v1|scim/v2)/[A-Za-z0-9_{}./-]*[A-Za-z0-9_}])")
UNLISTED = {("GET", "/v1/openapi.json")}  # the document itself (api/v1/server.py)
COMMAND = re.compile(r"`python -m (agentcanvas[\w.]*)((?: [^`]+)?)`")
SETTING = re.compile(r"\b(AGENTCANVAS_[A-Z0-9_]*[A-Z0-9])(?:=([A-Za-z0-9_-]+))?")
HELM = re.compile(r"Helm `([A-Za-z][A-Za-z.]*)`")
LINK = re.compile(r"\]\(((?:\.\./|[a-z])[a-z0-9_./-]*\.md)(?:#([a-z0-9-]+))?\)|\]\(#([a-z0-9-]+)\)")
# a claim of a certification, attestation, validation or test the project does not have; allowed only in a line
# that says it is not so
CLAIMS = [
    r"\b(?:SOC 2|ISO(?:/IEC)? \d+) certified\b",
    r"\bHIPAA[- ]compliant\b",
    r"\bAgentCanvas (?:is|has been|was) (?:\w+ )?(?:certified|attested|audited|accredited)\b",
    r"\bSOC 2 (?:Type (?:I|II|1|2) )?report (?:is available|on request)\b",
    r"\bpen(?:etration)?[- ]tested by\b",
]
NEGATION = re.compile(r"\b(?:not|no|none|never)\b", re.I)


def _text(page: Path) -> str:
    return page.read_text()


def _slugs(page: Path) -> set[str]:
    headings = re.findall(r"^#+ (.+)$", page.read_text(), re.M)
    return {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in headings}


def _resolve(token: str) -> Path:
    for prefix, base in PREFIXES.items():
        if token.startswith(prefix):
            return base / token.removeprefix(prefix)
    assert token.startswith(TOP), token
    return ROOT / token


def test_the_pack_is_on_the_site_and_the_security_page_leads_to_it():
    nav = str(yaml.safe_load((ROOT / "mkdocs.yml").read_text().replace("!!python", "#"))["nav"])
    assert len(PAGES) >= 11, NAMES
    for name in NAMES:
        assert f"trust/{name}" in nav, name
    compliance = (ROOT / "docs/user-guide/security.md").read_text().split("## Compliance", 1)[1].split("\n## ", 1)[0]
    for page in ("index", "soc2", "iso27001", "iso42001", "hipaa", "shared-responsibility", "hardening", "crypto"):
        assert f"../trust/{page}.md" in compliance, page


@pytest.mark.parametrize("page", PAGES, ids=NAMES)
def test_links_lead_to_pages_and_headings_that_exist(page: Path):
    for link, anchor, own in LINK.findall(_text(page)):
        target = (page.parent / link).resolve() if link else page
        assert target.is_file(), (page.name, link)
        if anchor or own:
            assert (anchor or own) in _slugs(target), (page.name, link, anchor or own)


@pytest.mark.parametrize("page", PAGES, ids=NAMES)
def test_every_file_and_test_named_exists(page: Path):
    for token in PATH.findall(_text(page)):
        path, _, test = token.partition("::")
        target = _resolve(path)
        assert target.exists(), (page.name, token)
        if test:
            assert re.search(rf"^(?:async )?def {re.escape(test)}\(", target.read_text(), re.M), (page.name, token)


@pytest.mark.parametrize("page", PAGES, ids=NAMES)
def test_every_setting_named_is_read_and_its_value_is_allowed(page: Path):
    known, fields = known_env(), Settings.model_fields
    for name, value in SETTING.findall(_text(page)):
        assert name in known, (page.name, name)
        field = fields.get(name.removeprefix("AGENTCANVAS_").lower())
        if not value or field is None:
            continue
        if typing.get_origin(field.annotation) is typing.Literal:
            assert value in typing.get_args(field.annotation), (page.name, name, value)
        elif field.annotation is bool:
            assert value in ("true", "false"), (page.name, name, value)


def _paths() -> set[tuple[str, str]]:
    doc = json.loads((ROOT / "packages" / "ir-schema" / "openapi.json").read_text())
    return {
        (m.upper(), re.sub(r"\{[^}]*\}", "{}", p))
        for p, item in doc["paths"].items()
        for m in item
        if m in ("get", "post", "put", "patch", "delete")
    }


def test_every_endpoint_named_exists():
    known = _paths() | UNLISTED
    named = {(page.name, m, re.sub(r"\{[^}]*\}", "{}", p)) for page in PAGES for m, p in ENDPOINT.findall(_text(page))}
    assert len(named) > 20
    assert not {n for n in named if n[1:] not in known}, sorted(n for n in named if n[1:] not in known)


def test_every_command_named_has_its_module_subcommands_and_flags():
    seen = 0
    for page in PAGES:
        for module, args in COMMAND.findall(_text(page)):
            spec = importlib.util.find_spec(module)
            assert spec is not None and spec.origin, (page.name, module)
            source = Path(spec.origin).read_text()
            for word in args.split():
                if word.startswith("--"):
                    assert f'"{word}"' in source, (page.name, module, word)
                elif re.fullmatch(r"[a-z]+", word):
                    assert f'"{word}"' in source, (page.name, module, word)
            seen += 1
    assert seen > 10


def test_every_helm_value_named_is_in_the_chart():
    values = yaml.safe_load((ROOT / "infra/helm/agentcanvas/values.yaml").read_text())
    named = {key for page in PAGES for key in HELM.findall(_text(page))}
    assert named
    for key in named:
        node = values
        for part in key.split("."):
            assert isinstance(node, dict) and part in node, key
            node = node[part]


def test_the_hardening_checklist_and_the_doctor_name_the_same_checks():
    """Each item the settings show has a line in `python -m agentcanvas.doctor --security`, and each line an item."""
    rows = [line for line in _text(TRUST / "hardening.md").splitlines() if re.match(r"\| H\d+ \|", line)]
    ids = [int(re.match(r"\| H(\d+) ", row).group(1)) for row in rows]  # type: ignore[union-attr]
    assert ids == list(range(1, len(ids) + 1)), ids
    in_doc = {name for row in rows for name in re.findall(r"`([a-z -]+)`", row.rstrip(" |").rsplit("|", 1)[1])}
    checks = {check(Settings(), {}).name for check in doctor.SECURITY_CHECKS}
    assert checks <= in_doc, checks - in_doc
    assert in_doc <= checks | {"database"}, in_doc - checks


def test_no_page_claims_a_certification_the_project_does_not_have():
    for page in [*PAGES, ROOT / "docs/user-guide/security.md"]:
        for line in _text(page).splitlines():
            for claim in CLAIMS:
                if re.search(claim, line):
                    assert NEGATION.search(line), (page.name, line)
    said = _text(TRUST / "index.md").split("## What the project does not have", 1)[1].split("\n## ", 1)[0]
    for missing in ("SOC 2", "ISO/IEC 27001", "penetration test", "FIPS 140"):
        assert missing in said, missing


def test_what_the_project_has_not_decided_is_said_plainly():
    """A visitor reads what is offered today; what the owner still has to decide is in the owner's checklist."""
    for page in PAGES:
        assert "OWNER" not in _text(page), page.name
    owner = _text(ROOT / "docs/developer/owner-items-2026-12-24.md")
    for item in ("penetration test", "SOC 2", "FIPS 140", "CAIQ", "business associate agreement", "sub-processor"):
        assert item in owner, item
