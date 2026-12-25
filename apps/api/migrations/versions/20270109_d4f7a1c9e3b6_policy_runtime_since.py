"""A policy keeps since when it does what it does at run start

`org_policy.runtime_since`: when `runtime` was last changed. The policies the run-start check found at the upgrade
warn (b5c9d2e8f1a4), and only an admin makes one block: the Policies page says since when it has only warned. For the
policies that warn now that is this upgrade, the rest get the day they were made.

Revision ID: d4f7a1c9e3b6
Revises: e7b2d9a4c1f8
Create Date: 2027-01-09 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4f7a1c9e3b6"
down_revision: str | None = "e7b2d9a4c1f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("org_policy") as batch:
        batch.add_column(sa.Column("runtime_since", sa.DateTime(timezone=True), nullable=False,
                                   server_default=sa.text("CURRENT_TIMESTAMP")))  # fmt: skip
    op.execute("UPDATE org_policy SET runtime_since = created_at WHERE runtime <> 'warn'")


def downgrade() -> None:
    with op.batch_alter_table("org_policy") as batch:
        batch.drop_column("runtime_since")
