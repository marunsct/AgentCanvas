"""Which statements count as only reading (db/held.py `only_reads`). The pool ends a transaction that only read, to
give its connection to the same task's next session: a write taken for a read would be committed halfway through its
caller's work, and a lock let go."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.dialects import postgresql

import agentcanvas
from agentcanvas.db import rls
from agentcanvas.db.held import only_reads
from agentcanvas.db.models import Run, Thread

PACKAGE = Path(agentcanvas.__file__).parent
MIGRATIONS = PACKAGE.parent / "migrations" / "versions"

READS = [
    "SELECT 1",
    "\n  select id from run",
    "SELECT id FROM run ORDER BY updated_at",
    "WITH recent AS (SELECT id FROM run) SELECT * FROM recent",
    "/* app: agentcanvas */ SELECT 1",
    "-- which runs\nSELECT id FROM run",
    "/* one */ -- two\n /* three\n lines */ WITH a AS (SELECT 1) SELECT * FROM a",
    "/** a * b **//*/ c /*/ SELECT 1",
    "(SELECT id FROM run LIMIT 1) UNION ALL (SELECT id FROM thread LIMIT 1)",
    "SELECT set_config('matura.tenant_id', 'org_a', true), set_config('agentcanvas.all_tenants', 'off', true)",
    "SELECT for_update, deleted_from, update_set FROM flags",
]
MORE = [
    "INSERT INTO run (id) VALUES ('a')",
    "UPDATE run SET status = 'x'",
    "DELETE FROM run",
    "/* a read? */ DELETE FROM run",
    "/* a **/ UPDATE run SET status = 'x' /* */ SELECT 1",
    "-- SELECT\nUPDATE run SET status = 'x'",
    "WITH gone AS (DELETE FROM run RETURNING id) SELECT * FROM gone",
    "WITH made AS (INSERT INTO run (id) VALUES ('a') RETURNING id) SELECT * FROM made",
    "WITH set_ AS (UPDATE run SET status = 'x' RETURNING id) SELECT * FROM set_",
    "WITH set_ AS (UPDATE run AS r SET status = 'x' RETURNING r.id) SELECT * FROM set_",
    "WITH set_ AS (UPDATE ONLY run r\n SET status = 'x' RETURNING r.id) SELECT * FROM set_",
    "WITH new AS (SELECT 1 AS id) INSERT INTO run (id) SELECT id FROM new",
    "WITH new AS (SELECT 1 AS id) MERGE INTO run USING new ON run.id = new.id WHEN MATCHED THEN DO NOTHING",
    "SELECT id INTO TEMP kept FROM run",
    "SELECT id FROM run FOR UPDATE",
    "SELECT id FROM run FOR UPDATE SKIP LOCKED",
    "SELECT id FROM run FOR NO KEY UPDATE",
    "SELECT id FROM run FOR SHARE",
    "SELECT id FROM run\n FOR  KEY\n SHARE OF run",
    "SELECT pg_advisory_xact_lock(1)",
    "SELECT pg_advisory_xact_lock_shared(1)",
    "SELECT pg_try_advisory_xact_lock(1)",
    "SELECT pg_try_advisory_lock(1)",
    "SELECT pg_advisory_lock(1)",
    "SELECT pg_advisory_unlock(1)",
    "SELECT pg_notify('runs', 'x')",
    "SELECT nextval('s')",
    "SELECT setval('s', 1)",
    "SELECT audit_expire('org_a', now())",
    "SELECT audit_purge_org('org_a')",
    "COPY run TO STDOUT",
    "COPY run FROM STDIN",
    "SET LOCAL statement_timeout = 1000",
    "LOCK TABLE run",
    "NOTIFY runs",
    "CREATE TABLE x (id int)",
    "TRUNCATE run",
    "CALL tidy()",
    "DO $$ BEGIN END $$",
    "",
]  # fmt: skip


@pytest.mark.parametrize("statement", READS)
def test_only_reads(statement):
    assert only_reads(statement)


@pytest.mark.parametrize("statement", MORE)
def test_does_more_than_read(statement):
    assert not only_reads(statement)


def test_what_sqlalchemy_makes_of_the_calls_this_code_uses():
    def sql(statement) -> str:
        return str(statement.compile(dialect=postgresql.dialect()))

    runs = select(Run.id).join(Thread, Thread.id == Run.thread_id)
    assert only_reads(sql(runs)) and only_reads(sql(select(runs.subquery())))
    assert only_reads(sql(runs.limit(1).union_all(runs.limit(2))))
    assert only_reads(str(rls._NARROW)) and only_reads(str(rls._WIDEN))
    for lock in ({}, {"skip_locked": True}, {"key_share": True}, {"read": True}, {"read": True, "key_share": True}):
        assert not only_reads(sql(runs.with_for_update(**lock))), lock
    changed = update(Run).values(status="x").returning(Run.id).cte("changed")
    assert not only_reads(sql(select(changed.c.id)))
    assert not only_reads(sql(select(func.pg_notify("c", "p"))))
    assert not only_reads(sql(select(func.pg_advisory_xact_lock(1))))


def test_every_function_of_the_schema_that_writes_is_known():
    """One a migration adds would be called with a plain SELECT. Triggers are not called; a function that only reads
    may be named here."""
    harmless: set[str] = set()
    made = set()
    for file in MIGRATIONS.glob("*.py"):
        for name, returns in re.findall(
            r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+([\w.]+)\s*\([^)]*\)\s+RETURNS\s+(\w+)", file.read_text(), re.I
        ):
            if returns.lower() != "trigger":
                made.add(name)
    assert {"audit_expire", "audit_purge_org"} <= made
    assert {name for name in made - harmless if only_reads(f"SELECT {name}(1)")} == set()


def test_every_database_function_the_code_calls_was_looked_at():
    """`func.<name>` anywhere in the package: a new one with a side effect belongs in db/held.py."""
    reads = {
        "avg", "coalesce", "count", "date_trunc", "distinct", "hashtext", "julianday", "length", "lower", "max", "min",
        "now", "nullif", "percentile_disc", "random", "row_number", "strftime", "substr", "sum", "timezone", "to_char",
    }  # fmt: skip
    called = {n for p in PACKAGE.rglob("*.py") for n in re.findall(r"\bfunc\.(\w+)\(", p.read_text())}
    assert {name for name in called - reads if only_reads(f"SELECT {name}(1)")} == set()
