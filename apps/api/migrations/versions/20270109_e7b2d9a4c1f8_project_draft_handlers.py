"""Event handlers that started a draft before a release rule asked for an environment

`project.draft_handlers`: {handler: sha256 of its file}. Projects that exist stay NULL: their handlers are noted, as
they are, at the project's next event, and go on starting drafts until their file changes.

Revision ID: e7b2d9a4c1f8
Revises: c4a8e1f7b3d6
Create Date: 2027-01-09 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e7b2d9a4c1f8"
down_revision: str | None = "c4a8e1f7b3d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON(none_as_null=True).with_variant(postgresql.JSONB(none_as_null=True), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("project") as batch:
        batch.add_column(sa.Column("draft_handlers", JSON, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("project") as batch:
        batch.drop_column("draft_handlers")
