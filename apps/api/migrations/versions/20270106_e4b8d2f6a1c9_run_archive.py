"""Old runs' content in the blob store, and conversations' pruned checkpoints (OPS-12, 2027-01-06)

`run.archive_key` names the blob (gzipped JSON lines) that holds a finished run's events and recording once
AGENTCANVAS_RUN_ARCHIVE_DAYS moved them out of the row (`run.archived_at` says when); `thread.pruned_at` is when a
finished conversation's checkpoints were last cut down to the latest one (AGENTCANVAS_CHECKPOINT_PRUNE_DAYS). The
partial index finds the finished runs still to archive without reading the others. Nullable columns on existing
tables: nothing existing changes (NULL = in the row, never pruned, as for every run and conversation today).

Revision ID: e4b8d2f6a1c9
Revises: d9f4b2a6c8e1
Create Date: 2027-01-06 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4b8d2f6a1c9"
down_revision: str | None = "d9f4b2a6c8e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TO_ARCHIVE = "archived_at IS NULL AND ended_at IS NOT NULL"


def upgrade() -> None:
    with op.batch_alter_table("run") as batch:
        batch.add_column(sa.Column("archive_key", sa.Text(), nullable=True))
        batch.add_column(sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("thread") as batch:
        batch.add_column(sa.Column("pruned_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "run_archive_idx",
        "run",
        ["ended_at"],
        postgresql_where=sa.text(TO_ARCHIVE),
        sqlite_where=sa.text(TO_ARCHIVE),
    )


def downgrade() -> None:
    op.drop_index("run_archive_idx", table_name="run")
    with op.batch_alter_table("thread") as batch:
        batch.drop_column("pruned_at")
    with op.batch_alter_table("run") as batch:
        batch.drop_column("archived_at")
        batch.drop_column("archive_key")
