$chartPath = "C:\Users\ricki\housing-ecosystem\helm\housing-ecosystem\templates"

Write-Host "Fixing Helm template names in: $chartPath"

# Patterns to replace (old → new)
$replacements = @{
    # Secrets
    "housing-ecosystem-api-secrets"       = "{{ .Release.Name }}-api-secrets"
    "housing-ecosystem-scheduler-secrets" = "{{ .Release.Name }}-scheduler-secrets"

    # ConfigMaps
    "housing-ecosystem-api-config"        = "{{ .Release.Name }}-api-config"
    "housing-ecosystem-scheduler-config"  = "{{ .Release.Name }}-scheduler-config"

    # Services
    "housing-ecosystem-api-service"       = "{{ .Release.Name }}-api-service"

    # Ingress
    "housing-ecosystem-api-ingress"       = "{{ .Release.Name }}-api-ingress"
    "housing-ecosystem-ingress"           = "{{ .Release.Name }}-ingress"

    # Deployment names
    "housing-ecosystem-api"               = "{{ .Release.Name }}-api"
    "housing-ecosystem-scheduler"         = "{{ .Release.Name }}-scheduler"
}

Get-ChildItem $chartPath -Filter *.yaml | ForEach-Object {
    $file = $_.FullName
    $content = Get-Content $file -Raw

    foreach ($old in $replacements.Keys) {
        $new = $replacements[$old]
        if ($content -match [regex]::Escape($old)) {
            Write-Host "Updating $old → $new in $file"
            $content = $content -replace [regex]::Escape($old), $new
        }
    }

    Set-Content -Path $file -Value $content -Encoding UTF8
}

Write-Host "Template name fixes complete."
