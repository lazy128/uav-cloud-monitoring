#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
placement() {
  k get pods -l tier=application -o json | python3 placement.py "$1"
}
rebalance() {
for app in backend frontend; do
  nodes=$(k get pods -l app="$app" --field-selector=status.phase=Running -o jsonpath='{range .items[*]}{.spec.nodeName}{"\n"}{end}' | sort -u | wc -l)
  if [ "$nodes" -eq 2 ]; then continue; fi
  pod=$(k get pods -l app="$app" --field-selector=status.phase=Running -o json | python3 -c '
import json,sys
print(next(p["metadata"]["name"] for p in json.load(sys.stdin)["items"]
           if not p["metadata"].get("deletionTimestamp")))')
  echo "{\"apiVersion\":\"policy/v1\",\"kind\":\"Eviction\",\"metadata\":{\"name\":\"$pod\",\"namespace\":\"uav-stage\"}}" |
    k create --raw "/api/v1/namespaces/uav-stage/pods/$pod/eviction" -f - >/dev/null
  k wait --for=delete pod/"$pod" --timeout=60s
  wait_app "$app"
done
}
node=uav-stage-worker
test "$(k get node "$node" -o jsonpath='{.metadata.labels.uav-role}')" = app
test -z "$(k get node "$node" -o jsonpath='{.metadata.labels.uav-data}')"
rebalance
echo "Before maintenance"
placement 2
k get pdb
trap 'k uncordon "$node"' EXIT
k drain "$node" --ignore-daemonsets --timeout=100s
for app in backend frontend; do wait_app "$app"; done
echo "After drain"
placement 1
snapshot
smoke
k uncordon "$node"
trap - EXIT
# Uncordon permits scheduling but does not redistribute existing pods.
# Evict one of each duplicate pair, respecting its disruption budget.
rebalance
echo "After rebalancing"
placement 2
smoke
