if ($env:UAV_AWS_ACCOUNT_ID -notmatch '^[0-9]{12}$') { throw 'Set UAV_AWS_ACCOUNT_ID for the isolated lab.' }
$ErrorActionPreference = 'Stop'
$run = $PSScriptRoot
$tf = Join-Path $run 'terraform-1.17.3/terraform.exe'
$infra = Join-Path $run 'source-cdd4fa5/infra/terraform'
$env:AWS_CONFIG_FILE = Join-Path $run 'aws-terraform.cfg'
$env:AWS_PROFILE = 'uav-terraform'
$env:AWS_SDK_LOAD_CONFIG = '1'
$env:TF_VAR_aws_region = 'ap-southeast-2'
$env:TF_VAR_project_name = 'uav-lab-example'
$env:TF_VAR_image_tag = 'cdd4fa5'
$env:TF_IN_AUTOMATION = '1'
$planFile = 'experiment-private.tfplan'
$planLog = Join-Path $run 'aws-private-plan.txt'
$targets = @(
    'aws_appautoscaling_policy.api_cpu'
    'aws_appautoscaling_policy.worker_cpu'
    'aws_vpc_security_group_ingress_rule.benchmark_scrape'
    'aws_vpc_security_group_egress_rule.benchmark_tasks'
    'aws_s3_bucket_public_access_block.flight_logs'
    'aws_s3_bucket_server_side_encryption_configuration.flight_logs'
    'aws_iam_role_policy_attachment.ecs_task_execution'
    'aws_iam_role_policy_attachment.ec2_emqx_ssm'
    'aws_iam_role_policy_attachment.ec2_emqx_ecr'
    'aws_iam_role_policy.backend_s3_access'
) | ForEach-Object { "-target=$_" }

$freePlan = wsl.exe -d Ubuntu -e aws freetier get-account-plan-state --profile uav-experiment --region us-east-1 --no-cli-pager | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $freePlan.accountId -ne $env:UAV_AWS_ACCOUNT_ID -or $freePlan.accountPlanType -ne 'FREE' -or $freePlan.accountPlanStatus -ne 'ACTIVE' -or $freePlan.accountPlanRemainingCredits.amount -lt 5) {
    throw 'The verified project is no longer within the approved Free Tier conditions.'
}
& $tf "-chdir=$infra" plan -input=false -no-color @targets "-out=$planFile" *> $planLog
if ($LASTEXITCODE -ne 0) {
    Get-Content $planLog -Tail 32
    exit $LASTEXITCODE
}
$plan = & $tf "-chdir=$infra" show -json $planFile | ConvertFrom-Json -Depth 90
$changes = @($plan.resource_changes | Where-Object { $_.mode -eq 'managed' -and ($_.change.actions -join ',') -ne 'no-op' })
$keepPrivate = @('aws_cloudfront_distribution', 'aws_lb', 'aws_lb_listener', 'aws_lb_listener_rule', 'aws_nat_gateway', 'aws_vpc', 'aws_route_table')
if ($changes.Count -eq 0 -or @($changes | Where-Object { ($_.change.actions -join ',') -ne 'create' -or $_.type -in $keepPrivate }).Count) {
    throw 'The AWS experiment plan includes operations other than creating the isolated services.'
}
if (@($changes | Where-Object { $_.type -eq 'aws_ecs_service' }).Count -ne 2 -or @($changes | Where-Object { $_.type -eq 'aws_instance' }).Count -ne 1) {
    throw 'Expected exactly two ECS services and one EC2 broker.'
}
$changes | Select-Object -ExpandProperty address
Write-Output "Verified $($changes.Count) create-only actions for the private experiment."
