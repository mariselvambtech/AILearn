<#
.SYNOPSIS
    Automated GCP Secret Manager & Cloud Run deployment script for WebAI Platform.
.DESCRIPTION
    1. Reads secrets silently from local .env files without printing values.
    2. Creates/updates GCP Secret Manager secrets in project 'webai-browseruse'.
    3. Builds & deploys 'webai-api-server' and 'webai-dashboard-brain' to 'asia-south1'
       with strict --min-instances 0 and --max-instances caps.
#>
[CmdletBinding()]
param(
    [string]$ProjectId = "webai-browseruse",
    [string]$Region = "asia-south1",
    [string]$BucketName = "webai-enterprise-artifacts-demo",
    [string]$ApiServiceAccount = "",
    [string]$DashboardServiceAccount = "",
    [string]$CorsOrigins = "http://localhost:8080,http://127.0.0.1:8080,https://webai-dashboard-brain-121130827270.asia-south1.run.app"
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ApiServiceAccount)) {
    $ApiServiceAccount = "webai-api-sa@$ProjectId.iam.gserviceaccount.com"
}
if ([string]::IsNullOrWhiteSpace($DashboardServiceAccount)) {
    $DashboardServiceAccount = "webai-dashboard-sa@$ProjectId.iam.gserviceaccount.com"
}

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ApiEnvPath = Join-Path $RepoRoot "webai_api_server\.env"
$LocalEnvPath = Join-Path $RepoRoot "webai_local_server\.env"
$RootEnvPath = Join-Path $RepoRoot ".env"

function Read-DotEnvFile {
    param([string]$Path)
    $map = @{}
    if (-not (Test-Path $Path)) { return $map }
    foreach ($line in Get-Content -Path $Path -Encoding UTF8) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#")) { continue }
        $idx = $trimmed.IndexOf("=")
        if ($idx -lt 1) { continue }
        $k = $trimmed.Substring(0, $idx).Trim()
        $v = $trimmed.Substring($idx + 1).Trim().Trim('"').Trim("'")
        $map[$k] = $v
    }
    return $map
}

function Upsert-GcpSecret {
    param(
        [string]$SecretName,
        [string]$SecretValue
    )
    if ([string]::IsNullOrWhiteSpace($SecretValue)) {
        Write-Host "  [skip] $SecretName not found in local .env files"
        return
    }

    $exists = $false
    try {
        & gcloud secrets describe $SecretName --project $ProjectId 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $exists = $true }
    }
    catch {
        $exists = $false
    }

    if (-not $exists) {
        & gcloud secrets create $SecretName --replication-policy="automatic" --project $ProjectId | Out-Null
    }

    # Pipe secret via stdin so the value is never exposed in process args or console output
    $SecretValue | & gcloud secrets versions add $SecretName --data-file=- --project $ProjectId | Out-Null
    Write-Host "  [ok] Synced Secret Manager secret: $SecretName"
}

function Grant-SecretAccessor {
    param(
        [string]$SecretName,
        [string]$ServiceAccount
    )
    & gcloud secrets describe $SecretName --project $ProjectId 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  [skip] Secret IAM binding skipped (secret missing): $SecretName"
        return
    }
    & gcloud secrets add-iam-policy-binding $SecretName `
        --member="serviceAccount:$ServiceAccount" `
        --role="roles/secretmanager.secretAccessor" `
        --project $ProjectId | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Failed to bind secretAccessor on $SecretName for $ServiceAccount" }
    Write-Host "  [ok] Bound secretAccessor on $SecretName -> $ServiceAccount"
}

function Resolve-LifecycleFile {
    param([string]$FileName)
    foreach ($dir in @($RepoRoot, (Get-Location).Path)) {
        $candidate = Join-Path $dir $FileName
        if (Test-Path $candidate -PathType Leaf) {
            return $candidate
        }
    }
    return $null
}

Write-Host "=== WebAI Cloud Run Deployment ($ProjectId / $Region) ==="
& gcloud config set project $ProjectId | Out-Null
& gcloud services enable run.googleapis.com secretmanager.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com --project $ProjectId | Out-Null

$envValues = @{}
foreach ($p in @($RootEnvPath, $LocalEnvPath, $ApiEnvPath)) {
    $parsed = Read-DotEnvFile -Path $p
    foreach ($entry in $parsed.GetEnumerator()) {
        if (-not [string]::IsNullOrWhiteSpace($entry.Value)) {
            $envValues[$entry.Key] = $entry.Value
        }
    }
}

Write-Host "`n[1/4] Syncing secrets to GCP Secret Manager..."
$secretMappings = [ordered]@{
    "WEBAI_DATABASE_URL"    = $envValues["DATABASE_URL"]
    "WEBAI_ENCRYPTION_KEY"  = $envValues["ENCRYPTION_KEY"]
    "SUPABASE_URL"          = $envValues["SUPABASE_URL"]
    "SUPABASE_ANON_KEY"     = $envValues["SUPABASE_ANON_KEY"]
    "WEBAI_DEFAULT_API_KEY" = $envValues["WEBAI_DEFAULT_API_KEY"]
    "WORKER_API_KEY"        = $envValues["WORKER_API_KEY"]
    "GEMINI_API_KEY"        = $envValues["GEMINI_API_KEY"]
    "KIMI_API_KEY"          = $envValues["KIMI_API_KEY"]
}

