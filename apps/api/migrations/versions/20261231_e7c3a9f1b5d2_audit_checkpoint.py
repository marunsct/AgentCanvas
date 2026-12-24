"""audit checkpoints (SEC-6b, 2026-12-31)

`audit_checkpoint` keeps, per organisation, the last checkpoint of its audit hash chain written to the checkpoint
bucket (`services/audit_checkpoint.py`): the entry it ends at, so the servers know when the next one is due. The
bucket keeps every checkpoint, locked; this row only coordinates. It gets the tenant policy on Postgres (the condition
is copied here, as in a3c7e9b1d5f2, so later changes to `db/rls.py` do not rewrite this migration).

A new table only: nothing existing changes, and downgrading drops it (the next checkpoint is then written at once).

Revision ID: e7c3a9f1b5d2
Revises: d4a8e2c6f0b3
Create Date: 2026-12-31 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7c3a9f1b5d2"
down_revision: str | None = "d4a8e2c6f0b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "audit_checkpoint"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("through_id", sa.BigInteger(), nullable=False),
        sa.Column("head_hash", sa.String(64), nullable=False),
        sa.Column("entries", sa.BigInteger(), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("written_at", sa.DateTime(timezone=True), nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_table(TABLE)
