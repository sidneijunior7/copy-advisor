#!/usr/bin/env bash
# Copies the Mirror's database (schema public: tables, sequences and alembic_version) from one Postgres to
# another and checks that every table has the same rows on both sides. Made for moving the Supabase project
# from us-west to sa-east-1 (AVALIACAO_BANCO_PROPRIO.md, section 8).
#
#   OLD_URL='postgresql://...' NEW_URL='postgresql://...' ./tools/migrate_db.sh check   # read only
#   OLD_URL='postgresql://...' NEW_URL='postgresql://...' ./tools/migrate_db.sh copy    # stop the API and the hub first
#
# Use the session pooler (port 5432) of each project, not the transaction one (6543).
# It runs pg_dump/pg_restore/psql in a postgres container: only Docker is needed. The URLs go to the container
# as environment variables, never as arguments. The dump has personal data, so it is written outside the
# repository, to BACKUP_DIR (default ~/tdm-db-backups), and stays there as the backup of the old database.
set -euo pipefail

MODE="${1:-}"
[[ "$MODE" == "check" || "$MODE" == "copy" ]] || { echo "usage: OLD_URL=... NEW_URL=... $0 check|copy" >&2; exit 2; }
: "${OLD_URL:?OLD_URL is missing}"
: "${NEW_URL:?NEW_URL is missing}"
[[ "$OLD_URL" != "$NEW_URL" ]] || { echo "OLD_URL and NEW_URL are the same database" >&2; exit 2; }

IMAGE="${PG_IMAGE:-postgres:17}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/tdm-db-backups}"
mkdir -p "$BACKUP_DIR"
# Docker Desktop on Windows takes the Windows form of the path; Git Bash must not rewrite /backup
HOST_DIR="$(cd "$BACKUP_DIR" && (pwd -W 2>/dev/null || pwd))"
export MSYS_NO_PATHCONV=1

docker run --rm -i -e OLD_URL -e NEW_URL -e MODE="$MODE" -e STAMP="$(date +%Y%m%d-%H%M%S)" \
    -v "$HOST_DIR:/backup" "$IMAGE" bash -s <<'INNER'
set -euo pipefail
q() { psql "$1" -X -A -t -v ON_ERROR_STOP=1 -c "$2"; }

TABLES_SQL="select table_name from information_schema.tables where table_schema = 'public' and table_type = 'BASE TABLE' order by 1"
counts() {  # "table count" per line, exact counts
    local url="$1" t
    for t in $(q "$url" "$TABLES_SQL"); do
        echo "$t $(q "$url" "select count(*) from public.\"$t\"")"
    done
}

echo "== Versions"
OLD_V=$(q "$OLD_URL" "show server_version_num"); NEW_V=$(q "$NEW_URL" "show server_version_num")
CLIENT_V=$(pg_dump --version | grep -oE '[0-9]+' | head -1)
echo "old: $OLD_V  new: $NEW_V  pg_dump: $CLIENT_V"
if (( OLD_V / 10000 > CLIENT_V )); then echo "The old server is newer than pg_dump: run with PG_IMAGE=postgres:$((OLD_V / 10000))" >&2; exit 1; fi
if (( NEW_V < OLD_V / 10000 * 10000 )); then echo "The new server is older than the old one: create the project on the same or a newer Postgres" >&2; exit 1; fi

echo "== Old database"
q "$OLD_URL" "select 'revision: ' || version_num from public.alembic_version" || echo "(no alembic_version)"
counts "$OLD_URL" > /tmp/old.txt
echo "$(wc -l < /tmp/old.txt) tables, $(awk '{s += $2} END {print s}' /tmp/old.txt) rows"

echo "== New database"
NEW_TABLES=$(q "$NEW_URL" "select count(*) from information_schema.tables where table_schema = 'public'")
echo "$NEW_TABLES tables in public"
if (( NEW_TABLES > 0 )); then echo "The new database already has tables in public: refusing to copy over them" >&2; exit 1; fi

[[ "$MODE" == "copy" ]] || { echo "== check ok: run with copy, after stopping mirror-hub and mirror-api"; exit 0; }

DUMP="/backup/mirror-$STAMP.dump"
echo "== Dump -> $(basename "$DUMP")"
pg_dump "$OLD_URL" --schema=public --no-owner --no-privileges --format=custom --file="$DUMP"
ls -l "$DUMP"

echo "== Restore (one transaction: an error leaves the new database empty)"
# The public schema already exists in the new project: leave its own entries out of the restore
pg_restore -l "$DUMP" | grep -v -E ' SCHEMA - public | COMMENT - SCHEMA public ' > /tmp/restore.list
pg_restore --dbname="$NEW_URL" --no-owner --no-privileges --single-transaction --exit-on-error \
    --use-list=/tmp/restore.list "$DUMP"

echo "== Rows, old vs new"
counts "$NEW_URL" > /tmp/new.txt
if diff /tmp/old.txt /tmp/new.txt > /tmp/diff.txt; then
    sed 's/^/  /' /tmp/new.txt
    q "$NEW_URL" "select 'revision: ' || version_num from public.alembic_version"
    echo "== copy ok: $(wc -l < /tmp/new.txt) tables with the same rows. Now switch DATABASE_URL in mirror-hub and mirror-api."
else
    echo "Row counts differ (< old, > new). Something wrote to the old database during the copy, or the restore missed data:" >&2
    cat /tmp/diff.txt >&2
    exit 1
fi
INNER
