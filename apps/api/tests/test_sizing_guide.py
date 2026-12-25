"""The sizing guide's arithmetic agrees with itself, the settings and the chart's defaults: runs in flight are workers
times runs per worker, and the connections fit `max_connections`. It promised several thousand runs on 30 workers of 8.
And what it says of a pooler in transaction mode stays true of the code."""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import yaml

import agentcanvas
from agentcanvas.adapters.langchain import persistence
from agentcanvas.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
GUIDE = (ROOT / "docs" / "user-guide" / "sizing.md").read_text()
VALUES = yaml.safe_load((ROOT / "infra" / "helm" / "agentcanvas" / "values.yaml").read_text())


def row(name: str) -> list[str]:
    line = next(line for line in GUIDE.splitlines() if line.startswith(f"| {name} |"))
    return [c.strip().replace(",", "") for c in line.strip("|").split("|")][1:]


def number(pattern: str, text: str) -> int:
    found = re.search(pattern, text)
    assert found, (pattern, text)
    return int(found[1])


def test_each_size_holds_the_runs_and_the_connections_it_promises():
    default = Settings.model_fields
    per_process = default["db_pool_size"].default + default["db_max_overflow"].default
    per_process += int(re.search(r'POOL_SIZE", "(\d+)"', inspect.getsource(persistence))[1]) + 2  # type: ignore[index]
    assert f"Processes × {per_process}" in GUIDE  # noqa: RUF001 - the guide's sign
    load, api, workers, limit, postgres = map(
        row, ["Expected load", "API", "Run workers", "Runs at once per process", "Postgres"]
    )
    limits = [number(r"(\d+)", limit[0]), *[number(r"maxRunsPerServer: (\d+)", limit[1])] * 2]
    runners = [number(r"(\d+)", api[0]), *(number(r"to (\d+)", w) for w in workers[1:])]
    apis = [0, *(number(r"to (\d+)", a) for a in api[1:])]
    for i in range(3):
        assert runners[i] * limits[i] >= number(r"(\d+) in flight", load[i]), load[i]
        assert runners[i] * 10 >= number(r"up to (\d+) runs a second", load[i]), load[i]
        assert (runners[i] + apis[i]) * per_process + 10 <= number(r"max_connections` (\d+)", postgres[i]), postgres[i]
    assert number(r"runsPerWorker: (\d+)", limit[1]) < limits[1]


def test_the_guide_states_the_charts_defaults():
    worker = VALUES["worker"]
    assert f"`worker.maxRunsPerServer` is {worker['maxRunsPerServer']}" in GUIDE
    assert f"hold {worker['autoscaling']['maxReplicas'] * worker['maxRunsPerServer']}." in GUIDE
    assert worker["autoscaling"]["runsPerWorker"] < worker["maxRunsPerServer"]  # full workers ask for more


def test_only_the_run_stores_setup_needs_a_session_of_its_own():
    """In transaction mode a pooler gives each transaction another connection: a setting or lock that outlives its
    transaction would reach another request (another organisation's, for the row-level security settings)."""
    session_lock = re.compile(r"\bpg_(?:try_)?advisory_(?:un)?lock(?:_shared)?\s*\(", re.I)
    session_set = re.compile(r"""["']\s*SET\s+(?!LOCAL\b|NULL\b|\{)[\w.]+\s*(?:=|TO)""")
    lasting = re.compile(r"set_config\([^\n]*,\s*false\s*\)", re.I)
    package = Path(agentcanvas.__file__).parent
    found = {
        str(p.relative_to(package))
        for p in package.rglob("*.py")
        if any(r.search(p.read_text()) for r in (session_lock, session_set, lasting))
    }
    assert found == {"adapters/langchain/persistence.py"}
