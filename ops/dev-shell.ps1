# Prepares a PowerShell session for working on this repo: activates the
# virtualenv and exports DATABASE_URL.
#
# DOT-SOURCE it so the changes land in your shell rather than a child
# process that exits immediately:
#
#     . .\ops\dev-shell.ps1
#
# (the leading dot and space are required - running `.\ops\dev-shell.ps1`
# will appear to work and leave your session unchanged.)
#
# Port 5433, not 5432: this machine also runs a native Windows PostgreSQL
# service on 5432, and connections to it fail authentication in a way that
# looks exactly like a wrong password. See the comment in docker-compose.yml.
#
# KEEP THIS FILE PURE ASCII. Windows PowerShell 5.1 decodes .ps1 as
# Windows-1252 unless the file has a UTF-8 BOM. A UTF-8 em dash then decodes
# to three characters ending in 0x94, which is a curly closing quote - and
# PowerShell accepts curly quotes as string delimiters. One em dash in a
# comment opens a string that swallows the rest of the script, producing
# "The string is missing the terminator" errors pointing at unrelated lines.

$repo = Split-Path -Parent $PSScriptRoot

$venv = Join-Path $repo ".venv\Scripts\Activate.ps1"
if (Test-Path $venv) {
    & $venv
    Write-Host "venv activated" -ForegroundColor Green
} else {
    Write-Host "no .venv found at $venv" -ForegroundColor Yellow
}

$env:DATABASE_URL = "postgresql://housing:Deeznuff1@127.0.0.1:5433/housing"
Write-Host "DATABASE_URL set (127.0.0.1:5433)" -ForegroundColor Green

# Fail loudly here rather than halfway through a migration.
$running = docker ps --filter "name=housing_db" --filter "status=running" --format "{{.Names}}"
if ([string]::IsNullOrWhiteSpace($running)) {
    Write-Host "housing_db is NOT running - run: docker compose up -d db" -ForegroundColor Yellow
} else {
    Write-Host "housing_db running" -ForegroundColor Green
}
