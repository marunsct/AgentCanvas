"""an index for a person's memberships (2026-12-23)

Every signed-in request reads the memberships of the person making it, by `user_id` alone; the primary key is
(org_id, user_id), so that read walked the whole `membership` table.

On Postgres the index is built CONCURRENTLY, outside the migration's transaction, so `membership` keeps taking
writes (sign-ins, invitations) while it builds (`env.py` holds its migration lock across that). An index a failed
build left invalid is dropped and built again.

Revision ID: 95517734b484
Revises: c5e1a9b3d7f4
Create Date: 2026-12-23 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "95517734b484"
down_revision: str | None = "c5e1a9b3d7f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME, TABLE, COLUMNS = "membership_user_idx", "membership", ["user_id"]
VALID = sa.text("SELECT i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relname = :n")


def upgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        op.create_index(NAME, TABLE, COLUMNS)
        return
    with op.get_context().autocommit_block():
        # a concurrent build waits for the transactions already running: no lock timeout cuts that wait short
        before = conn.exec_driver_sql("SHOW lock_timeout").scalar()
        conn.exec_driver_sql("SET lock_timeout = 0")
        valid = conn.execute(VALID, {"n": NAME}).scalar()
        if not valid:
            if valid is not None:  # left invalid by a build that failed
                op.drop_index(NAME, table_name=TABLE, postgresql_concurrently=True)
            op.create_index(NAME, TABLE, COLUMNS, postgresql_concurrently=True)
        conn.exec_driver_sql(f"SET lock_timeout = '{before}'")


def downgrade() -> None:
    op.drop_index(NAME, table_name=TABLE)
