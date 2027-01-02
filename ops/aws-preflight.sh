#!/usr/bin/env bash
# Only read operations. Validate the account and infrastructure prerequisites.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?12 digit account}" "${STATE_BUCKET:?state bucket}"
[[ "$EXPECTED_ACCOUNT" =~ ^[0-9]{12}$ ]]
export AWS_REGION=ap-southeast-2 AWS_DEFAULT_REGION=ap-southeast-2
test "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT"
case "${PRIVATE_ORIGIN:-false}" in
true)
  test -z "${ZONE_ID:-}" || { echo 'Set PRIVATE_ORIGIN=true or ZONE_ID, not both'; exit 1; }
  aws cloudfront list-vpc-origins --query VpcOriginList.Quantity --output text >/dev/null
  ;;
false)
  : "${ZONE_ID:?public Route 53 zone}"
  test "$(aws route53 get-hosted-zone --id "$ZONE_ID" --query HostedZone.Config.PrivateZone --output text)" = False
  zone=$(aws route53 get-hosted-zone --id "$ZONE_ID" --query HostedZone.Name --output text)
  expected=$(aws route53 get-hosted-zone --id "$ZONE_ID" --query DelegationSet.NameServers --output text | tr '\t' '\n' | sed 's/\.$//' | sort)
  actual=$(dig +short NS "$zone" | sed 's/\.$//' | sort)
  test -n "$actual" && test "$expected" = "$actual" || { echo 'Public DNS delegation mismatch'; exit 1; }
  ;;
*) echo 'PRIVATE_ORIGIN must be true or false'; exit 1 ;;
esac
s3() { aws s3api "$1" --bucket "$STATE_BUCKET" --expected-bucket-owner "$EXPECTED_ACCOUNT" --query "$2" --output text; }
test "$(s3 get-bucket-location LocationConstraint)" = ap-southeast-2
test "$(s3 get-bucket-versioning Status)" = Enabled
test "$(s3 get-public-access-block 'PublicAccessBlockConfiguration.[BlockPublicAcls,IgnorePublicAcls,BlockPublicPolicy,RestrictPublicBuckets]' | tr -d '[:space:]')" = TrueTrueTrueTrue
test "$(s3 get-bucket-encryption 'ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault.SSEAlgorithm')" != None
echo 'Account, origin mode and state bucket preflight passed'
