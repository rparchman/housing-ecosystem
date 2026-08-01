$templatesPath = "C:\Users\ricki\housing-ecosystem\helm\housing-ecosystem\templates"

Write-Host "Sanitizing Helm templates..."

Get-ChildItem $templatesPath -Filter *.yaml | ForEach-Object {
    $file = $_.FullName
    $lines = Get-Content $file

    $cleanLines = @()
    $yamlEnded = $false

    foreach ($line in $lines) {

        # If the line contains garbage metadata, stop copying
        if ($line -match "edge_all_open_tabs" -or
            $line -match "<WebsiteContent_" -or
            $line -match "IsCurrent" -or
            $line -match "tabId" -or
            $line -match "pageTitle" -or
            $line -match "pageUrl") {

            $yamlEnded = $true
        }

        if (-not $yamlEnded) {
            $cleanLines += $line
        }
    }

    if ($yamlEnded) {
        Write-Host "Cleaning: $file"
        Set-Content -Path $file -Value $cleanLines -Encoding UTF8
    }
}

Write-Host "Sanitization complete."
