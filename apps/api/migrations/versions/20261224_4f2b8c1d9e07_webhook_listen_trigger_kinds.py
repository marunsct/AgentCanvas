"""inbound webhooks anyone can call: a listened-for sample, and room for more trigger kinds (2026-12-24)

"Listen for a test delivery" keeps the next delivery of a webhook (encrypted with the organisation's data key, for a
day) so its fields can be mapped to the workflow's input: `listen_until` is how long the trigger listens,
`sample_enc` and `sample_at` the delivery it kept. The columns are nullable without a default, so no row is
rewritten. How a webhook checks its sender (a secret address, an app's own signature) lives in its `config`.

The kind check also allows `email`, `form`, `channel` and `app` triggers, so the triggers that follow need no
further change to it; the API still makes only `webhook` and `cron` ones. On Postgres the constraint is replaced NOT
VALID and validated afterwards (a validation does not block writes); SQLite rebuilds the table.

Revision ID: 4f2b8c1d9e07
Revises: 95517734b484
Create Date: 2026-12-24 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4f2b8c1d9e07"
down_revision: str | None = "d7e3a1c9b5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "kind IN ('webhook','cron','email','form','channel','app')"
OLD_KINDS = "kind IN ('webhook','cron')"
COLUMNS = ("listen_until", "sample_enc", "sample_at")


def _columns() -> list[sa.Column]:
    return [
        sa.Column("listen_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sample_enc", sa.Text(), nullable=True),
        sa.Column("sample_at", sa.DateTime(timezone=True), nullable=True),
    ]


def _replace_kinds(rule: str) -> None:
    replace = f"DROP CONSTRAINT IF EXISTS trigger_kind, ADD CONSTRAINT trigger_kind CHECK ({rule}) NOT VALID"
    op.execute(f"ALTER TABLE trigger {replace}")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        with op.batch_alter_table("trigger", recreate="always") as batch:
            for column in _columns():
                batch.add_column(column)
            batch.drop_constraint("trigger_kind", type_="check")
            batch.create_check_constraint("trigger_kind", KINDS)
        return
    for column in _columns():
        op.add_column("trigger", column)
    _replace_kinds(KINDS)
    with op.get_context().autocommit_block():  # VALIDATE: after the new constraint committed
        op.execute("ALTER TABLE trigger VALIDATE CONSTRAINT trigger_kind")


def downgrade() -> None:
    # the older code knows only webhooks and schedules, and none of the new ways a webhook checks its sender: those
    # webhooks are switched off (their config stays), rather than accepting every delivery as AgentCanvas-signed
    op.execute("DELETE FROM trigger WHERE kind NOT IN ('webhook','cron')")
    auth = "config->>'auth'" if op.get_bind().dialect.name == "postgresql" else "json_extract(config, '$.auth')"
    op.execute(f"UPDATE trigger SET enabled = false WHERE kind = 'webhook' AND {auth} IN ('token','preset')")
    if op.get_bind().dialect.name != "postgresql":
        with op.batch_alter_table("trigger", recreate="always") as batch:
            batch.drop_constraint("trigger_kind", type_="check")
            batch.create_check_constraint("trigger_kind", OLD_KINDS)
            for name in COLUMNS:
                batch.drop_column(name)
        return
    _replace_kinds(OLD_KINDS)
    with op.get_context().autocommit_block():
        op.execute("ALTER TABLE trigger VALIDATE CONSTRAINT trigger_kind")
    for name in COLUMNS:
        op.drop_column("trigger", name)
