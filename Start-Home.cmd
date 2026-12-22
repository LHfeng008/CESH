@echo off
setlocal
cd /d "%~dp0"
python -B migration\home.py center
if errorlevel 1 pause
