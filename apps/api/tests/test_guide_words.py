"""The guide names what the reader sees: tabs, wizards and boxes by the words on the screen (E14)."""

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).parents[3]
GUIDE = ROOT / "docs" / "user-guide"
START = (GUIDE / "getting-started.md").read_text()
EDITOR = (ROOT / "apps/web/src/editor/EditorPage.tsx").read_text()
SCREEN = json.loads((ROOT / "apps/web/src/i18n/messages/en.json").read_text())


def _tabs(const: str) -> list[str]:
    body = re.search(rf"const {const}\b.*?= \{{(.*?)\}};", EDITOR)
    assert body, const
    return re.findall(r': "([^"]+)"', body[1])


def test_getting_started_names_the_editors_tabs():
    for const in ("SIDE_TABS", "DOCK_TABS"):
        assert f"**{' / '.join(_tabs(const))}**" in START, const


def test_getting_started_names_the_wizards_as_home_does():
    recipes = [json.loads(p.read_text()) for p in (ROOT / "apps/api/agentcanvas/registry/recipes").glob("*.json")]
    jobs = re.findall(r"^\| \*\*(.+?)\*\* \|", START.split("## Set up a job")[1].split("## Option A")[0], re.M)
    assert sorted(jobs) == sorted(r["title"] for r in recipes)


def test_the_guide_names_the_box_a_paused_run_shows():
    asks = SCREEN["inbox.card.approvalTitle"]
    assert f"**{asks}**" in START and f"**{asks}**" in (GUIDE / "run-and-debug.md").read_text()
    assert f"**{SCREEN['inbox.card.toolTitle']}**" in (GUIDE / "run-locally.md").read_text()
    for page in GUIDE.glob("*.md"):
        assert "**Approval needed**" not in page.read_text(), page.name


def test_the_help_names_the_connections_page_as_the_settings_do():
    codes = (ROOT / "apps/api/agentcanvas/validation/help.json").read_text()
    assert "Settings \\u203a Connections" not in codes and "Mailboxes and webhooks" in codes
