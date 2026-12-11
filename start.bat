@echo off
cd /d "%~dp0"
if not exist "backend\.venv\Scripts\python.exe" (
  echo [Init] Creating Python venv and installing dependencies...
  python -m venv backend\.venv
  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
)
"backend\.venv\Scripts\python.exe" "scripts\launcher.py" start %*
