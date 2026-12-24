"""share links kept hashed (SEC-10): `deployment_share.token_hash` and `token_enc`

A share link's token is its credential. Until now it was kept in clear (`token`). From here a link is found by the
SHA-256 of its token (`token_hash`, unique) and the token itself is kept encrypted with the organisation's data key
(`token_enc`) so builders can copy it again, as `agentcanvas/security/token_hash.py` describes for every token.

Expand only: this migration fills `token_hash` for every existing link (so every link keeps working at once) and makes
`token` nullable. Moving each clear token into `token_enc` needs the organisation's data key, which only the API has:
it happens when a builder next opens the link's settings, or for all at once with
`python -m agentcanvas.security.kms rewrap`. A later release drops `token`.

Downgrading puts a token back in `token` for links made after the upgrade (they have none in clear): a fresh one, so
those links change and must be copied again; links from before keep theirs.

Revision ID: c3e8f1a6d2b5
Revises: a1d4e7c2b9f6
Create Date: 2026-12-24 18:30:00
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3e8f1a6d2b5"
down_revision: str | None = "a1d4e7c2b9f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UNIQUE = "deployment_share_token_hash_key"


def upgrade() -> None:
    with op.batch_alter_table("deployment_share") as batch:
        batch.add_column(sa.Column("token_hash", sa.Text(), nullable=True))
        batch.add_column(sa.Column("token_enc", sa.LargeBinary(), nullable=True))
        batch.alter_column("token", existing_type=sa.Text(), nullable=True)
        batch.create_unique_constraint(UNIQUE, ["token_hash"])
    bind = op.get_bind()  # migrations see every organisation's rows (migrations/env.py)
    rows = bind.execute(sa.text("SELECT deployment_id, token FROM deployment_share WHERE token IS NOT NULL")).all()
    for dep_id, token in rows:
        bind.execute(
            sa.text("UPDATE deployment_share SET token_hash = :h WHERE deployment_id = :d"),
            {"h": hashlib.sha256(token.encode()).hexdigest(), "d": dep_id},
        )


def downgrade() -> None:
    bind = op.get_bind()  # migrations see every organisation's rows (migrations/env.py)
    rows = bind.execute(sa.text("SELECT deployment_id FROM deployment_share WHERE token IS NULL")).all()
    for (dep_id,) in rows:  # made after the upgrade: the earlier version needs a token in clear
        bind.execute(
            sa.text("UPDATE deployment_share SET token = :t WHERE deployment_id = :d"),
            {"t": "sh_" + secrets.token_urlsafe(24), "d": dep_id},
        )
    with op.batch_alter_table("deployment_share") as batch:
        batch.drop_constraint(UNIQUE, type_="unique")
        batch.alter_column("token", existing_type=sa.Text(), nullable=False)
        batch.drop_column("token_enc")
        batch.drop_column("token_hash")
