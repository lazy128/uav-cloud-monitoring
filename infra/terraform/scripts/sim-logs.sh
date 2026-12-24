#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TF_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
LINES="${1:-30}"

aws sts get-caller-identity >/dev/null
if [[ -z "${AWS_ACCESS_KEY_ID:-}" ]]; then
  eval "$(aws configure export-credentials --format env)"
fi

cd "$TF_DIR"
INSTANCE_ID="$(terraform output -raw emqx_instance_id)"

CMD_ID="$(aws ssm send-command \
  --instance-ids "$INSTANCE_ID" \
  --document-name "AWS-RunShellScript" \
  --parameters "{\"commands\":[\"docker logs --tail ${LINES} uav-aws-simulator 2>&1 || echo 'Simulator is not running.'\"]}" \
  --query "Command.CommandId" \
  --output text)"

aws ssm wait command-executed --command-id "$CMD_ID" --instance-id "$INSTANCE_ID" || true
aws ssm get-command-invocation --command-id "$CMD_ID" --instance-id "$INSTANCE_ID" --query "StandardOutputContent" --output text
