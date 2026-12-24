# Private VPC benchmark configuration

This directory preserves the Windows / WSL lab scripts from the Sydney experiments. The Python runner and the PowerShell scripts represent separate runs. The public copy replaces the original account number with the UAV_AWS_ACCOUNT_ID environment variable and substitutes a sample project prefix.

**Read before running.** These scripts can provision billable resources, stop workloads and destroy infrastructure. Use a dedicated disposable lab account and isolated Terraform state. Do not point them at a shared environment. The local K3s failure script also force-deletes selected pods. Keep the original measurements safe by using a separate checkout.

## Inspect the changes offline

From the repository root, check the patch without changing any files.

```sh
git apply --ignore-space-change --check experiments/aws-lab/private-benchmark.patch
```

The patch records differences against the [main Terraform configuration](../../infra/terraform/) in ecs.tf, network.tf, emqx.tf and storage.tf. It removes the API service's load balancer dependency for the benchmark, permits the broker security group to reach the metrics endpoints, and adjusts IAM dependencies and ECR names. The runner uses targeted plans.

## Original local workspace layout

The [Python runner](../run_aws_full.py) uses an ignored experiments/.run directory. Its source-cdd4fa5 subdirectory held a separate copy of the project's infrastructure with the lab patch applied. The helper scripts in this folder ran from .run, alongside Terraform 1.17.3 at terraform-1.17.3/terraform.exe and a local aws-terraform.cfg for profile uav-terraform. AWS CLI commands used the uav-experiment profile in Ubuntu on WSL. The Docker image tags were uav-experiment-backend:cdd4fa5 and uav-experiment-simulator:cdd4fa5.

The local kubeconfig, credentials, Docker authentication files, binaries, Terraform plans and state are deliberately excluded. Inspect [the recorded results](../evidence/) without starting any services.
