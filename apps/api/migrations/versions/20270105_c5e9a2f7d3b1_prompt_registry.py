"""prompt registry (AIQ-10): `prompt` and `prompt_version`, a project's saved prompts

A project's saved prompt is a name with numbered versions that never change, and labels (production, staging ...)
that point at version numbers. Blocks' prompt settings take one by name and label (`Node.prompts` in the IR); a
test run of the draft reads the version the label points at, and publishing copies that text into the block, so a
published version never changes when the prompt does. Both tables go with their project. On Postgres they get the
tenant policy like every organisation-owned table (see `agentcanvas/db/rls.py`; the conditions are copied here so
later changes to that module do not rewrite this migration). New, empty tables: nothing existing is rewritten.

Revision ID: c5e9a2f7d3b1
Revises: c3e7a9d1f5b8
Create Date: 2027-01-05 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "c5e9a2f7d3b1"
down_revision: str | None = "c3e7a9d1f5b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(JSONB(), "postgresql")
POLICY = "agentcanvas_tenant"
TABLES: dict[str, tuple[str, str]] = {
    "prompt": ("project_id", "project"),
    "prompt_version": ("prompt_id", "prompt"),
}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        "prompt",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("labels", JSON, server_default=sa.text("'{}'"), nullable=False),
        sa.Column("latest", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("project_id", "name", name="prompt_name"),
    )
    op.create_table(
        "prompt_version",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("prompt_id", sa.String(), sa.ForeignKey("prompt.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("prompt_id", "number", name="prompt_version_number"),
    )
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
            op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
            op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
            op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_table("prompt_version")
    op.drop_table("prompt")
