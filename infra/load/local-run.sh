#!/usr/bin/env bash
# Bounded load measurements on this machine (OPS-10), with demo models only: a throwaway Postgres container and one
# API process (infra/load/demo_server.py) on free ports, the scenarios of infra/load/measure.py against it, and a
# report (infra/load/report.py) in $OUT/report.md. Everything it starts is stopped on exit, whatever happens.
#
#   infra/load/local-run.sh                         # about 9 minutes: mixed at 5, 20 and 50 users, queue, a soak
#   VUS_LIST="5 20" HOLD_S=30 SOAK_S=120 infra/load/local-run.sh
#
# Settings (environment): VUS_LIST, HOLD_S (each mixed step), SOAK_VUS, SOAK_S, QUEUE_RUNS, QUEUE_LIMIT,
# MODEL_MS (each demo model call's wait, default 300), OUT (default .ci-tmp/load/<date>). The full-size runs (hours,
# hundreds of users, several pods, chaos) are for real hardware: see docs/developer/scale-results/README.md.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT=$PWD
VUS_LIST=${VUS_LIST:-"5 20 50"}
HOLD_S=${HOLD_S:-60}
SOAK_VUS=${SOAK_VUS:-10}
SOAK_S=${SOAK_S:-300}
QUEUE_RUNS=${QUEUE_RUNS:-48}
QUEUE_LIMIT=${QUEUE_LIMIT:-8}
MODEL_MS=${MODEL_MS:-300}
OUT=${OUT:-$ROOT/.ci-tmp/load/$(date -u +%Y-%m-%d)}
PG_IMAGE=${PG_IMAGE:-pgvector/pgvector:pg16}
mkdir -p "$OUT"

free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
PG_PORT=$(free_port)
API_PORT=$(free_port)
PG=ac-load-$$
WORK=$(mktemp -d)
API_PID=

SERVER_PID=
cleanup() {   # the API gets 30 s to drain, then is killed: a stuck event loop never handles SIGTERM
  for pid in $SERVER_PID $API_PID; do kill "$pid" 2>/dev/null || true; done
  for _ in $(seq 30); do kill -0 "${SERVER_PID:-$API_PID}" 2>/dev/null || break; sleep 1; done
  for pid in $SERVER_PID $API_PID; do kill -9 "$pid" 2>/dev/null || true; done
  docker rm -f "$PG" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

echo "== Postgres ($PG on 127.0.0.1:$PG_PORT)"
docker run -d --name "$PG" -e POSTGRES_USER=agentcanvas -e POSTGRES_PASSWORD=agentcanvas -e POSTGRES_DB=agentcanvas \
  -p "127.0.0.1:$PG_PORT:5432" "$PG_IMAGE" >/dev/null
for _ in $(seq 60); do docker exec "$PG" pg_isready -U agentcanvas -q && break; sleep 1; done
sleep 2  # the image restarts the server once after its first initialisation

OWNER_URL=postgresql://agentcanvas:agentcanvas@127.0.0.1:$PG_PORT/agentcanvas
APP_URL=postgresql://agentcanvas_app:load-only-app@127.0.0.1:$PG_PORT/agentcanvas
echo "== migrate, and the API's own role (row-level security applies to it, as in production)"
(
  cd apps/api
  DATABASE_URL=$OWNER_URL uv run --frozen python -m agentcanvas.db.migrate
  DATABASE_URL=$OWNER_URL APP_DB_USER=agentcanvas_app APP_DB_PASSWORD=load-only-app \
    uv run --frozen python -m agentcanvas.db.app_role
) > "$OUT/migrate.log" 2>&1

echo "== the API (demo models, $MODEL_MS ms a call) on 127.0.0.1:$API_PORT"
(
  cd apps/api
  exec env DATABASE_URL="$APP_URL" AGENTCANVAS_ENV=dev AGENTCANVAS_AUTH_MODE=dev AGENTCANVAS_LOG_LEVEL=warning \
    AGENTCANVAS_LOG_JSON=true \
    AGENTCANVAS_WORKSPACES_DIR="$WORK/workspaces" AGENTCANVAS_RATE_LIMIT_PER_PROJECT=0 \
    AGENTCANVAS_RATE_LIMIT_PER_DEPLOYMENT=0 LOAD_MODEL_MS="$MODEL_MS" \
    uv run --frozen uvicorn --app-dir "$ROOT/infra/load" demo_server:app --host 127.0.0.1 --port "$API_PORT" \
    --no-access-log
) > "$OUT/api.log" 2>&1 &
API_PID=$!
for _ in $(seq 120); do curl -sf "http://127.0.0.1:$API_PORT/readyz" >/dev/null && break; sleep 1; done
curl -sf "http://127.0.0.1:$API_PORT/readyz" >/dev/null || { echo "the API did not start"; tail -40 "$OUT/api.log"; exit 1; }
# uv's process is the parent: the API is the python process listening on the port
SERVER_PID=$(pgrep -f "uvicorn --app-dir $ROOT/infra/load demo_server:app --host 127.0.0.1 --port $API_PORT" | tail -1)

measure() {   # $1: the most seconds the scenario may take; a server that stops answering fails it, not hangs it
  local limit=$1; shift
  (cd apps/api && timeout --kill-after=10 "$limit" uv run --frozen python "$ROOT/infra/load/measure.py" "$@" \
    --base "http://127.0.0.1:$API_PORT" --pid "$SERVER_PID" --pg "$PG")
}

for vus in $VUS_LIST; do
  echo "== mixed, $vus users, ${HOLD_S}s"
  measure $((HOLD_S + 180)) mixed --vus "$vus" --seconds "$HOLD_S" --sample-s 5 > "$OUT/mixed-$vus.json"
done
echo "== queue: $QUEUE_RUNS runs at once, limit $QUEUE_LIMIT"
measure 600 queue --runs "$QUEUE_RUNS" --limit "$QUEUE_LIMIT" > "$OUT/queue.json"
echo "== soak: $SOAK_VUS users, ${SOAK_S}s"
measure $((SOAK_S + 180)) soak --vus "$SOAK_VUS" --seconds "$SOAK_S" --sample-s 10 > "$OUT/soak.json"

python3 "$ROOT/infra/load/report.py" "$OUT" --model-ms "$MODEL_MS" > "$OUT/report.md"
echo "== report: $OUT/report.md"
