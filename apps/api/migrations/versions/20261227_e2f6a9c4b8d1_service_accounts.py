"""service accounts and scoped tokens (SEC-5, 2026-12-27)

`service_account` holds an organisation's identities that are not people (CI, workloads): a built-in role, and
optionally the permissions, projects and environments they are confined to, plus the outside identity tokens they
trust (workload identity federation). It gets the tenant policy on Postgres (the condition is copied here, as in
a3c7e9b1d5f2, so later changes to `db/rls.py` do not rewrite this migration).

`personal_token` gains the account a token belongs to, its scopes, projects and environments, and whether a token
exchange issued it. Every new column is nullable or has a default, so no existing token changes what it may do.

Revision ID: e2f6a9c4b8d1
Revises: d8b3e5f1a7c4
Create Date: 2026-12-27 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e2f6a9c4b8d1"
down_revision: str | None = "e5a9c3b7d1f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "service_account"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2
FK = "personal_token_service_account_id_fkey"
INDEX = "personal_token_service_account_idx"


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("scopes", _json(), nullable=True),
        sa.Column("project_ids", _json(), nullable=True),
        sa.Column("environments", _json(), nullable=True),
        sa.Column("federations", _json(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.CheckConstraint("role IN ('admin','builder','reviewer','viewer','user')", name="service_account_role"),
        sa.UniqueConstraint("org_id", "name", name="service_account_name"),
        sa.UniqueConstraint("user_id", name="service_account_user_id_key"),
    )
    with op.batch_alter_table("personal_token") as batch:
        batch.add_column(sa.Column("service_account_id", sa.String(), nullable=True))
        batch.add_column(sa.Column("scopes", _json(), nullable=True))
        batch.add_column(sa.Column("project_ids", _json(), nullable=True))
        batch.add_column(sa.Column("environments", _json(), nullable=True))
        batch.add_column(sa.Column("exchanged", sa.Boolean(), server_default=sa.text("false"), nullable=False))
        batch.create_foreign_key(FK, TABLE, ["service_account_id"], ["id"], ondelete="CASCADE")
        batch.create_index(INDEX, ["service_account_id"])
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
    op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
    op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
    op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    # the older code knows only people's tokens: a service account's would act as an identity it cannot check, and a
    # narrowed token would do everything its role may. Both are removed rather than widened
    op.execute(
        "DELETE FROM personal_token WHERE service_account_id IS NOT NULL OR scopes IS NOT NULL "
        "OR project_ids IS NOT NULL OR environments IS NOT NULL"
    )
    with op.batch_alter_table("personal_token") as batch:
        batch.drop_index(INDEX)
        batch.drop_constraint(FK, type_="foreignkey")
        batch.drop_column("exchanged")
        batch.drop_column("environments")
        batch.drop_column("project_ids")
        batch.drop_column("scopes")
        batch.drop_column("service_account_id")
    op.drop_table(TABLE)
    # the accounts' own identities stay behind as people with no membership (records they made still name them)
