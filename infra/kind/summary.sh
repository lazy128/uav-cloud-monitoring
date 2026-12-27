#!/usr/bin/env bash
set -euo pipefail
cd "${1:?pass the evidence directory}"
echo "## UAV staging · ${GITHUB_SHA:0:7}"
echo 'GitHub-hosted runner · ephemeral kind cluster · internal services'
echo
echo '### Kubernetes nodes and application pods'
echo '~~~text'
grep -E '^(NAME|uav-stage-)' nodes.log
echo
grep -E '^(NAME|backend-|frontend-|dependencies-)' deploy.log
echo '~~~'
echo '### Worker maintenance'
echo '~~~text'
grep -E '^(Before maintenance|After |backend +|frontend +|node/|HTTP 200)' drain.log
echo '~~~'
echo '### Rollback and end-to-end checks'
echo '~~~text'
grep -E '^(Healthy|Rollback|HTTP|MinIO|NAME|backend |frontend )' rollback.log
echo '~~~'
