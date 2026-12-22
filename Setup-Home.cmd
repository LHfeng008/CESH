@echo off
setlocal
cd /d "%~dp0"
python -B migration\home.py setup
if errorlevel 1 (echo Setup failed. & pause & exit /b 1)
echo Setup OK. No services started.
pause
