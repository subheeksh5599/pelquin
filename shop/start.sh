#!/bin/sh
# PostgreSQL and the shop in one machine.
set -e
bin=$(ls -d /usr/lib/postgresql/*/bin)
data=/var/lib/postgresql/shop
mkdir -p /run/postgresql && chown postgres /run/postgresql
if [ ! -d "$data" ]; then
  su postgres -c "$bin/initdb -D $data --auth=trust -E UTF8" > /dev/null
  su postgres -c "$bin/pg_ctl -D $data -w -o '-c listen_addresses=' -l /tmp/postgres.log start" > /dev/null
  su postgres -c "createdb shop && psql -q -v ON_ERROR_STOP=1 -d shop -f /srv/shop/schema.sql"
else
  su postgres -c "$bin/pg_ctl -D $data -w -o '-c listen_addresses=' -l /tmp/postgres.log start" > /dev/null
fi
echo $$ > /run/shop.pid
exec python /srv/shop/app.py
