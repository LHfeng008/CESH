@echo off
setlocal
cd /d "%~dp0"
echo Only managed web terminals will stop. Collectors stay running.
.venv\Scripts\python.exe -B operator_local.py stop all
