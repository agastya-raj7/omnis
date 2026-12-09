# Run in an Administrator PowerShell after editing gateway.json.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$config = Get-Content gateway.json -Raw | ConvertFrom-Json
& .\.venv\Scripts\python.exe -c 'from gateway.relay import Config; Config.read("gateway.json")'
if ($LASTEXITCODE -ne 0) { throw 'Invalid gateway configuration.' }
$ruleName = 'Omnis-Argo-Gateway'
if (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue) { throw 'Omnis rule already exists. Review/remove that rule before applying a new configuration.' }
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
New-NetFirewallRule -Name $ruleName -DisplayName 'Omnis ARGO gateway (one terminal)' -Direction Inbound -Action Allow -Protocol TCP -LocalAddress $config.listen_ip -LocalPort $config.listen_port -RemoteAddress $config.device_ip -Program $python -Profile Any | Out-Null
Write-Host 'Allowed only the configured terminal IP to the gateway listener. No routing, bridging or VPN settings changed.'
