"""business connectors: an organisation's set-up of each, and how their sign-ins renew (2026-12-24)

`org_connector` is one row per organisation and connector an admin set up (switched on, its settings such as a
Zendesk subdomain, and later a manifest the organisation made itself). It gets the tenant policy on Postgres (see
`agentcanvas/db/rls.py`; the condition is copied here so later changes to that module do not rewrite this migration).

A connector's connection is an `oauth_connection` row like an MCP server's, keyed `connector:<id>`. Two columns say
how it differs, both empty or true for every existing row, so existing sign-ins behave as before:
`oauth_flow.send_resource` (business providers get no RFC 8707 `resource` parameter) and `meta` on the flow and the
connection (which connector, how the client authenticates at the token endpoint, which token types it hands out).

Revision ID: 3f1c8e2a9b7d
Revises: 95517734b484
Create Date: 2026-12-24 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3f1c8e2a9b7d"
down_revision: str | None = "17093146c0a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "org_connector"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        TABLE,
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("connector_id", sa.Text(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("params", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("manifest", _json(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    )
    with op.batch_alter_table("oauth_flow") as batch:
        batch.add_column(sa.Column("send_resource", sa.Boolean(), server_default=sa.text("true"), nullable=False))
        batch.add_column(sa.Column("meta", _json(), nullable=True))
    with op.batch_alter_table("oauth_connection") as batch:
        batch.add_column(sa.Column("meta", _json(), nullable=True))
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    with op.batch_alter_table("oauth_connection") as batch:
        batch.drop_column("meta")
    with op.batch_alter_table("oauth_flow") as batch:
        batch.drop_column("meta")
        batch.drop_column("send_resource")
    op.drop_table(TABLE)
