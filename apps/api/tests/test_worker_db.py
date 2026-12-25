"""Each pytest-xdist worker's own Postgres database (tests/worker_db.py): the URL it derives, and the run's settings."""

import os
import pathlib
import tomllib

import pytest
from sqlalchemy.engine import make_url
from worker_db import recreate, worker_url

ROOT = pathlib.Path(__file__).parents[1]

PG = "postgresql://agentcanvas:agentcanvas@localhost:5432/agentcanvas"


def test_a_worker_gets_a_database_of_its_own_on_the_same_server():
    url = make_url(worker_url(PG, "gw3"))
    assert url.database == "agentcanvas_gw3"
    assert (url.username, url.password, url.host, url.port) == ("agentcanvas", "agentcanvas", "localhost", 5432)
    assert worker_url(PG, "gw0") != worker_url(PG, "gw1")


def test_the_url_keeps_its_driver_options_and_a_password_with_odd_characters():
    url = "postgresql+psycopg://u:p%40ss%2Fw0rd@db.internal:6543/ci?sslmode=disable"
    derived = make_url(worker_url(url, "gw1"))
    assert derived.drivername == "postgresql+psycopg"
    assert derived.password == "p@ss/w0rd" and derived.database == "ci_gw1"
    assert derived.query == {"sslmode": "disable"}
    assert worker_url("postgres://u:p@h/app", "gw2").startswith("postgres://")


def test_a_url_without_a_database_uses_the_users_name_as_libpq_does():
    assert make_url(worker_url("postgresql://ci:pw@localhost:5432", "gw0")).database == "ci_gw0"


@pytest.mark.parametrize("worker", [None, ""])
def test_nothing_changes_without_xdist(worker):
    assert worker_url(PG, worker) == PG


def test_sqlite_is_left_alone():
    url = "sqlite+aiosqlite:////tmp/x/test.db"
    assert worker_url(url, "gw0") == url


def test_the_shared_database_is_never_dropped():
    with pytest.raises(AssertionError):
        recreate(PG, PG)


def test_this_run_uses_the_workers_database_when_there_is_one():
    shared, worker = os.getenv("TEST_DATABASE_URL"), os.getenv("PYTEST_XDIST_WORKER")
    if not (shared and worker and shared.startswith("postgres")):
        pytest.skip("Postgres under xdist only")
    assert (make_url(shared).database or "").endswith(f"_{worker}")  # conftest replaced the variable before this module


def test_a_files_tests_stay_on_one_worker_and_a_hung_test_times_out():
    """Roles belong to the whole Postgres server: two workers running one file's role tests at once would collide."""
    options = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["pytest"]["ini_options"]
    assert "--dist loadfile" in options["addopts"]
    assert 60 <= options["timeout"] <= 900
