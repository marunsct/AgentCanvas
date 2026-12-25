#!/usr/bin/env sh
# Restore a backup made by backup.sh into Docker Compose (M8-T4). Stops the API and web first; replaces the database
# and, when the archive is given (or lies beside the dump), the workspaces volume.
#   infra/scripts/restore.sh <file.dump> [workspaces.tar.gz]
# When the backup's manifest (<file>.manifest.json) lies beside the dump, each file's sha256 is checked first and a
# file that does not match stops the restore before anything is changed.
# Which stack: compose prod by default, with ENV_FILE the settings it runs with (default infra/.env.prod), which must
# hold the AGENTCANVAS_SECRET_KEY (or AGENTCANVAS_KMS_KEY) and LANGGRAPH_AES_KEY the backup was made with, or secrets
# and conversations cannot be read. COMPOSE names another stack, as the whole command (see backup.sh): the Docker app
# is `make restore DUMP=<file.dump>` (and `make docker-matura-restore`).
set -eu
dump="${1:?usage: restore.sh <file.dump> [workspaces.tar.gz]}"
workspaces="${2:-${dump%.dump}.workspaces.tar.gz}"
manifest="${dump%.dump}.manifest.json"
here=$(dirname "$0")
compose="${COMPOSE:-docker compose -f $here/../compose.prod.yml --env-file ${ENV_FILE:-$here/../.env.prod}}"
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }
if [ -f "$manifest" ]; then
  for f in "$dump" "$workspaces"; do
    [ -f "$f" ] || continue
    want=$(sed -n "s/.*\"$(basename "$f")\": {.*\"sha256\": \"\([0-9a-f]*\)\".*/\1/p" "$manifest")
    if [ -n "$want" ] && [ "$want" != "$(sha256 "$f")" ]; then
      echo "$f does not match its sha256 in $manifest: it is damaged or not the file that was backed up" >&2
      exit 1
    fi
  done
  echo "checked against $manifest: $(sed -n 's/.*"version": "\(.*\)".*/release \1/p' "$manifest")," \
    "$(sed -n 's/.*"alembic_revision": "\(.*\)".*/database revision \1/p' "$manifest")"
fi
# compose prod (and the Docker app with Matura) migrate in a `migrate` service, which also gives the API its own
# database role; the plain Docker app has neither: its API connects as the owner and migrates when it starts
migrate=$($compose config --services | grep -qx migrate && echo migrate || true)
tools=${migrate:-api}  # mounts the workspaces volume
$compose stop web api
$compose up -d --wait postgres
$compose exec -T postgres dropdb -U agentcanvas --if-exists --force agentcanvas
$compose exec -T postgres createdb -U agentcanvas agentcanvas
# the API's own role (agentcanvas_app, POSTGRES_APP_PASSWORD) before the data: the dump names it as the owner of the
# tables the API made and in its grants, and a new server (another volume, a major upgrade) does not have it yet
if [ -n "$migrate" ]; then $compose run --rm --no-deps -T migrate python -m agentcanvas.db.app_role; fi
$compose exec -T postgres pg_restore -U agentcanvas -d agentcanvas --exit-on-error < "$dump"
if [ -f "$workspaces" ]; then
  $compose run --rm --no-deps -T "$tools" sh -c 'find /data/workspaces -mindepth 1 -delete && tar -xzf - -C /data/workspaces' \
    < "$workspaces"
  echo "restored the workspaces from $workspaces"
else
  echo "no $workspaces: the workspaces volume is left as it is"
fi
# migrations bring an older backup up to the running version, then the role's grants cover every table again
# shellcheck disable=SC2086 # $migrate is empty or one word
$compose up -d --wait $migrate api web
echo "restored $dump"
# what the restored database names and is not there: live versions' workspace commits, attached files, archived runs
# (nothing is changed; the restore is done whatever it finds)
$compose exec -T api python -m agentcanvas.ops.verify \
  || echo "see docs/user-guide/disaster-recovery.md, After a restore" >&2
