"""ruff's flake8-bandit (S) rules on the API package, against a baseline of the findings reviewed when the check began.

    uv run python scripts/ruff_security.py            # fails on a finding the baseline does not hold
    uv run python scripts/ruff_security.py --update   # rewrite the baseline (after reviewing every new entry)

Turning S on for everything would have meant ~70 `# noqa` comments across hot files at once. Instead each reviewed
finding is in ruff-security-baseline.json by rule, file and the text of its line (not its line number, so moving code
does not break the check); a new finding fails with its location until it is fixed, or reviewed and added to the
baseline with --update (the pull request shows the diff). Entries whose finding is gone are reported, to remove.
S101 (assert) is not checked: the package uses asserts for type narrowing, never for security.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # apps/api
BASELINE = HERE / "ruff-security-baseline.json"
COMMAND = ["ruff", "check", "--select", "S", "--ignore", "S101", "--output-format", "json", "--exit-zero",
           "agentcanvas"]  # fmt: skip

Key = tuple[str, str, str]  # (rule, file, the line's text, stripped)


def findings(root: Path = HERE) -> list[tuple[Key, str]]:
    """(key, file:line) of every S finding in the package now."""
    done = subprocess.run(COMMAND, cwd=root, capture_output=True, text=True, check=True)
    out = []
    for f in json.loads(done.stdout or "[]"):
        path = Path(f["filename"]).resolve().relative_to(root.resolve()).as_posix()
        row = f["location"]["row"]
        lines = (root / path).read_text().splitlines()
        text = lines[row - 1].strip() if 0 < row <= len(lines) else ""
        out.append(((f["code"], path, text), f"{path}:{row} {f['code']} {f['message']}"))
    return out


def load(path: Path = BASELINE) -> Counter[Key]:
    if not path.is_file():
        return Counter()
    return Counter((e["rule"], e["file"], e["line"]) for e in json.loads(path.read_text()))


def compare(now: list[tuple[Key, str]], baseline: Counter[Key]) -> tuple[list[str], list[Key]]:
    """(new findings, as file:line text; baseline entries no longer found)."""
    left = baseline.copy()
    new = []
    for key, where in now:
        if left[key] > 0:
            left[key] -= 1
        else:
            new.append(where)
    return new, sorted(left.elements())


def write(now: list[tuple[Key, str]], path: Path = BASELINE) -> None:
    entries = [{"rule": r, "file": f, "line": t} for r, f, t in sorted(key for key, _ in now)]  # duplicates kept
    path.write_text(json.dumps(entries, indent=1) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--update", action="store_true", help="rewrite the baseline with every finding now")
    args = parser.parse_args(argv)
    now = findings()
    if args.update:
        write(now)
        print(f"ruff-security: the baseline holds {len(now)} reviewed finding(s)")
        return 0
    new, gone = compare(now, load())
    for key in gone:
        print(f"ruff-security: fixed, remove it from the baseline (--update): {key[1]} {key[0]} {key[2]!r}")
    for where in new:
        print(f"ruff-security: NEW {where}", file=sys.stderr)
    if new:
        print(
            f"ruff-security: {len(new)} new finding(s): fix them, or add `# noqa: <rule>  # <why it is safe>`, or, "
            "after review, `uv run python scripts/ruff_security.py --update`",
            file=sys.stderr,
        )
        return 1
    print(f"ruff-security: no new finding ({len(now)} reviewed in the baseline)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
