"""organisation model registry (AIQ-06a): `org_model`

An organisation's own models, and what it says of catalogue models (its prices, the day it stops using one and the
model to move to, region, zero retention): Settings > Models. Which models are approved or blocked stays in the
organisation's approved lists (`organization.settings["run_policy"]`); nothing is copied from there.

It belongs to an organisation: on Postgres it gets the tenant policy like every organisation-owned table (see
`agentcanvas/db/rls.py`; the condition is copied here so later changes to that module do not rewrite this
migration). A new, empty table: nothing existing is rewritten or locked.

Revision ID: e4a7c1f9b3d2
Revises: c3d8f0a4e6b1
Create Date: 2026-12-26 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4a7c1f9b3d2"
down_revision: str | None = "c3d8f0a4e6b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "org_model"
TABLES: dict[str, tuple[str, None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")

    def user() -> sa.ForeignKey:
        return sa.ForeignKey("app_user.id", ondelete="SET NULL")

    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_id", sa.Text(), nullable=False),
        sa.Column("custom", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("price_in_per_mtok", sa.Float(), nullable=True),
        sa.Column("price_out_per_mtok", sa.Float(), nullable=True),
        sa.Column("price_cache_read_per_mtok", sa.Float(), nullable=True),
        sa.Column("price_cache_write_per_mtok", sa.Float(), nullable=True),
        sa.Column("context_window", sa.Integer(), nullable=True),
        sa.Column("vision", sa.Boolean(), nullable=True),
        sa.Column("tools", sa.Boolean(), nullable=True),
        sa.Column("reasoning", sa.Boolean(), nullable=True),
        sa.Column("retires", sa.Date(), nullable=True),
        sa.Column("replacement", sa.Text(), nullable=True),
        sa.Column("region", sa.Text(), nullable=True),
        sa.Column("zero_retention", sa.Boolean(), nullable=True),
        sa.Column("notes", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("created_by", sa.String(), user(), nullable=True),
        sa.Column("updated_by", sa.String(), user(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("org_id", "model_id"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_table(TABLE)
