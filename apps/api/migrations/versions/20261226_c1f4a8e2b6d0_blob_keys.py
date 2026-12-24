"""attached files and export parts may keep their bytes in a blob store (OPS-5a, 2026-12-26)

`stored_file.data` and `org_export_part.data` become nullable, and each row gains `blob_key`: the key of its bytes in
the blob store (`AGENTCANVAS_BLOB_STORE` fs or s3), NULL while the bytes are in the row. Existing rows keep their
bytes; `python -m agentcanvas.storage.migrate` moves them.

The downgrade refuses while any row's bytes are only in the blob store: move them back first
(`python -m agentcanvas.storage.migrate --to-db`).

Revision ID: c1f4a8e2b6d0
Revises: 9a4c7e1b2d60
Create Date: 2026-12-26 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1f4a8e2b6d0"
down_revision: str | None = "7d3a9c5e2b14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("stored_file", "org_export_part")


def upgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("blob_key", sa.Text(), nullable=True))
            batch.alter_column("data", existing_type=sa.LargeBinary(), nullable=True)


def downgrade() -> None:
    conn = op.get_bind()
    for table in TABLES:
        left = conn.execute(sa.text(f"SELECT count(*) FROM {table} WHERE data IS NULL")).scalar()
        if left:
            raise RuntimeError(
                f"{left} row(s) of {table} keep their bytes in the blob store only: run "
                "python -m agentcanvas.storage.migrate --to-db first"
            )
    for table in reversed(TABLES):
        with op.batch_alter_table(table) as batch:
            batch.alter_column("data", existing_type=sa.LargeBinary(), nullable=False)
            batch.drop_column("blob_key")
