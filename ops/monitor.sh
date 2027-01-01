#!/usr/bin/env bash
# Run in its own foreground terminal. Stop this lab before stopping base Compose.
set -euo pipefail
ops() { docker compose -f ops/compose.yaml "$@"; }
ops up -d
trap 'ops stop' EXIT
curl --retry 16 --retry-all-errors --retry-delay 2 -fsS http://127.0.0.1:13100/ready
python3 ops/logs.py --follow
