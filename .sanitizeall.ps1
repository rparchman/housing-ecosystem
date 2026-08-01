# sanitize-all.ps1
$templatesPath = "C:\Users\ricki\housing-ecosystem\helm\housing-ecosystem\templates"
Get-ChildItem $templatesPath -Filter *.yaml | ForEach-Object {
    $file = $_.FullName
    Write-Host "Checking $file"
    try {
        & python - <<'PY' 2>$null
import sys,yaml
p = sys.argv[1]
with open(p,'r',encoding='utf-8') as f:
    s=f.read()
try:
    list(yaml.safe_load_all(s))
    print("VALID")
except Exception:
    print("INVALID")
PY $file | Out-String | ForEach-Object {
        if ($_ -match "INVALID") {
            Write-Host "Sanitizing $file"
            .\sanitize-file.ps1 $file
        } else {
            Write-Host "Already valid: $file"
        }
    }
} 
