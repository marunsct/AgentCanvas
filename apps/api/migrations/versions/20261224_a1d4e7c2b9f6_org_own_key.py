"""an organisation's own encryption key (BYOK): `org_data_key.master_spec`

When an admin names a key of their own (`PUT /v1/org/encryption-key`: an AWS, Google Cloud, Azure Key Vault or Vault
Transit key), the organisation's data key is wrapped by it and `master_spec` keeps the key's reference. None (every
existing row) means the server's master key wraps it, as before. Nullable without a default: no row is rewritten.

Downgrading refuses while an organisation uses its own key: the version before cannot unwrap it. Move those
organisations back to the server's key first (`DELETE /v1/org/encryption-key`).

Revision ID: a1d4e7c2b9f6
Revises: 6b2d9e4f1a83
Create Date: 2026-12-24 18:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1d4e7c2b9f6"
down_revision: str | None = "6b2d9e4f1a83"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("org_data_key") as batch:
        batch.add_column(sa.Column("master_spec", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":  # every organisation's rows, whatever the tenant policy
        bind.execute(sa.text("SET LOCAL agentcanvas.all_tenants = 'on'"))
    own = bind.execute(sa.text("SELECT count(*) FROM org_data_key WHERE master_spec IS NOT NULL")).scalar()
    if own:
        raise RuntimeError(
            f"{own} organisation(s) use their own encryption key, which the earlier version cannot unwrap: move them "
            "back to the server's key (DELETE /v1/org/encryption-key) before downgrading"
        )
    with op.batch_alter_table("org_data_key") as batch:
        batch.drop_column("master_spec")
