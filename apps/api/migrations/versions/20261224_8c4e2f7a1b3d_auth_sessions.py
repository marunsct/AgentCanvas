"""server-side web sessions, and "sign out everywhere" for bearer tokens (2026-12-24)

`auth_session` holds the web app's sign-ins when `AGENTCANVAS_SESSION_MODE=cookie`: the SHA-256 of an HttpOnly
cookie (no token of the identity provider is kept), whose they are, how and when they signed in, when it was last
used and when (and why) it ended. A session belongs to a person, not to an organisation (they act in every
organisation they belong to), so the table has no tenant policy, like `app_user`.

`app_user.sessions_valid_after` is when the person last signed out everywhere (or an admin signed them out): the
identity provider's bearer tokens issued before it are refused. Nullable without a default: no row is rewritten.

Revision ID: 8c4e2f7a1b3d
Revises: 4f2b8c1d9e07
Create Date: 2026-12-24 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8c4e2f7a1b3d"
down_revision: str | None = "b5c9d2e8f1a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "auth_session"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("idp_sid", sa.Text(), nullable=True),
        sa.Column("claims", _json(), nullable=True),
        sa.Column("ip", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.CheckConstraint("method IN ('oidc','saml')", name="auth_session_method"),
    )
    op.create_index("auth_session_user_idx", TABLE, ["user_id"])
    op.create_index("auth_session_idp_sid_idx", TABLE, ["idp_sid"])
    op.add_column("app_user", sa.Column("sessions_valid_after", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # SQLite drops the column in place (3.35+): a batch rebuild of `app_user` would drop the table every other one
    # references
    op.execute("ALTER TABLE app_user DROP COLUMN sessions_valid_after")
    op.drop_index("auth_session_idp_sid_idx", table_name=TABLE)
    op.drop_index("auth_session_user_idx", table_name=TABLE)
    op.drop_table(TABLE)
