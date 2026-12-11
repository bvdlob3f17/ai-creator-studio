$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$NodeExe = $env:NODE_EXE
if (-not $NodeExe -or -not (Test-Path $NodeExe)) {
    $NodeCmd = Get-Command node.exe -ErrorAction SilentlyContinue
    if ($NodeCmd) { $NodeExe = $NodeCmd.Source }
}
if (-not $NodeExe -or -not (Test-Path $NodeExe)) {
    throw "node.exe not found; please install Node.js or set NODE_EXE"
}

Write-Host "[1/5] Building frontend (TypeScript + Vite)..."
Push-Location (Join-Path $Root "frontend")
try {
    & $NodeExe ./node_modules/typescript/bin/tsc --noEmit
    if ($LASTEXITCODE -ne 0) { throw "TypeScript check failed" }
    & $NodeExe ./node_modules/vite/bin/vite.js build
    if ($LASTEXITCODE -ne 0) { throw "Vite build failed" }
} finally {
    Pop-Location
}

Write-Host "[2/5] Stopping old AI Creator Studio & project uvicorn processes..."
Get-Process -Name "AI Creator Studio" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process | Where-Object {
    $_.ExecutablePath -like "*ai-creator-studio*backend\.venv\Scripts\python.exe" -and $_.CommandLine -like "*uvicorn*"
} | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 2

Write-Host "[3/5] Repacking Electron desktop app (win-unpacked)..."
Push-Location (Join-Path $Root "desktop")
try {
    $env:ELECTRON_MIRROR = "https://npmmirror.com/mirrors/electron/"
    & $NodeExe ./node_modules/electron-builder/cli.js --win dir
    if ($LASTEXITCODE -ne 0) { throw "electron-builder failed" }
} finally {
    Pop-Location
}

$ExePath = Join-Path $Root "desktop\release\win-unpacked\AI Creator Studio.exe"
if (-not (Test-Path $ExePath)) {
    throw "Desktop exe not found at $ExePath"
}

Write-Host "[4/5] Launching updated AI Creator Studio desktop app..."
Start-Process -FilePath $ExePath -WorkingDirectory $Root

Write-Host "[5/5] Waiting for backend http://127.0.0.1:8000/api/health ..."
$Healthy = $false
for ($i = 0; $i -lt 25; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            $Healthy = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 1
    }
}
if (-not $Healthy) {
    throw "Backend health check timed out on http://127.0.0.1:8000/api/health"
}

Write-Host "[OK] Desktop app & web backend are synced and running!"
