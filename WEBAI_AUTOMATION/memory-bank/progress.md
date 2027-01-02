# Progress — WebAI Platform

> **What works, what's left to build, project milestones, and known issues.**

## Feature Status Overview

**2027-01-03 — Wave 3 Playwright MCP & DevTools Practical Parity Fleet (Decision 52):** Wired `device_emulation.resolve_browser_engine` + Chromium/Edge CDP attach guard into `run_autonomous.py` and `run_from_task_txt_guided.py` (`WEBAI_BROWSER`, default `chromium`), implemented 3 isolated Rule 9 modules (`trace_inspector.py` CLI/zip inspector + `record_video_chapter` markers, `heap_analyzer.py` V8 `.heapsnapshot` summarizer + `diff_heap_snapshots` leak detector, `lighthouse_audit.py` graceful optional headless Lighthouse CLI wrapper), wired camelCase/snake_case handlers into `ai.py` and Freeform `local_webai_server_guided.py` (`ALLOWED_ACTIONS` 39–41 + Decision 45 privacy gates), and added `test_wave3_parity_e2e` to `test_bench_site/e2e_verify.py`. Verified `py_compile` (13/13 OK), `RULE12_HITS: []`, and **396 passed, 1 skipped, 0 failed** (5 Wave 3 TDVC suites 141 passed, 9 server/Wave 1–2 regressions 228 passed, client units 14 passed, `test_bench_site/e2e_verify.py` 13 passed/1 skipped); Guided Mode zero-LLM and `LOCATOR_PRIORITY` untouched.

