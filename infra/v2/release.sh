#!/usr/bin/env bash
set -euo pipefail
: "${PROJECT:?}" "${SITE_BUCKET:?}" "${DISTRIBUTION:?}" "${REGISTRY:?}" "${GITHUB_SHA:?}"
repo="$PROJECT-backend"
image="$REGISTRY/$repo:$GITHUB_SHA"
cluster="$PROJECT-cluster"
if ! aws ecr describe-images --repository-name "$repo" --image-ids "imageTag=$GITHUB_SHA" >/dev/null 2>&1; then
  docker tag uav-release "$image"
  docker push "$image"
fi
for component in worker api; do
  service="uav-backend-$component"
  current() {
    aws ecs describe-services --cluster "$cluster" --services "$service" --query 'services[0].taskDefinition' --output text
  }
  aws ecs describe-task-definition --task-definition "$(current)" --query taskDefinition |
    jq --arg image "$image" 'del(.taskDefinitionArn,.revision,.status,.requiresAttributes,.compatibilities,.registeredAt,.registeredBy,.deregisteredAt) | .containerDefinitions[0].image=$image' > "$RUNNER_TEMP/task.json"
  revision=$(aws ecs register-task-definition --cli-input-json "file://$RUNNER_TEMP/task.json" --query taskDefinition.taskDefinitionArn --output text)
  aws ecs update-service --cluster "$cluster" --service "$service" --task-definition "$revision" >/dev/null
  aws ecs wait services-stable --cluster "$cluster" --services "$service"
  # A circuit-breaker rollback may itself end in a stable service.
  test "$(current)" = "$revision"
done
aws s3 sync apps/frontend/dist/ "s3://$SITE_BUCKET/" --exclude index.html
aws s3 cp apps/frontend/dist/index.html "s3://$SITE_BUCKET/index.html" --cache-control no-cache
aws cloudfront create-invalidation --distribution-id "$DISTRIBUTION" --paths '/*' >/dev/null
