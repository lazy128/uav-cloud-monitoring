if ($env:UAV_AWS_ACCOUNT_ID -notmatch '^[0-9]{12}$') { throw 'Set UAV_AWS_ACCOUNT_ID for the isolated lab.' }
$ErrorActionPreference = 'Stop'
$run = $PSScriptRoot
$results = Join-Path (Split-Path $run) 'results/aws-sydney'
$applyLog = Join-Path $run 'aws-private-apply.txt'
$deadline = (Get-Date).AddMinutes(10)
while (!(Select-String -LiteralPath $applyLog -Pattern '^Apply complete!' -Quiet)) {
    if ((Select-String -LiteralPath $applyLog -Pattern '^Error:' -Quiet) -or (Get-Date) -ge $deadline) {
        throw 'AWS Terraform apply did not finish successfully.'
    }
    Start-Sleep -Seconds 8
}

$hostId = (Select-String -LiteralPath $applyLog -Pattern '^aws_instance\.emqx: Creation complete.*\[id=(i-[a-f0-9]+)\]$' | Select-Object -Last 1).Matches[0].Groups[1].Value
$awsArgs = @('--profile', 'uav-experiment', '--region', 'ap-southeast-2', '--no-cli-pager')
$cluster = 'uav-lab-example-cluster'
$runner = Join-Path $run 'run-private-simulator.py'
$collector = Join-Path (Split-Path $run) 'collect_aws.py'
$collectorArgs = @('--account-id', $env:UAV_AWS_ACCOUNT_ID, '--cluster', $cluster, '--instance-id', $hostId, '--duration', '120')

function Save-ServiceStatus($filename) {
    wsl.exe -d Ubuntu -e aws ecs describe-services @awsArgs --cluster $cluster --services uav-backend-api uav-backend-worker --query 'services[].{Service:serviceName,Running:runningCount,Desired:desiredCount,Launch:launchType}' | Set-Content -LiteralPath (Join-Path $results $filename) -Encoding utf8NoBOM
}

wsl.exe -d Ubuntu -e aws ecs wait services-stable @awsArgs --cluster $cluster --services uav-backend-api uav-backend-worker
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Output 'ECS API and worker are stable. Allowing baseline traffic to settle for 60 seconds.'
Start-Sleep -Seconds 60
Save-ServiceStatus 'baseline-services.json'
python -X utf8 -B -u $collector @collectorArgs --scenario baseline-5-uavs-1hz --expected-workers 2 --output-dir (Join-Path $results 'baseline')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -X utf8 -B -u $runner $hostId stress > (Join-Path $results 'stress-simulator.log')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Output 'AWS stress simulator running. Giving Fargate scaling 95 seconds before the next window.'
Start-Sleep -Seconds 60
Start-Sleep -Seconds 35
for ($attempt = 1; $attempt -le 3; $attempt++) {
    Save-ServiceStatus 'stress-services.json'
    $scenarioFolder = if ($attempt -eq 1) { 'stress' } else { "stress-retry-$attempt" }
    $scenarioPath = Join-Path $results $scenarioFolder
    python -X utf8 -B -u $collector @collectorArgs --scenario stress-50-uavs-10hz --output-dir $scenarioPath
    if ($LASTEXITCODE -eq 0) { break }
    $trial = Get-Content (Join-Path $scenarioPath 'summary.json') -Raw | ConvertFrom-Json
    if (($trial.errors -join ' ') -notmatch 'worker tasks changed|not running|task count' -or $attempt -eq 3) { exit 1 }
    Write-Output 'ECS scaled during the stress window. Waiting 45 seconds to take a fresh measurement.'
    Start-Sleep -Seconds 45
}
python -X utf8 -B -u $runner $hostId stop
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
