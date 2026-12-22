@echo off
setlocal
cd /d "%~dp0"
where node >nul 2>&1 || goto error
where npm >nul 2>&1 || goto error
if not exist "..\data\cesh.sqlite3" goto error
if not exist ".venv\Scripts\python.exe" call install.bat
if errorlevel 1 goto error
".venv\Scripts\python.exe" -c "import fastapi, uvicorn" || goto error
if not exist "node_modules\vite\package.json" call npm ci
if errorlevel 1 goto error
call npm run build || goto error
powershell -NoProfile -File launch.ps1
if errorlevel 1 goto error
exit /b 0
:error
echo CESH startup failed. Check Python, Node.js, dependencies, database and build output.
pause
exit /b 1
