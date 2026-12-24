"""A conversation keeps that it only shows what it would do

`thread.preview`: set for a conversation started by a saved test, an experiment, a dry run or a rollout's shadow run.
What continues it (an approval in the Inbox, a Wait step's time, a hand-over) previews too: before, the answer started
an ordinary run, which really sent the e-mail the test had promised only to show.

Revision ID: f3a8c1e6d4b2
Revises: e7d2b9f4a6c3
Create Date: 2027-01-07 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3a8c1e6d4b2"
down_revision: str | None = "e7d2b9f4a6c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("thread") as batch:
        batch.add_column(sa.Column("preview", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("thread") as batch:
        batch.drop_column("preview")
