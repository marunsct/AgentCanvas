#!/usr/bin/env bash
# The API's database tests as the role a deployment gives it (db/app_role.py: no superuser, no BYPASSRLS, owns no
# table), so that row-level security and the audit log's privileges hold in them as in production. The other runs
# connect as the owner, whom no policy stops. TEST_DATABASE_URL names the owner of a throwaway Postgres.
# Run by .github/workflows/ci.yml (api-app-role) and scripts/ci-local.sh (api); further arguments go to pytest.
# A file named here that no longer exists fails the run.
set -euo pipefail
cd "$(dirname "$0")/../apps/api"
: "${TEST_DATABASE_URL:?the owner of a throwaway Postgres database}"
export AGENTCANVAS_ENV=test TEST_DATABASE_ROLE=${TEST_DATABASE_ROLE:-agentcanvas_test_app}

FILES=(
  # policies: who sees which organisation's rows
  rls_modes matura_rls org_scope org_models org_guards cross_org_every_route isolation_fixes isolation_fixes_matura custom_roles operator_api
  # migrations and the schema
  migration_ids migration_locks migrations_concurrent startup_migrations schema_sql indexes tables enterprise_profile
  # runs and their store
  runs_v1 run_queue run_event_stream run_encryption run_archive run_search durable_state checkpoint_encryption redeploy
  replicas worker_tier concurrency idle_locks memory memory_index knowledge_postgres approval_links policies policy_gate
  # what is deleted, kept and written down
  retention legal_hold deleted_conversations delete_retry data_subjects offboarding matura matura_adoption matura_deletion
  audit audit_chain audit_checkpoint audit_export audit_forwarding
  # projects, and who signs in
  projects_manage project_access files versions deployment_keys org_export service_accounts sessions scim saml
  share_tokens ratelimit confined_tokens manifest manifest_project
  # what people without an account, or with an app only, reach
  form_status waiting public_routes
)
PATHS=("${FILES[@]/#/tests/test_}")
uv run pytest -q "${PATHS[@]/%/.py}" "$@"
