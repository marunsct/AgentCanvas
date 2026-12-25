"""A restore on a real Postgres (OPS-6): ops/restore-database.sh, which the restore command and the Helm Job run, and
the API's role as an owner that is no superuser keeps it (a managed Postgres's owner is none).

A restore that only dropped what the backup holds failed when a later release had added a table, which is when a
pre-upgrade backup is wanted. Needs TEST_DATABASE_URL (a superuser's) and the Postgres client on the PATH."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from agentcanvas.db import app_role
from agentcanvas.ops.restore import SCRIPT

URL = os.getenv("TEST_DATABASE_URL") or ""
TOOLS = ("pg_dump", "pg_restore", "psql")
pytestmark = pytest.mark.skipif(
    not URL.startswith("postgres") or not all(map(shutil.which, TOOLS)), reason="needs Postgres and its client tools"
)


def at(database: str, user: str | None = None) -> str:
    u = make_url(URL).set(drivername="postgresql", database=database)
    return (u.set(username=user, password=user) if user else u).render_as_string(hide_password=False)


def sql(url: str, *statements: str) -> str:
    """The last statement's answer, one row a line."""
    args = [a for s in statements for a in ("-c", s)]
    done = subprocess.run(
        ["psql", "-X", "-qtA", "-v", "ON_ERROR_STOP=1", *args, url], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def dump(url: str, out: Path) -> Path:
    subprocess.run(["pg_dump", "--format=custom", f"--file={out}", url], check=True)
    return out


def restore(file: Path, url: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(SCRIPT), str(file), url], env={**os.environ, **env}, capture_output=True, text=True, check=False
    )