**2027-01-02 — Wave 2 Playwright MCP & DevTools Parity Fleet (Decision 51):** Implemented 4 isolated Rule 9 modules (`codegen_exporter.py` Python/TS/Java/C# exporter + CLI preserving `LOCATOR_PRIORITY`, `perf_tracer.py` CDP tracing & Web Vitals insights with Decision 45 `privacy_blocked`, `memory_debugger.py` opt-in default-OFF CDP heap usage & capped snapshots with Decision 45 `privacy_blocked`, `agent_roles.py` 3-tool `--slim` manifest + Planner/Generator/Healer prompts) and wired them via single-lock `@integrator` into `ai.py`, `webai_mcp_server.py` (opt-in `--slim` / `WEBAI_MCP_SLIM`), and Freeform `local_webai_server_guided.py`, plus `test_wave2_parity_e2e` in `test_bench_site/e2e_verify.py`. Verified `py_compile` (13/13 OK) and **400 passed, 1 skipped, 0 failed** (5 Wave 2 TDVC suites 129 passed, server & Wave 1 regressions 245 passed, client regressions 14 passed, `test_bench_site/e2e_verify.py` 12 passed/1 skipped); Guided Mode zero-LLM and `LOCATOR_PRIORITY` untouched.

**2027-01-02 — Wave 1 Playwright MCP & DevTools Parity Fleet (Decision 50):** Implemented 4 isolated Rule 9 modules in parallel Red → Green TDVC order (`storage_crud.py` granular cookie/`localStorage`/`sessionStorage` CRUD with Decision 45 fail-closed privacy gate, `test_assertions.py` `generate_locator` + `verify_*` assertions preserving 13-tier `LOCATOR_PRIORITY`, `device_emulation.py` engine/device preset/`emulate_environment` CDP CPU+network+media+geo + Decision 46/45 gated `mock_websocket_route`, `visual_debug.py` bounds-validated `mouse_*` primitives + `data-webai-debug-overlay="1"` temporary annotations) and wired them via single-lock `@integrator` into `ai.py` (with `finally:` restore of `_webai_private_task`), `prompt_guardrails.py`, and Freeform `local_webai_server_guided.py`, plus `test_bench_site/` `/ws/echo` and Wave 1 E2E parity (`e2e_verify.py`). Verified `py_compile` (14/14 OK) and **318 passed, 1 skipped, 1 deselected, 0 failed** (5 new TDVC suites 211 passed, server regressions 51 passed, orchestrator `-k` 24 passed/1 deselected, client units 21 passed, `test_bench_site/e2e_verify.py` 11 passed/1 skipped); Guided Mode zero-LLM and `LOCATOR_PRIORITY` untouched; `browser_run_code_unsafe` excluded.

**2027-01-02 — Resolution of 3 E2E Bugs Surfaced by `test_bench_site/` (Decision 49):** Fixed `type_with_fallback` missing `timeout=` on all three `.clear()` calls (`timeout_ms: int = 5000` wired to `.clear()` and `.fill()` in `fallback_helpers.py`), `extractData` returning `{"success": True, "key": key, "value": value}` with `not isinstance(..., bool)` guards in `local_webai_server_guided.py` (`session_extracted_data`) and `ai.py` (`_materialize_task_complete_artifacts`) so extracted strings are never overwritten by `True`, and `_resolve_browser_context` in `network_control.py` unwrapping `target.context` first when `target` lacks callable `set_offline` so `set_network_state(page, ...)` works on real Playwright `Page` instances. Verified `py_compile` 8/8 OK; 109 passed, 1 skipped (`test_live_stack_health_when_enabled`), 1 deselected (`-k`), 0 failed across new TDVC suites (11), regressions (88), and `test_bench_site/e2e_verify.py` (10 passed, 1 skipped); Guided Mode zero-LLM and 13-tier `LOCATOR_PRIORITY` untouched.

**2027-01-02 — Hybrid HITL Pause Triggering (`hitl_pause_phrases.py`, `crud.py`, `local_webai_server_guided.py`, Decision 48):** Seeded `hitl_pause_phrases` (`category="hitl"`) in `DEFAULT_SYSTEM_SETTINGS`, extracted pure `parse_pause_phrases` / `matches_pause_phrase` helpers in `hitl_pause_phrases.py` (Rule 9) with offline/missing fallback, replaced the hardcoded `request_help immediately` regex in `handle_client()` with `url and url != "about:blank" and matches_pause_phrase(...)` (preventing premature pause on `about:blank` when prompts omit `https://`), and added `HUMAN PAUSE RULE` fallback to `BASE_PROMPT`. TDVC suite **12 passed**; 8-suite server sweep **116 passed**; API Phase 1 **5 passed**; `test_bench_site/e2e_verify.py` **9 passed, 1 skipped**; Guided Mode zero-LLM and 13-tier `LOCATOR_PRIORITY` untouched.

**2027-01-02 — New-Tab Context Awareness & Navigation Loop Guards (Freeform):** Fixed the Media5/sairam.edu.in failure mode: new-tab openings now inject a `New tab opened and is now active (URL: …)` observation + `ACTIVE TABS: N | CURRENT URL: …` prompt line (graceful degradation when `tabList` is unavailable), and a `GotoLoopGuard` blocks the 3rd goto to the same normalized URL (catches alternating A→B→A loops the consecutive-only GotoGuard missed). New isolated `tab_context_tracker.py` (Rule 9); all wiring gated on `not guided_mode` (Guided Zero-LLM invariant untouched; `LOCATOR_PRIORITY` untouched). TDVC suite `test_tab_context_awareness.py` **14 passed**; 10-suite regression **176 passed, 0 failed**; live Ollama E2E on `test_bench_site` new-tab scenario **success=True** with no re-click loop.


**2026-12-31 — Local E2E Test Bench (`test_bench_site/`):** Added standalone FastAPI test website (`http://127.0.0.1:5050`, gitignored & dockerignored) with V1↔V2 DOM self-healing toggle, 5-page paginated table, auth/variables, Decision 45 shop search, HITL/guardrails sandbox, network/telemetry lab, sample `recorded_steps_*.json`/prompts, and `test_bench_site/e2e_verify.py` (`11 passed, 1 skipped` incl. `test_golden_baseline.py`). Surfaced 3 real bugs in core files (`type_with_fallback` `clear()` 30s timeout, `extractData` `True` overwrite, `set_network_state(Page)` context resolution) for follow-up fix.

**2026-12-30 — Playwright MCP Gap Parity Fleet (Decision 46):** Shipped `network_control.py` (browser_route/state parity), privacy-first `get_network_request_details` with Decision 45 fail-closed privacy gate, and opt-in `browser_attach.py` CDP attach with never-close teardown guarantees. `runCode` excluded by user decision. 36 new TDVC tests + regressions green.

**2026-12-30 — Private Resume hotfix:** Verified the CSS-hidden control regression and cancellation cleanup in Chromium. Shared styled button and Ctrl+Shift+Enter, private TTS notification without microphone capture, explicit timeout failure. 68 tests passed. Live site retest pending.

**2026-12-30 — Media5 (Decision 45):** Scoped Freeform product search progress, exact price evidence, private manual pauses, safe memory filtering and conditional dismissal advice. Offline suites: 218 passed. The automated checks do not establish live Flipkart behavior or exact visual matching. Dashboard experience review and general-purpose goal decomposition remain pending.

| Feature | Status | Phase | Notes |
|---------|--------|-------|-------|
| **Wave 3 Playwright MCP & DevTools Practical Parity Fleet (Multi-Browser Runners, Trace Inspector, Heap Diff, Lighthouse CLI)** | ✅ Working | Decision 52 (TDVC, Rule 9) | Wired `WEBAI_BROWSER` + Chromium/Edge CDP guard into `run_autonomous.py`/`run_from_task_txt_guided.py`; isolated `trace_inspector.py` (`inspect_trace_zip` + CLI + `record_video_chapter`), `heap_analyzer.py` (`summarize_heap_snapshot`/`diff_heap_snapshots` + Decision 45 `privacy_blocked`), `lighthouse_audit.py` (graceful missing-CLI degradation + Decision 45 `privacy_blocked`); wired in `ai.py`, Freeform `local_webai_server_guided.py` (`ALLOWED_ACTIONS` 39–41), & `test_bench_site/e2e_verify.py` (`396 passed, 1 skipped`; Guided Mode & `LOCATOR_PRIORITY` untouched). |
| **Wave 2 Playwright MCP & DevTools Parity Fleet (Codegen Export, Perf Tracer, Memory Debugger, `--slim` MCP & Agent Roles)** | ✅ Working | Decision 51 (TDVC, Rule 9) | Isolated `codegen_exporter.py` (Python/TS/Java/C# + CLI), `perf_tracer.py` (CDP metrics + TTFB/FCP/LCP/CLS insights + Decision 45 `privacy_blocked`), `memory_debugger.py` (opt-in default-OFF CDP heap usage & capped snapshots + Decision 45 `privacy_blocked`), `agent_roles.py` (3-tool slim manifest + Planner/Generator/Healer prompts); wired in `ai.py`, `webai_mcp_server.py` (opt-in `--slim`/`WEBAI_MCP_SLIM`), Freeform `local_webai_server_guided.py`, and `test_bench_site/e2e_verify.py` (`400 passed, 1 skipped`; Guided Mode & `LOCATOR_PRIORITY` untouched). |
| **Wave 1 Playwright MCP & DevTools Parity Fleet (Storage CRUD, Test Assertions, Emulation/WS, Mouse/Visual Debug)** | ✅ Working | Decision 50 (TDVC, Rule 9) | Isolated `storage_crud.py` (cookie/`localStorage`/`sessionStorage` CRUD + Decision 45 fail-closed `privacy_blocked`), `test_assertions.py` (`generate_locator` + `verify_*` preserving 13-tier `LOCATOR_PRIORITY`), `device_emulation.py` (engine/device preset/`emulate_environment` CPU+network+media+geo + Decision 46/45 gated `mock_websocket_route`), `visual_debug.py` (bounds-validated `mouse_*` + `data-webai-debug-overlay="1"` temporary overlays); wired in `ai.py` (restoring `_webai_private_task` in `finally:`), `prompt_guardrails.py`, & Freeform `local_webai_server_guided.py` + `test_bench_site/` `/ws/echo` parity (`318 passed, 1 skipped, 1 deselected`; Guided Mode & `LOCATOR_PRIORITY` untouched). |
| **Playwright MCP Gap Parity Fleet (Network Mock/State, Request Details, CDP Attach)** | ✅ Working | Decision 46 (TDVC, Rule 9) | Isolated `network_control.py` (full `browser_route`/`browser_network_state_set` parity, 32-route registry, `bodyFile` containment/caps) + `job_recorder.get_network_request_details` (`browser_network_request` parity with Decision-45 fail-closed `privacy_blocked` for private/auth runs, header/JSON-secret redaction, `filter_regex`) + `browser_attach.py` (`WEBAI_CDP_ENDPOINT` opt-in live CDP attach; `finalize_job_recording(attached_browser=…)` never closes/screenshot/storage-state captures attached browsers; runners guard `browser.close()`). Integrator: `ai._dispatch_command` + server `NetworkGate` (`allow_network_mock`, explicit False fails closed). Suites: network_control **15**, request_details **8**, browser_attach **7**, integrator **6**; core files & `LOCATOR_PRIORITY` untouched. |
| **Post-HITL Prompt Header Gate & Mutating-Action Reset (`local_webai_server_guided.py`)** | ✅ Working | TDVC, Rule 9 | Inferred `expect["task_type"]` from `raw_task_text` (avoiding `normalize_task()` boilerplate mismatch), gated read-first header on `is_informational or (post_hitl_active and voice_indicates_reading)`, and reset `post_hitl_active = False` in `_mark_mutating_action()` (`72 passed`). |
| **HITL Checkpoint State, Popup Close Capture, Duplicate-`goto` Guard & Noise-Filtered Experience Store (`experience_store.py`, `hitl_plugin.py`, `local_webai_server_guided.py`)** | ✅ Working | TDVC, Rule 9 | Filtered empty/placeholder guidance and raw wait timeouts, redacted phone/OTP inputs, replaced Freeform `override_prompt` with `completed_interventions` + same-URL duplicate-`request_help` & duplicate-`goto` guards, and captured small (`<= 60x60px`) icon-only close buttons with `(x, y)` coordinates (`124 passed`). |
| **5-Track Harness Engineering Upgrade (`snapshot_search.py`, `form_batch_helper.py`, `experience_store.py`, `prompt_guardrails.py`, `harness_optimizer.py`, `local_webai_server_guided.py`, `job_recorder.py`)** | ✅ Working | Decision 44 (TDVC, Rule 9) | Default `aria_snapshot_mode=True` (opt-out via `False`/`WEBAI_ARIA_SNAPSHOT_MODE=false`) + `findInSnapshot` over untruncated `[ref=eN]` tree (`10 passed`); batch `fill_form` + best-effort post-`goto` `validatePage` (`29 passed`); domain-keyed `EXPERIENCE.md`/`experience_lessons.json` + persistent `SessionVars` (`15 passed`); `<untrusted_page_data>` delimiters, mutating `is_destructive_action` gate (`request_help`), & Playwright failure `trace.zip` (`47 passed`); offline `golden_site/` `harness_optimizer.py` (`14 passed`). 11-suite regression: **209 passed, 4 skipped**; `fallback_helpers.py`, `recorder.py`, `playwright_actions.py`, `ai.py`, Guided Mode & 13-tier `LOCATOR_PRIORITY` untouched |
| **Upgrades & Security Control Plane (`webai_dashboard`, CI Gate, Shared Suppressions & Golden E2E Site)** | ✅ Working | Decision 43 (TDVC, Rule 9) | `.pre-commit-config.yaml` & `.github/workflows/security-gate.yml` (`gitleaks`, suppression-aware `scripts/check_bandit_with_suppressions.py`, `pip-audit` across all tier `requirements.txt`s); `security_suppressions.json` (6 verified Bandit false positives pre-seeded) + `security_scanner.py` (`12 passed`); `golden_site/` + `test_golden_baseline.py` (`4 passed` w/ live Chromium); `upgrade_checker.py` 5-Gate `git worktree` + `uv` sandbox & `ast`+Graphify impact map (`8 passed`); Dashboard `/api/security/{scan,suppressions}`, `/api/upgrades/{scan,run,approve,reject}` (`_require_api_key` + RBAC + 409 gate lock) & `"Upgrades & Security"` tab w/ GitHub-style Dismiss/Restore modal (`index.html`, `app.js`, `styles.css`, `test_upgrades_security_api.py` `9 passed`). Full regression: **116 passed, 4 skipped**; core files untouched |
| **Per-Site Timeout Profiles, HITL Download Checkpoints & Skill Action History Dedup** | ✅ Working | Decision 42 (TDVC) | Isolated `site_config.py` (`DEFAULT_SITE_CONFIG`, `load_site_profiles`, 6-tier `resolve_site_config`, `suggest_timeout_override`, `wait_for_download_with_hitl` without silent writes); `SkillExecutor._switch_to_newest_tab` wiring in `skill_executor.py`; `clean_action_history` in `run_autonomous.py` (`save_synthesized_skill`). `test_site_config_and_dedup.py` **4 passed**, 12 regression suites **61 passed**, orchestrator `-k` **24 passed**; core files untouched |
| **Multi-User-Safe External MCP Gateway (`webai_mcp_server.py`)** | ✅ Working | Decision 41 (TDVC, Rule 9) | Isolated `WebAIMCPGateway` + `HttpOrchestratorRunner` (`WEBAI_API_URL`, `WEBAI_MCP_MAX_CONCURRENCY=5` semaphore) exposing `run_webai_task`, `get_task_status`, and `list_task_artifacts` with strict JSON schemas, zero shared browser state, path-traversal guards, structured offline/timeout error payloads, and `FallbackMCPGatewayServer` (`FastMCP` auto-enabled once optional `mcp` SDK is installed). `test_webai_mcp_server.py` **15 passed**, 13 regression suites **91 passed**; core files untouched |
| **Playwright MCP Parity 2.0 (ARIA Refs, Multi-Tab/History/Resize, On-Demand Telemetry, Network Requests Log, Role `nth` & PDF/Screenshot Capture)** | ✅ Working | Decision 40 (TDVC) | Deterministic `[ref=eN]` annotation & per-round `resolve_action_ref` (`local_webai_server_guided.py`, 13-tier `LOCATOR_PRIORITY` & `guided_mode` untouched); client `click_by_role`/`type_by_role`/`wait_for_role` `nth` disambiguation (`playwright_actions.py`, `ai.py`); `tab_list`/`tab_new`/`tab_select`/`tab_close`/`go_back`/`go_forward`/`reload`/`resize` + `get_active_page` (`playwright_actions.py`, `ai.py`); read-only `get_recent_telemetry` + separate bounded 2xx-5xx `get_network_requests` log (`job_recorder.py`, `ai.py`); isolated `export_media.py` (`save_page_pdf`, `take_page_screenshot`, `ai.py`). Focused `test_role_nth.py` + `test_on_demand_telemetry.py` **22 passed**, 16 regression/TDVC suites **87 passed**, dashboard **55 passed, 4 skipped**, orchestrator `-k` **24 passed** |
| **Playwright MCP-Inspired Features (Session State, Native Actions, Telemetry, Opt-In ARIA Mode)** | ✅ Working | Decision 39 (TDVC) | Opt-in `storage_state.json` save/restore (`job_recorder.py`, `skill_executor.py`); native `handle_dialog`, `file_upload`, `hover`/`hover_by_text`/`hover_target` (`playwright_actions.py`, `ai.py`); failure-only bounded HTTP 4xx/5xx & console/pageerror capture (`job_recorder.py`, `run_autonomous.py`, `run_from_task_txt_guided.py`); opt-in freeform `aria_snapshot` mode with Option B native `getAriaSnapshot` RPC (`ai.py`) + `_JS_ARIA_SNAPSHOT_SCRIPT` + `_compact_context` fallback preserving guided mode & 13-tier `LOCATOR_PRIORITY` (`local_webai_server_guided.py`). `test_aria_snapshot_mode.py` **9 passed**, 17 combined TDVC/regression suites **78 passed, 2 skipped**, orchestrator `-k` **24 passed** |
| **Distributed Control Plane & Remote Worker Agent** | ✅ Working | Distributed Orchestration (Decisions 32–37) | `worker_hub.py`, `RemotePlaybackRun` (`task_summary`, fallback `output.json` in `process_manager.py`), `/api/machines`, `/ws/worker`, `/ws/ai-bridge` (`ping_timeout=120`, graceful flush/`1000` close), `/api/runs/{id}/artifacts` (export metadata reconciliation in `dashboard_server.py` + `job_recorder.py`), `app.js` stale `trackedRuns` & null-`execution_id` UX cleanup, `worker/webai_worker.py` (`WEBAI_NON_INTERACTIVE=1`, `stdin=DEVNULL`, `WEBAI_RECORDING_MODE=all_jobs`, `WEBAI_RETENTION_DAYS=7`, missing-`.webm` diagnostic), `scripts/deploy_gcp_cloudrun.{ps1,sh}` (least-privilege SAs, per-secret/bucket IAM, lifecycle JSON sync, `CORS_ORIGINS`, `WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK=false`); PS1/SH syntax OK, core server suites `42 passed`, Playwright core unit `29 passed` |
| **UiPath Orchestrator Parity: Recording, Timeline, Stop, Schedules & Output Viewer** | ✅ Working | Cloud Orchestrator Parity (TDVC) | `job_recorder.py` (`create_recorded_context`, `finalize_job_recording`, `save_job_output`, `prune_expired_recordings`), `StorageAdapter.load_bytes`/`list_objects_with_mtime`, `job_recording_mode`/`recording_retention_days` settings + `PATCH`/`DELETE /schedules` (`crud.py`, `main.py`), `PlaybackProcessManager` `offset_sec` streaming + `stop_run()`, `GET /api/runs/{id}/live`, `POST /api/runs/{id}/stop`, `GET /api/runs/{id}/media` (`206` Range + GCS fallback), `/api/schedules` CRUD proxy, `#videoTimelineModal`, `#schedulesSection`; Dashboard + Phase 2–5 **62 passed, 6 skipped**, Phase 1 **5 passed**, Core locators/event bus **4 passed** |
| **Autonomous AI Prompt Execution & Cloud Run Chromium Readiness** | ✅ Working | Cloud Autonomous (Decision 31) | `webai_local_server/Dockerfile` bundles Playwright runners + `playwright install --with-deps chromium` + `TOKEN`/`WEBAI_HEADLESS` defaults; `run_autonomous.py` auto-saves skills via `WEBAI_SAVE_SKILL_NAME`; `POST /api/automations/autonomous` (`DEVELOPER`/`ADMIN` RBAC) + `✨ Run AI Prompt` modal (`index.html`, `app.js`, `styles.css`); `TestAutonomousEndpoint` + Dashboard/Phase 2–4 `54 passed, 4 skipped` |
| **Enterprise Cloud Phase 5: Industrial Load Verification & Client Demo Runbook** | ✅ Working | Cloud Phase 5 (Decision 30) | Concurrent `get_or_seed_settings()` race hardening (`crud.py`), `test_phase5_enterprise_load_and_demo.py` (burst concurrency + `429` rate limit, full SSO/RBAC role matrix, live `gemini-4-hydrogen`/`ollama`/`gcs` hot-swap, zero-token guided invariant, zero-secret container audit), and `CLIENT_DEMO_RUNBOOK.md` documenting live Cloud Run URLs; Phase 1+5 `10 passed`, Phase 2-4+Dashboard `46 passed, 4 skipped`, Local unit suites `50 passed` |
| **Enterprise Cloud Phase 4: Cloud Run Containers, Headless Safeguards & GCP Deploy Scripts** | ✅ Working | Cloud Phase 4 (Decision 29) | Root `.dockerignore`, `webai_api_server/Dockerfile`, `webai_local_server/Dockerfile` + `start_cloud_services.py` (AI WS `:8765` + Dashboard `:${PORT:-8080}`), `webai_playwright_python/Dockerfile`, `resolve_headless_mode()` across Playwright runners, and `scripts/deploy_gcp_cloudrun.{ps1,sh}` for `webai-browseruse` (`asia-south1`); verified by `test_phase4_containers_and_cloudrun.py` (5/5 PASS; combined Phase 2-4 + dashboard `46 passed, 4 skipped`) |
| **Enterprise Cloud Phase 3: Stateless `StorageAdapter` (GCS/Local) & Unified `VisionLLMRouter`** | ✅ Working | Cloud Phase 3 (Decision 28) | `StorageAdapter` (`storage_adapter.py`) wired into `SkillSynthesizer.save_skill()` & `dashboard_server.py` (`list_skills`, `delete_skill_endpoint`, `run_automation_endpoint`); `VisionLLMRouter` (`vision_llm_router.py`) with 15s `/settings` cache + `.env` fallback routing `gemini`/`kimi_k3`/`openai`/`ollama`; wired into `local_webai_server_guided.py` preserving guided mode locator bypass (`test_phase3_gcs_storage_and_vision_router.py` 6/6 PASS; combined dashboard/phase2/phase3 `41 passed, 4 skipped`) |
| **Enterprise Cloud Phase 2: Corporate LDAP/SSO (Supabase Auth), RBAC & System Settings UI** | ✅ Working | Cloud Phase 2 (Decisions 27 & 38) | Dialect-safe `init_db.py`, `POST /api/auth/sso-login` + server-side Supabase `/auth/v1/user` TTL-cached JWT verification (`_verify_supabase_bearer_token`), `WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK` fail-closed RBAC (`require_role()`), strict `CORS_ORIGINS`, `_require_api_key` on `POST /api/skills/execute`, `GET/PUT /api/settings` + `GET /api/settings/models` (`dashboard_server.py`), SSO tab + demo chips + role/LDAP DN header + Settings modal `OpenRouter (kimi_k3)` label & curated `{id, label}` `#settingVisionModel` presets (`curated_vision_models` in `system_settings`) with `+ Manage` inline editor (`index.html?v=3`, `app.js`, `styles.css`); `test_phase2_ldap_rbac_and_settings_ui.py` (**17 passed**), `test_dashboard_api.py` (**55 passed, 4 skipped**) |
| **Enterprise Cloud Phase 1: Supabase PostgreSQL, PgBouncer, Rate Limiting & Dynamic `SystemSetting` Engine** | ✅ Working | Cloud Phase 1 (Decision 26) | `normalize_database_url()` + PgBouncer `NullPool` (`database.py`), dialect-safe `*_ist` columns + composite indexes + `SystemSetting` model (`models.py`), `get_or_seed_settings`/`upsert_settings` (`crud.py`), `slowapi` 120/min limiter + `CORS_ORIGINS` + `GET/PUT /settings` (`main.py`), verified by `test_phase1_config_and_postgres.py` (5/5 PASS) |
| **Phase 29 Hotfix 2: Same-Tab Navigation HITL Panel & Telemetry Persistence + Anti-Scroll Extraction Directives** | ✅ Working | Phase 29 Hotfix 2 | `domcontentloaded` + heartbeat panel re-injection in `hitl_plugin.py`, `recordHITLTelemetry` pre-unload sink & clock normalization, `<header>`/`<nav>` noise stripping via `executeScript` & `_prune_dom_snapshot`, anti-scroll prompt directives & interceptor, and auto-save to `.txt`/`.xlsx`/`.docx` |
| **Phase 29 Hotfix: 2nd HITL Popup Freeze Fix, Cross-Venv Portability & Static Text Visibility** | ✅ Working | Phase 29 Hotfix | Dynamic `target_obj._webai_hitl_state` binding & stale closure resolution in `hitl_plugin.py`, cross-venv `hitl_memory_store` portability in `local_webai_server_guided.py` & `__init__.py`, and static text DOM pruning + informational prompt bypass |
| **Simultaneous Voice + Multi-Action HITL Recording & MSSQL Memory Store** | ✅ Working | Phase 29 (Decision 24) | Multi-action event capture (`click`, `type`, `drag_and_drop`, `scroll_page`), active element flush, 350ms wheel accumulation, `AudioAligner` temporal alignment, MSSQL `hitl_learned_memory` table + API endpoints + local JSON fallback, Voice+DOM Self-Healing in Guided/Freeform/SkillExecutor |
| **Custom Filepaths for Data Extraction & TaskDone Control-Flow** | ✅ Working | Phase 31 (Decision 23) | Support custom `filepath` in `extract_text` and `extract_table`, automatic parent directory creation via `_ensure_parent_dir()`, explicit `TaskDone` handling before `Exception` in execution loops, and `ConnectionClosed` websocket hardening |
| **Execution Loop Short-Circuiting & Locator Table Extraction** | ✅ Working | Phase 30 (Decision 22) | Plan failure short-circuit (`break` instead of `continue`) preventing premature `task-complete`, Playwright Locator-based JS evaluation in `fallback_helpers.py` bypassing `document.querySelector` SyntaxErrors on pseudo-selectors |
| **Agentic Tool Use for Data Extraction** | ✅ Working | Phase 29 (Decision 21) | Native `extract_text` and `extract_table` actions in LLM schema/prompt, client dispatching in `ai.py` and `playwright_actions.py`, auto header detection in `fallback_helpers.py`, server execution loop interception, disk saving to Excel/Word/TXT/CSV, and context observation injection |
| **Transcriber Strategy Pattern & SenseVoice Support** | ✅ Working | Phase 28 (Decision 20) | Strategy pattern across `FasterWhisperTranscriber` and `SenseVoiceTranscriber` (`audio_transcriber.py`), dynamic switching via `VOICE_MODEL`, millisecond segment standardization, consumer refactoring in `audio_aligner.py` and `hitl_plugin.py` |
| **Dashboard Skill Management (Delete Functionality)** | ✅ Working | Phase 27 (Decision 19) | Backend `DELETE /api/skills/{slug}` endpoint in `dashboard_server.py`, `skills_registry.json` unregistration, `skills/{slug}.json` removal, `skills/{slug}/` directory purge, frontend `🗑 Delete` button in `app.js`, and `.btn-danger` styles |
| **Skill Synthesis (Auto-Saving Successful Agentic Workflows)** | ✅ Working | Phase 26 (Decision 18) | Session action history tracking in `local_webai_server_guided.py`, `"action_history"` attached to `task-complete` response, interactive auto-save prompt in `run_autonomous.py`, multi-locator step normalization, `skills/{slug}.json` recipe generation, and `skills_registry.json` update |
| **Read-First System Prompting & Anti-Loop Directives** | ✅ Working | Phase 25 (Decision 16) | Viewport text inspection before clicking, dropdown menu toggle recognition, child link direct targeting, early `done` with `summary` for informational queries |
| **Action Deduplication Circuit Breaker & Proactive HITL** | ✅ Working | Phase 25 (Decision 17) | Runtime `(action, target, url)` signature tracking in `handle_client`, duplicate action loop intercept (>= 2 threshold), proactive `request_help` escalation into Observer Mode, and counter reset on resume |
| **Windows Console UTF-8 & Subprocess Hardening** | ✅ Working | Phase 23 Execution | Global `safe_print` wrapper across `skill_executor.py`, native `PYTHONIOENCODING="utf-8:replace"`, `PYTHONUTF8="1"`, and 600s timeout in `dashboard_server.py` |
| **Decoupled Skill Synthesis Subprocess** | ✅ Working | Phase 22 Execution | Dedicated `dash_synthesize.py` CLI executed via Playwright venv subprocess from `dashboard_server.py`, completely eliminating cross-venv import collisions |
| **Automation-to-Skill Mapping & Nested UI** | ✅ Working | Phase 21 Mapping | `source_automation_id` injected in `SkillSynthesizer.synthesize()`, `POST /api/automations/{id}/synthesize` endpoint, and nested skills sub-divs in automation cards |
| **Semantic Verification HITL Interception** | ✅ Working | Phase 20 (Decision 14) | `try...except SemanticVerificationError` in `SkillExecutor` triggering `HITLPlugin.trigger_intervention`, Observer UI injection, and safe loop continuation |
| **New Tab Automatic Context Switching** | ✅ Working | Phase 19 Execution | Automatic tab count tracking, `page = context.pages[-1]` context rebinding, `bring_to_front()`, and DOM hydration wait in `SkillExecutor` |
| **Semantic Verification & Conditional Assertions** | ✅ Working | Phase 18 (Decision 14) | Rich Element Snapshot evaluation, pre-click `expected_context` guard, and post-action `assert` action handler (`url_contains`, `title_contains`, `visible`, `not_visible`) |
| **Multi-Skill Library Architecture** | ✅ Working | Phase 16 Library | Multi-file scanning in `skills/*.json`, pure `re.sub` slugification, dual-write backwards compatibility, deduplication, path traversal protection, SPA cards with filenames, and CLI runner argument resolution |
| **Kimi K3 Provider & Multimodal Planning** | ✅ Working | Phase 15 AI | Modular `kimi_client.py` (`httpx.AsyncClient`) + `LLM_PROVIDER="kimi_k3"` + multimodal visual-DOM planning with screenshot payload + reasoning & tool-call envelope preservation |
| **Plugin Architecture (Event Bus)** | ✅ Working | Core Refactor | Decoupled `WebRecorder` Event Bus & `DataExtractionPlugin` |
| **Audio Capture & Event Sync** | ✅ Working | Phase 1 Audio | `AudioCapturePlugin` (16kHz WAV + `timestamp_ms` synchronization) |
| **Transcription & Alignment (Distil-Whisper & VAD)** | ✅ Working | Phase 2/14/17 Audio | `AudioAligner` (distil-large-v3 + base.en fallback + VAD filter + vocabulary priming + `voice_context` step enrichment) |
| **Skill Synthesis & Auto-Param** | ✅ Working | Phase 3 Audio | `SkillSynthesizer` (Ollama hermes3 + `{{variable_name}}` parameterization + `synthesized_skill.json`) |
| **Skill Execution Engine & Replay** | ✅ Working | Phase 4 Audio | `SkillExecutor` (`run_skill.py` CLI + dynamic runtime parameter substitution + multi-locator Playwright replay) |
| **Dashboard Skill UI & Management** | ✅ Working | Phase 5 Audio | Web Dashboard port 8080 (`GET /api/skills`, `POST /api/skills/execute`, dynamic parameter forms in SPA) |
| **Semantic Intent Router & Handoff** | ✅ Working | Phase 6 AI | `IntentRouter` (`webai_local_server/intent_router.py` + Ollama hermes3 + parameter extraction + gap handoff analysis) |
| **Browser Handoff Engine (Bridge)** | ✅ Working | Phase 7 Bridge | `SkillExecutor` (`keep_alive=True` teardown bypass + WebSocket `task-start` handoff dispatch to AI Brain) |
| **Autonomous Continuation & Spatial Graph** | ✅ Working | Phase 8 Spatial | `local_webai_server_guided.py` (`handle_client()` handoff detection + `_build_spatial_prompt()` + `_extract_coords()` + `clickLocation` dispatch) |
| **Human-in-the-Loop (HITL) Interactive Learning** | ✅ Working | Phase 10 HITL | Event-driven pause/resume, `MAX_CONSECUTIVE_FAILURES = 2`, `HITLPlugin`, non-blocking `pyttsx3` TTS cue, `faster-whisper` voice capture, JS click interception |
| **Continuous Observer Mode & Universal Semantics** | ✅ Working | Phase 11 Step 3C | Floating UI panel (`z-index: 2147483647`), cross-tab `expose_binding`, `context.on("page")` multi-tab injection, DOM container tagging (`header`, `nav`, `main`, `form`), Universal Web Semantics action grammar, Post-HITL history pruning |
| **JS Telemetry Injector (Shield 1 & 2)** | ✅ Working | Phase 12 Telemetry | Capture-phase click listener in `HITLPlugin`, `window.__webai_telemetry` payload transport, Shield 1 Smart Semantic Filtering (ignoring dead space and root container text), Shield 2 DOM Mutation & URL State Verification (800ms timeout discarding unresponsive elements) |
| **Dynamic Popup & Delayed DOM Re-hydration** | ✅ Working | Phase 13 Stability | Playwright TimeoutError graceful catch in `ai.py` (error payload return), server action failure loop preservation with `force_fresh_snapshot` and `getDOMSnapshot` re-hydration in `local_webai_server_guided.py` |
| **Hybrid E2E Test Orchestrator** | ✅ Working | E2E Orchestrator | `run_hybrid.py` (IntentRouter + SkillExecutor + headed Playwright + keep-alive WebSocket handoff to port 8765) |
| **Web UI Automation Dashboard** | ✅ Working | Frontend Fleet | `webai_dashboard/` port 8080 — run/import/monitor without terminal |
| Dashboard orchestration API | ✅ Working | Frontend Fleet | `dashboard_server.py` (proxies API server, spawns playback) |
| Playback process watcher | ✅ Working | Frontend Fleet | `process_manager.py` — finalizes execution status on exit |
| Dashboard SPA front-end | ✅ Working | Frontend Fleet | `static/` — cards, modals, live polling, logs viewer |
| Dashboard QA suite | ✅ Working | Frontend Fleet | `tests/test_dashboard_api.py` — 29 tests (unit + live) |
| Enterprise Multi-Agent Workflow | ✅ Ready | Framework | `.agents/workflows/enterprise_frontend_fleet.md` |

| Browser recording (click/type/navigate) | ✅ Working | Phase 1 | Core recording via JS injection |
| Multi-locator capture (10+ strategies) | ✅ Working | Phase 1 | `getLocatorCandidates()` in recorder |
| Stop recording (button/keyboard/Esc) | ✅ Working | Phase 1 | Multiple stop methods |
| Verification prompts (text/element) | ✅ Working | Phase 1 | Ctrl+Shift+V, Ctrl+Shift+E |
| FastAPI REST API server | ✅ Working | Phase 2 | All endpoints functional |
| MSSQL database integration | ✅ Working | Phase 2 | 6 tables, ODBC connection |
| User authentication (bcrypt + JWT + API key) | ✅ Working | Phase 2 | `auth.py` |
| Encrypted credential storage (Fernet) | ✅ Working | Phase 2 | `encryption.py` |
| Variable substitution (`{{var}}`) | ✅ Working | Phase 2 | `utils.py` |
| Automation CRUD (create/read/update/delete) | ✅ Working | Phase 2 | `crud.py` + `main.py` |
| Template system | ✅ Working | Phase 2 | `is_template` flag |
| Execution history tracking | ✅ Working | Phase 3 | `execution_history` table |
| Structured logging (batch upload) | ✅ Working | Phase 3 | `log_crud.py` + batch endpoint |
| Log retention/cleanup | ✅ Working | Phase 3 | `DELETE /logs/cleanup` (1-10 days) |
| IST timezone columns | ✅ Working | Migration | Computed columns (+330 min) |
| Cron-based scheduling | ✅ Working | Phase 4 | `scheduled_runs` table |
| AI-guided playback (recorded steps) | ✅ Working | Phase 5 | Guided mode in AI server |
| Hermes 3 LLM Brain & Tool-Calling | ✅ Working | Phase 5 | Switched to Hermes 3 model in Ollama |
| DOM Token Pruning | ✅ Working | Phase 5 | Reduces context token overhead by ~80% |
| Self-healing MSSQL Write-back | ✅ Working | Phase 6 | Persists AI-healed locators back to database |
| Multi-locator fallback strategy | ✅ Working | Phase 6 | `fallback_helpers.py` |
| Right-click context menu (extraction) | ✅ Working | Phase 8.1 | Extract Text/Attribute/Table/Delay |
| Text extraction | ✅ Working | Phase 8.1 | `extract_with_fallback()` |
| Attribute extraction | ✅ Working | Phase 8.1 | `extract_with_fallback()` with attribute |
| Save to Excel/Word/TXT | ✅ Working | Phase 8.2 | Checkboxes + file config dialog |
| Table extraction with pagination | ✅ Working | Phase 8.3 | Column selection + pagination JS |
| Add delay (wait action) | ✅ Working | Phase 9.1 | 1-60 seconds, server-side sleep |
| Dropdown handling (native + custom) | ✅ Working | — | `select_smart()` |
| Autocomplete search select | ✅ Working | — | `select_search_smart()` |
| Client-side logging (buffer + flush) | ✅ Working | Phase 3 | `run_from_database.py` |
| Server-side logging (batch) | ✅ Working | Phase 3 | `server_logger.py` |
| Import recording to database | ✅ Working | Phase 2 | `import_to_database.py` |
| Mermaid.js Visual Representation & Graphify Export | ✅ Working | Docs & Graph | `systemPatterns.md`, `scripts/graphify_to_mermaid.py`, `MERMAID_GRAPH.md` |
| Run from database | ✅ Working | Phase 2 | `run_from_database.py` |
| Run from task text (freeform) | ✅ Working | Phase 5 | `run_from_task_txt_guided.py` |
| Conditional branching | ❌ Not built | Future | If/else based on extracted values |
| Jira/incident ticket integration | ❌ Not built | Future | Create tickets from conditions |
| Variable persistence across steps | ⚠️ Partial | Future | Stored in `page.__extracted_data__` only |
| Explicit page validation after nav | ⚠️ Available, unused | — | `validatePage` exists but not called |
| Desktop app automation | ❌ Out of scope | — | Web only |
| No-code visual designer | ❌ Out of scope | — | Python scripts only |
| Cloud deployment | ❌ Out of scope | — | Local only |

## Project Milestones

### ✅ Milestone 1: Basic Recording & Playback
- Record clicks, types, navigation
- Save to `recorded_steps.json`
- Replay via AI server

### ✅ Milestone 2: Database Integration
- FastAPI server with MSSQL
- User auth + API keys
- Automation storage in database
- Replace file-based storage

### ✅ Milestone 3: Logging & Audit Trail
- Execution history table
- Detailed execution logs
- Batch log upload
- IST timezone support
- Log retention policy

### ✅ Milestone 4: Scheduling & Templates
- Cron-based scheduling
- Template sharing across users
- Config with encrypted secrets

### ✅ Milestone 5: AI Integration
- Ollama/Llama 3.1 integration
- Task normalization
- Guided mode (recorded steps)
- Freeform mode (LLM planning)
- Confidence scoring

### ✅ Milestone 6: Self-Healing Fallback
- 10+ locator strategies captured per element
- Priority-ordered fallback during playback
- `clickWithFallback` / `typeWithFallback` commands
- LLM bypass when locators exist (faster, deterministic)

### ✅ Milestone 7: Data Extraction (Phase 8.1-8.3)
- Right-click context menu
- Text + attribute extraction
- Table extraction with column selection
- Pagination support (Next button, duplicate detection)
- Multi-format export (Excel/Word/TXT/CSV)

### ✅ Milestone 8: Delay/Wait Action (Phase 9.1)
- Add delay via context menu
- 1-60 second validation
- Server-side execution

### ✅ Milestone 10: Front-End Automation Dashboard
- Web UI replaces CLI for run/import/monitor (Enterprise Frontend Fleet workflow)
- CTO plan (`implementation_plan.md`) → Developer build → QA (29/29 tests, live E2E execution 2016 success) → Doc sync
- CLI scripts refactored to programmatic functions (backward compatible)

### 🔲 Milestone 9: Conditional Branching (Future)

- Condition evaluation on extracted variables
- If/else branching in automation flow
- Comparison operators (>, <, ==, >=, <=)
- Jira ticket creation on condition match

## What Currently Works (End-to-End)

### Flow 1: Record → Database → Replay ✅
```
1. python record_then_run.py          → Record actions in browser
2. python import_to_database.py       → Upload to MSSQL
3. python run_from_database.py        → Fetch by ID + replay
```
**Status:** Fully functional. Tested with Sastra.edu navigation automation (ID: 1).

### Flow 2: AI Freeform Execution ✅
```
1. Write task in generated_task.txt
2. python run_from_task_txt_guided.py → AI plans + executes
```
**Status:** Functional. Requires Ollama running.

### Flow 3: Data Extraction ✅
```
1. During recording: Right-click → Extract Text/Attribute/Table
2. Configure save options (Excel/Word/TXT)
3. During playback: Data extracted + saved to files
```
**Status:** Functional. Table pagination works with duplicate detection.

## Known Issues

### 1. Plan Caching Disabled
- **Issue:** `replay_enabled = False` and `record_enabled = False` in AI server
- **Impact:** Every freeform run calls LLM (slower for repeated tasks)
- **Workaround:** Use guided mode (recorded steps) for repeated tasks — no LLM needed

### 2. No Explicit Navigation Validation
- **Issue:** `validatePage()` exists in `fallback_helpers.py` but not called after `navigate`
- **Impact:** Navigation failures might not be caught immediately
- **Workaround:** Playwright's built-in `domcontentloaded` waiting provides basic safety

### 3. Variable Persistence Limited
- **Issue:** Extracted data stored in `page.__extracted_data__` (in-memory only)
- **Impact:** Variables not accessible for conditional logic across steps
- **Future fix:** Implement variable context that persists through execution

### 4. LLM Sometimes Returns Invalid Actions
- **Issue:** LLM may use `by='name'` (unsupported) or wrong field names
- **Mitigation:** `normalize_action()` auto-fixes common mistakes
- **Status:** Handled, but edge cases may still occur

### 5. Hardcoded API Key in Scripts
- **Issue:** `run_from_database.py` has API key hardcoded
- **Impact:** Key exposed in source code
- **Future fix:** Move to environment variable or config file

### 6. Database Echo Enabled
- **Issue:** `database.py` has `echo=True` (SQL logging)
- **Impact:** Verbose console output in production
- **Future fix:** Set to `False` for production

### 7. CORS Wide Open
- **Issue:** `allow_origins=["*"]` in FastAPI
- **Impact:** Any origin can call API
- **Future fix:** Restrict to specific origins in production

## Test Coverage

### API Server Tests ✅
- `test_connection.py` — DB connection
- `test_endpoints.py` — Health, automations, execute
- `test_full_flow.py` — Execution + logging
- `test_logging.py` — Log CRUD
- `test_schema_changes.py` — IST + automation_id

### Playwright Client Tests ✅
- `test_webai.py` — Snapshot, command dispatch, WebSocket
- `test_cdp_fixes.py` — CDP functions
- `test_cdp_ids.py` — CDP element ID handling
- `test_context_elements.py` — Interactive element detection
- `test_e2e_dropdowns.py` — Native + custom dropdowns (E2E)
- `test_select_smart.py` — Select smart function
- `test_semantic_commands.py` — Semantic command dispatch
- `test_phase1_locators.py` — Locator capture verification
- `test_quick.py` — Recorded steps structure
- `test_error_logging.py` — Error logging with stacktraces

### Untested Areas
- Table extraction with real multi-page tables
- Save-to-file during playback (Excel/Word)
- Cron scheduling execution
- Template cloning flow
- Encryption/decryption round-trip with real credentials

## Recently Fixed Issues

0. **Autonomous Navigation Engine Hardening (Decision 16 & Decision 17) (2026-09-20)**: Implemented Read-First and Anti-Loop system prompting along with an Action Deduplication Circuit Breaker and Proactive HITL Escalation in `local_webai_server_guided.py`. Instructed planner LLM to inspect visible viewport text first for informational queries and emit `{"action": "done", "summary": "<found info>"}` immediately if visible, recognized dropdown menu toggles to target child links directly, and prevented emitting identical non-navigating actions. Tracked `(action, target, url)` signatures in `handle_client`; when 2 identical non-navigating actions occur, automatically overwrites the plan with `request_help`, triggering `HITLPlugin` Observer Mode, and cleanly resets state counters upon resume. Verified with new test suite `tests/test_circuit_breaker_anti_loop.py` (9/9 PASS) and full regression suite (54/54 PASS).
0. **Pure Autonomous AI Navigation Entry Point (`run_autonomous.py`) (2026-09-20)**: Created dedicated entry point `webai_playwright_python/run_autonomous.py` for purely autonomous, blank-slate AI browser navigation. Reads the natural language prompt from `generated_task.txt`, launches Chromium (`headless=False`), and delegates full agentic navigation to the local WebAI server without loading or executing `recorded_steps.json`. Includes UTF-8 stream safeguards and clean lifecycle resource cleanup in a `finally` block.
0. **Phase 15: Kimi K3 Provider Integration & Multimodal Visual-DOM Planning (2026-09-18)**: Implemented OpenAI-compatible `kimi_client.py` using `httpx.AsyncClient` supporting `KIMI_API_KEY`, `KIMI_BASE_URL`, `KIMI_MODEL`, and `KIMI_TEMPERATURE`. Integrated `format_vision_message` for multimodal base64 screenshot payloads and `preserve_reasoning_envelope` for `reasoning_content` and `tool_calls` preservation in multi-turn chat. Added `llm_plan_chat` provider routing in `local_webai_server_guided.py` for freeform and fallback planning, keeping guided replay mode (`locators` present) 100% untouched. Verified via `scratch/test_kimi_k3_client.py` (6/6 PASS) and full regression suite (47/47 PASS).
0. **Phase 12: JS Telemetry Injector (Shield 1: Smart Filtering & Shield 2: Mutation Verification) (2026-08-30)**: Injected capture-phase click listener into `HITLPlugin` during Observer Mode, capturing human clicks into `window.__webai_telemetry` and returning telemetry in the resolution payload. Implemented Shield 1 Smart Semantic Filtering (discarding dead/empty element clicks and excluding root container text) and Shield 2 DOM Mutation Verification (attaching `MutationObserver` for 800ms post-click to discard unresponsive buttons). Verified with Rule 7 test suites `scratch/test_mutation_observer.py` (100% PASS) and `scratch/test_telemetry_injector.py` (100% PASS), and full 19/19 regression suite.
1. **Client & Server Multi-Locator Priority Unification (2026-08-30)**: Unified client-side `LOCATOR_PRIORITY` dictionary in `fallback_helpers.py` with the server's 13-key 0-indexed dictionary in `local_webai_server_guided.py`. Added resolution handlers for `alt`, `aria-label`, and `title` across `_create_locator_obj`, `type_with_fallback`, and `extract_with_fallback`. Verified via `scratch/test_unified_13_locators.py` (5/5 PASS) and full regression suite (12/12 PASS).
1. **Multi-Tab Blindness Resolution in AI Client (2026-08-29)**: Resolved issue where opening new tabs (e.g. clicking `target="_blank"` product links on Flipkart) caused the AI server to get stuck in an infinite click loop. `_execute_command` in `webai_playwright_python/webai_playwright/ai.py` now dynamically inspects `page.context.pages[-1]` to target `active_page` for all CDP and Playwright actions. Verified with unit test suite `webai_playwright_python/test_multi_tab.py` (100% PASS).
2. **AI WebSocket server flooded with handshake errors (2026-07-29)**: The `webai_local_server` terminal filled with repeating `EOFError: stream ends after 0 bytes` → `websockets.exceptions.InvalidMessage` tracebacks. Root cause: health-check probes hitting port 8765 — the dashboard's `/api/health` used `_probe_tcp()` (raw TCP connect + close, 0 bytes sent) polled every 30s by the SPA, and the `websockets` library logs an ERROR traceback for any connection that dies before/during the HTTP upgrade. Two-layer fix: (a) dashboard `dashboard_health()` now uses `_probe_ws()` (sends a valid HTTP/1.1 request line); (b) hardened `local_webai_server_guided.py` itself — `_http_health_response()` registered as `process_request` answers plain HTTP requests with a clean `200 OK` (no `InvalidUpgrade` traceback), and `_EmptyProbeNoiseFilter` downgrades empty-probe (`EOFError ... "0 bytes"`) `opening handshake failed` records from ERROR to DEBUG while genuine failures stay at ERROR. Verified by `scratch/test_ws_probe_fix.py` E2E (bare TCP probes silent, HTTP GET → 200, garbage bytes still log genuine ERROR, real WS client unaffected) + 34/34 pytest pass.
2. **Executions stuck in "running" forever**: Nothing called `PUT /executions/{id}` after CLI-triggered runs. The dashboard's playback watcher (`process_manager.py`) now finalizes status (`success`/`failed`) + writes an audit log on process exit.
3. **`GET /automations` 500 on MSSQL**: `crud.get_user_automations` used `OFFSET/LIMIT` without `ORDER BY` — MSSQL rejects this. Added `.order_by(models.Automation.id.desc())` (matches the docstring's "newest-first" promise).
4. **AI server startup crash (cp1252)**: `local_webai_server_guided.py` emoji prints crashed on Windows terminals. Fixed centrally by forcing UTF-8 `sys.stdout`/`sys.stderr` reconfiguration at module startup.
5. **API Server Startup Failures (Schemas)**: `schemas.py` was accidentally truncated in a draft commit, causing `AutomationCreate` missing errors. Restored the original schemas and replaced `EmailStr` with `Optional[str]` to fix `email-validator` import errors.
6. **Windows UnicodeEncodeError**: Removed unicode emojis (🚀, ✅, ❌) from `run.py`, `main.py`, and `database.py` print statements, which were causing the server to crash on startup in Windows terminals using `cp1252` encoding.


## What's Left to Build

### High Priority (User Requested)
1. **Conditional branching** — if extracted_value > threshold → take action
2. **Jira integration** — create tickets based on conditions
3. **Variable persistence** — carry extracted values between steps for condition checks

### Medium Priority
4. **Explicit page validation** — call `validatePage` after navigation
5. **Production hardening** — disable echo, restrict CORS, externalize API key
6. **Error recovery improvements** — smarter retry with LLM reasoning

### Low Priority
7. **Plan caching re-enablement** — for faster freeform repeated tasks
8. **Multi-browser support** — Firefox/WebKit (currently Chromium only)
9. **Visual workflow designer** — no-code interface
10. **Cloud deployment** — Docker + cloud database

## Related Documents
- `activeContext.md` — Current session state and next steps
- `decisionLog.md` — Architectural decisions behind these features
- `systemPatterns.md` — How implemented features work