# UAV Cloud Monitoring

[Read the illustrated project blog (Vietnamese)](https://lazy128.github.io/uav-cloud-notes/) · [AWS Console screenshots](https://lazy128.github.io/uav-cloud-notes/#aws-console) · [Benchmark results](experiments/results/README.md)

A team project for the Cloud Computing course at HCMUT. The system tracks simulated UAVs on a live map, coordinates flight commands and replays recorded trajectories. We tested the same workload on single-node K3s and AWS ECS Fargate.

![Live operations map with 50 simulated UAVs](docs/Images/ui_operations_map.png)

## Infrastructure and VM logs

[Docker VM and EC2 logs](experiments/evidence/) · [K3s scaling test](experiments/k3s_clean_check.py) · [AWS infrastructure changes](experiments/aws-lab/private-benchmark.patch) · [Terraform](infra/terraform/)

The local IaaS lab ran one K3s node inside a Docker Desktop Linux VM. On AWS, EC2 hosted the broker and simulator while ECS Fargate ran the API and workers. We measured pod scaling and recovery separately from VM provisioning.

## My contributions

I helped run the IaaS lab and infrastructure experiments, including Kubernetes scaling checks and AWS provisioning and cleanup. I also worked on the FastAPI backend, Redis telemetry handling and flight log storage. I also wrote the [K3s collector](experiments/collect_k3s.py) and [AWS collector](experiments/collect_aws.py) and documented our load and recovery tests. The infrastructure, simulator, frontend and benchmark results reflect the work of the whole team.

## Explore the code

| Component | Implementation |
| --- | --- |
| [Backend](apps/backend/app/) | FastAPI endpoints, MQTT workers, command acknowledgments, geofencing and collision checks |
| [Simulator](apps/simulator/) | Python flight models, fleet generation and stress workloads |
| [Dashboard](apps/frontend/) | React, TypeScript and Leaflet for live monitoring, controls and replay |
| [Kubernetes](infra/k8s/) | K3s manifests, autoscaling, EMQX, Redis, TimescaleDB, MinIO and Traefik |
| [AWS](infra/terraform/) | Terraform configuration for ECS, EC2, RDS, ElastiCache, S3, CloudFront and ALB |
| [Monitoring](infra/monitoring/) | Prometheus configuration and Grafana dashboards |
| [Tests](apps/backend/tests/) | API, storage, flight logic, concurrency and telemetry tests |
| [Technical report](docs/main.tex) | LaTeX report in Vietnamese with architecture diagrams and experiments |

## Run locally

With Docker Compose installed, run from the repository root. Use a fresh checkout so the copy step does not overwrite an existing environment file.

```sh
cp .env.example .env
docker compose up -d --build
```

Open the [dashboard](http://127.0.0.1:8501), [API readiness endpoint](http://127.0.0.1:8000/health/ready), [Prometheus](http://127.0.0.1:9090) or [Grafana](http://127.0.0.1:3001). Stop the stack with `docker compose down`.

The included credentials are examples for isolated local testing. Use your own secrets before deploying. AWS scripts can create billable resources.

## What we measured

With 50 simulated UAVs configured at 10 Hz each, the team measured these results on 17 December 2026.

| Environment | Workers | Messages received/s | p95 database batch write |
| --- | ---: | ---: | ---: |
| [K3s](experiments/results/k3s-local/) | 5 | 484.51 | 9.60 ms |
| [AWS Fargate](experiments/results/aws-sydney/) | 2 | 485.15 | 9.90 ms |
| AWS Fargate after scaling | 4 | 486.71 | 13.91 ms |

The AWS tests used private VPC endpoints and excluded the CloudFront and ALB request path. The team removed the test resources after collecting results.

This public snapshot omits private Git history, student IDs and teammates’ personal details and original credentials. Infrastructure identifiers in the experiment data have been replaced, and AWS screenshots are cropped for privacy.