@pytest.fixture
def names() -> Iterator[tuple[str, str, str]]:
    """Two empty databases and a prefix for roles; all of it is dropped afterwards."""
    one = f"ac_restore_{uuid.uuid4().hex[:8]}"
    admin = at("postgres")
    owner, api = f"{one}_owner", f"{one}_api"
    sql(admin, f"CREATE DATABASE {one}")
    sql(admin, f"CREATE DATABASE {one}_b")
    yield one, owner, api
    for db in (one, f"{one}_b"):
        sql(admin, f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
    for role in (api, owner):
        sql(admin, f"DROP ROLE IF EXISTS {role}")


SCHEMA = (
    "CREATE TYPE mood AS ENUM ('good')",
    "CREATE TABLE project (id text PRIMARY KEY, name text, mood mood)",
    "INSERT INTO project VALUES ('p', 'before the backup', 'good')",
    "CREATE FUNCTION project_count() RETURNS bigint LANGUAGE sql AS 'SELECT count(*) FROM project'",
    "CREATE TABLE alembic_version (version_num text)",
    "INSERT INTO alembic_version VALUES ('one')",
)


def test_a_backup_from_before_an_upgrade_comes_back_over_the_later_schema(names, tmp_path):
    db = at(names[0])
    sql(db, *SCHEMA)
    file = dump(db, tmp_path / "x.dump")
    sql(
        db,
        "CREATE TABLE prompt (id text PRIMARY KEY, project_id text REFERENCES project (id))",
        "CREATE VIEW prompts AS SELECT name FROM project",
        "UPDATE project SET name = 'damaged'",
        "UPDATE alembic_version SET version_num = 'two'",
    )
    done = restore(file, db, WAIT_S="0")
    assert done.returncode == 0, done.stderr
    assert sql(db, "SELECT name FROM project") == "before the backup"
    assert sql(db, "SELECT version_num FROM alembic_version") == "one" and sql(db, "SELECT project_count()") == "1"
    # what the later migration made is gone, so the migration can make it again
    assert sql(db, "SELECT to_regclass('prompt') IS NULL AND to_regclass('prompts') IS NULL") == "t"


def test_a_backup_restores_into_an_empty_database(names, tmp_path):
    """A drill in a scratch installation: no migration ran there first, so nothing made the vector extension."""
    db, empty = at(names[0]), at(f"{names[0]}_b")
    if sql(db, "SELECT count(*) FROM pg_available_extensions WHERE name = 'vector'") == "0":
        pytest.skip("this Postgres has no pgvector")
    sql(db, "CREATE EXTENSION vector", "CREATE TABLE chunk (v public.vector)", "INSERT INTO chunk VALUES ('[1,2]')")
    done = restore(dump(db, tmp_path / "x.dump"), empty)
    assert done.returncode == 0, done.stderr
    assert sql(empty, "SELECT v FROM chunk") == "[1,2]"


def test_a_restore_with_a_client_newer_than_the_server_keeps_every_row(names, tmp_path):
    """pg_restore 17 and later begins with `SET transaction_timeout = 0;`, which an older server refuses: the script
    leaves that line out, and only there. A row that reads the same is data. (With a client as old as the server the
    line is never written; CI's is newer.)"""
    db = at(names[0])
    line = "SET transaction_timeout = 0;"
    sql(db, "CREATE TABLE note (t text)", f"INSERT INTO note VALUES ('SET client_encoding'), ('{line}'), ('last')")
    file = dump(db, tmp_path / "x.dump")
    sql(db, "DELETE FROM note")
    done = restore(file, db)
    assert done.returncode == 0, done.stderr
    assert sql(db, "SELECT t FROM note").splitlines() == ["SET client_encoding", line, "last"]


def test_a_damaged_dump_leaves_the_database_as_it_was(names, tmp_path):
    db = at(names[0])
    sql(db, *SCHEMA, "CREATE TABLE zzz AS SELECT md5(i::text) AS t FROM generate_series(1, 3000) i")
    file = dump(db, tmp_path / "x.dump")
    sql(db, "CREATE TABLE later (id text)", "UPDATE project SET name = 'now'")
    data = bytearray(file.read_bytes())
    for i in range(len(data) - 20000, len(data) - 19900):  # inside the last table's rows, after the list of contents
        data[i] ^= 0xFF
    file.write_bytes(data)
    done = restore(file, db)
    assert done.returncode != 0 and "the database is as it was" in done.stderr
    assert sql(db, "SELECT name FROM project") == "now" and sql(db, "SELECT count(*) FROM later") == "0"


def test_an_owner_without_superuser_backs_up_restores_and_waits_for_the_apis_sessions(names, tmp_path):
    one, owner, api = names
    sql(
        at("postgres"),
        f"CREATE ROLE {owner} LOGIN CREATEROLE PASSWORD '{owner}'",
        f"ALTER DATABASE {one} OWNER TO {owner}",
    )
    db, apis = at(one, owner), at(one, api)
    sql(db, *SCHEMA)
    app_role.ensure(db, api, api)
    sql(apis, "CREATE TABLE checkpoints (id text)", "INSERT INTO checkpoints VALUES ('kept')")  # as the run store does
    app_role.ensure(db, api, api)  # every upgrade runs it again
    file = dump(db, tmp_path / "x.dump")  # the API's own tables too

    pod = subprocess.Popen(
        ["psql", "-X", "-c", "SELECT pg_sleep(60)", apis], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    sessions = f"FROM pg_stat_activity WHERE usename = '{api}'"
    try:
        while sql(at("postgres"), f"SELECT count(*) {sessions}") == "0":
            time.sleep(0.1)
        sql(db, f"REVOKE {api} FROM {owner}")  # an older installation: the owner sees the session, not its kind
        done = restore(file, db, WAIT_S="1")
        assert done.returncode != 0 and "still use the database" in done.stderr
    finally:
        sql(at("postgres"), f"SELECT pg_terminate_backend(pid) {sessions}")
        pod.kill()
        pod.wait()
    app_role.ensure(db, api, api)
    done = restore(file, db, WAIT_S="60")
    assert done.returncode == 0, done.stderr
    app_role.ensure(db, api, api)  # the restore Job's next step
    # the run store upgrades its own tables when the API starts: they are its role's again
    assert sql(apis, "ALTER TABLE checkpoints ADD COLUMN more text", "SELECT id FROM checkpoints") == "kept"
    assert sql(db, "SELECT pg_get_userbyid(relowner) FROM pg_class WHERE relname = 'project'") == owner
    assert sql(at("postgres"), f"SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = '{api}'") == "f"
