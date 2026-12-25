"""a Git link names its host: GitHub, GitLab, Bitbucket or Azure DevOps, a self-managed server, a token or a GitHub
App (DEV-8, 2026-12-27)

Every existing link is a GitHub.com one with a token, which the defaults say, so nothing changes for them.

Revision ID: e5a9c3b7d1f4
Revises: c3d8f0a4e6b1
Create Date: 2026-12-27 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5a9c3b7d1f4"
down_revision: str | None = "e8b2d4f6a1c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("git_link") as batch:
        batch.add_column(sa.Column("provider", sa.Text(), server_default=sa.text("'github'"), nullable=False))
        batch.add_column(sa.Column("host", sa.Text(), server_default=sa.text("''"), nullable=False))
        batch.add_column(sa.Column("auth", sa.Text(), server_default=sa.text("'pat'"), nullable=False))
        batch.add_column(sa.Column("installation_id", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("git_link") as batch:
        batch.drop_column("installation_id")
        batch.drop_column("auth")
        batch.drop_column("host")
        batch.drop_column("provider")
