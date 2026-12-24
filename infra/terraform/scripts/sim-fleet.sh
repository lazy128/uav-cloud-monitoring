#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NUM_UAVS="${NUM_UAVS:-5}"
INTERVAL="${INTERVAL:-1.0}"

exec "${SCRIPT_DIR}/_run-simulator.sh" \
  --mode fleet \
  --num-uavs "$NUM_UAVS" \
  --interval "$INTERVAL" \
  "$@"
