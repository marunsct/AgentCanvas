"""red-team schedules and the release gate's red-team condition (AIQ-05, 2026-12-29)

`red_team_schedule` is one row per scheduled red-team run of a deployment's live version: its cron schedule and time
zone, the attack settings (`config`), the share of attacks that must hold (`min_held`), the minute it last claimed
(`last_fired`, as a cron trigger's), the experiment it waits for and how the last one went. The table gets the tenant
policy on Postgres like every organisation-owned table (see `agentcanvas/db/rls.py`; the condition is copied here so
later changes to that module do not rewrite this migration).

`release_gate` gains `red_team_min` and `red_team_days`: a red-team run of the exact workflow being published must
have held at least that share of its attacks within that many days. Both empty on existing gates, which keep
behaving as before.

Expand-only: a new table and two nullable columns. Downgrade drops them.

Revision ID: a9d4f2c6e8b1
Revises: f3a7c1e9d2b6
Create Date: 2026-12-29 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a9d4f2c6e8b1"
down_revision: str | None = "f3a7c1e9d2b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "red_team_schedule"
TABLES: dict[str, tuple[str, str]] = {TABLE: ("workflow_id", "workflow")}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("workflow_id", sa.String(), sa.ForeignKey("workflow.id", ondelete="CASCADE"), nullable=False),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("schedule", sa.Text(), nullable=False),
        sa.Column("timezone", sa.Text(), server_default=sa.text("'UTC'"), nullable=False),
        sa.Column("config", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("min_held", sa.Float(), server_default=sa.text("1.0"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_fired", sa.Text(), nullable=True),
        sa.Column("experiment_id", sa.Text(), nullable=True),
        sa.Column("last", _json(), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    )
    op.create_index("red_team_schedule_workflow", TABLE, ["workflow_id"])
    op.create_index("red_team_schedule_deployment", TABLE, ["deployment_id"])
    with op.batch_alter_table("release_gate") as batch:
        batch.add_column(sa.Column("red_team_min", sa.Float(), nullable=True))
        batch.add_column(sa.Column("red_team_days", sa.Integer(), nullable=True))
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    with op.batch_alter_table("release_gate") as batch:
        batch.drop_column("red_team_days")
        batch.drop_column("red_team_min")
    op.drop_index("red_team_schedule_deployment", TABLE)
    op.drop_index("red_team_schedule_workflow", TABLE)
    op.drop_table(TABLE)
