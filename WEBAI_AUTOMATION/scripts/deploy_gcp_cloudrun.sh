#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-webai-browseruse}"
REGION="${REGION:-asia-south1}"
BUCKET_NAME="${BUCKET_NAME:-webai-enterprise-artifacts-demo}"
API_SERVICE_ACCOUNT="${API_SERVICE_ACCOUNT:-${ApiServiceAccount:-webai-api-sa@${PROJECT_ID}.iam.gserviceaccount.com}}"
DASHBOARD_SERVICE_ACCOUNT="${DASHBOARD_SERVICE_ACCOUNT:-${DashboardServiceAccount:-webai-dashboard-sa@${PROJECT_ID}.iam.gserviceaccount.com}}"
CORS_ORIGINS="${CORS_ORIGINS:-${CorsOrigins:-http://localhost:8080,http://127.0.0.1:8080,https://webai-dashboard-brain-121130827270.asia-south1.run.app}}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

load_env_key() {
  local target_key="$1"
  local file
  for file in "${REPO_ROOT}/webai_api_server/.env" "${REPO_ROOT}/webai_local_server/.env" "${REPO_ROOT}/.env"; do
    if [[ -f "${file}" ]]; then
      local line
      line="$(grep -E "^${target_key}=" "${file}" | tail -n 1 || true)"
      if [[ -n "${line}" ]]; then
        local val="${line#*=}"
        val="${val%\"}"
        val="${val#\"}"
        val="${val%\'}"
        val="${val#\'}"
        printf '%s' "${val}"
        return 0
      fi
    fi
  done
  return 0
}

upsert_secret() {
  local secret_name="$1"
  local secret_value="$2"
  if [[ -z "${secret_value}" ]]; then
    echo "  [skip] ${secret_name} not found in local .env files"
    return 0
  fi

  if ! gcloud secrets describe "${secret_name}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
    gcloud secrets create "${secret_name}" --replication-policy="automatic" --project "${PROJECT_ID}" >/dev/null
  fi
  printf '%s' "${secret_value}" | gcloud secrets versions add "${secret_name}" --data-file=- --project "${PROJECT_ID}" >/dev/null
  echo "  [ok] Synced Secret Manager secret: ${secret_name}"
}

grant_secret_accessor() {
  local secret_name="$1"
  local sa="$2"
  if ! gcloud secrets describe "${secret_name}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
    echo "  [skip] Secret IAM binding skipped (secret missing): ${secret_name}"
    return 0
  fi
  gcloud secrets add-iam-policy-binding "${secret_name}" \
    --member="serviceAccount:${sa}" \
    --role="roles/secretmanager.secretAccessor" \
    --project "${PROJECT_ID}" >/dev/null
  echo "  [ok] Bound secretAccessor on ${secret_name} -> ${sa}"
}

resolve_lifecycle_file() {
  local filename="$1"
  local dir
  for dir in "${REPO_ROOT}" "${PWD}"; do
    if [[ -f "${dir}/${filename}" ]]; then
      printf '%s' "${dir}/${filename}"
      return 0
    fi
  done
  return 1
}

echo "=== WebAI Cloud Run Deployment (${PROJECT_ID} / ${REGION}) ==="
gcloud config set project "${PROJECT_ID}" >/dev/null
gcloud services enable run.googleapis.com secretmanager.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com --project "${PROJECT_ID}" >/dev/null

echo "[1/4] Syncing secrets to GCP Secret Manager..."
upsert_secret "WEBAI_DATABASE_URL"    "$(load_env_key DATABASE_URL)"
upsert_secret "WEBAI_ENCRYPTION_KEY"  "$(load_env_key ENCRYPTION_KEY)"
upsert_secret "SUPABASE_URL"          "$(load_env_key SUPABASE_URL)"
upsert_secret "SUPABASE_ANON_KEY"     "$(load_env_key SUPABASE_ANON_KEY)"
WORKER_API_KEY_VAL="$(load_env_key WORKER_API_KEY)"
upsert_secret "WEBAI_DEFAULT_API_KEY" "$(load_env_key WEBAI_DEFAULT_API_KEY)"
upsert_secret "WORKER_API_KEY"        "${WORKER_API_KEY_VAL}"
upsert_secret "GEMINI_API_KEY"        "$(load_env_key GEMINI_API_KEY)"
upsert_secret "KIMI_API_KEY"          "$(load_env_key KIMI_API_KEY)"

echo "[1b/4] Applying least-privilege secret, bucket IAM & lifecycle bindings..."
for api_secret in WEBAI_DATABASE_URL WEBAI_ENCRYPTION_KEY; do
  grant_secret_accessor "${api_secret}" "${API_SERVICE_ACCOUNT}"
done
for dash_secret in SUPABASE_URL SUPABASE_ANON_KEY WEBAI_DEFAULT_API_KEY WORKER_API_KEY GEMINI_API_KEY KIMI_API_KEY; do
  grant_secret_accessor "${dash_secret}" "${DASHBOARD_SERVICE_ACCOUNT}"
