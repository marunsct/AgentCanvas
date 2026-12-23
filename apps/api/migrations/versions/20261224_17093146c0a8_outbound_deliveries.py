"""organisation event webhooks (DEV-4) and run result delivery and failure alerts (HELP-2)

- `event_subscription`: an organisation's event webhook (an https address, the event types it wants, of every
  project or one, its signing secret encrypted with the organisation's data key); `event_delivery`: each event to
  send to one of them, an outbox that is also the delivery log.
- `run_notify_rule`: where a workflow's results and failure alerts go (e-mail, Slack, Teams or a webhook, encrypted
  with the organisation's data key); `run_notice`: each message to send, an outbox.

The outboxes are delivered at least once by every server (services/outbox.py). All four tables have the row-level
security policy of the other tenant tables (see `agentcanvas/db/rls.py`). New tables only: nothing existing changes.

Revision ID: 17093146c0a8
Revises: 95517734b484
Create Date: 2026-12-24 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "17093146c0a8"
down_revision: str | None = "95517734b484"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
# the tables this migration adds to the row-level security of a3c7e9b1d5f2 (same shape as its TABLES)
TABLES: dict[str, tuple[str, str | None]] = {
    "run_notify_rule": ("workflow_id", "workflow"),
    "run_notice": ("org_id", None),
    "event_subscription": ("org_id", None),
    "event_delivery": ("org_id", None),
}


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    if parent is None:
        own = f"{column} = current_setting('matura.tenant_id', true)"
    else:
        own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON(none_as_null=True).with_variant(postgresql.JSONB(none_as_null=True), "postgresql")


def _outbox_columns() -> list[sa.Column]:
    at = sa.DateTime(timezone=True)
    return [
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_at", at, server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("last_status", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("delivered_at", at, nullable=True),
        sa.Column("created_at", at, server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def upgrade() -> None:
    at = sa.DateTime(timezone=True)
    pending = sa.text("status = 'pending'")
    op.create_table(
        "run_notify_rule",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("workflow_id", sa.String(), sa.ForeignKey("workflow.id", ondelete="CASCADE"), nullable=False),
        sa.Column("trigger_id", sa.String(), sa.ForeignKey("trigger.id", ondelete="CASCADE"), nullable=True),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="CASCADE"), nullable=True),
        sa.Column("events", _json(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("target", sa.LargeBinary(), nullable=False),
        sa.Column("target_hint", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("consecutive", sa.SmallInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column("template", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("streak", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("alerting", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("alerted_at", at, nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", at, server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", at, server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("channel IN ('email','slack','teams','webhook')", name="run_notify_rule_channel"),
    )
    op.create_index("run_notify_rule_workflow_idx", "run_notify_rule", ["workflow_id"])
    op.create_index("run_notify_rule_trigger_idx", "run_notify_rule", ["trigger_id"])
    op.create_index("run_notify_rule_deployment_idx", "run_notify_rule", ["deployment_id"])
    op.create_table(
        "run_notice",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rule_id", sa.String(), sa.ForeignKey("run_notify_rule.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(), nullable=True),
        sa.Column("event", sa.Text(), nullable=False),
        sa.Column("message", sa.LargeBinary(), nullable=False),
        *_outbox_columns(),
        sa.CheckConstraint("status IN ('pending','delivered','failed')", name="run_notice_status"),
    )
    op.create_index("run_notice_due_idx", "run_notice", ["next_at"], postgresql_where=pending, sqlite_where=pending)
    op.create_index("run_notice_rule_idx", "run_notice", ["rule_id", "created_at"])
    op.create_index("run_notice_org_idx", "run_notice", ["org_id"])
    op.create_table(
        "event_subscription",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("types", _json(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("secret", sa.LargeBinary(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", at, server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", at, server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    )
    op.create_index("event_subscription_org_idx", "event_subscription", ["org_id"])
    op.create_index("event_subscription_project_idx", "event_subscription", ["project_id"])
    op.create_table(
        "event_delivery",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "subscription_id", sa.String(), sa.ForeignKey("event_subscription.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("event_id", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("payload", _json(), nullable=False),
        *_outbox_columns(),
        sa.CheckConstraint("status IN ('pending','delivered','failed')", name="event_delivery_status"),
    )
    op.create_index(
        "event_delivery_due_idx", "event_delivery", ["next_at"], postgresql_where=pending, sqlite_where=pending
    )
    op.create_index("event_delivery_subscription_idx", "event_delivery", ["subscription_id", "created_at"])
    op.create_index("event_delivery_org_idx", "event_delivery", ["org_id"])
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    for table in ("event_delivery", "event_subscription", "run_notice", "run_notify_rule"):
        op.drop_table(table)  # its indexes and policy go with it
