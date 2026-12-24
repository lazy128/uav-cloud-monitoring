#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TF_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

aws sts get-caller-identity >/dev/null
if [[ -z "${AWS_ACCESS_KEY_ID:-}" ]]; then
  eval "$(aws configure export-credentials --format env)"
fi

cd "$TF_DIR"
echo "Destroying all Terraform-managed AWS resources..."
terraform destroy -var="simulator_allowed_cidrs=[]" -auto-approve
echo "All resources destroyed cleanly."
