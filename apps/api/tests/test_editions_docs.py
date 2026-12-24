"""COMP-11: the editions, evaluation and comparison pages are on the site, their links lead somewhere, the comparison
is dated and sourced, and the numbers it gives for AgentCanvas are the product's."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from agentcanvas.connectors.manifest import builtin
from agentcanvas.registry import load_gallery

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
    for product in ("n8n", "Dify", "Microsoft Copilot Studio", "LangSmith"):
        line = next((li for li in sources.splitlines() if li.startswith(f"- {product}:")), "")
        assert "](https://" in line, product


def test_the_comparison_counts_what_the_product_ships():
    page = (GUIDE / "compare.md").read_text()
    business = re.search(r"(\d+) business connectors", page)
    gallery = re.search(r"(\d+) checked MCP servers", page)
    assert business and int(business.group(1)) == len(builtin()), "compare.md: the number of business connectors"
    assert gallery and int(gallery.group(1)) == len(load_gallery()["connectors"]), "compare.md: the gallery's size"


def test_the_wedge_is_said_where_people_arrive():
    for path in (ROOT / "README.md", GUIDE / "index.md", GUIDE / "evaluate.md", GUIDE / "compare.md"):
        assert WEDGE in path.read_text().lower().replace("\n", " ").replace("**", ""), path.name
