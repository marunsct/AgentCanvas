"""policies at run start, holds on new runs, and per-end-user limits on deployments (2026-12-24)

- `org_policy.runtime` says what a policy does when a run starts: `off` (only the editor and publishing check it),
  `warn` (the run goes on and notes the breach) or `block` (the run is refused). Existing policies become `warn`, so
  no run that worked before is refused after the upgrade; a policy made afterwards is `block` unless its admin says
  otherwise.
- `run_hold` is the kill switch's second half: while a hold is on, new runs of the organisation (or of one workflow or
  deployment) are refused, until it is released or its `until` passes. It gets the tenant policy on Postgres (see
  `agentcanvas/db/rls.py`; the condition is copied here so later changes to that module do not rewrite this
  migration).
- `deployment.limits` holds the per-end-user limits of a deployment (requests a minute, runs and USD a day); NULL:
  none. Nullable without a default, so no row is rewritten.

Revision ID: b5c9d2e8f1a4
Revises: 4f2b8c1d9e07
Create Date: 2026-12-24 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b5c9d2e8f1a4"
down_revision: str | None = "3e8b1f6a2c47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "run_hold"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2
RUNTIME = "runtime IN ('off','warn','block')"


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    # existing policies warn; new ones block (the column's default after the backfill)
    with op.batch_alter_table("org_policy") as batch:
        batch.add_column(sa.Column("runtime", sa.Text(), server_default=sa.text("'warn'"), nullable=False))
        batch.create_check_constraint("org_policy_runtime", RUNTIME)
    with op.batch_alter_table("org_policy") as batch:
        batch.alter_column("runtime", server_default=sa.text("'block'"), existing_type=sa.Text(), nullable=False)
    with op.batch_alter_table("deployment") as batch:
        batch.add_column(sa.Column("limits", _json(), nullable=True))
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_by", sa.Text(), nullable=True),
        sa.CheckConstraint("scope IN ('org','workflow','deployment')", name="run_hold_scope"),
        sa.CheckConstraint("(scope = 'org') = (target_id IS NULL)", name="run_hold_target"),
    )
    op.create_index("run_hold_org_idx", TABLE, ["org_id", "released_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_index("run_hold_org_idx", table_name=TABLE)
    op.drop_table(TABLE)
    with op.batch_alter_table("deployment") as batch:
        batch.drop_column("limits")
    with op.batch_alter_table("org_policy") as batch:
        batch.drop_constraint("org_policy_runtime", type_="check")
        batch.drop_column("runtime")
