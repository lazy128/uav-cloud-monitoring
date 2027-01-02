#!/usr/bin/env bash
# Initial deployment only, in a NEW isolated state. Terraform prompts at both applies.
set -euo pipefail
: "${PROJECT:?}" "${EXPECTED_ACCOUNT:?}" "${STATE_BUCKET:?}"
[[ "$PROJECT" =~ ^[a-z][a-z0-9-]{1,18}[a-z0-9]$ ]]
export AWS_REGION=ap-southeast-2 AWS_DEFAULT_REGION=ap-southeast-2
test -t 0 || { echo 'Run interactively to review each Terraform plan'; exit 1; }
bash ops/aws-preflight.sh
root=$PWD
tag=$(git rev-parse HEAD)
test -z "$(git status --porcelain -- apps infra/v2 ops)" || { echo 'Commit the exact build inputs first'; exit 1; }
dir=$(mktemp -d)
umask 077
git archive "$tag" infra/v2 | tar -x -C "$dir"
cd "$dir/infra/v2"
unset TF_DATA_DIR TF_WORKSPACE TF_CLI_ARGS TF_CLI_ARGS_apply
export TF_VAR_project_name="$PROJECT" TF_VAR_image_tag="$tag"
if [[ "${PRIVATE_ORIGIN:-false}" == true ]]; then
  unset TF_VAR_zone_id
  printf 'zone_id = null\n' > origin.auto.tfvars
else
  export TF_VAR_zone_id="${ZONE_ID:?}"
fi
cat > backend.tf <<'HCL'
terraform {
  backend "s3" {
    region = "ap-southeast-2"
    encrypt = true
    use_lockfile = true
  }
}
HCL
echo "Working directory: $PWD. State key: uav/v2/$PROJECT/terraform.tfstate"
terraform init -lockfile=readonly -backend-config="bucket=$STATE_BUCKET" -backend-config="key=uav/v2/$PROJECT/terraform.tfstate"
state=$(aws s3api list-objects-v2 --expected-bucket-owner "$EXPECTED_ACCOUNT" --bucket "$STATE_BUCKET" --prefix "uav/v2/$PROJECT/terraform.tfstate" --query KeyCount --output text --no-paginate)
if [[ "$state" != 0 ]]; then
  existing=$(terraform state list)
  test -z "$existing" || { echo 'Refusing to bootstrap over existing resources'; exit 1; }
fi
terraform validate
terraform apply -target=aws_ecr_repository.backend -target=aws_ecr_repository.simulator
registry="$EXPECTED_ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com"
export DOCKER_CONFIG="$dir/docker"
mkdir "$DOCKER_CONFIG"
trap 'docker logout "$registry" >/dev/null 2>&1 || true' EXIT
aws ecr get-login-password | docker login --username AWS --password-stdin "$registry"
for name in backend simulator; do
  repo=$(terraform console <<< "aws_ecr_repository.$name.repository_url" | tr -d '"')
  [[ "$repo" == "$registry/"* ]]
  docker build --platform linux/amd64 -t "$repo:$tag" "$root/apps/$name"
  docker push "$repo:$tag"
done
terraform apply
bucket=$(terraform output -raw frontend_bucket_name)
export DISTRIBUTION=$(terraform output -raw cloudfront_distribution_id)
terraform output -json release_variables
cd "$root"
(cd apps/frontend && npm ci && npm run build)
aws s3 sync apps/frontend/dist/ "s3://$bucket/" --exclude index.html
aws s3 cp apps/frontend/dist/index.html "s3://$bucket/index.html" --cache-control no-cache
bash ops/aws-verify.sh
