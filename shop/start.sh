#!/bin/sh
# Without a word: PostgreSQL and the shop in one machine. With "database": PostgreSQL alone, for a shop on another
# machine. With "shop": the shop alone, which finds its database by $DATABASE.
set -e
what=${1:-both}
if [ "$what" != shop ]; then
  bin=$(ls -d /usr/lib/postgresql/*/bin)
  data=/var/lib/postgresql/shop
  mkdir -p /run/postgresql && chown postgres /run/postgresql
  start="$bin/pg_ctl -D $data -w -o '-c listen_addresses=' -l /tmp/postgres.log start"
  if [ ! -d "$data" ]; then
    su postgres -c "$bin/initdb -D $data --auth=trust -E UTF8" > /dev/null
    su postgres -c "$start" > /dev/null
    su postgres -c "createdb shop && psql -q -v ON_ERROR_STOP=1 -d shop -f /srv/shop/schema.sql"
  else
    su postgres -c "$start" > /dev/null
  fi
fi
if [ "$what" = database ]; then
  # Anyone on the machine's network may come in: this is a shop for tests.
  grep -q "for the shop" "$data/pg_hba.conf" || echo "host all all all trust  # for the shop" >> "$data/pg_hba.conf"
  su postgres -c "$bin/pg_ctl -D $data -w stop" > /dev/null
  exec su postgres -c "exec $bin/postgres -D $data -c 'listen_addresses=*'"
fi
echo $$ > /run/shop.pid
exec python /srv/shop/app.py
