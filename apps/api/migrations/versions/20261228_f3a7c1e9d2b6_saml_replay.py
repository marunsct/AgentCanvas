"""SAML assertions already used to sign in (SEC-3, 2026-12-28)

`saml_replay` keeps a hash of the identity provider and the ID of each SAML assertion that signed someone in, until
the assertion's own time limits have passed: the same assertion cannot sign in twice. It holds no organisation data
and is read before anyone's organisation is known, so it has no tenant policy (like `rate_window`). A new table:
nothing existing changes.

Revision ID: f3a7c1e9d2b6
Revises: e2f6a9c4b8d1
Create Date: 2026-12-28 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3a7c1e9d2b6"
down_revision: str | None = "e2f6a9c4b8d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "saml_replay"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("saml_replay_expires_idx", TABLE, ["expires_at"])


def downgrade() -> None:
    op.drop_index("saml_replay_expires_idx", table_name=TABLE)
    op.drop_table(TABLE)
