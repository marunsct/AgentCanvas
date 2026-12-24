"""what a red-team run covered, and what a release gate asks of it (N2, 2027-01-07)

`experiment.red_team` is written by the server when it starts a red-team run: which attack each example is, and the
judge. Runs from before have none: they still count for a gate that names no categories, number of attacks or judge,
as every existing gate does.

Revision ID: a1c4e8f2b6d3
Revises: e7d2b9f4a6c3
Create Date: 2027-01-07 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a1c4e8f2b6d3"
down_revision: str | None = "e7d2b9f4a6c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("experiment", sa.Column("red_team", _json(), nullable=True))
    op.add_column("release_gate", sa.Column("red_team_categories", _json(), nullable=True))
    op.add_column("release_gate", sa.Column("red_team_min_attacks", sa.Integer(), nullable=True))
    op.add_column("release_gate", sa.Column("red_team_judge", sa.Text(), nullable=True))


def downgrade() -> None:
    for column in ("red_team_judge", "red_team_min_attacks", "red_team_categories"):
        op.drop_column("release_gate", column)
    op.drop_column("experiment", "red_team")
