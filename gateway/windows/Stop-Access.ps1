$ErrorActionPreference = 'Stop'
Remove-NetFirewallRule -Name 'Omnis-Argo-Gateway'
Write-Host 'Omnis gateway firewall rule removed. Stop the gateway window with Ctrl+C.'
