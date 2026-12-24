if ($env:UAV_AWS_ACCOUNT_ID -notmatch '^[0-9]{12}$') { throw 'Set UAV_AWS_ACCOUNT_ID for the isolated lab.' }
$ErrorActionPreference = 'Stop'
$run = $PSScriptRoot
$tf = Join-Path $run 'terraform-1.17.3/terraform.exe'
$infra = Join-Path $run 'source-cdd4fa5/infra/terraform'
$p = @('--profile', 'uav-experiment', '--region', 'ap-southeast-2', '--no-cli-pager')
$prefix = 'uav-lab-example'

function Query-Aws {
    $response = wsl.exe -d Ubuntu -e aws @args @p
    if ($LASTEXITCODE -ne 0) { throw "AWS verification request failed: $($args -join ' ')" }
    $response | ConvertFrom-Json
}

$stateEntries = @(& $tf "-chdir=$infra" state list | Where-Object { $_ -and $_ -notmatch '^data\.' })
if ($LASTEXITCODE -ne 0) { throw 'Could not verify Terraform state.' }
$clusterArns = (Query-Aws ecs list-clusters).clusterArns
$instances = (Query-Aws ec2 describe-instances --filters "Name=tag:Project,Values=$prefix").Reservations.Instances
$databases = (Query-Aws rds describe-db-instances).DBInstances
$caches = (Query-Aws elasticache describe-replication-groups).ReplicationGroups
$repositories = (Query-Aws ecr describe-repositories).repositories
$logGroups = (Query-Aws logs describe-log-groups --log-group-name-prefix "/ecs/$prefix").logGroups
$bucketLine = Select-String -LiteralPath (Join-Path $run 'aws-private-apply.txt') -Pattern '^aws_s3_bucket\.flight_logs: Creation complete.*\[id=([a-z0-9-]+)\]$' | Select-Object -Last 1
if (!$bucketLine) { throw 'The S3 bucket created during the experiment could not be identified.' }
$bucket = $bucketLine.Matches[0].Groups[1].Value
$buckets = (Query-Aws s3api list-buckets).Buckets

$remaining = [ordered]@{
    TerraformResources = $stateEntries.Count
    ECSClusters = @($clusterArns | Where-Object { $_ -like "*/$prefix-cluster" }).Count
    EC2Instances = @($instances | Where-Object { $_ -and $_.State.Name -ne 'terminated' }).Count
    RDSInstances = @($databases | Where-Object { $_.DBInstanceIdentifier -eq "$prefix-pg" }).Count
    ElastiCacheGroups = @($caches | Where-Object { $_.ReplicationGroupId -eq "$prefix-redis" }).Count
    ECRRepositories = @($repositories | Where-Object { $_.repositoryName -like "$prefix-*" }).Count
    CloudWatchLogGroups = @($logGroups | Where-Object { $_ }).Count
    S3Buckets = @($buckets | Where-Object { $_.Name -eq $bucket }).Count
}
$freePlan = wsl.exe -d Ubuntu -e aws freetier get-account-plan-state --profile uav-experiment --region us-east-1 --no-cli-pager | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $freePlan.accountId -ne $env:UAV_AWS_ACCOUNT_ID) { throw 'Could not verify the project plan after cleanup.' }
$evidence = [ordered]@{
    verified_utc = [DateTime]::UtcNow.ToString('o')
    aws_plan_type = $freePlan.accountPlanType
    aws_plan_status = $freePlan.accountPlanStatus
    trial_resources_remaining = $remaining
}
$json = $evidence | ConvertTo-Json -Depth 5
$json | Set-Content -LiteralPath (Join-Path (Split-Path $run) 'results/aws-sydney/cleanup.json') -Encoding utf8NoBOM
$json
if (@($remaining.Values | Where-Object { $_ -ne 0 }).Count -ne 0 -or $freePlan.accountPlanType -ne 'FREE') { exit 1 }
