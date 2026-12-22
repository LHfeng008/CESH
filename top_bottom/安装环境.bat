@echo off
cd /d "%~dp0"
where node >nul || goto failed
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
call npm ci --no-audit --no-fund || goto failed
echo Installation complete.
pause
exit /b 0
:failed
echo Installation failed. Check Python 3.12, Node.js and network access.
pause
exit /b 1
