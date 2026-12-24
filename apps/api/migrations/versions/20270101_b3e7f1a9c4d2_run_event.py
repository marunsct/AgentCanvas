"""shared run event stream (2027-01-01, OPS-2b)

`run_event` keeps a run's events for a moment, so that any server can stream a run another server runs (a worker, or
another replica behind the load balancer): the run's server writes them in small batches as they happen, and the
others follow them from here. A row per event, keyed by the run and its number; the run's last row marks the end of
its stream. Rows go a while after their run ended (AGENTCANVAS_RUN_EVENTS_KEEP_S) and with the run. A new table:
nothing existing is rewritten.

Revision ID: b3e7f1a9c4d2
Revises: d6b1f3a9e2c5
Create Date: 2027-01-01 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b3e7f1a9c4d2"
down_revision: str | None = "d6b1f3a9e2c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


POLICY = "agentcanvas_tenant"
TABLE = "run_event"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("run_id", "run")}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        TABLE,
        sa.Column("run_id", sa.String(), sa.ForeignKey("run.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seq", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("payload", json, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.PrimaryKeyConstraint("run_id", "seq"),
    )
    if op.get_bind().dialect.name == "postgresql":  # a run's events belong to the run's organisation
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_table(TABLE)
