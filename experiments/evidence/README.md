# Infrastructure lab · 17 December 2026

[Docker VM log](docker-vm.log) · [K3s measurements](../results/k3s-local/) · [EC2 provisioning](aws-private-v2-apply.log) · [EC2 teardown](aws-destroy-v2-apply.log) · [AWS results](../results/aws-sydney/)

I worked with the team on the IaaS lab and infrastructure experiments. My work included collecting pod CPU and memory, measuring worker scaling, testing worker and broker recovery, and comparing the local deployment with ECS Fargate. The scripts and log excerpts below show how we checked the infrastructure behind the dashboard.

## Local IaaS lab

```text
Windows laptop
  Docker Desktop Linux VM (20 logical CPUs, 7.57 GiB shared memory)
    k3d v5.9.0 / uav-exp
      k3d-uav-exp-server-0 (K3s v1.35.5+k3s1)
        simulator -> EMQX (2 pods) -> workers (2–5 pods)
        API (2 pods in the test) -> Redis / TimescaleDB / MinIO
        Prometheus -> API and worker metrics
```

The local exercise used one K3s node running as a container inside the Docker Desktop VM. Scaling added pods on the same node. The failure tests removed pods, not the host VM. The [environment notes](../results/k3s-local/README.md) record the resource limits.

The [VM excerpt](docker-vm.log) comes from Docker Desktop's rotated VM init logs. UTC timestamps, API request paths and selected k3d labels are retained. Credentials, registry addresses, IPs and the original filter strings are omitted. At 16:29:23 UTC the Docker API query identifies the server, cluster network and load balancer. This is a later inspection of the cluster, not the boot time or a performance trace. The [port-forward log](prom-forward.log) records access to Prometheus.

### What changed under load?

| Seconds after load change | Ready workers | Ready API pods |
| ---: | ---: | ---: |
| 1.2 | 2 | 2 |
| 33.3 | 3 | 2 |
| 54.7 | 5 | 2 |
| 87.0 | 5 | 2 |

These are selected observations from [clean_scale_out_2_to_5.timeline](../results/k3s-local/clean_baseline_and_hpa.json). In a separate [kubectl top capture](../results/k3s-local/extended.json), the five workers used 137–155 millicores and 65–66 MiB each under stress. Those values are per pod, not VM totals.

[Measurement script](../collect_k3s.py) · [HPA check](../k3s_clean_check.py) · [Worker and broker failure tests](../extended_k3s.py) · [Kubernetes manifests](../../infra/k8s/)

## AWS infrastructure

In Sydney, an EC2 t3.small VM hosted the EMQX broker and simulator. We used Systems Manager to measure ECS tasks via their private VPC addresses. Terraform's full web configuration includes CloudFront and ALB. The [lab patch](../aws-lab/private-benchmark.patch) shows the separate benchmark configuration.

| Terraform phase | First run | Second run |
| --- | --- | --- |
| Two ECR resources | [Apply](aws-ecr-apply.log) | [Apply](aws-ecr-v2-apply.log) |
| 40 additional resources | [Apply](aws-private-apply.log) | [Apply](aws-private-v2-apply.log) |
| 42 resources destroyed | [Destroy](aws-destroy-apply.log) | [Destroy](aws-destroy-v2-apply.log) |

The EC2 resource creation took 19 seconds in the first run and 16 seconds in the second. Those are Terraform provisioning durations, not service readiness times. The excerpts preserve AWS resource actions and apply totals, omitting identifiers, generated credentials and outputs. [Cleanup checks](../results/aws-sydney/cleanup.json) were recorded separately.

[Experiment runner](../run_aws_full.py) · [Lab setup and safeguards](../aws-lab/) · [Full Terraform configuration](../../infra/terraform/) · [Screenshots and walkthrough](https://lazy128.github.io/uav-cloud-notes/#aws-console)
