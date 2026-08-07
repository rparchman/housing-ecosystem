# OPS Self-Heal (Template-Based, Robust)
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot  = Split-Path -Parent $ScriptDir

Write-Host "Script directory: $ScriptDir"
Write-Host "Repo root: $RepoRoot"

# Directories to ensure under repoRoot\ops
$opsRoot = Join-Path $RepoRoot 'ops'
$dirs = @(
  $opsRoot,
  (Join-Path $opsRoot 'ci'),
  (Join-Path $opsRoot 'helm'),
  (Join-Path $opsRoot 'scripts'),
  (Join-Path $opsRoot 'templates')
)

foreach ($d in $dirs) {
  if (-not (Test-Path $d)) {
    New-Item -ItemType Directory -Path $d | Out-Null
    Write-Host "Created directory: $d"
  } else {
    Write-Host "Directory exists: $d"
  }
}

function RestoreFile($templateName, $targetRelativePath) {
  $templatePath = Join-Path (Join-Path $opsRoot 'templates') $templateName
  $targetPath   = Join-Path $opsRoot $targetRelativePath

  if (-not (Test-Path $templatePath)) {
    Write-Host "❌ Missing template: $templateName"
    return
  }

  Copy-Item -Path $templatePath -Destination $targetPath -Force
  Write-Host "✔ Restored: $targetRelativePath"
}

Write-Host "`n=== Restoring OPS Files from Templates ==="
RestoreFile "versioning-policy.md.txt"        "versioning-policy.md"
RestoreFile "build-tag-promote.yml.txt"       "ci/build-tag-promote.yml"
RestoreFile "promotion-values.yaml.txt"       "helm/promotion-values.yaml"
RestoreFile "safety-checks.ps1.txt"           "scripts/safety-checks.ps1"
RestoreFile "promote-version.ps1.txt"         "scripts/promote-version.ps1"
RestoreFile "rollback.ps1.txt"                "ci/rollback.ps1"
RestoreFile "release-notes.ps1.txt"           "ci/release-notes.ps1"
RestoreFile "version-matrix.md.txt"           "ci/version-matrix.md"

Write-Host "`n=== OPS Self-Heal Complete ==="
Read-Host "Press ENTER to close"
