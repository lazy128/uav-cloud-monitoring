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
$applyLog = Join-Path $run 'aws-private-apply.txt'
& $tf "-chdir=$infra" apply -input=false -no-color experiment-private.tfplan *> $applyLog
$applyExit = $LASTEXITCODE
if ($applyExit -eq 0) {
    Select-String -LiteralPath $applyLog -Pattern '^Apply complete!' | ForEach-Object Line
} else {
    Select-String -LiteralPath $applyLog -Pattern '^Error:' -Context 0,5 | ForEach-Object { $_.Line; $_.Context.PostContext }
}
exit $applyExit
