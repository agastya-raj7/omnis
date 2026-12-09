$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Install Python 3.12 or later from python.org with the Python launcher, then run again.' }
& py -3 -c 'import sys; assert sys.version_info >= (3,12), "Python 3.12+ required"'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12+ required.' }
& py -3 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Unable to create virtual environment.' }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
if (-not (Test-Path gateway.json)) { Copy-Item gateway.example.json gateway.json }
Write-Host 'Installed. Edit gateway.json for the laptop/terminal addresses. Connect Sophos VPN, then run Check.ps1.'
