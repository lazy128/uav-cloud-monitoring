# AWS v2 lab · Can the browser bypass CloudFront?

[10 Console screenshots and walkthrough](https://lazy128.github.io/uav-cloud-notes/#lab-v2) · [Observed responses](probe.json) · [Full architecture](../../infra/v2/)

On 27 December 2026 I put a single text file in a private Sydney bucket. CloudFront used Origin Access Control to sign requests. The bucket policy granted read access to that distribution. I requested the file twice through CloudFront and once directly from S3 without signing the request.

| UTC | Request | HTTP | Response |
| --- | --- | ---: | --- |
| 13:13:23 | CloudFront | 200 | Expected body, cache miss |
| 13:13:24 | CloudFront | 200 | Expected body, cache hit |
| 13:13:24 | S3, unsigned | 403 | Access denied |

This checks anonymous access to the test object. It does not establish how other IAM identities, API requests or WAF blocks behave.

## Scope of the run

- The [network module](../../infra/v2/modules/network/) provisioned six subnets across two AZs, a public NAT gateway, an internet gateway, an S3 gateway endpoint and six security groups. The ALB became active with an empty target group and no listener. The distribution used only S3.
- The [WAF module](../../infra/v2/modules/waf/) attached a global ACL with logging, three AWS managed rule groups and an API rate rule in Count mode. Static requests did not exercise the API rate rule.
- Secrets Manager held five empty entries. The CloudWatch dashboard and eight alarms referenced the intended metrics. There were no ECS tasks, broker, Redis or PostgreSQL instances. The SNS topic had no subscribers.
- Terraform reported 86 seconds to create the NAT gateway, 173 seconds for CloudFront and 175 seconds for the ALB. These operations overlap. They measure provisioning only.
- Terraform created 72 resources including rules and associations, then destroyed all 72. State was empty. AWS read-back found no matching active resources across 14 checks covering VPCs, EIPs, NAT gateways, ALBs, target groups, distributions, OACs, buckets, web ACLs, WAF log groups, alarms, dashboards, topics and secrets.

## Repeat in a disposable account

This is a standalone Terraform root adapted from the run. It reuses the shared modules, takes an expected account ID and exports the two test URLs. It needs no DNS zone or custom certificate. Keep its local state separate from both full deployments. The NAT gateway, ALB, WAF and other resources can incur charges. Secret deletion is immediate. Never put credentials in these empty entries.

From this directory, authenticate with a temporary AWS session, confirm the intended account and set `TF_VAR_lab_account_id` to that account's 12-digit ID. Both providers check it. Use a unique `TF_VAR_project_name` if the default names are in use.

```sh
aws sts get-caller-identity
terraform init -lockfile=readonly
terraform validate
terraform plan -out=lab.tfplan
# Review the account, region and resource list before applying.
terraform apply lab.tfplan
curl -i "$(terraform output -raw cdn_url)"
curl -i "$(terraform output -raw cdn_url)"
curl -i "$(terraform output -raw unsigned_url)"
```

Look for `UAV v2 static origin check` on both CDN responses and inspect the `X-Cache` header. Cache hits can vary by edge location and warm-up. The unsigned URL should return 403.

Clean up from the same directory even if a probe fails. Inspect the destroy plan first. CloudFront deletion can take several minutes.

```sh
terraform plan -destroy -out=cleanup.tfplan
terraform apply cleanup.tfplan
terraform state list
```

Expect an empty resource list. Confirm removal in AWS before discarding local state. Keep plans, raw logs and state out of version control.
