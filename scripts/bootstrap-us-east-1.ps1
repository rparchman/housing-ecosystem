Write-Host "=== Bootstrapping US East 1 Platform ==="

# Create namespace if missing
kubectl get ns housing-us-east-1 2>$null
if ($LASTEXITCODE -ne 0) {
    kubectl create ns housing-us-east-1
    Write-Host "Namespace created: housing-us-east-1"
}

# Apply global secrets
kubectl apply -f k8s/global/ghcr-pull-secret.yaml -n housing-us-east-1
Write-Host "Global pull secret applied"

# Apply global configmaps
kubectl apply -f k8s/global/config.yaml -n housing-us-east-1
Write-Host "Global config applied"

# Apply global RBAC
kubectl apply -f k8s/global/rbac.yaml -n housing-us-east-1
Write-Host "Global RBAC applied"

Write-Host "=== Platform bootstrap complete ==="
