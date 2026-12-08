#!/usr/bin/env bash
# One-off copy of the StackWatch database (public schema + data) from OLD_DB to NEW_DB.
#
#   OLD_DB / NEW_DB: postgres connection URLs (Supabase pooler URLs are fine).
#
# Safety:
#   * refuses to run if NEW_DB already has tables in "public" (never overwrites data)
#   * restores in ONE transaction (all or nothing)
#   * compares the row count of every table afterwards and fails on any mismatch
set -euo pipefail

normalize() {
  local url="$1"
  url="${url/postgresql+psycopg:\/\//postgresql://}"
  url="${url/postgresql+psycopg2:\/\//postgresql://}"
  url="${url/postgres:\/\//postgresql://}"
  # Supabase transaction pooler (6543) does not support pg_dump; session pooler is 5432.
  url="${url/:6543\//:5432/}"
  printf '%s' "$url"
}

: "${OLD_DB:?OLD_DB is not set}"
: "${NEW_DB:?NEW_DB is not set}"
OLD="$(normalize "$OLD_DB")"
NEW="$(normalize "$NEW_DB")"
PSQL=(psql -X -v ON_ERROR_STOP=1 -At)

echo "== Checking connections"
"${PSQL[@]}" "$OLD" -c "select 'old: ' || current_setting('server_version')"
"${PSQL[@]}" "$NEW" -c "select 'new: ' || current_setting('server_version')"

existing="$("${PSQL[@]}" "$NEW" -c "select count(*) from pg_tables where schemaname = 'public'")"
if [ "$existing" != "0" ]; then
  echo "NEW database already has $existing table(s) in public - refusing to overwrite." >&2
  exit 1
fi

echo "== Recreating extensions used by the app in the same schemas"
while IFS='|' read -r ext schema; do
  [ -z "$ext" ] && continue
  echo "   $ext in $schema"
  "${PSQL[@]}" "$NEW" -c "create schema if not exists \"$schema\"" >/dev/null
  if ! "${PSQL[@]}" "$NEW" -c "create extension if not exists \"$ext\" with schema \"$schema\"" >/dev/null; then
    echo "   (could not create $ext in $schema - continuing, it may already exist elsewhere)"
  fi
done < <("${PSQL[@]}" "$OLD" -c "
  select e.extname, n.nspname
  from pg_extension e join pg_namespace n on n.oid = e.extnamespace
  where e.extname in ('citext', 'pgcrypto', 'uuid-ossp')")

count_rows() {
  "${PSQL[@]}" "$1" -c "
    select tablename || '|' || (xpath('/row/c/text()', query_to_xml(
             format('select count(*) as c from public.%I', tablename), false, true, '')))[1]::text
    from pg_tables where schemaname = 'public' order by tablename"
}
# Counted just BEFORE the dump: the dump is a consistent snapshot taken afterwards, so every
# table in NEW must have at least these rows (the live app may add a few in between).
old_counts="$(count_rows "$OLD")"

echo "== Dumping public schema from OLD"
pg_dump "$OLD" --schema=public --no-owner --no-privileges --no-publications \
  --no-subscriptions --format=custom --file=/tmp/stackwatch.dump
echo "   tables with data: $(pg_restore --list /tmp/stackwatch.dump | grep -c 'TABLE DATA' || true)"

echo "== Restoring into NEW (single transaction)"
# The public schema already exists in a new Supabase project, so skip its CREATE SCHEMA entry.
pg_restore --list /tmp/stackwatch.dump | grep -v " SCHEMA - public " > /tmp/restore.list
pg_restore --no-owner --no-privileges --single-transaction --exit-on-error \
  --use-list=/tmp/restore.list --dbname="$NEW" /tmp/stackwatch.dump

echo "== Verifying row counts"
declare -A new_map
while IFS='|' read -r table rows; do
  [ -n "$table" ] && new_map["$table"]="$rows"
done < <(count_rows "$NEW")
failed=0
while IFS='|' read -r table rows; do
  [ -z "$table" ] && continue
  copied="${new_map[$table]:-missing}"
  if [ "$copied" = "missing" ] || [ "$copied" -lt "$rows" ]; then
    echo "   MISMATCH $table: old=$rows new=$copied" >&2
    failed=1
  else
    echo "   ok $table: $copied rows"
  fi
done <<< "$old_counts"
if [ "$failed" != "0" ]; then
  echo "Some tables were not copied completely." >&2
  exit 1
fi
echo "== Done: all tables copied and verified."
