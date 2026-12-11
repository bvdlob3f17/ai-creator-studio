@echo off
cd /d "%~dp0"
if not exist "backend\.venv\Scripts\python.exe" (
  echo [Init] Creating Python venv and installing dependencies...
  python -m venv backend\.venv
  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
)
if not exist "frontend\dist\index.html" (
  echo [Init] Building frontend...
  pushd frontend
  if not exist "node_modules" call npm.cmd install --no-audit --no-fund
  call npm.cmd run build
  popd
)
if exist "desktop\release\win-unpacked\AI Creator Studio.exe" (
  start "" "%~dp0desktop\release\win-unpacked\AI Creator Studio.exe"
  exit /b 0
)
if not exist "desktop\node_modules\electron\dist\electron.exe" (
  echo [Init] Installing Electron runtime...
  pushd desktop
  set ELECTRON_MIRROR=https://npmmirror.com/mirrors/electron/
  call npm.cmd install --no-audit --no-fund
  popd
)
start "" "%~dp0desktop\node_modules\electron\dist\electron.exe" "%~dp0desktop"
exit /b 0
