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
    # NOTE: each $action scriptblock returns $true/$false (via `return`) —
    # it must NOT use PowerShell's `exit` keyword. `exit` terminates the
    # entire script process immediately, even from inside a scriptblock
    # invoked with `&`; it previously caused this script to die after the
    # very first step (git-clean) ran, silently skipping every check after
    # it, every time.
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    try {
        $ok = & $action
        if (-not $ok) {
            Write-Host "✖ $name failed" -ForegroundColor Red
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
    if (-not (Cmd-Exists git)) { Write-Host "git not found - skipping"; return $true }
    $status = git status --porcelain
    if ($status) { Write-Host "Uncommitted changes detected:"; Write-Host $status; return $false }
    return $true
}

$results['dotnet-build-test'] = Run-Step "dotnet build and test (if present)" {
    if (-not (Cmd-Exists dotnet)) { Write-Host "dotnet not found - skipping"; return $true }
    $sln = Get-ChildItem -Path . -Recurse -Filter *.sln -ErrorAction SilentlyContinue
    $csproj = Get-ChildItem -Path . -Recurse -Filter *.csproj -ErrorAction SilentlyContinue
    if ($sln -or $csproj) {
        dotnet build --no-restore
        if ($LASTEXITCODE -ne 0) { return $false }
        dotnet test --no-build --verbosity normal
        return ($LASTEXITCODE -eq 0)
    } else { Write-Host "No dotnet solution/project found - skipping"; return $true }
}

$results['npm-test'] = Run-Step "npm install and test (if package.json)" {
    if (-not (Test-Path package.json)) { Write-Host "package.json not found - skipping"; return $true }
    if (-not (Cmd-Exists npm)) { Write-Host "npm not found - skipping"; return $true }
    # `npm ci` REQUIRES a lockfile and fails outright without one. The root
    # package.json is a vestigial React Native manifest (scripts: android,
    # ios, start) with no lockfile and no matching source tree - the real
    # frontend is apps/web, checked separately by 'web-checks' below.
    # Skipping here rather than running `npm install` on purpose: installing
    # the React Native toolchain in CI costs minutes and verifies nothing.
    if (-not (Test-Path package-lock.json)) {
        Write-Host "No package-lock.json at repo root - skipping (apps/web is checked by 'web-checks')"
        return $true
    }
    npm ci
    if ($LASTEXITCODE -ne 0) { return $false }
    try {
        $pkg = Get-Content package.json -Raw | ConvertFrom-Json
        if ($pkg.scripts -and $pkg.scripts.PSObject.Properties.Name -contains 'test') {
            npm test
            return ($LASTEXITCODE -eq 0)
        } else { Write-Host "No npm test script - skipping tests"; return $true }
    } catch {
        Write-Host "Failed to parse package.json - skipping tests"; return $true
    }
}

$results['pytest'] = Run-Step "pytest (if Python tests present)" {
    if (-not (Cmd-Exists python) -and -not (Cmd-Exists py)) { Write-Host "python not found - skipping"; return $true }
    $py = if (Cmd-Exists py) { 'py' } elseif (Cmd-Exists python) { 'python' } else { $null }
    if (-not (Test-Path pytest.ini) -and -not (Test-Path tests) -and -not (Get-ChildItem -Recurse -Filter '*_test.py' -ErrorAction SilentlyContinue)) {
        Write-Host "No pytest/tests found - skipping"; return $true
    }
    & $py -m pytest -q
    return ($LASTEXITCODE -eq 0)
}

$results['eslint'] = Run-Step "ESLint (if configured)" {
    # Flat config only. ESLint 9 dropped .eslintrc.* support, so detecting
    # on `.eslintrc*` meant this step announced "configured", then invoked
    # an ESLint that could not read that config and failed 100% of the time.
    # The root .eslintrc.json also extended @react-native, a package this
    # repo does not install.
    $flatConfig = (Test-Path eslint.config.js) -or (Test-Path eslint.config.mjs) -or (Test-Path eslint.config.cjs)
    if (-not $flatConfig) {
        Write-Host "No root eslint.config.* - skipping (apps/web has its own, run by 'web-checks')"
        return $true
    }
    if (-not (Cmd-Exists npx)) { Write-Host "npx not found - skipping"; return $true }
    npx eslint . --max-warnings=0
    return ($LASTEXITCODE -eq 0)
}

# apps/web is a separate npm project (Vite + TypeScript) from the root
# React Native app, so the root-level npm-test/eslint checks above never
# touch it (its ESLint config is deliberately excluded from the root
# .eslintignore). Check it explicitly here instead.
$results['web-checks'] = Run-Step "apps/web install, lint, build" {
    if (-not (Test-Path apps/web/package.json)) { Write-Host "apps/web not found - skipping"; return $true }
    if (-not (Cmd-Exists npm)) { Write-Host "npm not found - skipping"; return $true }
    Push-Location apps/web
    try {
        npm install
        if ($LASTEXITCODE -ne 0) { return $false }
        npm run lint
        if ($LASTEXITCODE -ne 0) { return $false }
        npm run build
        return ($LASTEXITCODE -eq 0)
    } finally {
        Pop-Location
    }
}

$results['flake8'] = Run-Step "flake8 (if configured)" {
    if (-not (Cmd-Exists flake8)) { Write-Host "flake8 not found - skipping"; return $true }
    if (-not (Get-ChildItem -Recurse -Include *.py -ErrorAction SilentlyContinue)) { Write-Host "No Python files - skipping"; return $true }
    flake8
    return ($LASTEXITCODE -eq 0)
}

$results['shellcheck'] = Run-Step "shellcheck (if shell scripts present)" {
    if (-not (Cmd-Exists shellcheck)) { Write-Host "shellcheck not found - skipping"; return $true }
    if (-not (Get-ChildItem -Recurse -Include *.sh,*.bash -ErrorAction SilentlyContinue)) { Write-Host "No shell scripts - skipping"; return $true }
    $allOk = $true
    Get-ChildItem -Recurse -Include *.sh,*.bash | ForEach-Object {
        shellcheck $_.FullName
        if ($LASTEXITCODE -ne 0) { $allOk = $false }
    }
    return $allOk
}

$results['yamllint'] = Run-Step "yamllint (if YAML present)" {
    if (-not (Cmd-Exists yamllint)) { Write-Host "yamllint not found - skipping"; return $true }
    if (-not (Get-ChildItem -Recurse -Include *.yml,*.yaml -ErrorAction SilentlyContinue)) { Write-Host "No YAML files - skipping"; return $true }
    # yamllint is a Python program and prints file paths to stdout. On a
    # Windows runner stdout defaults to cp1252, so a path or a BOM outside
    # that codepage raises UnicodeEncodeError mid-run - which is exactly
    # what happened here, and the crash was still reported as PASS because
    # only $LASTEXITCODE was consulted and it had not been updated.
    $prevEncoding = $env:PYTHONIOENCODING
    $env:PYTHONIOENCODING = 'utf-8'
    $global:LASTEXITCODE = 0
    try {
        yamllint --format standard .
        $code = $LASTEXITCODE
    } finally {
        $env:PYTHONIOENCODING = $prevEncoding
    }
    if ($null -eq $code) {
        Write-Host "yamllint did not report an exit code - treating as failure rather than assuming success"
        return $false
    }
    return ($code -eq 0)
}

$results['helm-lint'] = Run-Step "helm lint (if Chart.yaml present)" {
    if (-not (Cmd-Exists helm)) { Write-Host "helm not found - skipping"; return $true }
    if (-not (Get-ChildItem -Recurse -Filter Chart.yaml -ErrorAction SilentlyContinue)) { Write-Host "No Helm charts - skipping"; return $true }
    $allOk = $true
    Get-ChildItem -Recurse -Filter Chart.yaml | ForEach-Object {
        $chartDir = Split-Path $_.FullName -Parent
        helm lint $chartDir
        if ($LASTEXITCODE -ne 0) { $allOk = $false }
    }
    return $allOk
}

$results['terraform'] = Run-Step "terraform fmt and validate (if terraform files)" {
    if (-not (Cmd-Exists terraform)) { Write-Host "terraform not found - skipping"; return $true }
    if (-not (Get-ChildItem -Recurse -Include *.tf -ErrorAction SilentlyContinue)) { Write-Host "No Terraform files - skipping"; return $true }
    terraform fmt -check -recursive
    if ($LASTEXITCODE -ne 0) { return $false }
    terraform init -backend=false
    if ($LASTEXITCODE -ne 0) { return $false }
    terraform validate
    return ($LASTEXITCODE -eq 0)
}

$results['docker-build'] = Run-Step "docker build (if Dockerfile present)" {
    if (-not (Cmd-Exists docker)) { Write-Host "docker not found - skipping"; return $true }
    # The CLI being installed does not mean a daemon is reachable. GitHub's
    # windows-latest runner ships the docker CLI with no Linux daemon, so
    # every build failed with "cannot find the file specified" - an
    # environment fact, not a broken Dockerfile. Probe before building.
    docker info 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Docker daemon not reachable - skipping image builds (CI builds them on ubuntu-latest)"
        return $true
    }
    $dockerfiles = Get-ChildItem -Recurse -Filter Dockerfile -ErrorAction SilentlyContinue
    if (-not $dockerfiles) { Write-Host "No Dockerfile found - skipping"; return $true }
    $allOk = $true
    foreach ($df in $dockerfiles) {
        # Build context is the REPO ROOT, not the Dockerfile's directory.
        # deployment/api/Dockerfile copies api/ and requirements.txt from
        # the root; with the directory as context those paths do not exist,
        # so this would have failed even with a working daemon. This matches
        # `context: .` in .github/workflows/cicd-housing-ecosystem.yml.
        docker build -f $df.FullName -t local-checks:latest .
        if ($LASTEXITCODE -ne 0) { $allOk = $false }
    }
    return $allOk
}

Write-Host "`n=== Checks summary ===" -ForegroundColor Yellow
$failed = $false
foreach ($k in $results.Keys) {
    $ok = $results[$k]
    if ($ok) { Write-Host "$k : PASS" -ForegroundColor Green } else { Write-Host "$k : FAIL" -ForegroundColor Red; $failed = $true }
}

if ($failed) { Write-Host "`nOne or more checks failed. Inspect the output above." -ForegroundColor Red; exit 1 } else { Write-Host "`nAll checks passed (or were not applicable)." -ForegroundColor Green; exit 0 }
