@echo off
cd /d "%~dp0"
set "TB_PY=top_bottom\.venv\Scripts\python.exe"
if not exist "%TB_PY%" set "TB_PY=.venv\Scripts\python.exe"
if not exist "%TB_PY%" (
  echo Run the TopBottom installation script first.
  pause
  exit /b 1
)
"%TB_PY%" -m top_bottom.serve start --wci
if errorlevel 1 pause
