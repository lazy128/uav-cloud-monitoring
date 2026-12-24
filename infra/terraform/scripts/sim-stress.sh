#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NUM_UAVS="${NUM_UAVS:-150}"
INTERVAL="${INTERVAL:-0.1}"

exec "${SCRIPT_DIR}/_run-simulator.sh" \
  --mode stress \
  --num-uavs "$NUM_UAVS" \
  --interval "$INTERVAL" \
  "$@"
