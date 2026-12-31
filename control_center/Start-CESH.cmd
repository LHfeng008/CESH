@echo off
setlocal
cd /d "%~dp0"
.venv\Scripts\python.exe -B dependencies.py start || exit /b 1
.venv\Scripts\python.exe -B operator_local.py start all || exit /b 1
.venv\Scripts\python.exe -B alpha_start.py
start "" http://127.0.0.1:8765/
