# Graph Report - AILearn  (2026-12-06)

## Corpus Check
- 808 files · ~1,741,364 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 3180 nodes · 4858 edges · 324 communities (284 shown, 40 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 179 edges (avg confidence: 0.61)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `1753c8a8`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Recent Work Completed
- Active Context — WebAI Platform
- Open Questions / Decisions Pending
- Immediate Next Steps (If User Requests)
- Current Session (2026-07-18)
- AGENTS.md
- rules/graphify.md
- workflows/graphify.md
- test_cdp_fixes.py
- fallback_helpers.py
- How to Run the WebAI Automation Project
- test_quick.py
- test_error_logging.py
- import_to_database.py
- test_phase1_locators.py
- Project Milestones
- Design Patterns
- graphify_to_mermaid.py
- crawl_helper.py
- AI Assistant Core Rules
- Page
- crud.py
- app.js
- Tech Context — WebAI Platform
- PlaybackProcessManager
- Any
- run_automation_endpoint
- dashboard_server.py
- MonkeyPatch
- test_dashboard_enhancements.py
- test_ws_probe_fix.py
- .json
- Implementation Plan — WebAI Front-End Automation Dashboard
- benchmark_modal_speed.py
- _safe_detail
- test_dashboard_recording.py
- test_dashboard_api.py
- validate_steps_payload
- Decision Log — WebAI Platform
- Decision 1: Multi-Locator Fallback vs Single Selector
- Decision 2: LLM Bypass for Click/Type When Locators Exist
- test_e2e_recording_full.py
- derive_base_url
- Decision 4: Fernet Symmetric Encryption for Credentials
- Decision 5: IST Timezone Computed Columns
- Decision 6: Batch Logging vs Individual Log Entries
- Decision 7: WebSocket for AI Server vs HTTP Polling
- Decision 8: Task Normalization Before LLM
- Decision 9: Action Normalization (LLM Tolerance)
- Decision 10: Plan Caching Disabled
- Decision 11: Right-Click Context Menu for Extraction
- Decision 12: Table Extraction via Injected JavaScript
- Decision 13: Database-Backed Orchestration vs File-Based
- Decision 17: Front-End Dashboard as Orchestration Layer (Not API Server Extension)
- Decision 3: Local Ollama vs Cloud LLM API
- build_task_text
- TestAuthEnforcement
- Decision 18: Probe-Tolerant WebSocket Server (process_request + logging filter)
- TestImportValidation
- test_dashboard_ui.py
- migrate_indexes.py
- test_dashboard_visual.py
- Page
- Path
- HITLPlugin
- Step
- handle_client
- ai.py
- HITLPlugin
- Any
- _compact_context
- AudioCapturePlugin
- test_hitl_plugin.py
- test_phase8_autonomous_handoff.py
- test_run_hybrid.py
- MockPage
- _compact_context
- test_circuit_breaker_anti_loop.py
- Any
- Page
- MockPage
- dashboard_health
- save_synthesized_skill
- TaskDone
- _prune_dom_snapshot
- .json
- test_skill_mapping.py
- test_run_hybrid.py
- test_unified_13_locators.py
- skill_executor.py
- Any
- skill_synthesizer.py
- synthesize_automation_skill
- execute_skill_endpoint
- test_dashboard_skill_delete.py
- activeContext.md
- run_skill.py
- Exception
- Page
- Previous Session (2026-08-29)
- MockLocator
- tests/test_dashboard_api.py
- validate_steps_payload
- Previous Session (2026-08-27)
- _execute_command
- dash_synthesize.py
- Product Context — WebAI Platform
- normalize_task
- ServerLogger
- TestAuthEnforcement
- _env
- .get
- Active Context  WebAI Platform
- Previous Session (2026-09-09)
- select_smart
- chat/views.py
- find
- .on
- Decision 16: Read-First System Prompting & Anti-Loop Directives
- Decision 17: Action Deduplication Circuit Breaker & Proactive HITL Escalation
- Decision 18: Skill Synthesis (Auto-Saving Successful Agentic Workflows)
- Decision 19: Dashboard Skill Management (Delete Functionality)
- Project Brief — WebAI Platform
- Path
- Animation
- Active Context — WebAI Platform
- websocket_client.py
- domManip
- re
- test_multi_skill_library.py
- _extract_json_array
- actions.js
- test_hitl_plugin.py
- test_skill_mapping.py
- encryption.py
- utils.py
- intent_router.py
- get_interactive_elements
- FakeCDP
- consolidated
- MockLocator
- local_webai_server_bkp_notneeded.py
- validate_steps_payload
- test_skill_synthesis_auto_save.py
- chatapp/views.py
- nodeName
- Server Restart Instructions
- Quick Start Commands
- extracted_data_5ec6ed83.md
- D
- login
- Open Questions / Decisions Pending
- test_logging.py
- _send_command_response
- theme.js
- Dropdown
- config.py
- Quick start scripts for Windows
- test_action_normalization.py
- test_semantic_commands.py
- ChatappConfig
- ChatConfig
- main
- urlify.js
- AILearn
- get_ist_now
- assignment_a7a5ec4a.md
- Decisiontree criterion results_4ecaedad.md
- extracted_table1_01fb1410.md
- 0001_initial.py
- 0002_chatmessage_user_alter_chatmessage_session_id.py
- 0003_remove_chatmessage_user.py
- 0004_chatmessage_user.py
- 0005_rename_user_chatmessage_users.py
- 0006_rename_users_chatmessage_user.py
- asgi.py
- mychatproject/settings.py
- mychatproject/urls.py
- mychatproject/wsgi.py
- webai_api_server/__init__.py
- run.py
- test_connection.py
- test_full_flow.py
- test_schema_changes.py
- webai-playwright
- test_phase1_config_and_postgres.py
- FakeKeyboard
- test_phase4_containers_and_cloudrun.py
- skill_executor.py
- get_snapshot
- .transcribe_segments
- Any
- 3. 10-Minute Live Client Demo Script
- MockPage
- Decision 14: Semantic Verification & Conditional Assertions
- skill_synthesizer.py
- test_skill_synthesis_auto_save.py
- encryption.py
- Open Questions / Decisions Pending
- Previous Session (2026-12-05)
- .save_skill
- Decision: Refactoring `recorder.py` to Event Bus & Plugin Isolation
- RuntimeError
- Decision 24: Simultaneous Voice + Multi-Action HITL Recording, MSSQL HITL Learned Memory Store & Voice+DOM Self-Healing
- Decision 26: Multi-Backend Database Layer (Supabase PgBouncer + Legacy MSSQL) & Dynamic `SystemSetting` Runtime Config
- Decision 27: Corporate LDAP / SSO (Supabase Auth) & Role-Based Access Control (RBAC) in Dashboard
- Decision 29: Google Cloud Run Containerization, Headless Safeguards & Secret Manager Bootstrap
- Decision 30: Concurrency-Safe Cold-Start Settings Seeding & Enterprise Demo Readiness Verification
- Decision 31: Dashboard Autonomous AI Prompt Execution & Cloud Run Chromium Bundling
- deploy_gcp_cloudrun.sh
- MonkeyPatch
- Page

## God Nodes (most connected - your core abstractions)
1. `_dispatch_command()` - 55 edges
2. `Decision Log — WebAI Platform` - 35 edges
3. `User` - 33 edges
4. `handle_client()` - 30 edges
5. `SkillSynthesizer` - 30 edges
6. `Step` - 30 edges
7. `WebRecorder` - 30 edges
8. `StorageAdapter` - 26 edges
9. `SkillExecutor` - 23 edges
10. `handle_client()` - 22 edges

## Surprising Connections (you probably didn't know these)
- `Meta` --uses--> `User`  [INFERRED]
  mychatproject/chat/forms.py → WEBAI_AUTOMATION/webai_api_server/models.py
- `UserRegisterForm` --uses--> `User`  [INFERRED]
  mychatproject/chat/forms.py → WEBAI_AUTOMATION/webai_api_server/models.py
- `ChatMessage` --uses--> `User`  [INFERRED]
  mychatproject/chat/models.py → WEBAI_AUTOMATION/webai_api_server/models.py
- `test_skill_synthesizer_expected_context()` --calls--> `SkillSynthesizer`  [INFERRED]
  WEBAI_AUTOMATION/scratch/test_semantic_verification.py → WEBAI_AUTOMATION/webai_playwright_python/webai_playwright/skill_synthesizer.py
- `test_click_with_fallback_semantic_guard()` --calls--> `click_with_fallback()`  [INFERRED]
  WEBAI_AUTOMATION/scratch/test_semantic_verification.py → WEBAI_AUTOMATION/webai_playwright_python/webai_playwright/fallback_helpers.py

## Import Cycles
- 3-file cycle: `WEBAI_AUTOMATION/webai_playwright_python/webai_playwright/__init__.py -> WEBAI_AUTOMATION/webai_playwright_python/webai_playwright/ai.py -> WEBAI_AUTOMATION/webai_playwright_python/webai_playwright/playwright_actions.py -> WEBAI_AUTOMATION/webai_playwright_python/webai_playwright/__init__.py`

## Communities (324 total, 40 thin omitted)

### Community 0 - "Recent Work Completed"
Cohesion: 0.10
Nodes (21): 7 Web Failure Scenario Fortification & Test Suite Verification ✅, API Server Startup Bug Fixes ✅, Auto SQL Upload in `record_then_run.py` ✅, Browser-driven UI verification (2026-07-29) ✅, Crawl4AI Integration & Semantic DOM Fingerprinting ✅, Database Migrations ✅, Graphify Knowledge Graph Integration ✅, Hermes 3 Model Integration ✅ (+13 more)

### Community 1 - "Active Context — WebAI Platform"
Cohesion: 0.11
Nodes (18): Phase 17: Distil-Whisper Transcription & Vocabulary Priming Upgrade (`audio_aligner.py`) ✅, Phase 18: Semantic Verification & Conditional Assertions (Decision 14, Rule 7 TDVC) ✅, Phase 19: New Tab Automatic Context Switching (`skill_executor.py`) (Rule 7 TDVC) ✅, Phase 20: Semantic Verification HITL Interception & Auto-Resumption (Rule 7 TDVC, Rule 9) ✅, Phase 21: Automation-to-Skill Mapping & Nested Dashboard Rendering (Rule 7 TDVC, Rule 3) ✅, Phase 22: Decoupled Skill Synthesis Subprocess Execution (`dash_synthesize.py`) (Rule 3, Rule 7 TDVC) ✅, Phase 23: Windows Console UTF-8 & Global `safe_print` Wrapper (`skill_executor.py`, `dashboard_server.py`) (Rule 3) ✅, Phase 24: Pure Autonomous AI Navigation Entry Point (`run_autonomous.py`) (Rule 3) ✅ (+10 more)

### Community 2 - "Open Questions / Decisions Pending"
Cohesion: 0.12
Nodes (11): Attach plugin to WebRecorder instance by subscribing to event bus., Any, Page, Event Bus Core Engine for Browser Recording.     Intercepts raw CDP user interac, Start recording session and broadcast recording_started event to plugins., Register and attach a plugin to this recorder event bus., Subscribe a listener callback to a specific event or '*' for all events., Unsubscribe a listener callback. (+3 more)

### Community 3 - "Immediate Next Steps (If User Requests)"
Cohesion: 0.07
Nodes (34): main(), TDVC Test Suite: Verifying Structural CSS Demotion (:nth-child / :nth-of-type) i, DOM Scenario:     - Container with 3 children:       1. Header       2. <div cla, test_structural_css_demoted_behind_semantic_text(), Test suite for verifying all 13 locator strategies in fallback_helpers.py.  This, Verify _create_locator_obj constructs valid locators for all 13 types., Verify click_with_fallback works with all 13 locator types including alt, aria-l, Verify type_with_fallback works with input locators including aria-label, title, (+26 more)

### Community 4 - "Current Session (2026-07-18)"
Cohesion: 0.18
Nodes (19): buffer_log(), create_execution_record(), fetch_automation_steps(), flush_logs(), log(), main(), Run automation from API database - Simple file-based approach.  This script de, Save steps to JSON file (+11 more)

### Community 7 - "workflows/graphify.md"
Cohesion: 0.05
Nodes (67): LogBatchCreate, LogEntryCreate, cleanup_old_logs(), create_automation(), create_config(), create_log(), create_log_batch(), create_schedule() (+59 more)

### Community 8 - "test_cdp_fixes.py"
Cohesion: 0.09
Nodes (25): Verify _normalize_history_step retains extract_text and extract_table action sem, test_normalize_history_step_extraction(), Test suite for Phase 29: Simultaneous Voice + Multi-Action HITL Recording, MSSQ, Test creating and retrieving HITL learned memory via SQLAlchemy Session and CRUD, Test hitl_memory_store.py save and lookup with local JSON fallback., Verify drag_and_drop_with_fallback executes locator drag_to and coordinate fallb, Verify _normalize_history_step preserves multi-actions (drag_and_drop, scroll_pa, Verify that a second HITL intervention on the same page/context resolves cleanly (+17 more)

### Community 9 - "fallback_helpers.py"
Cohesion: 0.08
Nodes (4): Shim module for the WebAI Local Server.  This file acts as a top-level export, _looks_like_navigation_issue(), _looks_like_not_found(), Proxy module providing backwards compatibility for tests importing local_webai_s

### Community 10 - "How to Run the WebAI Automation Project"
Cohesion: 0.18
Nodes (10): 1. Start the API Server (Terminal 1), 2. Start the AI Server (Terminal 2), 3. Start the Ollama Server (Terminal 3), 4. Run the Client Script (Terminal 4), 5. (Optional) Start the Web UI Dashboard (Terminal 5), 6. (Optional) Graphify update and mermaid diagram update, 7. Run a Pure Autonomous Freeform TaskNote:, Available Client Scripts: (+2 more)

### Community 11 - "test_quick.py"
Cohesion: 0.33
Nodes (5): Quick Test: Verify Playback Works, Test that generated_task.txt matches recorded steps, Test that recorded_steps.json has correct structure, test_recorded_steps_structure(), test_task_text_generation()

### Community 12 - "test_error_logging.py"
Cohesion: 0.50
Nodes (3): Test error logging with stacktrace capture Forces an error scenario to verify s, Test that errors are logged with full stacktraces, test_error_logging()

### Community 13 - "import_to_database.py"
Cohesion: 0.24
Nodes (10): import_recording(), login_user(), main(), Any, Import recorded_steps.json into the WebAI API database.  This script bridges t, Interactive CLI wrapper for importing `recorded_steps.json` into the database., Register a new user account via the API server.      Args:         username:, Authenticate a user and retrieve their API key.      Args:         username: (+2 more)

### Community 16 - "Project Milestones"
Cohesion: 0.06
Nodes (35): 1. Plan Caching Disabled, 2. No Explicit Navigation Validation, 3. Variable Persistence Limited, 4. LLM Sometimes Returns Invalid Actions, 5. Hardcoded API Key in Scripts, 6. Database Echo Enabled, 7. CORS Wide Open, API Server Tests ✅ (+27 more)

### Community 17 - "Design Patterns"
Cohesion: 0.06
Nodes (32): 1. Browser Robot ↔ AI Brain (WebSocket), 2. Browser Robot ↔ API Server (HTTP REST), 3. AI Brain ↔ API Server (HTTP REST), 4. AI Brain ↔ Ollama (HTTP), Action Deduplication Circuit Breaker Pattern (Decision 17), Autonomous Navigation Hardening Patterns, Component Relationships, Critical Implementation Paths (+24 more)

### Community 18 - "graphify_to_mermaid.py"
Cohesion: 0.27
Nodes (11): generate_community_mermaid(), generate_god_nodes_mermaid(), main(), Any, Graphify to Mermaid Exporter  Reads graphify-out/graph.json and generates clean,, Sanitize node IDs for Mermaid compatibility., Sanitize labels for Mermaid node boxes., Generate Mermaid flowchart grouped by communities (filtering to code nodes only) (+3 more)

### Community 19 - "crawl_helper.py"
Cohesion: 0.22
Nodes (8): build_element_fingerprint(), generate_page_summary(), html_to_llm_markdown(), Any, Crawl4AI Helper Module for LLM Markdown Page Understanding & Semantic Fingerprin, Convert raw HTML DOM into clean, noise-free LLM Markdown.     Strips scripts, st, Extract a concise 1-2 sentence page summary from LLM Markdown content., Build a rich semantic fingerprint for recorded elements.     Includes tag, role,

### Community 20 - "AI Assistant Core Rules"
Cohesion: 0.14
Nodes (13): 10. Strict Prompting Contracts, 11. Autonomous E2E Validation Loop (Self-Healing), 1. Documentation & Code Synchronization, 2. Memory Bank Maintenance, 3. Code Quality & Style, 4. Testing & Verification, 5. Dependency Management, 6. Safety & Permissions (+5 more)

### Community 21 - "Page"
Cohesion: 0.08
Nodes (41): build_subgoal_prompt(), build_system_prompt(), cache_get_plan(), _cache_key(), cache_put_plan(), _compact_context(), _env(), _extract_json_array() (+33 more)

### Community 22 - "crud.py"
Cohesion: 0.07
Nodes (43): create_automation(), create_execution(), create_schedule(), create_user(), delete_automation(), get_automation(), get_automation_config(), get_due_schedules() (+35 more)

### Community 23 - "app.js"
Cohesion: 0.16
Nodes (47): api(), applyRbacUI(), automationNameFor(), bindEvents(), canDevelopRole(), clearSession(), confirmDelete(), confirmRun() (+39 more)

### Community 24 - "Tech Context — WebAI Platform"
Cohesion: 0.06
Nodes (32): 1. Install ODBC Driver 17 for SQL Server, 2. Create Database, 3. Install Python Dependencies, 4. Initialize Database Tables, 5. Pull Ollama Model, Additional (for data extraction features), AI Server (optional env vars, with defaults), Dashboard Server (optional env vars, with defaults) (+24 more)

### Community 25 - "PlaybackProcessManager"
Cohesion: 0.07
Nodes (24): Popen, build_service_environments(), main(), Cloud Run Multi-Service Entrypoint for WebAI Local Server & Dashboard.  Launches, Build isolated environment dictionaries for the AI WebSocket Brain and Dashboard, Gracefully stop a child subprocess with SIGTERM, escalating to kill on timeout., Start AI Brain in background and Dashboard server in foreground with signal forw, _terminate_process() (+16 more)

### Community 26 - "Any"
Cohesion: 0.12
Nodes (27): _buffer_log(), delete_automation(), _flush_orchestration_logs(), get_automation(), get_execution_logs(), list_automations(), list_executions(), list_runs() (+19 more)

### Community 27 - "run_automation_endpoint"
Cohesion: 0.20
Nodes (11): AutonomousTaskRequest, LoginPayload, BaseModel, Payload for triggering an automation run from the dashboard., Payload for running a plain-English autonomous AI task from the dashboard., Result of a successfully dispatched automation run., Trigger browser playback of a database-backed automation.      Replaces the in, Credentials forwarded to the API server's /auth/login endpoint. (+3 more)

### Community 28 - "dashboard_server.py"
Cohesion: 0.09
Nodes (22): _FakeBlob, _FakeBucket, _FakeGCSClient, Any, MonkeyPatch, Path, Phase 3 TDVC Test Suite: Stateless StorageAdapter (local + GCS), Unified VisionL, StorageAdapter in gcs mode uploads, downloads, lists, and deletes blobs in the t (+14 more)

### Community 29 - "MonkeyPatch"
Cohesion: 0.07
Nodes (16): FakeResponse, Any, MonkeyPatch, Health endpoint always reports dashboard status plus dependency probes., Proxy endpoints forward auth headers and surface upstream errors., Import endpoint rejects malformed uploads before touching the API server., Run endpoint orchestration (subprocess spawn stubbed out)., Autonomous AI prompt execution endpoint, RBAC, and Cloud Run container readiness (+8 more)

### Community 30 - "test_dashboard_enhancements.py"
Cohesion: 0.23
Nodes (11): _api_online(), _dashboard_online(), main(), E2E test: Dashboard enhancements (delete + stale reconciliation).  Playwright, Run all enhancement tests., Check if the dashboard server is reachable., Check if the API server is reachable., Test that the delete button appears and opens a confirmation modal. (+3 more)

### Community 31 - "test_ws_probe_fix.py"
Cohesion: 0.24
Nodes (11): bare_tcp_probe(), garbage_probe(), http_get_probe(), main(), E2E verification for the WebSocket probe-tolerance fix in webai_local_server/lo, Connect and close without sending a single byte (old _probe_tcp)., Send a plain HTTP/1.1 GET (dashboard _probe_ws) and return the response., Send non-HTTP garbage bytes (genuine malformed request). (+3 more)

### Community 32 - ".json"
Cohesion: 0.07
Nodes (30): _arrayLikeToArray(), augment(), buildAstral(), cacheAstral(), cacheInvertedBmp(), charCode(), clipDuplicates(), copyRegex() (+22 more)

### Community 33 - "Implementation Plan — WebAI Front-End Automation Dashboard"
Cohesion: 0.18
Nodes (10): 1. Objective, 2. Architecture, 3. API Contract (Dashboard Server), 4. CLI Refactoring (Workflow Requirement), 5. Front-End, 6. Environment & Dependencies, 7. QA Plan, 8. Documentation Plan (Doc Agent) (+2 more)

### Community 34 - "benchmark_modal_speed.py"
Cohesion: 0.28
Nodes (8): _api_online(), main(), Any, Benchmark: Modal rendering response time.  Measures the latency of the endpoin, Return the response time in milliseconds for a GET request., Check if the API server is reachable., Run the benchmark and print results., _time_get()

### Community 35 - "_safe_detail"
Cohesion: 0.05
Nodes (41): 1. REST API (like sending mail) 📮, 2. WebSocket (like a phone call) 📞, A real-world analogy, A) Recording Mode — watching you, ✅ Already working, B) Playback Mode — doing it for you, 🛠️ Common Problems & Fixes, 📦 Component 1: The Warehouse (`webai_api_server`) (+33 more)

