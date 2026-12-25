"""A version keeps whether its runs load the workspace code it was made with

`workflow_version.code_pinned`: true for versions saved from now on. Versions that exist stay false: they go on running
the project's code as it is, until the workflow is published again.

Revision ID: a6e2c4f8b1d5
Revises: b6d1f4a9c2e7
Create Date: 2027-01-08 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6e2c4f8b1d5"
down_revision: str | None = "b6d1f4a9c2e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("workflow_version") as batch:
        batch.add_column(sa.Column("code_pinned", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("workflow_version") as batch:
        batch.drop_column("code_pinned")
