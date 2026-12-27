#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
tag=${1:?supply the Git SHA of the loaded images}
[[ $tag =~ ^[a-z0-9][a-z0-9.-]{0,63}$ ]] || exit 2

# Record the exact previous pair so a failed promotion can restore both.
declare -A prior
for app in backend frontend; do
  prior[$app]=$(k get deploy "$app" --ignore-not-found -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')
done
rollback() {
  trap - EXIT
  set +e
  echo "Promotion failed. Restoring previous revisions where available."
  for app in backend frontend; do
    if [[ -n ${prior[$app]} ]]; then
      k rollout undo deployment/"$app" --to-revision="${prior[$app]}"
      wait_app "$app"
    fi
  done
  exit 1
}
trap 'if (( $? != 0 )); then rollback; fi' EXIT
for app in backend frontend; do
  if [[ ${2:-} == --test-rejection && $app == backend ]]; then
    sed -e "s/:REVISION$/:$tag/" -e "s|/health/ready|/invalid-readiness-drill|" "$app.yaml" | k apply -f -
    k rollout status deploy/backend --timeout=25s
  else
    sed "s/:REVISION$/:$tag/" "$app.yaml" | k apply -f -
    wait_app "$app"
  fi
  actual=$(k get deployment "$app" -o jsonpath='{.spec.template.spec.containers[0].image}')
  test "$actual" = "uav-$app:$tag"
  echo "Deployed $actual"
done
snapshot
smoke
trap - EXIT
