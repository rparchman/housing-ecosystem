# Minimal ops-confirm.ps1 (fixed to resolve repo root relative to script)
Write-Host "ops-confirm: basic repository checks" -ForegroundColor Cyan

# Script directory and repo root (script lives in repoRoot\ops)
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot  = Split-Path -Parent $ScriptDir

Write-Host "Script directory: $ScriptDir"
Write-Host "Repo root: $RepoRoot"

# Paths to check (absolute)
$need = @(
    (Join-Path $RepoRoot 'ops\ci'),
    (Join-Path $RepoRoot 'ops\helm'),
    (Join-Path $RepoRoot 'ops\scripts'),
    (Join-Path $RepoRoot 'ops\templates')
)

foreach ($d in $need) {
    if (Test-Path $d) {
        Write-Host "OK: $d" -ForegroundColor Green
    } else {
        Write-Host "MISSING: $d" -ForegroundColor Red
    }
}

# Check for a few restored files (absolute)
$files = @(
    (Join-Path $RepoRoot 'ops\ci\build-tag-promote.yml'),
    (Join-Path $RepoRoot 'ops\scripts\promote-version.ps1'),
    (Join-Path $RepoRoot 'ops\versioning-policy.md')
)

foreach ($f in $files) {
    if (Test-Path $f) {
        Write-Host "Found: $f" -ForegroundColor Green
    } else {
        Write-Host "Not found: $f" -ForegroundColor Yellow
    }
}

Write-Host "ops-confirm complete."
