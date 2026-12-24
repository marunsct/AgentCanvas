"""environment values (DEV-2): secrets and connections per environment, and project variables

A project's secret or action connection had one value for every environment, so a prod deployment and a dev one
called the same CRM with the same key. Each now has a nullable `environment`: NULL is every environment's value (all
existing rows), a name is that environment's own value, which deployment and trigger runs there use instead. The
unique constraint (project_id, name) becomes two partial unique indexes: one name per project for every environment,
and one per environment; and an index on project_id for a deleted project's cascade.

`project_variable` is new: plain settings that differ between environments (an address, an account id), referred to
as {"$var": "NAME"}. On Postgres it gets the tenant policy like every organisation-owned table (see
`agentcanvas/db/rls.py`; the condition is copied here so later changes to that module do not rewrite this migration).

Expand-only: a nullable column, an index swap and a new empty table. Downgrade first deletes the environments' own
rows (they would break the restored unique constraint) and drops the table.

Revision ID: e8b2d4f6a1c3
Revises: c3e8f1a6d2b5
Create Date: 2026-12-25 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e8b2d4f6a1c3"
down_revision: str | None = "c3d8f0a4e6b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPED = ("secret", "connection")
POLICY = "agentcanvas_tenant"
TABLES: dict[str, tuple[str, str]] = {"project_variable": ("project_id", "project")}  # copied, as in a3c7e9b1d5f2
EVERY = sa.text("environment IS NULL")
ONE = sa.text("environment IS NOT NULL")
# SQLite's unique constraints have no name: batch mode names them by this convention to drop them
NAMES = {"uq": "uq_%(table_name)s_%(column_0_N_name)s"}


def _unique_name(table: str) -> str:
    postgres = op.get_bind().dialect.name == "postgresql"
    return f"{table}_project_id_name_key" if postgres else f"uq_{table}_project_id_name"


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _indexes(table: str) -> None:
    op.create_index(
        f"{table}_name_default", table, ["project_id", "name"], unique=True, postgresql_where=EVERY, sqlite_where=EVERY
    )
    op.create_index(
        f"{table}_name_env", table, ["project_id", "environment", "name"], unique=True, postgresql_where=ONE,
        sqlite_where=ONE,
    )  # fmt: skip
    op.create_index(f"{table}_project_idx", table, ["project_id"])


def upgrade() -> None:
    for table in SCOPED:
        with op.batch_alter_table(table, naming_convention=NAMES) as batch:
            batch.add_column(sa.Column("environment", sa.Text(), nullable=True))
            batch.drop_constraint(_unique_name(table), type_="unique")
        _indexes(table)
    now = sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        "project_variable",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
        sa.Column("environment", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    )
    _indexes("project_variable")
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
            op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
            op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
            op.execute(f'CREATE POLICY {POLICY} ON "{table}" USING ({_condition(table)})')


def downgrade() -> None:
    op.drop_table("project_variable")
    for table in SCOPED:
        op.execute(sa.text(f"DELETE FROM {table} WHERE environment IS NOT NULL"))
        for index in (f"{table}_project_idx", f"{table}_name_env", f"{table}_name_default"):
            op.drop_index(index, table)
        with op.batch_alter_table(table, naming_convention=NAMES) as batch:
            batch.create_unique_constraint(_unique_name(table), ["project_id", "name"])
            batch.drop_column("environment")
