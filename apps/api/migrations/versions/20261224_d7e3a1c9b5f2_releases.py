"""promotion, rollback and release approval (DEV-1, AIQ-04)

`deployment_release`: every change of the version a deployment serves (publish, promote, rollback), its history.
`environment_rule`: what it takes to release into an organisation's environment (approvals, who approves, from
which environment versions must come); no row keeps publishing as before. `release_request`: a release waiting for
approval, with the version it pins and the evidence taken when it was asked. A release request waits once per
workflow and environment (a partial unique index). The three tables have the row-level security policy of the other
tenant tables (see `agentcanvas/db/rls.py`). Only new tables: nothing existing changes.

Revision ID: d7e3a1c9b5f2
Revises: 95517734b484
Create Date: 2026-12-24 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d7e3a1c9b5f2"
down_revision: str | None = "95517734b484"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(JSONB(), "postgresql")
POLICY = "agentcanvas_tenant"
# the tables this migration adds to the row-level security of a3c7e9b1d5f2 (same shape as its TABLES)
TABLES: dict[str, tuple[str, str | None]] = {
    "environment_rule": ("org_id", None),
    "release_request": ("workflow_id", "workflow"),
    "deployment_release": ("deployment_id", "deployment"),
}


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
        "deployment_release",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(), sa.ForeignKey("workflow_version.id", ondelete="SET NULL"), nullable=True),
        sa.Column("semver", sa.Text(), nullable=False),
        sa.Column("previous_version_id", sa.Text(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("from_environment", sa.Text(), nullable=True),
        sa.Column("released_by", sa.Text(), nullable=True),
        sa.Column("approved_by", JSON, nullable=False),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column("message", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("created_at", at, server_default=now, nullable=False),
        sa.CheckConstraint("action IN ('publish','promote','rollback')", name="deployment_release_action"),
    )
    op.create_index("deployment_release_deployment_idx", "deployment_release", ["deployment_id", "created_at"])
    op.create_table(
        "environment_rule",
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("environment", sa.Text(), primary_key=True),
        sa.Column("required_approvals", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("approver_roles", JSON, nullable=False),
        sa.Column("allow_self", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("must_come_from", sa.Text(), nullable=True),
        sa.Column("direct_publish", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("request_ttl_hours", sa.Integer(), server_default=sa.text("168"), nullable=False),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.Column("updated_at", at, server_default=now, nullable=False),
        sa.CheckConstraint("required_approvals >= 0 AND required_approvals <= 5", name="environment_rule_approvals"),
    )
    op.create_table(
        "release_request",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("workflow_id", sa.String(), sa.ForeignKey("workflow.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(), sa.ForeignKey("workflow_version.id", ondelete="CASCADE"), nullable=False),
        sa.Column("environment", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("from_environment", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("requested_by", sa.Text(), nullable=True),
        sa.Column("message", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("required_approvals", sa.Integer(), nullable=False),
        sa.Column("approver_roles", JSON, nullable=False),
        sa.Column("allow_self", sa.Boolean(), nullable=False),
        sa.Column("approvals", JSON, nullable=False),
        sa.Column("evidence", JSON, nullable=False),
        sa.Column("live_version_id", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.Text(), nullable=True),
        sa.Column("decided_at", at, nullable=True),
        sa.Column("decision_comment", sa.Text(), nullable=True),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="SET NULL"), nullable=True),
        sa.Column("noticed_at", at, nullable=True),
        sa.Column("expires_at", at, nullable=False),
        sa.Column("created_at", at, server_default=now, nullable=False),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected','withdrawn','expired')", name="release_request_status"
        ),
        sa.CheckConstraint("action IN ('publish','promote')", name="release_request_action"),
    )
    op.create_index("release_request_workflow_idx", "release_request", ["workflow_id", "created_at"])
    op.create_index("release_request_status_idx", "release_request", ["status", "expires_at"])
    pending = sa.text("status = 'pending'")
    op.create_index(
        "release_request_pending_once", "release_request", ["workflow_id", "environment"], unique=True,
        postgresql_where=pending, sqlite_where=pending,
    )  # fmt: skip
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_index("release_request_pending_once", table_name="release_request")
    op.drop_index("release_request_status_idx", table_name="release_request")
    op.drop_index("release_request_workflow_idx", table_name="release_request")
    op.drop_table("release_request")
    op.drop_table("environment_rule")
    op.drop_index("deployment_release_deployment_idx", table_name="deployment_release")
    op.drop_table("deployment_release")
