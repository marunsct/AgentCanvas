"""a share link's chat page may offer voice: speak a message, hear the answers (2026-12-25)

Off for every existing link, so nothing changes until a builder switches it on.

Revision ID: c3d8f0a4e6b1
Revises: 9a4c7e1b2d60
Create Date: 2026-12-25 02:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3d8f0a4e6b1"
down_revision: str | None = "d8b3e5f1a7c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("deployment_share") as batch:
        batch.add_column(sa.Column("voice", sa.Boolean(), server_default=sa.text("false"), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("deployment_share") as batch:
        batch.drop_column("voice")
