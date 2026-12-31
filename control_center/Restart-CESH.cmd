@echo off
setlocal
cd /d "%~dp0"
.venv\Scripts\python.exe -B operator_local.py restart all