### Community 36 - "test_dashboard_recording.py"
Cohesion: 0.36
Nodes (7): _dashboard_online(), main(), Test suite for the Dashboard Interactive Recording endpoint.  Tests:   1. POST /, Test 401 when X-API-Key is missing., Test 422 when required fields are missing., test_recording_endpoint_auth(), test_recording_endpoint_validation()

### Community 37 - "test_dashboard_api.py"
Cohesion: 0.14
Nodes (14): TDVC Test Suite for Phase 6: Semantic Intent Router & Agentic Handoff Engine (Ru, test_intent_routing_and_variable_extraction(), test_no_matching_skill_fallback(), IntentRouter, load_local_skills(), Any, Semantic Intent Router & Agentic Handoff Module for WebAI Local AI Server.  Anal, Extracts and binds JSON classification output from Ollama to full skill dict. (+6 more)

### Community 38 - "validate_steps_payload"
Cohesion: 0.24
Nodes (8): TDVC Assertion:     Assert that when Playwright throws a TimeoutError during com, Mock an AI server loop where an injected Playwright TimeoutError is simulated, test_client_handles_playwright_timeout(), test_server_dynamic_popup_retry_on_timeout(), test_execute_command_fallback_single_page(), test_execute_command_uses_active_page_from_context(), _execute_command(), Execute a single AI command against the active Playwright page with timeout safe

### Community 39 - "Decision Log — WebAI Platform"
Cohesion: 0.15
Nodes (12): Context, Context, Decision 20: Transcriber Strategy Pattern & SenseVoice Support, Decision 24: Variable Persistence Model (Pending), Decision 25: Jira Integration Approach (Pending), Decision 28: Stateless Artifact `StorageAdapter` (GCS + Local) & Unified `VisionLLMRouter`, Decision, Decision (+4 more)

### Community 40 - "Decision 1: Multi-Locator Fallback vs Single Selector"
Cohesion: 0.29
Nodes (7): Alternatives Considered, Context, Decision 1: Multi-Locator Fallback vs Single Selector, Decision, Impact, Implementation, Rationale

### Community 41 - "Decision 2: LLM Bypass for Click/Type When Locators Exist"
Cohesion: 0.29
Nodes (7): Alternatives Considered, Code Location, Context, Decision 2: LLM Bypass for Click/Type When Locators Exist, Decision, Impact, Rationale

### Community 42 - "test_e2e_recording_full.py"
Cohesion: 0.48
Nodes (6): _check_servers(), main(), _obtain_api_key(), Full E2E Verification for Dashboard Recording Feature.  Prerequisites:   API Ser, test_api_e2e_record_dispatch(), test_ui_e2e_recording_modal()

### Community 43 - "derive_base_url"
Cohesion: 0.06
Nodes (14): computeStyleTests(), dataAttr(), finalPropName(), getData(), Identity(), leverageNative(), NOTE: This can be skipped if there are no unmatched elements (i.e., `matchedCoun, TODO: Now that all calls to _data and _removeData have been replaced (+6 more)

### Community 44 - "Decision 4: Fernet Symmetric Encryption for Credentials"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision, Decision 4: Fernet Symmetric Encryption for Credentials, Impact, Rationale

### Community 45 - "Decision 5: IST Timezone Computed Columns"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision, Decision 5: IST Timezone Computed Columns, Impact, Rationale

### Community 46 - "Decision 6: Batch Logging vs Individual Log Entries"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision, Decision 6: Batch Logging vs Individual Log Entries, Impact, Rationale

### Community 47 - "Decision 7: WebSocket for AI Server vs HTTP Polling"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision, Decision 7: WebSocket for AI Server vs HTTP Polling, Impact, Rationale

### Community 48 - "Decision 8: Task Normalization Before LLM"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision, Decision 8: Task Normalization Before LLM, Impact, Rationale

### Community 49 - "Decision 9: Action Normalization (LLM Tolerance)"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision, Decision 9: Action Normalization (LLM Tolerance), Impact, Rationale

### Community 50 - "Decision 10: Plan Caching Disabled"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision 10: Plan Caching Disabled, Decision, Impact, Rationale

### Community 51 - "Decision 11: Right-Click Context Menu for Extraction"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision 11: Right-Click Context Menu for Extraction, Decision, Impact, Rationale

### Community 52 - "Decision 12: Table Extraction via Injected JavaScript"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision 12: Table Extraction via Injected JavaScript, Decision, Impact, Rationale

### Community 53 - "Decision 13: Database-Backed Orchestration vs File-Based"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision 13: Database-Backed Orchestration vs File-Based, Decision, Impact, Rationale

### Community 54 - "Decision 17: Front-End Dashboard as Orchestration Layer (Not API Server Extension)"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision 17: Front-End Dashboard as Orchestration Layer (Not API Server Extension), Decision, Impact, Rationale

### Community 55 - "Decision 3: Local Ollama vs Cloud LLM API"
Cohesion: 0.33
Nodes (6): Alternatives Considered, Context, Decision, Decision 3: Local Ollama vs Cloud LLM API, Impact, Rationale

### Community 56 - "build_task_text"
Cohesion: 0.11
Nodes (49): _dispatch_command(), Internal dispatcher for AI commands against the active Playwright page.      D, click(), click_and_input_cdp_element(), click_and_input_location(), click_by_label(), click_by_role(), click_by_text() (+41 more)

### Community 57 - "TestAuthEnforcement"
Cohesion: 0.09
Nodes (22): TDVC Test Harness for WebAI Dashboard Skill Management API Endpoints. Uses FastA, dashboard_health(), _decode_jwt_claims(), execute_skill_endpoint(), _probe_http(), _probe_tcp(), _probe_ws(), WebAI Dashboard Server — web UI + orchestration API.  This FastAPI server is t (+14 more)

### Community 58 - "Decision 18: Probe-Tolerant WebSocket Server (process_request + logging filter)"
Cohesion: 0.40
Nodes (5): Alternatives Considered, Context, Decision 18: Probe-Tolerant WebSocket Server (process_request + logging filter), Decision, Impact

### Community 59 - "TestImportValidation"
Cohesion: 0.08
Nodes (15): FakeCDPSession, FakeContext, FakeKeyboard, FakeMouse, FakePage, FakePageForWindow, Test suite for the WebAI Playwright Client.  This module contains tests verify, # NOTE: webai_playwright/__init__.py exports `ai` function which can shadow subm (+7 more)

### Community 60 - "test_dashboard_ui.py"
Cohesion: 0.67
Nodes (3): check(), main(), Browser-driven UI test for the WebAI Dashboard front-end (scratch QA tool).  D

### Community 61 - "migrate_indexes.py"
Cohesion: 0.06
Nodes (32): Engine, add_log_retention_column(), Add missing log_retention_days column to automation_configs table, Apply a schema migration to add the `log_retention_days` column.          Adds, build_engine(), get_db(), init_db(), normalize_database_url() (+24 more)

### Community 63 - "Page"
Cohesion: 0.09
Nodes (25): TDVC Test Harness for AudioCapturePlugin & WebRecorder Synchronization. Verifies, test_audio_plugin_synchronization(), main(), Phase 1 Test Suite: test_event_bus_core.py  Tests the WebRecorder Event Bus pub/, Tests that WebRecorder correctly broadcasts click and type events     with full, Tests that if a subscriber plugin raises an exception during execution,     the, Tests that DataExtractionPlugin subscribes to extract channel and safely handles, test_data_extraction_plugin_subscription() (+17 more)

### Community 64 - "Path"
Cohesion: 0.10
Nodes (3): AllowClear(), InputData(), MaximumSelectionLength()

### Community 65 - "HITLPlugin"
Cohesion: 0.14
Nodes (16): _default_gcs_client(), get_storage_adapter(), Any, Path, Stateless Artifact Storage Adapter for WebAI.  Supports seamless switching betwe, Persist raw bytes to the configured backend.          Args:             relative, List relative object keys / paths matching the given prefix.          Args:, Delete an artifact from the configured backend.          Args:             relat (+8 more)

### Community 66 - "Step"
Cohesion: 0.18
Nodes (10): Any, Converts Step dataclasses or dicts into uniform dictionaries., Queries local Ollama hermes3 model for skill synthesis and auto-parameterization, Extracts JSON payload from LLM response content and preserves locators on matchi, Synthesizes recorded browser steps and voice context into reusable AI Skill reci, Extracts core semantic keyword from voice context or step name for pre-click ver, Rule-based fallback synthesizer when Ollama is offline.         Detects typed t, Converts text into a clean snake_case variable name. (+2 more)

### Community 67 - "handle_client"
Cohesion: 0.07
Nodes (47): run_e2e_test(), build_subgoal_prompt(), cache_get_plan(), _cache_key(), cache_put_plan(), _compact_context(), _env(), extract_primary_open_url() (+39 more)

### Community 68 - "ai.py"
Cohesion: 0.17
Nodes (32): CDPSession, test_get_interactive_elements_container_tagging(), clear_element(), click_element(), detach(), execute_script(), find_elements(), focus_element() (+24 more)

### Community 69 - "HITLPlugin"
Cohesion: 0.16
Nodes (10): HITLPlugin, Any, Page, Transcribe PCM WAV audio using faster-whisper., Main entrypoint called when human intervention is required.         1. Speaks TT, Plugin that manages Human-in-the-Loop (HITL) fallback interventions., Attach to WebRecorder event bus and subscribe to intervention requests., Event bus handler when human intervention is triggered. (+2 more)

### Community 70 - "Any"
Cohesion: 0.12
Nodes (22): FakeResponse, _make_fake_jwt(), Any, MonkeyPatch, Path, Phase 2 TDVC Test Suite: Corporate LDAP / SSO Auth (Supabase Auth), Role-Based A, Missing role metadata defaults to OPERATOR; invalid Supabase login returns upstr, OPERATOR role gets 403 on delete, settings update, synthesize, and import, but c (+14 more)

### Community 71 - "_compact_context"
Cohesion: 0.50
Nodes (3): LogRecord, _EmptyProbeNoiseFilter, Downgrade 'opening handshake failed' tracebacks caused by bare TCP probes.

### Community 72 - "AudioCapturePlugin"
Cohesion: 0.18
Nodes (7): AudioCapturePlugin, Any, Plugin that captures background audio during WebRecorder sessions.     Subscribe, Attach to WebRecorder event bus and subscribe to lifecycle events., Event handler for session start., Event handler for session stop., Background thread loop recording PCM audio from default microphone.

### Community 73 - "test_hitl_plugin.py"
Cohesion: 0.10
Nodes (23): TDVC Test Suite for Phase 15: Kimi K3 Provider Integration.  Covers: 1. Provider, llm_plan_chat routes to kimi_chat when LLM_PROVIDER is 'kimi_k3', else to ollama, When a recorded step has locators, guided execution must NEVER invoke LLM (Ollam, Text-only message should produce a clean user message., Multimodal message must include OpenAI-compatible text and image_url blocks., Reasoning content and tool calls must be preserved in assistant envelopes for mu, kimi_chat must call OpenAI-compatible /chat/completions via httpx.AsyncClient an, test_format_vision_message_text_only() (+15 more)

### Community 74 - "test_phase8_autonomous_handoff.py"
Cohesion: 0.22
Nodes (10): parse_llm_plan(), TDVC Test Suite for Phase 8: Autonomous Continuation & Spatial Graph Routing (Ru, Helper function matching the server's new multi-format plan parser., test_build_spatial_prompt(), test_extract_coords_json(), test_multi_format_plan_parsing(), _build_spatial_prompt(), _extract_coords() (+2 more)

### Community 75 - "test_run_hybrid.py"
Cohesion: 0.53
Nodes (5): _evaluate_plan_reset(), Evaluates if the LLM action plan queue should be flushed based on execution stat, test_plan_flushed_on_hitl_resolution(), test_plan_flushed_on_max_failures(), test_plan_retained_on_normal_success()

### Community 76 - "MockPage"
Cohesion: 0.10
Nodes (25): dummy_wav(), DummySegment, Unit and integration tests for Audio Transcriber Strategy Pattern & Factory. Tes, Verify SenseVoiceTranscriber raises ImportError with pip instructions when funas, Creates a valid dummy WAV file >= 100 bytes., Verify get_transcriber factory returns expected strategy based on argument and e, Verify FasterWhisperTranscriber segments and text transcription., Verify SenseVoiceTranscriber generation, postprocessing, and 0..999999ms segment (+17 more)

### Community 77 - "_compact_context"
Cohesion: 0.36
Nodes (7): action_listener_loop(), load_local_skills(), main(), Any, End-to-End Hybrid Test Orchestrator for WebAI Platform.  1. Accepts hardcoded pr, Discovers and loads synthesized skills from JSON files in the workspace., Listens for incoming AI action commands (command-request) from local_webai_serve

### Community 78 - "test_circuit_breaker_anti_loop.py"
Cohesion: 0.09
Nodes (28): Any, Verify circuit breaker resets repeat_action_count when URL changes., Verify circuit breaker resets repeat_action_count when action signature changes., Verify that an early done action with summary is accepted for informational quer, Simulates the circuit breaker logic implemented in handle_client loop.     Retur, Verify BASE_PROMPT includes read-first, dropdown toggle, and anti-loop directive, Verify informational queries ('check', 'find out', 'what is') are inferred corre, Verify normalize_task injects read-first, anti-loop, and dropdown requirements. (+20 more)

### Community 81 - "Any"
Cohesion: 0.10
Nodes (18): TDVC Test Harness for AudioAligner Temporal Alignment Logic. Verifies time windo, test_audio_alignment_math(), TDVC Test Harness for AudioAligner VAD & Anti-Hallucination Configuration. Verif, Assert that AudioAligner.transcribe_audio calls model.transcribe with:     - vad, Assert that AudioAligner defaults to 'base.en' and falls back gracefully to 'bas, test_audio_vad_transcribe_kwargs(), test_model_upgrade_and_fallback(), ask_yes_no() (+10 more)

### Community 82 - "Page"
Cohesion: 0.06
Nodes (34): 1. Health Check, 2. Interactive API Docs, 📖 API Endpoints Overview, **Authentication**, **Automations (CRUD)**, 🔄 Client Integration (Next Step), ❓ Common Questions, **Configs (Variables & Secrets)** (+26 more)

### Community 83 - "MockPage"
Cohesion: 0.50
Nodes (4): get_version(), _load_meta(), Any, Metadata definitions for the WebAI Playwright Client.  Maintains versioning, aut

### Community 84 - "dashboard_health"
Cohesion: 0.12
Nodes (13): Headless E2E Test for SkillExecutor Playwright Execution. Verifies loading synth, test_e2e_skill_playback(), TDVC Test Harness for SemanticVerificationError HITL Interception in SkillExecut, test_semantic_verification_triggers_hitl_and_resumes(), TDVC Test Harness for New Tab Context Switching in SkillExecutor. Tests: 1. Sing, test_new_tab_context_switch(), test_single_tab_invariant(), TDVC Test Harness for SkillExecutor Parameter Injection & Schema Resolution. Ver (+5 more)

### Community 85 - "save_synthesized_skill"
Cohesion: 0.14
Nodes (18): _FakeResp, Any, MonkeyPatch, Path, Phase 5 Industrial Verification, Concurrent Load Benchmark & Demo Readiness Suit, Spawn 50 concurrent API requests (0 5xx errors) and verify slowapi enforces HTTP, Verify full SSO login + RBAC role matrix across OPERATOR, DEVELOPER, and ADMIN., Verify runtime /settings updates propagate live to VisionLLMRouter and StorageAd (+10 more)

### Community 86 - "TaskDone"
Cohesion: 0.06
Nodes (31): 1. Encrypted Credentials, 1. Password Hashing, 2. Encrypted Credentials, 2. Execution History, 3. API Key Authentication, 3. Template System, 4. Scheduled Runs, 4. Variable Substitution (+23 more)

### Community 88 - "_prune_dom_snapshot"
Cohesion: 0.09
Nodes (23): Ae(), B(), Be(), $e(), fe(), Ge(), ht(), Ie() (+15 more)

### Community 89 - ".json"
Cohesion: 0.08
Nodes (15): callDep(), ContainerCSS(), countResults(), DropdownCSS(), handler(), hasProp(), makeNormalize(), makeRelParts() (+7 more)

### Community 90 - "test_skill_mapping.py"
Cohesion: 0.17
Nodes (14): main(), Any, Exception, Path, Purely autonomous, blank-slate AI browser navigation entry point.  This script, Find the task prompt file, checking local and parent directories., Main execution loop for purely autonomous AI navigation., Exception or signal representing autonomous task completion. (+6 more)

### Community 91 - "test_run_hybrid.py"
Cohesion: 0.11
Nodes (6): MockKeyboard, MockLocator, MockPage, TDVC Test Suite for run_hybrid.py & TaskId Handoff Fix (Rule 7) Verifies: 1. tas, test_action_listener_loop_mock(), _send_command_response()

### Community 92 - "test_unified_13_locators.py"
Cohesion: 0.16
Nodes (17): clear_settings_cache(), _env_fallback_settings(), fetch_runtime_settings(), _gemini_vision_chat(), _ollama_vision_chat(), _openai_vision_chat(), Unified Vision LLM Router & Live Runtime Configuration Client.  Fetches dynamic, Return raw base64 payload without any ``data:<mime>;base64,`` prefix. (+9 more)

### Community 93 - "skill_executor.py"
Cohesion: 0.05
Nodes (47): timedelta, authenticate_user(), create_access_token(), generate_api_key(), get_current_user_by_api_key(), get_current_user_by_token(), get_optional_user(), get_password_hash() (+39 more)

### Community 94 - "Any"
Cohesion: 0.12
Nodes (15): Base, create_automation_config(), create_hitl_memory(), _extract_domain_and_pattern(), get_hitl_memories(), Save a user's personal config (variables + secrets) for an automation.      Ca, Update a user's config: variables, secrets, or the active flag.      Only supp, Normalize url and extract hostname domain and pattern. (+7 more)

### Community 95 - "skill_synthesizer.py"
Cohesion: 0.10
Nodes (14): G(), _arrayLikeToArray(), augment(), cacheAstral(), cacheInvertedBmp(), charCode(), clipDuplicates(), copyRegex() (+6 more)

### Community 96 - "synthesize_automation_skill"
Cohesion: 0.32
Nodes (7): Tests for decoupled skill synthesis execution.  Validates that: 1. dash_synthesi, Verify that synthesize_automation_skill spawns dash_synthesize.py with the corre, Verify that CalledProcessError from subprocess.run is mapped to HTTPException(50, test_synthesize_endpoint_handles_called_process_error(), test_synthesize_endpoint_spawns_subprocess(), Synthesize an AI Skill recipe from database automation steps.      Spawns `das, synthesize_automation_skill()

### Community 97 - "execute_skill_endpoint"
Cohesion: 0.12
Nodes (30): AutomationCreate, AutomationResponse, AutomationUpdate, AutomationWithSteps, Config, ConfigCreate, ConfigResponse, ConfigUpdate (+22 more)

### Community 98 - "test_dashboard_skill_delete.py"
Cohesion: 0.20
Nodes (9): mock_skill_environment(), Unit and integration tests for DELETE /api/skills/{slug} endpoint in dashboard_s, Verify deleting a non-existent skill returns 404., Verify invalid slugs with illegal characters are rejected with 400., Sets up a temporary skills directory and points CLIENT_DIR to tmp_path., Verify DELETE /api/skills/{slug} removes files, directory, and registry entry., test_delete_skill_invalid_slug(), test_delete_skill_not_found() (+1 more)

### Community 99 - "activeContext.md"
Cohesion: 0.22
Nodes (8): Active Context  WebAI Platform, Active Context  WebAI Platform, Current Session (2026-07-29), Current Session (2026-07-29), Dashboard Enhancements & Performance Optimization, Dashboard Enhancements & Performance Optimization, Previous Session (2026-07-18), Previous Session (2026-07-18)

### Community 100 - "run_skill.py"
Cohesion: 0.12
Nodes (4): ArrayAdapter(), BaseAdapter(), SelectAdapter(), Tags()

### Community 101 - "Exception"
Cohesion: 0.12
Nodes (6): AjaxAdapter(), DecoratedClass(), Defaults(), makeRequire(), Options(), SingleSelection()

### Community 102 - "Page"
Cohesion: 0.12
Nodes (6): FakeKeyboard, FakeLocator, FakePage, Test suite for the WebAI Playwright Client.  This module contains tests verify, test_select_smart_custom_listbox_by_role(), test_select_smart_native_select_by_label()

### Community 103 - "Previous Session (2026-08-29)"
Cohesion: 0.25
Nodes (8): Hybrid E2E Test Orchestrator (`run_hybrid.py`) & Handoff Fix ✅, Phase 10: Human-in-the-Loop (HITL) Interactive Learning & Execution Fixes ✅, Phase 11: Continuous Observer Mode & Advanced HITL Control ✅, Phase 6: Semantic Intent Router & Agentic Handoff Engine ✅, Phase 7: The Browser Handoff Engine (The Bridge) ✅, Phase 8: Autonomous Continuation & Spatial Graph Routing ✅, Previous Session (2026-08-29), System Architecture & Workflow Documentation Generated ✅

### Community 104 - "MockLocator"
Cohesion: 0.12
Nodes (17): Response, get_system_settings(), login(), Corporate LDAP / SSO credentials forwarded to Supabase Auth., Registration details forwarded to the API server's /auth/register endpoint., Proxy GET /settings to the API server to load dynamic runtime configuration., Proxy PUT /settings to the API server (restricted to ADMIN role)., Extract an error detail payload from an upstream API response.      Args: (+9 more)

### Community 105 - "tests/test_dashboard_api.py"
Cohesion: 0.50
Nodes (4): Context, Decision 18: Skill Synthesis (Auto-Saving Successful Agentic Workflows), Decision, Impact

### Community 106 - "validate_steps_payload"
Cohesion: 0.11
Nodes (13): _api_server_online(), QA suite for the WebAI Dashboard Server (webai_dashboard).  Covers two layers:, generated_task.txt content generation for guided playback., X-API-Key header enforcement on protected endpoints., Return True when a real API server answers on WEBAI_API_URL., Step-payload validation for the import endpoint., TestAuthEnforcement, TestBuildTaskText (+5 more)

### Community 107 - "Previous Session (2026-08-27)"
Cohesion: 0.29
Nodes (7): Documentation Update: Virtual Environment Activation in `how_to_run.md` ✅, Phase 1: Audio Capture & Event Synchronization ✅, Phase 2: Local Transcription & Alignment ✅, Phase 3: AI Skill Synthesis & Auto-Parameterization ✅, Phase 4: Skill Execution Engine & Dynamic Replay ✅, Phase 5: Dashboard UI Integration & Skill Management ✅, Previous Session (2026-08-27)

### Community 108 - "_execute_command"
Cohesion: 0.08
Nodes (20): main(), Test suite for Phase 12 - Shield 2: DOM Mutation Verification.  Verifies that cl, Verify Shield 2 captures Button A (DOM mutation) and discards Button B (unrespon, test_shield_2_dom_mutation_verification(), Test suite for Phase 12 - JS Telemetry Injector with Smart Semantic Filtering., Verify JS telemetry listener captures valid clicks and filters dead spaces., test_smart_semantic_filtering_telemetry(), Verify HITLPlugin uses ACTIVE_TRANSCRIBER to transcribe vocal explanations. (+12 more)

### Community 109 - "dash_synthesize.py"
Cohesion: 0.13
Nodes (3): AttachContainer(), InfiniteScroll(), MultipleSelection()

### Community 110 - "Product Context — WebAI Platform"
Cohesion: 0.09
Nodes (22): 1. Brittle Selectors → Self-Healing Automation, 2. File-Based Recordings → Database Orchestration, 3. Hardcoded Credentials → Encrypted Secret Management, 4. No Audit Trail → Full Execution Logging, 5. Manual Repetition → Scheduling, Competitive Positioning, Flow 1: Record → Save → Replay (Primary Use Case), Flow 2: AI-Driven Freeform Execution (+14 more)

### Community 111 - "normalize_task"
Cohesion: 0.19
Nodes (17): ee(), L(), N(), p(), T(), A(), c(), e() (+9 more)

### Community 112 - "ServerLogger"
Cohesion: 0.11
Nodes (11): ActionTimer, Any, Server-side logging module for the WebAI local WebSocket server.  This module, Convenience method for logging actions with standardized metadata, Context manager support, Context manager for timing actions, Manages server-side logging with buffering and batch sending to API, Initialize server logger                  Args:             api_url: API base (+3 more)

### Community 113 - "TestAuthEnforcement"
Cohesion: 0.15
Nodes (15): ElementHandle, Locator, ScrollType, Test suite for the WebAI Playwright Client.  This module contains tests verify, test_e2e_native_and_custom_dropdowns(), cdp_element_to_playwright_handle(), get_element_at_location(), get_page_screenshot() (+7 more)

### Community 115 - ".get"
Cohesion: 0.13
Nodes (7): HidePlaceholder(), InitSelection(), MaximumInputLength(), MinimumInputLength(), Placeholder(), Query(), Tokenizer()

### Community 116 - "Active Context  WebAI Platform"
Cohesion: 0.12
Nodes (16): Active Context  WebAI Platform, Autonomous AI Prompt Execution & Cloud Run Headless Chromium Readiness (Rule 7 TDVC) ✅, Client & Server Multi-Locator Priority Unification (13 Strategies) ✅, Current Session (2026-12-06), Dashboard Enhancements & Performance Optimization, Phase 12: JS Telemetry Injector (Shield 1: Smart Filtering & Shield 2: Mutation Verification) ✅, Phase 13: Dynamic Popup & Delayed DOM Re-hydration (Rule 7 TDVC) ✅, Phase 14: Audio Transcription VAD & Anti-Hallucination Upgrade (Rule 7 TDVC) ✅ (+8 more)

### Community 118 - "select_smart"
Cohesion: 0.13
Nodes (16): Unit tests for Agentic Tool Use Data Extraction in client layer. Tests extract_, Verify _dispatch_command routes extract_text and extract_table commands., Verify extract_text resolves different target shapes into locators., Verify extract_table resolves table selector and delegates to extract_table_data, Verify fallback_helpers.extract_table_data evaluates directly on a Locator eleme, test_dispatch_command_extract_text_and_table(), test_extract_table_data_with_locator(), test_extract_table_target_resolution() (+8 more)

### Community 119 - "chat/views.py"
Cohesion: 0.14
Nodes (6): ChatMessageAdmin, Meta, UserRegisterForm, ChatMessage, register(), UserCreationForm

### Community 120 - "find"
Cohesion: 0.17
Nodes (18): addCombinator(), assert(), compile(), condense(), createPositionalPseudo(), elementMatcher(), find(), markFunction() (+10 more)

### Community 121 - ".on"
Cohesion: 0.22
Nodes (3): AttachBody(), CloseOnSelect(), EventRelay()

### Community 122 - "Decision 16: Read-First System Prompting & Anti-Loop Directives"
Cohesion: 0.50
Nodes (4): Context, Decision 16: Read-First System Prompting & Anti-Loop Directives, Decision, Impact

### Community 123 - "Decision 17: Action Deduplication Circuit Breaker & Proactive HITL Escalation"
Cohesion: 0.50
Nodes (4): Context, Decision 17: Action Deduplication Circuit Breaker & Proactive HITL Escalation, Decision, Impact

### Community 124 - "Decision 18: Skill Synthesis (Auto-Saving Successful Agentic Workflows)"
Cohesion: 0.50
Nodes (4): Context, Decision 19: Dashboard Skill Management (Delete Functionality), Decision, Impact

### Community 125 - "Decision 19: Dashboard Skill Management (Delete Functionality)"
Cohesion: 0.50
Nodes (4): Context, Decision 21: Agentic Tool Use for Data Extraction, Decision, Impact

### Community 126 - "Project Brief — WebAI Platform"
Cohesion: 0.12
Nodes (16): 1. Recording (UiPath Web Recorder Equivalent), 2. Database-Backed Orchestration, 3. AI-Driven Playback, 4. Data Extraction, Core Purpose, Goals, In Scope, Key Features (+8 more)

### Community 127 - "Path"
Cohesion: 0.24
Nodes (10): addPopupIndex(), dismissAddRelatedObjectPopup(), dismissChangeRelatedObjectPopup(), dismissDeleteRelatedObjectPopup(), dismissRelatedLookupPopup(), removePopupIndex(), showAdminPopup(), showRelatedObjectLookupPopup() (+2 more)

### Community 128 - "Animation"
Cohesion: 0.15
Nodes (14): adoptValue(), ajaxConvert(), ajaxHandleResponses(), Animation(), camelCase(), createFxNow(), createTween(), defaultPrefilter() (+6 more)

### Community 129 - "Active Context — WebAI Platform"
Cohesion: 0.15
Nodes (13): Active Context — WebAI Platform, Active Files (Most Recently Modified), Current Session (2026-07-18), Current State of the Codebase, Immediate Next Steps (If User Requests), Key Context for Next Session, Option A: Implement Conditional Branching, Option B: Fix Known Issues (+5 more)

### Community 130 - "websocket_client.py"
Cohesion: 0.18
Nodes (16): get_config_value(), _load_config_file(), Any, Configuration Manager for the Playwright Client.  This module handles parsing, websocket_url(), get_ws(), _is_ws_closed(), listen() (+8 more)

### Community 132 - "domManip"
Cohesion: 0.20
Nodes (12): buildFragment(), buildParams(), cloneCopyEvent(), disableScript(), DOMEval(), domManip(), getAll(), isArrayLike() (+4 more)

### Community 133 - "re"
Cohesion: 0.38
Nodes (12): c(), F(), I(), ne(), o(), Q(), re(), te() (+4 more)

### Community 134 - "test_multi_skill_library.py"
Cohesion: 0.17
Nodes (11): TDVC Test Suite for Multi-Skill Library Architecture with Mandatory Safeguards:, Validates run_skill path resolution supports explicit sys.argv[1] or default fal, Validates that save_skill creates skills/ directory, saves skills/{slug}.json, a, Validates that sanitize_skill_filename strips directory traversal characters., Validates that skills/*.json takes precedence and mirror synthesized_skill.json, Validates that SkillExecutePayload accepts and validates a filename string., test_run_skill_cli_resolution(), test_safeguard_deduplication_in_scanner() (+3 more)

### Community 135 - "_extract_json_array"
Cohesion: 0.27
Nodes (5): TestHermesFeatures, _extract_json_array(), Strict parser: expects a JSON array; extracts first [...] if extra text exists., Sends an HTTP request to webai_api_server to persist a newly self-healed     st, _writeback_healed_step()

### Community 136 - "actions.js"
Cohesion: 0.38
Nodes (8): checker(), clearAcross(), hide(), reset(), show(), showClear(), showQuestion(), updateCounter()

### Community 137 - "test_hitl_plugin.py"
Cohesion: 0.22
Nodes (10): create_mock_page(), Any, TDVC Test Harness for HITLPlugin & Event Bus Interception (Phase 10 & 11). Verif, Create a mocked Playwright Page object simulating Observer Mode resolution., Assert HITLPlugin packages observer resolution data and transcribed voice into p, Assert HITLPlugin handles hardware/audio transcription failures gracefully witho, Assert HITLPlugin registers correctly with WebRecorder Event Bus., test_hitl_plugin_event_bus_attach() (+2 more)

### Community 138 - "test_skill_mapping.py"
Cohesion: 0.18
Nodes (9): TDVC Test Suite for Automation-to-Skill Mapping: 1. SkillSynthesizer.synthesize(, Validates POST /api/automations/{automation_id}/synthesize endpoint workflow., Validates that synthesize() adds source_automation_id at root level of skill dic, Validates that save_skill writes source_automation_id to disk in both slug and m, Validates that list_skills includes source_automation_id in the response payload, test_list_skills_extracts_source_automation_id(), test_save_skill_persists_source_automation_id(), test_synthesize_endpoint() (+1 more)

### Community 139 - "encryption.py"
Cohesion: 0.18
Nodes (7): CredentialManager, generate_new_key(), Credential encryption/decryption using Fernet symmetric encryption.  This file, Print a fresh Fernet key to copy into the `.env` file.      Run this once when, Locks and unlocks user secrets using Fernet symmetric encryption.      A singl, Turn a dict of plain secrets into an encrypted string for DB storage., Turn an encrypted string from the DB back into the original dict.          Use

### Community 140 - "utils.py"
Cohesion: 0.25
Nodes (10): extract_variables_from_steps(), merge_secrets_with_variables(), Any, Utility functions for automation processing.  This file is the "fill-in-the-bl, Merge decrypted secrets with regular variables for substitution          Args:, Replace {{variable_name}} placeholders with actual values from config, Extract all {{variable}} placeholders from steps          Args:         steps, Validate that all required variables from steps are present in config (+2 more)

### Community 141 - "intent_router.py"
Cohesion: 0.16
Nodes (13): Column, get_or_seed_settings(), Fetch all runtime settings, seeding any missing industrial defaults first., Update existing runtime settings or insert new keys in bulk.      Seeds indust, upsert_settings(), _ist_column(), _ist_now(), datetime (+5 more)

### Community 142 - "get_interactive_elements"
Cohesion: 0.25
Nodes (6): Test that playwright_actions.get_interactive_elements works correctly, test_playwright_actions_get_interactive_elements(), FakePage, Test suite for the WebAI Playwright Client.  This module contains tests verify, test_get_interactive_elements_calls_evaluate(), get_interactive_elements()

### Community 143 - "FakeCDP"
Cohesion: 0.33
Nodes (6): FakeCDP, Test suite for the WebAI Playwright Client.  This module contains tests verify, test_clear_element_object_id(), test_click_element_object_id_uses_content_quads(), test_run_function_on_backend_node_id_resolves(), test_run_function_on_object_id_no_resolve()

### Community 145 - "MockLocator"
Cohesion: 0.24
Nodes (7): UploadFile, Base-URL derivation from recorded steps., TestDeriveBaseUrl, derive_base_url(), import_automation(), Import a recorded_steps.json file as a new database automation.      Replaces, Derive an automation's starting URL from its recorded steps.      Args:

### Community 146 - "local_webai_server_bkp_notneeded.py"
Cohesion: 0.43
Nodes (7): get_query_param(), get_request_path(), handle_client(), jdump(), main(), Any, websockets API differs:     - older: ws.path     - newer: ws.request.path

### Community 147 - "validate_steps_payload"
Cohesion: 0.10
Nodes (23): Unit Tests for Agentic Data Extraction (Decision 21 - TDVC) Tests extract_text, Verify save helpers automatically create non-existent parent directories., Verify TaskDone exception is caught cleanly and not counted as a failure., Verify that extract_text and extract_table are exposed in ALLOWED_ACTIONS and sy, Verify _save_txt_extraction persists text data correctly to disk., Verify _save_excel_extraction creates a valid excel file., Verify that in a batched plan [action1, action2], if action1 fails,     the sho, test_allowed_actions_schema() (+15 more)

### Community 148 - "test_skill_synthesis_auto_save.py"
Cohesion: 0.50
Nodes (4): Context, Decision 22: Execution Loop Short-Circuiting & Locator-Based Table Extraction, Decision, Impact

### Community 150 - "nodeName"
Cohesion: 0.29
Nodes (7): boxModelAdjustment(), createButtonPseudo(), createInputPseudo(), curCSS(), getWidthOrHeight(), manipulationTarget(), nodeName()

### Community 151 - "Server Restart Instructions"
Cohesion: 0.29
Nodes (6): 1. Stop the API Server, 2. Start the API Server, 3. Test Execution Record Creation, 4. Test Client Logging, 5. Verify in Database, Server Restart Instructions

### Community 152 - "Quick Start Commands"
Cohesion: 0.29
Nodes (6): 1. Record New Automation, 2. Import to Database, 3. Run from Database, API Credentials, Quick Start Commands, Servers Running

### Community 153 - "extracted_data_5ec6ed83.md"
Cohesion: 0.33
Nodes (5): Variable: extracted_value, Variable: extracted_value, Variable: extracted_value, Variable: extracted_value, Variable: extracted_value

### Community 154 - "D"
Cohesion: 0.50
Nodes (4): Context, Decision 23: Custom Filepaths in Agentic Extraction & TaskDone Control-Flow Handling, Decision, Impact

### Community 158 - "_send_command_response"
Cohesion: 0.21
Nodes (14): Verify that hitl_memory_store can be imported and executed from AI server contex, test_ai_server_imports_hitl_memory_store(), _extract_domain_and_pattern(), _lookup_from_local_file(), lookup_hitl_memory(), Any, Modular Client/Server HITL Learned Memory Store.  Provides persistent saving a, Saves a HITL learned memory record to the central API server (MSSQL)     and mi (+6 more)

### Community 160 - "theme.js"
Cohesion: 0.80
Nodes (4): cycleTheme(), initTheme(), setTheme(), setupTheme()

### Community 162 - "config.py"
Cohesion: 0.15
Nodes (13): TDVC Test Harness for Semantic Verification & Conditional Assertions (Decision 1, test_click_with_fallback_semantic_guard(), test_rich_snapshot_semantic_matching(), test_semantic_mismatch_raises_error(), test_skill_executor_assert_handler(), test_skill_executor_template_resolution(), test_skill_synthesizer_expected_context(), test_step_schema_extension() (+5 more)

### Community 163 - "Quick start scripts for Windows"
Cohesion: 0.50
Nodes (3): Activate virtual environment, Quick start scripts for Windows, Start server

### Community 164 - "test_action_normalization.py"
Cohesion: 0.50
Nodes (3): Unit Tests for Action Normalization (Mocked - No Ollama Required), Test that by='name' is auto-converted to by='text, test_normalize_action_converts_by_name_to_by_text()

### Community 165 - "test_semantic_commands.py"
Cohesion: 0.67
Nodes (3): DummyPage, Test suite for the WebAI Playwright Client.  This module contains tests verify, test_execute_command_semantic_dispatch()

### Community 296 - "test_phase1_config_and_postgres.py"
Cohesion: 0.14
Nodes (13): api_client(), Phase 1 TDVC Test Suite: PostgreSQL / PgBouncer support, dialect-safe models, ra, Provide an isolated FastAPI TestClient backed by a temporary SQLite database., GET /settings should seed and return all 12 runtime configuration defaults., PUT /settings should update Vision LLM provider, model, timeouts, and round caps, Rate limiter (120/minute) must be active on /health and /settings., Verify URL normalization for postgres://, postgresql://, sqlite://, and legacy M, Verify ExecutionHistory, ExecutionLog, HITLMemory, and SystemSetting insert clea (+5 more)

### Community 297 - "FakeKeyboard"
Cohesion: 0.22
Nodes (9): delete_skill_endpoint(), _get_dashboard_storage(), list_skills(), Path, Choose the Python interpreter for the playback subprocess.      Prefers the Pl, Return a StorageAdapter configured from runtime /settings or env fallback., List all synthesized AI skills from local storage and GCS (when enabled)., Delete a synthesized AI skill.          Removes the skill JSON recipe, the rec (+1 more)

### Community 298 - "test_phase4_containers_and_cloudrun.py"
Cohesion: 0.17
Nodes (12): MonkeyPatch, Phase 4 TDVC Test Suite: Cloud Run Containerization, Stateless Entrypoints, Head, deploy_gcp_cloudrun.ps1 and .sh must configure Secret Manager and Cloud Run asia, Root .dockerignore must exclude venvs, caches, graphify-out, .env, wavs, and .gi, webai_api_server/Dockerfile must use python:3.11-slim, install requirements.txt,, webai_local_server/Dockerfile and start_cloud_services.py must launch AI WS (876, webai_playwright_python/Dockerfile must use Playwright Jammy image and scripts m, test_api_server_dockerfile_configuration() (+4 more)

### Community 299 - "skill_executor.py"
Cohesion: 0.23
Nodes (10): _load_recorded_steps(), main(), Execute an automation via the Guided Local AI Server.  This script represents, main(), CLI Runner for Executing Synthesized AI Skills.  Loads synthesized_skill.json, p, Resolves skill file path supporting direct path, skills/ filename, or default fa, resolve_skill_path(), Skill Executor Utility for WebAI Playwright Recorder.  Parses synthesized skil (+2 more)

### Community 300 - "get_snapshot"
Cohesion: 0.17
Nodes (12): Test suite for verifying CDP and Playwright Actions fixes, Test that cdp.get_dom_snapshot works correctly, Test that playwright_actions.get_snapshot works correctly, Test that cdp.get_interactive_elements works correctly, Test that playwright_actions.get_dom_snapshot works correctly, test_cdp_get_dom_snapshot(), test_cdp_get_interactive_elements(), test_playwright_actions_get_dom_snapshot() (+4 more)

### Community 301 - ".transcribe_segments"
Cohesion: 0.17
Nodes (7): Any, Lazy initialization of FunASR SenseVoice model with graceful dependency warning., Transcribe audio using SenseVoice and clean rich tags with postprocess_utils., Returns a single segment spanning the entire audio session (0..999999 ms), Transcribe the audio file into timestamped segments.          Args:, Transcribe WAV audio into joined text., Transcribe WAV audio into timestamped segments in milliseconds.

### Community 302 - "Any"
Cohesion: 0.26
Nodes (8): Page, Any, Path, Attempts self-healing:         Step 1: lookup_hitl_memory. If memories found, e, Injects runtime parameters (or schema defaults) into step template placeholders, Replays resolved skill steps sequentially in Playwright with multi-locator fallb, Safely print to stdout, catching any encoding or I/O exceptions.     Prevents c, safe_print()

### Community 303 - "3. 10-Minute Live Client Demo Script"
Cohesion: 0.20
Nodes (9): 1. Live Production Endpoints & Infrastructure, 2. Cloud Architecture Overview, 3. 10-Minute Live Client Demo Script, 4. Verification Commands, Step 1 — Corporate SSO & RBAC Separation (2 min), Step 2 — Live Vision LLM & Guardrail Hot-Swap (2 min), Step 3 — Zero-Token Deterministic Playback & HITL Self-Healing (3 min), Step 4 — GCS Stateless Artifacts & Cloud Run Cost Guardrails (3 min) (+1 more)

### Community 304 - "MockPage"
Cohesion: 0.24
Nodes (4): MockKeyboard, MockPage, TDVC Test Suite for Phase 7: The Browser Handoff Engine (Rule 7) Verifies: 1. Br, test_browser_handoff_lifecycle()

### Community 305 - "Decision 14: Semantic Verification & Conditional Assertions"
Cohesion: 0.50
Nodes (4): Context, Decision 14: Semantic Verification & Conditional Assertions, Decision, Impact

### Community 306 - "skill_synthesizer.py"
Cohesion: 0.29
Nodes (5): TDVC Test Harness for SkillSynthesizer. Verifies Ollama synthesis, JSON parsing,, test_skill_synthesis(), fetch_steps_from_api(), main(), Skill Synthesizer Utility for WebAI Playwright Recorder.  Processes time-align

### Community 307 - "test_skill_synthesis_auto_save.py"
Cohesion: 0.29
Nodes (7): Path, Verify save_synthesized_skill creates slug directory, recorded_steps.json, skill, Verify action normalization extracts clean, replay-compatible step structures., Verify that saving an updated skill with the same name updates the existing regi, test_normalize_history_step(), test_save_synthesized_skill_creates_expected_artifacts(), test_save_synthesized_skill_updates_existing_entry()

### Community 308 - "encryption.py"
Cohesion: 0.33
Nodes (6): fetch_automation(), main(), Any, CLI script to synthesize an AI Skill recipe from database automation steps.  Thi, Fetch an automation record and its recorded steps from the API server.      Args, Parse arguments, retrieve automation steps, synthesize the skill, and save it.

### Community 309 - "Open Questions / Decisions Pending"
Cohesion: 0.33
Nodes (6): 1. Conditional Branching (Future Enhancement), 2. Variable Storage for Conditions, 3. Explicit Page Validation, 4. LOCATOR_PRIORITY Inconsistency, 5. Shim Module Bug, Open Questions / Decisions Pending

### Community 310 - "Previous Session (2026-12-05)"
Cohesion: 0.33
Nodes (6): Enterprise Cloud & Supabase Scaling Roadmap — Phase 1: Supabase PostgreSQL, PgBouncer Pooling, Rate Limiting & Dynamic `SystemSetting` Engine (Rule 7 TDVC) ✅, Enterprise Cloud & Supabase Scaling Roadmap — Phase 2: Corporate LDAP / SSO Auth (Supabase Auth), RBAC, Dialect-Safe `init_db.py` & System Settings UI (Rule 7 TDVC) ✅, Enterprise Cloud & Supabase Scaling Roadmap — Phase 3: Stateless `StorageAdapter` (GCS + Local) & Unified `VisionLLMRouter` (Rule 7 TDVC) ✅, Enterprise Cloud & Supabase Scaling Roadmap — Phase 4: Cloud Run Containerization, Headless Safeguards & GCP Secret Manager Deployment (Rule 7 TDVC) ✅, Enterprise Cloud & Supabase Scaling Roadmap — Phase 5: Industrial Verification, Concurrent Load Benchmarking & Client Demo Readiness (Rule 7 TDVC) ✅, Previous Session (2026-12-05)

### Community 311 - ".save_skill"
Cohesion: 0.33
Nodes (4): Validates dependency-free slugification of human-readable skill names into safe, test_slugify_filename(), Converts a human-readable skill name into a safe, alphanumeric filename slug., Saves the synthesized skill recipe to skills/{slug}.json and mirrors to synthesi

### Community 312 - "Decision: Refactoring `recorder.py` to Event Bus & Plugin Isolation"
Cohesion: 0.50
Nodes (4): Context, Decision, Decision: Refactoring `recorder.py` to Event Bus & Plugin Isolation, Impact

### Community 313 - "RuntimeError"
Cohesion: 0.18
Nodes (16): main(), Execute an automation derived from a natural language task (Standard Mode).  T, ai(), ai_sync(), ClientError, close(), _make_error_message(), Any (+8 more)

### Community 314 - "Decision 24: Simultaneous Voice + Multi-Action HITL Recording, MSSQL HITL Learned Memory Store & Voice+DOM Self-Healing"
Cohesion: 0.50
Nodes (4): Context, Decision 24: Simultaneous Voice + Multi-Action HITL Recording, MSSQL HITL Learned Memory Store & Voice+DOM Self-Healing, Decision, Impact

### Community 315 - "Decision 26: Multi-Backend Database Layer (Supabase PgBouncer + Legacy MSSQL) & Dynamic `SystemSetting` Runtime Config"
Cohesion: 0.50
Nodes (4): Context, Decision 26: Multi-Backend Database Layer (Supabase PgBouncer + Legacy MSSQL) & Dynamic `SystemSetting` Runtime Config, Decision, Impact

### Community 316 - "Decision 27: Corporate LDAP / SSO (Supabase Auth) & Role-Based Access Control (RBAC) in Dashboard"
Cohesion: 0.50
Nodes (4): Context, Decision 27: Corporate LDAP / SSO (Supabase Auth) & Role-Based Access Control (RBAC) in Dashboard, Decision, Impact

### Community 317 - "Decision 29: Google Cloud Run Containerization, Headless Safeguards & Secret Manager Bootstrap"
Cohesion: 0.50
Nodes (4): Context, Decision 29: Google Cloud Run Containerization, Headless Safeguards & Secret Manager Bootstrap, Decision, Impact

### Community 318 - "Decision 30: Concurrency-Safe Cold-Start Settings Seeding & Enterprise Demo Readiness Verification"
Cohesion: 0.50
Nodes (4): Context, Decision 30: Concurrency-Safe Cold-Start Settings Seeding & Enterprise Demo Readiness Verification, Decision, Impact

### Community 319 - "Decision 31: Dashboard Autonomous AI Prompt Execution & Cloud Run Chromium Bundling"
Cohesion: 0.50
Nodes (4): Context, Decision 31: Dashboard Autonomous AI Prompt Execution & Cloud Run Chromium Bundling, Decision, Impact

## Knowledge Gaps
- **474 isolated node(s):** `graphify`, `understand-anything`, `1. Live Production Endpoints & Infrastructure`, `2. Cloud Architecture Overview`, `Step 1 — Corporate SSO & RBAC Separation (2 min)` (+469 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **40 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `SkillSynthesizer` connect `Step` to `config.py`, `test_multi_skill_library.py`, `test_skill_mapping.py`, `Any`, `skill_synthesizer.py`, `encryption.py`, `.save_skill`, `dashboard_server.py`, `Page`?**
  _High betweenness centrality (0.033) - this node is a cross-community bridge._
- **Why does `_normalize_history_step()` connect `test_cdp_fixes.py` to `handle_client`, `test_skill_synthesis_auto_save.py`?**
  _High betweenness centrality (0.012) - this node is a cross-community bridge._
- **Why does `test_drag_and_drop_with_fallback()` connect `test_cdp_fixes.py` to `Immediate Next Steps (If User Requests)`?**
  _High betweenness centrality (0.011) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `User` (e.g. with `Meta` and `UserRegisterForm`) actually correct?**
  _`User` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Are the 2 inferred relationships involving `handle_client()` (e.g. with `run_e2e_test()` and `fetch_runtime_settings()`) actually correct?**
  _`handle_client()` has 2 INFERRED edges - model-reasoned connections that need verification._
- **What connects `graphify`, `understand-anything`, `1. Live Production Endpoints & Infrastructure` to the rest of the system?**
  _474 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Recent Work Completed` be split into smaller, more focused modules?**
  _Cohesion score 0.09523809523809523 - nodes in this community are weakly interconnected._