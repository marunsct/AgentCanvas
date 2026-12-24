"""online evaluation that survives a restart: the runs waiting to be scored are rows (AIQ-08a, 2026-12-30)

- `online_job`: a finished deployment run an online evaluator sampled, waiting to be scored. Workers claim each one
  with a lease (services/outbox.py), so a server that stops mid-queue leaves its jobs to the others. It names the run
  and the online evaluators, never the run's content: the worker reads the run's own row.

It gets the row-level security policy of the other tenant tables (the condition is copied here, as in
a3c7e9b1d5f2, so later changes to `db/rls.py` do not rewrite this migration). A new table only: nothing existing
changes.

Revision ID: a4e8c2f6b1d3
Revises: c8d2f4a6e1b9
Create Date: 2026-12-30 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a4e8c2f6b1d3"
down_revision: str | None = "c8d2f4a6e1b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLES: dict[str, tuple[str, str | None]] = {"online_job": ("deployment_id", "deployment")}


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    if parent is None:
        own = f"{column} = current_setting('matura.tenant_id', true)"
    else:
        own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON(none_as_null=True).with_variant(postgresql.JSONB(none_as_null=True), "postgresql")


def upgrade() -> None:
    at = sa.DateTime(timezone=True)
    now = sa.text("CURRENT_TIMESTAMP")
    pending = sa.text("status = 'pending'")
    op.create_table(
        "online_job",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("run_id", sa.String(), sa.ForeignKey("run.id", ondelete="CASCADE"), nullable=False),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("online_ids", _json(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("fresh", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("source", sa.Text(), server_default=sa.text("'run'"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_at", at, server_default=now, nullable=False),
        sa.Column("last_status", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("delivered_at", at, nullable=True),
        sa.Column("created_at", at, server_default=now, nullable=False),
        sa.CheckConstraint("status IN ('pending','delivered','failed')", name="online_job_status"),
        sa.CheckConstraint("source IN ('run','backfill')", name="online_job_source"),
    )
    op.create_index("online_job_due_idx", "online_job", ["next_at"], postgresql_where=pending, sqlite_where=pending)
    op.create_index("online_job_run_idx", "online_job", ["run_id"])
    op.create_index("online_job_deployment_idx", "online_job", ["deployment_id"])
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_table("online_job")
