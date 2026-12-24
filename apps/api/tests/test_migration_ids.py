"""Every migration has its own revision id: alembic only warns about a repeated one and keeps one of the two files,
so the other's tables would silently never be made (two branches built side by side can pick the same id)."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
REVISION = re.compile(r'^revision: str = "([0-9a-f]+)"', re.M)


def revisions(folder: Path) -> Counter[str]:
    found: Counter[str] = Counter()
    for f in folder.glob("*.py"):
        m = REVISION.search(f.read_text())
        if m:
            found[m.group(1)] += 1
    return found


def test_no_two_migrations_share_a_revision_id():
    repeated = sorted(rev for rev, n in revisions(VERSIONS).items() if n > 1)
    assert repeated == []


def test_the_check_finds_a_repeated_id(tmp_path):
    for name in ("a_one.py", "b_two.py"):
        (tmp_path / name).write_text('revision: str = "abc123"\n')
    assert revisions(tmp_path)["abc123"] == 2
