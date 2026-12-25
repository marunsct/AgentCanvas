"""indexes behind deleting a workflow version or a deployment that releases name (2026-12-25)

Postgres does not index foreign keys: deleting a version scanned `release_request` and `deployment_release` once
per version, and deleting a deployment scanned `release_request`. Both tables grow with every publish.

Revision ID: 9a4c7e1b2d60
Revises: 6bbe3f2dcc45
Create Date: 2026-12-25 01:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "9a4c7e1b2d60"
down_revision: str | None = "6bbe3f2dcc45"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES = (
    ("ix_deployment_release_version_id", "deployment_release", "version_id"),
    ("ix_release_request_version_id", "release_request", "version_id"),
    ("ix_release_request_deployment_id", "release_request", "deployment_id"),
)


def upgrade() -> None:
    for name, table, column in INDEXES:
        op.create_index(name, table, [column])


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
