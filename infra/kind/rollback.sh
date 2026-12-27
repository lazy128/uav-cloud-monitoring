#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
tag=${1:?expected deployment tag}
before=$(k get deploy backend -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')
echo "Healthy backend revision $before. Testing a failing readiness probe."
if bash deploy.sh "$tag" --test-rejection; then
  echo 'The bad release unexpectedly passed' >&2
  exit 1
fi
after=$(k get deploy backend -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')
(( after >= before + 2 ))
test "$(k get deploy backend -o jsonpath='{.spec.template.spec.containers[0].readinessProbe.httpGet.path}')" = /health/ready
test "$(k get deploy backend -o jsonpath='{.spec.template.spec.containers[0].image}')" = "uav-backend:$tag"
wait_app backend
wait_app frontend
echo "Rollback verified: revision $before restored as $after"
k get deploy
smoke
