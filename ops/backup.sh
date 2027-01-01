#!/usr/bin/env bash
# Write atomically outside the checkout. Never restore into a running app DB.
set -euo pipefail
umask 077
directory=${BACKUP_DIR:-"$HOME/uav-backups"}
mkdir -p "$directory"
dump=$(mktemp "$directory/telemetry-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX")
trap 'rm -f -- "$dump"' EXIT
docker compose exec -T timescaledb pg_dump -U uav -d telemetry -Fc > "$dump"
docker compose exec -T timescaledb pg_restore --list < "$dump" >/dev/null
mv "$dump" "$dump.dump"
sha256sum "$dump.dump" > "$dump.dump.sha256"
printf '%s\n' "$dump.dump"
