<#
.SYNOPSIS
  Launch (or refresh) the apps/web Vite dev server and open it in the browser.

.DESCRIPTION
  Frees port 5173 if something is already listening on it (a stale/previous
  dev server), installs node_modules if missing, then starts `npm run dev`
  and opens the browser once the server is ready. Run from anywhere in the
  repo; the script resolves apps/web relative to its own location.

.PARAMETER Port
  Dev server port. Defaults to 5173 (must match apps/web/vite.config.ts).

.PARAMETER Path
  Path to open once the server is up. Defaults to /parcels, the only page
  that currently fetches real data.
#>

param(
    [int]$Port = 5173,
    [string]$Path = "/parcels"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$webDir = Join-Path $repoRoot "apps/web"

if (-not (Test-Path (Join-Path $webDir "package.json"))) {
    Write-Host "apps/web/package.json not found under $webDir" -ForegroundColor Red
    exit 1
}

# Free the port if a previous dev server is still holding it.
$existing = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    $pids = $existing.OwningProcess | Sort-Object -Unique
    foreach ($procId in $pids) {
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($proc) {
            Write-Host "Stopping process holding port $Port : $($proc.ProcessName) (PID $procId)" -ForegroundColor Yellow
            Stop-Process -Id $procId -Force
        }
    }
    Start-Sleep -Seconds 1
}

Push-Location $webDir
try {
    if (-not (Test-Path "node_modules")) {
        Write-Host "node_modules missing - running npm install..." -ForegroundColor Cyan
        npm install
        if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
    }

    Write-Host "Starting Vite dev server on port $Port..." -ForegroundColor Cyan
    $devProcess = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev -- --port $Port" -PassThru -NoNewWindow

    $url = "http://localhost:$Port$Path"
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        try {
            $response = Invoke-WebRequest -Uri "http://localhost:$Port" -UseBasicParsing -TimeoutSec 1
            if ($response.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
    }

    if ($ready) {
        Write-Host "Dev server ready - opening $url" -ForegroundColor Green
        Start-Process $url
    } else {
        Write-Host "Dev server did not respond within 30s - check the npm output above." -ForegroundColor Red
    }

    Write-Host "`nPress Ctrl+C to stop the dev server." -ForegroundColor Yellow
    Wait-Process -Id $devProcess.Id
} finally {
    Pop-Location
}
