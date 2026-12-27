#!/usr/bin/env bash
set -euo pipefail
: "${KUBECONFIG:?use a fresh kubeconfig path}"
[[ ! -e "$KUBECONFIG" ]] || { echo 'Refusing to replace an existing kubeconfig'; exit 1; }
cd "$(dirname "$0")"
kind create cluster --name uav-stage --config cluster.yaml --wait 150s \
  --image kindest/node:v1.34.0@sha256:7416a61b42b1662ca6ca89f02028ac133a309a2a30ba309614e8ec94d976dc5a
kubectl --context kind-uav-stage wait --for=condition=Ready nodes --all --timeout=120s
kubectl --context kind-uav-stage get nodes
