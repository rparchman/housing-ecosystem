Write-Host "=== Setting up US East 1 environment ==="

# 1. Create values-us-east-1.yaml
$valuesPath = "C:\Users\ricki\housing-ecosystem\helm\housing-ecosystem\values-us-east-1.yaml"
@"
global:
  imagePullSecrets:
    - name: ghcr_pull_secret

scheduler:
  replicas: 1
  imagePullSecrets:
    - name: ghcr_pull_secret

api:
  replicas: 2
  imagePullSecrets:
    - name: ghcr_pull_secret
"@ | Out-File -FilePath $valuesPath -Encoding utf8

Write-Host "Created values-us-east-1.yaml"

# 2. Lint chart
helm lint "C:\Users\ricki\housing-ecosystem\helm\housing-ecosystem"
Write-Host "Helm lint complete"

# 3. Deploy using region-specific values
helm upgrade housing-ecosystem-us-east-1 `
  "C:\Users\ricki\housing-ecosystem\helm\housing-ecosystem" `
  -n housing-us-east-1 `
  -f $valuesPath

Write-Host "Helm upgrade complete"

# 4. Show rollout status
kubectl rollout status deploy/housing-ecosystem-scheduler -n housing-us-east-1
kubectl rollout status deploy/housing-ecosystem-api -n housing-us-east-1

Write-Host "=== US East 1 environment setup complete ==="
