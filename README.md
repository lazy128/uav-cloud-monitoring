# UAV Cloud Monitoring

### Khôi phục telemetry khi PostgreSQL gián đoạn

[Log kiểm thử](ops/evidence/replay.txt) · [Mã bài thực hành](ops/replay_test.py) · [Ảnh và phân tích](https://lazy128.github.io/uav-cloud-notes/#replay)

Chạy `python3 ops/replay_test.py` tại thư mục gốc trên Docker Compose local, dùng cổng trống và biến mặc định. Script dùng project ngẫu nhiên, dừng DB, gửi 600 mẫu, buộc backend dừng và tạo lại Redis với volume cũ. Sau phục hồi, script gửi lại cùng dữ liệu, kiểm tra ID thiếu và trùng rồi dọn cả volume riêng. Các số benchmark tháng 12 được đo với writer cũ.

- Cần Redis 6.2+ có Streams, XAUTOCLAIM, Lua và giao dịch. API all-in-one và worker phải cùng trỏ tới Redis dành riêng cho một môi trường. Compose bật AOF everysec. Kiểm tra chính sách eviction, lưu bền và dung lượng trước khi triển khai nơi khác. Không dùng FLUSHDB hoặc xóa volume nếu còn backlog.
- Với DB hiện hữu, sao lưu và dành cửa sổ bảo trì cho ALTER TABLE và CREATE UNIQUE INDEX ở cuối [init.sql](infra/database/init.sql). Áp dụng trước khi đổi worker nếu tắt auto-init. Cần quyền tạo bảng tạm. Dữ liệu lịch sử giữ event_key NULL. Chống trùng chỉ áp dụng cho bản tin mới có cùng nội dung chuẩn hóa và thời gian.
- Theo dõi `XLEN uav:telemetry:outbox:v1` và `XPENDING uav:telemetry:outbox:v1 postgres`. Mặc định 10.000 bản tin chung cho mọi worker. Khi đạt ngưỡng, lô chờ được giữ và mẫu mới bị từ chối. Đặt TIMESCALE_QUEUE_MAXSIZE đồng nhất và điều chỉnh ngưỡng trong [rules.yml](ops/rules.yml). Kiểm tra log, quyền Redis và schema DB nếu hàng đợi không giảm. Lỗi ghi kéo dài cần xử lý nguyên nhân. Chưa có cơ chế cách ly bản tin lỗi vĩnh viễn.


## AWS v2 · Live lab in Sydney, 2 January 2027

[Dashboard and deployment evidence](https://lazy128.github.io/uav-cloud-notes/#aws-live) · [Raw observations](ops/evidence/README.md#aws-live-lab) · [Push checks](https://github.com/lazy128/uav-cloud-monitoring/actions/runs/53249239967) · [Manual release](https://github.com/lazy128/uav-cloud-monitoring/actions/runs/53249254147)

Five simulated UAVs sent fresh data through EMQX to the Fargate worker. The API read Redis and PostgreSQL behind an internal ALB. CloudFront served the private S3 site and used a VPC origin for the API. The viewer connection used HTTPS. The private hop to the ALB used HTTP. The release used short-lived GitHub OIDC credentials. Both services moved from revision 1 to revision 2. The lab used one task per service and a single-AZ database with one day of backup retention.

[Operations lab, measurements, recovery drills and AWS deployment status](ops/README.md) · [Ảnh và ghi chú kiểm thử](https://lazy128.github.io/uav-cloud-notes/#ops-lab)

[Read the illustrated project blog (Vietnamese)](https://lazy128.github.io/uav-cloud-notes/) · [V2 Console screenshots](https://lazy128.github.io/uav-cloud-notes/#lab-v2) · [V1 Console screenshots](https://lazy128.github.io/uav-cloud-notes/#aws-console) · [Benchmark results](experiments/results/README.md)

A team project for the Cloud Computing course at HCMUT. The system tracks simulated UAVs on a live map, coordinates flight commands and replays recorded trajectories. We tested the same workload on single-node K3s and AWS ECS Fargate.

![Live operations map with 50 simulated UAVs](docs/Images/ui_operations_map.png)

## V2 · Automated Kubernetes deployment

[Deployment and reproduction guide](infra/kind/) · [Kubernetes diagram (SVG)](infra/kind/kind-k8s.svg) · [Excalidraw source](infra/kind/kind-k8s.excalidraw) · [Run 7 and raw logs](experiments/kind-cd/) · [Screenshots and pod placement](https://lazy128.github.io/uav-cloud-notes/#cd-k8s)

![Kubernetes 3-node kind staging architecture with control-plane, two workers, cross-node frontend and backend deployments, pinned dependencies pod, PDB-protected drain and rollback paths](infra/kind/kind-k8s.png)

I added a staging job to GitHub Actions. After CI passes on main, it builds SHA-tagged FastAPI and Nginx images, deploys four application pods across two workers and publishes a fresh MQTT sample. It checks the result through the frontend, verifies flight-log storage and tests the operator token requirement.

[![Five checks followed by the Kubernetes deployment](experiments/kind-cd/workflow.png)](https://github.com/lazy128/uav-cloud-monitoring/actions/runs/52147970610)

In this run all four pods became ready on worker2 after a planned drain. The workflow restored the two-worker layout, deliberately deployed a broken readiness probe and rolled the backend back to the working template. The three kind nodes shared one runner. The job removed the cluster after testing. The AWS release workflow below is separate and manual.

## V2 · Private workloads and HTTPS at the origin

[Terraform and runbook](infra/v2/) · [AWS diagram (SVG)](infra/v2/aws-v2.svg) · [Vietnamese walkthrough](https://lazy128.github.io/uav-cloud-notes/#aws-v2) · [GitHub Actions](https://github.com/lazy128/uav-cloud-monitoring/actions/workflows/checks.yml)

![AWS v2 routing from CloudFront to S3 and ALB, private ECS and EMQX, isolated PostgreSQL and Redis, release and alert paths](infra/v2/aws-v2.png)

I separated the personal v2 implementation from the team's [original Terraform](infra/terraform/). V2 adds a two-AZ VPC, scoped security groups, a CloudFront WAF in Count mode, ACM at the load balancer, runtime credentials from Secrets Manager and an operator token for write requests. Eight CloudWatch alarms feed SNS. The optional release workflow uses GitHub OIDC.

**AWS lab · 27 Dec 2026.** I deployed a [subset of v2](experiments/aws-v2/) and captured [10 Console views](https://lazy128.github.io/uav-cloud-notes/#lab-v2). CloudFront returned the expected file twice (200, cache miss then hit). An unsigned request for the same object in S3 returned 403. Terraform created and removed 72 resources, including individual security group rules.

The lab covered the static origin, network, WAF in Count mode, an ALB without a listener, secret metadata and monitoring configuration. The separate January deployment above tested the full path via an internal ALB. The Sydney workload measurements below are from v1.

## V1 · Infrastructure and VM logs

[Docker VM and EC2 logs](experiments/evidence/) · [K3s scaling test](experiments/k3s_clean_check.py) · [AWS infrastructure changes](experiments/aws-lab/private-benchmark.patch) · [Terraform](infra/terraform/)

The local IaaS lab ran one K3s node inside a Docker Desktop Linux VM. On AWS, EC2 hosted the broker and simulator while ECS Fargate ran the API and workers. We measured pod scaling and recovery separately from VM provisioning.

## My contributions to the original team project

I helped run the IaaS lab and infrastructure experiments, including Kubernetes scaling checks and AWS provisioning and cleanup. I also worked on the FastAPI backend, Redis telemetry handling and flight log storage. I wrote the [K3s collector](experiments/collect_k3s.py) and [AWS collector](experiments/collect_aws.py) and documented our load and recovery tests. The infrastructure, simulator, frontend and benchmark results reflect the work of the whole team.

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
