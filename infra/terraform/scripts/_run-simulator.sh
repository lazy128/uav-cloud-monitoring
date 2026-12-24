#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TF_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

for cmd in aws terraform python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: Missing required command: $cmd" >&2
    exit 1
  fi
done

aws sts get-caller-identity >/dev/null
if [[ -z "${AWS_ACCESS_KEY_ID:-}" ]]; then
  eval "$(aws configure export-credentials --format env)"
fi

cd "$TF_DIR"
INSTANCE_ID="$(terraform output -raw emqx_instance_id)"

# Wait briefly if SSM agent is still coming online right after EC2 creation
for i in $(seq 1 18); do
  PING_STATUS="$(aws ssm describe-instance-information \
    --filters "Key=InstanceIds,Values=${INSTANCE_ID}" \
    --query "InstanceInformationList[0].PingStatus" \
    --output text 2>/dev/null || true)"
  if [[ "$PING_STATUS" == "Online" ]]; then
    break
  fi
  echo "Waiting for EC2 SSM Agent (${INSTANCE_ID}) to come Online (${i}/18)..."
  sleep 5
done

if [[ "${PING_STATUS:-}" != "Online" ]]; then
  echo "ERROR: EC2 instance ${INSTANCE_ID} is not Online in AWS SSM." >&2
  exit 1
fi

REMOTE_ARGS="$*"
REMOTE_CMD=$(cat <<EOF
set -euo pipefail
for i in \$(seq 1 24); do
  if [ -f /opt/emqx/simulator.env ] && docker inspect -f '{{.State.Running}}' uav-emqx 2>/dev/null | grep -q true; then
    break
  fi
  sleep 5
done
source /opt/emqx/simulator.env
aws ecr get-login-password --region "\$AWS_REGION" | docker login --username AWS --password-stdin "\${SIM_IMAGE_URI%/*}" >/dev/null
docker pull -q "\$SIM_IMAGE_URI" >/dev/null
docker rm -f uav-aws-simulator >/dev/null 2>&1 || true
docker run -d --name uav-aws-simulator --network host --restart unless-stopped \
  "\$SIM_IMAGE_URI" \
  python3 main.py --host 127.0.0.1 --port 8883 --tls --password "\$MQTT_UAV_PASSWORD" ${REMOTE_ARGS} >/dev/null
sleep 3
docker logs --tail 15 uav-aws-simulator
EOF
)

PARAMS_JSON="$(python3 -c 'import json,sys; print(json.dumps({"commands": [sys.argv[1]]}))' "$REMOTE_CMD")"

echo "Starting on-cloud simulator on EC2 (${INSTANCE_ID}) via AWS SSM | args: ${REMOTE_ARGS}"
CMD_ID="$(aws ssm send-command \
  --instance-ids "$INSTANCE_ID" \
  --document-name "AWS-RunShellScript" \
  --parameters "$PARAMS_JSON" \
  --query "Command.CommandId" \
  --output text)"

aws ssm wait command-executed --command-id "$CMD_ID" --instance-id "$INSTANCE_ID" || true
STATUS="$(aws ssm get-command-invocation --command-id "$CMD_ID" --instance-id "$INSTANCE_ID" --query "Status" --output text)"
aws ssm get-command-invocation --command-id "$CMD_ID" --instance-id "$INSTANCE_ID" --query "StandardOutputContent" --output text
if [[ "$STATUS" != "Success" ]]; then
  aws ssm get-command-invocation --command-id "$CMD_ID" --instance-id "$INSTANCE_ID" --query "StandardErrorContent" --output text >&2
  exit 1
fi
