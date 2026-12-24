"""the service operator's controls (OPS-7a, 2026-12-26)

An organisation the operator suspended (`operator_suspended_at`, with who and why), apart from `suspended_at`, which
means "being deleted" and which an organisation's admin can take back. A membership the operator took for support
(`support_until`, `support_reason`): a viewer seat that ends by itself and that the organisation's admins see.

Revision ID: d8b3e5f1a7c4
Revises: c1f4a8e2b6d0
Create Date: 2026-12-26 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8b3e5f1a7c4"
down_revision: str | None = "c1f4a8e2b6d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("organization") as batch:
        batch.add_column(sa.Column("operator_suspended_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("operator_suspended_by", sa.Text(), nullable=True))
        batch.add_column(sa.Column("operator_suspend_reason", sa.Text(), nullable=True))
    with op.batch_alter_table("membership") as batch:
        batch.add_column(sa.Column("support_until", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("support_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("membership") as batch:
        batch.drop_column("support_reason")
        batch.drop_column("support_until")
    with op.batch_alter_table("organization") as batch:
        batch.drop_column("operator_suspend_reason")
        batch.drop_column("operator_suspended_by")
        batch.drop_column("operator_suspended_at")
