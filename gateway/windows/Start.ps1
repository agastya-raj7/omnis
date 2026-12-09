$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
& .\.venv\Scripts\python.exe -m gateway.relay --config gateway.json
if ($LASTEXITCODE -ne 0) { throw 'Gateway stopped with an error. Verify the configured laptop IP exists.' }
