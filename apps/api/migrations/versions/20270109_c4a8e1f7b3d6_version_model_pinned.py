"""A version keeps the project's model its blocks followed when it was saved

`workflow_version.model_pinned`: true for versions saved from now on. Versions that exist stay false: their blocks that
follow the project's model go on following it, until the workflow is published again. `project_model`: the model such
blocks kept, and the blocks as the draft had them.

Revision ID: c4a8e1f7b3d6
Revises: a6e2c4f8b1d5
Create Date: 2027-01-09 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4a8e1f7b3d6"
down_revision: str | None = "a6e2c4f8b1d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON(none_as_null=True).with_variant(postgresql.JSONB(none_as_null=True), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("workflow_version") as batch:
        batch.add_column(sa.Column("model_pinned", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("project_model", JSON, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("workflow_version") as batch:
        batch.drop_column("project_model")
        batch.drop_column("model_pinned")
