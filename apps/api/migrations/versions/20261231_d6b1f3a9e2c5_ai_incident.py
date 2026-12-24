"""the organisation's AI incident register (AIQ-11, 2026-12-31)

- `ai_incident`: one incident of an AI system, written by a person or drafted by the server for a high-risk system
  (a rollback, an online evaluator's alert, a spike of guard blocks). `source_ref` is unique per organisation, so
  several servers drafting the same thing at once write it once. Its deployment is set to NULL when the deployment
  is deleted: the register outlives what it is about.

It gets the row-level security policy of the other tenant tables (the condition is copied here, as in
a3c7e9b1d5f2). A new table only: nothing existing changes.

Revision ID: d6b1f3a9e2c5
Revises: a4e8c2f6b1d3
Create Date: 2026-12-31 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d6b1f3a9e2c5"
down_revision: str | None = "a4e8c2f6b1d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLES: dict[str, tuple[str, str | None]] = {"ai_incident": ("org_id", None)}


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    if parent is None:
        own = f"{column} = current_setting('matura.tenant_id', true)"
    else:
        own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    at = sa.DateTime(timezone=True)
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        "ai_incident",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="SET NULL"), nullable=True),
        sa.Column("workflow_id", sa.Text(), nullable=True),
        sa.Column("environment", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("severity", sa.Text(), server_default=sa.text("'medium'"), nullable=False),
        sa.Column("serious", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("source", sa.Text(), server_default=sa.text("'manual'"), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=True),
        sa.Column("root_cause", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("actions", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("authority_ref", sa.Text(), nullable=True),
        sa.Column("occurred_at", at, server_default=now, nullable=False),
        sa.Column("reported_at", at, nullable=True),
        sa.Column("closed_at", at, nullable=True),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.Column("created_at", at, server_default=now, nullable=False),
        sa.Column("updated_at", at, server_default=now, nullable=False),
        sa.CheckConstraint("status IN ('draft','open','closed','dismissed')", name="ai_incident_status"),
        sa.CheckConstraint("severity IN ('low','medium','high','critical')", name="ai_incident_severity"),
        sa.CheckConstraint("source IN ('manual','rollback','eval_alert','guard_spike')", name="ai_incident_source"),
        sa.UniqueConstraint("org_id", "source_ref", name="ai_incident_once"),
    )
    op.create_index("ai_incident_org_idx", "ai_incident", ["org_id", "id"])
    op.create_index("ai_incident_deployment_idx", "ai_incident", ["deployment_id"])
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_table("ai_incident")
