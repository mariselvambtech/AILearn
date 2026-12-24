# Graph Report - AILearn  (2026-12-24)

## Corpus Check
- 817 files · ~1,770,906 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 8528 nodes · 13531 edges · 677 communities (604 shown, 73 thin omitted)
- Extraction: 98% EXTRACTED · 2% INFERRED · 0% AMBIGUOUS · INFERRED: 278 edges (avg confidence: 0.6)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `749d3095`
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
- GraphView.tsx
- understand-anything/README.md
- store.ts
- src/types.ts
- Contributing to Understand Anything
- Theme System Design
- findChild
- properties
- GraphNode
- onlyBuiltDependencies
- KnowledgeGraphView.tsx
- Business Domain Knowledge Extraction — Design Spec
- ._write_batch
- prepare-incremental.mjs
- Token Reduction Design
- _file_node
- scala-extractor.ts
- schema.ts
- $defs
- /understand-knowledge — Personal Knowledge Base Plugin Design
- test_merge_batch_graphs.py
- figma/index.ts
- TreeSitterNode
- finalize-incremental.mjs
- parse-knowledge-base.py
- Understand Anything: Universal File Type Support
- /understand-figma — Figma Ingestion & Structure (Foundation) Design
- /understand-figma — Figma 수집 & 구조 분석 (기반) 설계
- generate-large-graph.mjs
- App.tsx
- themes/index.ts
- properties
- Design
- mcp/package.json
- properties
- TestTitleCaseWiki
- README.es-ES.md
- README.ja-JP.md
- README.ko-KR.md
- README.ru-RU.md
- README.tr-TR.md
- README.vi-VN.md
- README.zh-CN.md
- README.zh-TW.md
- /understand
- properties
- properties
- Universal File Type Support — Implementation Plan
- vite.config.ts
- required
- compilerOptions
- StructuralAnalysis
- locales/index.ts
- scan-project.mjs
- subject
- Graph Layout Scaling Implementation Plan
- File Structure
- .understandignore Design Spec
- test_prepare_incremental.test.mjs
- persistence/index.ts
- dependencies
- extract-domain-context.py
- devDependencies
- ProductionCandidatesTests
- File Analyzer
- staleness.ts
- viewer/package.json
- auth.py
- Business Domain Knowledge Extraction — Implementation Plan
- /understand-knowledge Implementation Plan
- File Structure
- Semantic Batching and Output Chunking Implementation Plan
- test_large_repo_benchmark.test.mjs
- compareFileSymbols
- Architecture Analyzer
- kotlin-extractor.ts
- validate-incremental-symbols.mjs
- dependencies
- configuration
- properties
- IsTestPathTests
- findChildren
- JavaExtractor
- compilerOptions
- viewer.mjs
- understand-anything-plugin/src/index.ts
- compilerOptions
- required
- warning
- required
- cpp-extractor.ts
- CodeViewer.tsx
- determinism
- llm
- Language-Agnostic Support Implementation Plan
- Understand Anything — Design & Implementation Plan
- install.ps1
- install.sh
- GoExtractor
- OnboardingOverlay.tsx
- containers.ts
- understand-anything-mcp.mjs
- durationMs
- Understand Anything — Phase 1 Implementation Plan
- Design
- Tour Builder
- exports
- normalize-graph.ts
- ignore-generator.ts
- extract-structure.mjs
- merge-subdomain-graphs.py
- prune-code-lessons.mjs
- devDependencies
- onlyBuiltDependencies
- Understand Anything
- Theme System Implementation Plan
- Page Structure (scroll order)
- test_extract_structure_outcomes.test.mjs
- compilerOptions
- normalize-tour.mjs
- homepage/package.json
- Understand Anything — Phase 2 (Intelligence) Implementation Plan
- Homepage Implementation Plan
- platform-table-consistency.test.mjs
- test_merge_subdomain_graphs.py
- figma-scan.mjs
- PluginRegistry
- compute-batches.mjs
- extract-structure-result.mjs
- required
- Conversation-Language Auto-Detection for `/understand`
- GraphBuilder
- TreeSitterPlugin
- failureSample
- tree-sitter-swift-wasm/package.json
- properties
- .understandignore Implementation Plan
- index.astro
- understand-anything/package.json
- TestIncrementalBatchExisting
- Graph Reviewer
- merge-knowledge-graph.py
- required
- keywords
- Understand Anything — Phase 3 (Learn Mode) Implementation Plan
- Understand Anything — Phase 4 (Advanced) Implementation Plan
- Semantic Batching and Output Chunking Design
- Multi-Platform Skill Support — Simplified Design
- CustomNode.tsx
- vite-staleness.test.ts
- Instructions
- tree-sitter-dart-wasm/package.json
- Benchmark Unsupported-Outcome Semantics
- What You Know
- Project Scanner
- Instructions
- merge-recover-imports.test.mjs
- Source-evidence audit after PR #683 review round 19
- Multi-Platform Simple Implementation Plan
- Dashboard Robustness Implementation Plan
- Task 6: C1b — Update file-analyzer to use batchImportData
- Homepage Update Design — 2026-03-29
- test_large_repo_report_schema.test.mjs
- test_compute_batches.test.mjs
- test_prune_code_lessons.test.mjs
- test_viewer.test.mjs
- Article Analyzer Agent
- Your Task
- Domain Analyzer Agent
- core/package.json
- devDependencies
- staleness.test.ts
- homepage/tsconfig.json
- Large Repository Benchmark Report
- Conversation-Language Auto-Detection Implementation Plan
- bug_report.md
- test_normalize_tour.test.mjs
- test_scan_project.test.mjs
- Auto-Update Knowledge Graph (Internal — Hook-Triggered)
- graph-freshness.integration.test.ts
- /understand-figma
- generate-ignore.mjs
- status
- Incremental symbol-loss validation contract
- Task 9: Build and smoke test
- Task 7: C1c + C2 — Update SKILL.md Phase 2 orchestration
- Component 1 — `compute-batches.mjs`
- scripts
- Code Lesson Writer
- ProtobufParser
- scripts
- figma-merge.mjs
- Django Project Structure
- Express Project Structure
- FastAPI Project Structure
- Flask Project Structure
- Gin Project Structure
- Next.js Project Structure
- Rails Project Structure
- React Project Structure
- Spring Boot Project Structure
- Vue Project Structure
- C++ Language Prompt Snippet
- C# Language Prompt Snippet
- Go Language Prompt Snippet
- Java Language Prompt Snippet
- JavaScript Language Prompt Snippet
- Kotlin Language Prompt Snippet
- PHP Language Prompt Snippet
- Python Language Prompt Snippet
- Ruby Language Prompt Snippet
- Rust Language Prompt Snippet
- Scala Language Prompt Snippet
- Swift Language Prompt Snippet
- TypeScript Language Prompt Snippet
- D
- Code of Conduct
- Task 5: C1a — Extend scanner to pre-resolve imports
- Task 3: C4b — Slim Phase 5 (tour builder) payload
- Out of scope (tracked for follow-up)
- feature_request.md
- Reporting security issues
- post-tool-use-auto-update.test.mjs
- session-start-stale-check.test.mjs
- changed-files.test.mjs
- test_extract_structure_cli.test.mjs
- Design Analyzer Agent
- benchmark-layout.mjs
- tree-sitter-dart WASM (vendored)
- tree-sitter-swift WASM (vendored)
- build.mjs
- CSS Language Prompt Snippet
- Dockerfile Language Prompt Snippet
- GraphQL Language Prompt Snippet
- HTML Language Prompt Snippet
- json.md
- Markdown Language Prompt Snippet
- Protobuf Language Prompt Snippet
- Shell Language Prompt Snippet
- SQL Language Prompt Snippet
- Terraform Language Prompt Snippet
- YAML Language Prompt Snippet
- English Output Guidelines
- 日本語出力ガイドライン (Japanese)
- 한국어 출력 가이드라인 (Korean)
- Руководство по выводу на русском языке (Russian)
- Hướng dẫn xuất nội dung tiếng Việt (Vietnamese)
- 中文输出指南 (Chinese Simplified)
- 繁體中文輸出指南 (Chinese Traditional)
- context-builder.test.ts
- TestAuthEnforcement
- structureCoverage
- Task 2: C4a — Slim Phase 4 (architecture) node payload
- Task 1: C5 — Gate graph-reviewer behind `--review` flag
- Task 8: Version bump
- Task 4: C3 — Remove language/framework addendums from file-analyzer batches
- Homepage Feature Update Implementation Plan
- Component 2 — `skills/understand/SKILL.md` changes
- Testing
- PULL_REQUEST_TEMPLATE.md
- test_extract_import_map.test.mjs
- test_incremental_skill_contract.test.mjs
- test_skill_graph_freshness.test.mjs
- Container Namer
- post-tool-use-auto-update.mjs
- dashboard/package.json
- benchmark-aggregations.mjs
- /understand-chat
- /understand-diff
- /understand-explain
- /understand-onboard
- worktree-redirect.test.mjs
- Benchmark Unsupported Outcomes Implementation Plan
- Component 3 — `agents/file-analyzer.md` changes
- Component 4 — `merge-batch-graphs.py` (verify-only)
- Understand Anything Homepage
- test_skill_security_snippets.test.mjs
- understand-anything-viewer
- /understand-dashboard
- onboard-builder.ts
- duplicateBatchFiles
- duplicateStructurePaths
- malformedStructureBatches
- missingBatchFiles
- unexpectedBatchFiles
- Token Reduction Implementation Plan
- repository
- layout.worker.ts
- dashboard/tsconfig.json
- devlop
- elkjs
- graphology-types
- prism-react-renderer
- react
- react-markdown
- remark-gfm
- tree-sitter-c-sharp
- tree-sitter-cpp
- tree-sitter-java
- tree-sitter-javascript
- tree-sitter-python
- tree-sitter-ruby
- tree-sitter-rust
- tree-sitter-typescript
- web-tree-sitter
- Decision 33: Non-Interactive Runner Guard & `task-complete` Extracted Artifact Propagation
- Decision 34: WebSocket Keepalive Hardening, Graceful `/ws/ai-bridge` Close & `_target_locator` Await Fix
- scratch/test_dashboard_api.py
- callGraphFailures
- integrity
- failedBatches
- missingImportTargets
- missingStructurePaths
- startup
- root
- Animation
- test_cdp_fixes.py
- required
- domManip
- re
- merge-knowledge-graph.py
- .json
- LiveScreencast
- validateIncrementalSymbols
- .spawn
- download_run_export
- TestAutonomousEndpoint
- synthesize_automation_skill
- nodeName
- status
- TestAuthEnforcement
- _hydrate_persisted_runs
- Previous Session (2026-09-09)
- test_dynamic_popup_handling.py
- _SlidingWindowRateLimiter
- Decision 17: Action Deduplication Circuit Breaker & Proactive HITL Escalation
- Decision 24: Simultaneous Voice + Multi-Action HITL Recording, MSSQL HITL Learned Memory Store & Voice+DOM Self-Healing
- deploy_gcp_cloudrun copy.sh
- Decision 35: Export Metadata Reconciliation & Null `execution_id` Finalization UX
- Decision 36: Remote Worker Recording Policy & Missing-Video Diagnostics
- TaskComplete
- BaseModel

## God Nodes (most connected - your core abstractions)
1. `TreeSitterNode` - 196 edges
2. `StructuralAnalysis` - 156 edges
3. `findChild()` - 85 edges
4. `LanguageConfig` - 56 edges
5. `useDashboardStore` - 54 edges
6. `_file_node()` - 52 edges
7. `findChildren()` - 48 edges
8. `useI18n()` - 47 edges
9. `PlaybackProcessManager` - 45 edges
10. `Decision Log — WebAI Platform` - 42 edges

## Surprising Connections (you probably didn't know these)
- `Meta` --uses--> `User`  [INFERRED]
  mychatproject/chat/forms.py → WEBAI_AUTOMATION/webai_api_server/models.py
- `UserRegisterForm` --uses--> `User`  [INFERRED]
  mychatproject/chat/forms.py → WEBAI_AUTOMATION/webai_api_server/models.py
- `ChatMessage` --uses--> `User`  [INFERRED]
  mychatproject/chat/models.py → WEBAI_AUTOMATION/webai_api_server/models.py
- `test_skill_synthesizer_expected_context()` --calls--> `SkillSynthesizer`  [INFERRED]
  WEBAI_AUTOMATION/scratch/test_semantic_verification.py → WEBAI_AUTOMATION/webai_playwright_python/webai_playwright/skill_synthesizer.py
- `winnow()` --indirect_call--> `i()`  [INFERRED]
  mychatproject/staticfiles/admin/js/vendor/jquery/jquery.js → mychatproject/staticfiles/admin/js/vendor/select2/select2.full.min.js

## Import Cycles
- None detected.

## Communities (677 total, 73 thin omitted)

### Community 0 - "Recent Work Completed"
Cohesion: 0.10
Nodes (21): 7 Web Failure Scenario Fortification & Test Suite Verification ✅, API Server Startup Bug Fixes ✅, Auto SQL Upload in `record_then_run.py` ✅, Browser-driven UI verification (2026-07-29) ✅, Crawl4AI Integration & Semantic DOM Fingerprinting ✅, Database Migrations ✅, Graphify Knowledge Graph Integration ✅, Hermes 3 Model Integration ✅ (+13 more)

### Community 1 - "Active Context — WebAI Platform"
Cohesion: 0.11
Nodes (18): Phase 17: Distil-Whisper Transcription & Vocabulary Priming Upgrade (`audio_aligner.py`) ✅, Phase 18: Semantic Verification & Conditional Assertions (Decision 14, Rule 7 TDVC) ✅, Phase 19: New Tab Automatic Context Switching (`skill_executor.py`) (Rule 7 TDVC) ✅, Phase 20: Semantic Verification HITL Interception & Auto-Resumption (Rule 7 TDVC, Rule 9) ✅, Phase 21: Automation-to-Skill Mapping & Nested Dashboard Rendering (Rule 7 TDVC, Rule 3) ✅, Phase 22: Decoupled Skill Synthesis Subprocess Execution (`dash_synthesize.py`) (Rule 3, Rule 7 TDVC) ✅, Phase 23: Windows Console UTF-8 & Global `safe_print` Wrapper (`skill_executor.py`, `dashboard_server.py`) (Rule 3) ✅, Phase 24: Pure Autonomous AI Navigation Entry Point (`run_autonomous.py`) (Rule 3) ✅ (+10 more)

### Community 2 - "Open Questions / Decisions Pending"
Cohesion: 0.08
Nodes (26): TDVC Test Harness for AudioCapturePlugin & WebRecorder Synchronization. Verifies, test_audio_plugin_synchronization(), main(), Phase 1 Test Suite: test_event_bus_core.py  Tests the WebRecorder Event Bus pub/, Tests that WebRecorder correctly broadcasts click and type events     with full, Tests that if a subscriber plugin raises an exception during execution,     the, Tests that DataExtractionPlugin subscribes to extract channel and safely handles, test_data_extraction_plugin_subscription() (+18 more)

### Community 3 - "Immediate Next Steps (If User Requests)"
Cohesion: 0.07
Nodes (37): main(), test_click_with_fallback_semantic_guard(), TDVC Test Suite: Verifying Structural CSS Demotion (:nth-child / :nth-of-type) i, DOM Scenario:     - Container with 3 children:       1. Header       2. <div cla, test_structural_css_demoted_behind_semantic_text(), Test suite for verifying all 13 locator strategies in fallback_helpers.py.  This, Verify _create_locator_obj constructs valid locators for all 13 types., Verify click_with_fallback works with all 13 locator types including alt, aria-l (+29 more)

### Community 4 - "Current Session (2026-07-18)"
Cohesion: 0.18
Nodes (19): buffer_log(), create_execution_record(), fetch_automation_steps(), flush_logs(), log(), main(), Run automation from API database - Simple file-based approach.  This script de, Save steps to JSON file (+11 more)

### Community 7 - "workflows/graphify.md"
Cohesion: 0.07
Nodes (58): LogBatchCreate, LogEntryCreate, cleanup_old_logs(), create_automation(), create_config(), create_log(), create_log_batch(), create_schedule() (+50 more)