done

gcloud storage buckets add-iam-policy-binding "gs://${BUCKET_NAME}" \
  --member="serviceAccount:${DASHBOARD_SERVICE_ACCOUNT}" \
  --role="roles/storage.objectUser" \
  --project "${PROJECT_ID}" >/dev/null
echo "  [ok] Bound storage.objectUser on gs://${BUCKET_NAME} -> ${DASHBOARD_SERVICE_ACCOUNT}"

apply_lifecycle_if_present() {
  local lc_file="$1"
  local target_bucket="$2"
  local resolved
  if resolved="$(resolve_lifecycle_file "${lc_file}")"; then
    gcloud storage buckets update "gs://${target_bucket}" --lifecycle-file="${resolved}" --project "${PROJECT_ID}" >/dev/null
    echo "  [ok] Applied ${lc_file} -> gs://${target_bucket}"
  else
    echo "  [skip] Lifecycle config not found: ${lc_file}"
  fi
}

apply_lifecycle_if_present "lifecycle_artifacts.json"       "webai-enterprise-artifacts-demo"
apply_lifecycle_if_present "lifecycle_build.json"           "webai-browseruse_cloudbuild"
apply_lifecycle_if_present "lifecycle_cloudbuild_logs.json" "121130827270-global-cloudbuild-logs"

echo "[2/4] Building & deploying webai-api-server..."
API_IMAGE="gcr.io/${PROJECT_ID}/webai-api-server:latest"
gcloud builds submit "${REPO_ROOT}/webai_api_server" --tag "${API_IMAGE}" --project "${PROJECT_ID}"

gcloud run deploy webai-api-server \
  --image "${API_IMAGE}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --platform managed \
  --service-account "${API_SERVICE_ACCOUNT}" \
  --allow-unauthenticated \
  --memory 1Gi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 5 \
  --concurrency 80 \
  --set-env-vars "USE_PGBOUNCER=true,DB_SSLMODE=require" \
  --set-secrets "DATABASE_URL=WEBAI_DATABASE_URL:latest,ENCRYPTION_KEY=WEBAI_ENCRYPTION_KEY:latest"

API_URL="$(gcloud run services describe webai-api-server --region "${REGION}" --project "${PROJECT_ID}" --format='value(status.url)')"
echo "  [ok] webai-api-server URL: ${API_URL}"

echo "[3/4] Building webai-dashboard-brain from repository root..."
DASH_IMAGE="gcr.io/${PROJECT_ID}/webai-dashboard-brain:latest"
TMP_CB="$(mktemp)"
trap 'rm -f "${TMP_CB}"' EXIT
cat > "${TMP_CB}" <<EOF
steps:
- name: 'gcr.io/cloud-builders/docker'
  args: ['build', '-t', '${DASH_IMAGE}', '-f', 'webai_local_server/Dockerfile', '.']
images:
- '${DASH_IMAGE}'
EOF
gcloud builds submit "${REPO_ROOT}" --config "${TMP_CB}" --project "${PROJECT_ID}"

DASH_SECRETS="SUPABASE_URL=SUPABASE_URL:latest,SUPABASE_ANON_KEY=SUPABASE_ANON_KEY:latest,WEBAI_DEFAULT_API_KEY=WEBAI_DEFAULT_API_KEY:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest,KIMI_API_KEY=KIMI_API_KEY:latest"
if [[ -n "${WORKER_API_KEY_VAL}" ]]; then
  DASH_SECRETS="${DASH_SECRETS},WORKER_API_KEY=WORKER_API_KEY:latest"
fi

echo "[4/4] Deploying webai-dashboard-brain..."
DASH_ENV_VARS="^@^WEBAI_API_URL=${API_URL}@WEBAI_HEADLESS=true@STORAGE_BACKEND=gcs@GCS_BUCKET_NAME=${BUCKET_NAME}@WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK=false"
if [[ -n "${CORS_ORIGINS}" ]]; then
  DASH_ENV_VARS="${DASH_ENV_VARS}@CORS_ORIGINS=${CORS_ORIGINS}"
fi

gcloud run deploy webai-dashboard-brain \
  --image "${DASH_IMAGE}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --platform managed \
  --service-account "${DASHBOARD_SERVICE_ACCOUNT}" \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 3 \
  --timeout 3600 \
  --session-affinity \
  --set-env-vars "${DASH_ENV_VARS}" \
  --set-secrets "${DASH_SECRETS}"

DASH_URL="$(gcloud run services describe webai-dashboard-brain --region "${REGION}" --project "${PROJECT_ID}" --format='value(status.url)')"
echo "=== Deployment Complete ==="
echo "API Server:       ${API_URL}"
echo "Dashboard/Brain:  ${DASH_URL}"
