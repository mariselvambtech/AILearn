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
    [string]$BucketName = "webai-enterprise-artifacts-demo"
)

$ErrorActionPreference = "Stop"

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
    } catch {
        $exists = $false
    }

    if (-not $exists) {
        & gcloud secrets create $SecretName --replication-policy="automatic" --project $ProjectId | Out-Null
    }

    # Pipe secret via stdin so the value is never exposed in process args or console output
    $SecretValue | & gcloud secrets versions add $SecretName --data-file=- --project $ProjectId | Out-Null
    Write-Host "  [ok] Synced Secret Manager secret: $SecretName"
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
    "GEMINI_API_KEY"        = $envValues["GEMINI_API_KEY"]
    "KIMI_API_KEY"          = $envValues["KIMI_API_KEY"]
}

foreach ($item in $secretMappings.GetEnumerator()) {
    Upsert-GcpSecret -SecretName $item.Key -SecretValue $item.Value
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

Write-Host "`n[3/4] Building webai-dashboard-brain from repository root..."
$DashImage = "gcr.io/$ProjectId/webai-dashboard-brain:latest"
$TmpCloudBuild = Join-Path $env:TEMP "webai-dashboard-cloudbuild.yaml"
@"
steps:
- name: 'gcr.io/cloud-builders/docker'
  args: ['build', '-t', '$DashImage', '-f', 'webai_local_server/Dockerfile', '.']
images:
- '$DashImage'
"@ | Set-Content -Path $TmpCloudBuild -Encoding UTF8

try {
    & gcloud builds submit $RepoRoot --config $TmpCloudBuild --project $ProjectId
    if ($LASTEXITCODE -ne 0) { throw "Cloud Build failed for webai-dashboard-brain" }
} finally {
    Remove-Item -Path $TmpCloudBuild -ErrorAction SilentlyContinue
}

Write-Host "`n[4/4] Deploying webai-dashboard-brain..."
& gcloud run deploy webai-dashboard-brain `
    --image $DashImage `
    --region $Region `
    --project $ProjectId `
    --platform managed `
    --allow-unauthenticated `
    --memory 2Gi `
    --cpu 1 `
    --min-instances 0 `
    --max-instances 3 `
    --timeout 3600 `
    --session-affinity `
    --set-env-vars "WEBAI_API_URL=$ApiUrl,WEBAI_HEADLESS=true,STORAGE_BACKEND=gcs,GCS_BUCKET_NAME=$BucketName" `
    --set-secrets "SUPABASE_URL=SUPABASE_URL:latest,SUPABASE_ANON_KEY=SUPABASE_ANON_KEY:latest,WEBAI_DEFAULT_API_KEY=WEBAI_DEFAULT_API_KEY:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest,KIMI_API_KEY=KIMI_API_KEY:latest"
if ($LASTEXITCODE -ne 0) { throw "Cloud Run deploy failed for webai-dashboard-brain" }

$DashUrl = (& gcloud run services describe webai-dashboard-brain --region $Region --project $ProjectId --format="value(status.url)").Trim()
Write-Host "`n=== Deployment Complete ==="
Write-Host "API Server:       $ApiUrl"
Write-Host "Dashboard/Brain:  $DashUrl"
