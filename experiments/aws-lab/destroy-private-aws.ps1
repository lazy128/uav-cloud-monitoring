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

$activeAccount = (wsl.exe -d Ubuntu -e aws sts get-caller-identity --profile uav-experiment --region ap-southeast-2 --query Account --output text --no-cli-pager | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $activeAccount -ne $env:UAV_AWS_ACCOUNT_ID) {
    throw 'The AWS session no longer points to the test project.'
}
$expectedState = Join-Path $infra 'terraform.tfstate'
if (!(Test-Path -LiteralPath $expectedState)) { throw 'The temporary deployment state is missing.' }
$destroyPlan = 'experiment-destroy.tfplan'
$destroyPlanLog = Join-Path $run 'aws-destroy-plan.txt'
& $tf "-chdir=$infra" plan -destroy -input=false -no-color "-out=$destroyPlan" *> $destroyPlanLog
if ($LASTEXITCODE -ne 0) {
    Select-String -LiteralPath $destroyPlanLog -Pattern '^Error:' -Context 0,5 | ForEach-Object { $_.Line; $_.Context.PostContext }
    exit $LASTEXITCODE
}
$plan = & $tf "-chdir=$infra" show -json $destroyPlan | ConvertFrom-Json -Depth 90
$changes = @($plan.resource_changes | Where-Object { $_.mode -eq 'managed' -and ($_.change.actions -join ',') -ne 'no-op' })
$unrelatedTypes = @('aws_cloudfront_distribution', 'aws_lb', 'aws_nat_gateway', 'aws_vpc', 'aws_route_table')
if (@($changes | Where-Object { ($_.change.actions -join ',') -ne 'delete' -or $_.type -in $unrelatedTypes }).Count) {
    throw 'Refusing teardown of resources outside the temporary experiment state.'
}
Write-Output "Verified $($changes.Count) temporary resources in the teardown plan."
$applyLog = Join-Path $run 'aws-destroy-apply.txt'
& $tf "-chdir=$infra" apply -input=false -no-color $destroyPlan *> $applyLog
$applyExit = $LASTEXITCODE
if ($applyExit -eq 0) {
    Select-String -LiteralPath $applyLog -Pattern '^(Apply|Destroy) complete!' | ForEach-Object Line
} else {
    Select-String -LiteralPath $applyLog -Pattern '^Error:' -Context 0,5 | ForEach-Object { $_.Line; $_.Context.PostContext }
}
exit $applyExit
