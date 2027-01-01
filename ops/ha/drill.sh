#!/usr/bin/env bash
# Only touches fresh, randomly named, internal containers. No shared volumes.
set -euo pipefail
cd "$(dirname "$0")"
export LAB_SECRET=$(openssl rand -hex 24)
id="uav-disposable-$(openssl rand -hex 8)"
lab() { docker compose -p "$id" -f compose.yaml "$@"; }
sql() { lab exec -T "$1" psql -v ON_ERROR_STOP=1 -U postgres -Atc "$2"; }
trap 'lab down -v --timeout 5 >/dev/null' EXIT
lab up -d primary router
for i in {1..40}; do
  if lab exec -T primary pg_isready -U postgres -h 127.0.0.1 >/dev/null; then break; fi
  sleep 1
done
sql primary "CREATE ROLE replica WITH REPLICATION LOGIN PASSWORD '$LAB_SECRET'"
lab exec -T primary sh -ec 'echo "host replication replica all scram-sha-256" >> "$PGDATA/pg_hba.conf"'
sql primary 'SELECT pg_reload_conf()'
lab up -d standby
for i in {1..45}; do
  if [[ "$(sql primary "SELECT count(*) FROM pg_stat_replication WHERE state='streaming'")" = 1 ]]; then break; fi
  sleep 1
done
test "$(sql primary "SELECT count(*) FROM pg_stat_replication WHERE state='streaming'")" = 1
sql primary "CREATE TABLE drill(id int primary key); INSERT INTO drill VALUES (42)"
for i in {1..15}; do
  if [[ "$(sql standby 'SELECT id FROM drill' 2>/dev/null || true)" = 42 ]]; then break; fi
  sleep 1
done
test "$(sql standby 'SELECT id FROM drill')" = 42
lab stop primary
sql standby 'SELECT pg_promote(true,30)'
test "$(sql standby 'SELECT pg_is_in_recovery()')" = f
sql standby 'INSERT INTO drill VALUES (43); SELECT id FROM drill ORDER BY id'
echo 'PostgreSQL replication, fenced primary, standby promotion and write verified'
for i in {1..25}; do
  status=$(lab exec -T broker1 emqx ctl cluster status 2>/dev/null || true)
  if [[ "$status" == *"broker2.lab"* && "$status" == *"broker1.lab"* && "$status" == *"stopped_nodes => []"* ]]; then break; fi
  sleep 2
done
echo "$status"
[[ "$status" == *"broker2.lab"* && "$status" == *"broker1.lab"* && "$status" == *"stopped_nodes => []"* ]]
lab run --rm --no-deps probe broker2 broker1
lab run --rm --no-deps probe broker2 router
lab stop broker1
sleep 5
lab run --rm --no-deps probe broker2 router
echo 'MQTT service reachable through the same endpoint after stopping broker1'
