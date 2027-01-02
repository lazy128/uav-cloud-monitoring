# UAV operations lab

This extends the original Cloud Computing assignment in the same repository. Run from the repo root in WSL Bash. See [observed results](evidence/README.md) for the limits of each test.

## 1 · AWS v2

The earlier ECS benchmark and the small CloudFront/S3 lab tested different paths. The [Sydney deployment](evidence/README.md#aws-live-lab) verified the private-origin path and a manual GitHub Actions release. Use an authorized sandbox only. See [Terraform setup](../infra/v2/README.md) for region, zone, ECR, budget and teardown requirements.

Set EXPECTED_ACCOUNT, PROJECT, ZONE_ID, STATE_BUCKET and AWS_PROFILE in the current shell. Use a delegated Route 53 public zone or unset ZONE_ID and export PRIVATE_ORIGIN=true for an internal ALB via CloudFront VPC origins. Both modes use a private, encrypted, versioned S3 state bucket in Sydney. Keep temporary credentials out of the checkout. Use a unique project prefix. In DNS mode check public delegation with dig. The bootstrap script uses dev capacity and a dedicated state key. Review each plan and both prompts. No public DNS or cloud resources are needed for the local exercises.

~~~bash
bash ops/aws-preflight.sh
# Billable first deployment only, from committed sources with AWS CLI, Docker, Terraform and npm.
bash ops/aws-bootstrap.sh
# For later checks, set BOOTSTRAP_DIR to the printed Terraform directory first
export DISTRIBUTION=$(terraform -chdir="$BOOTSTRAP_DIR" output -raw cloudfront_distribution_id)
bash ops/aws-verify.sh
python3 ops/aws-observe.py
~~~

For the last command, read DISTRIBUTION from the initialized **bootstrap working directory** printed by the script, or set it from the release_variables output. Do not use another environment's state. The verifier checks CDN deployment, unsigned S3 denial, healthy targets, stable services, web HTML, readiness, fresh fleet, history, storage and 401. It never sends a valid flight command. The simulator uses a pinned local broker certificate on port 8883. The private application-to-broker link still uses TCP 1883.

Keep the working directory and exact inputs until cleanup. If a step fails after provisioning, inspect that same state before retrying. For cleanup follow the [teardown section](../infra/v2/README.md), including versioned objects, ECR images, snapshots, NAT and public IPv4. Multi-AZ is opt-in with deletion protection. Reconcile backup and final-snapshot settings before any destructive change.

## 2 · CD

Create the account GitHub provider and opt in with TF_VAR_github_provider_arn. Protect main and configure the five repository variables shown by terraform output release_variables. Run Check v2 on main first. The manual Release v2 workflow verifies that the push run for the exact SHA and its kind staging job passed. Set UAV_AUTO_DEPLOY=true only after the live check passes to allow push-to-main deployment after the existing kind stage. PRs cannot deploy. The runner needs a working previous deployment, including index.html.

The new workflow verifies the current main SHA, exchanges OIDC credentials, publishes the ECR tag, updates worker and API, checks the active task revisions and probes the site before and after uploading the UI. Failed promotion attempts to restore previous service revisions and the previous index. Keep old hashed assets. Non-versioned assets, database migrations and a terminated runner require separate recovery. The offline doubles cover success, a stable-but-wrong task revision and a failed post-publication check.

~~~bash
python3 ops/test_release.py
python3 ops/smoke.py http://127.0.0.1:8501 --local
~~~

## 3–4 · Alerting and logs

Start the base project first. Run bash ops/monitor.sh for a foreground session or use the individual commands below. This overlay attaches to uav-cloud-monitoring_default. Override FLEET_NETWORK when appropriate. It publishes only loopback ports. Stop the overlay before taking down the base network.

~~~bash
docker compose -f ops/compose.yaml up -d
# Wait for /metrics on the receiver before the alert exercise.
curl -fsS http://127.0.0.1:19094/metrics
python3 ops/alert-test.py
curl -fsS http://127.0.0.1:19094/
python3 ops/logs.py --follow
~~~

Open [Prometheus rules](http://localhost:19091/rules), [Alertmanager](http://localhost:19093) and [Grafana Explore](http://localhost:3001/explore). On the next Grafana startup select UAV Loki and query {app="uav",service="backend"}. The collector polls every five seconds, timestamps at ingestion, preserves source time in the body and skips common credential patterns. Use only with synthetic logs. It is a foreground lab collector, with no durable cursor or delivery guarantee. Ctrl+C stops it. AWS ECS already uses awslogs. The new query for backend-errors covers both CloudWatch groups.

The test raises a synthetic metric for 25 seconds. The real rules also detect unreachable targets, low throughput and stale telemetry. A disappeared UAV is no longer part of the oldest-age calculation once its cache expires. The local webhook keeps the latest 100 deliveries in memory. No external notification is sent.

~~~bash
docker compose -f ops/compose.yaml down
~~~

## 5–7 · Restore, write roles and load

~~~bash
dump=$(bash ops/backup.sh)
bash ops/restore-test.sh "$dump"
k6 run ops/load.js
~~~

Backup writes a restricted custom-format dump and SHA-256 checksum under ~/uav-backups in WSL. Use a protected encrypted destination for off-host retention. The test restores only into a new network-isolated TimescaleDB container, checks rows and hypertable metadata, and removes that temporary container. No automated retention schedule is implied.

For local write protection, use a private .env with REQUIRE_OPERATOR=true and three distinct randomly generated tokens of at least 32 characters, one each for OPERATOR_TOKEN, PILOT_TOKEN and ARCHIVIST_TOKEN. Apply with docker compose up -d --build backend. Keep tokens out of shell history and logs. Pilot can issue commands, archivist can archive logs, operator can do both. Public reads remain for simulated data. AWS provisions distinct role secrets. This is a role-token boundary, without user accounts or individual revocation.

k6 drives 5 iterations/s for 60 s, two HTTP reads per iteration. Targets are HTTP p95 below 500 ms, failed requests below 1%, more than 99% successful checks and fresh fleet samples, zero dropped iterations. Freshness means at least five UAVs and all timestamps within 10 s of the client clock. A one-minute sample is a regression gate. A proposed service objective is 99% of fleet reads with data age under 10 s over 30 days. That window has not yet been measured.

## 8–9 · HA and Helm

~~~bash
docker build -t uav-helm-backend:check apps/backend
docker build -t uav-helm-frontend:check apps/frontend
PROBE_IMAGE=uav-helm-backend:check bash ops/ha/drill.sh
helm lint infra/helm/uav
bash ops/helm-test.sh
~~~

The HA drill uses a randomly named internal network and removes only its disposable services. It verifies cross-broker delivery, stops broker1 and tests a fresh connection to the same HAProxy endpoint. PostgreSQL 16 uses streaming replication, a stopped primary and explicit promotion. This does not test automatic leader election, existing client reconnect, zero loss or a live RDS failover. Production Terraform can enable RDS Multi-AZ. The AWS broker remains a single EC2 instance.

Use Helm 3, kind, kubectl and a Docker engine with amd64 image export. Pre-pull redis:7-alpine, eclipse-mosquitto:2.0 and alpine/minio:RELEASE.2025-10-15T17-29-55Z. The script isolates KUBECONFIG, stages external dependencies, deploys the app, tests it, changes replica count, rolls back and destroys only the disposable cluster. The chart runs the combined backend and frontend, one release per namespace. Its existing Secret needs operator, redis and storage, plus pilot and archivist when scopedRoles=true and database when database=true. CPU HPA is optional and requires a working metrics API.

## 10 · Monthly cost model

~~~bash
python3 ops/cost.py
python3 ops/cost.py --multi-az
python3 ops/cost.py --tasks 6 --hours 4
~~~

Sydney on-demand example, 730 hours, four Linux x86 tasks at 0.25 vCPU and 0.5 GB, one broker, one Redis node, one NAT, one ALB and three assumed public IPv4 addresses. The modeled subtotal is USD 173.43 for single-AZ and USD 195.17 with Multi-AZ RDS. Prices are estimates from [AWS regional offer files](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-the-aws-price-list-bulk-api.html). Rate identifiers are in [cost.py](cost.py). Refresh them before budgeting.

Excluded charges include ALB capacity units, NAT processing, cross-AZ and internet traffic, EBS, CloudFront, WAF, DNS, Secrets Manager, ECR, S3, telemetry, backups beyond allowances, tax and discounts. Hourly proration omits billing minima. These are partial estimates, not an AWS bill or spending cap.
