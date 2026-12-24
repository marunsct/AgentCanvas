"""approval notifications in Microsoft Teams, and a bulk run's rows in the Inbox (FIX-11, 2027-01-07)

`org_notifier.teams_url` is the address of a Teams workflow webhook, encrypted with the organisation's data key like
its Slack address. Nullable without a default: no row is rewritten and no organisation's choice changes.
`batch_item_thread_idx` finds the bulk run a waiting item belongs to.

Revision ID: b6d1f8c3a9e4
Revises: e7d2b9f4a6c3
Create Date: 2027-01-07 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b6d1f8c3a9e4"
down_revision: str | None = "e7d2b9f4a6c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("org_notifier") as batch:
        batch.add_column(sa.Column("teams_url", sa.LargeBinary(), nullable=True))
    op.create_index("batch_item_thread_idx", "batch_item", ["thread_id"])


def downgrade() -> None:
    op.drop_index("batch_item_thread_idx", table_name="batch_item")
    with op.batch_alter_table("org_notifier") as batch:
        batch.drop_column("teams_url")
