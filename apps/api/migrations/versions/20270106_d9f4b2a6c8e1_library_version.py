"""an organisation's block library (2027-01-06, DEV-9b)

`library_version` is one version of the organisation's library of custom blocks, tools and scripts
(`workspace/library.py`): its tag (unique in the organisation), the text files (`files`, path -> text), what they offer
(`meta`), their digest and size, who published it and when. Projects that pin a version copy its files into their
workspace, so no project row points here. It gets the tenant policy on Postgres (see `agentcanvas/db/rls.py`; the
condition is copied here so later changes to that module do not rewrite this migration).

A new table only: nothing existing changes.

Revision ID: d9f4b2a6c8e1
Revises: c3e7a9f1d5b2
Create Date: 2027-01-06 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d9f4b2a6c8e1"
down_revision: str | None = "c3e7a9f1d5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "library_version"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tag", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), server_default="", nullable=False),
        sa.Column("files", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("meta", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.UniqueConstraint("org_id", "tag", name="library_version_tag"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_table(TABLE)
