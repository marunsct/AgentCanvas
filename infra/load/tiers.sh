#!/usr/bin/env bash
# What two API servers and two workers carry (docs/user-guide/sizing.md): runs started at a steady rate, one rate after
# the other, with demo models only, and a result file that says the machine, the commit, and for each rate what was
# finished, the times (p50, p95, p99) and the errors. An open loop: the rate does not fall when the servers slow down,
# so a rate they cannot carry shows as times that grow, not as fewer requests.
#
#   infra/load/tiers.sh                            # compose prod in containers: 5, 10, 20, 30, 40 runs/s, 2 minutes each
#   RATES="2" HOLD_S=60 infra/load/tiers.sh        # a one-minute smoke
#   MODE=local infra/load/tiers.sh                 # four processes of this checkout instead of containers
#
# Settings (environment): RATES, HOLD_S (each rate), APIS (2), WORKERS (2), SLOTS (runs a worker holds at once, 50),
# MODEL_MS (each demo model call's wait, 300), OUT (default .ci-tmp/load/tiers-<date>).
# MODE=compose: API_IMAGE and WEB_IMAGE (default agentcanvas-api:latest, agentcanvas-web:latest; build them from this
# commit first), WEB_PORT (default: a free one). Its own project (ac-load-<pid>), networks and volumes.
# MODE=local: PG_URL, an empty throwaway database's owner URL (postgresql://user:password@host:port/name); without it
# a throwaway Postgres container. It is migrated and written to: never name a real one.
# Everything it starts is stopped and removed on exit, whatever happens.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT=$PWD
MODE=${MODE:-compose}
RATES=${RATES:-"5 10 20 30 40"}
HOLD_S=${HOLD_S:-120}
APIS=${APIS:-2}
WORKERS=${WORKERS:-2}
SLOTS=${SLOTS:-50}
MODEL_MS=${MODEL_MS:-300}
OUT=${OUT:-$ROOT/.ci-tmp/load/tiers-$(date -u +%Y-%m-%d)}
NAME=ac-load-$$
mkdir -p "$OUT"; rm -f "$OUT"/rate-*.json
WORK=$(mktemp -d)
PIDS=(); PROCS=""; BASES=""; METRICS=""; SAMPLE=()
free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }

compose() {
  docker compose -p "$NAME" -f infra/compose.prod.yml -f infra/load/compose.load.yml -f infra/load/compose.workers.yml \
    --env-file "$WORK/env" "$@"
}
cleanup() {
  if [ ${#PIDS[@]} -gt 0 ]; then
    kill "${PIDS[@]}" 2>/dev/null || true
    for _ in $(seq 30); do kill -0 "${PIDS[@]}" 2>/dev/null || break; sleep 1; done
    kill -9 "${PIDS[@]}" 2>/dev/null || true
  fi
  if [ "$MODE" = compose ]; then
    compose logs --no-color --tail 200 > "$OUT/compose.log" 2>&1 || true
    compose down --volumes --remove-orphans --timeout 5 >/dev/null 2>&1 || true
  elif [ -z "${PG_URL:-}" ]; then docker rm -f "$NAME" >/dev/null 2>&1 || true; fi
  rm -rf "$WORK"
}
trap cleanup EXIT

case $MODE in
compose)
  WEB_PORT=${WEB_PORT:-$(free_port)}
  # settings of its own, for nothing but this: no provider key, and networks beside those of a stack that runs here
  cat > "$WORK/env" <<ENV
API_IMAGE=${API_IMAGE:-agentcanvas-api:latest}
WEB_IMAGE=${WEB_IMAGE:-agentcanvas-web:latest}
WEB_PORT=$WEB_PORT
API_REPLICAS=$APIS
WORKER_REPLICAS=$WORKERS
SANDBOX_REPLICAS=1
LOAD_SLOTS=$SLOTS
LOAD_MODEL_MS=$MODEL_MS
POSTGRES_MAX_CONNECTIONS=$(((APIS + WORKERS) * 50 + 20))
POSTGRES_PASSWORD=load-only
POSTGRES_APP_PASSWORD=load-only-app
LANGGRAPH_AES_KEY=load-only-aes-key-0123456789abcd
AGENTCANVAS_SECRET_KEY=load-only-secret-key-not-for-real-use-0123456789abcdef0123456789abcdef
AGENTCANVAS_SANDBOX_TOKEN=load-only-sandbox-token-0123456789abcdef01
AGENTCANVAS_EGRESS_SECRET=load-only-egress-secret-0123456789abcdef01
SANDBOX_CONTROL_SUBNET=${SANDBOX_CONTROL_SUBNET:-10.250.240.0/24}
FRONT_SUBNET=${FRONT_SUBNET:-10.250.241.0/24}
TRUSTED_PROXIES=127.0.0.1/32
ENV
  # compose.prod.yml reads infra/.env.prod into the API too: real keys must not reach a load test
  [ ! -e infra/.env.prod ] || { echo "tiers: infra/.env.prod is here: run this from a checkout without one" >&2; exit 2; }
  echo "== compose prod as $NAME: $APIS API servers, $WORKERS workers, web on 127.0.0.1:$WEB_PORT"
  compose up -d --wait --wait-timeout 300
  BASES=http://127.0.0.1:$WEB_PORT/api
  SAMPLE=(--containers "$NAME-" --pg "$NAME-postgres-1")
  ;;
local)
  if [ -z "${PG_URL:-}" ]; then
    PG_PORT=$(free_port)
    docker run -d --name "$NAME" -e POSTGRES_USER=agentcanvas -e POSTGRES_PASSWORD=agentcanvas \
      -e POSTGRES_DB=agentcanvas -p "127.0.0.1:$PG_PORT:5432" "${PG_IMAGE:-pgvector/pgvector:pg16}" \
      -c max_connections=300 >/dev/null
    for _ in $(seq 60); do docker exec "$NAME" pg_isready -U agentcanvas -q && break; sleep 1; done
    sleep 2  # the image restarts the server once after its first initialisation
    OWNER_URL=postgresql://agentcanvas:agentcanvas@127.0.0.1:$PG_PORT/agentcanvas
  else OWNER_URL=$PG_URL; fi
  APP_URL=postgresql://agentcanvas_app:load-only-app@${OWNER_URL##*@}
  echo "== migrate, and the API's own role"
  (
    cd apps/api
    DATABASE_URL=$OWNER_URL uv run --frozen python -m agentcanvas.db.migrate
    DATABASE_URL=$OWNER_URL APP_DB_USER=agentcanvas_app APP_DB_PASSWORD=load-only-app \
      uv run --frozen python -m agentcanvas.db.app_role
  ) > "$OUT/migrate.log" 2>&1 || { tail -20 "$OUT/migrate.log"; exit 1; }
  start() {   # $1: its name, $2: its role
    local port; port=$(free_port)
    (
      cd apps/api
      exec env DATABASE_URL="$APP_URL" AGENTCANVAS_ENV=dev AGENTCANVAS_AUTH_MODE=dev AGENTCANVAS_LOG_LEVEL=warning \
        AGENTCANVAS_LOG_JSON=true AGENTCANVAS_ROLE="$2" AGENTCANVAS_WORKSPACES_DIR="$WORK/workspaces" \
        AGENTCANVAS_VERSION_CODE_DIR="$WORK/versions-$1" AGENTCANVAS_RATE_LIMIT_PER_PROJECT=0 \
        AGENTCANVAS_RATE_LIMIT_PER_DEPLOYMENT=0 AGENTCANVAS_MAX_CONCURRENT_RUNS=1000 \
        AGENTCANVAS_MAX_RUNS_PER_SERVER="$SLOTS" LOAD_MODEL_MS="$MODEL_MS" \
        .venv/bin/python -m uvicorn --app-dir "$ROOT/infra/load" demo_server:app --host 127.0.0.1 --port "$port" \
        --no-access-log
    ) > "$OUT/$1.log" 2>&1 &
    PIDS+=($!); PROCS="$PROCS,$1=$!"; METRICS="$METRICS,http://127.0.0.1:$port"
    [ "$2" = worker ] || BASES="$BASES,http://127.0.0.1:$port"
    for _ in $(seq 120); do curl -sf "http://127.0.0.1:$port/readyz" >/dev/null && return; sleep 1; done
    echo "$1 did not start"; tail -40 "$OUT/$1.log"; exit 1
  }
  for i in $(seq "$APIS"); do echo "== API server $i"; start "api-$i" api; done
  for i in $(seq "$WORKERS"); do echo "== worker $i"; start "worker-$i" worker; done
  BASES=${BASES#,}
  SAMPLE=(--procs "${PROCS#,}" --metrics "${METRICS#,}" --pg-url "$OWNER_URL")
  ;;
*) echo "tiers: MODE is compose or local, not $MODE" >&2; exit 2 ;;
esac

rm -f "$OUT/not-carried.txt"
for rate in $RATES; do
  echo "== $rate runs/s for ${HOLD_S}s"
  # a rate the servers cannot carry never drains: it is written down, the higher ones are left out, and the report
  # of the rates measured is still written (before, the timeout ended the script and no report was left)
  if ! (cd apps/api && timeout --kill-after=10 $((HOLD_S + 300)) uv run --frozen python "$ROOT/infra/load/measure.py" \
    rate --base "$BASES" --rate "$rate" --seconds "$HOLD_S" --sample-s 5 "${SAMPLE[@]}") > "$OUT/rate-$rate.part"; then
    echo "$rate runs/s did not finish within $((HOLD_S + 300)) s (${HOLD_S} s of starts and 300 s to drain)" \
      | tee "$OUT/not-carried.txt"
    rm -f "$OUT/rate-$rate.part"
    break
  fi
  mv "$OUT/rate-$rate.part" "$OUT/rate-$rate.json"
done
python3 infra/load/report.py "$OUT" --tiers --mode "$MODE" --apis "$APIS" --workers "$WORKERS" --slots "$SLOTS" \
  --model-ms "$MODEL_MS" > "$OUT/report.md"
cat "$OUT/report.md"
echo "== result file: $OUT/report.md"
[ ! -s "$OUT/not-carried.txt" ] || exit 1
