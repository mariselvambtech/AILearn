# WebAI Enterprise Cloud — Client Demo Runbook

> **Production-Ready Stateless Architecture** on Google Cloud Run (`asia-south1`), Supabase PostgreSQL + PgBouncer, Supabase Corporate SSO, and Google Cloud Storage.

---

## 1. Live Production Endpoints & Infrastructure

| Component | Target / Endpoint | Region / Notes |
|-----------|-------------------|----------------|
| **API Server** | `https://webai-api-server-ugx5v2g5dq-el.a.run.app` | Cloud Run (`asia-south1`), FastAPI + SQLAlchemy + `slowapi` (120 req/min) |
| **Dashboard & AI Brain** | `https://webai-dashboard-brain-ugx5v2g5dq-el.a.run.app` | Cloud Run (`asia-south1`), SPA + RBAC proxy + AI WebSocket Brain (`:8765`) |
| **Database** | Supabase PostgreSQL + PgBouncer Transaction Pooler | `ap-northeast-1`, port `6543`, `NullPool` + `sslmode=require` |
| **Identity & SSO** | Supabase Auth (Corporate LDAP Metadata) | `ADMIN`, `DEVELOPER`, and `OPERATOR` RBAC roles |
| **Artifact Storage** | `gs://webai-enterprise-artifacts-demo` | Google Cloud Storage (`asia-south1`) for skills, steps & exports |

---

## 2. Cloud Architecture Overview

```mermaid
flowchart LR
    User["Enterprise User<br/>(Browser SPA)"] -->|"Corporate SSO + RBAC"| Dash["Cloud Run: webai-dashboard-brain<br/>https://webai-dashboard-brain-ugx5v2g5dq-el.a.run.app"]
    Dash -->|"REST Proxy + /settings"| API["Cloud Run: webai-api-server<br/>https://webai-api-server-ugx5v2g5dq-el.a.run.app"]
    Dash -->|"Internal WS :8765"| Brain["AI Brain (local_webai_server_guided.py)<br/>VisionLLMRouter + 13-Locator Bypass"]
    Dash -->|"POST /auth/v1/token"| SupaAuth["Supabase Auth<br/>(LDAP Metadata Claims)"]
    API -->|"PgBouncer :6543 (NullPool + SSL)"| SupaDB["Supabase PostgreSQL<br/>(ap-northeast-1)"]
    Dash -->|"StorageAdapter (gcs)"| GCS["GCS Bucket<br/>gs://webai-enterprise-artifacts-demo"]
    Brain -->|"Live /settings Provider"| LLMs["Vision LLM Router<br/>(kimi_k3 / gemini-4-hydrogen / openai / ollama)"]
```

---

## 3. 10-Minute Live Client Demo Script

### Step 1 — Corporate SSO & RBAC Separation (2 min)
1. Open `https://webai-dashboard-brain-ugx5v2g5dq-el.a.run.app` (or local `http://127.0.0.1:8080`).
2. On the **Corporate LDAP / SSO Sign-In** tab, click the **`ops.karthik@acmecorp.in (OPERATOR)`** demo chip and sign in.
3. Point out the header badge showing **Full Name**, **`OPERATOR`** role pill, **Department (`NOC Operations`)**, and **LDAP DN**.
4. Show that **Delete**, **Record**, **Import**, **Synthesize**, and **Save Settings** are disabled/hidden for `OPERATOR` (and enforced with `HTTP 403` on the backend).
5. Click **Log out**, sign in using **`admin.priya@acmecorp.in (ADMIN)`**, and show full administrative controls unlocked.

### Step 2 — Live Vision LLM & Guardrail Hot-Swap (2 min)
1. As `ADMIN`, click **⚙ System Settings** in the header bar (`GET /api/settings`).
2. Switch **Vision LLM Provider** live between `kimi_k3`, `gemini` (e.g., `gemini-4-hydrogen`), and `ollama`, adjust **Max LLM Rounds** or **Action Timeout (ms)**, and click **Save Settings** (`PUT /api/settings`).
3. Emphasize that no container restart is required — the AI Brain refreshes runtime settings automatically via `fetch_runtime_settings()` (15-second TTL cache).

### Step 3 — Zero-Token Deterministic Playback & HITL Self-Healing (3 min)
1. Trigger a recorded automation (`▶ Run`) or synthesized skill (`▶ Run Skill`).
2. Highlight that recorded steps containing locators execute deterministically through the **13-strategy `LOCATOR_PRIORITY` fallback engine** (`test-id` → `id` → `name` → `href` → … → `xpath`) with **zero LLM token cost**.
3. Explain the HITL safety net: if an unexpected UI blocker occurs (`hitl_threshold = 2`), the system checks `HITLMemory` in Supabase PostgreSQL first (`GET /hitl-memory`) and only escalates to human Observer Mode if no learned recovery exists.

### Step 4 — GCS Stateless Artifacts & Cloud Run Cost Guardrails (3 min)
1. Show `Storage Backend = gcs` in **System Settings** (`gs://webai-enterprise-artifacts-demo`).
2. Verify skill recipes and playback artifacts persist outside ephemeral container storage:
   ```powershell
   gcloud storage ls gs://webai-enterprise-artifacts-demo/skills/
   ```
3. Review deployment scaling & cost guardrails in [deploy_gcp_cloudrun.ps1](file:///d:/AI/AILearn/WEBAI_AUTOMATION/scripts/deploy_gcp_cloudrun.ps1):
   - Scale-to-zero enabled (`--min-instances 0`) so idle cost is `$0`.
   - Hard upper bounds (`--max-instances 5` on `webai-api-server`, `--max-instances 3` on `webai-dashboard-brain`).
   - `slowapi` rate limiting (`120/minute`) protecting API endpoints from burst abuse.

---

## 4. Verification Commands

```powershell
# Phase 1 (PostgreSQL/PgBouncer, slowapi, SystemSetting) + Phase 5 (Load & E2E Matrix)
.\webai_api_server\venv\Scripts\python.exe -m pytest webai_api_server/test_phase1_config_and_postgres.py webai_local_server/tests/test_phase5_enterprise_load_and_demo.py -v

# Phases 2, 3, 4 + Dashboard QA Suites
.\webai_playwright_python\.venv\Scripts\python.exe -m pytest webai_local_server/tests/test_phase2_ldap_rbac_and_settings_ui.py webai_local_server/tests/test_phase3_gcs_storage_and_vision_router.py webai_local_server/tests/test_phase4_containers_and_cloudrun.py webai_local_server/tests/test_dashboard_api.py webai_local_server/tests/test_dashboard_skill_delete.py -v
```
