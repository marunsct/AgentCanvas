"""action connections (HELP-1a): the project's `connection` rows become where flow steps that act send from

`connection` (project_id, kind, name, config) was unused. A flow step that acts (send an e-mail, call a web API)
names one of these: an SMTP server, or how to sign in to an API. Its secret part (a password, a token) is kept in
`secret_enc`, encrypted with the organisation's data key like project secrets; `config` keeps the rest. `status` says
whether its last test worked; `created_by`, `created_at` and `updated_at` say who made it and when it changed.

Expand-only: new nullable or defaulted columns, nothing existing changes. The table already has the row-level
security policy of the other tenant tables (by project).

Revision ID: 3e8b1f6a2c47
Revises: 17093146c0a8
Create Date: 2026-12-24 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3e8b1f6a2c47"
down_revision: str | None = "17093146c0a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("connection") as batch:
        batch.add_column(sa.Column("secret_enc", sa.LargeBinary(), nullable=True))
        batch.add_column(sa.Column("status", sa.Text(), server_default=sa.text("'untested'"), nullable=False))
        batch.add_column(sa.Column("status_detail", sa.Text(), nullable=True))
        batch.add_column(
            sa.Column(
                "created_by",
                sa.String(),
                sa.ForeignKey("app_user.id", ondelete="SET NULL", name="connection_created_by_fkey"),
                nullable=True,
            )
        )
        batch.add_column(
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
            )
        )
        batch.add_column(
            sa.Column(
                "updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("connection") as batch:
        batch.drop_column("updated_at")
        batch.drop_column("created_at")
        batch.drop_column("created_by")
        batch.drop_column("status_detail")
        batch.drop_column("status")
        batch.drop_column("secret_enc")
