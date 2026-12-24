"""a deployment's own runs-at-once limit (2027-01-01, OPS-4)

`deployment.max_concurrent_runs`: the most of a deployment's runs that go at once, for everyone together; more wait in
the run queue (runtime/admission.py). A project's own limit lives in its settings (`max_concurrent_runs`). A nullable
column: nothing existing is rewritten, and NULL keeps today's behaviour.

Revision ID: c9a2e6d4f8b1
Revises: b3e7f1a9c4d2
Create Date: 2027-01-01 11:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9a2e6d4f8b1"
down_revision: str | None = "b3e7f1a9c4d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("deployment") as batch:
        batch.add_column(sa.Column("max_concurrent_runs", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("deployment") as batch:
        batch.drop_column("max_concurrent_runs")
