@echo off
cd /d "%~dp0"
py -3 -c "import sys; assert sys.version_info >= (3,12), 'Python 3.12+ required'"
if errorlevel 1 goto failed
py -3 -m venv .venv
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
if not exist gateway.json copy gateway.example.json gateway.json >nul
echo Installed. Edit gateway.json, connect Sophos VPN and run Check.cmd.
pause
exit /b 0
:failed
echo Installation failed. Python 3.12 or later with the Python launcher is required.
pause
exit /b 1
