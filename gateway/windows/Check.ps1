$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
& .\.venv\Scripts\python.exe -m gateway.relay --config gateway.json --check
if ($LASTEXITCODE -ne 0) { throw 'Private Omnis connectivity check failed.' }
