#!/bin/sh
# Replace a Postgres database with a backup's dump (OPS-6), in one transaction: either the whole backup is there
# afterwards, or the database is as it was. Used by `python -m agentcanvas.ops.restore` and by the Helm restore Job,
# whose Postgres image gets this file from the API image beside the backup.
#
#   PGOPTIONS='-c agentcanvas.all_tenants=on' [WAIT_S=180] restore-database.sh <file.dump> <connection string>
#
# Run it as the database's owner. Needs psql and pg_restore, at least as new as the pg_dump that made the file; they may
# be newer than the server.
# WAIT_S: wait this long for the other sessions (the API's and the workers') to end, and give up when one is left;
# not set: do not look.
set -eu
dump="${1:?usage: restore-database.sh <file.dump> <connection string>}"
url="${2:?usage: restore-database.sh <file.dump> <connection string>}"
toc=$(mktemp)
trap 'rm -f "$toc"' EXIT

if [ -n "${WAIT_S:-}" ]; then
  # a role that is not a superuser sees the sessions of the API's role, but not their backend_type (null)
  others=1; waited=0
  while [ "$waited" -le "$WAIT_S" ]; do
    others=$(psql -X "$url" -tAc "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()
      AND pid <> pg_backend_pid() AND usesysid IS NOT NULL AND coalesce(backend_type, 'client backend') = 'client backend'")
    [ "$others" = 0 ] && break
    sleep 2; waited=$((waited + 2))
  done
  if [ "$others" != 0 ]; then
    echo "$others other connection(s) still use the database after ${WAIT_S}s (stop the API and the workers first;" \
      "Helm: restore.enabled scales them to 0): nothing was restored" >&2
    exit 1
  fi
fi

# extensions stay as they are: the owner of a managed database may not drop them. An empty database gets the one the
# tables need
pg_restore --list "$dump" > "$toc.all" || { rm -f "$toc.all"; echo "$dump is not a dump pg_restore reads" >&2; exit 1; }
grep -v ' EXTENSION ' "$toc.all" > "$toc"
extension=""
if grep -q ' EXTENSION - vector ' "$toc.all"; then extension='CREATE EXTENSION IF NOT EXISTS vector;'; fi
rm -f "$toc.all"

# A pg_restore from Postgres 17 on begins its script with a setting that an older server refuses, and with it the whole
# restore. Only the script's first lines are looked at (up to client_encoding), never the data.
known=""
if [ "$(psql -X "$url" -tAc 'SHOW server_version_num')" -lt 170000 ]; then
  known='1,/^SET client_encoding/{/^SET transaction_timeout = 0;$/d;}'
fi

# The schema is emptied first. pg_restore --clean drops only what the backup holds, so a table that a later release's
# migration added would stay: it refers to a table to be dropped (the restore fails), or the migration meets it again
# (the upgrade fails). pg_restore ends its script with the COMMIT, and only a whole script gets the last line: without
# it nothing was committed.
done_=$(
  {
    cat <<'SQL'
\set QUIET on
SET client_min_messages = error;  -- pg_restore's own BEGIN comes inside this one
BEGIN;
DO $clear$
DECLARE
  o record;
BEGIN
  FOR o IN
    SELECT format('%s IF EXISTS %I.%I', CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW'
             WHEN 'S' THEN 'SEQUENCE' WHEN 'f' THEN 'FOREIGN TABLE' ELSE 'TABLE' END, 'public', c.relname) AS what
      FROM pg_class c
     WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
       AND NOT EXISTS (SELECT 1 FROM pg_depend d
                        WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype = 'e')
    UNION ALL
    SELECT format('ROUTINE IF EXISTS %I.%I(%s)', 'public', p.proname, pg_get_function_identity_arguments(p.oid))
      FROM pg_proc p
     WHERE p.pronamespace = 'public'::regnamespace
       AND NOT EXISTS (SELECT 1 FROM pg_depend d
                        WHERE d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e')
    UNION ALL
    SELECT format('TYPE IF EXISTS %I.%I', 'public', t.typname)
      FROM pg_type t
     WHERE t.typnamespace = 'public'::regnamespace AND t.typtype IN ('e', 'd')
       AND NOT EXISTS (SELECT 1 FROM pg_depend d
                        WHERE d.classid = 'pg_type'::regclass AND d.objid = t.oid AND d.deptype = 'e')
  LOOP
    EXECUTE 'DROP ' || o.what || ' CASCADE';  -- IF EXISTS: an earlier CASCADE may have taken it
  END LOOP;
END
$clear$;
SQL
    printf '%s\n' "$extension"
    pg_restore --clean --if-exists --no-owner --no-privileges --single-transaction --use-list="$toc" -f - "$dump" \
      && printf '\\echo the whole backup is restored\n'
  } | sed "$known" | psql -X -v ON_ERROR_STOP=1 -tA --dbname="$url" | tail -n 1
) || true
if [ "$done_" != "the whole backup is restored" ]; then
  echo "the restore failed: the database is as it was" >&2
  exit 1
fi
echo "restored the database from $dump"
