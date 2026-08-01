$templatesPath = "C:\Users\ricki\housing-ecosystem\helm\housing-ecosystem\templates"

Write-Host "Scanning templates for Edge metadata corruption..."

Get-ChildItem $templatesPath -Filter *.yaml | ForEach-Object {
    $file = $_.FullName
    $content = Get-Content $file

    # Find the first line containing the unwanted metadata
    $badLineIndex = $content.FindIndex({ $_ -match "edge_all_open_tabs" -or $_ -match "# User's Edge browser tabs metadata" })

    if ($badLineIndex -ge 0) {
        Write-Host "Cleaning file: $file"

        # Keep only the lines BEFORE the corrupted metadata
        $cleanContent = $content[0..($badLineIndex - 1)]

        # Write cleaned content back to file
        Set-Content -Path $file -Value $cleanContent -Encoding UTF8
    }
}

Write-Host "Cleanup complete. All Edge metadata removed."
