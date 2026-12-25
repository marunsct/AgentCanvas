"""COMP-11: the editions, evaluation and comparison pages are on the site, their links lead somewhere, the comparison
is dated and sourced, and the numbers it gives for AgentCanvas are the product's."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from agentcanvas.connectors.manifest import builtin
from agentcanvas.registry import load_gallery
from agentcanvas.registry.adapters import all_manifests

ROOT = Path(__file__).resolve().parents[3]
GUIDE = ROOT / "docs" / "user-guide"
PAGES = ("editions.md", "evaluate.md", "compare.md")
WEDGE = "design visually, gate with evaluations, ship as code on your framework"


def _slugs(page: Path) -> set[str]:
    headings = re.findall(r"^#+ (.+)$", page.read_text(), re.M)
    return {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in headings}


def test_the_pages_are_on_the_site_and_their_links_lead_somewhere():
    nav = str(yaml.safe_load((ROOT / "mkdocs.yml").read_text().replace("!!python", "#"))["nav"])
    for name in PAGES:
        assert f"user-guide/{name}" in nav, name
    for name in (*PAGES, "licensing.md", "index.md"):
        text = (GUIDE / name).read_text()
        for link, anchor in re.findall(r"\]\(([a-z0-9_/-]+\.md)(?:#([a-z0-9-]+))?\)", text):
            target = GUIDE / link
            assert target.is_file(), (name, link)
            if anchor:
                assert anchor in _slugs(target), (name, link, anchor)
    for name in ("editions.md", "evaluate.md"):  # the evaluation path is not a GitHub issue
        assert "issues/new" not in (GUIDE / name).read_text(), name


def test_the_comparison_is_dated_and_sourced():
    page = (GUIDE / "compare.md").read_text()
    dated = re.search(r"\*\*Last checked: (\d{4}-\d{2}-\d{2})\.\*\*", page)
    assert dated, "the comparison says when it was checked"
    sources = page.split("## Sources", 1)[1]
    assert dated.group(1) in sources
    table = page.split("## At a glance", 1)[1].split("\n## ", 1)[0]
    header, _, *rows = [[c.strip() for c in li.strip("|").split("|")] for li in table.splitlines() if li[:1] == "|"]
    for product in ("n8n", "Dify", "Langflow", "Microsoft Copilot Studio", "LangSmith"):
        line = next((li for li in sources.splitlines() if li.startswith(f"- {product}:")), "")
        assert "](https://" in line, product
        assert product in header, product
    for row in rows:  # every cell says something: none sends the reader to look it up
        assert len(row) == len(header) and not [c for c in row[1:] if not c or "See its documentation" in c], row


def test_the_comparison_names_the_certifications_others_have():
    ahead = (GUIDE / "compare.md").read_text().split("## Where others are ahead", 1)[1].split("\n## ", 1)[0]
    assert "AgentCanvas has none" in ahead
    for product in ("n8n", "Dify", "Langflow", "Microsoft Copilot Studio", "LangSmith"):
        assert f"    - {product}: " in ahead, product


def _said(pages: list[Path], what: str) -> dict[str, set[int]]:
    """page -> the numbers it gives for `what` (a pattern with the number as its group)."""
    out = {p.name: {int(n) for n in re.findall(what, p.read_text().replace("\n", " "))} for p in pages}
    return {name: numbers for name, numbers in out.items() if numbers}


def test_the_pages_count_what_the_product_ships():
    """The connectors, actions, triggers, MCP servers, templates and frameworks the README and the guide name."""
    connectors = builtin()
    # what a person can do with an app: a connector's Check the connection does nothing for a workflow
    actions = sum(a.title != "Check the connection" for c in connectors.values() for a in c.actions)
    triggers = sum(len(c.triggers) for c in connectors.values())
    servers = len(load_gallery()["connectors"])
    templates = len(list((ROOT / "apps/api/agentcanvas/registry/templates").glob("*.ir.json")))
    pages = [ROOT / "README.md", *sorted(GUIDE.glob("*.md"))]
    for what, real, on in (
        (r"\b(\d+) \[?business connectors", len(connectors), {"README.md", "compare.md"}),
        (r"\bwith (\d+) actions", actions, {"README.md", "compare.md"}),
        (r"\b(\d+) app triggers", triggers, {"compare.md"}),
        (r"\b(\d+) checked +MCP servers", servers, {"README.md", "compare.md"}),
        (r"\b(\d+) \[?templates", templates, {"README.md", "index.md"}),
    ):
        said = _said(pages, what)
        assert on <= set(said), (what, said)
        assert {n for numbers in said.values() for n in numbers} == {real}, (what, said)


def test_ten_frameworks_run_a_workflow():
    flows = [m for m in all_manifests() if m != "echo"]
    assert len(flows) == 10
    for page in (ROOT / "README.md", GUIDE / "compare.md"):
        assert "ten frameworks" in page.read_text().lower(), page.name


def test_the_pages_say_what_has_not_been_tried_for_real():
    for page in (ROOT / "README.md", GUIDE / "compare.md"):
        text = page.read_text().replace("\n", " ")
        assert "not proven yet" in text and "not against live accounts" in text and "SAML" in text, page.name


def test_a_closed_product_is_not_said_to_be_closing():
    for page in [ROOT / "README.md", *GUIDE.glob("*.md")]:
        text = page.read_text()
        assert not re.search(r"(shuts down|closing) (on )?30 November 2026|are closing", text), page.name


def test_no_published_page_leaves_a_blank_for_the_owner():
    """What is not offered says so; the decisions left are in docs/developer/owner-items-2026-12-24.md."""
    for page in [ROOT / "README.md", *GUIDE.rglob("*.md"), *(ROOT / "docs/trust").rglob("*.md")]:
        assert "OWNER" not in page.read_text(), page
    editions = (GUIDE / "editions.md").read_text()
    assert "Not offered yet" in editions and "github.com/marunsct/AgentCanvas/issues" in editions


def test_the_wedge_is_said_where_people_arrive():
    for path in (ROOT / "README.md", GUIDE / "index.md", GUIDE / "evaluate.md", GUIDE / "compare.md"):
        assert WEDGE in path.read_text().lower().replace("\n", " ").replace("**", ""), path.name
