"""A Postgres database of its own for each pytest-xdist worker.

The fixtures truncate the tables before every test, so two workers sharing TEST_DATABASE_URL would wipe each other's
rows mid-test. Under xdist (`pytest -n 4`) each worker uses `<database>_<worker id>` on the same server instead
(`agentcanvas` → `agentcanvas_gw0`): conftest points TEST_DATABASE_URL at it before any test module reads the variable,
and the worker drops, creates and migrates it once, before its first test. Without xdist nothing changes.

Roles belong to the whole server, not to a database: the tests that create one name it after themselves, and
`--dist loadfile` (pyproject.toml) keeps a file's tests on one worker, so two workers never share a role.
"""

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def is_postgres(url: str) -> bool:
    return url.startswith(("postgres://", "postgresql://", "postgresql+"))


def worker_url(url: str, worker: str | None) -> str:
    """TEST_DATABASE_URL for one xdist worker (`gw0`, `gw1`, …): the same server and credentials, its own database.
    Unchanged outside xdist and for SQLite (every SQLite test already has a file of its own)."""
    if not worker or not is_postgres(url):
        return url
    parsed = make_url(url)
    base = parsed.database or parsed.username or "postgres"  # libpq's default database is the user's name
    return parsed.set(database=f"{base}_{worker}").render_as_string(hide_password=False)


def recreate(base_url: str, url: str) -> None:
    """Drop the worker's database if an earlier run left it, create it empty and migrate it to head. Connects to the
    database TEST_DATABASE_URL names (never used as a template, so other workers' connections to it do not matter)."""
    from agentcanvas.db.session import async_url, run_alembic

    name = make_url(url).database
    assert name and name != make_url(base_url).database, url  # never the shared database itself
    admin = create_engine(async_url(base_url), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        admin.dispose()
    run_alembic(url, "upgrade", "head")  # once per worker, so a file that reads the tables first finds them
