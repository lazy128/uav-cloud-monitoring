# Local verification · 1 January 2027

These results belong to the personal extension of the UAV Cloud Computing assignment. Do not attribute them to ECS or to the separate 50-UAV benchmark.

| Exercise | Observation |
|---|---|
| [HTTP read workload](k6.txt) | 602 requests, 0 failed, p95 33.74 ms, 301 fresh fleet checks, no dropped iterations in 60 seconds |
| [Prometheus to Alertmanager to webhook](alerts.json) | Synthetic drill delivered both firing and resolved. Local inbox only |
| [Loki label query](loki.json) | Queried backend, frontend and simulator after ingestion. Source is the local Compose stack |
| [Database restore](restore.txt) | Restored 27,564 rows covering five UAVs in a disposable TimescaleDB 2.17.2 PostgreSQL 16 container. Full archive was made during ongoing ingestion, so the live DB continues to grow |
| [Two brokers and streaming replication](ha.txt) | Cross-node QoS 1 message, new connection through HAProxy after broker loss and PostgreSQL write after manual promotion |
| [Helm rehearsal](helm.txt) | Three kind nodes, two application replicas per deployment, upgrade to one, rollback to revision 1 as revision 3, smoke tests before and after. A client disconnect warning was printed around the short-lived MQTT publisher. Both unique messages were observed by the API |
| [Local API](smoke.txt) | Nginx, ready, five advancing timestamps, history, object listing, invalid demo request rejected with 422 |
| [Checks](checks.txt) | Python backend, release adapter doubles and Terraform mock plans. No AWS credentials used |
| [Cost scenarios](cost.txt) | Modeled Sydney infrastructure subtotal. See [assumptions](../README.md) |

The test scripts remove the temporary failover containers, isolated restore database and kind cluster. No real flight commands were required. The subsequent cloud run is documented separately below.

## AWS live lab

Sydney, 2 January 2027. Source logs are filtered to omit secrets, AWS account details and endpoints. All telemetry was synthetic. The regional database is standard PostgreSQL 16.16. The API uses its existing time-series repository for PostgreSQL and TimescaleDB.

| Observation | Evidence |
| --- | --- |
| Static site returned 200 before the API was available. The ALB returned 503 while ECS had zero tasks. | [Startup](aws-startup.txt) |
| CloudFront OAC and VPC origins, 4 WAF rules in Count mode, internal ALB, EC2, Redis with TLS, RDS, 8 alarms | [First observations](aws-before.txt) |
| Both Fargate services stabilized on revision 1. Five UAV timestamps advanced. | [Baseline](aws-baseline.txt) · [Initial smoke test](aws-verify.txt) |
| AWS rejected a trust policy using the legacy name-only subject. The corrected condition pins the immutable IDs, repository and main ref. | [CloudTrail excerpt](aws-denied.txt) · [Trust policy](../../infra/v2/delivery.tf) |
| Push checks passed. Manual release attempt 2 used OIDC, ECR and the ECS deployment script. | [Push CI](https://github.com/lazy128/uav-cloud-monitoring/actions/runs/53249239967) · [Release](https://github.com/lazy128/uav-cloud-monitoring/actions/runs/53249254147) · [Job summary](aws-actions.txt) · [Release log](aws-release.txt) |
| Worker moved first. Both services then completed revision 2 with the exact 61aeaca image tag. | [Mid-rollout](aws-transition.txt) · [After rollout](aws-after.txt) |
| After release, 5 fresh UAVs, 5 history points, log listing, HTTP 401 for an unauthorized write, S3 denial and a healthy target | [Final smoke test](aws-final.txt) |

Collect the same operational fields with [aws-observe.py](../aws-observe.py) and [aws-verify.sh](../aws-verify.sh). The GitHub run deployed the application at 61aeaca. The IAM trust adjustment was applied separately with Terraform before retrying the failed job. Web delivery used the default CloudFront domain. No Route 53 registration, origin ACM certificate, multi-AZ RDS, sustained availability test or actual ECS rollback is claimed. The lab resources were temporary.
