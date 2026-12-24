"""legal holds (SEC-6a, 2026-12-30)

`legal_hold` keeps data that would otherwise be deleted while a legal matter is open: the whole organisation, a
project, a workflow, a deployment, a member or a deployment's end user. While a hold is on, retention, data-subject
erasure and the organisation's deletion leave what it covers alone (`services/legal_holds.py`). A hold is released,
never deleted, so the table also says what was held when. It gets the tenant policy on Postgres (the condition is
copied here, as in a3c7e9b1d5f2, so later changes to `db/rls.py` do not rewrite this migration).

A new table only: nothing existing changes, and downgrading drops it (what it held then follows retention again).

Revision ID: d4a8e2c6f0b3
Revises: c5e1b7d3f9a2
Create Date: 2026-12-30 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4a8e2c6f0b3"
down_revision: str | None = "d4f8a2c6e9b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "legal_hold"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2
INDEX = "legal_hold_org_idx"


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_by", sa.Text(), nullable=True),
        sa.Column("release_reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "scope IN ('org','project','workflow','deployment','user','end_user')", name="legal_hold_scope"
        ),
        sa.CheckConstraint("(scope = 'org') = (target_id IS NULL)", name="legal_hold_target"),
    )
    op.create_index(INDEX, TABLE, ["org_id", "released_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_table(TABLE)
