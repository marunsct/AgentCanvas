"""project tables (HELP-1b): `data_table` and `data_row`, which Add row steps fill

A project's table is a named list of columns; its rows (column -> text) are added by Add row steps (and the run and
step that added each is kept) and shown on the Tables page, downloadable as CSV. Both go with their project. On
Postgres they get the tenant policy like every organisation-owned table (see `agentcanvas/db/rls.py`; the conditions
are copied here so later changes to that module do not rewrite this migration). New, empty tables: nothing existing
is rewritten or locked for long.

Revision ID: 6b2d9e4f1a83
Revises: 3e8b1f6a2c47
Create Date: 2026-12-24 15:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "6b2d9e4f1a83"
down_revision: str | None = "3e8b1f6a2c47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(JSONB(), "postgresql")
POLICY = "agentcanvas_tenant"
TABLES: dict[str, tuple[str, str]] = {
    "data_table": ("project_id", "project"),
    "data_row": ("table_id", "data_table"),
}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        "data_table",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("columns", JSON, nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("project_id", "name", name="data_table_name"),
    )
    op.create_table(
        "data_row",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("table_id", sa.String(), sa.ForeignKey("data_table.id", ondelete="CASCADE"), nullable=False),
        sa.Column("values", JSON, nullable=False),
        sa.Column("run_id", sa.Text(), nullable=True),
        sa.Column("step", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    )
    op.create_index("data_row_table_idx", "data_row", ["table_id", "created_at"])
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
            op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
            op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
            op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_table("data_row")
    op.drop_table("data_table")
