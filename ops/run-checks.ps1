<#
.SYNOPSIS
  Run a set of common CI and local checks and return nonzero on failure.

.DESCRIPTION
  Runs git cleanliness, dotnet/npm/python builds/tests, linters, YAML/Helm/Terraform checks,
  and Docker builds where applicable. Each check is skipped if the required tool or files
  are not present. Results are summarized at the end.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Continue'

function Cmd-Exists($name) { $null -ne (Get-Command $name -ErrorAction SilentlyContinue) }

function Run-Step($name, [scriptblock]$action) {
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    try {
        & $action
        if ($LASTEXITCODE -ne 0) {
            Write-Host "✖ $name failed (exit code $LASTEXITCODE)" -ForegroundColor Red
            return $false
        }
        Write-Host "✔ $name passed" -ForegroundColor Green
        return $true
    } catch {
        Write-Host "✖ $name errored: $($_.Exception.Message)" -ForegroundColor Red
        return $false
    }
}

$results = @{}

$results['git-clean'] = Run-Step "Git working tree clean" {
    if (-not (Cmd-Exists git)) { Write-Host "git not found - skipping"; exit 0 }
    $status = git status --porcelain
    if ($status) { Write-Host "Uncommitted changes detected:"; Write-Host $status; exit 1 }
    exit 0
}

$results['dotnet-build-test'] = Run-Step "dotnet build and test (if present)" {
    if (-not (Cmd-Exists dotnet)) { Write-Host "dotnet not found - skipping"; exit 0 }
    $sln = Get-ChildItem -Path . -Recurse -Filter *.sln -ErrorAction SilentlyContinue
    $csproj = Get-ChildItem -Path . -Recurse -Filter *.csproj -ErrorAction SilentlyContinue
    if ($sln -or $csproj) {
        dotnet build --no-restore
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        dotnet test --no-build --verbosity normal
        exit $LASTEXITCODE
    } else { Write-Host "No dotnet solution/project found - skipping"; exit 0 }
}

$results['npm-test'] = Run-Step "npm install and test (if package.json)" {
    if (-not (Test-Path package.json)) { Write-Host "package.json not found - skipping"; exit 0 }
    if (-not (Cmd-Exists npm)) { Write-Host "npm not found - skipping"; exit 0 }
    npm ci
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    try {
        $pkg = Get-Content package.json -Raw | ConvertFrom-Json
        if ($pkg.scripts -and $pkg.scripts.PSObject.Properties.Name -contains 'test') {
            npm test
            exit $LASTEXITCODE
        } else { Write-Host "No npm test script - skipping tests"; exit 0 }
    } catch {
        Write-Host "Failed to parse package.json - skipping tests"; exit 0
    }
}

$results['pytest'] = Run-Step "pytest (if Python tests present)" {
    if (-not (Cmd-Exists python) -and -not (Cmd-Exists py)) { Write-Host "python not found - skipping"; exit 0 }
    $py = if (Cmd-Exists py) { 'py' } elseif (Cmd-Exists python) { 'python' } else { $null }
    if (-not (Test-Path pytest.ini) -and -not (Test-Path tests) -and -not (Get-ChildItem -Recurse -Filter '*_test.py' -ErrorAction SilentlyContinue)) {
        Write-Host "No pytest/tests found - skipping"; exit 0
    }
    & $py -m pytest -q
    exit $LASTEXITCODE
}

$results['eslint'] = Run-Step "ESLint (if configured)" {
    $eslintConfigured = Test-Path .eslintrc* -or (Test-Path package.json -and (Get-Content package.json -Raw | Select-String '"eslint"'))
    if (-not $eslintConfigured) { Write-Host "ESLint not configured - skipping"; exit 0 }
    if (-not (Cmd-Exists npx)) { Write-Host "npx not found - skipping"; exit 0 }
    npx eslint . --max-warnings=0
    exit $LASTEXITCODE
}

$results['flake8'] = Run-Step "flake8 (if configured)" {
    if (-not (Cmd-Exists flake8)) { Write-Host "flake8 not found - skipping"; exit 0 }
    if (-not (Get-ChildItem -Recurse -Include *.py -ErrorAction SilentlyContinue)) { Write-Host "No Python files - skipping"; exit 0 }
    flake8
    exit $LASTEXITCODE
}

$results['shellcheck'] = Run-Step "shellcheck (if shell scripts present)" {
    if (-not (Cmd-Exists shellcheck)) { Write-Host "shellcheck not found - skipping"; exit 0 }
    if (-not (Get-ChildItem -Recurse -Include *.sh,*.bash -ErrorAction SilentlyContinue)) { Write-Host "No shell scripts - skipping"; exit 0 }
    Get-ChildItem -Recurse -Include *.sh,*.bash | ForEach-Object { shellcheck $_.FullName; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }
    exit 0
}

$results['yamllint'] = Run-Step "yamllint (if YAML present)" {
    if (-not (Cmd-Exists yamllint)) { Write-Host "yamllint not found - skipping"; exit 0 }
    if (-not (Get-ChildItem -Recurse -Include *.yml,*.yaml -ErrorAction SilentlyContinue)) { Write-Host "No YAML files - skipping"; exit 0 }
    yamllint .
    exit $LASTEXITCODE
}

$results['helm-lint'] = Run-Step "helm lint (if Chart.yaml present)" {
    if (-not (Cmd-Exists helm)) { Write-Host "helm not found - skipping"; exit 0 }
    if (-not (Get-ChildItem -Recurse -Filter Chart.yaml -ErrorAction SilentlyContinue)) { Write-Host "No Helm charts - skipping"; exit 0 }
    Get-ChildItem -Recurse -Filter Chart.yaml | ForEach-Object {
        $chartDir = Split-Path $_.FullName -Parent
        helm lint $chartDir
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    exit 0
}

$results['terraform'] = Run-Step "terraform fmt and validate (if terraform files)" {
    if (-not (Cmd-Exists terraform)) { Write-Host "terraform not found - skipping"; exit 0 }
    if (-not (Get-ChildItem -Recurse -Include *.tf -ErrorAction SilentlyContinue)) { Write-Host "No Terraform files - skipping"; exit 0 }
    terraform fmt -check -recursive
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    terraform init -backend=false
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    terraform validate
    exit $LASTEXITCODE
}

$results['docker-build'] = Run-Step "docker build (if Dockerfile present)" {
    if (-not (Cmd-Exists docker)) { Write-Host "docker not found - skipping"; exit 0 }
    $dockerfiles = Get-ChildItem -Recurse -Filter Dockerfile -ErrorAction SilentlyContinue
    if (-not $dockerfiles) { Write-Host "No Dockerfile found - skipping"; exit 0 }
    foreach ($df in $dockerfiles) {
        $context = Split-Path $df.FullName -Parent
        docker build -f $df.FullName -t local-checks:latest $context
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    exit 0
}

Write-Host "`n=== Checks summary ===" -ForegroundColor Yellow
$failed = $false
foreach ($k in $results.Keys) {
    $ok = $results[$k]
    if ($ok) { Write-Host "$k : PASS" -ForegroundColor Green } else { Write-Host "$k : FAIL/SKIPPED" -ForegroundColor Red; $failed = $true }
}

if ($failed) { Write-Host "`nOne or more checks failed or were skipped. Inspect the output above." -ForegroundColor Red; exit 1 } else { Write-Host "`nAll checks passed (or were not applicable)." -ForegroundColor Green; exit 0 }
