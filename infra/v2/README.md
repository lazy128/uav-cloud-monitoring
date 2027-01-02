# UAV v2 · AWS deployment guide

[Full-size diagram](aws-v2.svg) · [Network](modules/network/main.tf) · [WAF](modules/waf/main.tf) · [Alarms](observability.tf) · [Checks](../../.github/workflows/checks.yml) · [Release](../../.github/workflows/release.yml)

![AWS routing and service boundaries](aws-v2.png)

V2 is a personal extension of the team lab. V1 measurements live in [experiments](../../experiments/results/). The diagrams use [AWS Architecture Icons](https://aws.amazon.com/architecture/icons/). This directory is a separate Terraform root. Never point it at the v1 state.

For a smaller, domain-free deployment, see the [isolated AWS lab](../../experiments/aws-v2/) and [Console screenshots](https://lazy128.github.io/uav-cloud-notes/#lab-v2). Its CloudFront distribution serves one private S3 object. The two-origin stack supports a public HTTPS origin with Route 53 and ACM as drawn, or a private origin without a registered domain.

### Private lab origin

For a fresh lab set `zone_id = null` in the tfvars file. When using the operations scripts set `PRIVATE_ORIGIN=true` and leave ZONE_ID unset. The viewer still uses HTTPS on the default CloudFront domain. CloudFront uses a [VPC origin](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-vpc-origins.html) to reach an **internal** ALB in the application subnets on HTTP port 80. This private hop has no TLS. Keep the CloudFront prefix-list restriction and origin header check in place. The listener denies requests by default. No public DNS record or ACM certificate is created. Use this option only for synthetic data. For a disposable lab with Free Tier limits set `backup_days = 1` in the lab tfvars. Use a longer retention period for production and check plan eligibility first. Changing modes can replace the load balancer. Use separate state for separate deployments.

## What can reach what?

| Initiator | Destination | TCP | Purpose |
| --- | --- | ---: | --- |
| CloudFront origin-facing managed prefix list | Public ALB | 443 | Regional ACM certificate, origin header checked by listener |
| ALB | API task group | 8000 | API and readiness checks |
| API and workers | EC2 | 1883 | Private MQTT, plaintext within the VPC |
| API and workers | RDS | 5432 | PostgreSQL with required TLS |
| API and workers | ElastiCache | 6379 | Redis over TLS |
| API, workers and broker | IPv4 destinations | 443 | AWS APIs, registries and package downloads |

Each application connection has a matching inbound and outbound rule. The worker accepts no inbound connections. The broker has no public IP or SSH rule. Use SSM Session Manager for administration. S3 traffic follows the gateway endpoint. The app tier uses a single NAT gateway for other HTTPS egress. Data subnets have no route to the internet.

CloudFront uses S3 OAC for the private site. Only the static behavior rewrites extensionless paths to index.html. API errors retain their HTTP status. The origin header restricts access to the load balancer. FastAPI independently checks the operator bearer token for writes. Reads, including flight logs, are public in this simulated workload. Use synthetic data only. A shared token has no per-person audit trail. It stays in tab memory until cleared or reloaded. Local Compose and K3s preserve their original demo settings.

## Verify offline after provider installation

Use Terraform 1.10 or later. CI uses 1.17.3. From this directory run

```sh
terraform fmt -check -recursive
terraform init -backend=false -lockfile=readonly
terraform validate
terraform test
```

The tests mock AWS and random providers. The root test checks private workloads, the HTTPS listener, alert counts and opt-in defaults. The network test checks AZ layout and routing policy. These checks do not measure endpoint availability or performance.

## Prepare an isolated deployment

1. Use a dedicated AWS account or sandbox, a delegated public zone or the private lab mode and a private, encrypted, versioned state bucket. Use temporary credentials. The default workload region is Sydney. WAF for CloudFront runs in us-east-1.
2. Copy `backend.tf.example` to `backend.tf`. Set the bucket and a unique key for each environment. S3 locking is enabled. Keep access restricted because Terraform state contains database credentials, tokens and the origin header. Use separate working directories for dev and prod. The prod example enables Multi-AZ, deletion protection, a final snapshot and 14 days of automated backups.
3. Copy `dev.tfvars.example` to `dev.tfvars`. Set a unique project name, zone ID (null for the private lab) and immutable image tag. The DNS name is `<project>-origin.<zone>`. Use a fresh prefix to avoid conflicting DNS records.
4. Review regional pricing for NAT, public IPv4, ALB, Fargate, EC2, RDS, Redis, WAF, logs, secrets and data transfer. The optional budget uses the activated Project cost tag and an email recipient. It sends an alert at 80% and cannot stop charges. Keep both email and budget unset unless the recipient has agreed.

### First deployment

The following steps create billable resources. Review each plan. Start with only the two ECR repositories so both images exist before EC2 boots. Run from this directory with Bash, Docker and AWS CLI configured for the same account.

```sh
terraform init -reconfigure
terraform plan -var-file=dev.tfvars -target=aws_ecr_repository.backend -target=aws_ecr_repository.simulator -out=bootstrap.tfplan
terraform apply bootstrap.tfplan
export AWS_REGION=ap-southeast-2
export TAG=replace-with-the-tag-in-dev-tfvars
for component in backend simulator; do
  repo=$(terraform console -var-file=dev.tfvars <<< "aws_ecr_repository.$component.repository_url" | tr -d '"')
  registry=${repo%%/*}
  aws ecr get-login-password | docker login --username AWS --password-stdin "$registry"
  docker build --platform linux/amd64 -t "$repo:$TAG" "../../apps/$component"
  docker push "$repo:$TAG"
done
terraform plan -var-file=dev.tfvars -out=stack.tfplan
terraform apply stack.tfplan
(cd ../../apps/frontend && npm ci && npm run build)
aws s3 sync ../../apps/frontend/dist/ "s3://$(terraform output -raw frontend_bucket_name)/"
curl -fsS "$(terraform output -raw cloudfront_url)/health/ready"
```

Open the CloudFront URL. For writes, obtain the project OPERATOR_TOKEN from Secrets Manager through an authorized session and enter it in the dashboard's operator control. Do not put it in browser storage, a URL, a screenshot or Git. Redeploy tasks after rotating a secret. Broker credentials also require refreshing the broker bootstrap files.

See [operations and live gates](../../ops/README.md) for the preflight, application checks, Helm and recovery drills.

## Release and rollback

The checks workflow runs Python tests, TypeScript checks, Vitest, Vite, Docker builds, Terraform tests and advisory Checkov and Trivy scans. The scans report findings without blocking deployment. Review their output before release.

The optional IAM role requires an existing GitHub OIDC provider and trusts only the main branch of lazy128/uav-cloud-monitoring. The trust policy pins both numeric IDs in the [GitHub immutable subject](https://docs.github.com/en/actions/reference/security/oidc) in addition to the names and main ref. For a different repository confirm the exact subject first. Protect main before opting in. Set `github_provider_arn`, then configure repository variables UAV_ROLE_ARN (release_role), UAV_REGION, UAV_PROJECT, UAV_SITE_BUCKET (frontend_bucket_name) and UAV_DISTRIBUTION (cloudfront_distribution_id). Run Release v2 manually from main.

The script publishes an immutable backend tag, updates worker then API, checks the active revision after service stabilization and uploads the frontend last. ECS rolls back failed deployments independently. If promotion fails, release.py attempts to restore both affected service revisions and the previous index, then runs smoke tests. Manual intervention is still required if compensation fails or a runner is terminated. Retain known-good images before the five-image lifecycle limit. Reconcile subsequent Terraform plans with the released task definitions before applying changes. Infrastructure and simulator upgrades are separate from application releases.

## Operations

| Signal | First check | Response |
| --- | --- | --- |
| 5+ target 5xx or 1+ unhealthy target | Target health, readiness and API logs | Check Redis, PostgreSQL, current revision and port 8000 before reverting |
| ECS CPU or memory at 80% | Running vs desired tasks, service events | Compare queue pressure to scale-out and task limits |
| RDS CPU at 80% or 60 connections | Pool size, slow writes and active tasks | Check saturation before increasing workers |
| WAF counts | CloudWatch logs in us-east-1 | Compare legitimate polling to the 3,000 request per IP threshold over five minutes. Review managed rule matches before enabling enforcement |

The eight regional alarms use two of three one-minute periods. Missing samples are treated as non-breaching. Confirm the SNS subscription to receive notifications. WAF starts in Count mode, with cookie, Authorization and query strings redacted from WAF logs. The single broker, NAT, DB and Redis node remain failure points even with two AZs.

## Evidence and cleanup

Capture the VPC resource map, security group rules, HTTPS listener, CloudFront origins, WAF mode, blanked secret metadata, ECS task networking, CloudWatch alarms and SNS topic. Omit credentials, account identifiers, distribution URLs, public addresses and personal data. Label the region and observed state. Keep v1 and v2 evidence separate.

Export any required logs. Verify the AWS identity, state key, project prefix and the exact contents of both buckets and repositories before emptying dedicated lab data, including S3 object versions and delete markers. Nonempty buckets and repositories resist removal. Review `terraform plan -destroy -var-file=dev.tfvars` and run `terraform destroy -var-file=dev.tfvars` only for that disposable environment. Check Terraform state and AWS inventories for remaining NAT gateways, EIPs, load balancers, distributions, databases and log groups. Secrets have a seven-day recovery window. The disposable single-AZ profile skips the final snapshot. Keep independent backups. With database_ha enabled the database has deletion protection and requests a final snapshot.
