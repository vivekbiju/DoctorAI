# Run from your Windows computer, not the EC2 shell.
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^i-[0-9a-f]{8,17}$')][string] $InstanceId,
    [string] $Region = 'eu-west-2'
)
$ErrorActionPreference = 'Stop'
Get-Command aws, session-manager-plugin -ErrorAction Stop | Out-Null
Write-Host 'Keep this window open. Using http://127.0.0.1:8002 in your browser.'
aws ssm start-session --region $Region --target $InstanceId --document-name AWS-StartPortForwardingSession --parameters 'portNumber=8000,localPortNumber=8002'
if ($LASTEXITCODE -ne 0) { throw "Session Manager failed (exit $LASTEXITCODE)." }
