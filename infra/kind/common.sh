set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
: "${KUBECONFIG:?missing dedicated staging kubeconfig}"
test "$(kubectl config current-context)" = kind-uav-stage
k() { kubectl --context kind-uav-stage --namespace uav-stage "$@"; }
wait_app() {
  k rollout status deployment/"$1" --timeout=150s
}
smoke() {
  local pod
  pod=$(k get pods -l app=backend -o json | python3 -c '
import json, sys
print(next(p["metadata"]["name"] for p in json.load(sys.stdin)["items"]
           if not p["metadata"].get("deletionTimestamp") and
           any(c["type"]=="Ready" and c["status"]=="True" for c in p["status"]["conditions"])))')
  k exec -i "$pod" -- python - < smoke.py
}
snapshot() {
  k get pods -o custom-columns=NAME:.metadata.name,READY:.status.containerStatuses[*].ready,NODE:.spec.nodeName,PHASE:.status.phase
}
