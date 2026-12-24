"""a deployment as an app for the organisation's own people: form apps and the Apps gallery (HELP-6, 2026-12-28)

`deployment_app` holds a deployment's app settings: switched on or not, its title, description, icon and category in
the gallery, whether it is a form or a chat, who finds it (the organisation, the project's members, or anyone of the
organisation with its address) and how its result shows. No row: the deployment is no app, as before. It gets the
tenant policy on Postgres through its deployment (the condition is copied here, as in a3c7e9b1d5f2, so later changes
to `db/rls.py` do not rewrite this migration).

Revision ID: f3b7d1a9c5e2
Revises: e2f6a9c4b8d1
Create Date: 2026-12-28 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f3b7d1a9c5e2"
down_revision: str | None = "e2f6a9c4b8d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "deployment_app"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("deployment_id", "deployment")}  # copied, as in a3c7e9b1d5f2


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
        sa.Column(
            "deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("title", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("icon", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("category", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("mode", sa.Text(), server_default=sa.text("'form'"), nullable=False),
        sa.Column("audience", sa.Text(), server_default=sa.text("'org'"), nullable=False),
        sa.Column("output_layout", _json(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("submit_label", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.CheckConstraint("mode IN ('form','chat')", name="deployment_app_mode"),
        sa.CheckConstraint("audience IN ('org','project','link')", name="deployment_app_audience"),
    )
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
    op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
    op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
    op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_table(TABLE)
