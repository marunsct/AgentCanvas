"""permission mirroring for knowledge sources (COMP-8): `knowledge_source.service_access`

A source that mirrors permissions keeps, on each of its documents, who may read the file in the app
(`knowledge_document.acl`, added with the sources). `service_access` says what runs no person started (a schedule, a
webhook, a deployment) find among its documents: `everyone` (files everyone may read, the default) or `all`.

Expand-only: a column with a default, so existing sources read as `everyone`; they mirror nothing until an admin
switches `mirror_permissions` on. Downgrade drops the column.

Revision ID: c3e7a9d1f5b8
Revises: c3e7a9f1d5b2
Create Date: 2027-01-05 09:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3e7a9d1f5b8"
down_revision: str | None = "c3e7a9f1d5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RULE = "service_access IN ('everyone','all')"


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.add_column(
            "knowledge_source",
            sa.Column("service_access", sa.Text(), server_default=sa.text("'everyone'"), nullable=False),
        )
        op.create_check_constraint("knowledge_source_service_access", "knowledge_source", RULE)
        return
    with op.batch_alter_table("knowledge_source", recreate="always") as batch:
        batch.add_column(sa.Column("service_access", sa.Text(), server_default=sa.text("'everyone'"), nullable=False))
        batch.create_check_constraint("knowledge_source_service_access", RULE)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("knowledge_source_service_access", "knowledge_source", type_="check")
        op.drop_column("knowledge_source", "service_access")
        return
    with op.batch_alter_table("knowledge_source", recreate="always") as batch:
        batch.drop_constraint("knowledge_source_service_access", type_="check")
        batch.drop_column("service_access")
