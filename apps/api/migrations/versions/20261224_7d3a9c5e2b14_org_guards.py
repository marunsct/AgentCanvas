"""organisation guards (AIQ-02): `guard_connection`, `org_guard` and `guard_event`

- `guard_connection`: where an outside guard provider is (Presidio, Amazon Bedrock Guardrails, Azure AI Content
  Safety, a webhook), with its key encrypted with the organisation's data key.
- `org_guard`: a guard the organisation puts on runs at a stage (input, output, tool results, knowledge), which no
  workflow can leave out: it blocks, redacts or flags.
- `guard_event`: each guard decision (never the text checked), for the Safety page and its counts.

All three belong to an organisation: on Postgres they get the tenant policy like every organisation-owned table
(see `agentcanvas/db/rls.py`; the condition is copied here so later changes to that module do not rewrite this
migration). New, empty tables: nothing existing is rewritten or locked.

Revision ID: 7d3a9c5e2b14
Revises: 6b2d9e4f1a83
Create Date: 2026-12-24 18:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "7d3a9c5e2b14"
down_revision: str | None = "c3e8f1a6d2b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(JSONB(), "postgresql")
POLICY = "agentcanvas_tenant"
TABLES: dict[str, tuple[str, None]] = {
    "guard_connection": ("org_id", None),
    "org_guard": ("org_id", None),
    "guard_event": ("org_id", None),
}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")

    def org() -> sa.ForeignKey:
        return sa.ForeignKey("organization.id", ondelete="CASCADE")

    def user() -> sa.ForeignKey:
        return sa.ForeignKey("app_user.id", ondelete="SET NULL")

    op.create_table(
        "guard_connection",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), org(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("config", JSON, nullable=False),
        sa.Column("secret_enc", sa.LargeBinary(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'untested'"), nullable=False),
        sa.Column("status_detail", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(), user(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("org_id", "name"),
        sa.CheckConstraint("provider IN ('presidio','bedrock','azure','webhook')", name="guard_connection_provider"),
    )
    op.create_table(
        "org_guard",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), org(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column(
            "connection_id", sa.String(), sa.ForeignKey("guard_connection.id", ondelete="RESTRICT"), nullable=True
        ),
        sa.Column("settings", JSON, server_default=sa.text("'{}'"), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("environments", JSON, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("projects", JSON, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("fail_open", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", sa.String(), user(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("org_id", "name"),
        sa.CheckConstraint("stage IN ('input','output','tool_result','retrieval')", name="org_guard_stage"),
        sa.CheckConstraint(
            "provider IN ('pii','injection','moderation','presidio','bedrock','azure','webhook')",
            name="org_guard_provider",
        ),
        sa.CheckConstraint("action IN ('block','redact','flag')", name="org_guard_action"),
    )
    op.create_table(
        "guard_event",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), org(), nullable=False),
        sa.Column("project_id", sa.Text(), nullable=True),
        sa.Column("workflow_id", sa.Text(), nullable=True),
        sa.Column("deployment_id", sa.Text(), nullable=True),
        sa.Column("run_id", sa.Text(), nullable=True),
        sa.Column("guard_id", sa.Text(), nullable=True),
        sa.Column("guard", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("categories", JSON, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.CheckConstraint("outcome IN ('pass','flagged','redacted','blocked','error')", name="guard_event_outcome"),
    )
    op.create_index("guard_event_org_idx", "guard_event", ["org_id", "created_at"])
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
            op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
            op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
            op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_table("guard_event")
    op.drop_table("org_guard")
    op.drop_table("guard_connection")
