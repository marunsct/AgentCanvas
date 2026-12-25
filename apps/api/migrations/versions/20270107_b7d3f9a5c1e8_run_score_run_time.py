"""when the scored run finished, and whether a backfill scored it (N5, 2027-01-07)

Drift windows go by the time of the run, not of its scoring. Scores from before have no `run_at`: they keep counting at
the time they were given.

Revision ID: b7d3f9a5c1e8
Revises: a1c4e8f2b6d3
Create Date: 2027-01-07 09:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d3f9a5c1e8"
down_revision: str | None = "a1c4e8f2b6d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("run_score", sa.Column("run_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("run_score", sa.Column("backfilled", sa.Boolean(), server_default=sa.text("false"), nullable=False))


def downgrade() -> None:
    op.drop_column("run_score", "backfilled")
    op.drop_column("run_score", "run_at")
