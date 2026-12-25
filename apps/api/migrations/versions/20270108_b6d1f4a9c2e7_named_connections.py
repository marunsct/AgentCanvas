"""Several service connections to one business app, each for the whole organisation or for named projects

An organisation had one service connection per app, shared by every project. `oauth_connection` now has a `name`, an
`environment` (NULL: every environment's), `all_projects` and `is_default`; `oauth_connection_project` lists the
projects of one that is not every project's. Rows there already become "Default", for every project and environment,
and the default, so what used them goes on as before. The unique constraint (org_id, owner, resource) becomes two
partial unique indexes that take the name and environment in.

On Postgres the new table gets the tenant policy like every organisation-owned table (the condition is copied from
`agentcanvas/db/rls.py`).

Downgrade deletes the connections that could not be there before: every one but the default of its app.

Revision ID: b6d1f4a9c2e7
Revises: c9e5b1d7f3a2
Create Date: 2027-01-08 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b6d1f4a9c2e7"
down_revision: str | None = "c9e5b1d7f3a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "agentcanvas_tenant"
TABLE = "oauth_connection_project"
TABLES: dict[str, tuple[str, str]] = {TABLE: ("connection_id", "oauth_connection")}  # copied, as in a3c7e9b1d5f2
EVERY = sa.text("environment IS NULL")
ONE = sa.text("environment IS NOT NULL")
KEY = ["org_id", "owner", "resource"]
# SQLite's unique constraints have no name: batch mode names them by this convention to drop them
NAMES = {"uq": "uq_%(table_name)s_%(column_0_N_name)s"}


def _condition(table: str) -> str:
    column, parent = TABLES[table]
    own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('agentcanvas.all_tenants', true) = 'on' OR {own}"


def _unique_name() -> str:
    postgres = op.get_bind().dialect.name == "postgresql"
    return "oauth_connection_org_id_owner_resource_key" if postgres else "uq_oauth_connection_org_id_owner_resource"


def upgrade() -> None:
    with op.batch_alter_table("oauth_connection", naming_convention=NAMES) as batch:
        batch.add_column(sa.Column("name", sa.Text(), server_default=sa.text("'Default'"), nullable=False))
        batch.add_column(sa.Column("environment", sa.Text(), nullable=True))
        batch.add_column(sa.Column("all_projects", sa.Boolean(), server_default=sa.true(), nullable=False))
        batch.add_column(sa.Column("is_default", sa.Boolean(), server_default=sa.true(), nullable=False))
        batch.drop_constraint(_unique_name(), type_="unique")
    op.create_index("oauth_connection_name_default", "oauth_connection", [*KEY, "name"], unique=True,
                    postgresql_where=EVERY, sqlite_where=EVERY)  # fmt: skip
    op.create_index("oauth_connection_name_env", "oauth_connection", [*KEY, "environment", "name"], unique=True,
                    postgresql_where=ONE, sqlite_where=ONE)  # fmt: skip
    op.create_table(
        TABLE,
        sa.Column("connection_id", sa.String(), sa.ForeignKey("oauth_connection.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("project.id", ondelete="CASCADE"), primary_key=True),
    )  # fmt: skip
    op.create_index("ix_oauth_connection_project_project_id", TABLE, ["project_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{TABLE}"')
        op.execute(f'CREATE POLICY {POLICY} ON "{TABLE}" USING ({_condition(TABLE)})')


def downgrade() -> None:
    op.drop_table(TABLE)
    # a connection for some projects only must not become everyone's
    op.execute(sa.text("DELETE FROM oauth_connection WHERE NOT is_default OR environment IS NOT NULL "
                       "OR NOT all_projects"))  # fmt: skip
    for index in ("oauth_connection_name_env", "oauth_connection_name_default"):
        op.drop_index(index, "oauth_connection")
    with op.batch_alter_table("oauth_connection", naming_convention=NAMES) as batch:
        batch.create_unique_constraint(_unique_name(), KEY)
        for column in ("is_default", "all_projects", "environment", "name"):
            batch.drop_column(column)
