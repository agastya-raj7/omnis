@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe -m gateway.relay --config gateway.json --check
pause
