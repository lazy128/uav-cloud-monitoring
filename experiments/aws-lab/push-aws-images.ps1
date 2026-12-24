if ($env:UAV_AWS_ACCOUNT_ID -notmatch '^[0-9]{12}$') { throw 'Set UAV_AWS_ACCOUNT_ID for the isolated lab.' }
$ErrorActionPreference = 'Stop'
$run = $PSScriptRoot
$tf = Join-Path $run 'terraform-1.17.3/terraform.exe'
$infra = Join-Path $run 'source-cdd4fa5/infra/terraform'
$config = Join-Path $run 'docker-aws-config'
New-Item -ItemType Directory -Path $config -Force | Out-Null
$env:DOCKER_HOST = 'npipe:////./pipe/dockerDesktopLinuxEngine'
$outputs = & $tf "-chdir=$infra" output -json | ConvertFrom-Json
$backend = $outputs.ecr_repository_url.value
$simulator = $outputs.simulator_ecr_repository_url.value
$registry = "${env:UAV_AWS_ACCOUNT_ID}.dkr.ecr.ap-southeast-2.amazonaws.com"
if ($backend -ne "$registry/uav-lab-example-backend" -or $simulator -ne "$registry/uav-lab-example-simulator") {
    throw 'Only the dedicated test repositories can receive images.'
}

$dockerSettings = Join-Path $config 'config.json'
$registryToken = (wsl.exe -d Ubuntu -e aws ecr get-login-password --profile uav-experiment --region ap-southeast-2 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or -not $registryToken) { throw 'Could not obtain an ECR authorization token.' }
$registryAuth = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("AWS:$registryToken"))
@{ auths = @{ $registry = @{ auth = $registryAuth } } } | ConvertTo-Json | Set-Content -LiteralPath $dockerSettings -Encoding utf8NoBOM
$registryToken = $null
$registryAuth = $null
try {
    foreach ($item in @(@('uav-experiment-backend:cdd4fa5', "${backend}:cdd4fa5"), @('uav-experiment-simulator:cdd4fa5', "${simulator}:cdd4fa5"))) {
        docker --config $config tag $item[0] $item[1]
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        docker --config $config push $item[1]
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} finally {
    Remove-Item -LiteralPath $dockerSettings -ErrorAction SilentlyContinue
}
