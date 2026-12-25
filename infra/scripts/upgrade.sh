#!/usr/bin/env sh
# Upgrade compose prod to the images infra/.env.prod names, without refusing requests: the database is migrated while
# the old servers go on serving (migrations only add, which apps/api/tests/test_migration_additive.py holds them to:
# the release before runs on the new schema), then each service's
# containers are replaced one at a time. A new one is started beside the old ones, and only when it is healthy and the
# web server had time to find it (it looks the API's name up every 10 s) does an old one stop, as gracefully as ever:
# its streams end, its runs are handed over.
#   1. set API_IMAGE and WEB_IMAGE in infra/.env.prod to the new tags (keep the old images)
#   2. infra/scripts/upgrade.sh
# Rolling back is the same: the previous tags in infra/.env.prod, and this script again (SKIP_BACKUP=1 to be quicker).
# A new container that does not become healthy is removed, the old ones go on serving, and the script stops with 1:
# nothing but the database's schema has changed then, and what was replaced already runs the new release.
#
# Needs memory and database connections for one more container of each kind while it runs (max_connections=200 fits
# three API replicas; with API_REPLICAS=3 raise it first). Postgres itself is never touched. The web server has the host's port, so it cannot run twice:
# its one container is replaced last, and only when its image or settings changed. The port is closed for that moment
# (it is printed); let the TLS proxy in front try again for some seconds (docs/user-guide/disaster-recovery.md).
#
# Environment: ENV_FILE (default infra/.env.prod); COMPOSE, the whole command of another stack made from
# compose.prod.yml; SKIP_BACKUP=1; HEALTHY_S (default 240), how long a new container may take; SETTLE_S (default 15).
set -eu
here=$(dirname "$0")
compose="${COMPOSE:-docker compose -f $here/../compose.prod.yml --env-file ${ENV_FILE:-$here/../.env.prod}}"
healthy_s=${HEALTHY_S:-240}
settle_s=${SETTLE_S:-15}
say() { echo "== $*"; }
die() { echo "upgrade: $*" >&2; exit 1; }
count() { $compose ps -q "$1" | grep -c . || true; }

# ------------------------------------------------------------------------------------- before anything changes ----
services=$($compose config --services)
for s in api web migrate postgres; do
  echo "$services" | grep -qx "$s" || die "this stack has no $s service: it is for infra/compose.prod.yml"
done
for image in $($compose config --images | sort -u); do
  docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image" || die "no image $image here, and none to pull"
done
[ "$(count api)" -gt 0 ] || die "no API container runs: start the stack with up -d --wait"
# a web server of an older release keeps the addresses it saw when it started: it would not find the new containers
$compose exec -T web grep -Eq 'server .* resolve;' /etc/nginx/conf.d/default.conf \
  || die "the running web server does not look the API's address up again: upgrade once with up -d --wait"

if [ -z "${SKIP_BACKUP:-}" ]; then
  say "backup"
  "$here/backup.sh"
fi
say "migrate (the old servers go on serving)"
$compose run --rm --no-deps -T migrate

# ---------------------------------------------------------------------------------------- one container at a time ----
roll() {   # $1: the service, $2: how many seconds an old container gets to finish what it does
  old=$($compose ps -q "$1")
  n=$(count "$1")
  say "$1: $n to replace"
  for id in $old; do
    before=$($compose ps -aq "$1")
    failed=""
    $compose up -d --no-deps --no-recreate --scale "$1=$((n + 1))" --wait --wait-timeout "$healthy_s" "$1" || failed=1
    new=""
    for c in $($compose ps -aq "$1"); do
      echo "$before" | grep -qx "$c" || new="$new $c"
    done
    if [ -n "$failed" ] || [ -z "$new" ]; then
      for c in $new; do
        docker logs --tail 40 "$c" >&2 || true
        docker rm -f "$c" >/dev/null || true
      done
      die "a new $1 container did not become healthy (its last log lines are above). The old ones go on serving;" \
        "put the previous images back in the settings file and run this again to undo what was replaced"
    fi
    sleep "$settle_s"
    docker stop -t "$2" "$id" >/dev/null
    docker rm "$id" >/dev/null
  done
}
# the API's own services first: the old API works with the new ones as it does during a Kubernetes roll-out
for s in sandbox:90 egress:10 api:90; do   # api: compose.prod.yml's stop_grace_period; sandbox: the call it runs
  name=${s%:*}
  if echo "$services" | grep -qx "$name" && [ "$(count "$name")" -gt 0 ]; then roll "$name" "${s#*:}"; fi
done

say "web"
was=$($compose ps -q web)
began=$(date +%s)
# -t 2: nginx stops answering at once and would then wait for open streams, which reconnect anyway
$compose up -d --no-deps -t 2 --wait --wait-timeout "$healthy_s" web
if [ "$($compose ps -q web)" = "$was" ]; then echo "unchanged"
else echo "replaced: its port was closed for part of $(($(date +%s) - began)) s"; fi

say "done"
$compose ps --format 'table {{.Name}}\t{{.Image}}\t{{.Status}}' || true
