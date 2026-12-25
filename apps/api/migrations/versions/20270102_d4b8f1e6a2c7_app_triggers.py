"""app-event triggers, and the trigger a run was started by (2027-01-02, COMP-5)

- `trigger.state`: what an app trigger keeps between polls (where its app's items were read up to, and whether its
  first poll was made); `trigger.polled_at`: when it was last polled, claimed in one conditional UPDATE so one replica
  polls it at a time (services/app_triggers.py). The table's `trigger_kind` check already allows `app`.
- `run.trigger_id`: the trigger that started the run (no foreign key: a trigger's deletion keeps its runs), so a run
  handed over to another server is still its trigger's (its result messages, its hold and policy checks).

Nullable columns only: nothing existing is rewritten, and NULL keeps today's behaviour.

Revision ID: d4b8f1e6a2c7
Revises: c9a2e6d4f8b1
Create Date: 2027-01-02 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d4b8f1e6a2c7"
down_revision: str | None = "e7c3a9f1b5d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("trigger") as batch:
        batch.add_column(sa.Column("state", JSON, nullable=True))
        batch.add_column(sa.Column("polled_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("run") as batch:
        batch.add_column(sa.Column("trigger_id", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("run") as batch:
        batch.drop_column("trigger_id")
    with op.batch_alter_table("trigger") as batch:
        batch.drop_column("polled_at")
        batch.drop_column("state")
