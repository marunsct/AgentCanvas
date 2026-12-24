"""custom roles and the run-only `user` role (SEC-4, 2026-12-24)

`org_role` holds an organisation's own roles: a built-in base role, the permissions it grants and those it denies
(`agentcanvas/security/permissions.py`). It gets the tenant policy on Postgres (the condition is copied here, as in
a3c7e9b1d5f2, so later changes to `db/rls.py` do not rewrite this migration).

`membership.custom_role` and `project_member.custom_role` name a custom (or ready-made: auditor, publisher) role on
top of `role`, which keeps the base role. They are nullable without a default, so no row is rewritten and every
existing member keeps exactly what they had.

The role checks of `membership`, `project_member` and `personal_token` also allow `user`, the built-in role that
only runs the apps shared with it. On Postgres each constraint is replaced NOT VALID and validated afterwards (a
validation does not block writes); SQLite rebuilds the tables.

Revision ID: 6bbe3f2dcc45
Revises: 8c4e2f7a1b3d
Create Date: 2026-12-24 18:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "6bbe3f2dcc45"
down_revision: str | None = "8c4e2f7a1b3d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "org_role"
TABLES: dict[str, tuple[str, str | None]] = {TABLE: ("org_id", None)}  # copied, as in a3c7e9b1d5f2
ROLES = "role IN ('admin','builder','reviewer','viewer','user')"
OLD_ROLES = "role IN ('admin','builder','reviewer','viewer')"
CHECKS = {
    "membership": "membership_role",
    "project_member": "project_member_role",
    "personal_token": "personal_token_role",
}
WITH_CUSTOM = ("membership", "project_member")


def _condition(table: str) -> str:
    column, _ = TABLES[table]
    own = f"{column} = current_setting('matura.tenant_id', true)"
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _replace_check(table: str, name: str, rule: str) -> None:
    op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}, ADD CONSTRAINT {name} CHECK ({rule}) NOT VALID")


def _validate() -> None:
    with op.get_context().autocommit_block():  # VALIDATE: after the new constraints committed
        for table, name in CHECKS.items():
            op.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {name}")


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("org_id", sa.String(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("base", sa.Text(), nullable=False),
        sa.Column("grants", _json(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("denies", _json(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.CheckConstraint("base IN ('admin','builder','reviewer','viewer','user')", name="org_role_base"),
        sa.UniqueConstraint("org_id", "key", name="org_role_key"),
    )
    if op.get_bind().dialect.name != "postgresql":
        for table, name in CHECKS.items():
            with op.batch_alter_table(table, recreate="always") as batch:
                if table in WITH_CUSTOM:
                    batch.add_column(sa.Column("custom_role", sa.Text(), nullable=True))
                batch.drop_constraint(name, type_="check")
                batch.create_check_constraint(name, ROLES)
        return
    for table in WITH_CUSTOM:
        op.add_column(table, sa.Column("custom_role", sa.Text(), nullable=True))
    for table, name in CHECKS.items():
        _replace_check(table, name, ROLES)
    op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
    op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
    op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
    op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')
    _validate()


def downgrade() -> None:
    # the older code knows four roles and no custom ones. A run-only `user` is removed rather than given more (the
    # least the older code knows, viewer, reads everything), with their project bindings and API tokens of that role.
    # A custom role's members keep its base role: what it granted is lost, and what it denied comes back
    op.execute("DELETE FROM membership WHERE role = 'user'")
    op.execute("DELETE FROM project_member WHERE role = 'user'")
    op.execute("DELETE FROM personal_token WHERE role = 'user'")
    if op.get_bind().dialect.name != "postgresql":
        for table, name in CHECKS.items():
            with op.batch_alter_table(table, recreate="always") as batch:
                batch.drop_constraint(name, type_="check")
                batch.create_check_constraint(name, OLD_ROLES)
                if table in WITH_CUSTOM:
                    batch.drop_column("custom_role")
        op.drop_table(TABLE)
        return
    for table, name in CHECKS.items():
        _replace_check(table, name, OLD_ROLES)
    _validate()
    for table in WITH_CUSTOM:
        op.drop_column(table, "custom_role")
    op.drop_table(TABLE)
