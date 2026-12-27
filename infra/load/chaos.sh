#!/usr/bin/env bash
# Chaos under load (OPS-10): while infra/load/mixed.js runs against compose prod with demo models
# (infra/load/compose.load.yml, two API replicas), break things on a timeline and check the service recovers:
#   60 s   kill -9 one API replica (Docker restarts it): its runs are cut; the others go on
#   150 s  restart Postgres: every replica loses its connections for a few seconds
#   240 s  stop one API replica the way an upgrade does (SIGTERM): it drains, and hands its runs over
# Pass: at least MIN_FINISHED of the runs finish (default 0.95: some runs in flight on a killed replica are lost by
# design), every replica is ready again within 90 s of each fault, and no run is left `running` 3 minutes after the
# load ends (hand-over and the stale-run sweep pick them up). What it measured goes to $OUT/chaos.md.
#
#   docker compose -f infra/compose.prod.yml -f infra/load/compose.load.yml --env-file infra/.env.prod up -d --wait
#   infra/load/chaos.sh
#
# Settings (environment): COMPOSE (the compose command, with -p and -f), BASE_URL (through nginx), VUS (20),
# HOLD (5m), MIN_FINISHED, OUT, K6_IMAGE. The whole run takes about 9 minutes. .github/workflows/load.yml runs it.
# A Kubernetes version (pod deletion with the worker tier, node drain) is for real clusters: see
# docs/developer/scale-results/README.md.
set -euo pipefail
cd "$(dirname "$0")/../.."
COMPOSE=${COMPOSE:-docker compose -f infra/compose.prod.yml -f infra/load/compose.load.yml}
BASE_URL=${BASE_URL:-http://localhost:8080/api}
VUS=${VUS:-20}
HOLD=${HOLD:-5m}
MIN_FINISHED=${MIN_FINISHED:-0.95}
OUT=${OUT:-.ci-tmp/load/chaos}
K6_IMAGE=${K6_IMAGE:-grafana/k6:1.4.2@sha256:3656673de3f30424e8ebcfa46acd9558d83b6a43612d0f668ffeac953950c6c7}
mkdir -p "$OUT"
chmod a+rwx "$OUT"  # k6's image runs as its own user (12345) and writes chaos-k6.json here
OUT=$(cd "$OUT" && pwd)
case $VUS in *[!0-9]*|"") echo "chaos.sh: VUS is one number of users, not '$VUS'" >&2; exit 2 ;; esac
LOG="$OUT/chaos-timeline.txt"
: > "$LOG"

note() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$LOG"; }
api_containers() { $COMPOSE ps -q api; }
ready_within() {   # every API replica answers /readyz within $1 seconds
  local deadline=$((SECONDS + $1)) c
  while [ $SECONDS -lt $deadline ]; do
    local all=1
    for c in $(api_containers); do
      docker exec "$c" python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/readyz', timeout=3)" \
        >/dev/null 2>&1 || all=0
    done
    [ $all = 1 ] && [ -n "$(api_containers)" ] && return 0
    sleep 2
  done
  return 1
}
psql_() { $COMPOSE exec -T postgres psql -U agentcanvas -d agentcanvas -tAc "$1"; }

[ "$(api_containers | wc -l)" -ge 2 ] || { echo "chaos.sh needs two API replicas (API_REPLICAS=2)"; exit 2; }
ready_within 60 || { echo "the API is not ready"; exit 1; }

note "load: $VUS users for $HOLD (mixed.js)"
docker run --rm --network host -v "$PWD/infra/load:/load:ro" -v "$OUT:/out" "$K6_IMAGE" run --quiet --no-thresholds \
  -e BASE_URL="$BASE_URL" -e VUS="$VUS" -e HOLD="$HOLD" -e RAMP=20s -e SUMMARY=/out/chaos-k6.json /load/mixed.js \
  > "$OUT/chaos-k6.log" 2>&1 &
K6=$!
failed=0

sleep 60
victim=$(api_containers | head -1)
note "fault 1: kill -9 API replica ${victim:0:12}"
docker kill -s KILL "$victim" >/dev/null
sleep 5
if ready_within 90; then note "recovered: every replica ready"; else note "NOT RECOVERED within 90 s"; failed=1; fi

sleep $((150 - 60 - 5 - 10))
note "fault 2: restart Postgres"
$COMPOSE restart postgres >/dev/null
if ready_within 90; then note "recovered: every replica ready"; else note "NOT RECOVERED within 90 s"; failed=1; fi

sleep 60
victim=$(api_containers | tail -1)
note "fault 3: SIGTERM API replica ${victim:0:12} (drain and hand over, as an upgrade does)"
began=$SECONDS
docker stop -t 90 "$victim" >/dev/null   # returns once it drained and exited (stop_grace_period in compose)
note "stopped after $((SECONDS - began)) s"
docker start "$victim" >/dev/null   # back, as a rolling update's new pod would be
if ready_within 120; then note "recovered: every replica ready"; else note "NOT RECOVERED within 120 s"; failed=1; fi

wait $K6 || true
note "load finished"

share=$(python3 -c "import json,sys; d=json.load(open('$OUT/chaos-k6.json')); print(d['metrics']['runs_finished']['values']['rate'])")
note "runs finished: $share (pass: at least $MIN_FINISHED)"
python3 -c "import sys; sys.exit(0 if float('$share') >= float('$MIN_FINISHED') else 1)" || failed=1

left=""
for _ in $(seq 36); do   # 3 minutes for hand-over and the stale-run sweep
  left=$(psql_ "SELECT count(*) FROM run WHERE status = 'running'")
  [ "$left" = 0 ] && break
  sleep 5
done
note "runs still running 3 minutes after the load: $left"
[ "$left" = 0 ] || failed=1
psql_ "SELECT status, count(*) FROM run GROUP BY status ORDER BY status" | sed 's/^/  /' | tee -a "$LOG"

{
  echo "## Chaos (compose, two API replicas, $VUS users for $HOLD)"
  echo
  echo '```'
  cat "$LOG"
  echo '```'
  echo
  [ $failed = 0 ] && echo "Result: **pass**" || echo "Result: **FAIL**"
} > "$OUT/chaos.md"
cat "$OUT/chaos.md"
exit $failed
