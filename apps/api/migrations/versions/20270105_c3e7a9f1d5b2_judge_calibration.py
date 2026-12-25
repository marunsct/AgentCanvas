"""judge calibration (AIQ-08b): `evaluator.calibration`, `release_gate.judge_min_kappa`

`evaluator.calibration` keeps an evaluator's last calibration against people's labels (agreement, Cohen's kappa,
confusion counts, where the labels came from and a fingerprint of the settings that scored). `release_gate` gains
`judge_min_kappa`: every AI judge the gate measures with must be calibrated with those settings, at least that well.
Two nullable columns with no default on existing tables: nothing existing is rewritten, and both stay null (never
calibrated; no calibration condition) until someone sets them.

Revision ID: c3e7a9f1d5b2
Revises: b8d3f5a1c7e4
Create Date: 2027-01-05 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3e7a9f1d5b2"
down_revision: str | None = "b8d3f5a1c7e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    with op.batch_alter_table("evaluator") as batch:
        batch.add_column(sa.Column("calibration", json, nullable=True))
    with op.batch_alter_table("release_gate") as batch:
        batch.add_column(sa.Column("judge_min_kappa", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("release_gate") as batch:
        batch.drop_column("judge_min_kappa")
    with op.batch_alter_table("evaluator") as batch:
        batch.drop_column("calibration")
