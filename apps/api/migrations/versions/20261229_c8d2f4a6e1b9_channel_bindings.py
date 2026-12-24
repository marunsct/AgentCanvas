"""a deployment people talk to from Slack: channel bindings, their threads and the replies to post (HELP-5a, 2026-12-29)

- `channel_binding`: a deployment's Slack app (one per deployment and kind): its bot token and signing secret,
  encrypted with the organisation's data key, what Slack said the token is for, and whether it is on.
- `channel_thread`: a Slack thread as one of the deployment's conversations (deleted with the conversation).
- `channel_reply`: each message to post to Slack (a run's answer, a question, an approval with its buttons), an
  outbox delivered at least once by every server (services/outbox.py).

All three get the row-level security policy of the other tenant tables (the condition is copied here, as in
a3c7e9b1d5f2, so later changes to `db/rls.py` do not rewrite this migration). New tables only: nothing existing
changes.

Revision ID: c8d2f4a6e1b9
Revises: b7e4c2a9d5f1
Create Date: 2026-12-29 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c8d2f4a6e1b9"
down_revision: str | None = "b7e4c2a9d5f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
# the tables this migration adds to the row-level security of a3c7e9b1d5f2 (same shape as its TABLES)
TABLES: dict[str, tuple[str, str | None]] = {
    "channel_binding": ("deployment_id", "deployment"),
    "channel_thread": ("binding_id", "channel_binding"),
    "channel_reply": ("org_id", None),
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


def upgrade() -> None:
    at = sa.DateTime(timezone=True)
    now = sa.text("CURRENT_TIMESTAMP")
    pending = sa.text("status = 'pending'")
    op.create_table(
        "channel_binding",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.Text(), server_default=sa.text("'slack'"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'new'"), nullable=False),
        sa.Column("config", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("secret_enc", sa.LargeBinary(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column("created_at", at, server_default=now, nullable=False),
        sa.Column("updated_at", at, server_default=now, nullable=False),
        sa.CheckConstraint("kind IN ('slack','teams')", name="channel_binding_kind"),
        sa.CheckConstraint("status IN ('new','ready','error')", name="channel_binding_status"),
        sa.UniqueConstraint("deployment_id", "kind", name="channel_binding_once"),
    )
    op.create_table(
        "channel_thread",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("binding_id", sa.String(), sa.ForeignKey("channel_binding.id", ondelete="CASCADE"), nullable=False),
        sa.Column("external_key", sa.Text(), nullable=False),
        sa.Column("thread_id", sa.String(), sa.ForeignKey("thread.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("thread_ts", sa.Text(), nullable=False),
        sa.Column("started_by", sa.Text(), nullable=False),
        sa.Column("noticed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", at, server_default=now, nullable=False),
        sa.UniqueConstraint("binding_id", "external_key", name="channel_thread_once"),
    )
    op.create_index("channel_thread_thread_idx", "channel_thread", ["thread_id"])
    op.create_table(
        "channel_reply",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("binding_id", sa.String(), sa.ForeignKey("channel_binding.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(), nullable=True),
        sa.Column("message", sa.LargeBinary(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_at", at, server_default=now, nullable=False),
        sa.Column("last_status", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("delivered_at", at, nullable=True),
        sa.Column("created_at", at, server_default=now, nullable=False),
        sa.CheckConstraint("status IN ('pending','delivered','failed')", name="channel_reply_status"),
    )
    op.create_index(
        "channel_reply_due_idx", "channel_reply", ["next_at"], postgresql_where=pending, sqlite_where=pending
    )
    op.create_index("channel_reply_binding_idx", "channel_reply", ["binding_id"])
    op.create_index("channel_reply_org_idx", "channel_reply", ["org_id"])
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_table("channel_reply")
    op.drop_table("channel_thread")
    op.drop_table("channel_binding")
