<#
.SYNOPSIS
    One-click startup script for IncidentPilot AI live hackathon demo (Windows).
    Starts the FastAPI backend (port 8000) and Vite frontend (port 5173) and leaves both running.
#>
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$LogsDir = Join-Path $Root "logs"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

New-Item -ItemType Directory -Force -Path $LogsDir | Out-Null

Write-Host "=== IncidentPilot AI Demo Startup ===" -ForegroundColor Cyan

# 1. Prerequisites
if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] Backend virtual environment not found at $VenvPython" -ForegroundColor Red
    Write-Host "Run: cd backend; python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt"
    exit 1
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Host "[ERROR] npm not found. Please install Node.js." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "[INFO] Installing frontend dependencies..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    npm install
    Pop-Location
}

# 2. Check environment configuration (never print secret values)
$EnvFile = Join-Path $BackendDir ".env"
if (-not (Test-Path $EnvFile)) {
    Write-Host "[WARN] backend/.env not found. Copying from .env.example (optional integrations will run in fallback mode)." -ForegroundColor Yellow
    Copy-Item (Join-Path $Root ".env.example") $EnvFile
}
$EnvLines = Get-Content $EnvFile | Where-Object { $_ -match "^[^#=]+=.+" }
$SetKeys = $EnvLines | ForEach-Object { ($_ -split "=", 2)[0].Trim() }
foreach ($k in @("OLOSTEP_API_KEY", "CYBERWAVE_API_KEY", "LLM_API_KEY", "ANTHROPIC_API_KEY", "DATABASE_URL", "REDIS_URL")) {
    if ($SetKeys -contains $k) {
        Write-Host "  [OK] $k is configured" -ForegroundColor Green
    } else {
        Write-Host "  [--] $k not set (using local/deterministic fallback)" -ForegroundColor DarkGray
    }
}

# 3. Stop stale listeners on 8000 / 5173 if any
foreach ($port in @(8000, 5173)) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        Write-Host "[INFO] Stopping existing process on port $port (PID $($conn.OwningProcess))..." -ForegroundColor Yellow
        Stop-Process -Id $conn.OwningProcess -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 500
    }
}

# 4. Start Backend (FastAPI / Uvicorn)
$BackendOut = Join-Path $LogsDir "backend.log"
$BackendErr = Join-Path $LogsDir "backend.err.log"
Write-Host "[INFO] Starting FastAPI backend on http://localhost:8000 ..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000" `
    -WorkingDirectory $BackendDir `
    -RedirectStandardOutput $BackendOut `
    -RedirectStandardError $BackendErr `
    -WindowStyle Hidden `
    -PassThru

# 5. Start Frontend (Vite)
$FrontendOut = Join-Path $LogsDir "frontend.log"
$FrontendErr = Join-Path $LogsDir "frontend.err.log"
Write-Host "[INFO] Starting Vite frontend on http://localhost:5173 ..." -ForegroundColor Cyan
$FrontendProc = Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c", "npm run dev -- --host 0.0.0.0 --port 5173" `
    -WorkingDirectory $FrontendDir `
    -RedirectStandardOutput $FrontendOut `
    -RedirectStandardError $FrontendErr `
    -WindowStyle Hidden `
    -PassThru

# 6. Wait for health checks (allow up to 90s on cold start for IsolationForest baseline training)
$BackendReady = $false
for ($i = 0; $i -lt 90; $i++) {
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        if ($resp.status) { $BackendReady = $true; break }
    } catch {
        Start-Sleep -Seconds 1
    }
}
if (-not $BackendReady) {
    Write-Host "[ERROR] Backend failed to become healthy. Check logs:" -ForegroundColor Red
    Write-Host "  $BackendErr"
    Get-Content $BackendErr -Tail 30 -ErrorAction SilentlyContinue
    exit 1
}

$FrontendReady = $false
for ($i = 0; $i -lt 20; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:5173" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) { $FrontendReady = $true; break }
    } catch {
        Start-Sleep -Seconds 1
    }
}
if (-not $FrontendReady) {
    Write-Host "[ERROR] Frontend failed to respond on port 5173. Check logs:" -ForegroundColor Red
    Write-Host "  $FrontendErr"
    Get-Content $FrontendErr -Tail 30 -ErrorAction SilentlyContinue
    exit 1
}

Write-Host ""
Write-Host "=== IncidentPilot AI is RUNNING ===" -ForegroundColor Green
Write-Host "  Frontend URL:       http://localhost:5173" -ForegroundColor White
Write-Host "  Backend Health URL: http://localhost:8000/api/health" -ForegroundColor White
Write-Host "  API Docs (Swagger): http://localhost:8000/docs" -ForegroundColor White
Write-Host "  Backend PID:        $($BackendProc.Id)" -ForegroundColor Gray
Write-Host "  Frontend PID:       $($FrontendProc.Id)" -ForegroundColor Gray
Write-Host "  Logs directory:     $LogsDir" -ForegroundColor Gray
Write-Host ""
Write-Host "Open http://localhost:5173 in your browser and click 'START DEMO INCIDENT' to begin." -ForegroundColor Cyan
