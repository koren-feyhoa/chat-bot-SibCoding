#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
dir=$(mktemp -d)
printf '%s\n' "$dir" > /tmp/sib-module7-messenger-dir
initdb -D "$dir/data" -A trust --no-locale -E UTF8 >/dev/null
pg_ctl -D "$dir/data" -l "$dir/postgres.log" -o "-c listen_addresses= -k $dir -p 55480" -w start >/dev/null
trap 'pg_ctl -D "$dir/data" -m fast -w stop >/dev/null' EXIT
export PGHOST="$dir" PGPORT=55480 PGDATABASE=sibcoding_module7
createdb "$PGDATABASE"
psql -X -v ON_ERROR_STOP=1 -f migrate.sql >/dev/null
export SIBCODING_DATABASE_URL="dbname=$PGDATABASE host=$PGHOST port=$PGPORT"
export API_ADMIN_KEY="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export API_READ_KEY="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export MESSENGER_TG_KEY="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export MESSENGER_MAX_KEY="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
.venv/bin/python docs/module7/automation/check_module7.py
