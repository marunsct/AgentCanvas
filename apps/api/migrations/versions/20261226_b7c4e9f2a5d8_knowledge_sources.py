"""knowledge sources (COMP-6): a knowledge base kept in step with a Google Drive folder or an S3 bucket

`knowledge_source` is one row per folder (or bucket prefix) a knowledge base follows: which connector (`google_drive`,
or `s3` for an S3-compatible bucket), its settings (`config`: the folder, or the bucket, prefix and the project
secrets that hold its keys; never a key itself), how often it is synced, the last result, and `claimed_at` /
`synced_at`, with which one replica at a time claims a sync. `cursor` keeps a provider's change cursor for sources
that list changes rather than everything (none yet); `mirror_permissions` is for permission mirroring (later). The
table gets the tenant policy on Postgres like every organisation-owned table (see `agentcanvas/db/rls.py`; the
condition is copied here so later changes to that module do not rewrite this migration).

`knowledge_document` gains where a synced document came from: `source_id`, the item's id there (`external_id`) and
its revision (`external_rev`), so a sync fetches only what changed and removes what was deleted, and `acl` for
permission mirroring (later). All empty for existing documents, which keep behaving as before.

Expand-only: a new table, nullable columns and one index. Downgrade drops the synced documents with the columns
(their chunks go with them) and the table.

Revision ID: b7c4e9f2a5d8
Revises: e8b2d4f6a1c3
Create Date: 2026-12-26 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7c4e9f2a5d8"
down_revision: str | None = "e8b2d4f6a1c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "knowledge_source"
TABLES: dict[str, tuple[str, str]] = {TABLE: ("kb_id", "knowledge_base")}  # copied, as in a3c7e9b1d5f2
COLUMNS = ("acl", "external_rev", "external_id", "source_id")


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
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("kb_id", sa.String(), sa.ForeignKey("knowledge_base.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connector", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("config", _json(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("every_hours", sa.Integer(), nullable=True),
        sa.Column("cursor", _json(), nullable=True),
        sa.Column("mirror_permissions", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last", _json(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    )
    op.create_index("knowledge_source_kb", TABLE, ["kb_id"])
    with op.batch_alter_table("knowledge_document") as batch:
        batch.add_column(
            sa.Column(
                "source_id", sa.String(),
                sa.ForeignKey("knowledge_source.id", name="knowledge_document_source_fk", ondelete="CASCADE"),
                nullable=True,
            )
        )  # fmt: skip
        batch.add_column(sa.Column("external_id", sa.Text(), nullable=True))
        batch.add_column(sa.Column("external_rev", sa.Text(), nullable=True))
        batch.add_column(sa.Column("acl", _json(), nullable=True))
    # one document per item of a source (NULLs differ: uploads, pages and text have none); leads the cascade too
    op.create_index("knowledge_document_source", "knowledge_document", ["source_id", "external_id"], unique=True)
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    # synced documents cannot stay without their source: their chunks first (SQLite does not cascade by default)
    op.execute(
        sa.text(
            "DELETE FROM knowledge_chunk WHERE doc_id IN (SELECT id FROM knowledge_document WHERE source_id IS NOT NULL)"
        )
    )
    op.execute(sa.text("DELETE FROM knowledge_document WHERE source_id IS NOT NULL"))
    op.drop_index("knowledge_document_source", "knowledge_document")
    with op.batch_alter_table("knowledge_document") as batch:
        if op.get_bind().dialect.name == "postgresql":
            batch.drop_constraint("knowledge_document_source_fk", type_="foreignkey")
        for column in COLUMNS:
            batch.drop_column(column)
    op.drop_index("knowledge_source_kb", TABLE)
    op.drop_table(TABLE)
