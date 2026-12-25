"""the index that finds the finished runs still to archive (OPS-12, 2027-01-06)

A partial index: the retention job asks for finished runs not yet in the blob store, without reading the others.

On Postgres it is built CONCURRENTLY, outside the migration's transaction, so `run` keeps taking writes while it builds
(`env.py` holds its migration lock across that). It is a migration of its own, after the columns it reads: an upgrade
stopped in the middle of the build runs this one again, and an index a failed build left invalid is dropped and built
again.

Revision ID: e7d2b9f4a6c3
Revises: e4b8d2f6a1c9
Create Date: 2027-01-06 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7d2b9f4a6c3"
down_revision: str | None = "e4b8d2f6a1c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME, TABLE, COLUMNS = "run_archive_idx", "run", ["ended_at"]
WHERE = sa.text("archived_at IS NULL AND ended_at IS NOT NULL")
VALID = sa.text("SELECT i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relname = :n")


def upgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        op.create_index(NAME, TABLE, COLUMNS, sqlite_where=WHERE)
        return
    with op.get_context().autocommit_block():
        # a concurrent build waits for the transactions already running: no lock timeout cuts that wait short
        before = conn.exec_driver_sql("SHOW lock_timeout").scalar()
        conn.exec_driver_sql("SET lock_timeout = 0")
        valid = conn.execute(VALID, {"n": NAME}).scalar()
        if not valid:
            if valid is not None:  # left invalid by a build that failed
                op.drop_index(NAME, table_name=TABLE, postgresql_concurrently=True)
            op.create_index(NAME, TABLE, COLUMNS, postgresql_where=WHERE, postgresql_concurrently=True)
        conn.exec_driver_sql(f"SET lock_timeout = '{before}'")


def downgrade() -> None:
    op.drop_index(NAME, table_name=TABLE)
