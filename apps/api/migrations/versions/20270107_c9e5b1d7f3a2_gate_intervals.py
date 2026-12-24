"""release gates that ask for the lower bound, enough labels and a recent calibration (N6, 2027-01-07)

Existing gates keep measuring as they did: point estimates, calibrations on 20 runs or more, of any age.

Revision ID: c9e5b1d7f3a2
Revises: b7d3f9a5c1e8
Create Date: 2027-01-07 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e5b1d7f3a2"
down_revision: str | None = "b7d3f9a5c1e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    off = sa.text("false")
    op.add_column("release_gate", sa.Column("use_lower_bound", sa.Boolean(), server_default=off, nullable=False))
    op.add_column("release_gate", sa.Column("judge_min_labels", sa.Integer(), nullable=True))
    op.add_column("release_gate", sa.Column("judge_max_age_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    for column in ("judge_max_age_days", "judge_min_labels", "use_lower_bound"):
        op.drop_column("release_gate", column)
