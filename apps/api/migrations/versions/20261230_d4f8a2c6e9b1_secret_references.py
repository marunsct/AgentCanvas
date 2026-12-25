"""secret references and rotation reminders (SEC-7b, 2026-12-30)

A project secret may name where its value lives in a secret manager (`secret.reference`: vault://, azurekv://,
awssm:// or gcpsm://) instead of holding it: such a row has no ciphertext, so `secret.ciphertext` becomes nullable.
`secret.rotate_after_days` is the secret's own rotation reminder (NULL: the organisation's), counted from
`secret.last_rotated_at` (NULL: from `created_at`, as for every row written before this).

Expand-only: three nullable columns, empty on existing rows (no references, the organisation's reminder, which is off
unless chosen). Downgrade deletes the reference rows (they hold no value to keep) and drops the columns.

Revision ID: d4f8a2c6e9b1
Revises: c5e1b7d3f9a2
Create Date: 2026-12-30 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4f8a2c6e9b1"
down_revision: str | None = "d6b1f3a9e2c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("secret") as batch:
        batch.add_column(sa.Column("reference", sa.Text(), nullable=True))
        batch.add_column(sa.Column("rotate_after_days", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("last_rotated_at", sa.DateTime(timezone=True), nullable=True))
        batch.alter_column("ciphertext", existing_type=sa.LargeBinary(), nullable=True)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":  # every organisation's rows, whatever the connection's options
        op.execute("SELECT set_config('agentcanvas.all_tenants', 'on', true)")
    op.execute("DELETE FROM secret WHERE ciphertext IS NULL")
    with op.batch_alter_table("secret") as batch:
        batch.alter_column("ciphertext", existing_type=sa.LargeBinary(), nullable=False)
        batch.drop_column("last_rotated_at")
        batch.drop_column("rotate_after_days")
        batch.drop_column("reference")
