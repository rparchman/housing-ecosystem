# ============================================
# OPS Confirmation Script (Stable Version)
# ============================================

# Determine script directory
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# Ensure ops directory exists
$OpsDir = Join-Path $ScriptDir "ops"
if (-not (Test-Path $OpsDir)) {
    New-Item -ItemType Directory -Path $OpsDir | Out-Null
}

# Log file
$logFile = Join-Path $OpsDir "ops-confirm.log"

function Log($msg) {
    Write-Host $msg
    Add-Content -Path $logFile -Value $msg
}

"=== OPS Confirmation Log ===`n" | Set-Content $logFile

Log "Starting OPS validation..."
Log ""

# Expected directories (relative names only)
$expectedDirs = @(
    "ops",
    "ops/ci",
    "ops/helm",
    "ops/scripts"
)

# Expected files (relative names only)
$expectedFiles = @(
    "ops/versioning-policy.md",
    "ops/ci/build-tag-promote.yml",
    "ops/ci/release-notes.ps1",
    "ops/ci/version-matrix.md",
    "ops/ci/rollback.ps1",
    "ops/helm/promotion-values.yaml",
    "ops/scripts/safety-checks.ps1",
    "ops/scripts/promote-version.ps1"
)

Log "Checking directories..."
foreach ($d in $expectedDirs) {
    $full = Join-Path $ScriptDir $d
    if (Test-Path $full) {
        Log "✔ Found directory: $d"
    } else {
        Log "❌ Missing directory: $d"
    }
}

Log ""
Log "Checking files..."
foreach ($f in $expectedFiles) {
    $full = Join-Path $ScriptDir $f
    if (Test-Path $full) {
        Log "✔ Found file: $f"
    } else {
        Log "❌ Missing file: $f"
    }
}

Log ""
Log "Validating promotion-values.yaml..."
$promotionValues = Join-Path $ScriptDir "ops/helm/promotion-values.yaml"
if (Test-Path $promotionValues) {
    $content = Get-Content $promotionValues -Raw
    if ($content -match "imageRepository" -and $content -match "version") {
        Log "✔ promotion-values.yaml OK"
    } else {
        Log "❌ promotion-values.yaml missing required keys"
    }
} else {
    Log "❌ promotion-values.yaml not found"
}

Log ""
Log "Validating safety-checks.ps1..."
$safety = Join-Path $ScriptDir "ops/scripts/safety-checks.ps1"
if (Test-Path $safety) {
    $content = Get-Content $safety -Raw
    if ($content -match "rollout status" -and $content -match "HealthUrl") {
        Log "✔ safety-checks.ps1 OK"
    } else {
        Log "❌ safety-checks.ps1 missing rollout or health logic"
    }
} else {
    Log "❌ safety-checks.ps1 not found"
}

Log ""
Log "Validating promote-version.ps1..."
$promote = Join-Path $ScriptDir "ops/scripts/promote-version.ps1"
if (Test-Path $promote) {
    $content = Get-Content $promote -Raw
    if ($content -match "helm upgrade" -and $content -match "api.version") {
        Log "✔ promote-version.ps1 OK"
    } else {
        Log "❌ promote-version.ps1 missing Helm version wiring"
    }
} else {
    Log "❌ promote-version.ps1 not found"
}

Log ""
Log "Validating CI workflow..."
$workflow = Join-Path $ScriptDir "ops/ci/build-tag-promote.yml"
if (Test-Path $workflow) {
    $content = Get-Content $workflow -Raw
    if ($content -match "build-tag" -and $content -match "deploy-staging" -and $content -match "deploy-prod") {
        Log "✔ CI workflow OK"
    } else {
        Log "❌ CI workflow missing required jobs"
    }
} else {
    Log "❌ CI workflow not found"
}

Log ""
Log "=== OPS Confirmation Complete ==="
Log "Log written to: $logFile"

Write-Host ""
Read-Host "Press ENTER to close"
