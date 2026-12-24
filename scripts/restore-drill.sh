#!/usr/bin/env bash
# A restore drill on a real cluster (ci.yml `restore-drill`): install the Helm chart, take a backup, damage the data,
# put the backup back with restore.enabled, start the API again, and check that the data is back.
#
#   API_IMAGE=agentcanvas-api:ci scripts/restore-drill.sh [kind cluster]      default cluster: chart-testing
#
# The database is as a managed Postgres has it: its owner is no superuser, and the API connects as a role of its own.
# The damage is what a bad upgrade leaves: changed rows, a new table that refers to an old one, and a migration that
# now fails, so an ordinary `helm upgrade` stops at the migrate Job. migrations.preDump is on, so that upgrade also
# leaves a newer backup, of the damaged data.
# Needs kind, kubectl and helm (3.14 or later), and the API image in Docker. Makes the namespace agentcanvas-drill in
# that cluster and nothing else; KEEP=1 leaves it there.
set -euo pipefail
cd "$(dirname "$0")/.."
API_IMAGE=${API_IMAGE:-agentcanvas-api:ci}
POSTGRES_IMAGE=${POSTGRES_IMAGE:-pgvector/pgvector:pg16}
CLUSTER=${1:-chart-testing}
NS=agentcanvas-drill
RELEASE=drill
NAME=$RELEASE-agentcanvas
CHART=infra/helm/agentcanvas
export HELM_NAMESPACE=$NS
k() { kubectl --context "kind-$CLUSTER" -n "$NS" "$@"; }
helm_() { helm --kube-context "kind-$CLUSTER" "$@"; }
step() { printf '\n== %s\n' "$*"; }
fail() { echo "restore drill failed: $*" >&2; exit 1; }
sql() { k exec -i deploy/postgres -- psql -X -qtA -v ON_ERROR_STOP=1 -U postgres -d agentcanvas -c "$1"; }
expect() {   # expect <what> <wanted> <got>
  [ "$2" = "$3" ] || fail "$1: wanted '$2', got '$3'"
  echo "ok: $1"
}

finished() {
  local rc=$?
  if [ $rc -ne 0 ]; then
    step "What the cluster shows"
    k get pods,jobs,pvc -o wide || true
    k get events --sort-by=.lastTimestamp | tail -n 30 || true
    for job in $(k get jobs -o name 2>/dev/null); do echo "-- $job"; k logs "$job" --all-containers --tail=60 || true; done
    echo "-- the API"; k logs "deploy/$NAME-api" --tail=60 || true
  fi
  [ -n "${KEEP:-}" ] || kubectl --context "kind-$CLUSTER" delete namespace "$NS" --wait=false >/dev/null 2>&1 || true
  exit $rc
}
trap finished EXIT

step "A database whose owner is no superuser"
kind load docker-image "$API_IMAGE" --name "$CLUSTER"
kubectl --context "kind-$CLUSTER" create namespace "$NS"
k apply -f - <<YAML
apiVersion: apps/v1
kind: Deployment
metadata: { name: postgres }
spec:
  selector: { matchLabels: { app: postgres } }
  template:
    metadata: { labels: { app: postgres } }
    spec:
      containers:
        - name: postgres
          image: $POSTGRES_IMAGE
          env: [{ name: POSTGRES_PASSWORD, value: drill-only }]
          readinessProbe: { exec: { command: [pg_isready, -h, 127.0.0.1, -U, postgres] }, periodSeconds: 2 }
---
apiVersion: v1
kind: Service
metadata: { name: postgres }
spec: { selector: { app: postgres }, ports: [{ port: 5432 }] }
YAML
k rollout status deploy/postgres --timeout=300s
k exec deploy/postgres -- psql -X -q -v ON_ERROR_STOP=1 -U postgres \
  -c "CREATE ROLE owner LOGIN CREATEROLE PASSWORD 'drill-only'" -c "CREATE DATABASE agentcanvas OWNER owner"
sql "CREATE EXTENSION vector"
k create secret generic agentcanvas-secrets \
  --from-literal=DATABASE_URL=postgresql://agentcanvas_app:drill-only@postgres:5432/agentcanvas \
  --from-literal=AGENTCANVAS_SECRET_KEY=drill-only-secret-key-0123456789abcdef0123456789abcdef0123456789 \
  --from-literal=LANGGRAPH_AES_KEY=drill-only-aes-key-0123456789abc
k create secret generic agentcanvas-owner \
  --from-literal=MIGRATE_DATABASE_URL=postgresql://owner:drill-only@postgres:5432/agentcanvas \
  --from-literal=APP_DB_USER=agentcanvas_app --from-literal=APP_DB_PASSWORD=drill-only

