@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set "PY=python"
where py >nul 2>&1
if not errorlevel 1 set "PY=py -3"
%PY% -c "import sys; assert sys.version_info >= (3,10)"
if errorlevel 1 (
 echo Please install Python 3.10 or newer from python.org
 pause
 exit /b 1
)
%PY% radar.py
pause
