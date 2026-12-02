"""deleting an organisation removes its audit log through a function, so the API's role still may not (2026-12-02)

The API's database role may not delete audit entries (`agentcanvas.db.app_role`), so the job that deletes an
organisation (`services/offboarding.py`) could not remove the log it must remove. `audit_purge_org(org)` runs as its
owner (SECURITY DEFINER) and can do only that: for an organisation that is already marked deleted, delete its audit
entries but the two that prove the deletion (`delete_organization`, `purge_organization`) and the rows that say where
retention left its chain. Rows queued for a destination go with their entries (their foreign key cascades). A
cutoff-style guard as in `audit_expire` does not fit here, so the function refuses an organisation that is not
deleted. It mirrors the job's own statements, which SQLite (no roles) keeps using. Postgres only.

Revision ID: c5e1a9b3d7f4
Revises: 89af7965f705
Create Date: 2026-12-02 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "c5e1a9b3d7f4"
down_revision: str | None = "89af7965f705"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE OR REPLACE FUNCTION audit_purge_org(p_org text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_rows integer;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.organization WHERE id = p_org AND deleted_at IS NOT NULL) THEN
        RAISE EXCEPTION 'audit_purge_org: organisation % is not deleted', p_org;
    END IF;
    DELETE FROM public.audit_log
        WHERE org_id = p_org AND action NOT IN ('delete_organization', 'purge_organization');
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    DELETE FROM public.audit_anchor WHERE org_id = p_org;
    RETURN v_rows;
END
$$
"""


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(FUNCTION)
    op.execute("REVOKE ALL ON FUNCTION audit_purge_org(text) FROM PUBLIC")  # granted to the API's role only


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS audit_purge_org(text)")
