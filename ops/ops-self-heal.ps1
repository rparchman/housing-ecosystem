# ============================================
# OPS Self-Heal (Template-Based, Unbreakable)
# ============================================

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "Script directory: $ScriptDir"

# Directories to ensure
$dirs = @(
    "ops",
    "ops/ci",
    "ops/helm",
    "ops/scripts",
    "ops/templates"
)

foreach ($d in $dirs) {
    $full = Join-Path $ScriptDir $d
    if (-not (Test-Path $full)) {
        New-Item -ItemType Directory -Path $full | Out-Null
        Write-Host "Created directory: $d"
    } else {
        Write-Host "Directory exists: $d"
    }
}

# Helper: copy template into final location
function RestoreFile($templateName, $targetRelativePath) {
    $templatePath = Join-Path $ScriptDir ("ops/templates/" + $templateName)
    $targetPath   = Join-Path $ScriptDir $targetRelativePath

    if (-not (Test-Path $templatePath)) {
        Write-Host "❌ Missing template: $templateName"
        return
    }

    Copy-Item -Path $templatePath -Destination $targetPath -Force
    Write-Host "✔ Restored: $targetRelativePath"
}

Write-Host ""
Write-Host "=== Restoring OPS Files from Templates ==="

RestoreFile "versioning-policy.md.txt"        "ops/versioning-policy.md"
RestoreFile "build-tag-promote.yml.txt"       "ops/ci/build-tag-promote.yml"
RestoreFile "promotion-values.yaml.txt"       "ops/helm/promotion-values.yaml"
RestoreFile "safety-checks.ps1.txt"           "ops/scripts/safety-checks.ps1"
RestoreFile "promote-version.ps1.txt"         "ops/scripts/promote-version.ps1"
RestoreFile "rollback.ps1.txt"                "ops/ci/rollback.ps1"
RestoreFile "release-notes.ps1.txt"           "ops/ci/release-notes.ps1"
RestoreFile "version-matrix.md.txt"           "ops/ci/version-matrix.md"

Write-Host "`n=== OPS Self-Heal Complete ==="
Read-Host "Press ENTER to close"
