"""model measurements for routing (AIQ-06b): `model_stat`, `run.models`

`model_stat` counts an organisation's model calls per UTC day and model, and how long they took: a model block that
picks "the fastest" of its candidates reads it. `run.models` names the models that answered a run (no content: model
ids), so the run's scores count for them when a block picks "the best rated".

`model_stat` belongs to an organisation: on Postgres it gets the tenant policy like every organisation-owned table
(see `agentcanvas/db/rls.py`; the condition is copied here so later changes to that module do not rewrite this
migration). A new, empty table, and a nullable column with no default on `run`: nothing existing is rewritten.

Revision ID: b8d3f5a1c7e4
Revises: a7e2c4f9d1b6
Create Date: 2027-01-04 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b8d3f5a1c7e4"
down_revision: str | None = "a7e2c4f9d1b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "model_stat"
TABLES: dict[str, tuple[str, None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def upgrade() -> None:
    json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.add_column("run", sa.Column("models", json, nullable=True))
    op.create_table(
        TABLE,
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("calls", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("timed", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("latency_ms", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("org_id", "day", "model"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_table(TABLE)
    with op.batch_alter_table("run") as batch:
        batch.drop_column("models")
