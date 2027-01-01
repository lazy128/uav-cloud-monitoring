#!/usr/bin/env bash
# Verify a provisioned environment, with no credential printing.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?}" "${DISTRIBUTION:?}" "${PROJECT:?}"
export AWS_REGION=ap-southeast-2 AWS_DEFAULT_REGION=ap-southeast-2
test "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT"
dist() { aws cloudfront get-distribution --id "$DISTRIBUTION" --query "Distribution.$1" --output text; }
test "$(dist Status)" = Deployed
domain=$(dist DomainName)
origin=$(dist "DistributionConfig.Origins.Items[?Id=='s3-frontend'].DomainName | [0]")
[[ "$origin" == *.s3.*amazonaws.com ]]
test "$(curl -sS -o /dev/null --max-time 15 -w '%{http_code}' "https://$origin/index.html")" = 403
tg=$(aws elbv2 describe-target-groups --names "$PROJECT-tg" --query 'TargetGroups[0].TargetGroupArn' --output text)
healthy=$(aws elbv2 describe-target-health --target-group-arn "$tg" --query "length(TargetHealthDescriptions[?TargetHealth.State=='healthy'])" --output text)
test "$healthy" -gt 0
aws ecs wait services-stable --cluster "$PROJECT-cluster" --services uav-backend-api uav-backend-worker
python3 ops/smoke.py "https://$domain"
echo "Unsigned object denied. Healthy ALB targets: $healthy"
