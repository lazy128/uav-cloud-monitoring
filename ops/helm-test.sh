#!/usr/bin/env bash
# Run from the root with Helm 3, kind, Docker, kubectl and openssl.
set -euo pipefail
helm lint infra/helm/uav
helm template fleet infra/helm/uav --set hpa.enabled=true,database=true,scopedRoles=true >/dev/null
dir=$(mktemp -d)
export KUBECONFIG="$dir/config"
cluster="uav-helm-$(openssl rand -hex 4)"
trap 'kind delete cluster --name "$cluster"' EXIT
kind create cluster --name "$cluster" --config infra/kind/cluster.yaml --wait 150s \
  --image kindest/node:v1.34.0@sha256:7416a61b42b1662ca6ca89f02028ac133a309a2a30ba309614e8ec94d976dc5a
test "$(kubectl config current-context)" = "kind-$cluster"
kubectl wait --for=condition=Ready nodes --all --timeout=120s
kubectl get nodes
# Docker Desktop may only hold the amd64 layers of a multi-platform index.
for node in "$cluster-worker" "$cluster-worker2"; do
  docker save --platform linux/amd64 uav-helm-backend:check uav-helm-frontend:check redis:7-alpine eclipse-mosquitto:2.0 alpine/minio:RELEASE.2025-10-15T17-29-55Z |
    docker exec -i "$node" ctr -n k8s.io images import --platform linux/amd64 -
done
kubectl create namespace rehearsal
k() { kubectl -n rehearsal "$@"; }
for key in storage redis operator pilot archivist; do
  printf '%s=%s\n' "$key" "$(openssl rand -hex 32)"
done | k create secret generic runtime --from-env-file=/dev/stdin
# Take the dependencies only. Helm owns both application services.
awk '/^---/{doc++} doc<2' infra/kind/services.yaml | k apply -f -
k rollout status deployment/dependencies --timeout=150s
helm upgrade --install fleet infra/helm/uav -n rehearsal --set scopedRoles=true --wait --timeout 3m
k get deploy,pods,pdb -o wide
k exec -i deployment/backend -- python - < infra/kind/smoke.py
helm upgrade fleet infra/helm/uav -n rehearsal --set scopedRoles=true,replicas=1 --wait --timeout 2m
helm rollback fleet 1 -n rehearsal --wait --timeout 2m
test "$(k get deploy backend -o jsonpath='{.status.readyReplicas}')" = 2
helm history fleet -n rehearsal
k exec -i deployment/backend -- python - < infra/kind/smoke.py
