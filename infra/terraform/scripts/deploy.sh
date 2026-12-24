#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TF_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
ROOT_DIR="$(cd "${TF_DIR}/../.." && pwd)"
AWS_REGION="${AWS_REGION:-ap-southeast-1}"
IMAGE_TAG="${IMAGE_TAG:-v1.0.0}"

echo "=== [1/7] Checking prerequisites ==="
for cmd in aws terraform docker npm curl python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: Missing required command: $cmd" >&2
    exit 1
  fi
done
aws sts get-caller-identity >/dev/null
if [[ -z "${AWS_ACCESS_KEY_ID:-}" ]]; then
  eval "$(aws configure export-credentials --format env)"
fi

echo "=== [2/7] Initializing Terraform & creating ECR repositories ==="
cd "$TF_DIR"
terraform init -input=false
terraform apply \
  -target=aws_ecr_repository.backend \
  -target=aws_ecr_repository.simulator \
  -var="aws_region=${AWS_REGION}" \
  -var="image_tag=${IMAGE_TAG}" \
  -auto-approve

ECR_BACKEND_URL="$(terraform output -raw ecr_repository_url)"
ECR_SIM_URL="$(terraform output -raw simulator_ecr_repository_url)"
ECR_REGISTRY="${ECR_BACKEND_URL%/*}"

echo "=== [3/7] Building & pushing uav-backend & uav-simulator (${IMAGE_TAG}) to ECR ==="
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$ECR_REGISTRY"
docker build --platform linux/amd64 -t "${ECR_BACKEND_URL}:${IMAGE_TAG}" "${ROOT_DIR}/apps/backend"
docker push "${ECR_BACKEND_URL}:${IMAGE_TAG}"
docker build --platform linux/amd64 -t "${ECR_SIM_URL}:${IMAGE_TAG}" "${ROOT_DIR}/apps/simulator"
docker push "${ECR_SIM_URL}:${IMAGE_TAG}"

echo "=== [4/7] Deploying full AWS stack via Terraform ==="
terraform apply \
  -var="aws_region=${AWS_REGION}" \
  -var="image_tag=${IMAGE_TAG}" \
  -auto-approve

FE_BUCKET="$(terraform output -raw frontend_bucket_name)"
CF_ID="$(terraform output -raw cloudfront_distribution_id)"
CF_URL="$(terraform output -raw cloudfront_url)"

echo "=== [5/7] Building & syncing Frontend static bundle to S3 ==="
cd "${ROOT_DIR}/apps/frontend"
npm ci
npm run build
aws s3 sync "${ROOT_DIR}/apps/frontend/dist/" "s3://${FE_BUCKET}/" --delete

echo "=== [6/7] Invalidating CloudFront cache ==="
aws cloudfront create-invalidation --distribution-id "$CF_ID" --paths "/*" >/dev/null

echo "=== [7/7] Waiting for ${CF_URL}/health/ready ==="
READY="false"
for i in $(seq 1 24); do
  if curl -fsS --max-time 5 "${CF_URL}/health/ready" | grep -q '"status":"ready"'; then
    READY="true"
    break
  fi
  echo "Waiting for CloudFront/ALB/ECS readiness (${i}/24)..."
  sleep 10
done

echo ""
echo "============================================================"
echo "DEPLOYMENT COMPLETE"
echo "Frontend & API URL : ${CF_URL}"
echo "Health Ready       : ${READY}"
echo "EMQX EC2 Instance  : $(cd "$TF_DIR" && terraform output -raw emqx_instance_id)"
echo ""
echo "Control On-Cloud Simulator via AWS SSM:"
echo "  ./infra/terraform/scripts/sim-fleet.sh"
echo "  ./infra/terraform/scripts/sim-stress.sh"
echo "  ./infra/terraform/scripts/sim-logs.sh"
echo "  ./infra/terraform/scripts/sim-stop.sh"
echo "============================================================"
