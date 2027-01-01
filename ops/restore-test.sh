#!/usr/bin/env bash
set -euo pipefail
dump=${1:?path to a trusted archive from backup.sh}
expected=$(cut -d' ' -f1 < "$dump.sha256")
test "$expected" = "$(sha256sum "$dump" | cut -d' ' -f1)"
db=$(docker run --rm -d --network none -e POSTGRES_PASSWORD="$(openssl rand -hex 24)" -e POSTGRES_USER=uav -e POSTGRES_DB=telemetry timescale/timescaledb:2.17.2-pg16)
trap 'docker stop -t 5 "$db" >/dev/null' EXIT
sql() { docker exec "$db" psql -v ON_ERROR_STOP=1 -U uav -d telemetry -Atc "$1"; }
for i in {1..45}; do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U uav -d telemetry >/dev/null; then break; fi
  sleep 1
done
sql 'CREATE EXTENSION IF NOT EXISTS timescaledb; SELECT timescaledb_pre_restore();'
docker exec -i "$db" pg_restore --exit-on-error --no-owner --no-acl -U uav -d telemetry < "$dump"
sql 'SELECT timescaledb_post_restore();'
sql 'SELECT count(*), count(distinct uav_id),max(time) FROM uav_telemetry;'
test "$(sql 'SELECT count(*) FROM uav_telemetry')" -gt 0
test "$(sql "SELECT count(*) FROM timescaledb_information.hypertables WHERE hypertable_name='uav_telemetry'")" = 1
echo 'Isolated restore verified'