### Community 8 - "test_cdp_fixes.py"
Cohesion: 0.09
Nodes (23): Verify _normalize_history_step retains extract_text and extract_table action sem, test_normalize_history_step_extraction(), Test suite for Phase 29: Simultaneous Voice + Multi-Action HITL Recording, MSSQ, Test creating and retrieving HITL learned memory via SQLAlchemy Session and CRUD, Test hitl_memory_store.py save and lookup with local JSON fallback., Verify _normalize_history_step preserves multi-actions (drag_and_drop, scroll_pa, Verify that a second HITL intervention on the same page/context resolves cleanly, Verify that _prune_dom_snapshot extracts readable text from tables, lists, and h (+15 more)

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
Nodes (33): 1. Browser Robot ↔ AI Brain (WebSocket), 2. Browser Robot ↔ API Server (HTTP REST), 3. AI Brain ↔ API Server (HTTP REST), 4. AI Brain ↔ Ollama (HTTP), Action Deduplication Circuit Breaker Pattern (Decision 17), Autonomous Navigation Hardening Patterns, Component Relationships, Critical Implementation Paths (+25 more)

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
Cohesion: 0.08
Nodes (42): ExecutionHistory, ScheduledRun, SystemSetting, create_execution(), create_schedule(), create_user(), delete_automation(), delete_schedule() (+34 more)

### Community 23 - "app.js"
Cohesion: 0.10
Nodes (72): addCuratedModel(), api(), applyRbacUI(), automationNameFor(), bindEvents(), canDevelopRole(), clearSession(), cloneDefaultCuratedModels() (+64 more)

### Community 24 - "Tech Context — WebAI Platform"
Cohesion: 0.06
Nodes (32): 1. Install ODBC Driver 17 for SQL Server, 2. Create Database, 3. Install Python Dependencies, 4. Initialize Database Tables, 5. Pull Ollama Model, Additional (for data extraction features), AI Server (optional env vars, with defaults), Dashboard Server (optional env vars, with defaults) (+24 more)

### Community 25 - "PlaybackProcessManager"
Cohesion: 0.27
Nodes (8): Popen, build_service_environments(), main(), Cloud Run Multi-Service Entrypoint for WebAI Local Server & Dashboard.  Launches, Build isolated environment dictionaries for the AI WebSocket Brain and Dashboard, Gracefully stop a child subprocess with SIGTERM, escalating to kill on timeout., Start AI Brain in background and Dashboard server in foreground with signal forw, _terminate_process()

### Community 26 - "Any"
Cohesion: 0.11
Nodes (30): Request, StorageAdapter, _buffer_log(), _client_ip_from_request(), _flush_orchestration_logs(), _get_dashboard_storage(), list_skills(), _load_run_artifact_bytes() (+22 more)

### Community 27 - "run_automation_endpoint"
Cohesion: 0.15
Nodes (7): Playback subprocess lifecycle manager for the WebAI dashboard server.  The das, Elapsed wall-clock runtime in seconds., Live run status: running, stopped, success, or failed., Serialize the remote run state for JSON API responses., Register a run dispatched to a remote worker agent., State snapshot and live log buffer for a run executed on a remote worker agent., RemotePlaybackRun

### Community 28 - "dashboard_server.py"
Cohesion: 0.09
Nodes (20): _FakeBlob, _FakeBucket, _FakeGCSClient, Any, MonkeyPatch, Path, Phase 3 TDVC Test Suite: Stateless StorageAdapter (local + GCS), Unified VisionL, StorageAdapter in gcs mode uploads, downloads, lists, and deletes blobs in the t (+12 more)

### Community 29 - "MonkeyPatch"
Cohesion: 0.16
Nodes (7): MonkeyPatch, Proxy endpoints forward auth headers and surface upstream errors., Run endpoint orchestration (subprocess spawn stubbed out)., TDVC suite for OpenRouter Kimi routing, live MJPEG streaming, and failure traceb, TestLiveStreamOpenRouterAndDiagnostics, TestProxyBehavior, TestRunEndpoint

### Community 30 - "test_dashboard_enhancements.py"
Cohesion: 0.23
Nodes (11): _api_online(), _dashboard_online(), main(), E2E test: Dashboard enhancements (delete + stale reconciliation).  Playwright, Run all enhancement tests., Check if the dashboard server is reachable., Check if the API server is reachable., Test that the delete button appears and opens a confirmation modal. (+3 more)

### Community 31 - "test_ws_probe_fix.py"
Cohesion: 0.24
Nodes (11): bare_tcp_probe(), garbage_probe(), http_get_probe(), main(), E2E verification for the WebSocket probe-tolerance fix in webai_local_server/lo, Connect and close without sending a single byte (old _probe_tcp)., Send a plain HTTP/1.1 GET (dashboard _probe_ws) and return the response., Send non-HTTP garbage bytes (genuine malformed request). (+3 more)

### Community 32 - ".json"
Cohesion: 0.07
Nodes (29): _arrayLikeToArray(), augment(), buildAstral(), cacheAstral(), cacheInvertedBmp(), charCode(), clipDuplicates(), copyRegex() (+21 more)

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
Cohesion: 0.06
Nodes (15): builtinLanguageConfigs, TODO: JSON Schema files have no unique extension — *.schema.json files will matc, TODO: Kubernetes manifests are YAML files with no unique extension or filename., FrameworkRegistry, builtinFrameworkConfigs, LanguageRegistry, FilePatternConfig, FilePatternConfigSchema (+7 more)

### Community 39 - "Decision Log — WebAI Platform"
Cohesion: 0.09
Nodes (22): Context, Context, Context, Context, Context, Decision, Decision, Decision 16: Read-First System Prompting & Anti-Loop Directives (+14 more)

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
Cohesion: 0.09
Nodes (60): ElementHandle, Locator, ScrollType, _dispatch_command(), Internal dispatcher for AI commands against the active Playwright page.      D, cdp_element_to_playwright_handle(), click(), click_and_input_cdp_element() (+52 more)

### Community 57 - "TestAuthEnforcement"
Cohesion: 0.05
Nodes (38): FileAnalysisMeta, FileMeta, KIND_TO_NODE_TYPE, NonCodeFileAnalysisMeta, NonCodeFileMeta, DockerfileParser, EnvParser, registerAllParsers() (+30 more)

### Community 58 - "Decision 18: Probe-Tolerant WebSocket Server (process_request + logging filter)"
Cohesion: 0.40
Nodes (5): Alternatives Considered, Context, Decision 18: Probe-Tolerant WebSocket Server (process_request + logging filter), Decision, Impact

### Community 59 - "TestImportValidation"
Cohesion: 0.08
Nodes (16): FakeCDPSession, FakeContext, FakeKeyboard, FakeMouse, FakePage, FakePageForWindow, Test suite for the WebAI Playwright Client.  This module contains tests verify, # NOTE: webai_playwright/__init__.py exports `ai` function which can shadow subm (+8 more)

### Community 60 - "test_dashboard_ui.py"
Cohesion: 0.67
Nodes (3): check(), main(), Browser-driven UI test for the WebAI Dashboard front-end (scratch QA tool).  D

### Community 61 - "migrate_indexes.py"
Cohesion: 0.11
Nodes (15): add_log_retention_column(), Add missing log_retention_days column to automation_configs table, Apply a schema migration to add the `log_retention_days` column.          Adds, get_db(), Session, FastAPI dependency that yields a database session for one request.      FastAP, migrate_hitl_memory(), Database Migration: Create hitl_learned_memory table with IST timezone computed (+7 more)

### Community 63 - "Page"
Cohesion: 0.15
Nodes (11): DataExtractionPlugin, Any, Plugin that listens to data extraction events ('extract' and 'extract_table'), Attach plugin to WebRecorder instance by subscribing to event bus., Handle standard text/attribute extraction event., Handle table extraction event., Save single extraction to files immediately., Save extraction to Excel file. (+3 more)

### Community 64 - "Path"
Cohesion: 0.10
Nodes (3): AllowClear(), InputData(), MaximumSelectionLength()

### Community 65 - "HITLPlugin"
Cohesion: 0.14
Nodes (16): _default_gcs_client(), Any, datetime, Path, Load and parse JSON data from the configured backend.          Args:, Persist raw bytes to the configured backend.          Args:             relat, Load raw bytes from the configured backend.          Args:             relati, List relative object keys paired with their UTC modification timestamps. (+8 more)

### Community 66 - "Step"
Cohesion: 0.08
Nodes (23): TDVC Test Harness for SkillSynthesizer. Verifies Ollama synthesis, JSON parsing,, test_skill_synthesis(), fetch_automation(), main(), Any, CLI script to synthesize an AI Skill recipe from database automation steps.  Thi, Fetch an automation record and its recorded steps from the API server.      Args, Parse arguments, retrieve automation steps, synthesize the skill, and save it. (+15 more)

### Community 67 - "handle_client"
Cohesion: 0.06
Nodes (52): run_e2e_test(), test_build_spatial_prompt(), _attach_extracted_artifacts(), _build_spatial_prompt(), build_subgoal_prompt(), cache_get_plan(), _cache_key(), cache_put_plan() (+44 more)

### Community 68 - "ai.py"
Cohesion: 0.17
Nodes (32): CDPSession, test_get_interactive_elements_container_tagging(), clear_element(), click_element(), detach(), execute_script(), find_elements(), focus_element() (+24 more)

### Community 69 - "HITLPlugin"
Cohesion: 0.16
Nodes (10): HITLPlugin, Any, Page, Transcribe PCM WAV audio using faster-whisper., Main entrypoint called when human intervention is required.         1. Speaks TT, Plugin that manages Human-in-the-Loop (HITL) fallback interventions., Attach to WebRecorder event bus and subscribe to intervention requests., Event bus handler when human intervention is triggered. (+2 more)

### Community 70 - "Any"
Cohesion: 0.06
Nodes (44): FakeResponse, _make_fake_jwt(), Any, MonkeyPatch, Path, Phase 2 TDVC Test Suite: Corporate LDAP / SSO Auth (Supabase Auth), Role-Based, Missing role metadata defaults to OPERATOR; invalid Supabase login returns upstr, OPERATOR role gets 403 on delete, settings update, synthesize, and import, but c (+36 more)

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
Cohesion: 0.15
Nodes (12): parse_llm_plan(), TDVC Test Suite for Phase 8: Autonomous Continuation & Spatial Graph Routing (Ru, Helper function matching the server's new multi-format plan parser., test_extract_coords_json(), test_multi_format_plan_parsing(), TestHermesFeatures, _extract_coords(), _extract_json_array() (+4 more)

### Community 75 - "test_run_hybrid.py"
Cohesion: 0.53
Nodes (5): _evaluate_plan_reset(), Evaluates if the LLM action plan queue should be flushed based on execution stat, test_plan_flushed_on_hitl_resolution(), test_plan_flushed_on_max_failures(), test_plan_retained_on_normal_success()

### Community 76 - "MockPage"
Cohesion: 0.06
Nodes (40): TDVC Test Harness for AudioAligner Temporal Alignment Logic. Verifies time windo, test_audio_alignment_math(), TDVC Test Harness for AudioAligner VAD & Anti-Hallucination Configuration. Verif, Assert that AudioAligner.transcribe_audio calls model.transcribe with:     - vad, Assert that AudioAligner defaults to 'base.en' and falls back gracefully to 'bas, test_audio_vad_transcribe_kwargs(), test_model_upgrade_and_fallback(), ask_yes_no() (+32 more)

### Community 77 - "_compact_context"
Cohesion: 0.36
Nodes (7): action_listener_loop(), load_local_skills(), main(), Any, End-to-End Hybrid Test Orchestrator for WebAI Platform.  1. Accepts hardcoded pr, Discovers and loads synthesized skills from JSON files in the workspace., Listens for incoming AI action commands (command-request) from local_webai_serve

### Community 78 - "test_circuit_breaker_anti_loop.py"
Cohesion: 0.09
Nodes (28): Any, Verify circuit breaker resets repeat_action_count when URL changes., Verify circuit breaker resets repeat_action_count when action signature changes., Verify that an early done action with summary is accepted for informational quer, Simulates the circuit breaker logic implemented in handle_client loop.     Retur, Verify BASE_PROMPT includes read-first, dropdown toggle, and anti-loop directive, Verify informational queries ('check', 'find out', 'what is') are inferred corre, Verify normalize_task injects read-first, anti-loop, and dropdown requirements. (+20 more)

### Community 81 - "Any"
Cohesion: 0.40
Nodes (3): Any, Transcribes the WAV audio file using the active transcriber strategy and returns, Aligns voice transcript segments to recorded steps based on temporal proximity.

### Community 82 - "Page"
Cohesion: 0.06
Nodes (34): 1. Health Check, 2. Interactive API Docs, 📖 API Endpoints Overview, **Authentication**, **Automations (CRUD)**, 🔄 Client Integration (Next Step), ❓ Common Questions, **Configs (Variables & Secrets)** (+26 more)

### Community 83 - "MockPage"
Cohesion: 0.09
Nodes (61): addSwiftModuleFile(), applyTsAlias(), buildPackageIndex(), buildResolutionContext(), buildSuffixIndex(), buildSwiftModuleIndex(), comparePaths(), compareScalaPackageMembers() (+53 more)

### Community 84 - "dashboard_health"
Cohesion: 0.05
Nodes (50): additionalProperties, allOf, properties, type, $ref, batchingStage, importsStage, noWarningsStage (+42 more)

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
Cohesion: 0.14
Nodes (15): Path, Verify save_synthesized_skill creates slug directory, recorded_steps.json, skill, Verify action normalization extracts clean, replay-compatible step structures., Verify that saving an updated skill with the same name updates the existing regi, test_normalize_history_step(), test_save_synthesized_skill_creates_expected_artifacts(), test_save_synthesized_skill_updates_existing_entry(), Any (+7 more)

### Community 91 - "test_run_hybrid.py"
Cohesion: 0.12
Nodes (5): MockKeyboard, MockLocator, MockPage, TDVC Test Suite for run_hybrid.py & TaskId Handoff Fix (Rule 7) Verifies: 1. tas, test_action_listener_loop_mock()

### Community 92 - "test_unified_13_locators.py"
Cohesion: 0.14
Nodes (19): fetch_runtime_settings fetches /settings with a 15s TTL cache and falls back to, test_fetch_runtime_settings_caches_and_falls_back_to_env(), clear_settings_cache(), _env_fallback_settings(), fetch_runtime_settings(), _gemini_vision_chat(), _ollama_vision_chat(), _openai_vision_chat() (+11 more)

### Community 93 - "skill_executor.py"
Cohesion: 0.15
Nodes (17): cleanup_logs_for_execution(), create_log_batch(), create_log_entry(), delete_old_logs(), get_execution_logs(), get_log_stats(), datetime, Session (+9 more)

### Community 94 - "Any"
Cohesion: 0.08
Nodes (38): Breadcrumb(), DiffToggle(), bestFileNode(), buildFileTree(), FileEntry, FileExplorer(), normalizeFilePath(), LAYER_PALETTE (+30 more)

### Community 95 - "skill_synthesizer.py"
Cohesion: 0.10
Nodes (14): G(), _arrayLikeToArray(), augment(), cacheAstral(), cacheInvertedBmp(), charCode(), clipDuplicates(), copyRegex() (+6 more)

### Community 96 - "synthesize_automation_skill"
Cohesion: 0.05
Nodes (32): CaptureFixture, FakeResponse, FakeStorageAdapter, isolated_env(), Any, MonkeyPatch, Path, TDVC QA Suite for the Distributed Control Plane & Remote Worker Agent architectu (+24 more)

### Community 97 - "execute_skill_endpoint"
Cohesion: 0.11
Nodes (31): login(), Register a new user in the system.          Accepts user details, hashes the p, Authenticate a user using their username and password.          Validates the, Enable/disable or update the cron expression of a scheduled run., register_user(), update_schedule_endpoint(), AutomationResponse, AutomationWithSteps (+23 more)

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
Cohesion: 0.10
Nodes (10): Test suite for the WebAI Playwright Client.  This module contains tests verify, test_e2e_native_and_custom_dropdowns(), FakeKeyboard, FakeLocator, FakePage, Test suite for the WebAI Playwright Client.  This module contains tests verify, test_select_smart_custom_listbox_by_role(), test_select_smart_native_select_by_label() (+2 more)

### Community 103 - "Previous Session (2026-08-29)"
Cohesion: 0.25
Nodes (8): Hybrid E2E Test Orchestrator (`run_hybrid.py`) & Handoff Fix ✅, Phase 10: Human-in-the-Loop (HITL) Interactive Learning & Execution Fixes ✅, Phase 11: Continuous Observer Mode & Advanced HITL Control ✅, Phase 6: Semantic Intent Router & Agentic Handoff Engine ✅, Phase 7: The Browser Handoff Engine (The Bridge) ✅, Phase 8: Autonomous Continuation & Spatial Graph Routing ✅, Previous Session (2026-08-29), System Architecture & Workflow Documentation Generated ✅

### Community 104 - "MockLocator"
Cohesion: 0.08
Nodes (49): _add_unique(), _basename(), batch_sort_key(), build_whole_file_node_index(), classify_id_fix(), _ensure_tested_tag(), _file_node_path(), is_test_path() (+41 more)

### Community 105 - "tests/test_dashboard_api.py"
Cohesion: 0.50
Nodes (4): Context, Decision 18: Skill Synthesis (Auto-Saving Successful Agentic Workflows), Decision, Impact

### Community 106 - "validate_steps_payload"
Cohesion: 0.36
Nodes (4): Step-payload validation for the import endpoint., TestValidateStepsPayload, Validate an uploaded recording payload.      Args:         steps: Parsed JSON, validate_steps_payload()

### Community 107 - "Previous Session (2026-08-27)"
Cohesion: 0.29
Nodes (7): Documentation Update: Virtual Environment Activation in `how_to_run.md` ✅, Phase 1: Audio Capture & Event Synchronization ✅, Phase 2: Local Transcription & Alignment ✅, Phase 3: AI Skill Synthesis & Auto-Parameterization ✅, Phase 4: Skill Execution Engine & Dynamic Replay ✅, Phase 5: Dashboard UI Integration & Skill Management ✅, Previous Session (2026-08-27)

### Community 108 - "_execute_command"
Cohesion: 0.08
Nodes (19): main(), Test suite for Phase 12 - Shield 2: DOM Mutation Verification.  Verifies that cl, Verify Shield 2 captures Button A (DOM mutation) and discards Button B (unrespon, test_shield_2_dom_mutation_verification(), Test suite for Phase 12 - JS Telemetry Injector with Smart Semantic Filtering., Verify JS telemetry listener captures valid clicks and filters dead spaces., test_smart_semantic_filtering_telemetry(), Verify HITLPlugin uses ACTIVE_TRANSCRIBER to transcribe vocal explanations. (+11 more)

### Community 109 - "dash_synthesize.py"
Cohesion: 0.13
Nodes (3): AttachContainer(), InfiniteScroll(), MultipleSelection()

### Community 110 - "Product Context — WebAI Platform"
Cohesion: 0.09
Nodes (22): 1. Brittle Selectors → Self-Healing Automation, 2. File-Based Recordings → Database Orchestration, 3. Hardcoded Credentials → Encrypted Secret Management, 4. No Audit Trail → Full Execution Logging, 5. Manual Repetition → Scheduling, Competitive Positioning, Flow 1: Record → Save → Replay (Primary Use Case), Flow 2: AI-Driven Freeform Execution (+14 more)

### Community 111 - "normalize_task"
Cohesion: 0.17
Nodes (18): ee(), L(), N(), p(), T(), A(), c(), e() (+10 more)

### Community 112 - "ServerLogger"
Cohesion: 0.11
Nodes (11): ActionTimer, Any, Server-side logging module for the WebAI local WebSocket server.  This module, Convenience method for logging actions with standardized metadata, Context manager support, Context manager for timing actions, Manages server-side logging with buffering and batch sending to API, Initialize server logger                  Args:             api_url: API base (+3 more)

### Community 113 - "TestAuthEnforcement"
Cohesion: 0.10
Nodes (36): buildFileAnalysisPrompt(), buildProjectSummaryPrompt(), extractJson(), LLMFileAnalysis, LLMProjectSummary, parseFileAnalysisResponse(), parseProjectSummaryResponse(), VALID_COMPLEXITIES (+28 more)

### Community 115 - ".get"
Cohesion: 0.13
Nodes (7): HidePlaceholder(), InitSelection(), MaximumInputLength(), MinimumInputLength(), Placeholder(), Query(), Tokenizer()

### Community 116 - "Active Context  WebAI Platform"
Cohesion: 0.12
Nodes (17): Active Context  WebAI Platform, Autonomous AI Prompt Execution & Cloud Run Headless Chromium Readiness (Rule 7 TDVC) ✅, Current Session (2026-12-23), Dashboard Enhancements & Performance Optimization, Phase 15: Kimi K3 Provider Integration & Multimodal Visual-DOM Planning (Rule 7 TDVC) ✅, Phase 16: Multi-Skill Library Integration & Catalog Scanner (Rule 7 TDVC) ✅, Plugin Architecture Refactoring: `recorder.py` & `DataExtractionPlugin` ✅, Previous Session (2026-07-18) (+9 more)

### Community 118 - "select_smart"
Cohesion: 0.14
Nodes (14): Unit tests for Agentic Tool Use Data Extraction in client layer. Tests extract_, Verify _dispatch_command routes extract_text and extract_table commands., Verify extract_text resolves different target shapes into locators., Verify extract_table resolves table selector and delegates to extract_table_data, Verify fallback_helpers.extract_table_data evaluates directly on a Locator eleme, test_dispatch_command_extract_text_and_table(), test_extract_table_data_with_locator(), test_extract_table_target_resolution() (+6 more)

### Community 119 - "chat/views.py"
Cohesion: 0.13
Nodes (8): ChatMessageAdmin, Meta, UserRegisterForm, ChatMessage, register(), UserCreationForm, User accounts — one row per registered user.      Stores the username, a bcryp, User

### Community 120 - "find"
Cohesion: 0.17
Nodes (18): addCombinator(), assert(), compile(), condense(), createPositionalPseudo(), elementMatcher(), find(), markFunction() (+10 more)

### Community 121 - ".on"
Cohesion: 0.22
Nodes (3): AttachBody(), CloseOnSelect(), EventRelay()

### Community 122 - "Decision 16: Read-First System Prompting & Anti-Loop Directives"
Cohesion: 0.09
Nodes (27): dashboard_health(), _decode_jwt_claims(), delete_skill_endpoint(), _extract_role_from_claims(), _fetch_provider_models(), get_provider_models(), _is_test_mode(), _probe_http() (+19 more)

### Community 123 - "Decision 17: Action Deduplication Circuit Breaker & Proactive HITL Escalation"
Cohesion: 0.06
Nodes (27): AbstractEventLoop, Any, Modular Worker Hub for Distributed Remote Worker Orchestration (Rule 9 Isolation, Verify worker credentials against WORKER_API_KEY (or WEBAI_DEFAULT_API_KEY fallb, Register or reconnect a worker and mark it online., Update worker telemetry and refresh last_heartbeat timestamp., Mark a worker offline on WebSocket disconnect.          Returns the active_run, Return the WorkerConnection for a given machine_id, if registered. (+19 more)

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
Nodes (26): main(), Purely autonomous, blank-slate AI browser navigation entry point.  This script, Main execution loop for purely autonomous AI navigation (supports non-interactiv, _load_recorded_steps(), main(), Execute an automation via the Guided Local AI Server.  This script represents, collect_and_persist_exports(), create_recorded_context() (+18 more)

### Community 129 - "Active Context — WebAI Platform"
Cohesion: 0.15
Nodes (13): Active Context — WebAI Platform, Active Files (Most Recently Modified), Current Session (2026-07-18), Current State of the Codebase, Immediate Next Steps (If User Requests), Key Context for Next Session, Option A: Implement Conditional Branching, Option B: Fix Known Issues (+5 more)

### Community 130 - "websocket_client.py"
Cohesion: 0.11
Nodes (44): node(), classExpression(), declarationKey(), declarationName(), identifier(), literal(), unescaped(), unwrap() (+36 more)

### Community 132 - "domManip"
Cohesion: 0.07
Nodes (21): RunRecord, Thread, TDVC suite for collision-free run IDs, live GCS isolation, and /api/runs hydrati, TestCloudRunStatelessRunIdsAndHydration, PlaybackProcessManager, Append a remote worker output line stamped with relative elapsed seconds., Finalize remote run status and timestamps., Thread-safe registry of playback subprocesses spawned by the dashboard. (+13 more)

### Community 133 - "re"
Cohesion: 0.13
Nodes (19): ActiveJobState, find_latest_export_file(), main(), normalize_control_plane_urls(), Any, Path, Standalone Remote Worker Agent for WebAI Automation (UiPath-style Unattended/Att, Package run recording, failure screenshot, output/logs JSON, and export file (+11 more)

### Community 134 - "test_multi_skill_library.py"
Cohesion: 0.14
Nodes (13): TDVC Test Suite for Multi-Skill Library Architecture with Mandatory Safeguards:, Validates run_skill path resolution supports explicit sys.argv[1] or default fal, Validates dependency-free slugification of human-readable skill names into safe, Validates that save_skill creates skills/ directory, saves skills/{slug}.json, a, Validates that sanitize_skill_filename strips directory traversal characters., Validates that skills/*.json takes precedence and mirror synthesized_skill.json, Validates that SkillExecutePayload accepts and validates a filename string., test_run_skill_cli_resolution() (+5 more)

### Community 135 - "_extract_json_array"
Cohesion: 0.13
Nodes (25): _default_ai_host_port(), get_config_value(), _load_config_file(), Any, Configuration Manager for the Playwright Client.  This module handles parsing, Resolve TOKEN / AI_TOKEN dynamically from env or webai.config.json., Redact authentication key query parameters before logging a WebSocket URL., Build WebSocket URL from WEBAI_WS_URL, WEBSOCKET_HOST, or AI_SERVER_HOST/PORT. (+17 more)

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
Cohesion: 0.09
Nodes (20): Base, Column, Automation, AutomationConfig, ExecutionHistory, HITLMemory, _ist_column(), _ist_now() (+12 more)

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
Cohesion: 0.09
Nodes (27): Unit Tests for Agentic Data Extraction (Decision 21 - TDVC) Tests extract_text, Verify save helpers automatically create non-existent parent directories., Verify TaskDone exception is caught cleanly and not counted as a failure., Verify that extract_text and extract_table are exposed in ALLOWED_ACTIONS and sy, Verify _save_txt_extraction persists text data correctly to disk., Verify _save_excel_extraction creates a valid excel file., Verify that in a batched plan [action1, action2], if action1 fails,     the sho, test_allowed_actions_schema() (+19 more)

### Community 148 - "test_skill_synthesis_auto_save.py"
Cohesion: 0.20
Nodes (8): extractParams(), extractReturnType(), PhpExtractor, TreeSitterNode, extractImportSpecifiers(), extractParams(), extractReturnType(), TypeScriptExtractor

### Community 150 - "nodeName"
Cohesion: 0.12
Nodes (23): create_schedule_proxy(), delete_automation(), delete_schedule_proxy(), get_system_settings(), list_machines(), login(), Any, Delete an automation and its dependent records via the API server.      Proxie (+15 more)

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
Cohesion: 0.17
Nodes (12): TDVC Test Harness for Semantic Verification & Conditional Assertions (Decision 1, test_rich_snapshot_semantic_matching(), test_semantic_mismatch_raises_error(), test_skill_executor_assert_handler(), test_skill_executor_template_resolution(), test_skill_synthesizer_expected_context(), test_step_schema_extension(), Exception (+4 more)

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
Cohesion: 0.12
Nodes (29): childrenForFieldName(), collectDescendants(), containerBaseName(), declarationKind(), extractAssociatedTypeName(), extractCallableName(), extractEnumCaseNames(), extractParams() (+21 more)

### Community 298 - "test_phase4_containers_and_cloudrun.py"
Cohesion: 0.17
Nodes (12): MonkeyPatch, Phase 4 TDVC Test Suite: Cloud Run Containerization, Stateless Entrypoints, Head, deploy_gcp_cloudrun.ps1 and .sh must configure Secret Manager and Cloud Run asia, Root .dockerignore must exclude venvs, caches, graphify-out, .env, wavs, and .gi, webai_api_server/Dockerfile must use python:3.11-slim, install requirements.txt,, webai_local_server/Dockerfile and start_cloud_services.py must launch AI WS (876, webai_playwright_python/Dockerfile must use Playwright Jammy image and scripts m, test_api_server_dockerfile_configuration() (+4 more)

### Community 299 - "skill_executor.py"
Cohesion: 0.11
Nodes (20): Headless E2E Test for SkillExecutor Playwright Execution. Verifies loading synth, test_e2e_skill_playback(), TDVC Test Harness for SemanticVerificationError HITL Interception in SkillExecut, test_semantic_verification_triggers_hitl_and_resumes(), TDVC Test Harness for New Tab Context Switching in SkillExecutor. Tests: 1. Sing, test_new_tab_context_switch(), test_single_tab_invariant(), TDVC Test Harness for SkillExecutor Parameter Injection & Schema Resolution. Ver (+12 more)

### Community 300 - "get_snapshot"
Cohesion: 0.10
Nodes (21): BaseModel, AutonomousTaskRequest, execute_skill_endpoint(), LoginPayload, Credentials forwarded to the API server's /auth/login endpoint., Corporate LDAP / SSO credentials forwarded to Supabase Auth., Registration details forwarded to the API server's /auth/register endpoint., Payload for triggering an automation run from the dashboard. (+13 more)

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
Cohesion: 0.06
Nodes (35): DomainClusterData, DomainClusterFlowNode, DomainClusterNode(), buildDomainDetail(), buildDomainOverview(), BuiltGraph, DomainGraphViewInner(), getDomainMeta() (+27 more)

### Community 307 - "test_skill_synthesis_auto_save.py"
Cohesion: 0.08
Nodes (42): Dashboard(), Props, buildFreshnessBanner(), changedFilesSentence(), dirtySummary(), FreshnessBannerContent, GraphEntry, graphLabel() (+34 more)

### Community 308 - "encryption.py"
Cohesion: 0.22
Nodes (7): CppExtractor, extractFuncDeclName(), extractParams(), extractReturnType(), isStatic(), unwrapDeclaratorName(), require

### Community 309 - "Open Questions / Decisions Pending"
Cohesion: 0.33
Nodes (6): 1. Conditional Branching (Future Enhancement), 2. Variable Storage for Conditions, 3. Explicit Page Validation, 4. LOCATOR_PRIORITY Inconsistency, 5. Shim Module Bug, Open Questions / Decisions Pending

### Community 310 - "Previous Session (2026-12-05)"
Cohesion: 0.33
Nodes (6): Enterprise Cloud & Supabase Scaling Roadmap — Phase 1: Supabase PostgreSQL, PgBouncer Pooling, Rate Limiting & Dynamic `SystemSetting` Engine (Rule 7 TDVC) ✅, Enterprise Cloud & Supabase Scaling Roadmap — Phase 2: Corporate LDAP / SSO Auth (Supabase Auth), RBAC, Dialect-Safe `init_db.py` & System Settings UI (Rule 7 TDVC) ✅, Enterprise Cloud & Supabase Scaling Roadmap — Phase 3: Stateless `StorageAdapter` (GCS + Local) & Unified `VisionLLMRouter` (Rule 7 TDVC) ✅, Enterprise Cloud & Supabase Scaling Roadmap — Phase 4: Cloud Run Containerization, Headless Safeguards & GCP Secret Manager Deployment (Rule 7 TDVC) ✅, Enterprise Cloud & Supabase Scaling Roadmap — Phase 5: Industrial Verification, Concurrent Load Benchmarking & Client Demo Readiness (Rule 7 TDVC) ✅, Previous Session (2026-12-05)

### Community 311 - ".save_skill"
Cohesion: 0.04
Nodes (44): §1. Architecture, 2.1 Folder strategy (default), 2.2 Community fallback (Louvain), 2.3 Edge cases, 2.4 Function signature, §2. Container Derivation (Layer-Detail Only), 3.1 Package, 3.2 Configuration (+36 more)

### Community 312 - "Decision: Refactoring `recorder.py` to Event Bus & Plugin Isolation"
Cohesion: 0.50
Nodes (4): Context, Decision, Decision: Refactoring `recorder.py` to Event Bus & Plugin Isolation, Impact

### Community 313 - "RuntimeError"
Cohesion: 0.12
Nodes (25): main(), Execute an automation derived from a natural language task (Standard Mode).  T, test_execute_command_fallback_single_page(), test_execute_command_uses_active_page_from_context(), ai(), ai_sync(), ClientError, close() (+17 more)

### Community 314 - "Decision 24: Simultaneous Voice + Multi-Action HITL Recording, MSSQL HITL Learned Memory Store & Voice+DOM Self-Healing"
Cohesion: 0.08
Nodes (27): byCategory, byLanguage, bytes, files, filteredByUserIgnore, lines, missingFiles, $ref (+19 more)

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

### Community 320 - "deploy_gcp_cloudrun.sh"
Cohesion: 0.43
Nodes (4): apply_lifecycle_if_present(), grant_secret_accessor(), deploy_gcp_cloudrun.sh script, upsert_secret()

### Community 324 - "GraphView.tsx"
Cohesion: 0.07
Nodes (36): ContainerFlowNode, ContainerNode, ContainerNodeComponent(), ContainerNodeData, buildCustomFlowNode(), EMPTY_TOPOLOGY, GraphViewInner(), LayerDetailTopology (+28 more)

### Community 325 - "understand-anything/README.md"
Cohesion: 0.05
Nodes (41): 1. Install the plugin, 2. Analyze your codebase, 3. Explore the dashboard, 4. Keep learning, Analyze knowledge bases, Claude Code (Native), 🎥 Community, 🤝 Contributing (+33 more)

### Community 326 - "store.ts"
Cohesion: 0.09
Nodes (26): downloadBlob(), escapeXml(), ExportMenu(), FilterPanel(), ALL_COMPLEXITIES, ALL_EDGE_CATEGORIES, ALL_NODE_TYPES, Complexity (+18 more)

### Community 327 - "src/types.ts"
Cohesion: 0.26
Nodes (9): applyLLMLayers(), buildLayerDetectionPrompt(), detectLayers(), LAYER_PATTERNS, LLMLayerResponse, matchFileToLayer(), parseLayerDetectionResponse(), toLayerId() (+1 more)

### Community 328 - "Contributing to Understand Anything"
Cohesion: 0.05
Nodes (39): 1. Create a Branch, 2. Make Changes, 3. Test Your Changes, 4. Commit Your Changes, 5. Push and Create Pull Request, Adding a New Language, 🐛 Bug Reports, 🤝 Code Review Process (+31 more)

### Community 329 - "Theme System Design"
Cohesion: 0.05
Nodes (40): 1.1 Preset Definitions, 1.2 Glass Effects, 1.3 Scrollbar & Glow Colors, 1.4 Node-Type & Diff Colors, 1.5 Accent Swatches, 1.6 Border & Glass Derivation, 1. Theme Presets & Color System, 2.1 File Structure (+32 more)

### Community 330 - "findChild"
Cohesion: 0.19
Nodes (14): findChild(), collectClassBody(), constructorName(), DartExtractor, extractFunctionName(), extractParamName(), extractParams(), extractReturnType() (+6 more)

### Community 331 - "properties"
Cohesion: 0.05
Nodes (40): $ref, oneOf, $ref, items, maxItems, type, oneOf, $ref (+32 more)

### Community 332 - "GraphNode"
Cohesion: 0.13
Nodes (13): cosineSimilarity(), cosineSimilarityWithQueryMag(), SemanticSearchEngine, SemanticSearchOptions, applyScreenThumbnails(), FUSE_OPTIONS, SearchEngine, SearchOptions (+5 more)

### Community 333 - "onlyBuiltDependencies"
Cohesion: 0.05
Nodes (38): @tree-sitter-grammars/tree-sitter-kotlin, dependencies, graphology, graphology-communities-louvain, @understand-anything/core, devDependencies, @types/node, typescript (+30 more)

### Community 334 - "KnowledgeGraphView.tsx"
Cohesion: 0.10
Nodes (27): createForceLayoutWorker(), EDGE_STYLES, EMPTY_EDGE_COUNTS, EMPTY_POSITION_MAP, getNodeDimensions(), KnowledgeGraphViewInner(), LayoutState, nodeTypes (+19 more)

### Community 335 - "Business Domain Knowledge Extraction — Design Spec"
Cohesion: 0.06
Nodes (35): Agent Structure, Architecture: Separate File, Shared Schema (Approach C), Business Domain Knowledge Extraction — Design Spec, Change Map, Dashboard Resilience, Domain Analyzer Agent, Domain Cluster Rendering, Domain Node Structure (+27 more)

### Community 336 - "._write_batch"
Cohesion: 0.10
Nodes (8): End-to-end tests for batch-<i>-part-<k>.json input handling.      These tests, File-analyzer fuses multiple batches into one output (e.g.,     `batch-fused-8-, A batch file that parses but contributes 0 nodes + 0 edges is how a     silent, The merge script reads/writes under the resolved data dir: `.ua/` for     fresh, TestEmptyBatchGuard, TestMultiPart, TestUaDirResolution, TestUnrecognizedBatchFilename

### Community 337 - "prepare-incremental.mjs"
Cohesion: 0.13
Nodes (32): analyzeInventoryChanges(), atomicWriteJson(), buildCurrentFingerprints(), clearIncrementalScratch(), comparePaths(), contentOnlyFingerprint(), __dirname, GENERATED_ROOTS (+24 more)

### Community 338 - "Token Reduction Design"
Cohesion: 0.06
Nodes (32): C1 — Pre-resolve imports in the project scanner, C2 — Increase batch size from 5-10 to 20-30 files, C3 — Remove language/framework addendums from file-analyzer batches, C4 — Slim Phase 4 and Phase 5 payloads, C5 — Gate the graph-reviewer subagent behind `--review`, Changes, Combined savings summary, Default path (no `--review`) (+24 more)

### Community 339 - "_file_node"
Cohesion: 0.11
Nodes (4): _file_node(), LinkTestsTests, End-to-end behaviour of the linker against a node/edge set., Build a minimal file node with the given relative path.

### Community 340 - "scala-extractor.ts"
Cohesion: 0.14
Nodes (13): collectClassParameterProperties(), extractAccessModifier(), extractDeclarationName(), extractFieldName(), extractParams(), extractReturnType(), FIELD_DEFINITION_KINDS, FUNCTION_DEFINITION_KINDS (+5 more)

### Community 341 - "schema.ts"
Cohesion: 0.09
Nodes (29): autoFixGraph(), buildErrors(), buildInvalidCollectionIssue(), COMPLEXITY_ALIASES, ContainerLabelSchema, DESIGN_EDGE_TYPE_ALIASES, DESIGN_NODE_TYPE_ALIASES, DIRECTION_ALIASES (+21 more)

### Community 342 - "$defs"
Cohesion: 0.10
Nodes (23): boolean, null, number, string, $ref, $defs, nullableBoolean, nullableNumber (+15 more)

### Community 343 - "/understand-knowledge — Personal Knowledge Base Plugin Design"
Cohesion: 0.06
Nodes (30): Agent Definitions, Agent Pipeline, Auto-Detection Logic, Behavior, Coexistence with `/understand`, Dashboard Changes, Edge Visual Styling, File Structure (+22 more)

### Community 344 - "test_merge_batch_graphs.py"
Cohesion: 0.08
Nodes (14): _load_module(), MergeEdgeDirectionTests, MergeIntegrationTests, NormalizeDirectionTests, Any, Verify the linker is wired into merge_and_normalize correctly., `direction` canonicalization mirrors the dashboard schema validator., End-to-end: merge_and_normalize persists a canonical `direction`. (+6 more)

### Community 345 - "figma/index.ts"
Cohesion: 0.11
Nodes (23): DesignAnalysis, DS_TYPES, mergeDesignGraph(), mkNode(), parseDocument(), extractTokens(), slug(), STYLE_KIND (+15 more)

### Community 346 - "TreeSitterNode"
Cohesion: 0.18
Nodes (7): ATTR_METHODS, extractAttrProperties(), extractParams(), getStringContent(), IMPORT_METHODS, RubyExtractor, require

### Community 347 - "finalize-incremental.mjs"
Cohesion: 0.14
Nodes (29): edge(), advanceMeta(), assignLayers(), atomicWriteJson(), buildPathIndex(), commonParentDepth(), directorySegments(), __dirname (+21 more)

### Community 348 - "parse-knowledge-base.py"
Cohesion: 0.11
Nodes (30): build_name_to_stem_map(), detect_format(), extract_code_blocks(), extract_first_paragraph(), extract_frontmatter(), extract_h1(), extract_headings(), extract_wikilinks() (+22 more)

### Community 349 - "Understand Anything: Universal File Type Support"
Cohesion: 0.07
Nodes (29): Agent Pipeline Changes, Architecture Analyzer, Backward Compatibility, Configuration (5), Cross-Type Reference Resolution, Custom Parsers (12), Dashboard Visualization, Data & Schema (6) (+21 more)

### Community 350 - "/understand-figma — Figma Ingestion & Structure (Foundation) Design"
Cohesion: 0.07
Nodes (29): Agent Pipeline, Alias-Map Additions, Backward Compatibility, Backward Compatibility, Coexistence & Security, Behavior, Coexistence, Dashboard Changes, File Structure (+21 more)

### Community 351 - "/understand-figma — Figma 수집 & 구조 분석 (기반) 설계"
Cohesion: 0.07
Nodes (29): Alias 맵 추가, /understand-figma — Figma 수집 & 구조 분석 (기반) 설계, 개요, 공존, 그래프 수준 Kind 플래그, 대시보드 변경, 동작, 레이어 & 투어 (+21 more)

### Community 352 - "generate-large-graph.mjs"
Cohesion: 0.09
Nodes (26): applyMessy(), args, complexities, edgeCount, edges, edgeTypes, frameworks, generateEdges() (+18 more)

### Community 353 - "App.tsx"
Cohesion: 0.10
Nodes (21): App(), CodeViewer, DashboardContent(), dataUrl(), KeyboardShortcutsHelp, LearnPanel, OnboardingOverlay, PathFinderModal (+13 more)

### Community 354 - "themes/index.ts"
Cohesion: 0.19
Nodes (23): ThemePicker(), DARK_ACCENT_SWATCHES, getAccent(), getPreset(), LIGHT_ACCENT_SWATCHES, PRESETS, applyTheme(), deriveFromAccent() (+15 more)

### Community 355 - "properties"
Cohesion: 0.07
Nodes (28): arch, cpuModel, logicalCores, nodeVersion, platform, release, totalMemoryBytes, type (+20 more)

### Community 356 - "Design"
Cohesion: 0.07
Nodes (27): 1. LanguageConfig Type & Registry, 2. GenericTreeSitterPlugin, 3. Language-Aware Prompts, 4. Language Lesson Updates, 5. Testing Strategy, 6. Error Handling & Graceful Degradation, Base Prompt Changes, Decisions (+19 more)

### Community 357 - "mcp/package.json"
Cohesion: 0.07
Nodes (26): @modelcontextprotocol/sdk, lib, @understand-anything/skill, bin, understand-anything-mcp, dependencies, @modelcontextprotocol/sdk, @understand-anything/core (+18 more)

### Community 358 - "properties"
Cohesion: 0.22
Nodes (9): const, type, successIntegrity, allScannedFilesBatched, unexpectedStructurePaths, properties, type, const (+1 more)

### Community 359 - "TestTitleCaseWiki"
Cohesion: 0.09
Nodes (11): _fs_is_case_sensitive(), _load(), Any, Path, [[wiki/concepts/Index]] must map to article:concepts/Index when         wiki/ i, maps/*, SCHEMA etc. must not be forced into article layers., Regression guard: the original all-lowercase layout keeps parsing., A wiki using Index.md / Log.md must parse the same as index.md / log.md. (+3 more)

### Community 360 - "README.es-ES.md"
Cohesion: 0.08
Nodes (25): 1. Instala el plugin, 2. Analiza tu código, 3. Explora el panel, 4. Sigue aprendiendo, Analiza bases de conocimiento, 🔧 Bajo el Capó, ✨ Características, Claude Code (Nativo) (+17 more)

### Community 361 - "README.ja-JP.md"
Cohesion: 0.08
Nodes (25): 1. プラグインをインストール, 2. コードベースを分析, 3. ダッシュボードで探索, 4. さらに学ぶ, Claude Code なしでダッシュボードを表示する, Claude Code（ネイティブ）, Copilot CLI, Cursor (+17 more)

### Community 362 - "README.ko-KR.md"
Cohesion: 0.08
Nodes (25): 1. 플러그인 설치, 2. 코드베이스 분석, 3. 대시보드 탐색, 4. 더 깊이 탐구하기, Claude Code (네이티브), Claude Code 없이 대시보드 보기, Copilot CLI, Cursor (+17 more)

### Community 363 - "README.ru-RU.md"
Cohesion: 0.08
Nodes (25): 1. Установите плагин, 2. Проанализируйте кодовую базу, 3. Откройте панель, 4. Продолжайте учиться, Claude Code (нативно), Copilot CLI, Cursor, Kiro CLI / IDE (+17 more)

### Community 364 - "README.tr-TR.md"
Cohesion: 0.08
Nodes (25): 1. Eklentiyi yükle, 2. Kod tabanını analiz et, 3. Kontrol panelini keşfet, 4. Öğrenmeye devam et, Bilgi tabanlarını analiz et, Claude Code (Yerli), Copilot CLI, Cursor (+17 more)

### Community 365 - "README.vi-VN.md"
Cohesion: 0.08
Nodes (25): 1. Cài đặt plugin, 2. Phân tích codebase của bạn, 3. Khám phá dashboard, 4. Tiếp tục học, 🔧 Bên trong, 🚀 Bắt đầu nhanh, 📦 Chia sẻ đồ thị với nhóm, Claude Code (Bản địa) (+17 more)

### Community 366 - "README.zh-CN.md"
Cohesion: 0.08
Nodes (25): 1. 安装插件, 2. 分析你的代码库, 3. 打开数据看板, 4. 深度使用, Claude Code（原生）, Copilot CLI, Cursor, Kiro CLI / IDE (+17 more)

### Community 367 - "README.zh-TW.md"
Cohesion: 0.08
Nodes (25): 1. 安裝外掛程式, 2. 分析你的程式碼庫, 3. 開啟資料看板, 4. 深度使用, Claude Code（原生）, Copilot CLI, Cursor, Kiro CLI / IDE (+17 more)

### Community 368 - "/understand"
Cohesion: 0.08
Nodes (25): Code Lessons — per-file learning explanations, Default path (no `--review`): inline deterministic validation, Edge Types (26 total), Edge Weight Conventions, Error Handling, Full analysis path, Incremental deterministic save gate, Incremental update path (+17 more)

### Community 369 - "properties"
Cohesion: 0.08
Nodes (25): max, mean, min, p50, p95, distribution, additionalProperties, properties (+17 more)

### Community 370 - "properties"
Cohesion: 0.07
Nodes (29): $ref, $ref, $ref, $ref, $ref, $ref, structureStage, $ref (+21 more)

### Community 371 - "Universal File Type Support — Implementation Plan"
Cohesion: 0.08
Nodes (24): Summary of All Tasks, Task 10: Update Agent Prompts — Architecture Analyzer, Task 11: Update Agent Prompts — Tour Builder, Task 12: Update Agent Prompts — Graph Reviewer, Task 13: Add Language Context Snippets, Task 14: Update SKILL.md — Main Pipeline, Task 15: Dashboard — Add Node Type Colors to Theme Presets, Task 16: Dashboard — Update CustomNode Component (+16 more)

### Community 372 - "vite.config.ts"
Cohesion: 0.10
Nodes (28): GraphFreshnessResult, servers, startServer(), commitAll(), git(), graphDirectory(), HttpResult, servers (+20 more)

### Community 373 - "required"
Cohesion: 0.08
Nodes (23): configuration, determinism, environment, error, integrity, mode, pairId, run (+15 more)

### Community 374 - "compilerOptions"
Cohesion: 0.08
Nodes (23): DOM, DOM.Iterable, ES2020, compilerOptions, allowImportingTsExtensions, isolatedModules, jsx, lib (+15 more)

### Community 375 - "StructuralAnalysis"
Cohesion: 0.21
Nodes (9): CSharpExtractor, extractInvocationName(), extractParams(), extractReturnType(), extractUsingSource(), hasModifier(), lastComponent(), require (+1 more)

### Community 376 - "locales/index.ts"
Cohesion: 0.13
Nodes (14): I18nContextValue, I18nProvider(), en, getLocale(), Locale, LocaleKey, locales, resolveLocaleKey() (+6 more)

### Community 377 - "scan-project.mjs"
Cohesion: 0.14
Nodes (22): buildDefaultsOnlyFilter(), CATEGORY_BY_EXT, compareStableStrings(), CONTENT_DIGEST_DOMAIN, detectCategory(), detectLanguage(), __dirname, dotfileKey() (+14 more)

### Community 378 - "subject"
Cohesion: 0.10
Nodes (22): commit, dirty, label, packageVersion, $ref, subject, tool, $ref (+14 more)

### Community 379 - "Graph Layout Scaling Implementation Plan"
Cohesion: 0.09
Nodes (21): Execution Handoff, File Map, Graph Layout Scaling Implementation Plan, Self-Review, Task 10: Switch DomainGraphView to ELK, Task 11: Layer-detail Stage 1, Task 12: Layer-detail Stage 2 + edge expansion, Task 13: Auto-expand triggers (zoom + search/focus/tour) (+13 more)

### Community 380 - "File Structure"
Cohesion: 0.09
Nodes (21): Execution Handoff, File Structure, Open Questions / Future (not in this plan), Scope Check, Self-Review (performed), Task 10: `/understand-figma` skill orchestration (`SKILL.md`), Task 11: Pre-fetch screen thumbnails into `figmaMeta.thumbnailUrl`, Task 12: Dashboard node colors for design node types (+13 more)

### Community 381 - ".understandignore Design Spec"
Cohesion: 0.09
Nodes (21): API, API, Behavior, Behavior, Detection Logic, File Structure, Generated File Format, Goals (+13 more)

### Community 382 - "test_prepare_incremental.test.mjs"
Cohesion: 0.15
Nodes (21): buildBaseline(), commit(), __dirname, finalizeScript, fingerprintScript, git(), importScript, mergeScript (+13 more)

### Community 383 - "persistence/index.ts"
Cohesion: 0.14
Nodes (26): buildTourGenerationPrompt(), generateHeuristicTour(), parseTourGenerationResponse(), FingerprintStore, DEFAULT_CONFIG, ensureDir(), loadConfig(), loadDomainGraph() (+18 more)

### Community 384 - "dependencies"
Cohesion: 0.10
Nodes (21): fuse.js, ignore, tree-sitter-go, @tree-sitter-grammars/tree-sitter-kotlin, tree-sitter-php, tree-sitter-scala, @understand-anything/tree-sitter-dart-wasm, @understand-anything/tree-sitter-swift-wasm (+13 more)

### Community 385 - "extract-domain-context.py"
Cohesion: 0.18
Nodes (20): Pattern, detect_entry_points(), extract_file_signatures(), extract_metadata(), is_ignored(), main(), parse_gitignore(), Any (+12 more)

### Community 386 - "devDependencies"
Cohesion: 0.10
Nodes (21): tailwindcss, @tailwindcss/vite, @types/d3-force, @types/react, @types/react-dom, vite, @vitejs/plugin-react, devDependencies (+13 more)

### Community 388 - "File Analyzer"
Cohesion: 0.10
Nodes (20): Critical Constraints, Cross-batch context (neighborMap), Edge Signal Quick Reference, Edges for code files:, Edges for non-code files:, File Analyzer, Node type mapping by fileCategory:, Node Types and ID Conventions (+12 more)

### Community 389 - "staleness.ts"
Cohesion: 0.09
Nodes (31): createProjectGitSnapshot(), evaluateGraphFreshness(), getChangedFiles(), getGraphFreshness(), getGraphFreshnessBatch(), GitCommandError, GraphFreshnessInput, GraphFreshnessRelation (+23 more)

### Community 390 - "viewer/package.json"
Cohesion: 0.10
Nodes (20): bin, understand-anything-viewer, description, engines, node, files, bin, dist (+12 more)

### Community 391 - "auth.py"
Cohesion: 0.12
Nodes (19): timedelta, authenticate_user(), create_access_token(), generate_api_key(), get_current_user_by_api_key(), get_current_user_by_token(), get_optional_user(), get_password_hash() (+11 more)

### Community 392 - "Business Domain Knowledge Extraction — Implementation Plan"
Cohesion: 0.10
Nodes (19): Business Domain Knowledge Extraction — Implementation Plan, Modified Files, New Files, Summary of All Files, Task 10: Dashboard — Domain-Aware NodeInfo Sidebar, Task 11: Dashboard — Update GraphView NODE_TYPE_TO_CATEGORY, Task 12: Create Domain Analyzer Agent, Task 13: Create /understand-domain Skill (+11 more)

### Community 393 - "/understand-knowledge Implementation Plan"
Cohesion: 0.10
Nodes (19): Core package changes, Dashboard changes, File Structure, Skill & agent definitions, Task 10: Dashboard — Knowledge-Aware ProjectOverview, Task 11: Create Agent Definitions, Task 12: Create Format Guides, Task 13: Create SKILL.md (+11 more)

### Community 394 - "File Structure"
Cohesion: 0.10
Nodes (19): File Structure, Implementation Notes, Language-Specific Extractor Architecture Implementation Plan, Task 10: Create C/C++ extractor, Task 11: Create C# extractor, Task 12: Create extractor index and wire into TreeSitterPlugin, Task 13: Create bundled extract-structure.mjs script, Task 14: Rewrite file-analyzer.md Phase 1 to use bundled script (+11 more)

### Community 395 - "Semantic Batching and Output Chunking Implementation Plan"
Cohesion: 0.10
Nodes (20): File Structure, Implementation done. Final check before merge:, Semantic Batching and Output Chunking Implementation Plan, Step 2 — Execute the bundled extraction script, Task 10: file-analyzer.md — add Cross-batch context (neighborMap) section, Task 11: file-analyzer.md — replace Writing Results with multi-part protocol, Task 12: SKILL.md — Phase 1.5 + Phase 2 rewrite + Incremental path rewrite, Task 13: merge-batch-graphs.py — multi-part stderr report + missing-part warning (+12 more)

### Community 396 - "test_large_repo_benchmark.test.mjs"
Cohesion: 0.14
Nodes (13): __dirname, expectValidReport(), makeGitSubject(), makeSubject(), onProgress(), REPORT_SCHEMA, reportSchema, rmSync() (+5 more)

### Community 397 - "compareFileSymbols"
Cohesion: 0.60
Nodes (3): compare(), graph(), parse()

### Community 398 - "Architecture Analyzer"
Cohesion: 0.10
Nodes (19): Architecture Analyzer, Critical Constraints, Executing the Script, Layer ID Format, Output Format, Phase 1 -- Structural Analysis Script, Phase 2 -- Semantic Layer Assignment, Preparing the Script Input (+11 more)

### Community 399 - "kotlin-extractor.ts"
Cohesion: 0.23
Nodes (10): collectClassBody(), collectPrimaryConstructorProperties(), extractDeclarationName(), extractParams(), extractPropertyName(), extractReturnType(), extractVisibility(), isExported() (+2 more)

### Community 400 - "validate-incremental-symbols.mjs"
Cohesion: 0.16
Nodes (23): classify(), installers, matrix, oldSource, shells, ambiguousOwner(), classOwners(), compareFileSymbols() (+15 more)

### Community 401 - "dependencies"
Cohesion: 0.11
Nodes (19): d3-force, @dagrejs/dagre, hast-util-to-jsx-runtime, react-dom, dependencies, d3-force, @dagrejs/dagre, graphology (+11 more)

### Community 402 - "configuration"
Cohesion: 0.12
Nodes (19): batching, concurrency, imports, scan, stages, structure, maximum, minimum (+11 more)

### Community 403 - "properties"
Cohesion: 0.11
Nodes (19): $ref, $ref, $ref, $ref, properties, $ref, $ref, callGraph (+11 more)

### Community 405 - "findChildren"
Cohesion: 0.24
Nodes (7): findChildren(), extractParams(), extractReturnType(), extractScopedPath(), isPublic(), RustExtractor, require

### Community 406 - "JavaExtractor"
Cohesion: 0.18
Nodes (7): extractParams(), extractReturnType(), extractScopedIdentifierPath(), hasModifier(), JavaExtractor, lastComponent(), require

### Community 407 - "compilerOptions"
Cohesion: 0.11
Nodes (18): compilerOptions, declaration, declarationMap, esModuleInterop, forceConsistentCasingInFileNames, lib, module, moduleResolution (+10 more)

### Community 408 - "viewer.mjs"
Cohesion: 0.13
Nodes (16): args, CONTENT_TYPES, detectLanguage(), DIST_DIR, graphDir, graphFilePathSet(), normalizeGraphPath(), projectRoot (+8 more)

### Community 409 - "understand-anything-plugin/src/index.ts"
Cohesion: 0.12
Nodes (18): buildChatContext(), ChatContext, formatContextForPrompt(), buildDiffContext(), DiffContext, formatDiffAnalysis(), buildExplainContext(), ExplainContext (+10 more)

### Community 410 - "compilerOptions"
Cohesion: 0.11
Nodes (18): compilerOptions, declaration, declarationMap, esModuleInterop, forceConsistentCasingInFileNames, lib, module, moduleResolution (+10 more)

### Community 411 - "required"
Cohesion: 0.13
Nodes (15): allScannedFilesBatched, callGraphFailures, duplicateBatchFiles, duplicateStructurePaths, failedBatches, filesSkipped, malformedStructureBatches, missingBatchFiles (+7 more)

### Community 412 - "warning"
Cohesion: 0.12
Nodes (18): count, messages, stage, truncated, minimum, type, count, warning (+10 more)

### Community 413 - "required"
Cohesion: 0.29
Nodes (18): durationMs, failureSamples, failureSamplesTruncated, maxWorkerPeakRssBytes, outputBytes, peakRssBytes, status, stderrTruncated (+10 more)

### Community 414 - "cpp-extractor.ts"
Cohesion: 0.13
Nodes (15): Engine, build_engine(), init_db(), normalize_database_url(), Database configuration and session management for Supabase PostgreSQL, SQLite, a, Create every database table defined in `models.py` if it doesn't exist.      I, Run a trivial query (`SELECT 1`) to confirm the database is reachable.      Us, Normalize a raw database URL or legacy MSSQL ODBC string for SQLAlchemy. (+7 more)

### Community 415 - "CodeViewer.tsx"
Cohesion: 0.18
Nodes (13): CodeViewer(), CodeViewerProps, fallbackLanguage(), fetchCodeLessons(), fileContentUrl(), formatBytes(), SourceFile, SourceState (+5 more)

### Community 416 - "determinism"
Cohesion: 0.12
Nodes (17): algorithm, inputDigest, outputDigest, const, type, determinism, additionalProperties, properties (+9 more)

### Community 417 - "llm"
Cohesion: 0.12
Nodes (17): costUsd, inputTokens, invoked, outputTokens, type, llm, type, const (+9 more)

### Community 418 - "Language-Agnostic Support Implementation Plan"
Cohesion: 0.12
Nodes (16): Language-Agnostic Support Implementation Plan, Task 10: Create language prompt snippet files, Task 11: Make base prompts language-neutral with injection points, Task 12: Implement prompt injection logic in skill source, Task 13: Update old tree-sitter-plugin test to use GenericTreeSitterPlugin, Task 14: Build and lint verification, Task 15: Update CLAUDE.md and documentation, Task 1: Create LanguageConfig types and Zod schema (+8 more)

### Community 419 - "Understand Anything — Design & Implementation Plan"
Cohesion: 0.12
Nodes (16): Architecture: Monorepo with Shared Core, Claude Code Skill Commands, Context, Dashboard: Multi-Panel Workspace (React + TypeScript), How to test end-to-end:, Implementation Phases, Knowledge Graph Schema, Persistence & Staleness Detection (+8 more)

### Community 420 - "install.ps1"
Cohesion: 0.24
Nodes (13): ConvertTo-FileUri(), Get-SkillNames(), Get-SkillsRoot(), New-Junction(), Clone-Or-Update(), Cmd-Install(), Cmd-Uninstall(), Link-Plugin-Root() (+5 more)

### Community 421 - "install.sh"
Cohesion: 0.19
Nodes (12): main(), platform_ids(), platforms_table(), install.sh script, clone_or_update(), cmd_install(), cmd_uninstall(), cmd_update() (+4 more)

### Community 422 - "GoExtractor"
Cohesion: 0.22
Nodes (6): extractParams(), extractReceiverType(), extractResultType(), GoExtractor, isExported(), require

### Community 423 - "OnboardingOverlay.tsx"
Cohesion: 0.12
Nodes (16): bodyStyle, btnGhostStyle, btnPrimaryStyle, btnRowStyle, btnStyle, cardStyle, dotProgressStyle, dotStyle (+8 more)

### Community 424 - "containers.ts"
Cohesion: 0.21
Nodes (11): applyLabels(), buildContainers(), commonPrefix(), ContainerBasis, deriveContainers(), DeriveResult, firstSegment(), groupByFolder() (+3 more)

### Community 425 - "understand-anything-mcp.mjs"
Cohesion: 0.13
Nodes (13): dashboards, __dirname, errorResult(), freshnessSummary(), projectPathParam, requireGraph(), server, stalenessWarning() (+5 more)

### Community 426 - "durationMs"
Cohesion: 0.12
Nodes (16): finishedAt, startedAt, run, minimum, $ref, type, format, durationMs (+8 more)

### Community 427 - "Understand Anything — Phase 1 Implementation Plan"
Cohesion: 0.12
Nodes (15): Build the core package, Install dependencies, Start the dashboard dev server, Task 10: Integration — Wire Everything Together + README, Task 1: Project Scaffolding — Monorepo Root, Task 2: Core Package — Scaffolding & Knowledge Graph Types, Task 3: Core Package — JSON Persistence, Task 4: Core Package — Tree-sitter Analyzer Plugin (+7 more)

### Community 428 - "Design"
Cohesion: 0.12
Nodes (15): App.tsx Changes, Dashboard UI: WarningBanner Component, Design, Design: Dashboard Robustness — Permissive Graph Loading, Files Changed, Files NOT Changed, Goals, Problem (+7 more)

### Community 429 - "Tour Builder"
Cohesion: 0.12
Nodes (15): Critical Constraints, Executing the Script, Language Lessons (Optional), Output Format, Phase 1 -- Graph Topology Script, Phase 2 -- Pedagogical Tour Design, Preparing the Script Input, Script Output Format (+7 more)

### Community 430 - "exports"
Cohesion: 0.12
Nodes (16): exports, ./figma, ./languages, ./schema, ./search, ./types, default, types (+8 more)

### Community 431 - "normalize-graph.ts"
Cohesion: 0.20
Nodes (13): COMPLEXITY_STRING_MAP, DroppedEdge, inferTypeFromId(), NormalizationStats, normalizeBatchOutput(), NormalizeBatchResult, normalizeComplexity(), normalizeNodeId() (+5 more)

### Community 432 - "ignore-generator.ts"
Cohesion: 0.21
Nodes (11): createIgnoreFilter(), DEFAULT_IGNORE_PATTERNS, IgnoreFilter, detectDirectories(), EXACT_DIR_NAMES, generateStarterIgnoreFile(), isCoveredByDefaults(), parseGitignorePatterns() (+3 more)

### Community 433 - "extract-structure.mjs"
Cohesion: 0.06
Nodes (40): analysisWithEntry(), analyzeFileFull(), MALFORMED_STRUCTURE_ENTRIES, OPTIONAL_STRUCTURE_ARRAY_FIELDS, REQUIRED_STRUCTURE_ARRAY_FIELDS, VALID_BOUNDARY_ANALYSES, VALID_STRUCTURE_ENTRIES, validAnalysis() (+32 more)

### Community 434 - "merge-subdomain-graphs.py"
Cohesion: 0.24
Nodes (15): load_graph(), load_pending_structural_edges(), main(), merge_graphs(), _num(), Any, Path, Read structural edges dropped by a previous run from merge-report.json.      S (+7 more)

### Community 435 - "prune-code-lessons.mjs"
Cohesion: 0.12
Nodes (12): args, __dirname, graph, graphPath, kept, legalPaths, lessons, lessonsPath (+4 more)

### Community 436 - "devDependencies"
Cohesion: 0.13
Nodes (15): ajv, eslint, @eslint/js, globals, typescript-eslint, devDependencies, ajv, eslint (+7 more)

### Community 437 - "onlyBuiltDependencies"
Cohesion: 0.13
Nodes (15): sharp, esbuild, tree-sitter-c, tree-sitter-c-sharp, tree-sitter-cpp, tree-sitter-go, tree-sitter-java, tree-sitter-javascript (+7 more)

### Community 438 - "Understand Anything"
Cohesion: 0.13
Nodes (14): Agent Pipeline, Architecture, Conventions, Dashboard, Devin Integration, Gotchas, Key Commands, Prerequisites (+6 more)

### Community 439 - "Theme System Implementation Plan"
Cohesion: 0.13
Nodes (14): Dependency Graph, Task 10: Light theme CSS adjustments, Task 11: Remove @theme defaults from index.css, Task 12: Full build + visual verification, Task 1: Rename `gold` to `accent` in CSS variables and Tailwind classes, Task 2: Consolidate hardcoded RGBA values into CSS variables, Task 3: Create theme type definitions, Task 4: Create theme presets (+6 more)

### Community 440 - "Page Structure (scroll order)"
Cohesion: 0.13
Nodes (14): 1. Nav Bar, 2. Hero (full viewport), 3. Dashboard Showcase, 4. Feature Cards (3 columns), 5. Install CTA, 6. Footer, Colors (matching dashboard), Effects (+6 more)

### Community 441 - "test_extract_structure_outcomes.test.mjs"
Cohesion: 0.10
Nodes (18): getStringValue(), hasChildOfType(), traverse(), builtinExtractors, extractUseName(), lastSegment(), extractParams(), extractReturnType() (+10 more)

### Community 442 - "compilerOptions"
Cohesion: 0.13
Nodes (14): compilerOptions, declaration, declarationMap, esModuleInterop, forceConsistentCasingInFileNames, lib, module, moduleResolution (+6 more)

### Community 443 - "normalize-tour.mjs"
Cohesion: 0.13
Nodes (12): args, assembled, __dirname, graphPath, intermediateDir, nodeIds, normalized, pluginRoot (+4 more)

### Community 444 - "homepage/package.json"
Cohesion: 0.14
Nodes (13): astro, dependencies, astro, engines, node, name, scripts, astro (+5 more)

### Community 445 - "Understand Anything — Phase 2 (Intelligence) Implementation Plan"
Cohesion: 0.14
Nodes (13): Dependency Graph, Task 10: Integration Polish — Sample Data, Build Verification, README Update, Task 1: Zod Schema Validation for Graph Loading, Task 2: Enhanced Search Engine with Fuzzy Matching, Task 3: Dagre Auto-Layout for Graph View, Task 4: Staleness Detection + Incremental Updates, Task 5: Layer Auto-Detection, Task 6: Skill Package Scaffolding + `/understand-chat` Command (+5 more)

### Community 446 - "Homepage Implementation Plan"
Cohesion: 0.14
Nodes (13): Homepage Implementation Plan, Task 10: GitHub Actions Deployment Workflow, Task 11: Create Favicon, Task 12: Final Build Verification & README Update, Task 1: Scaffold Astro Project, Task 2: Self-Host Fonts & Base CSS, Task 3: Nav Bar Component, Task 4: Hero Section Component (+5 more)

### Community 447 - "platform-table-consistency.test.mjs"
Cohesion: 0.14
Nodes (7): __dirname, installPs1, installSh, ps1Rows, readme, repoRoot, shRows

### Community 448 - "test_merge_subdomain_graphs.py"
Cohesion: 0.34
Nodes (7): _edge(), _graph(), _load_module(), _node(), Any, TestCrossRunRecovery, TestStructuralEdgeDrops

### Community 449 - "figma-scan.mjs"
Cohesion: 0.15
Nodes (12): edges, fileKey, interDir, manifest, metaPath, nodes, refreshThumbnailsInPlace(), screens (+4 more)

### Community 450 - "PluginRegistry"
Cohesion: 0.17
Nodes (13): Automation, create_automation(), get_automation(), get_template_automations(), Save a new recorded automation (a "recipe" of browser steps) to the DB.      C, Fetch one automation by ID, but only if the caller is allowed to see it., List public template automations that any user can browse and clone.      Used, Update fields of an automation the caller owns.      Only the fields actually (+5 more)

### Community 451 - "compute-batches.mjs"
Cohesion: 0.27
Nodes (10): BASE_CONCEPT_PATTERNS, buildConceptPatterns(), buildLanguageLessonPrompt(), detectLanguageConcepts(), extractJson(), getLanguageDisplayName(), LanguageLessonResult, parseLanguageLessonResponse() (+2 more)

### Community 452 - "extract-structure-result.mjs"
Cohesion: 0.21
Nodes (11): Config, LogBatchCreate, LogEntryCreate, LogEntryResponse, LogQueryParams, BaseModel, Pydantic schemas for logging operations, Schema for creating a single log entry.          This payload represents a sin (+3 more)

### Community 453 - "required"
Cohesion: 0.22
Nodes (10): HITLMemory, create_hitl_memory(), _extract_domain_and_pattern(), get_hitl_memories(), Normalize url and extract hostname domain and pattern., Save a newly learned HITL recovery memory in the database., Retrieve learned HITL recovery memories matching exact url_pattern first,     f, Save a new HITL learned recovery memory.     Associates with current_user if au (+2 more)

### Community 454 - "Conversation-Language Auto-Detection for `/understand`"
Cohesion: 0.15
Nodes (12): Approach (chosen), Confirmation gate (only when `$DETECTED_LANG` ≠ `en`), Conversation-Language Auto-Detection for `/understand`, Detailed Design, Edge cases, Files Touched, Goal, Non-Goals (+4 more)

### Community 456 - "TreeSitterPlugin"
Cohesion: 0.22
Nodes (9): AutomationConfig, create_automation_config(), get_automation_config(), Save a user's personal config (variables + secrets) for an automation.      Ca, Fetch the caller's active config for a given automation.      Used by `GET /ex, Update a user's config: variables, secrets, or the active flag.      Only supp, update_automation_config(), ConfigCreate (+1 more)

### Community 457 - "failureSample"
Cohesion: 0.17
Nodes (12): batchIndex, message, $ref, failureSample, additionalProperties, properties, required, type (+4 more)

### Community 458 - "tree-sitter-swift-wasm/package.json"
Cohesion: 0.17
Nodes (11): LICENSE, .swift-grammar-pin, tree-sitter-swift.wasm, description, files, BUILD.md, license, main (+3 more)

### Community 459 - "properties"
Cohesion: 0.17
Nodes (12): $ref, stages, $ref, batching, imports, scan, structure, $ref (+4 more)

### Community 460 - ".understandignore Implementation Plan"
Cohesion: 0.17
Nodes (11): Agents & skills, Core package, File Structure, Task 1: Add `ignore` dependency, Task 2: Create IgnoreFilter module with tests (TDD), Task 3: Create IgnoreGenerator module with tests (TDD), Task 4: Export new modules from core, Task 5: Update project-scanner agent (+3 more)

### Community 461 - "index.astro"
Cohesion: 0.17
Nodes (11): ../components/CommunityVideo.astro, ../components/Features.astro, ../components/Footer.astro, configuredMotherSiteUrl, currentYear, ../components/Hero.astro, ../components/Install.astro, ../components/Nav.astro (+3 more)

### Community 462 - "understand-anything/package.json"
Cohesion: 0.17
Nodes (11): bugs, url, description, homepage, license, main, name, packageManager (+3 more)

### Community 463 - "TestIncrementalBatchExisting"
Cohesion: 0.17
Nodes (3): Path, The documented incremental baseline file must be merged, not dropped., TestIncrementalBatchExisting

### Community 464 - "Graph Reviewer"
Cohesion: 0.17
Nodes (11): Critical Constraints, Executing the Script, Graph Reviewer, Phase 1 — Validation Script, Phase 2 -- Review and Decision, Script Output Format, Script Requirements, Severity Classification (for the script to apply) (+3 more)

### Community 465 - "merge-knowledge-graph.py"
Cohesion: 0.33
Nodes (7): ai_bridge_websocket(), _extract_worker_ws_key(), Read worker authentication token from headers or query parameters., Persistent bidirectional WebSocket for remote worker registration, heartbeats,, Bidirectional WebSocket tunnel bridging remote workers over Cloud Run HTTPS/WSS, worker_websocket(), WebSocket

### Community 466 - "required"
Cohesion: 0.13
Nodes (19): StreamingResponse, get_automation(), get_execution_logs(), list_automations(), list_executions(), list_schedules_proxy(), _proxy_get(), List the caller's automations (dashboard card grid data source). (+11 more)

### Community 467 - "keywords"
Cohesion: 0.18
Nodes (11): claude-code, claude-plugin, code-onboarding, code-understanding, codebase-analysis, developer-tools, knowledge-graph, static-analysis (+3 more)

### Community 468 - "Understand Anything — Phase 3 (Learn Mode) Implementation Plan"
Cohesion: 0.18
Nodes (10): Dependency Graph, Task 1: Tour Generation Engine (Core), Task 2: LearnPanel Component + Tour Store State (Dashboard), Task 3: Tour Player — Graph Highlighting + Node Focus, Task 4: Contextual Node Explanation (Dashboard), Task 5: Language Lesson Prompt Builder (Core), Task 6: Enhanced Language Lesson Display (Dashboard), Task 7: Persona Mode System (Dashboard) (+2 more)

### Community 469 - "Understand Anything — Phase 4 (Advanced) Implementation Plan"
Cohesion: 0.18
Nodes (10): Dependency Graph, Task 1: /understand-diff Skill — PR/Diff Analysis, Task 2: /understand-explain Skill — Deep-Dive on Files, Task 3: /understand-onboard Skill — Onboarding Guide Generation, Task 4: Plugin Registry + Loader (Core), Task 5: Plugin Configuration + Discovery, Task 6: Embedding-Based Semantic Search (Core), Task 7: Embedding Search Dashboard Integration (+2 more)

### Community 470 - "Semantic Batching and Output Chunking Design"
Cohesion: 0.18
Nodes (9): Architecture, Failure modes & observability, Goals, Implementation order, Invariants, Non-goals, Observability invariant, Problem (+1 more)

### Community 471 - "Multi-Platform Skill Support — Simplified Design"
Cohesion: 0.18
Nodes (10): Change 1: Move Pipeline Agents Into Skill, Change 2: New Registered Agent — knowledge-graph-guide, Change 3: Platform Installation Files, Change 4: README Update, Context Cost, Design Principles, File Summary, Multi-Platform Skill Support — Simplified Design (+2 more)

### Community 472 - "CustomNode.tsx"
Cohesion: 0.22
Nodes (8): complexityColors, CustomFlowNode, CustomNode, CustomNodeComponent(), CustomNodeData, typeColors, typeTextColors, NodeTooltipProps

### Community 473 - "vite-staleness.test.ts"
Cohesion: 0.22
Nodes (5): TreeSitterPlugin, __dirname, main(), pluginRoot, require

### Community 474 - "Instructions"
Cohesion: 0.18
Nodes (10): How It Works, Instructions, Phase 0: Resolve `PROJECT_ROOT`, Phase 1: Detect Existing Graph, Phase 2: Lightweight Scan (Path 1), Phase 3: Derive from Existing Graph (Path 2), Phase 4: Domain Analysis, Phase 5: Validate and Save (+2 more)

### Community 475 - "tree-sitter-dart-wasm/package.json"
Cohesion: 0.20
Nodes (9): tree-sitter-dart.wasm, description, files, BUILD.md, license, main, name, type (+1 more)

### Community 476 - "Benchmark Unsupported-Outcome Semantics"
Cohesion: 0.20
Nodes (9): 1. Capability-aware use of the existing skipped path (selected), 2. Add explicit unsupported counters to a new schema version, 3. Exclude unsupported extensions during scanning, Approaches considered, Benchmark Unsupported-Outcome Semantics, Context, Publication, Selected behavior (+1 more)

### Community 477 - "What You Know"
Cohesion: 0.20
Nodes (9): Domain Graph Specifics, Edge Types (29 total in 7 categories), Graph Locations, Graph Structure, How to Help Users, Layers, Node Types (16 total: 5 code + 8 non-code + 3 domain), Tours (+1 more)

### Community 478 - "Project Scanner"
Cohesion: 0.20
Nodes (9): Critical Constraints, Phase 1 -- Discovery (bundled scan + LLM narrative), Phase 2 -- Description and Final Assembly, Project Scanner, Step A (LLM) -- Read manifests and README for narrative fields, Step B (bundled `scan-project.mjs`) -- File enumeration + language + category + lines, Step C -- Import Resolution (bundled `extract-import-map.mjs`), Task (+1 more)

### Community 479 - "Instructions"
Cohesion: 0.20
Nodes (9): Instructions, Notes, Phase 1: DETECT, Phase 2: SCAN (already done), Phase 3: ANALYZE, Phase 4: MERGE, Phase 5: SAVE, /understand-knowledge (+1 more)

### Community 480 - "merge-recover-imports.test.mjs"
Cohesion: 0.22
Nodes (5): __dirname, fileNode(), MERGE_SCRIPT, PYTHON, wholeFileNode()

### Community 481 - "Source-evidence audit after PR #683 review round 19"
Cohesion: 0.22
Nodes (8): Evidence is not completeness, Implementation following this audit, Replacement boundary, Reproduced structural defects, Source-evidence audit after PR #683 review round 19, Verification before another review request, What can be retained, What failed

### Community 482 - "Multi-Platform Simple Implementation Plan"
Cohesion: 0.22
Nodes (8): Multi-Platform Simple Implementation Plan, Task 1: Move pipeline agents into skills/understand/ as prompt templates, Task 2: Update SKILL.md dispatch references with context injection, Task 3: Create knowledge-graph-guide agent, Task 4: Move platform INSTALL.md files to repo root, Task 5: Add plugin descriptors, Task 6: Update README with corrected multi-platform URLs, Task 7: Verify everything works

### Community 483 - "Dashboard Robustness Implementation Plan"
Cohesion: 0.22
Nodes (8): Dashboard Robustness Implementation Plan, Task 1: Add GraphIssue type and sanitizeGraph (Tier 1), Task 2: Add auto-fix maps and autoFixGraph (Tier 2), Task 3: Rewrite validateGraph to be permissive (Tier 3 + 4), Task 4: Update existing tests for new permissive behavior, Task 5: Create WarningBanner dashboard component, Task 6: Wire WarningBanner into App.tsx, Task 7: Final verification

### Community 484 - "Task 6: C1b — Update file-analyzer to use batchImportData"
Cohesion: 0.22
Nodes (9): Step 1: Update the input JSON schema (Script Requirements, step 1), Step 2: Remove the imports extraction from "What the Script Must Extract", Step 3: Update the script output format to remove imports, Step 4: Update "Preparing the Script Input" section, Step 5: Update Step 3 (Create Edges) — Import edge creation rule, Step 6: Remove `allProjectFiles` references from Critical Constraints, Step 7: Verify, Step 8: Commit (+1 more)

### Community 485 - "Homepage Update Design — 2026-03-29"
Cohesion: 0.22
Nodes (8): 1. Features Section — Expand from 3 to 6 Cards, 2. Install Section, 3. Footer, Files to Modify, Goal, Homepage Update Design — 2026-03-29, Out of Scope, Scope

### Community 486 - "test_large_repo_report_schema.test.mjs"
Cohesion: 0.31
Nodes (8): __dirname, expectInvalid(), expectValid(), regularStage(), schema, schemaPath, validateReport, validReport()

### Community 487 - "test_compute_batches.test.mjs"
Cohesion: 0.22
Nodes (3): __dirname, FIXTURES, SCRIPT

### Community 488 - "test_prune_code_lessons.test.mjs"
Cohesion: 0.22
Nodes (6): __dirname, GRAPH, LESSONS, repoRoot, roots, SCRIPT

### Community 489 - "test_viewer.test.mjs"
Cohesion: 0.28
Nodes (6): fixtureGraph(), git(), REPO_ROOT, setupProject(), VIEWER_BIN, VIEWER_DIST

### Community 490 - "Article Analyzer Agent"
Cohesion: 0.22
Nodes (8): 1. Entities (people, tools, papers, organizations), 2. Claims (decisions, assertions, theses), 3. Implicit Relationships, Article Analyzer Agent, Input, Output Format, Rules, Task

### Community 491 - "Your Task"
Cohesion: 0.22
Nodes (8): Assemble Reviewer, Context, Step 1 — Sanity-check the "Fixed" section, Step 2 — Investigate the "Could not fix" section, Step 3 — Check for cross-batch edge gaps, Step 4 — Write results, Writing Results, Your Task

### Community 492 - "Domain Analyzer Agent"
Cohesion: 0.22
Nodes (8): Critical Constraints, Domain Analyzer Agent, Input, Output Schema, Rules, Task, Three-Level Hierarchy, Writing Results

### Community 493 - "core/package.json"
Cohesion: 0.22
Nodes (8): main, name, scripts, build, test, type, types, version

### Community 494 - "devDependencies"
Cohesion: 0.22
Nodes (9): devDependencies, @types/node, typescript, vitest, @vitest/coverage-v8, @types/node, typescript, vitest (+1 more)

### Community 495 - "staleness.test.ts"
Cohesion: 0.12
Nodes (13): _api_server_online(), FakeResponse, QA suite for the WebAI Dashboard Server (webai_dashboard).  Covers two layers:, generated_task.txt content generation for guided playback., Health endpoint always reports dashboard status plus dependency probes., Return True when a real API server answers on WEBAI_API_URL., Minimal stand-in for `requests.Response` used by monkeypatched stubs., TDVC suite for /api/schedules CRUD proxies and Orchestrator UI contracts. (+5 more)

### Community 496 - "homepage/tsconfig.json"
Cohesion: 0.25
Nodes (7): **/*, astro/tsconfigs/strict, .astro/types.d.ts, exclude, extends, include, dist

### Community 497 - "Large Repository Benchmark Report"
Cohesion: 0.25
Nodes (7): Environment, Integrity and reproducibility, Large Repository Benchmark Report, Run, Scale, Stages, Warnings

### Community 498 - "Conversation-Language Auto-Detection Implementation Plan"
Cohesion: 0.25
Nodes (7): Conversation-Language Auto-Detection Implementation Plan, File Structure, Self-Review, Task 1: Expand the language-resolution branch in SKILL.md, Task 2: Document first-run auto-detection in README, Task 3: Manual verification (no automated test hook exists), Task 4: Open the PR

### Community 499 - "bug_report.md"
Cohesion: 0.25
Nodes (7): Actual Behavior, Additional Context, Describe the Bug, Environment, Error Logs / Stack Trace, Expected Behavior, Steps to Reproduce

### Community 500 - "test_normalize_tour.test.mjs"
Cohesion: 0.25
Nodes (5): ASSEMBLED, __dirname, repoRoot, roots, SCRIPT

### Community 501 - "test_scan_project.test.mjs"
Cohesion: 0.29
Nodes (5): __dirname, _runScriptOutputDirs, SCRIPT, setupNFiles(), setupTree()

### Community 502 - "Auto-Update Knowledge Graph (Internal — Hook-Triggered)"
Cohesion: 0.25
Nodes (7): Auto-Update Knowledge Graph (Internal — Hook-Triggered), Error handling, Phase 0 — Pre-flight and deterministic preparation, Phase 1 — Targeted file analysis, Phase 2 — Merge, Phase 3 — Conditional architecture and tour, Phase 4 — Atomic save and baseline patch

### Community 504 - "/understand-figma"
Cohesion: 0.25
Nodes (7): Phase 0 — Pre-flight, Phase 1 — FETCH & PARSE (deterministic), Phase 2 — ANALYZE (LLM enrichment), Phase 3 — MERGE, Phase 4 — SAVE & LAUNCH, Prerequisites, /understand-figma

### Community 505 - "generate-ignore.mjs"
Cohesion: 0.25
Nodes (6): __dirname, outDir, outPath, pluginRoot, projectRoot, require

### Community 506 - "status"
Cohesion: 0.12
Nodes (10): TDVC suite for GCS export artifact persistence and dashboard download endpoint., TDVC suite for process log capture, live timeline, stop control, and media strea, TestExportPersistenceAndDownload, TestOrchestratorLiveTimelineStopAndMedia, PlaybackRun, State snapshot and live log buffer for a single spawned playback subprocess., Append a subprocess output line stamped with relative elapsed seconds., Elapsed wall-clock runtime in seconds. (+2 more)

### Community 507 - "Incremental symbol-loss validation contract"
Cohesion: 0.29
Nodes (6): Audit, Decision rules, Incremental symbol-loss validation contract, Interpretation limits, Scope and coverage implementation, Verification matrix

### Community 508 - "Task 9: Build and smoke test"
Cohesion: 0.29
Nodes (7): Step 1: Build the packages, Step 2: Find installed plugin version and copy to cache, Step 3: Smoke test on a small project (~20 files), Step 4: Smoke test on a larger project (~100+ files), Step 5: Test `--review` flag, Step 6: Final commit (if any fixes needed from smoke test), Task 9: Build and smoke test

### Community 509 - "Task 7: C1c + C2 — Update SKILL.md Phase 2 orchestration"
Cohesion: 0.29
Nodes (7): Step 1: Update Phase 1 to note importMap is now in scan-result.json, Step 2: Change batch size and concurrency in Phase 2, Step 3: Add batchImportData construction to the dispatch block, Step 4: Update incremental update path, Step 5: Verify all Phase 2 changes, Step 6: Commit, Task 7: C1c + C2 — Update SKILL.md Phase 2 orchestration

### Community 510 - "Component 1 — `compute-batches.mjs`"
Cohesion: 0.29
Nodes (7): Algorithm, `--changed-files` mode, Component 1 — `compute-batches.mjs`, Dependencies, Louvain implementation, Output schema (`batches.json`), Prototype-first implementation

### Community 511 - "scripts"
Cohesion: 0.29
Nodes (7): scripts, benchmark:large-repo, build, dev:dashboard, lint, prepare, test

### Community 512 - "Code Lesson Writer"
Cohesion: 0.29
Nodes (6): Code Lesson Writer, Critical Constraints, Detailed Lessons (the dispatch's detailed files list), Output Format, Task, Writing Results

### Community 514 - "scripts"
Cohesion: 0.29
Nodes (7): scripts, build, build:demo, dev, preview, test, test:watch

### Community 515 - "figma-merge.mjs"
Cohesion: 0.29
Nodes (5): analyses, interDir, manifest, outDir, result

### Community 516 - "Django Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for Django, Canonical File Roles, Django Framework Addendum, Django Project Structure, Edge Patterns to Look For, Notable Patterns to Capture in languageLesson

### Community 517 - "Express Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for Express, Canonical File Roles, Edge Patterns to Look For, Express Framework Addendum, Express Project Structure, Notable Patterns to Capture in languageLesson

### Community 518 - "FastAPI Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for FastAPI, Canonical File Roles, Edge Patterns to Look For, FastAPI Framework Addendum, FastAPI Project Structure, Notable Patterns to Capture in languageLesson

### Community 519 - "Flask Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for Flask, Canonical File Roles, Edge Patterns to Look For, Flask Framework Addendum, Flask Project Structure, Notable Patterns to Capture in languageLesson

### Community 520 - "Gin Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for Gin, Canonical File Roles, Edge Patterns to Look For, Gin (Go) Framework Addendum, Gin Project Structure, Notable Patterns to Capture in languageLesson

### Community 521 - "Next.js Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for Next.js, Canonical File Roles, Edge Patterns to Look For, Next.js Framework Addendum, Next.js Project Structure, Notable Patterns to Capture in languageLesson

### Community 522 - "Rails Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for Rails, Canonical File Roles, Edge Patterns to Look For, Notable Patterns to Capture in languageLesson, Rails Project Structure, Ruby on Rails Framework Addendum

### Community 523 - "React Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for React, Canonical File Roles, Edge Patterns to Look For, Notable Patterns to Capture in languageLesson, React Framework Addendum, React Project Structure

### Community 524 - "Spring Boot Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for Spring Boot, Canonical File Roles, Edge Patterns to Look For, Notable Patterns to Capture in languageLesson, Spring Boot Framework Addendum, Spring Boot Project Structure

### Community 525 - "Vue Project Structure"
Cohesion: 0.29
Nodes (6): Architectural Layers for Vue, Canonical File Roles, Edge Patterns to Look For, Notable Patterns to Capture in languageLesson, Vue Framework Addendum, Vue Project Structure

### Community 526 - "C++ Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): C++ Language Prompt Snippet, Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts

### Community 527 - "C# Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): C# Language Prompt Snippet, Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts

### Community 528 - "Go Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Go Language Prompt Snippet, Import Patterns, Key Concepts

### Community 529 - "Java Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Java Language Prompt Snippet, Key Concepts

### Community 530 - "JavaScript Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, JavaScript Language Prompt Snippet, Key Concepts

### Community 531 - "Kotlin Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts, Kotlin Language Prompt Snippet

### Community 532 - "PHP Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts, PHP Language Prompt Snippet

### Community 533 - "Python Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts, Python Language Prompt Snippet

### Community 534 - "Ruby Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts, Ruby Language Prompt Snippet

### Community 535 - "Rust Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts, Rust Language Prompt Snippet

### Community 536 - "Scala Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts, Scala Language Prompt Snippet

### Community 537 - "Swift Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts, Swift Language Prompt Snippet

### Community 538 - "TypeScript Language Prompt Snippet"
Cohesion: 0.29
Nodes (6): Common Frameworks, Example Language Notes, File Patterns, Import Patterns, Key Concepts, TypeScript Language Prompt Snippet

### Community 539 - "D"
Cohesion: 0.50
Nodes (4): get_version(), _load_meta(), Any, Metadata definitions for the WebAI Playwright Client.  Maintains versioning, aut

### Community 540 - "Code of Conduct"
Cohesion: 0.33
Nodes (5): Code of Conduct, In short, Reporting, Scope, What's not OK

### Community 541 - "Task 5: C1a — Extend scanner to pre-resolve imports"
Cohesion: 0.33
Nodes (6): Step 1: Add Step 8 to the scanner script requirements, Step 2: Update the scanner script output format, Step 3: Update the final assembly section to preserve importMap, Step 4: Verify, Step 5: Commit, Task 5: C1a — Extend scanner to pre-resolve imports

### Community 542 - "Task 3: C4b — Slim Phase 5 (tour builder) payload"
Cohesion: 0.33
Nodes (6): Step 1: Locate the Phase 5 dispatch prompt in SKILL.md, Step 2: Replace all three payload sections, Step 3: Update tour-builder-prompt.md input schema, Step 4: Verify, Step 5: Commit, Task 3: C4b — Slim Phase 5 (tour builder) payload

### Community 543 - "Out of scope (tracked for follow-up)"
Cohesion: 0.33
Nodes (6): Adaptive thresholds, Cross-batch edge audit, Multi-language monorepo handling, neighborMap LLM summaries, Out of scope (tracked for follow-up), Tree-sitter deduplication

### Community 544 - "feature_request.md"
Cohesion: 0.33
Nodes (5): Additional Context, Alternatives Considered, Problem Statement, Proposed Solution, Use Case

### Community 545 - "Reporting security issues"
Cohesion: 0.33
Nodes (5): How to report, Reporting security issues, Scope, What to expect, What to include

### Community 546 - "post-tool-use-auto-update.test.mjs"
Cohesion: 0.33
Nodes (4): __dirname, hooksConfig, hookScript, repoRoot

### Community 547 - "session-start-stale-check.test.mjs"
Cohesion: 0.40
Nodes (5): __dirname, git(), hookScript, repoRoot, runHook()

### Community 548 - "changed-files.test.mjs"
Cohesion: 0.60
Nodes (5): commit(), git(), makeRepo(), repos, write()

### Community 550 - "Design Analyzer Agent"
Cohesion: 0.33
Nodes (5): Design Analyzer Agent, Input, Output Format, Rules, Task

### Community 551 - "benchmark-layout.mjs"
Cohesion: 0.53
Nodes (5): applyElkLayout(), bench(), elk, fillDims(), makeGraph()

### Community 552 - "tree-sitter-dart WASM (vendored)"
Cohesion: 0.33
Nodes (5): How to rebuild, Provenance, tree-sitter-dart WASM (vendored), When to remove this package, Why vendored

### Community 553 - "tree-sitter-swift WASM (vendored)"
Cohesion: 0.33
Nodes (5): How to rebuild, Provenance, tree-sitter-swift WASM (vendored), When to remove this package, Why vendored

### Community 554 - "build.mjs"
Cohesion: 0.33
Nodes (5): coreStaleness, dashboardDist, here, viewerDist, viewerServerDist

### Community 555 - "CSS Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): CSS Language Prompt Snippet, Edge Patterns, Key Concepts, Notable File Patterns, Summary Style

### Community 556 - "Dockerfile Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Dockerfile Language Prompt Snippet, Edge Patterns, Key Concepts, Notable File Patterns, Summary Style

### Community 557 - "GraphQL Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Edge Patterns, GraphQL Language Prompt Snippet, Key Concepts, Notable File Patterns, Summary Style

### Community 558 - "HTML Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Edge Patterns, HTML Language Prompt Snippet, Key Concepts, Notable File Patterns, Summary Style

### Community 559 - "json.md"
Cohesion: 0.40
Nodes (5): Edge Patterns, JSON Language Prompt Snippet, Key Concepts, Notable File Patterns, Summary Style

### Community 560 - "Markdown Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Edge Patterns, Key Concepts, Markdown Language Prompt Snippet, Notable File Patterns, Summary Style

### Community 561 - "Protobuf Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Edge Patterns, Key Concepts, Notable File Patterns, Protobuf Language Prompt Snippet, Summary Style

### Community 562 - "Shell Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Edge Patterns, Key Concepts, Notable File Patterns, Shell Language Prompt Snippet, Summary Style

### Community 563 - "SQL Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Edge Patterns, Key Concepts, Notable File Patterns, SQL Language Prompt Snippet, Summary Style

### Community 564 - "Terraform Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Edge Patterns, Key Concepts, Notable File Patterns, Summary Style, Terraform Language Prompt Snippet

### Community 565 - "YAML Language Prompt Snippet"
Cohesion: 0.33
Nodes (5): Edge Patterns, Key Concepts, Notable File Patterns, Summary Style, YAML Language Prompt Snippet

### Community 566 - "English Output Guidelines"
Cohesion: 0.33
Nodes (5): English Output Guidelines, Layer Names, Summary Style, Tag Conventions, Technical Terms

### Community 567 - "日本語出力ガイドライン (Japanese)"
Cohesion: 0.33
Nodes (5): サマリーのスタイル, タグの命名規則, レイヤー名, 技術用語, 日本語出力ガイドライン (Japanese)

### Community 568 - "한국어 출력 가이드라인 (Korean)"
Cohesion: 0.33
Nodes (5): 기술 용어, 레이어 이름, 요약 스타일, 태그 명명 규칙, 한국어 출력 가이드라인 (Korean)

### Community 569 - "Руководство по выводу на русском языке (Russian)"
Cohesion: 0.33
Nodes (5): Имена слоёв, Руководство по выводу на русском языке (Russian), Соглашения по тегам, Стиль резюме, Технические термины

### Community 570 - "Hướng dẫn xuất nội dung tiếng Việt (Vietnamese)"
Cohesion: 0.33
Nodes (5): Hướng dẫn xuất nội dung tiếng Việt (Vietnamese), Phong cách tóm tắt, Quy ước đặt thẻ, Thuật ngữ kỹ thuật, Tên tầng

### Community 571 - "中文输出指南 (Chinese Simplified)"
Cohesion: 0.33
Nodes (5): 中文输出指南 (Chinese Simplified), 层级名称, 技术术语, 摘要风格, 标签约定

### Community 572 - "繁體中文輸出指南 (Chinese Traditional)"
Cohesion: 0.33
Nodes (5): 層級名稱, 技術術語, 摘要風格, 標籤約定, 繁體中文輸出指南 (Chinese Traditional)

### Community 573 - "context-builder.test.ts"
Cohesion: 0.15
Nodes (7): Any, TDVC suite for persisted run logs, sibling cwd exports, start_url trim, and outp, TDVC suite for Playwright video/screenshot recording & retention pruning., TDVC suite verifying Cloud Run WebSocket/LLM host resolution and failure exit co, TestCloudRunExecutionFixes, TestOrchestratorJobRecording, TestRunLogsPersistenceAndSiblingExports

### Community 574 - "TestAuthEnforcement"
Cohesion: 0.50
Nodes (4): Context, Decision 28: Stateless Artifact `StorageAdapter` (GCS + Local) & Unified `VisionLLMRouter`, Decision, Impact

### Community 575 - "structureCoverage"
Cohesion: 0.40
Nodes (5): structureCoverage, const, maximum, minimum, type

### Community 576 - "Task 2: C4a — Slim Phase 4 (architecture) node payload"
Cohesion: 0.40
Nodes (5): Step 1: Locate the Phase 4 dispatch prompt in SKILL.md, Step 2: Update the file node format, Step 3: Verify, Step 4: Commit, Task 2: C4a — Slim Phase 4 (architecture) node payload

### Community 577 - "Task 1: C5 — Gate graph-reviewer behind `--review` flag"
Cohesion: 0.40
Nodes (5): Step 1: Open SKILL.md and locate Phase 6, Step 2: Replace Phase 6 steps 3–6 with conditional reviewer logic, Step 3: Verify the edit, Step 4: Commit, Task 1: C5 — Gate graph-reviewer behind `--review` flag

### Community 578 - "Task 8: Version bump"
Cohesion: 0.40
Nodes (5): Step 1: Read current version, Step 2: Bump patch version in all four files, Step 3: Verify all four files match, Step 4: Commit, Task 8: Version bump

### Community 579 - "Task 4: C3 — Remove language/framework addendums from file-analyzer batches"
Cohesion: 0.40
Nodes (5): Step 1: Update the "Build the combined prompt template" block in SKILL.md Phase 2, Step 2: Add Language and Framework Quick Reference to file-analyzer-prompt.md, Step 3: Verify, Step 4: Commit, Task 4: C3 — Remove language/framework addendums from file-analyzer batches

### Community 580 - "Homepage Feature Update Implementation Plan"
Cohesion: 0.40
Nodes (4): Homepage Feature Update Implementation Plan, Task 1: Update Features.astro — Replace 3 Cards with 6, Task 2: Update Install.astro — Multi-Platform Note, Task 3: Update Footer.astro — Tagline

### Community 581 - "Component 2 — `skills/understand/SKILL.md` changes"
Cohesion: 0.40
Nodes (5): Add — Phase 1.5 section (after Phase 1), Component 2 — `skills/understand/SKILL.md` changes, Line budget, Replace — Incremental update path (current SKILL.md:355-366), Replace — Phase 2 ANALYZE section (current SKILL.md:280-332)

### Community 582 - "Testing"
Cohesion: 0.40
Nodes (5): Integration — PR acceptance gate (manual), Not tested, Testing, Unit tests — `compute-batches.mjs`, Unit tests — `merge-batch-graphs.py`

### Community 583 - "PULL_REQUEST_TEMPLATE.md"
Cohesion: 0.40
Nodes (4): How I tested this, Linked issue(s), Summary, Versioning

### Community 585 - "test_incremental_skill_contract.test.mjs"
Cohesion: 0.40
Nodes (4): analyzer, __dirname, hook, skill

### Community 586 - "test_skill_graph_freshness.test.mjs"
Cohesion: 0.40
Nodes (4): __dirname, graphConsumerSkills, repoRoot, requiredFreshnessInstructions

### Community 587 - "Container Namer"
Cohesion: 0.40
Nodes (4): Container Namer, Output, Rules, Task

### Community 588 - "post-tool-use-auto-update.mjs"
Cohesion: 0.70
Nodes (4): autoUpdateEnabled(), findDataDir(), main(), readStdin()

### Community 589 - "dashboard/package.json"
Cohesion: 0.40
Nodes (4): name, private, type, version

### Community 590 - "benchmark-aggregations.mjs"
Cohesion: 0.70
Nodes (4): aggregateAfter(), aggregateBefore(), bench(), makeGraph()

### Community 591 - "/understand-chat"
Cohesion: 0.40
Nodes (4): Graph Structure Reference, How to Read Efficiently, Instructions, /understand-chat

### Community 592 - "/understand-diff"
Cohesion: 0.40
Nodes (4): Graph Structure Reference, How to Read Efficiently, Instructions, /understand-diff

### Community 593 - "/understand-explain"
Cohesion: 0.40
Nodes (4): Graph Structure Reference, How to Read Efficiently, Instructions, /understand-explain

### Community 594 - "/understand-onboard"
Cohesion: 0.40
Nodes (4): Graph Structure Reference, How to Read Efficiently, Instructions, /understand-onboard

### Community 595 - "worktree-redirect.test.mjs"
Cohesion: 0.50
Nodes (3): bashProbe, expectSamePath(), toNativePath()

### Community 596 - "Benchmark Unsupported Outcomes Implementation Plan"
Cohesion: 0.50
Nodes (3): Benchmark Unsupported Outcomes Implementation Plan, Global Constraints, Task 1: Classify unsupported capabilities without false failures

### Community 597 - "Component 3 — `agents/file-analyzer.md` changes"
Cohesion: 0.50
Nodes (4): Add — Cross-batch context section, Component 3 — `agents/file-analyzer.md` changes, Replace — Writing Results section (current file-analyzer.md:467-475), Threshold rationale

### Community 598 - "Component 4 — `merge-batch-graphs.py` (verify-only)"
Cohesion: 0.50
Nodes (4): Add — Missing-part warning, Add — Multi-part awareness in stderr report, Component 4 — `merge-batch-graphs.py` (verify-only), Confirmed compatibility

### Community 599 - "Understand Anything Homepage"
Cohesion: 0.50
Nodes (3): Commands, Project Structure, Understand Anything Homepage

### Community 601 - "understand-anything-viewer"
Cohesion: 0.50
Nodes (3): Building the tarball (maintainers), understand-anything-viewer, Usage

### Community 602 - "/understand-dashboard"
Cohesion: 0.50
Nodes (3): Instructions, Notes, /understand-dashboard

### Community 603 - "onboard-builder.ts"
Cohesion: 0.50
Nodes (4): Context, Decision 32: UiPath-Style Distributed Control Plane & Remote Worker Agent Architecture, Decision, Impact

### Community 604 - "duplicateBatchFiles"
Cohesion: 0.67
Nodes (3): const, $ref, duplicateBatchFiles

### Community 605 - "duplicateStructurePaths"
Cohesion: 0.22
Nodes (9): const, $ref, $ref, properties, duplicateStructurePaths, filesSkipped, structureFailures, const (+1 more)

### Community 606 - "malformedStructureBatches"
Cohesion: 0.67
Nodes (3): const, $ref, malformedStructureBatches

### Community 607 - "missingBatchFiles"
Cohesion: 0.67
Nodes (3): const, $ref, missingBatchFiles

### Community 608 - "unexpectedBatchFiles"
Cohesion: 0.67
Nodes (3): unexpectedBatchFiles, const, $ref

### Community 610 - "repository"
Cohesion: 0.67
Nodes (3): repository, type, url

### Community 639 - "Decision 33: Non-Interactive Runner Guard & `task-complete` Extracted Artifact Propagation"
Cohesion: 0.50
Nodes (4): Context, Decision 33: Non-Interactive Runner Guard & `task-complete` Extracted Artifact Propagation, Decision, Impact

### Community 640 - "Decision 34: WebSocket Keepalive Hardening, Graceful `/ws/ai-bridge` Close & `_target_locator` Await Fix"
Cohesion: 0.50
Nodes (4): Context, Decision 34: WebSocket Keepalive Hardening, Graceful `/ws/ai-bridge` Close & `_target_locator` Await Fix, Decision, Impact

### Community 642 - "callGraphFailures"
Cohesion: 0.67
Nodes (3): const, $ref, callGraphFailures

### Community 643 - "integrity"
Cohesion: 0.67
Nodes (3): integrity, additionalProperties, type

### Community 644 - "failedBatches"
Cohesion: 0.67
Nodes (3): const, $ref, failedBatches

### Community 645 - "missingImportTargets"
Cohesion: 0.67
Nodes (3): const, $ref, missingImportTargets

### Community 646 - "missingStructurePaths"
Cohesion: 0.67
Nodes (3): const, $ref, missingStructurePaths

### Community 649 - "Animation"
Cohesion: 0.15
Nodes (14): adoptValue(), ajaxConvert(), ajaxHandleResponses(), Animation(), camelCase(), createFxNow(), createTween(), defaultPrefilter() (+6 more)

### Community 650 - "test_cdp_fixes.py"
Cohesion: 0.15
Nodes (13): Test suite for verifying CDP and Playwright Actions fixes, Test that cdp.get_dom_snapshot works correctly, Test that playwright_actions.get_snapshot works correctly, Test that cdp.get_interactive_elements works correctly, Test that playwright_actions.get_dom_snapshot works correctly, test_cdp_get_dom_snapshot(), test_cdp_get_interactive_elements(), test_playwright_actions_get_dom_snapshot() (+5 more)

### Community 651 - "required"
Cohesion: 0.15
Nodes (13): callGraph, classes, definitions, endpoints, exports, functions, resources, services (+5 more)

### Community 652 - "domManip"
Cohesion: 0.20
Nodes (12): buildFragment(), buildParams(), cloneCopyEvent(), disableScript(), DOMEval(), domManip(), getAll(), isArrayLike() (+4 more)

### Community 653 - "re"
Cohesion: 0.38
Nodes (12): c(), F(), I(), ne(), o(), Q(), re(), te() (+4 more)

### Community 654 - "merge-knowledge-graph.py"
Cohesion: 0.30
Nodes (11): _find_markdown_case_insensitive(), main(), merge(), normalize_edge_type(), normalize_entity_name(), normalize_node_type(), Path, Normalize entity names for deduplication. (+3 more)

### Community 655 - ".json"
Cohesion: 0.20
Nodes (4): End-to-end proxy chain against a real API server (no browser launched)., Import endpoint rejects malformed uploads before touching the API server., TestImportValidation, TestLiveApiServer

### Community 656 - "LiveScreencast"
Cohesion: 0.20
Nodes (7): LiveScreencast, Any, Path, Manages an active CDP `Page.startScreencast` session for one page., Write latest screencast JPEG atomically and acknowledge CDP frame., Attach CDP session and start JPEG screencasting (best-effort)., Stop CDP screencasting and remove temporary live JPEG artifacts.

### Community 657 - "validateIncrementalSymbols"
Cohesion: 0.51
Nodes (9): main(), atomicWriteJson(), getCore(), getIntermediateDir(), git(), loadSymbolContext(), normalizePath(), readJson() (+1 more)

### Community 658 - ".spawn"
Cohesion: 0.22
Nodes (6): Any, Path, Configure artifact directory and optional storage getter for persisted run logs., Scan local recordings/ and optional GCS bucket for existing ``run_<id>``, Reserve a unique monotonically increasing run_id for local or remote runs., Spawn a playback subprocess with live stdout/stderr streaming and watcher.

### Community 659 - "download_run_export"
Cohesion: 0.22
Nodes (9): Response, download_run_export(), get_run_live(), get_run_media(), Locate verified export artifact metadata from run output JSON or probe existing, Return live elapsed status, timestamped logs, media availability, export metadat, Download an exported run artifact (`.xlsx`, `.csv`, `.docx`, `.txt`) from local, Serve run video (`video/webm`) or failure screenshot (`image/png`) with Range su (+1 more)

### Community 661 - "synthesize_automation_skill"
Cohesion: 0.32
Nodes (7): Tests for decoupled skill synthesis execution.  Validates that: 1. dash_synthesi, Verify that synthesize_automation_skill spawns dash_synthesize.py with the corre, Verify that CalledProcessError from subprocess.run is mapped to HTTPException(50, test_synthesize_endpoint_handles_called_process_error(), test_synthesize_endpoint_spawns_subprocess(), Synthesize an AI Skill recipe from database automation steps.      Spawns `das, synthesize_automation_skill()

### Community 662 - "nodeName"
Cohesion: 0.29
Nodes (7): boxModelAdjustment(), createButtonPseudo(), createInputPseudo(), curCSS(), getWidthOrHeight(), manipulationTarget(), nodeName()

### Community 663 - "status"
Cohesion: 0.29
Nodes (7): degraded, failed, ok, status, status, enum, $ref

### Community 665 - "_hydrate_persisted_runs"
Cohesion: 0.40
Nodes (6): _extract_run_summary(), _hydrate_persisted_runs(), list_runs(), Derive a concise human-readable task summary from run output metadata., Load persisted run metadata from local recordings/ and GCS for restart resilienc, List live + persisted runs (merged local/GCS), sorted descending by run_id.

### Community 666 - "Previous Session (2026-09-09)"
Cohesion: 0.40
Nodes (5): Client & Server Multi-Locator Priority Unification (13 Strategies) ✅, Phase 12: JS Telemetry Injector (Shield 1: Smart Filtering & Shield 2: Mutation Verification) ✅, Phase 13: Dynamic Popup & Delayed DOM Re-hydration (Rule 7 TDVC) ✅, Phase 14: Audio Transcription VAD & Anti-Hallucination Upgrade (Rule 7 TDVC) ✅, Previous Session (2026-09-09)

### Community 667 - "test_dynamic_popup_handling.py"
Cohesion: 0.40
Nodes (4): TDVC Assertion:     Assert that when Playwright throws a TimeoutError during com, Mock an AI server loop where an injected Playwright TimeoutError is simulated, test_client_handles_playwright_timeout(), test_server_dynamic_popup_retry_on_timeout()

### Community 668 - "_SlidingWindowRateLimiter"
Cohesion: 0.40
Nodes (3): Lightweight in-memory sliding-window rate limiter keyed by (bucket, client_ip)., Clear all tracked rate-limit buckets (used by automated tests)., _SlidingWindowRateLimiter

### Community 669 - "Decision 17: Action Deduplication Circuit Breaker & Proactive HITL Escalation"
Cohesion: 0.50
Nodes (4): Context, Decision 17: Action Deduplication Circuit Breaker & Proactive HITL Escalation, Decision, Impact

### Community 670 - "Decision 24: Simultaneous Voice + Multi-Action HITL Recording, MSSQL HITL Learned Memory Store & Voice+DOM Self-Healing"
Cohesion: 0.50
Nodes (4): Context, Decision 24: Simultaneous Voice + Multi-Action HITL Recording, MSSQL HITL Learned Memory Store & Voice+DOM Self-Healing, Decision, Impact

### Community 672 - "Decision 35: Export Metadata Reconciliation & Null `execution_id` Finalization UX"
Cohesion: 0.67
Nodes (3): Context, Decision 35: Export Metadata Reconciliation & Null `execution_id` Finalization UX, Decision

### Community 673 - "Decision 36: Remote Worker Recording Policy & Missing-Video Diagnostics"
Cohesion: 0.67
Nodes (3): Context, Decision 36: Remote Worker Recording Policy & Missing-Video Diagnostics, Decision

### Community 675 - "TaskComplete"
Cohesion: 0.67
Nodes (3): Exception, Exception or signal representing autonomous task completion., TaskComplete

## Knowledge Gaps
- **2734 isolated node(s):** `Current Session (2026-12-23)`, `Previous Session (2026-12-21)`, `Previous Session (2026-12-20)`, `Previous Session (2026-12-09)`, `Previous Session (2026-12-08)` (+2729 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **73 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `TreeSitterNode` connect `test_skill_synthesis_auto_save.py` to `websocket_client.py`, `GoExtractor`, `FakeKeyboard`, `findChild`, `kotlin-extractor.ts`, `encryption.py`, `findChildren`, `JavaExtractor`, `StructuralAnalysis`, `scala-extractor.ts`, `test_extract_structure_outcomes.test.mjs`, `TreeSitterNode`?**
  _High betweenness centrality (0.007) - this node is a cross-community bridge._
- **Why does `StructuralAnalysis` connect `StructuralAnalysis` to `ProtobufParser`, `websocket_client.py`, `graph-freshness.integration.test.ts`, `GoExtractor`, `GraphBuilder`, `FakeKeyboard`, `findChild`, `test_extract_structure_outcomes.test.mjs`, `vite-staleness.test.ts`, `kotlin-extractor.ts`, `TestAuthEnforcement`, `encryption.py`, `test_skill_synthesis_auto_save.py`, `JavaExtractor`, `findChildren`, `scala-extractor.ts`, `TestAuthEnforcement`, `TreeSitterNode`?**
  _High betweenness centrality (0.007) - this node is a cross-community bridge._
- **Why does `buildCurrentFingerprints()` connect `prepare-incremental.mjs` to `TestAuthEnforcement`, `vite-staleness.test.ts`?**
  _High betweenness centrality (0.007) - this node is a cross-community bridge._
- **What connects `Current Session (2026-12-23)`, `Previous Session (2026-12-21)`, `Previous Session (2026-12-20)` to the rest of the system?**
  _2734 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Recent Work Completed` be split into smaller, more focused modules?**
  _Cohesion score 0.09523809523809523 - nodes in this community are weakly interconnected._
- **Should `Active Context — WebAI Platform` be split into smaller, more focused modules?**
  _Cohesion score 0.1111111111111111 - nodes in this community are weakly interconnected._
- **Should `Open Questions / Decisions Pending` be split into smaller, more focused modules?**
  _Cohesion score 0.07729468599033816 - nodes in this community are weakly interconnected._