foreach ($item in $secretMappings.GetEnumerator()) {
    Upsert-GcpSecret -SecretName $item.Key -SecretValue $item.Value
}

Write-Host "`n[1b/4] Applying least-privilege secret, bucket IAM & lifecycle bindings..."
foreach ($apiSecret in @("WEBAI_DATABASE_URL", "WEBAI_ENCRYPTION_KEY")) {
    Grant-SecretAccessor -SecretName $apiSecret -ServiceAccount $ApiServiceAccount
}
foreach ($dashSecret in @("SUPABASE_URL", "SUPABASE_ANON_KEY", "WEBAI_DEFAULT_API_KEY", "WORKER_API_KEY", "GEMINI_API_KEY", "KIMI_API_KEY")) {
    Grant-SecretAccessor -SecretName $dashSecret -ServiceAccount $DashboardServiceAccount
}

& gcloud storage buckets add-iam-policy-binding "gs://$BucketName" `
    --member="serviceAccount:$DashboardServiceAccount" `
    --role="roles/storage.objectUser" `
    --project $ProjectId | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Failed to bind storage.objectUser on gs://$BucketName for $DashboardServiceAccount" }
Write-Host "  [ok] Bound storage.objectUser on gs://$BucketName -> $DashboardServiceAccount"

$lifecycleTargets = [ordered]@{
    "lifecycle_artifacts.json"       = "webai-enterprise-artifacts-demo"
    "lifecycle_build.json"           = "webai-browseruse_cloudbuild"
    "lifecycle_cloudbuild_logs.json" = "121130827270-global-cloudbuild-logs"
}
foreach ($lc in $lifecycleTargets.GetEnumerator()) {
    $lcPath = Resolve-LifecycleFile -FileName $lc.Key
    if (-not $lcPath) {
        Write-Host "  [skip] Lifecycle config not found: $($lc.Key)"
        continue
    }
    & gcloud storage buckets update "gs://$($lc.Value)" --lifecycle-file="$lcPath" --project $ProjectId | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Failed to apply lifecycle $($lc.Key) to gs://$($lc.Value)" }
    Write-Host "  [ok] Applied $($lc.Key) -> gs://$($lc.Value)"
}

Write-Host "`n[2/4] Building & deploying webai-api-server..."
$ApiImage = "gcr.io/$ProjectId/webai-api-server:latest"
& gcloud builds submit (Join-Path $RepoRoot "webai_api_server") --tag $ApiImage --project $ProjectId
if ($LASTEXITCODE -ne 0) { throw "Cloud Build failed for webai-api-server" }

& gcloud run deploy webai-api-server `
    --image $ApiImage `
    --region $Region `
    --project $ProjectId `
    --platform managed `
    --service-account $ApiServiceAccount `
    --allow-unauthenticated `
    --memory 1Gi `
    --cpu 1 `
    --min-instances 0 `
    --max-instances 5 `
    --concurrency 80 `
    --set-env-vars "USE_PGBOUNCER=true,DB_SSLMODE=require" `
    --set-secrets "DATABASE_URL=WEBAI_DATABASE_URL:latest,ENCRYPTION_KEY=WEBAI_ENCRYPTION_KEY:latest"
if ($LASTEXITCODE -ne 0) { throw "Cloud Run deploy failed for webai-api-server" }

$ApiUrl = (& gcloud run services describe webai-api-server --region $Region --project $ProjectId --format="value(status.url)").Trim()
Write-Host "  [ok] webai-api-server URL: $ApiUrl"

Write-Host "`n[3/4] Staging and building webai-dashboard-brain..."
$DashImage = "gcr.io/$ProjectId/webai-dashboard-brain:latest"
$stage = Join-Path $env:TEMP "webai_dash_build"
if (Test-Path $stage) {
    Remove-Item -Path $stage -Recurse -Force
}
New-Item -ItemType Directory -Path $stage -Force | Out-Null