step "Install"
values=$(mktemp)
cat > "$values" <<YAML
image: { api: { repository: ${API_IMAGE%:*}, tag: ${API_IMAGE##*:}, pullPolicy: Never } }
secrets: { existingSecret: agentcanvas-secrets, migrateExistingSecret: agentcanvas-owner }
config:
  oidc: { issuer: "https://login.example.com/realms/ci", audience: agentcanvas-api, clientId: agentcanvas-web }
  scriptExecution: subprocess   # no sandbox pods: nothing runs workspace code here
  extraEnv: { AGENTCANVAS_ALLOW_UNISOLATED_SCRIPTS: "true" }
sandbox: { enabled: false }
api: { replicas: 1, resources: { requests: { cpu: 100m, memory: 512Mi } } }
web: { replicas: 0 }
workspaces: { persistence: { accessModes: [ReadWriteOnce], size: 1Gi } }   # one node
migrations: { preDump: true, backoffLimit: 0 }
backup: { enabled: true, image: "$POSTGRES_IMAGE", workSizeLimit: 1Gi, persistence: { size: 1Gi } }
restore: { waitIdleSeconds: 120 }
YAML
# without --wait: it would wait for the backup volume too, which kind binds when the first backup mounts it
helm_ install "$RELEASE" "$CHART" -f "$values" --timeout 10m
k rollout status "deploy/$NAME-api" --timeout=300s
revision=$(sql "SELECT version_num FROM alembic_version")
sql "CREATE TABLE drill_note (note text PRIMARY KEY); ALTER TABLE drill_note OWNER TO owner; INSERT INTO drill_note VALUES ('before the backup')"
k exec "deploy/$NAME-api" -- sh -c 'mkdir -p /data/workspaces/prj_drill && echo "before the backup" > /data/workspaces/prj_drill/note.txt'

step "Back up"
k create job "$NAME-backup-drill" --from="cronjob/$NAME-backup"
k wait --for=condition=complete "job/$NAME-backup-drill" --timeout=300s
good=$(k logs "job/$NAME-backup-drill" -c backup | sed -n 's/.*"backup": "\(agentcanvas-[^"]*\)".*/\1/p')
[ -n "$good" ] || fail "the backup did not say its name"
echo "the good backup: $good"

step "Damage the data, as a bad upgrade does"
oldest=$(k exec "deploy/$NAME-api" -- python -c "
from alembic.config import Config; from alembic.script import ScriptDirectory
from agentcanvas.db.session import MIGRATIONS
c = Config(); c.set_main_option('script_location', str(MIGRATIONS)); print(ScriptDirectory.from_config(c).get_base())")
sql "UPDATE drill_note SET note = 'damaged'; UPDATE alembic_version SET version_num = '$oldest';
     CREATE TABLE later (id text, note text REFERENCES drill_note (note)); ALTER TABLE later OWNER TO owner"
k exec "deploy/$NAME-api" -- sh -c 'echo damaged > /data/workspaces/prj_drill/note.txt'
if helm_ upgrade "$RELEASE" "$CHART" --reset-then-reuse-values --timeout 5m; then
  fail "the upgrade went through: the damage does not stop its migration, so this drill proves too little"
fi

step "Restore $good"
helm_ upgrade "$RELEASE" "$CHART" --reset-then-reuse-values --timeout 10m \
  --set restore.enabled=true --set "restore.from=$good"
job=$(k get jobs -l app.kubernetes.io/component=restore -o name)
k logs "$job" --all-containers
expect "the row is as the backup had it" "before the backup" "$(sql "SELECT note FROM drill_note")"
expect "the later table is gone" "t" "$(sql "SELECT to_regclass('public.later') IS NULL")"
expect "the database is at this release's revision" "$revision" "$(sql "SELECT version_num FROM alembic_version")"
expect "the API is stopped until the next upgrade" 0 "$(k get deploy "$NAME-api" -o jsonpath='{.spec.replicas}')"

step "Start the API again"
helm_ upgrade "$RELEASE" "$CHART" --reset-then-reuse-values --timeout 10m --set restore.enabled=false
k rollout status "deploy/$NAME-api" --timeout=300s
expect "the API is ready" 200 "$(k exec "deploy/$NAME-api" -- python -c \
  "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/readyz').status)")"
expect "the workspace file is as the backup had it" "before the backup" \
  "$(k exec "deploy/$NAME-api" -- cat /data/workspaces/prj_drill/note.txt)"
expect "the API's role owns the run store's tables" agentcanvas_app \
  "$(sql "SELECT pg_get_userbyid(relowner) FROM pg_class WHERE relname = 'checkpoints'")"
step "The backup came back whole"
