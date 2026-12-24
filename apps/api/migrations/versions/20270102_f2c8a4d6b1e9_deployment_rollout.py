"""staged rollouts of a deployment: canary and shadow (AIQ-03, 2027-01-02)

`deployment_rollout` is one staged rollout of a candidate version on a deployment: its mode (`canary`: a share of new
conversations run the candidate; `shadow`: a share of live runs are run again on it as dry runs nobody sees), the
percentages it moves through and where it is, the rules that roll it back on their own, and its status. One rollout
is pending or active per deployment (a partial unique index). The table gets the tenant policy on Postgres like every
organisation-owned table (see `agentcanvas/db/rls.py`; the condition is copied here so later changes to that module
do not rewrite this migration).

`release_request.action` also allows `rollout`: in an environment whose rule asks for approvals, a rollout waits for
them like a release does. On Postgres the constraint is replaced NOT VALID and validated afterwards (a validation does
not block writes); SQLite rebuilds the table.

Expand-only: a new table, and a check that allows one more value. Downgrade drops the table and removes rollout
requests before it narrows the check again.

Revision ID: f2c8a4d6b1e9
Revises: d4b8f1e6a2c7
Create Date: 2027-01-02 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2c8a4d6b1e9"
down_revision: str | None = "d4b8f1e6a2c7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "deployment_rollout"
TABLES: dict[str, tuple[str, str]] = {TABLE: ("deployment_id", "deployment")}  # copied, as in a3c7e9b1d5f2
ACTIONS = "action IN ('publish','promote','rollout')"
OLD_ACTIONS = "action IN ('publish','promote')"
ROLLING = sa.text("status IN ('pending','active')")


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _actions(rule: str) -> None:
    if op.get_bind().dialect.name != "postgresql":
        with op.batch_alter_table("release_request", recreate="always") as batch:
            batch.drop_constraint("release_request_action", type_="check")
            batch.create_check_constraint("release_request_action", rule)
        return
    replace = f"DROP CONSTRAINT IF EXISTS release_request_action, ADD CONSTRAINT release_request_action CHECK ({rule})"
    op.execute(f"ALTER TABLE release_request {replace} NOT VALID")
    with op.get_context().autocommit_block():  # VALIDATE: after the new constraint committed
        op.execute("ALTER TABLE release_request VALIDATE CONSTRAINT release_request_action")


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("deployment_id", sa.String(), sa.ForeignKey("deployment.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "candidate_version_id",
            sa.String(),
            sa.ForeignKey("workflow_version.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("live_version_id", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("percent", sa.Integer(), nullable=False),
        sa.Column("steps", _json(), nullable=False),
        sa.Column("step", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rules", _json(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("stats", _json(), nullable=True),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column("message", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("started_by", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("step_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_by", sa.Text(), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.CheckConstraint("mode IN ('canary','shadow')", name="deployment_rollout_mode"),
        sa.CheckConstraint(
            "status IN ('pending','active','completed','aborted','rolled_back','cancelled')",
            name="deployment_rollout_status",
        ),
        sa.CheckConstraint("percent >= 0 AND percent <= 100", name="deployment_rollout_percent"),
    )
    op.create_index("deployment_rollout_deployment_idx", TABLE, ["deployment_id", "created_at"])
    op.create_index("deployment_rollout_candidate_idx", TABLE, ["candidate_version_id"])
    op.create_index("deployment_rollout_status_idx", TABLE, ["status"])
    op.create_index(
        "deployment_rollout_once", TABLE, ["deployment_id"], unique=True, postgresql_where=ROLLING,
        sqlite_where=ROLLING,
    )  # fmt: skip
    _actions(ACTIONS)
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    # the older code knows no rollout requests: those still waiting go (decided ones are history it cannot show)
    op.execute("DELETE FROM release_request WHERE action = 'rollout'")
    _actions(OLD_ACTIONS)
    op.drop_index("deployment_rollout_once", TABLE)
    op.drop_index("deployment_rollout_status_idx", TABLE)
    op.drop_index("deployment_rollout_candidate_idx", TABLE)
    op.drop_index("deployment_rollout_deployment_idx", TABLE)
    op.drop_table(TABLE)
