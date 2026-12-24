"""bulk runs from a spreadsheet and links to a run's summary (HELP-7, 2026-12-30)

`batch_run` is a CSV of inputs run through an app, one run a row, and `batch_item` its rows: each row's input and
the conversation its run is on once it started. `run_summary_link` is a link to one run's summary page; only its
token's SHA-256 is kept. All three get the tenant policy on Postgres through their parents (the conditions are copied
here, as in a3c7e9b1d5f2, so later changes to `db/rls.py` do not rewrite this migration). New tables only: nothing
existing changes.

Revision ID: d4a8f2c6b9e1
Revises: c5e1b7d3f9a2
Create Date: 2026-12-30 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d4a8f2c6b9e1"
down_revision: str | None = "c5e1b7d3f9a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
# copied, as in a3c7e9b1d5f2
TABLES: dict[str, tuple[str, str | None]] = {
    "batch_run": ("deployment_id", "deployment"),
    "batch_item": ("batch_id", "batch_run"),
    "run_summary_link": ("run_id", "run"),
}


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _when() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "batch_run",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("org_id", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'running'"), nullable=False),
        sa.Column("total", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("concurrency", sa.SmallInteger(), server_default=sa.text("2"), nullable=False),
        sa.Column("mapping", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        _when(),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('running','done','cancelled')", name="batch_run_status"),
    )
    op.create_index("batch_run_deployment_idx", "batch_run", ["deployment_id", "created_by", "created_at"])
    op.create_index(
        "batch_run_live_idx", "batch_run", ["status"],
        postgresql_where=sa.text("status = 'running'"), sqlite_where=sa.text("status = 'running'"),
    )  # fmt: skip
    op.create_table(
        "batch_item",
        sa.Column("batch_id", sa.String(), sa.ForeignKey("batch_run.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'queued'"), nullable=False),
        sa.Column("input", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("thread_id", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued','starting','started','not_started','cancelled')", name="batch_item_status"
        ),
    )
    op.create_index("batch_item_status_idx", "batch_item", ["batch_id", "status"])
    op.create_table(
        "run_summary_link",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("run_id", sa.String(), sa.ForeignKey("run.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("audience", sa.Text(), server_default=sa.text("'org'"), nullable=False),
        sa.Column("hidden", _json(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("show_steps", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=True),
        _when(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("audience IN ('org','anyone')", name="run_summary_link_audience"),
    )
    op.create_index("run_summary_link_run_idx", "run_summary_link", ["run_id"])
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_table("run_summary_link")
    op.drop_table("batch_item")
    op.drop_table("batch_run")
