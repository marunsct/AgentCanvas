"""Statements in the user guide that the code can check: counts, audit action names, what the local setup starts and
what the product builds. Each one was wrong once."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import export_settings_reference as ref

from agentcanvas.services.audit_sink import SECURITY_ACTIONS

ROOT = Path(__file__).resolve().parents[3]
GUIDE = ROOT / "docs" / "user-guide"
TEMPLATES = ROOT / "apps" / "api" / "agentcanvas" / "registry" / "templates"
# ticket ids of the developer plans (M7-T1, TS9a, E041, S12, G-5, FR-X-10...), which mean nothing to an operator
TICKET = re.compile(r"\b(?:[A-Z]{1,3}\d+[a-z]?(?:-T\d+)?|[A-Z]{1,2}-\d+|FR-X-\d+)\b")


def _runbook(name: str) -> str:
    return next(line for line in (GUIDE / "operations.md").read_text().splitlines() if line.startswith(f"| {name} |"))


def test_every_template_count_matches_the_gallery_and_the_gallery_page_lists_each_one():
    import json

    names = [json.loads(p.read_text())["name"] for p in sorted(TEMPLATES.glob("*.ir.json"))]
    stated = {
        (page.name, int(n))
        for page in GUIDE.glob("*.md")
        for n in re.findall(r"\b(\d+) (?:templates|ready-to-run workflows)\b", page.read_text())
    }
    assert stated and all(n == len(names) for _, n in stated), (len(names), stated)
    listed = set(re.findall(r"^\| \*\*(.+?)\*\* \|", (GUIDE / "templates.md").read_text(), re.M))
    assert set(names) == listed, set(names) ^ listed


def test_the_leaked_secret_runbook_names_audit_actions_that_exist():
    """Reads are never audited and actions are named after routes: an operator who searched for `secret.read` found
    nothing and could conclude the secret was never read."""
    for page in GUIDE.glob("*.md"):
        assert "secret.read" not in page.read_text(), page.name
    row = _runbook("Leaked secret")
    named = set(re.findall(r"`([a-z_]+)`", row)) - {"audit_log"}
    assert {"put_secret", "delete_secret", "rotate_key"} <= named <= SECURITY_ACTIONS, named - SECURITY_ACTIONS
    assert "status banner" not in _runbook("Model provider outage")  # no such feature


def test_the_local_setup_is_described_as_it_is():
    compose = yaml.safe_load((ROOT / "infra" / "docker-compose.yml").read_text())
    assert not any("redis" in name for name in compose["services"])
    assert "Redis" not in next(r for r in (GUIDE / "operations.md").read_text().splitlines() if r.startswith("| `dev`"))
    local = (GUIDE / "run-locally.md").read_text()
    assert "starts Redis" not in local
    # CI runs on the developer's machine and on GitHub for pull requests, pushes to main and by hand
    on = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())[True]  # YAML 1.1: `on` loads as True
    assert {"push", "pull_request", "workflow_dispatch"} <= set(on) and on["push"]["branches"] == ["main"]
    assert "on every change" not in local


def test_the_guide_and_the_site_name_every_framework_the_product_builds_for():
    intro = (GUIDE / "index.md").read_text().split("\n## ", 1)[0]
    site = yaml.safe_load((ROOT / "mkdocs.yml").read_text().split("\ntheme:", 1)[0])["site_description"]
    for text in (intro, site):
        for framework in ("LangGraph", "OpenAI Agents SDK", "CrewAI", "Google ADK", "Mastra"):
            assert framework in text, (framework, text)


def test_the_server_settings_page_speaks_plainly():
    """server-settings.md is made from the comments in settings.py: they carry no ticket ids."""
    found = {v: TICKET.findall(text) for v, _, text in ref.rows() if TICKET.search(text)}
    assert found == {}
    upload = next(text for v, _, text in ref.rows() if v == "AGENTCANVAS_MAX_UPLOAD_MB")
    assert "in MB the web server" not in upload


def test_vulnerabilities_have_a_private_channel_and_customers_a_security_page():
    """Without SECURITY.md a finder's only channel was a public issue; without a security page a customer's
    questionnaire (data flows, retention, isolation, compliance) had nothing to point to."""
    policy = (ROOT / ".github" / "SECURITY.md").read_text()
    assert "security/advisories/new" in policy  # GitHub's private vulnerability reporting
    for part in ("Supported versions", "Response targets"):
        assert part in policy, part
    page = (GUIDE / "security.md").read_text()
    nav = yaml.safe_load((ROOT / "mkdocs.yml").read_text().replace("!!python", "#"))["nav"]
    assert "user-guide/security.md" in str(nav)
    for topic in ("Where your data is stored", "Encryption", "Organisations", "sandbox", "Audit", "SCIM",
                  "Retention", "Backups", "Third parties", "Compliance", "Reporting a vulnerability"):  # fmt: skip
        assert topic in page, topic
    for link, anchor in re.findall(r"\]\(([a-z-]+\.md)#([a-z0-9-]+)\)", page):  # every anchor it links to exists
        headings = re.findall(r"^#+ (.+)$", (GUIDE / link).read_text(), re.M)
        slugs = {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in headings}
        assert anchor in slugs, (link, anchor)


def test_the_guide_states_the_licence_the_repository_publishes():
    """The FAQ once promised rights ("Is the generated code mine? Yes") while the repository had no licence. Now that
    it has one, the guide names it and links the page that explains it."""
    licence = (ROOT / "LICENSE").read_text()
    assert licence.startswith("Business Source License 1.1")
    faq = (GUIDE / "faq.md").read_text()
    answer = faq.split("**Is the generated code mine?", 1)[1].split("**\n", 1)[1].split("\n\n", 1)[0]
    assert "Business Source License 1.1" in answer and "licensing.md" in answer, answer
    for page in ("security.md", "licensing.md"):
        assert "Business Source License 1.1" in (GUIDE / page).read_text(), page
    # the page and the licence agree: production is free only for individuals and non-profits, never for a company
    page = (GUIDE / "licensing.md").read_text()
    assert "Every company, whatever its size" in licence and "A company of any size" in page
    assert "250" not in page and "fewer than 250" not in licence


def test_every_connector_page_is_on_the_site():
    """A connector pack added seven pages and left them out of the site's navigation, where nobody could find them."""
    nav = str(yaml.safe_load((ROOT / "mkdocs.yml").read_text().replace("!!python", "#"))["nav"])
    missing = [
        p.name for p in sorted((GUIDE / "connectors").glob("*.md")) if f"user-guide/connectors/{p.name}" not in nav
    ]
    assert not missing, f"add these connector pages to mkdocs.yml's nav: {missing}"


def test_no_text_says_that_a_test_run_does_not_send():
    """The Run panel calls its runs "Test run", and they send: what only previews is a dry run or a saved test (and
    the Copilot's own test runs), which is what the texts must name."""
    wrong = re.compile(r"\btest runs? (?:still |only |never )*(?:previews?|shows?|says?|sends?)\b", re.IGNORECASE)
    registry = ROOT / "apps" / "api" / "agentcanvas" / "registry"
    texts = [
        *GUIDE.glob("*.md"),
        *(p for folder in ("nodes", "recipes", "templates", "gallery") for p in (registry / folder).glob("*.json")),
        ROOT / "apps" / "api" / "agentcanvas" / "validation" / "help.json",
        *(ROOT / "apps" / "api" / "agentcanvas" / "importers").glob("*.py"),
        ROOT / "apps" / "web" / "src" / "i18n" / "messages" / "en.json",
    ]
    found = [f"{p.name}: {m.group()}" for p in texts for m in wrong.finditer(p.read_text(encoding="utf-8"))]
    assert not found
