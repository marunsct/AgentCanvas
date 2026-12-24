"""idempotency keys (DEV-3): `idempotency_key`

The `Idempotency-Key` a caller sent with a request that starts or releases something, and once answered the answer
(encrypted with the organisation's data key), kept for a day so a retry gets it again instead of doing it twice
(`agentcanvas/api/idempotency.py`).

It belongs to an organisation: on Postgres it gets the tenant policy like every organisation-owned table (see
`agentcanvas/db/rls.py`; the condition is copied here so later changes to that module do not rewrite this
migration). A new, empty table: nothing existing is rewritten or locked.

Revision ID: f1b6d3a8c2e7
Revises: e4a7c1f9b3d2
Create Date: 2026-12-28 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f1b6d3a8c2e7"
down_revision: str | None = "e4a7c1f9b3d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "idempotency_key"
TABLES: dict[str, tuple[str, None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON(none_as_null=True).with_variant(postgresql.JSONB(none_as_null=True), "postgresql")


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), server_default=sa.text("'started'"), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("headers", _json(), nullable=True),
        sa.Column("body_enc", sa.LargeBinary(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("org_id", "scope", "key"),
        sa.CheckConstraint("state IN ('started','done')", name="idempotency_key_state"),
    )
    op.create_index("idempotency_key_expires_idx", TABLE, ["expires_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_index("idempotency_key_expires_idx", table_name=TABLE)
    op.drop_table(TABLE)
