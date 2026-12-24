"""The published workspace commit of each project (OPS-5b, 2026-12-29)

`project.workspace_head` names the workspace commit whose git bundle the blob store keeps when
AGENTCANVAS_WORKSPACE_STORAGE=object; each server brings its own copy of the workspace up to it. A nullable column
on an existing table: nothing existing changes (NULL = nothing published, as for every project today).

Revision ID: a9d2f4c7e1b3
Revises: f3a7c1e9d2b6
Create Date: 2026-12-29 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9d2f4c7e1b3"
down_revision: str | None = "c8d2f4a6e1b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("project") as batch:
        batch.add_column(sa.Column("workspace_head", sa.String(64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("project") as batch:
        batch.drop_column("workspace_head")
