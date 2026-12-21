#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
dir=$(mktemp -d)
printf '%s\n' "$dir" > /tmp/sib-module7-lab-dir
initdb -D "$dir/data" -A trust --no-locale -E UTF8 >/dev/null
pg_ctl -D "$dir/data" -l "$dir/postgres.log" -o "-c listen_addresses= -k $dir -p 55479" -w start >/dev/null
export PGHOST="$dir" PGPORT=55479 PGDATABASE=sibcoding_module7
createdb "$PGDATABASE"
psql -X -f migrate.sql
export SIBCODING_DATABASE_URL="dbname=$PGDATABASE host=$PGHOST port=$PGPORT"
export API_ADMIN_KEY="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export API_READ_KEY="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
umask 077
printf '%s\n' "$API_ADMIN_KEY" > "$dir/admin-key"
printf '%s\n' "$API_READ_KEY" > "$dir/read-key"
.venv/bin/python docs/module7/automation/check_module7.py
printf 'Local lab credentials stored in %s (not tracked).\n' "$dir"
exec .venv/bin/python api.py
