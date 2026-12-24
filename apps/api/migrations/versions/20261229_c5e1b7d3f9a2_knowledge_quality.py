"""retrieval quality: document metadata, a knowledge base's reranker, unanswered questions (AIQ-07, 2026-12-29)

`knowledge_document.meta` is what a Search knowledge step's filter matches ({"team": "sales", "year": 2026});
`knowledge_base.rerank` names the reranker its searches reorder their passages with (a project model, or an HTTP
/rerank service). `knowledge_miss` is one row per question a run's search found nothing for: the knowledge base's
unanswered-questions report. Its rows go with their run (and their knowledge base), and the table gets the tenant
policy on Postgres like every organisation-owned table (see `agentcanvas/db/rls.py`; the condition is copied here so
later changes to that module do not rewrite this migration).

Expand-only: a new table and two nullable columns, empty on existing rows (no filter matches nothing, no reranker
keeps today's order). Downgrade drops them.

Revision ID: c5e1b7d3f9a2
Revises: a9d4f2c6e8b1
Create Date: 2026-12-29 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c5e1b7d3f9a2"
down_revision: str | None = "a9d4f2c6e8b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "knowledge_miss"
TABLES: dict[str, tuple[str, str]] = {TABLE: ("kb_id", "knowledge_base")}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    with op.batch_alter_table("knowledge_document") as batch:
        batch.add_column(sa.Column("meta", _json(), nullable=True))
    with op.batch_alter_table("knowledge_base") as batch:
        batch.add_column(sa.Column("rerank", _json(), nullable=True))
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("kb_id", sa.String(), sa.ForeignKey("knowledge_base.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(), sa.ForeignKey("run.id", ondelete="CASCADE"), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    )
    op.create_index("knowledge_miss_kb", TABLE, ["kb_id", "created_at"])
    op.create_index("ix_knowledge_miss_run_id", TABLE, ["run_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_index("ix_knowledge_miss_run_id", TABLE)
    op.drop_index("knowledge_miss_kb", TABLE)
    op.drop_table(TABLE)
    with op.batch_alter_table("knowledge_base") as batch:
        batch.drop_column("rerank")
    with op.batch_alter_table("knowledge_document") as batch:
        batch.drop_column("meta")
