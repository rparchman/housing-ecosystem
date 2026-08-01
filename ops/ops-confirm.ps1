# Minimal ops-confirm.ps1
Write-Host "ops-confirm: basic repository checks" -ForegroundColor Cyan
$root = (Resolve-Path ..).Path
Write-Host "Repo root: $root"
# Check for key directories
$need = @(".\ops\ci", ".\ops\helm", ".\ops\scripts", ".\ops\templates")
foreach ($d in $need) {
    if (Test-Path $d) { Write-Host "OK: $d" -ForegroundColor Green } else { Write-Host "MISSING: $d" -ForegroundColor Red }
}
# Check for a few restored files
$files = @(".\ops\ci\build-tag-promote.yml", ".\ops\scripts\promote-version.ps1", ".\ops\versioning-policy.md")
foreach ($f in $files) {
    if (Test-Path $f) { Write-Host "Found: $f" -ForegroundColor Green } else { Write-Host "Not found: $f" -ForegroundColor Yellow }
}
Write-Host "ops-confirm complete."
