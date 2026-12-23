#!/usr/bin/env sh
# Backup of AgentCanvas in Docker Compose (M8-T4): the database (control tables, checkpoints, memory; pg_dump, custom
# format, owners and grants included) and the project workspaces (git repositories, a tar.gz of the volume).
#   infra/scripts/backup.sh [out-file]          default: agentcanvas-<UTC timestamp>.dump
# writes <out-file> and, beside it, <out-file without .dump>.workspaces.tar.gz and .manifest.json (the release and
# database revision it was taken at, and each file's size and sha256, which restore.sh checks).
# Which stack: compose prod by default, with ENV_FILE the settings it was started with (default infra/.env.prod).
# COMPOSE names another one, as the whole command: the Docker app is `make backup` (and `make docker-matura-backup`),
#   COMPOSE="docker compose -f infra/compose.local.yml" infra/scripts/backup.sh
# The two are taken one after the other, not at one instant: a workspace saved in between may be newer than the dump.
# Keep with them, elsewhere: AGENTCANVAS_SECRET_KEY (or the AGENTCANVAS_KMS_KEY master key) and LANGGRAPH_AES_KEY;
# without them the project secrets and the conversations in the dump cannot be read (docs/user-guide/deploy.md).
# Managed Postgres: rely on its point-in-time recovery and run this nightly as a second, portable copy.
set -eu
out="${1:-agentcanvas-$(date -u +%Y%m%dT%H%M%SZ).dump}"
base="${out%.dump}"
workspaces="$base.workspaces.tar.gz"
manifest="$base.manifest.json"
here=$(dirname "$0")
compose="${COMPOSE:-docker compose -f $here/../compose.prod.yml --env-file ${ENV_FILE:-$here/../.env.prod}}"
# the service that mounts the workspaces volume, started as a one-off container (the API need not be running):
# compose prod's `migrate`; the Docker app has none, so its `api`
tools=$($compose config --services | grep -qx migrate && echo migrate || echo api)
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }
size() { wc -c < "$1" | tr -d ' '; }

$compose exec -T postgres pg_dump -U agentcanvas -d agentcanvas --format=custom > "$out"
revision=$($compose exec -T postgres psql -U agentcanvas -d agentcanvas -tAc "SELECT version_num FROM alembic_version" \
  | tr -d '\r' | head -n1)
$compose run --rm --no-deps -T "$tools" tar -C /data/workspaces -czf - . > "$workspaces"
version=$($compose run --rm --no-deps -T "$tools" python -c \
  "import importlib.metadata as m; print(m.version('agentcanvas'))" | tr -d '\r')
cat > "$manifest" <<EOF
{
  "created": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "version": "$version",
  "alembic_revision": "$revision",
  "files": {
    "$(basename "$out")": {"bytes": $(size "$out"), "sha256": "$(sha256 "$out")"},
    "$(basename "$workspaces")": {"bytes": $(size "$workspaces"), "sha256": "$(sha256 "$workspaces")"}
  }
}
EOF
echo "wrote $out ($(size "$out") bytes), $workspaces ($(size "$workspaces") bytes) and $manifest" \
  "(release $version, database revision $revision)"
