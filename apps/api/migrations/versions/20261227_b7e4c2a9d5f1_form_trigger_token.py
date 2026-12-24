"""form triggers: the token of a form's link, kept as its hash (HELP-4, 2026-12-27)

A form trigger's page (`/f/{token}`) is found by its token's SHA-256, kept in `trigger.token_hash` with a unique
index (the hashed-token convention, security/token_hash.py); the token itself is kept encrypted in the trigger's
config. The column is nullable without a default, so no row is rewritten; on Postgres the index is built
concurrently, so writes to the table go on meanwhile.

Revision ID: b7e4c2a9d5f1
Revises: e8b2d4f6a1c3
Create Date: 2026-12-27 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e4c2a9d5f1"
down_revision: str | None = "f3b7d1a9c5e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("trigger", sa.Column("token_hash", sa.String(length=64), nullable=True))
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS trigger_token_idx ON trigger (token_hash)")
    else:
        op.create_index("trigger_token_idx", "trigger", ["token_hash"], unique=True)


def downgrade() -> None:
    # the older code knows no form: their links stop working (the triggers stay, switched off)
    op.execute("UPDATE trigger SET enabled = false WHERE kind = 'form'")
    op.drop_index("trigger_token_idx", table_name="trigger")
    if op.get_bind().dialect.name != "postgresql":
        with op.batch_alter_table("trigger") as batch:
            batch.drop_column("token_hash")
        return
    op.drop_column("trigger", "token_hash")
