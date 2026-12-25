"""how far the run content backfill got (2027-01-02, SEC-8)

`content_seal_progress`: one row per table (or table and organisation) that `python -m agentcanvas.security.run_content
seal` goes through, with the primary key of the last row it looked at, so a stopped backfill goes on from there. No
column of an existing table changes: run content keeps its JSON and text columns, holding an envelope once encrypted.

Revision ID: e5c1a7d3f9b2
Revises: f2c8a4d6b1e9
Create Date: 2027-01-02 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5c1a7d3f9b2"
down_revision: str | None = "f2c8a4d6b1e9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "content_seal_progress",
        sa.Column("name", sa.Text(), primary_key=True),
        sa.Column("last_key", sa.Text(), nullable=True),
        sa.Column("done", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("sealed", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("content_seal_progress")