$ExcludeDirs = @("__pycache__", ".pytest_cache", "venv", ".venv", "recordings")
$ExcludeFiles = @("*.pyc", "*.webm", "*.png")

try {
    foreach ($subDir in @("webai_local_server", "webai_playwright_python")) {
        $srcPath = Join-Path $RepoRoot $subDir
        $dstPath = Join-Path $stage $subDir
        New-Item -ItemType Directory -Path $dstPath -Force | Out-Null
        & robocopy $srcPath $dstPath /E /XD $ExcludeDirs /XF $ExcludeFiles /NFL /NDL /NJH /NJS /NC /NS | Out-Null
        if ($LASTEXITCODE -ge 8) {
            throw "Robocopy staging failed for $subDir with exit code $LASTEXITCODE"
        }
    }
    $global:LASTEXITCODE = 0

    Copy-Item -Path (Join-Path $RepoRoot "webai_local_server\Dockerfile") -Destination (Join-Path $stage "Dockerfile") -Force

    & gcloud builds submit $stage --tag $DashImage --project $ProjectId
    if ($LASTEXITCODE -ne 0) { throw "Cloud Build failed for webai-dashboard-brain" }
}
finally {
    if (Test-Path $stage) {
        Remove-Item -Path $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "`n[4/4] Deploying webai-dashboard-brain..."
$dashEnvList = @(
    "WEBAI_API_URL=$ApiUrl",
    "WEBAI_HEADLESS=true",
    "STORAGE_BACKEND=gcs",
    "GCS_BUCKET_NAME=$BucketName",
    "WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK=false"
)
if (-not [string]::IsNullOrWhiteSpace($CorsOrigins)) {
    $dashEnvList += "CORS_ORIGINS=$CorsOrigins"
}
if (-not [string]::IsNullOrWhiteSpace($envValues["KIMI_BASE_URL"])) {
    $dashEnvList += "KIMI_BASE_URL=$($envValues['KIMI_BASE_URL'])"
}
if (-not [string]::IsNullOrWhiteSpace($envValues["KIMI_MODEL"])) {
    $dashEnvList += "KIMI_MODEL=$($envValues['KIMI_MODEL'])"
}
$DashEnvVars = "^@^" + ($dashEnvList -join "@")

$DashSecrets = "SUPABASE_URL=SUPABASE_URL:latest,SUPABASE_ANON_KEY=SUPABASE_ANON_KEY:latest,WEBAI_DEFAULT_API_KEY=WEBAI_DEFAULT_API_KEY:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest,KIMI_API_KEY=KIMI_API_KEY:latest"
if (-not [string]::IsNullOrWhiteSpace($envValues["WORKER_API_KEY"])) {
    $DashSecrets += ",WORKER_API_KEY=WORKER_API_KEY:latest"
}

& gcloud run deploy webai-dashboard-brain `
    --image $DashImage `
    --region $Region `
    --project $ProjectId `
    --platform managed `
    --service-account $DashboardServiceAccount `
    --allow-unauthenticated `
    --memory 2Gi `
    --cpu 1 `
    --min-instances 0 `
    --max-instances 3 `
    --timeout 3600 `
    --session-affinity `
    --set-env-vars $DashEnvVars `
    --set-secrets $DashSecrets
if ($LASTEXITCODE -ne 0) { throw "Cloud Run deploy failed for webai-dashboard-brain" }

$DashUrl = (& gcloud run services describe webai-dashboard-brain --region $Region --project $ProjectId --format="value(status.url)").Trim()
Write-Host "`n=== Deployment Complete ==="
Write-Host "API Server:       $ApiUrl"
Write-Host "Dashboard/Brain:  $DashUrl"
