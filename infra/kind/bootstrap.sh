#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
k create namespace uav-stage --dry-run=client -o yaml | k apply -f -
if ! k get secret runtime >/dev/null 2>&1; then
  for key in storage redis operator; do
    printf '%s=%s\n' "$key" "$(openssl rand -hex 32)"
  done | k create secret generic runtime --from-env-file=/dev/stdin
fi
k apply -f services.yaml
wait_app dependencies
