# Decision Log — WebAI Platform

> **Records important architectural choices, technical decisions, and alternative approaches that were considered.**

## Decision 52: Wave 3 Playwright MCP & Chrome DevTools Practical Parity Fleet

**Date:** 2027-01-03
**Status:** Implemented ✅

### Context
Following Waves 1–2 (Decisions 50–51), several practical parity gaps remained in `missing features.docx`: end-to-end `WEBAI_BROWSER` multi-browser engine selection in default runners, terminal/API inspection of Playwright `trace.zip` archives plus interactive video chapter markers, offline V8 `.heapsnapshot` summarization and before/after leak diffing, and an optional wrapper around headless Lighthouse CLI audits—while excluding Chrome/Edge `--extension` relay, Chrome 144+ `--autoConnect`, external CrUX APIs, and `browser_run_code_unsafe`.

### Decision
Implemented four Wave 3 tracks via strict Red → Green TDVC in isolated modules (Rule 9) and integrated them sequentially:
1. **Multi-Browser Runner Wiring (`webai_playwright_python/run_autonomous.py`, `webai_playwright_python/run_from_task_txt_guided.py`):** Added `_resolve_engine_with_cdp_guard()` and `launch_configured_browser()` consuming `device_emulation.resolve_browser_engine(os.getenv("WEBAI_BROWSER", "chromium"))` (`chromium`/`firefox`/`webkit`/`msedge`), rejecting live CDP attach (`WEBAI_CDP_ENDPOINT`) when a non-Chromium engine is selected while leaving default Chromium behavior unchanged.
2. **Trace Zip Inspector & Video Chapter Markers (`webai_playwright_python/webai_playwright/trace_inspector.py`):** Pure-stdlib `inspect_trace_zip` (path-contained, zip-bomb `max_bytes`-bounded extraction of actions, console/page/action errors, network events, durations), `record_video_chapter` / `get_video_chapters` on `page._webai_video_chapters`, and CLI entrypoint (`python -m webai_playwright.trace_inspector`).
3. **Offline V8 Heap Snapshot Analyzer (`webai_playwright_python/webai_playwright/heap_analyzer.py`):** Zero-dependency `summarize_heap_snapshot` and `diff_heap_snapshots` computing `delta_bytes`, `delta_nodes`, `top_growth`, `top_shrunk`, and `likely_leaks` under strict path containment, `max_bytes` caps, and Decision 45 fail-closed `privacy_blocked=True`.
4. **Graceful Optional Lighthouse CLI Wrapper (`webai_playwright_python/webai_playwright/lighthouse_audit.py`):** Async `run_lighthouse_audit` validating HTTP(S) URLs, `VALID_CATEGORIES`, and `timeout_sec`, degrading cleanly (`ok=False, available=False`) when `lighthouse` CLI is not installed on PATH, enforcing Decision 45 `privacy_blocked=True`, and normalizing 0–100 category scores + top failing audits.
5. **Sequential Integration & Test Bench Parity (`ai.py`, `local_webai_server_guided.py`, `test_bench_site/e2e_verify.py`, `test_bench_site/README.md`):** Lazy-imported camelCase/snake_case handlers for `inspectTraceZip`, `recordVideoChapter`, `summarizeHeapSnapshot`, `diffHeapSnapshots`, and `runLighthouseAudit` in `ai._dispatch_command` (enforcing `_is_private_task_active` across trace/heap/Lighthouse); added `ALLOWED_ACTIONS` 39–41 and Freeform `exec_action` Decision 45 privacy pre-gates in `local_webai_server_guided.py` (leaving Guided Mode & 13-tier `LOCATOR_PRIORITY` untouched); added `test_wave3_parity_e2e` exercising real Chromium `launch_configured_browser`, `trace.zip`, video chapters, live V8 `.heapsnapshot` capture & diff, Lighthouse graceful/privacy behavior, and runner CDP guards.

### Alternatives Considered
1. **Bundle Node.js / `lighthouse` npm dependencies or native V8 heap parsers into Python requirements** — Rejected: Rule 5 forbids unrequested installs and Rule 9 favors zero-dependency stdlib analyzers plus graceful optional subprocess wrappers.
2. **Allow CDP attach with Firefox/WebKit or permit trace/heap/Lighthouse diagnostics in `private_task` runs** — Rejected: non-Chromium engines lack Chromium CDP endpoints, and Decision 45 requires fail-closed blocking on trace/heap/Lighthouse inspection during authenticated/private flows.

### Impact
- **Positive:** Completes Wave 3 practical parity with zero added runtime dependencies (`396 passed, 1 skipped, 0 failed` across Wave 3 TDVC, server/Wave 1–2/client regressions, and `test_bench_site/e2e_verify.py`).
- **Invariants preserved:** Guided Mode zero-LLM invariant, all 13 tiers of `LOCATOR_PRIORITY`, Decision 45 privacy gates, Decision 46 network defaults, Rule 12 website-agnostic core modules (`RULE12_HITS: []`), and permanent exclusion of `browser_run_code_unsafe`.

## Decision 51: Wave 2 Playwright MCP & Chrome DevTools Parity Fleet

**Date:** 2027-01-02
**Status:** Implemented ✅

### Context
Following Wave 1 (Decision 50), Wave 2 closes the remaining in-scope Playwright MCP and Chrome DevTools parity items from `missing features.docx`—multi-language test codegen export, CDP performance tracing & Web Vitals insights, opt-in heap memory debugging, and `--slim` MCP / Planner-Generator-Healer role prompts—while excluding external-infra items (`--extension` relay, Chrome 144+ `--autoConnect`, external CrUX API, Node.js `lighthouse_audit` CLI) and permanently excluding `browser_run_code_unsafe`.

### Decision
Implemented four isolated Rule 9 modules and wired them sequentially into `ai.py`, `webai_mcp_server.py`, and Freeform `local_webai_server_guided.py`:
1. **Multi-Language Codegen Exporter (`webai_playwright_python/webai_playwright/codegen_exporter.py`):** `export_codegen` and CLI `main` emit Playwright tests in `python`, `typescript`, `java`, and `csharp` from `recorded_steps.json` or `skills/*.json`, ranking locators strictly via `LOCATOR_PRIORITY` (`test-id` → `xpath`), escaping strings safely, and validating output paths against traversal.
2. **Performance Tracer & Web Vitals Insights (`webai_playwright_python/webai_playwright/perf_tracer.py`):** `start_perf_trace`, `stop_perf_trace`, and `analyze_perf_insights` use CDP `Performance.enable` / `Performance.getMetrics` plus browser `performance.getEntriesByType(...)` for TTFB, FCP, LCP, CLS, DOMContentLoaded, and Load, failing closed with `privacy_blocked=True` under Decision 45 and degrading gracefully on non-Chromium engines/mocks.
3. **Opt-In Memory Debugger (`webai_playwright_python/webai_playwright/memory_debugger.py`):** `get_heap_usage` and `take_heap_snapshot` via CDP `Runtime.getHeapUsage` / `HeapProfiler.takeHeapSnapshot`, gated behind `memory_debug_enabled` (default OFF; explicit `allow_memory_debug=False` always overrides `WEBAI_ALLOW_MEMORY_DEBUG`), Decision 45 `privacy_blocked=True`, `max_bytes` chunk streaming cap, and path-contained artifact export.
4. **Slim MCP Manifest & Role Prompts (`webai_playwright_python/webai_playwright/agent_roles.py`):** `get_slim_tool_manifest` (3-tool `navigate`, `act`, `snapshot` schemas) and `build_planner_prompt` / `build_generator_prompt` / `build_healer_prompt` grounded in `LOCATOR_PRIORITY` and `test_assertions` contracts.
5. **Sequential Integration & Test Bench Parity (`ai.py`, `webai_mcp_server.py`, `local_webai_server_guided.py`, `test_bench_site/e2e_verify.py`):** Wired 6 lazy-imported command pairs in `ai._dispatch_command`, added opt-in `slim=False` / `WEBAI_MCP_SLIM` / `--slim` to `webai_mcp_server.py` (preserving the default 3-tool orchestrator wrapper), added Freeform `ALLOWED_ACTIONS` exemplars 36–38 & privacy/memory gates in `local_webai_server_guided.py` (leaving Guided Mode & `LOCATOR_PRIORITY` untouched), and added `test_wave2_parity_e2e` to `test_bench_site/e2e_verify.py`.

### Alternatives Considered
1. **Replace the default 3-tool `webai_mcp_server.py` surface with slim tools** — Rejected: breaks existing orchestrator MCP clients and `test_webai_mcp_server.py`; keeping `slim=False` default preserves full backward compatibility.
2. **Leave CDP heap snapshots ungated** — Rejected: V8 heap snapshots can contain sensitive in-memory tokens/DOM data and large dumps; gating on `allow_memory_debug` (default OFF) plus Decision 45 `private_task` + `max_bytes` bounds risk.

### Impact
- **Positive:** Completes Wave 2 parity with zero new dependencies (`400 passed, 1 skipped, 0 failed` across Wave 2 TDVC, server/Wave 1/client regressions, and `test_bench_site/e2e_verify.py`).
- **Invariants preserved:** Guided Mode zero-LLM invariant, 13-tier `LOCATOR_PRIORITY`, Decision 45 privacy gates, Decision 46 network defaults, Rule 12 website-agnostic core modules, and exclusion of `browser_run_code_unsafe`.

## Decision 50: Wave 1 Playwright MCP & Chrome DevTools Parity Fleet

**Date:** 2027-01-02
**Status:** Implemented ✅

### Context
To close the Wave 1 core capability gaps identified in `missing features.docx` against `@playwright/mcp` and `chrome-devtools-mcp` without introducing external dependencies, breaking Guided Mode, or altering `LOCATOR_PRIORITY`, the platform needed granular browser storage CRUD, first-class locator/assertion helpers, device/CPU/network/media/geolocation emulation, gated WebSocket mocking, low-level mouse primitives, and temporary DOM debug annotations.

### Decision
Implemented four isolated Rule 9 modules via parallel Red → Green TDVC tracks followed by a single-lock `@integrator` pass and `test_bench_site/` E2E parity:
1. **Granular Storage CRUD (`webai_playwright_python/webai_playwright/storage_crud.py`):** Async cookie (`get_cookies`, `set_cookie`, `delete_cookie`, `clear_cookies`), `localStorage`, and `sessionStorage` CRUD helpers. All read/list calls enforce Decision 45 (`_is_private_target` fails closed with `privacy_blocked=True`).
2. **Testing & Locator Assertions (`webai_playwright_python/webai_playwright/test_assertions.py`):** `generate_locator`, `verify_element_visible`, `verify_list_visible`, `verify_text_visible`, and `verify_value` reusing `fallback_helpers.LOCATOR_PRIORITY` and `playwright_actions._iter_target_locators`, returning structured `{ok, matched, detail}` dicts without unhandled timeout crashes.
3. **Device/Environment Emulation & WebSocket Mocking (`webai_playwright_python/webai_playwright/device_emulation.py`):** `resolve_browser_engine` (`chromium`/`firefox`/`webkit`/`msedge`), `resolve_device_preset` (143 Playwright descriptors incl. `"iPhone 15"`), `emulate_environment` (CDP `Emulation.setCPUThrottlingRate`, `Network.emulateNetworkConditions` presets `slow_3g`/`fast_3g`/`slow_4g`/`offline`/`online`, `color_scheme`, `geolocation`, `user_agent`, `viewport`, `device` with graceful non-Chromium degradation), and `mock_websocket_route` (`page.route_web_socket()` gated by Decision 46 `allow_network_mock` default OFF and Decision 45 `private_task` fail-closed).
4. **Low-Level Mouse Primitives & Visual Debug Overlays (`webai_playwright_python/webai_playwright/visual_debug.py`):** Bounds-validated `mouse_down`, `mouse_up`, `mouse_move_xy`, `mouse_drag_xy` (rejecting `bool`/`NaN`/`Inf`/out-of-bounds) and non-destructive temporary overlays (`highlight_element`, `annotate_page`, `clear_annotations` tagged `data-webai-debug-overlay="1"`).
5. **Sequential Integration & Safeguards (`ai.py`, `prompt_guardrails.py`, `local_webai_server_guided.py`):** `ai()` snapshots and restores `_webai_private_task` on `page` and `page.context` in a `finally:` block so reused `Page`/`BrowserContext` objects never stay locked in private mode; `_dispatch_command` lazy-imports all 29 camelCase/snake_case Wave 1 actions; `prompt_guardrails.NETWORK_CONTROL_ACTIONS` includes `mockwebsocketroute`/`mock_websocket_route`; `local_webai_server_guided.py` exposes exemplars 26–35 and Freeform `exec_action` dispatch while keeping Guided Mode and 13-tier `LOCATOR_PRIORITY` untouched. `browser_run_code_unsafe` remains excluded.
6. **Test Bench Parity (`test_bench_site/`):** Extended `/network-lab` with `@app.websocket("/ws/echo")`, WS Echo UI button, `#wave1-probe-list`, and `#wave1-mouse-pad`, and added `test_wave1_parity_ws_and_capabilities_e2e` to `e2e_verify.py` (noting `page.route_web_socket()` applies on subsequent navigations/reloads).

### Alternatives Considered
1. **Modify `playwright_actions.py`, `fallback_helpers.py`, and `network_control.py` directly in parallel** — Rejected: increases merge conflict risk across core modules and violates Rule 9 isolation.
2. **Include Wave 2 items (`--codegen`, `--extension`, Chrome `--autoConnect`, Lighthouse, CrUX, `--memoryDebugging`) in Wave 1** — Rejected: requires external tooling/Node CLIs, API keys, or non-CDP engine architecture changes best handled after Wave 1 stabilization.

### Impact
- **Positive:** Closes Wave 1 Playwright MCP & Chrome DevTools parity gaps with zero new Python dependencies (`318 passed, 1 skipped, 1 deselected, 0 failed` across TDVC, server/client regressions, and `test_bench_site/e2e_verify.py`).
- **Invariants preserved:** Guided Mode zero-LLM invariant, 13-tier `LOCATOR_PRIORITY`, Decision 45 privacy gates, Decision 46 network defaults, Rule 12 website-agnostic core modules, and exclusion of `browser_run_code_unsafe`.

## Decision 49: Resolution of 3 Live E2E Bugs Surfaced by test_bench_site

**Date:** 2027-01-02
**Status:** Implemented ✅

### Context
Live E2E testing against the local `test_bench_site/` test bench (2026-12-31) surfaced three defects across fallback typing, data extraction round-tripping, and network state control:
1. **`type_with_fallback` V1→V2 fallback stall (`fallback_helpers.py`):** All three `.clear()` calls (primary attempt, strict-mode visible-element loop, and `.first` fallback) omitted `timeout=`, causing Playwright to wait its 30s default timeout on every broken V1 locator before moving to V2.
2. **`extractData` boolean overwrite (`ai.py`, `local_webai_server_guided.py`):** `ai._dispatch_command` (`extractData`) stored the extracted string on `active_page.__extracted_data__[key]` and returned `True`. `local_webai_server_guided.py` (`exec_action`) assigned `session_extracted_data[key] = True`, and `_materialize_task_complete_artifacts()` called `page.__extracted_data__.update(extracted_data)` at `task-complete`, overwriting extracted values (`"$42.00"`, `"84.25"`, `"POL-2026"`) with `True`.
3. **`set_network_state(Page)` context resolution failure (`network_control.py`):** Playwright `Page` instances also expose `.route` and `.unroute`, so `_resolve_browser_context()` returned the `Page` itself instead of `Page.context`, causing `set_network_state(active_page, ...)` to fail with `"browser context does not expose set_offline(...)"`.

### Decision
1. **Scoped Clear/Fill Timeout (`fallback_helpers.py`):** Added optional `timeout_ms: int = 5000` to `type_with_fallback` and passed `timeout=timeout_ms` to all three `.clear()` and `.fill()` calls.
2. **Structured Extraction Payload + Boolean Guards (`ai.py`, `local_webai_server_guided.py`):** Updated `extractData` in `ai._dispatch_command` to return `{"success": True, "key": key, "value": value}` (preserving truthiness while forwarding extracted values to the server), and guarded both `session_extracted_data[key]` (`exec_action`) and `page.__extracted_data__[key]` (`_materialize_task_complete_artifacts`) with `not isinstance(..., bool)` so boolean legacy acknowledgements never overwrite extracted values.
3. **Context-First Unwrapping (`network_control.py`):** Updated `_resolve_browser_context(target)` to unwrap `target.context` first when `ctx is not None and ctx is not target and hasattr(ctx, "route")` and `not callable(getattr(target, "set_offline", None))`, preserving `BrowserContext` and mock stubs that directly expose `route`/`unroute` or `set_offline`.

### Alternatives Considered
1. **Mutate Playwright's global default timeout (`page.set_default_timeout(5000)`)** — Rejected: affects unrelated waits across the session instead of keeping `type_with_fallback` cleanly bounded via `timeout_ms`.
2. **Return only the raw string from `extractData`** — Rejected: empty strings (`""`) or `None` would evaluate falsy for callers checking command truthiness; returning `{"success": True, "key": key, "value": value}` preserves truthiness and carries the payload, while `not isinstance(..., bool)` guards against legacy clients returning `True`.
3. **Patch `ai.py` to pass `active_page.context` instead of updating `_resolve_browser_context`** — Rejected: other callers passing a `Page` directly to `network_control.py` functions would stay fragile; unwrapping in `_resolve_browser_context` handles `Page`, `BrowserContext`, and mock stubs uniformly.

### Impact
- **Positive:** V1→V2 fallback fails fast at `timeout_ms` (`5000 ms`) instead of stalling `30s` per broken locator on `.clear()`; extracted values round-trip cleanly through `session_extracted_data` and `page.__extracted_data__`; `set_network_state(page, ...)` succeeds on real Playwright `Page` instances without breaking `BrowserContext` or test mocks. Verified via `py_compile` (8/8 OK), 3 new TDVC suites (11 passed), regressions (88 passed, 1 deselected `-k`), and `test_bench_site/e2e_verify.py` (10 passed, 1 skipped).
- **Invariants preserved:** Guided Mode zero-LLM invariant, 13-tier `LOCATOR_PRIORITY`, website-agnostic core behavior (no `test_bench_site` URLs/ports/selectors in core modules), and backward compatibility for legacy mock stubs.

---
## Decision 48: Hybrid HITL Pause Triggering (DB-Backed Fast-Path + LLM Fallback)

**Date:** 2027-01-02
**Status:** Implemented ✅

### Context
The upfront private HITL pause previously relied on a hardcoded `re.search(r'\brequest_help(?: action)? immediately\b', raw_task_text, re.I)` regex inside `handle_client()`, forcing users to know the internal `request_help` protocol action name when writing prompts.

### Decision
1. **Protocol Separation:** Keep `request_help` strictly as the internal WebSocket/planner action name.
2. **DB-Backed Fast-Path (`SystemSetting`):** Seed `hitl_pause_phrases` (`category="hitl"`) in `webai_api_server/crud.py` (`DEFAULT_SYSTEM_SETTINGS`) with default phrases (`"pause the bot"`, `"pause for me"`, `"wait for me"`, `"login manually"`, `"manual login"`, `"sign in manually"`, `"let me login"`, `"request_help immediately"`, `"request_help action immediately"`). Read it via the existing 15s TTL-cached `fetch_runtime_settings()` in `local_webai_server_guided.py`.
3. **Isolated Helper (`hitl_pause_phrases.py`):** Implement `parse_pause_phrases` (JSON array or comma-separated, explicit `"[]"` opt-out, offline/missing/malformed fallback to defaults) and `matches_pause_phrase` (case-insensitive, whitespace-flexible, `\w`-boundary-safe) outside `local_webai_server_guided.py`. Keep `handle_client()` gated on `private_task and not completed_interventions and url and url != "about:blank"` so prompts lacking an `https://` prefix navigate off `about:blank` before triggering the upfront private pause.
4. **LLM Fallback (`BASE_PROMPT`):** Add `HUMAN PAUSE RULE` instructing the planner to immediately emit `{"action": "request_help", "message": "..."}` whenever the user asks to pause, wait, hold on, or log in/enter OTP manually.

### Alternatives Considered
1. **Hardcode natural-language regexes directly in `handle_client()`** — Rejected: cannot be tuned live without redeploying and violates Rule 9 helper isolation.
2. **Remove `private_task` gate on upfront fast-path** — Rejected: would pause non-private tasks into private mode before planning instead of letting the LLM handle or request non-private help.

### Impact
- **Positive:** Users can write natural pause/login phrases without memorizing internal protocol tokens, admins can customize phrases live via `/settings`, and legacy `"request_help [action] immediately"` prompts remain backward-compatible.
- **Invariants preserved:** Guided Mode zero-LLM invariant, 13-tier `LOCATOR_PRIORITY`, `fallback_helpers.py`, `recorder.py`, `playwright_actions.py`, `ai.py`, and existing test assertions remain untouched.

---
## Decision 47: New-Tab Context Awareness & Goto Loop Breaker (Freeform)

**Date:** 2027-01-02
**Status:** Implemented ✅

### Context
Live run against sairam.edu.in (Media5.mp4) exposed two Freeform planning blind spots:
1. When a click opened a new tab (`target="_blank"`), the next LLM round received no signal that the active tab changed. The model re-planned the pre-click flow (`goto → Departments → ECE`), each cycle timing out on elements that only exist on the previous page, until rounds were exhausted.
2. The GotoGuard only blocks a goto whose URL equals the *current* URL (consecutive). Interleaved loops (`goto A → click → fail → goto A` or alternating `A→B→A→B`) reset the URL component of the CircuitBreaker signature and evaded every existing guard.

### Decision
- New isolated module `webai_local_server/webai_local_server/tab_context_tracker.py` (Rule 9) with three pure functions: `normalize_url_key` (byte-parity with `_normalize_url_for_guard`), `detect_tab_change`, `should_block_repeat_goto` (max 2 visits; blocked attempts still count so loops escalate).
- Three minimal insertions in `local_webai_server_guided.py`, all gated on `not guided_mode`:
  1. `GotoLoopGuard` in the goto handler after the classic GotoGuard (returns an advisory observation instead of navigating on the 3rd visit).
  2. Per-round `tabList` query (graceful degradation: on error/unsupported, `prev_tab_count=None` and no observation) feeding an `ACTIVE TABS: N | CURRENT URL: …` line into both prompt branches plus a `New tab opened and is now active (URL: …). Do NOT re-click elements from the previous page; continue on this tab.` observation appended to `task_text` when the tab count grew after actions.
  3. `goto_visit_counts` added to `exec_action`'s nonlocal declaration.

### Alternatives Considered
1. **Client-side tab-change event push** — Rejected: requires `ai.py`/`websocket_client.py` protocol changes; server-side polling of the existing `tabList` command needs zero client changes.
2. **Hard block (raise) instead of advisory observation** — Rejected: an observation lets the LLM recover autonomously (scroll, read, done) and matches the existing GotoGuard/CircuitBreaker observation pattern.
3. **Scroll-first recovery for missing expected text** — Deferred: separate follow-up, out of scope for this fix.

### Impact
- **Positive:** Freeform survives `target="_blank"` flows (verified live on `test_bench_site` with real Ollama: success=True, product name read from the new tab, no re-click loop); alternating goto loops now break after 2 visits per URL.
- **Negative:** One extra `tabList` command per Freeform round (negligible; degrades gracefully).
- **Invariants preserved:** Guided Mode Zero-LLM (all wiring under `not guided_mode`), 13-tier `LOCATOR_PRIORITY` (untouched), website-agnostic (pure tab-count/URL state, no selectors or URL patterns).

---
## Decision: Refactoring `recorder.py` to Event Bus & Plugin Isolation

**Date:** 2026-08-03
**Status:** Implemented ✅

### Context
`recorder.py` previously mixed browser recording, event handling, context menu UI dialog generation, and file IO (Excel, Word, TXT saving) inside a single class, violating Section 9 of `AI_RULES.md`.

### Decision
Converted `WebRecorder` into a pure **Event Bus** core engine exposing pub/sub methods (`subscribe`, `unsubscribe`, `emit`). Extracted all data extraction dialogs and background file persistence logic into an isolated plugin ([data_extraction_plugin.py](file:///d:/AI/AILearn/WEBAI_AUTOMATION/webai_playwright_python/webai_playwright/plugins/data_extraction_plugin.py)).

### Impact
- Core recorder loop is lightweight and immutable.
- `DataExtractionPlugin` handles text/attribute/table extraction and file persistence independently.
- Plugin IO exceptions are isolated in `try/except` blocks, ensuring the main browser event loop never crashes.

---

## Decision 1: Multi-Locator Fallback vs Single Selector

**Date:** Phase 6
**Status:** Implemented ✅

### Context
Traditional web automation (UiPath) uses a single selector per element. When websites redesign, these selectors break, requiring manual fixes.

### Decision
Capture **10+ locator strategies** per element during recording and try them in priority order during playback.

### Alternatives Considered
1. **Single best selector** (UiPath approach) — Rejected: too brittle, breaks on changes
2. **LLM chooses selector at runtime** — Rejected: slow (LLM call per action), non-deterministic, expensive
3. **Anchor-based selectors** (UiPath newer) — Rejected: still limited, rule-based
4. **Multi-locator with priority fallback** ✅ — Chosen: deterministic, fast, self-healing

### Rationale
- `test-id` and `id` rarely change (developer-intended)
- `name` stable for forms
- `href` stable for links
- `xpath` is last resort (structure-dependent, breaks easily)
- By trying all in order, if one breaks, next works — no human intervention

### Impact
- **Positive:** Automations survive website redesigns; no manual selector fixes
- **Negative:** Slightly more data stored per step (locator array vs single string)
- **Trade-off:** Worth it for resilience

### Implementation
- `recorder.py` → `getLocatorCandidates(el)` collects all locators
- `fallback_helpers.py` → `click_with_fallback()` / `type_with_fallback()` tries in sorted order
- `local_webai_server_guided.py` → sorts by `LOCATOR_PRIORITY` dict, sends `clickWithFallback`/`typeWithFallback`

---

## Decision 2: LLM Bypass for Click/Type When Locators Exist

**Date:** Phase 6
**Status:** Implemented ✅

### Context
When recorded steps include locators, should we still ask the LLM to plan the action, or execute directly?

### Decision
**Bypass LLM entirely** for click/type when locators are available. Send `clickWithFallback`/`typeWithFallback` directly.

### Alternatives Considered
1. **Always use LLM** — Rejected: slow (1-3 seconds per action), non-deterministic, can make wrong choices
2. **Never use LLM** — Rejected: freeform mode needs LLM for arbitrary tasks
3. **Bypass LLM when locators exist, use LLM otherwise** ✅ — Chosen: best of both worlds

### Rationale
- Guided mode (recorded steps) should be fast and predictable
- LLM adds latency and unpredictability for no benefit when locators exist
- Freeform mode (no recorded steps) still needs LLM for planning

### Impact
- **Positive:** Guided mode is ~10x faster (no LLM call per action)
- **Positive:** Deterministic — same input always produces same output
- **Negative:** Less "intelligent" adaptation in guided mode (but fallback handles changes)

### Code Location
`local_webai_server_guided.py` lines ~1345-1422:
```python
if locators:
    sorted_locators = sorted(locators, key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
    plan = [{"action": "clickWithFallback", "locators": sorted_locators}]
    return plan  # Skip LLM entirely
```

---

## Decision 3: Local Ollama vs Cloud LLM API

**Date:** Phase 5
**Status:** Implemented ✅

### Context
The AI server needs an LLM for freeform task planning. Cloud APIs (OpenAI, Anthropic) are powerful but require internet + API keys + cost money.

### Decision
Use **local Ollama with Llama 3.1** as the default LLM.

### Alternatives Considered
1. **OpenAI GPT-4 API** — Rejected: requires internet, API key, costs money per call, data leaves machine
2. **Anthropic Claude API** — Rejected: same issues as OpenAI
3. **Local Ollama + Llama 3.1** ✅ — Chosen: free, offline, private, customizable
4. **HuggingFace transformers** — Rejected: more complex setup, less optimized than Ollama

### Rationale
- Project goal is "free, local alternative to UiPath"
- Privacy: automation may involve credentials, sensitive data
- Cost: $0 for local inference
- Customizable: can swap models via `OLLAMA_MODEL` env var

### Impact
- **Positive:** Free, private, offline-capable
- **Negative:** Llama 3.1 less capable than GPT-4 for complex reasoning
- **Negative:** Requires local GPU/CPU resources for inference
- **Mitigation:** Guided mode doesn't need LLM at all

---

## Decision 4: Fernet Symmetric Encryption for Credentials

**Date:** Phase 2
**Status:** Implemented ✅

### Context
User credentials (passwords for automated sites) need secure storage in the database.

### Decision
Use **Fernet symmetric encryption** (from `cryptography` library).

### Alternatives Considered
1. **Plain text storage** — Rejected: extremely insecure
2. **AES-256 with manual key management** — Rejected: complex, error-prone
3. **Hashing (one-way)** — Rejected: need to decrypt to use credentials
4. **Fernet symmetric encryption** ✅ — Chosen: simple, secure, built-in key rotation support
5. **AWS KMS / Azure Key Vault** — Rejected: cloud dependency, project is local-only

### Rationale
- Fernet is AES-128-CBC with HMAC authentication — secure and simple
- Key stored in `.env` file (not in database)
- If database is compromised, credentials remain encrypted
- Simple API: `encrypt()` and `decrypt()`

### Impact
- **Positive:** Credentials secure at rest
- **Positive:** Simple implementation
- **Negative:** If `ENCRYPTION_KEY` lost, all credentials unrecoverable
- **Mitigation:** Documented warning in setup guide

---

## Decision 5: IST Timezone Computed Columns

**Date:** Migration
**Status:** Implemented ✅

### Context
Database stores UTC times, but user (in India) wants to see IST (UTC+5:30) times.

### Decision
Add **computed columns** (`started_at_ist`, `completed_at_ist`, `timestamp_ist`) using `DATEADD(MINUTE, 330, ...)`.

### Alternatives Considered
1. **Store IST directly** — Rejected: bad practice, breaks if server timezone changes
2. **Convert in application code** — Rejected: every query needs conversion logic
3. **Computed columns in DB** ✅ — Chosen: automatic, always correct, queryable
4. **Use Python `pytz` at query time** — Rejected: adds complexity to every query

### Rationale
- Computed columns are maintained by SQL Server automatically
- No application code changes needed for display
- Can query directly: `WHERE timestamp_ist > '2026-07-18'`

### Impact
- **Positive:** IST times always available without application logic
- **Negative:** Slightly more storage (computed columns)
- **Migration:** `migrate_ist_and_automation_id.py` script adds columns

---

## Decision 6: Batch Logging vs Individual Log Entries

**Date:** Phase 3
**Status:** Implemented ✅

### Context
Each execution generates many log entries (one per action). Sending each individually is slow and chatty.

### Decision
**Buffer logs and send in batches** via `POST /logs/batch`.

### Alternatives Considered
1. **Individual POST per log** — Rejected: too many HTTP requests, slow, network overhead
2. **WebSocket for logs** — Rejected: adds complexity, logs are not real-time critical
3. **Batch upload** ✅ — Chosen: efficient, simple, reduces network calls
4. **Write logs to file, import later** — Rejected: not real-time, manual import needed

### Rationale
- 50+ log entries per execution → 1 batch request instead of 50 individual
- Reduces API server load
- Client buffers and flushes at end (or when buffer full)

### Impact
- **Positive:** ~50x fewer HTTP requests
- **Positive:** Faster execution (less network overhead)
- **Negative:** Logs not visible in DB until flush (minor delay)
- **Implementation:** `logs_buffer` in `run_from_database.py`, `ServerLogger` in `server_logger.py`

---

## Decision 7: WebSocket for AI Server vs HTTP Polling

**Date:** Phase 5
**Status:** Implemented ✅

### Context
The AI server needs to send commands to the browser and receive results. This is a bidirectional, real-time conversation.

### Decision
Use **WebSocket** for AI server ↔ browser communication.

### Alternatives Considered
1. **HTTP polling** — Rejected: high latency, wasteful requests, not real-time
2. **Server-Sent Events (SSE)** — Rejected: one-directional (server → client only)
3. **WebSocket** ✅ — Chosen: bidirectional, real-time, efficient
4. **gRPC** — Rejected: overkill for this use case, more complex setup

### Rationale
- AI server sends command → browser executes → browser sends result → AI server processes
- This loop needs low latency and bidirectional communication
- WebSocket is the standard for real-time bidirectional communication

### Impact
- **Positive:** Real-time command/response, efficient
- **Positive:** Persistent connection (no reconnect per action)
- **Negative:** Requires WebSocket server management
- **Config:** `ws://localhost:8765/api?key=local-dev`

---

## Decision 8: Task Normalization Before LLM

**Date:** Phase 5
**Status:** Implemented ✅

### Context
Users write vague tasks like "search Google for cats." The LLM performs better with structured input.

### Decision
**Normalize tasks** into Goal/Requirements/Success Criteria format before sending to LLM.

### Alternatives Considered
1. **Send raw task to LLM** — Rejected: LLM may misunderstand vague instructions
2. **Require structured input from user** — Rejected: poor UX, users want to write naturally
3. **Auto-normalize with heuristics** ✅ — Chosen: best UX, improves LLM performance
4. **Use a separate LLM call to normalize** — Rejected: adds latency, overkill

### Rationale
- Heuristic normalization is fast (no LLM call)
- Detects intent: search, click, navigate, form, dropdown
- Extracts URLs automatically
- Adds constraints ("wait for page load", "prefer stable targeting")
- Adds success criteria for verification

### Impact
- **Positive:** Better LLM performance (structured input)
- **Positive:** Users can write naturally
- **Negative:** Heuristics may misclassify edge cases
- **Mitigation:** If task already structured (`_is_already_structured()`), skip normalization

---

## Decision 9: Action Normalization (LLM Tolerance)

**Date:** Phase 5
**Status:** Implemented ✅

### Context
LLMs sometimes return invalid field names (e.g., `by='name'` which isn't supported by Playwright locators).

### Decision
**Auto-fix common LLM mistakes** via `normalize_action()` function.

### Alternatives Considered
1. **Reject invalid actions** — Rejected: poor UX, automation fails on minor LLM errors
2. **Retry LLM with error feedback** — Rejected: slow, may repeat same mistake
3. **Auto-fix common mistakes** ✅ — Chosen: fast, tolerant, keeps automation running
4. **Strict prompt engineering only** — Rejected: LLMs are probabilistic, can't guarantee compliance

### Rationale
- LLMs are probabilistic — they will sometimes make mistakes
- Auto-fixing is faster than retrying
- Common fixes: `by='name'` → `by='text'`, `target` → `url` for goto, etc.

### Impact
- **Positive:** Fewer failures from LLM mistakes
- **Positive:** Faster (no retry needed)
- **Negative:** May mask real issues (invalid action silently "fixed")
- **Mitigation:** Logs warning when auto-fixing: `[WARN] LLM used invalid by='name', auto-converting`

---

## Decision 10: Plan Caching Disabled

**Date:** Phase 5
**Status:** Disabled by design ⚠️

### Context
Caching successful LLM plans would speed up repeated freeform tasks. Should we enable it?

### Decision
**Disable plan caching** (`replay_enabled = False`, `record_enabled = False`).

### Alternatives Considered
1. **Enable caching** — Rejected: cached plans may become stale if website changes
2. **Disable caching** ✅ — Chosen: fresh LLM planning each run ensures adaptability
3. **Cache with TTL** — Considered: adds complexity, not yet needed

### Rationale
- Freeform mode is for arbitrary tasks — caching may use stale plans
- Guided mode (recorded steps) already provides fast replay without LLM
- If needed later, caching can be re-enabled via env vars

### Impact
- **Positive:** Always fresh plans, adapts to website changes
- **Negative:** Slower for repeated freeform tasks (LLM call each time)
- **Workaround:** Use guided mode for repeated tasks

---

## Decision 11: Right-Click Context Menu for Extraction

**Date:** Phase 8.1
**Status:** Implemented ✅

### Context
How should users trigger data extraction during recording?

### Decision
Use **right-click context menu** with options: Extract Text, Extract Attribute, Extract Table, Add Delay.

### Alternatives Considered
1. **Toolbar button** — Rejected: takes screen space, less intuitive
2. **Keyboard shortcut** — Rejected: hard to discover, conflicts with browser shortcuts
3. **Right-click context menu** ✅ — Chosen: intuitive, discoverable, doesn't interfere with page
4. **Floating action button** — Rejected: may overlap page content

### Rationale
- Right-click is natural for "interact with this element" actions
- Context menu appears at cursor position (near target element)
- Doesn't interfere with normal page interactions
- Easy to add new options (Add Delay was added later)

### Impact
- **Positive:** Intuitive UX, element-targeted
- **Positive:** Extensible (can add more options)
- **Negative:** Overrides browser's native context menu during recording
- **Implementation:** `contextmenu` event listener in `recorder.py` JS

---

## Decision 12: Table Extraction via Injected JavaScript

**Date:** Phase 8.3
**Status:** Implemented ✅

### Context
Table extraction with pagination needs to read DOM, click "Next", wait for changes, and detect duplicates.

### Decision
Use **`page.evaluate()` with injected JavaScript** for the entire extraction loop.

### Alternatives Considered
1. **Python-side loop with Playwright calls** — Rejected: slow (round-trips per action), complex
2. **Injected JavaScript for entire loop** ✅ — Chosen: fast, single round-trip, handles pagination
3. **Hybrid (JS for extraction, Python for pagination)** — Rejected: more complex, no benefit

### Rationale
- JavaScript runs in page context — direct DOM access, no round-trips
- Pagination loop (extract → click Next → wait → repeat) is faster in JS
- Duplicate detection via hashing (first row + last row + count)
- Change detection via polling (every 100ms)

### Impact
- **Positive:** Fast, efficient table extraction
- **Positive:** Handles complex pagination scenarios
- **Negative:** Large JS block in Python string (harder to maintain)
- **Mitigation:** Well-commented JS code in `fallback_helpers.py`

---

## Decision 13: Database-Backed Orchestration vs File-Based

**Date:** Phase 2
**Status:** Implemented ✅

### Context
Should automations be stored as files (`recorded_steps.json`) or in a database?

### Decision
**Store in MSSQL database** with full CRUD API, but keep file-based as fallback.

### Alternatives Considered
1. **File-based only** — Rejected: hard to share, version, query, schedule
2. **Database only** — Rejected: harder to debug, no offline access
3. **Database primary, file fallback** ✅ — Chosen: best of both worlds
4. **Git-based versioning** — Rejected: no runtime API, no scheduling

### Rationale
- Database enables: orchestration by ID, multi-user, scheduling, templates, execution history
- File fallback: `run_from_database.py` saves to `recorded_steps.json` for playback compatibility
- User's use case: "select project from database and reuse" → requires database

### Impact
- **Positive:** Reusable automations, orchestration, scheduling
- **Positive:** Multi-user support with encrypted credentials
- **Negative:** Requires MSSQL setup (ODBC driver, database creation)
- **Migration path:** `import_to_database.py` uploads existing JSON files

---

## Decision 17: Front-End Dashboard as Orchestration Layer (Not API Server Extension)

**Date:** 2026-07-28
**Status:** Implemented ✅

### Context
The Enterprise Frontend Fleet workflow required a Web UI to run/import automations
without a terminal. The API server (port 8000) already exposes every required
endpoint — where should the dashboard live?

### Decision
Build the dashboard as a **separate orchestration tier** (`webai_local_server/webai_dashboard/`,
port 8080) that proxies the API server and owns the Playwright playback subprocess
lifecycle. The API server remains untouched.

### Alternatives Considered
1. **Extend `webai_api_server` with UI + run endpoints** — Rejected: couples the stable
   Warehouse DB layer to process management; workflow mandates the web server under
   `webai_local_server/`; higher regression risk.
2. **Static SPA calling the API server directly** — Rejected: the browser cannot spawn
   the local Playwright playback process; a server-side orchestrator is required.
3. **Dashboard as orchestration proxy** ✅ — Chosen: zero API-server changes, clear
   separation of concerns, dashboard owns subprocess + status finalization.

### Rationale
- Browser playback must run on the host machine (visible Chromium) — only a local
  server-side component can spawn it.
- A watcher thread finalizing `PUT /executions/{id}` closes the pre-existing gap
  where executions stayed "running" forever.
- Import uses `POST /automations` (not `/migrate/import-recording`) so `base_url`
  is derived from the first recorded step and stored.

### Impact
- **Positive:** Terminal-free run/import/monitor; executions finalize correctly;
  audit logs preserved (source="api").
- **Negative:** Orchestration logic partially duplicates `run_from_database.py`
  (accepted; CLI remains the canonical file-based fallback).
- **Note:** CLI scripts were refactored into programmatic functions
  (`run_automation`, `import_recording`) keeping both entry points in parity.

---

## Decision 18: Probe-Tolerant WebSocket Server (process_request + logging filter)

**Date:** 2026-07-29
**Status:** Implemented ✅

### Context
The AI WebSocket server (port 8765) terminal flooded with repeating
`EOFError: stream ends after 0 bytes` → `InvalidMessage` tracebacks. Health-check
probes (dashboard `/api/health` → `_probe_tcp`, port monitors) open a TCP
connection and close it without sending bytes; the `websockets` library
(`asyncio/server.py:365`) logs `logger.error("opening handshake failed",
exc_info=True)` for every such connection. Even a *valid* plain-HTTP GET is
rejected by `accept()` with `InvalidUpgrade` and still logged at ERROR.

### Decision
Harden the server itself, two layers, in `local_webai_server_guided.py`:
1. **`process_request=_http_health_response`** in `websockets.serve()` — plain
   HTTP requests (health checks, browsers, curl) get a clean `200 OK` response;
   genuine `Upgrade: websocket` requests return `None` and continue the normal
   handshake. When `process_request` returns a response, the library skips
   `accept()`, so no `handshake_exc` is set and nothing is logged.
2. **`_EmptyProbeNoiseFilter`** on the `websockets.server` logger — downgrades
   `opening handshake failed` records whose exception chain contains
   `EOFError ... "0 bytes"` (definitively an empty probe: no data was ever sent)
   from ERROR to DEBUG. Genuine failures (malformed bytes, bad headers) remain
   at ERROR.

Client side: dashboard `dashboard_health()` switched from `_probe_tcp()` to
`_probe_ws()` (sends a valid `GET / HTTP/1.1` request line).

### Alternatives Considered
1. **Only fix the dashboard probe** — Rejected: insufficient; the old dashboard
   process keeps probing until restarted, other tools (port monitors, IDEs) can
   probe too, and even `_probe_ws`'s plain GET triggers `InvalidUpgrade` ERROR
   logs without layer 1.
2. **Suppress ALL 'opening handshake failed' records** — Rejected: hides genuine
   handshake failures (malformed clients, config mistakes) that should stay visible.
3. **`process_request` + targeted empty-probe downgrade** ✅ — Chosen: clean HTTP
   semantics for health checks, silent for empty probes, loud for real errors.

### Impact
- **Positive:** Terminal stays clean regardless of which client probes the port;
  HTTP health checks get a meaningful 200 response; real WebSocket clients and
  genuine error visibility unaffected.
- **Negative:** Empty-probe events only visible at DEBUG (acceptable — they carry
  no actionable information).
- **Verification:** `scratch/test_ws_probe_fix.py` E2E (4 scenarios) + 34/34 pytest.

---

## Decision 14: Semantic Verification & Conditional Assertions

**Date:** 2026-09-19
**Status:** Implemented ✅

### Context
When browser selectors drift or target dynamic websites (e.g. Flipkart, e-commerce filters), brittle locators can match incorrect elements with similar markup, leading to wrong button clicks. Furthermore, critical actions like search submissions and navigation lacked deterministic post-action validation.

### Decision
Implemented Pre-Click Semantic Verification and Post-Click Conditional Assertions:
1. **Rich Element Snapshot**: Rapid deterministic state extraction via `locator.evaluate()` (`{text, value, aria, title, checked}`) avoiding costly runtime LLM latency.
2. **Pre-Click Semantic Guard**: `verify_semantic_context()` checks if `expected_context` is present in the lowercased snapshot values. If mismatched, candidate locators are skipped, allowing resilient fallback; if all candidates fail, `SemanticVerificationError` is raised.
3. **Post-Click Assertions**: Added `action == "assert"` in `Step` schema and `SkillExecutor` supporting `url_contains`, `url_equals`, `title_contains`, `visible`, and `not_visible`.
4. **LLM & Fallback Synthesis**: Instructed `SkillSynthesizer` to extract `expected_context` from `voice_context` and inject post-action `assert` steps.

### Impact
- **Positive:** Immune to locator drift on dynamic websites; deterministic verification prevents accidental clicks on incorrect filters/options.
- **Negative:** Minor single-digit millisecond JS evaluate overhead prior to clicking.
- **Verification:** `scratch/test_semantic_verification.py` (7/7 PASS) + regression suite.

---

## Decision 16: Read-First System Prompting & Anti-Loop Directives

**Date:** 2026-09-20
**Status:** Implemented ✅

### Context
Autonomous LLM navigation frequently fell into loops: repeatedly clicking dropdown navigation toggles (e.g., menu bars or accordion headers) without progressing to child links, or blindly clicking elements when the requested informational answer (e.g., school phone numbers, fees) was already plainly visible in the viewport.

### Decision
Augmented system prompts and task normalization with read-first and anti-loop directives:
1. **Read-First Directive**: Instructed the planner LLM that for informational queries ("check", "find out", "what is", "read"), it must inspect visible page context first and immediately output `{"action": "done", "summary": "<found info>"}` if the answer is present, without clicking.
2. **Early `done` Acceptance**: Updated `exec_action` in `local_webai_server_guided.py` so that a `done` action containing a `summary` is accepted immediately without requiring prior navigation actions.
3. **Dropdown Menu Guidance**: Instructed the LLM to recognize menu toggles and target child/destination links directly rather than getting trapped repeatedly clicking expanders.
4. **Anti-Loop Directives**: Explicitly instructed the LLM never to emit the exact same action and target if the prior step resulted in zero URL or DOM change.

### Impact
- **Positive:** Dramatically reduces token waste and navigation latency for informational lookups; prevents dropdown toggle traps.
- **Verification:** Unit tested in `webai_local_server/tests/test_circuit_breaker_anti_loop.py` (9/9 PASS).

---

## Decision 17: Action Deduplication Circuit Breaker & Proactive HITL Escalation

**Date:** 2026-09-20
**Status:** Implemented ✅

### Context
When the LLM planner does hallucinate or get trapped in repetitive action loops (e.g. clicking the same button repeatedly on an unresponsive or non-navigating element), it burned through execution rounds until max failure limits were reached, frustrating users and wasting API tokens.

### Decision
Implemented a runtime Circuit Breaker with Proactive HITL Escalation in `local_webai_server_guided.py`:
1. **Action Signature Generation**: `_make_action_sig(act)` generates deterministic signatures `(action, target)` across all action types (text, role, label, coordinates, placeholder, etc.).
2. **Signature & State Tracking**: In `handle_client`, track `last_action_sig`, `repeat_action_count`, and `last_seen_url`.
3. **Loop Detection**: In each round of the autonomous planning loop, if `current_sig == last_action_sig` and `current_url == last_seen_url`, increment `repeat_action_count`. Otherwise, reset it to 0.
4. **Proactive HITL Escalation**: If `repeat_action_count >= 2`, immediately overwrite the plan with `{"action": "request_help", "message": "I clicked this multiple times without navigation. Please click the desired option directly on screen, then click Resume AI."}`, proactively dropping the Observer Mode panel instead of burning turns.
5. **State Reset on Resume**: Upon human intervention resolution (or resume), reset `repeat_action_count = 0`, `last_action_sig = None`, and `last_seen_url = None`.

### Impact
- **Positive:** Stops infinite action loops after 2 duplicates; promptly engages the user via Observer Mode to unblock navigation; safely clears memory and resumes once the human assists.
- **Verification:** Unit tests in `webai_local_server/tests/test_circuit_breaker_anti_loop.py` (9/9 PASS) and full regression suite (54/54 PASS).

---

---

## Decision 18: Skill Synthesis (Auto-Saving Successful Agentic Workflows)

**Date:** 2026-09-20
**Status:** Implemented ✅

### Context
When the autonomous AI agent successfully completes a novel or complex task, running it autonomously again via the frontier LLM wastes tokens, adds latency, and risks stochastic drift. The platform needed a closed learning loop where successful autonomous executions are converted into reusable, deterministic skills.

### Decision
Implemented the "Skill Synthesis" learning loop across `local_webai_server_guided.py` and `run_autonomous.py`:
1. **Server-Side Action History Tracking**:
   - Initialized `session_action_history: List[Dict[str, Any]] = []` per client connection in `handle_client`.
   - Added `_normalize_history_step(act, url)` to convert runtime actions (`goto`, `click`, `type`, coordinates) into replay-compatible step definitions with multi-locators.
   - Recorded all successful actions (`exec_action` and forced navigation) in `session_action_history`.
   - Included `"action_history": session_action_history` in `task-complete` response payloads (`done`, guided completion, strict verification).
2. **Interactive Skill Synthesis Loop in `run_autonomous.py`**:
   - Post-execution check for `result.get("success")` and `result.get("action_history")`.
   - Prompts the user: `✨ Task completed successfully! Would you like to save this workflow as a reusable skill? (y/n): `.
   - If affirmative, prompts for `Skill Name` and `Trigger Description`.
   - Calls `save_synthesized_skill()` which:
     - Creates slug directory `skills/{slug}/recorded_steps.json`.
     - Writes `skills/{slug}.json` matching skill schema (`skill_name`, `description`, `trigger_phrases`, `parameters_schema`, `parameterized_steps`, `recorded_steps_path`).
     - Updates/appends metadata to `skills/skills_registry.json`.
   - Future runs can be handled deterministically by the local `IntentRouter` instead of the LLM.
3. **Decoupled Architecture**:
   - `playwright` dependencies in `run_autonomous.py` are lazily imported in `main()` so that `save_synthesized_skill` can be imported and executed standalone in any environment.

### Impact
- **Positive:** Completes the self-learning loop from autonomous exploration to deterministic execution; eliminates future LLM costs for repeated tasks; updates the skill library and registry automatically.
- **Verification:** Unit and integration tests in `webai_local_server/tests/test_skill_synthesis_auto_save.py` (3/3 PASS) and full regression suite (57/57 PASS).

---

## Decision 19: Dashboard Skill Management (Delete Functionality)

**Date:** 2026-09-20
**Status:** Implemented ✅

### Context
Users can synthesize and save skills via autonomous execution or from recorded database automations. However, there was no way to delete unwanted, obsolete, or experimental skills from the UI, leaving orphaned files in `skills/` and stale entries in `skills_registry.json`.

### Decision
Implemented complete skill deletion functionality across backend and dashboard frontend:
1. **Backend Endpoint (`DELETE /api/skills/{slug}`) in `dashboard_server.py`**:
   - Validates `slug` with strict regex `^[a-zA-Z0-9_-]+$` preventing directory traversal.
   - Loads and updates `skills/skills_registry.json` removing the matching slug/filename entry.
   - Uses `os.remove()` to safely delete `skills/{slug}.json` (and any legacy root mirror).
   - Uses `shutil.rmtree()` to recursively remove the `skills/{slug}/` directory containing `recorded_steps.json`.
   - Returns 200 OK summary or 404 if the skill does not exist.
2. **Frontend UI in `app.js` & `styles.css`**:
   - Added `🗑 Delete` buttons styled with `.btn-danger` on both the main Synthesized AI Skills cards and nested automation skill cards.
   - Implemented `deleteSkill(slug)` with confirmation prompt, `DELETE` API call, toast notifications, and automatic `loadSkills()` refresh.
   - Added `.btn-danger` and hover state in `styles.css`.

### Impact
- **Positive:** Provides full lifecycle management for synthesized skills without requiring manual file system navigation or JSON registry editing.
- **Verification:** Unit and integration tests in `webai_local_server/tests/test_dashboard_skill_delete.py` (3/3 PASS) and full regression suite (60/60 PASS).

---

## Decision 20: Transcriber Strategy Pattern & SenseVoice Support

**Date:** 2026-09-20
**Status:** Implemented ✅

### Context
Voice transcription was tightly coupled to `faster-whisper` across `audio_aligner.py` and `hitl_plugin.py`. As newer multilingual and faster voice models like Alibaba's `SenseVoice` emerge, the system required a modular, pluggable transcription architecture that allows runtime hot-swapping without modifying consumer code or risking regressions in temporal alignment.

### Decision
Implemented a centralized Strategy Pattern & Factory in `webai_playwright_python/webai_playwright/audio_transcriber.py`:
1. **`BaseTranscriber` ABC**: Defines `transcribe_text(file_path: str) -> str` and `transcribe_segments(file_path: str) -> List[Dict[str, Any]]` returning standardized millisecond timestamps (`start`, `end`, `start_ms`, `end_ms`).
2. **`FasterWhisperTranscriber` Strategy**:
   - Lazily loads `WhisperModel("Systran/faster-distil-whisper-large-v3", device="auto", compute_type="default")` with fallback to `"base.en"` and `"base"`.
   - Incorporates VAD filtering, hallucination reduction prompts, and millisecond segment normalization.
3. **`SenseVoiceTranscriber` Strategy**:
   - Lazily loads `funasr.AutoModel(model="iic/SenseVoiceSmall", vad_model="fsmn-vad", device="cuda:0")` with fallback to `"cpu"`.
   - Cleans output via `rich_transcription_postprocess`.
   - Maps output to full-range `0..999999` ms segments for seamless step alignment.
   - Provides user-friendly installation instructions if `funasr` is missing (`pip install funasr modelscope`).
4. **`get_transcriber()` Factory & `ACTIVE_TRANSCRIBER` Singleton**:
   - Inspects `VOICE_MODEL` env var (`"whisper"` vs `"sensevoice"`).
   - Module-level singleton `ACTIVE_TRANSCRIBER` is instantiated with zero VRAM penalty due to lazy model loading.
5. **Consumer Refactoring**:
   - `AudioAligner` (`audio_aligner.py`): Delegates segment transcription to `ACTIVE_TRANSCRIBER.transcribe_segments()`.
   - `HITLPlugin` (`hitl_plugin.py`): Delegates vocal explanation transcription to `ACTIVE_TRANSCRIBER.transcribe_text()`.

- **Positive:** Enables zero-code switching between Whisper and SenseVoice models; decouples consumers from specific model libraries; guarantees zero startup/import overhead.
- **Verification:** Authored `test_audio_transcriber.py` (6/6 PASS), verified temporal alignment and VAD test harnesses (`test_audio_alignment.py`, `test_audio_vad_configuration.py`), and verified full regression suite (60/60 PASS).

---

## Decision 21: Agentic Tool Use for Data Extraction

**Date:** 2026-09-20
**Status:** Implemented ✅

### Context
Users frequently ask the autonomous AI to extract and save information (e.g. course lists, tables, text) to disk. Previously, extraction saving was strictly an interactive recording feature triggered by right-click context menus. Autonomous agents had no clean tool interface to extract and save structured tabular or text data directly to disk without burning turns in loop navigation.

### Decision
Exposed native agentic extraction actions to the LLM Brain via JSON action schemas:
1. **Schema & Prompts (`local_webai_server_guided.py`):**
   - Added `{"action": "extract_text", "target": {...}, "format": "txt" | "word"}` and `{"action": "extract_table", "target": {...}, "format": "excel" | "csv"}` to `ALLOWED_ACTIONS` and `build_system_prompt()`.
   - Added `EXTRACTION_TEMPLATE` and task classification in `_infer_task_type()`.
2. **Client Dispatching (`ai.py` & `playwright_actions.py`):**
   - Implemented `extract_text(page, target)` converting target dictionaries/selectors to multi-locator fallbacks and delegating to `extract_with_fallback`.
   - Implemented `extract_table(page, target)` delegating to `extract_table_data` with enhanced auto-header detection in `fallback_helpers.py`.
   - Routed commands in `ai._dispatch_command`.
3. **Server Execution Loop & Context Observation Injection:**
   - In `exec_action()`, intercepted `extract_text` and agentic `extract_table`.
   - Sent command to client via WebSockets and received data payload.
   - Piped data to `_save_txt_extraction`, `_save_word_extraction`, or pandas Excel/CSV persistence (`extracted_data.txt`, `extracted_data.docx`, `extracted_table.xlsx`, `extracted_table.csv`).
   - Recorded action to `session_action_history` for Skill Synthesis.
   - Injected observation string into LLM context: `Action successful. Data extracted and saved to [Format] file on disk.`

### Impact
- Autonomous agents can natively scrape and save text or tables to disk with full format control.
- Backward compatibility with recorded playback (`table_config`, `save_options`) is completely preserved.
- Verified with 4 unit tests in `test_agentic_data_extraction.py`, 3 client tests in `test_agentic_extraction.py`, and full 68-test server regression.

---

## Decision 22: Execution Loop Short-Circuiting & Locator-Based Table Extraction

**Date:** 2026-09-20
**Status:** Implemented ✅

### Context
During autonomous web extraction, two critical issues arose:
1. **Execution Loop Failure Propagation:** When an action in a multi-step batched plan (e.g. `[extract_table, done]`) failed, the server logged the error and executed `continue`. This skipped the error-handling break and directly proceeded to evaluate subsequent plan items like `done`, resulting in a premature, false-positive `task-complete` signal.
2. **Playwright Selector SyntaxError in Table Extraction:** Playwright pseudo-selectors like `table:has-text('UG/PG Programmes')` were passed directly into browser `document.querySelector()`, which is a standard DOM API that does not support Playwright's pseudo-class extensions, throwing a DOM `SyntaxError`.

### Decision
1. **Short-Circuit on Plan Failure (`local_webai_server_guided.py`):**
   - Replaced `continue` with `break` in the action execution `except Exception as e:` handler.
   - When an action fails, remaining plan actions are immediately discarded and logged.
   - The server refreshes DOM/URL context in the next round (`round_idx`), enabling the LLM to replan or trigger HITL escalation without false completions.
2. **Locator-Based Table Extraction (`fallback_helpers.py` & `playwright_actions.py`):**
   - Refactored `playwright_actions.extract_table` to resolve targets into Playwright `Locator` instances (e.g., `page.locator(f"table:has-text('{val}')")`).
   - Refactored `fallback_helpers.extract_table_data` to accept either a `Locator` or a `Page`.
   - Updated the JavaScript evaluation to run directly on the resolved DOM element via `locator.first.evaluate("""async (table, config) => { ... }""", config)`, bypassing `document.querySelector` completely.

### Impact
- Eliminates premature `task-complete` signals caused by unchecked execution of downstream plan actions.
- Allows Playwright pseudo-selectors and flexible target schemas without throwing browser DOM `SyntaxError`.
- Validated with 5 server unit tests and 4 client unit tests; 69 server tests pass cleanly.

---

## Decision 23: Custom Filepaths in Agentic Extraction & TaskDone Control-Flow Handling

**Date:** 2026-09-20
**Status:** Implemented ✅

### Context
1. When users prompt the autonomous AI to save extracted text or tables to specific absolute paths (e.g., `'D:\test\mytable.docx'`), the tools previously defaulted to root relative names (`extracted_data.txt`, `extracted_table.xlsx`) without honoring requested destinations or creating missing folders.
2. In `local_webai_server_guided.py`, the `done` action finishes by sending `task-complete` and raising internal `TaskDone()`. In both the freeform and guided action execution loops, `TaskDone` was being caught by generic `except Exception as e:`, erroneously incrementing failure counts, triggering fresh snapshot requests, and polluting logs before crashing if connections closed.

### Decision
1. **Custom `filepath` Support:**
   - Updated `ALLOWED_ACTIONS` and `EXTRACTION_TEMPLATE` in `build_system_prompt()` to include the optional `"filepath": "<path>"` property.
   - Enhanced `_save_txt_extraction`, `_save_excel_extraction`, `_save_csv_extraction`, and `_save_word_extraction` with `_ensure_parent_dir()` using `os.makedirs(parent, exist_ok=True)`.
   - Updated `exec_action` for both `extract_text` and `extract_table` to accept and prioritize `act.get("filepath")`.
2. **`TaskDone` Control-Flow & WebSocket Hardening:**
   - In both freeform and guided action execution loops, explicitly caught `except TaskDone: raise` before `except Exception as e:` so task completion is never treated as an action failure.
   - Wrapped `send_json()` with exception guards for `websockets.exceptions.ConnectionClosed` so abrupt disconnects exit gracefully.

### Impact
- Autonomous agents can reliably create directories on demand and save extracted artifacts to explicit user-specified paths.
- Task completion via `done` cleanly terminates loops without false-positive error tracking.
- Verified with 7 unit tests in `test_agentic_data_extraction.py` and 71/71 server regression tests.

---

## Decision 24: Simultaneous Voice + Multi-Action HITL Recording, MSSQL HITL Learned Memory Store & Voice+DOM Self-Healing

**Date:** 2026-10-23
**Status:** Implemented ✅

### Context
During Human-In-The-Loop (HITL) manual interventions, human operators frequently perform multi-action sequences (clicking, typing, dragging-and-dropping, and scrolling) while simultaneously speaking voice explanations. Previously, only single clicks were recorded, vocal explanations were transcribed only as monolithic text without timestamp alignment, and manual interventions were lost once the session ended, forcing the system to encounter the same blockers repeatedly.

### Decision
Implemented end-to-end Simultaneous Voice + Multi-Action recording with database-backed self-healing:
1. **Multi-Action Event Capture in `HITLPlugin` (`hitl_plugin.py`)**:
   - Injected real-time telemetry array (`window.__webai_telemetry`) and session clock (`window.__webai_observer_start`).
   - Added event listeners for `click` (with modal UI shielding), `type` (debounced 400ms across input, textarea, contenteditable), `drag_and_drop` (HTML5 drop and mousemove fallback capturing source/target locators and coordinates), and `scroll_page` (debounced 350ms accumulating wheel deltas).
   - In the `#webai-hitl-resume-btn` click handler, added active element check (`document.activeElement`) to flush uncommitted inputs before resolving `resumeWebAI`.
   - Captured simultaneous audio via `AudioRecorder`, transcribed segments via `ACTIVE_TRANSCRIBER.transcribe_segments()`, and temporally aligned voice explanations to each discrete step using `AudioAligner`.
2. **MSSQL Learned Memory Store (`webai_api_server`)**:
   - Added `HITLMemory` model in `models.py` with `id`, `url_pattern`, `domain`, `skill_name`, `automation_id`, `blocker_context`, `voice_context`, `dom_excerpt`, `learned_steps_json` (JSON), `created_at`, and `created_at_ist` computed column.
   - Added Pydantic schemas in `schemas.py` and CRUD operations in `crud.py` prioritizing exact `url_pattern` matches followed by `domain` fallback.
   - Added `POST /hitl-memory` and `GET /hitl-memory` API endpoints in `main.py` with optional authentication via `get_optional_user`.
   - Created database migration script `migrate_hitl_memory.py` registered in `init_db.py`.
3. **Modular Helper & Local Fallback (`hitl_memory_store.py`)**:
   - Built `save_hitl_memory(...)` and `lookup_hitl_memory(...)` calling central API server with graceful local JSON fallback at `skills/hitl_memory.json` on network/server errors.
4. **Playback Support & Fallback Helpers**:
   - Implemented `drag_and_drop_with_fallback` in `fallback_helpers.py` with locator `drag_to` and coordinate mouse emulation fallback.
   - Added `scroll_wheel` in `playwright_actions.py` and dispatched in `ai.py` and Guided Server.
5. **Voice+DOM Self-Healing in Guided, Freeform, and SkillExecutor**:
   - Guided & Freeform Server (`local_webai_server_guided.py`): Consolidated `_normalize_history_step` to preserve multi-action telemetry, added `_try_learned_recovery` triggered on consecutive action failures / stuck loops, and automatically saved learned memory post-HITL.
   - `SkillExecutor` (`skill_executor.py`): Stored `recipe_path`, supported `drag_and_drop` and `scroll_page`, and implemented `_handle_stuck_recovery` on action failures and `SemanticVerificationError` (checking learned memory first, falling back to HITL, and updating the recipe file on disk).

### Impact
- **Positive:** Automations autonomously self-heal from previous human interventions without prompting the user a second time; multi-action human interventions and speech are preserved with millisecond temporal alignment.
- **Verification:** Unit and integration tests in `webai_local_server/tests/test_hitl_memory_and_multi_action.py` (6/6 PASS) and full regression suite (66/66 PASS).

---

## Decision 26: Multi-Backend Database Layer (Supabase PgBouncer + Legacy MSSQL) & Dynamic `SystemSetting` Runtime Config

**Date:** 2026-12-05
**Status:** Implemented ✅

### Context
The API server previously hardcoded `mssql+pyodbc:///?odbc_connect=...`, set `echo=True`, relied on MSSQL-specific `server_default=FetchedValue()` computed columns (`*_ist`) that break PostgreSQL inserts, left CORS wide open (`["*"]`), lacked rate limiting, and required server restarts to tune Vision LLM providers, timeouts, and guardrails.

### Decision
1. **Multi-Backend `database.py`:** Normalized `postgres://` / `postgresql://` URLs to `postgresql+psycopg2://` while preserving `sqlite://` and legacy MSSQL ODBC strings; configured `NullPool`, `pool_pre_ping=True`, and `sslmode` when PgBouncer (`:6543/` or `USE_PGBOUNCER=true`) is active; gated `echo` via `DB_ECHO` (default `false`).
2. **Dialect-Safe `models.py`:** Replaced unconditional `FetchedValue()` on `*_ist` columns with `_ist_column()` (preserving `FetchedValue()` on MSSQL and using `nullable=True` + Python IST default on PostgreSQL/SQLite), added composite indexes on `execution_history(automation_id, status)` and `hitl_learned_memory(domain, url_pattern)`, and introduced `SystemSetting`.
3. **Runtime Settings & API Security:** Added `GET /settings` and `PUT /settings` backed by `get_or_seed_settings` / `upsert_settings` with 12 industrial defaults, added `slowapi` rate limiting (`120/minute`), and restricted CORS via `CORS_ORIGINS`.

### Impact
- Enables seamless migration to Supabase PostgreSQL + PgBouncer transaction pooling while remaining backward-compatible with MSSQL and SQLite test environments.
- Dependencies added to `webai_api_server/requirements.txt`: `psycopg2-binary==2.9.9`, `slowapi==0.1.9`, `google-cloud-storage==2.16.0`.

---

## Decision 27: Corporate LDAP / SSO (Supabase Auth) & Role-Based Access Control (RBAC) in Dashboard

**Date:** 2026-12-05
**Status:** Implemented ✅

### Context
The WebAI Dashboard previously supported only local username/password or raw `X-API-Key` authentication with no role separation (`OPERATOR` vs `DEVELOPER` vs `ADMIN`) and no UI to manage Phase 1 runtime settings (`GET/PUT /settings`).

### Decision
1. **Supabase Auth SSO Proxy (`dashboard_server.py`):** Added `POST /api/auth/sso-login` forwarding `{email, password}` to `{SUPABASE_URL}/auth/v1/token?grant_type=password`, extracting `user_metadata` (`full_name`, `role`, `department`, `ldap_dn`), and mapping an upstream API key (`WEBAI_DEFAULT_API_KEY` fallback).
2. **RBAC Dependency (`require_role`):** Added header/JWT-claim inspection (`X-User-Role` or Bearer JWT `user_metadata.role`) enforcing `OPERATOR` (read/run), `DEVELOPER` (+ synthesize/import/record), and `ADMIN` (+ delete automations/skills and `PUT /api/settings`). Legacy calls omitting SSO headers resolve to `ADMIN` to preserve existing API-key workflows and tests.
3. **Dashboard SPA Controls:** Added Corporate SSO tab with demo quick-fill chips, header identity/role/LDAP DN badge, visual RBAC button gating, and a System Settings modal wired to `GET/PUT /api/settings`.

### Impact
- Enterprise operators, developers, and admins receive scoped capabilities in both UI and backend APIs while keeping legacy local workflows intact.

---

## Decision 28: Stateless Artifact `StorageAdapter` (GCS + Local) & Unified `VisionLLMRouter`

**Date:** 2026-12-05
**Status:** Implemented ✅

### Context
Skill recipes and playback step files were tied exclusively to local disk paths (blocking stateless Cloud Run scaling), while `local_webai_server_guided.py` supported only static `.env`-configured `ollama` and `kimi_k3` providers with hardcoded/startup-only round and timeout caps.

### Decision
1. **Stateless `StorageAdapter` (`webai_playwright/storage_adapter.py`):** Abstracted JSON/bytes CRUD and prefix listing across `local` filesystem and Google Cloud Storage (`webai-enterprise-artifacts-demo` default bucket), wired into `SkillSynthesizer.save_skill()` and `dashboard_server.py` (`list_skills`, `delete_skill_endpoint`, `run_automation_endpoint`).
2. **Unified `VisionLLMRouter` (`webai_local_server/vision_llm_router.py`):** Centralized multimodal screenshot + prompt routing across `gemini`, `kimi_k3`, `openai`, and `ollama`, driven by `fetch_runtime_settings()` (15s TTL cache on `GET /settings` with `.env` fallback).
3. **Guided Mode Preservation:** Wired live runtime settings into `local_webai_server_guided.py` (`handle_client` & `llm_plan_chat`) while leaving `plan_for_step()`'s 13-locator `LOCATOR_PRIORITY` fallback and LLM bypass completely unchanged.

### Impact
- Dashboard and AI servers can switch Vision LLM providers, round/HITL limits, timeouts, and GCS artifact storage live via the Dashboard Settings UI without restarting servers.

---

## Decision 29: Google Cloud Run Containerization, Headless Safeguards & Secret Manager Bootstrap

**Date:** 2026-12-05
**Status:** Implemented ✅

### Context
WebAI services were previously runnable only via local Windows scripts (`headless=False`, hardcoded localhost ports, local `.env` secrets) without container definitions or automated Cloud Run deployment.

### Decision
1. **Three-Tier Dockerfiles + `.dockerignore`:** Added `webai_api_server/Dockerfile` (`python:3.11-slim`, `$PORT` binding), `webai_local_server/Dockerfile` + `start_cloud_services.py` (co-hosting AI Brain `:8765` and Dashboard `:${PORT:-8080}` with `PYTHONPATH` including `webai_playwright_python`), and `webai_playwright_python/Dockerfile` (`mcr.microsoft.com/playwright/python:v1.48.0-jammy`).
2. **Environment-Aware Headless Safeguard:** Added `resolve_headless_mode()` in `skill_executor.py` so Linux containers without `$DISPLAY` or `WEBAI_HEADLESS=true` launch headless automatically while local desktops stay interactive (`headless=False`).
3. **GCP Deployment Automation (`scripts/deploy_gcp_cloudrun.{ps1,sh}`):** Syncs secrets silently to GCP Secret Manager and deploys `webai-api-server` (`max-instances 5`, `min-instances 0`) and `webai-dashboard-brain` (`max-instances 3`, `min-instances 0`, `--session-affinity`) to `asia-south1` under project `webai-browseruse`.

### Impact
- Full platform is Cloud Run deployment-ready with bounded autoscaling/cost caps and zero regressions to local desktop workflows.

---

## Decision 30: Concurrency-Safe Cold-Start Settings Seeding & Enterprise Demo Readiness Verification

**Date:** 2026-12-05
**Status:** Implemented ✅

### Context
Under 25-worker concurrent load against a fresh database, simultaneous `GET /settings` requests could race to seed the 12 default `SystemSetting` rows and collide on the unique `key` constraint (`IntegrityError`). Additionally, executive demo documentation and an end-to-end Phase 1–5 verification suite were needed before client handoff.

### Decision
1. **Concurrency-Safe Settings Seeding (`webai_api_server/crud.py`):** Caught `IntegrityError` on `db.commit()` inside `get_or_seed_settings()`, rolling back and re-querying the committed rows so concurrent cold-start bursts never return HTTP 500.
2. **Phase 5 Verification & Runbook:** Authored `test_phase5_enterprise_load_and_demo.py` (50-request concurrency + `slowapi` 429 check, SSO/RBAC matrix, live LLM/GCS hot-swap, zero-token guided invariant, and secret scan) alongside `CLIENT_DEMO_RUNBOOK.md` documenting live Cloud Run URLs, Supabase PgBouncer `:6543`, and GCS bucket `webai-enterprise-artifacts-demo`.

### Impact
- Full Phase 1–5 enterprise cloud roadmap verified end-to-end with zero test failures.

---

## Decision 31: Dashboard Autonomous AI Prompt Execution & Cloud Run Chromium Bundling

**Date:** 2026-12-06
**Status:** Implemented ✅

### Context
The Dashboard previously only launched pre-recorded automations (`run_from_task_txt_guided.py`) or synthesized skills, while `webai_local_server/Dockerfile` lacked the Playwright runner scripts, Chromium browser binary, and default `TOKEN` required to run `run_autonomous.py` headlessly inside Cloud Run.

### Decision
1. **Cloud Run Chromium & Runner Bundling (`webai_local_server/Dockerfile`):** Copied `run_autonomous.py`, `run_from_task_txt_guided.py`, `run_skill.py`, and `dash_synthesize.py` into `/app/webai_playwright_python/`, installed `playwright` + Chromium (`playwright install --with-deps chromium`), and set default `TOKEN=cloud-session-token` and `WEBAI_HEADLESS=true`.
2. **Non-Interactive Skill Auto-Save (`run_autonomous.py`):** Added `WEBAI_SAVE_SKILL_NAME` env var handling to call `save_synthesized_skill(...)` automatically without blocking on `input()`.
3. **Dashboard Endpoint & SPA Modal (`dashboard_server.py`, `index.html`, `app.js`, `styles.css`):** Added `POST /api/automations/autonomous` (RBAC `DEVELOPER`/`ADMIN`) and the `✨ Run AI Prompt` modal (`#autonomousModal`).

### Impact
- Developers and Admins can launch plain-English autonomous AI tasks directly from the Cloud Run Dashboard UI and optionally save successful runs as reusable skills.

---

## Decision 32: UiPath-Style Distributed Control Plane & Remote Worker Agent Architecture

**Date:** 2026-12-08
**Status:** Implemented ✅

### Context
Running Playwright solely inside the Cloud Run container limits desktop/intranet visibility and shares container RAM/CPU across concurrent jobs. An unattended/attended Remote Worker Agent pattern (like UiPath Orchestrator + Robot) was needed so Windows PCs and external VMs can register outbound over HTTPS/WSS (`443`), stream live telemetry/CDP frames on demand, reuse the Cloud Run AI Brain without exposing port `8765`, and upload recordings/exports back to GCS without requiring GCP credentials on worker machines.

### Decision
1. **Modular Worker Hub (`webai_local_server/webai_dashboard/worker_hub.py`, Rule 9 Isolation):** Implemented `WorkerRegistry` & `WorkerConnection` managing worker auth (`WORKER_API_KEY` with `WEBAI_DEFAULT_API_KEY` fallback), atomic `online` -> `busy` -> `online` reservation to eliminate double-dispatch races, a bounded single-slot latest-frame buffer (`Dict[int, bytes]`), viewer-count-gated `stream_control` toggling (`enabled: true/false` only when MJPEG viewers exist), and optional 20s-debounced Supabase `worker_machines` upserts.
2. **Remote Run Tracking (`webai_local_server/webai_dashboard/process_manager.py`):** Added `RemotePlaybackRun` matching `PlaybackRun` (`run_id`, `automation_id`, `execution_id`, `status`, `elapsed_sec`, `logs`, `append_log()`, `to_dict()`), `reserve_run_id()`, `register_remote_run()`, and non-blocking `complete_remote_run()` so `/api/runs`, `/api/runs/{id}/live`, `/api/runs/{id}/stop`, and `_persist_run_logs()` work uniformly across Cloud Run and remote workers.
3. **Control Plane Endpoints & AI Bridge (`webai_local_server/webai_dashboard/dashboard_server.py`):** Added `GET /api/machines`, `@app.websocket("/ws/worker")`, `@app.websocket("/ws/ai-bridge")` (WSS `443` tunnel to internal `127.0.0.1:8765/api`), `POST /api/runs/{run_id}/artifacts` (worker-authenticated multipart upload to local disk + GCS), `target_machine_id` dispatch + `409 Conflict` guards + sliding-window rate limiting on run/artifact endpoints, and on-demand MJPEG relay in `/api/runs/{run_id}/stream.mjpg`.
4. **Standalone Worker Agent & Deployment (`worker/webai_worker.py`, `worker/requirements.txt`, `worker/.env.example`, `scripts/deploy_gcp_cloudrun.{ps1,sh}`):** Built outbound WSS worker agent with `2s -> 30s` exponential backoff, 10s `psutil` heartbeats, `WEBAI_WS_URL` routed through `/ws/ai-bridge`, `MAX_STEPS=25` guardrail, gated `live_frame` streaming, `stop_run` termination, and multipart artifact/export uploads; updated GCP deploy scripts to optionally sync `WORKER_API_KEY` to Secret Manager.
5. **Core Engine Untouched:** Preserved `local_webai_server_guided.py` core loops and 13-tier `LOCATOR_PRIORITY` without modification.

### Impact
- Users can select **Cloud Run (Built-in)** or any connected Windows/Linux worker machine directly from the Dashboard SPA (`#targetMachineSelect`) with real-time CPU/RAM telemetry, live video/log streaming, and zero-GCP-credential artifact persistence to GCS.

---

## Decision 33: Non-Interactive Runner Guard & `task-complete` Extracted Artifact Propagation

**Date:** 2026-12-09
**Status:** Implemented ✅

### Context
Two runtime blockers surfaced in distributed worker executions via `/ws/ai-bridge`:
1. `webai_playwright_python/run_autonomous.py` prompted `input()` after `save_job_output()` whenever `WEBAI_SAVE_SKILL_NAME` was unset, causing headless/remote worker subprocesses (`worker/webai_worker.py`) to hang indefinitely.
2. When the Cloud Run AI Brain (`local_webai_server_guided.py`) wrote extraction files (`.xlsx`/`.docx`/`.csv`/`.txt`) during `extract_text`, `extract_table`, `extract`, or `done` summary auto-export, those files lived on the Cloud Run container filesystem rather than the remote worker's `CLIENT_DIR`, preventing `collect_and_persist_exports()` and `upload_run_artifacts()` from uploading them to GCS. (Additionally, two local `import os` statements inside `exec_action()` shadowed module-level `os` and caused `UnboundLocalError` in `done` auto-export.)

### Decision
1. **Non-Interactive Input Guard (`run_autonomous.py`, `worker/webai_worker.py`):** Checked `WEBAI_NON_INTERACTIVE` (`1`/`true`/`yes`) or non-TTY `sys.stdin` in `run_autonomous.main()` to skip `input()` prompts when `WEBAI_SAVE_SKILL_NAME` is unset; configured `RemoteWorkerAgent._execute_job()` to inject `WEBAI_NON_INTERACTIVE="1"` and `stdin=subprocess.DEVNULL`.
2. **Inline Base64 & Structured Data Propagation (`local_webai_server_guided.py`):** Initialized `session_extracted_files` and `session_extracted_data` in `handle_client()`, recorded extracted values and resolved file paths across `extract`, `extract_text`, `extract_table`, and `done` summary auto-export (removing the shadowed local `import os` statements), and attached `extracted_files` (`<= 10 MB` base64 payloads) + `extracted_data` onto `task-complete` via `_attach_extracted_artifacts()`. Preserved 13-tier `LOCATOR_PRIORITY` untouched.
3. **Client Artifact Materialization (`webai_playwright_python/webai_playwright/ai.py`):** Added `_materialize_task_complete_artifacts(page, completion)` invoked inside `ai()` on `task-complete` to merge `extracted_data` into `page.__extracted_data__`, write `CLIENT_DIR / safe_filename`, and mirror the first export per extension to `CLIENT_DIR / "recordings" / f"run_{run_id}_export{ext}"` when `WEBAI_RUN_ID` is set.

### Impact
- Remote worker jobs exit cleanly without hanging on stdin and automatically mirror Cloud Run-generated extraction files back to local `CLIENT_DIR`, `recordings/`, and GCS.

---

## Decision 34: WebSocket Keepalive Hardening, Graceful `/ws/ai-bridge` Close & `_target_locator` Await Fix

**Date:** 2026-12-09
**Status:** Implemented ✅

### Context
Remote worker executions over Cloud Run's `/ws/ai-bridge` tunnel encountered `websockets.exceptions.ConnectionClosedError: no close frame received or sent` when long-running OpenRouter LLM calls or HITL voice turns exceeded default 20s ping timeouts, or when the upstream server closed immediately after sending `task-complete`. Separately, `select_smart()` and `select_search_smart()` in `playwright_actions.py` called `async def _target_locator()` without `await`, emitting `RuntimeWarning: coroutine '_target_locator' was never awaited` and causing menu/dropdown clicks to fall into recovery loops.

### Decision
1. **Client Keepalive & Send Retry (`webai_playwright_python/webai_playwright/websocket_client.py`):** Configured `websockets.connect(url, max_size=None, ping_interval=20, ping_timeout=120, close_timeout=10)` in `get_ws()` and added a single reconnect-and-retry guard in `send_message()` on `ConnectionClosed`.
2. **Bridge Tunnel Keepalive & Flush (`webai_local_server/webai_dashboard/dashboard_server.py`):** Configured upstream `websockets.connect(upstream_url, max_size=None, ping_interval=20, ping_timeout=120, close_timeout=10)` in `ai_bridge_websocket()`, drained buffered upstream frames before cancelling pending tasks, and closed the client `WebSocket` cleanly with `code=1000` in `_upstream_to_client()`.
3. **Post-Completion Tolerance (`webai_playwright_python/webai_playwright/ai.py`):** Caught `websockets.exceptions.ConnectionClosed` around `listen(task_id, handler)` in `ai()` and returned `completion` cleanly whenever `completion.get("type") == "task-complete"` had already been received.
4. **Coroutine Await Fix (`webai_playwright_python/webai_playwright/playwright_actions.py`):** Updated `select_smart()` and `select_search_smart()` to use `dropdown = (await _target_locator(page, target)).first`. Preserved `local_webai_server_guided.py` and 13-tier `LOCATOR_PRIORITY` untouched.

### Impact
- Eliminates premature WebSocket keepalive drops and post-`task-complete` close errors over `/ws/ai-bridge`, and removes the unawaited `_target_locator` coroutine failure in smart dropdown selection.

---

## Decision 35: Export Metadata Reconciliation & Null `execution_id` Finalization UX

**Date:** 2026-12-20
**Status:** Implemented ✅

### Context
In multi-format extractions (`run-9763245`), `collect_and_persist_exports()` sorted candidates solely by `mtime`, picking a trailing `.docx` summary into `output.json` while `find_latest_export_file()` uploaded `.xlsx` to `recordings/run_{run_id}_export.xlsx`, causing `_resolve_export_meta()` to return stale `.docx` metadata. Additionally, autonomous remote runs with `execution_id=None` could leave stale `state.trackedRuns` polling or `"Waiting for..."` placeholders in the Dashboard UI after `run_finished`.

### Decision
1. **Format Priority & Reconciliation (`job_recorder.py`, `dashboard_server.py`):** Ranked export candidates in `collect_and_persist_exports()` by `(".xlsx", ".csv", ".docx", ".txt")` then newest `mtime`; updated `upload_run_artifacts()` to reconcile `run_{run_id}_output.json["export_file"]` locally and in GCS to match the uploaded export (removing stale conflicting extension files); updated `_resolve_export_meta()` to verify `rel_path` existence before returning `output.json` metadata.
2. **Remote Run & Null `execution_id` Finalization (`process_manager.py`, `dashboard_server.py`, `app.js`):** Added `task_summary` to `RemotePlaybackRun`, fallback `output.json` persistence in `_persist_run_logs()`, `output_data` ID fallback in `get_run_live()`, and `app.js` cleanup for stale/completed `trackedRuns`, `(e.live_status || e.status) === "running"` polling, and post-completion modal empty states.

---

## Decision 36: Remote Worker Recording Policy & Missing-Video Diagnostics

**Date:** 2026-12-20
**Status:** Implemented ✅

### Context
`RemoteWorkerAgent._execute_job()` did not explicitly configure `WEBAI_RECORDING_MODE` or `WEBAI_RETENTION_DAYS`, causing remote runs to fall back to `job_recorder.py`'s `failed_only` default and omit `.webm` recordings on successful runs without diagnostic logs.

### Decision
1. **Worker Recording Defaults (`worker/webai_worker.py`, `worker/.env.example`):** Parsed `self.recording_mode` (`WEBAI_RECORDING_MODE`, default `"all_jobs"`) and `self.retention_days` (`WEBAI_RETENTION_DAYS`, `>= 1`, default `7`) in `RemoteWorkerAgent.__init__()`, passed them into `child_env` in `_execute_job()` (honoring `job_msg` overrides), and documented both in `worker/.env.example`.
2. **Upload Diagnostics (`upload_run_artifacts()`):** Logged a clear warning when `recordings/run_{run_id}.webm` is absent prior to multipart upload.

---

## Decision 37: Least-Privilege Cloud Run Service Accounts, IAM, Lifecycle & Security Env Drift Guard

**Date:** 2026-12-21
**Status:** Implemented ✅

### Context
Redeploying `webai-api-server` and `webai-dashboard-brain` without explicit `--service-account`, per-secret/bucket IAM bindings, lifecycle rules, `CORS_ORIGINS`, and `WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK=false` risked drifting back to overly broad default compute permissions or insecure fallback flags.

### Decision
1. **Dedicated Service Accounts (`scripts/deploy_gcp_cloudrun.{ps1,sh}`):** Added `ApiServiceAccount` (`webai-api-sa@<project>.iam.gserviceaccount.com`) and `DashboardServiceAccount` (`webai-dashboard-sa@<project>.iam.gserviceaccount.com`) and passed `--service-account` to both `gcloud run deploy` commands.
2. **Least-Privilege Secret & Bucket IAM + Optional Lifecycle Sync:** Bound `roles/secretmanager.secretAccessor` on `WEBAI_DATABASE_URL` and `WEBAI_ENCRYPTION_KEY` solely to `ApiServiceAccount`, bound the dashboard/AI secrets solely to `DashboardServiceAccount`, bound `roles/storage.objectUser` on `gs://<BucketName>` to `DashboardServiceAccount`, and applied `lifecycle_artifacts.json`, `lifecycle_build.json`, and `lifecycle_cloudbuild_logs.json` when present in `RepoRoot` or cwd.
3. **Explicit Dashboard Security Env Vars:** Added `WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK=false` and `CORS_ORIGINS` (default `"http://localhost:8080,http://127.0.0.1:8080"`, passed via `gcloud`'s `^@^` custom delimiter) to `webai-dashboard-brain`.

---

## Decision 38: Dashboard CORS Restriction, Server-Side Supabase JWT Verification & Skill Execute Auth Guard

**Date:** 2026-12-21
**Status:** Implemented ✅

### Context
`dashboard_server.py` previously configured `allow_origins=["*"]` with `allow_credentials=True`, trusted `X-User-Role` headers and unsigned JWT payloads unconditionally, defaulted missing auth headers to `ADMIN`, and exposed `POST /api/skills/execute` without checking `X-API-Key`.

### Decision
1. **CORS Hardening (`_parse_cors_origins`):** Parsed `CORS_ORIGINS` (default `"http://localhost:8080,http://127.0.0.1:8080,https://webai-dashboard-brain-121130827270.asia-south1.run.app"`) and set `allow_credentials=False` whenever `"*"` is present.
2. **Server-Side Supabase Verification & Fail-Closed RBAC (`_is_test_mode`, `_verify_supabase_bearer_token`, `_resolve_user_role`):** In non-test/production mode, ignored `X-User-Role`, verified Bearer tokens against `{SUPABASE_URL}/auth/v1/user` (`apikey=SUPABASE_ANON_KEY`, 60s SHA-256-keyed TTL cache, specific exception handling, `401` on invalid tokens), and gated legacy `ADMIN` fallback behind `WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK` (default `"false"`, failing closed to `"OPERATOR"` / `403`). Preserved `_is_test_mode()` compatibility for existing pytest suites.
3. **API-Key Guard (`execute_skill_endpoint`):** Required `_require_api_key(x_api_key)` on `POST /api/skills/execute`.

---

## Decision 39: Playwright MCP-Inspired Enhancements (Storage State, Native Actions, Failure Telemetry & Opt-In ARIA Mode)

**Date:** 2026-12-24
**Status:** Implemented ✅

### Context
To bring Playwright MCP-style reliability and diagnostics into autonomous/scheduled browser runs without disturbing guided-mode playback or the 13-tier `LOCATOR_PRIORITY` cascade, four additive capabilities were scoped across non-overlapping tracks: reusable authenticated browser state, native dialog/upload/hover actions, HTTP/console failure diagnostics, and optional ARIA-tree context in freeform mode.

### Decision
1. **Opt-In Session `storage_state.json` Persistence (`job_recorder.py`, `skill_executor.py`):** Kept default OFF (`resolve_storage_state_config`), stored under `<client_dir>/sessions/<slug>/storage_state.json` outside `recordings/` retention pruning, passed to `browser.new_context()` only when valid JSON dict, and saved atomically pre-close only on `success=True`.
2. **Native Client Actions (`playwright_actions.py`, `ai.py`):** Added `hover`/`hover_by_text`/`hover_target`, `file_upload` (`set_input_files` with `expect_file_chooser` fallback and path/root containment validation), and self-detaching `handle_dialog` wired strictly inside `ai._dispatch_command`.
3. **Failure-Only HTTP 4xx/5xx & Console Telemetry (`job_recorder.py`, `run_autonomous.py`, `run_from_task_txt_guided.py`):** Attached bounded (`deque` max 50, timeline max 100), PII-sanitized `PageTelemetryCollector` listeners and omitted `"telemetry"`/`"timeline"` on successful runs so normal `run_{id}_output.json` payloads stay clean.
4. **Option A + Option B Cascade for `aria_snapshot` Freeform Mode (`ai.py`, `local_webai_server_guided.py`):** Kept `aria_snapshot_mode` strictly opt-in (default `False`), added live Playwright native `getAriaSnapshot` RPC (`active_page.locator("body").aria_snapshot(timeout=timeout_ms)` with graceful degradation to `None`) in `ai._dispatch_command`, and configured `handle_client` to try `getAriaSnapshot` first before falling back to `_JS_ARIA_SNAPSHOT_SCRIPT` (`executeScript`) and finally `_compact_context`, leaving guided mode and all 13 tiers of `LOCATOR_PRIORITY` untouched.

---

## Decision 40: Playwright MCP Parity 2.0 (Deterministic ARIA Refs, Multi-Tab/History/Resize, Mid-Run Telemetry & Isolated PDF/Screenshot Export)

**Date:** 2026-12-25
**Status:** Implemented ✅

### Context
To complete Playwright MCP parity for freeform planning and runtime browser control without introducing file collisions or disturbing `fallback_helpers.py`, `guided_mode`, or the 13-tier `LOCATOR_PRIORITY`, four isolated capabilities were implemented under sequential locking on `ai.py`.

### Decision
1. **Deterministic ARIA Element Refs (`local_webai_server_guided.py`):** Added `annotate_aria_snapshot_refs` and `resolve_action_ref` mapping `[ref=eN]` per round before `max_chars` truncation, with clean stale-ref `RuntimeError` recovery (`force_fresh_snapshot`) and zero edits to `fallback_helpers.py`, `guided_mode`, or `LOCATOR_PRIORITY`. Client-side `.nth()` consumption was intentionally deferred to keep track isolation clean.
2. **Tracked Active Tab, History & Resize Controls (`playwright_actions.py`, `ai.py`):** Tracked `_webai_active_page` and `_webai_known_pages` on `page.context` in `get_active_page` (checking `is_closed_fn() is True` so mock pages stay live while externally opened `target="_blank"` popups still auto-focus `pages[-1]`), adding `tab_list`/`tab_new`/`tab_select`/`tab_close`, `go_back`/`go_forward`/`reload`, and `resize`. Kept `fallback_helpers._get_active_page` untouched in this pass.
3. **Read-Only Mid-Run Telemetry (`job_recorder.py`, `ai.py`):** Added `PageTelemetryCollector.recent_snapshot` and `get_recent_telemetry(page, limit=25)` returning sliced shallow copies so failure buffers and passing-run `run_*_output.json` omission stay intact.
4. **Isolated Media Export Module (`export_media.py`, `ai.py`, Rule 9):** Isolated `save_page_pdf` and `take_page_screenshot` with strict root containment (`allowed_roots` / `WEBAI_EXPORT_ROOT` / `<CLIENT_DIR>/recordings`), `10 MiB` base64 cap, and lazy dispatch inside `ai._dispatch_command`.
5. **Client `nth` Disambiguation & Separate 2xx–5xx Network Log (`playwright_actions.py`, `job_recorder.py`, `ai.py`):** Added opt-in `nth: Optional[int] = None` on `click_by_role`/`type_by_role`/`wait_for_role` (strictly forwarding non-`None` `nth` via `_optional_nth_kwargs` so legacy mocks remain compatible) and a separate bounded `network_requests` deque (`maxlen=100`) queryable via `get_network_requests` / `getNetworkRequests` without altering failure-only `http_errors` or `run_*_output.json`.

---

## Decision 41: Multi-User-Safe External MCP Gateway Wrapper (`webai_mcp_server.py`)

**Date:** 2026-12-25
**Status:** Implemented ✅

### Context
External MCP clients (Claude Desktop, Cursor, Cline, Roo Code) should not invoke Playwright helpers directly inside a long-lived MCP server process with shared `page`, `ref_map`, or default output files (`extracted_data.txt`), which would race across concurrent users.

### Decision
1. **Isolated Thin Gateway (`webai_mcp_server.py`, Rule 9):** Created `WebAIMCPGateway` and `HttpOrchestratorRunner` completely decoupled from `ai.py`, `playwright_actions.py`, `job_recorder.py`, and `local_webai_server_guided.py`.
2. **Per-Task Isolation & Semaphore Cap:** Assigned a fresh `task_<hex>` ID and isolated `TaskRecord` per call, bounded dispatch via `asyncio.Semaphore(WEBAI_MCP_MAX_CONCURRENCY)` (default `5`), and strictly validated `task`, `url`, `task_id`/`session_id`, and scoped artifact paths.
3. **Optional `mcp` SDK Compatibility (Rule 5):** Because `mcp` is not yet in `requirements.txt` or `.venv`, `create_mcp_server()` dynamically binds official `FastMCP` (`stdio` / `streamable-http` / `sse`) when `mcp` is installed and falls back cleanly to `FallbackMCPGatewayServer` so core gateway logic and TDVC suites run without unapproved `pip install` changes.

---

## Decision 42: Per-Site Timeout/Wait Profiles, HITL Checkpointed Downloads & Skill Action Dedup

**Date:** 2026-12-25
**Status:** Implemented ✅

### Context
Sites vary widely in initial page-load latency, post-tab-switch AJAX settle behavior, and file download durations, while autonomous exploratory loops can leave consecutive duplicate clicks/types or redundant `open(url)` restarts in `action_history` prior to skill synthesis.

### Decision
1. **Isolated Config & Checkpointed Download Module (`site_config.py`, Rule 9):** Resolved settings cleanly in 6 layers (`DEFAULT_SITE_CONFIG` -> `default` -> parent domain -> exact host -> `action_type=="download"` -> step override) without raising on corrupt profiles/URLs, and added `wait_for_download_with_hitl` using `asyncio.wait` slices so HITL `continue`/`stop` prompts never prematurely cancel downloads and only return `suggested_timeout_ms` for explicit human approval.
2. **Post-Tab-Switch Settlement (`skill_executor.py`):** Extracted `_switch_to_newest_tab` to apply `wait_until` and best-effort `networkidle` (`networkidle_timeout_ms`) cleanly across both HITL and normal tab-switch paths.
3. **Skill Synthesis Deduplication (`run_autonomous.py`):** Added `clean_action_history` (collapsing redundant visited-URL `open`/`goto`/`navigate` steps and duplicate `(action, name, value, locators)` clicks/types per navigation epoch while preserving distinct actions and `extract_*` steps) before writing `recorded_steps.json` and `parameterized_steps`.

---

## Decision 43: Upgrades & Security Control Plane in Dashboard (`webai_dashboard`) with 5-Gate Sandbox & Golden E2E Baseline

**Date:** 2026-12-27
**Status:** Implemented ✅

### Context
Dependency upgrades and security auditing across WebAI's multiple runtime tiers (`webai_api_server`, `webai_local_server/webai_dashboard`, `webai_playwright_python`, `worker`) needed centralized visibility, pre-commit/CI gating, vulnerability scanning, and blast-radius verification before applying upgrades — without modifying core browser execution or 13-tier `LOCATOR_PRIORITY` logic.

### Decision
1. **Commit & CI Security Gate (`.pre-commit-config.yaml`, `.github/workflows/security-gate.yml`):** Enforce `gitleaks` and `bandit` (`-ll -q`) locally via pre-commit and run blocking `security-gate` CI checks (`gitleaks`, `bandit -ll -r`, `pip-audit` across all tier `requirements.txt` files) without `continue-on-error: true` or `|| true`.
2. **Isolated Security Scanner Plugin (`security_scanner.py`, Rule 9):** Discover `pip-audit`, `bandit`, `trivy`, and `gitleaks` via `shutil.which(...)` with graceful degradation, read Trivy cache `metadata.json` (`DownloadedAt`), and normalize findings into `{source, severity, target, issue_id, fix_available, summary, action_type, tier}` sorted deterministically by severity.
3. **Self-Contained Golden E2E Site (`webai_playwright_python/tests/golden_site/`, `test_golden_baseline.py`):** Provide a local offline HTML/TXT fixture covering all 13 `LOCATOR_PRIORITY` strategies, `target="_blank"` tab switching, table extraction, file download, and deterministic `aria_snapshot` SHA-256 hashing (`baseline.json` schema).
4. **5-Gate Upgrade Sandbox (`upgrade_checker.py`):** Scan Python/Node.js/Playwright/tier packages, build an `ast` + optional `graphify-out/graph.json` impact map, and evaluate upgrades inside an ephemeral `git worktree` + disposable `uv` venv across 5 gates (Gate 1 Static/Import, Gate 2 Security CVE Gate, Gate 3 Pytest Diff, Gate 4 Golden E2E, conditional Gate 5 AI Triage). Lock `approve_upgrade()` behind `all_gates_green` (`UpgradeGateBlockedError` -> HTTP `409 Conflict`) and prepare changes on a branch without running `git commit`.
5. **Dashboard API & SPA Integration (`dashboard_server.py`, `static/{index.html,app.js,styles.css}`):** Expose `_require_api_key` + `require_role` protected routes (`/api/security/scan`, `/api/upgrades/scan`, `/api/upgrades/run`, `/api/upgrades/approve` [ADMIN only], `/api/upgrades/reject`) and an `"Upgrades & Security"` tab keeping all 6 core execution/locator files untouched.
6. **GitHub-Style Security Alert Dismissals & Shared Suppressions (`security_suppressions.json`, `scripts/check_bandit_with_suppressions.py`):** Persist dismissals in `security_suppressions.json` (pre-seeded with the 6 verified Bandit B104/B310 false positives) keyed by `(source, issue_id, target)` with GitHub reason sets (`false_positive`, `used_in_tests`, `wont_fix`, `mitigated` for SAST; `fix_started`, `inaccurate`, `not_used`, `no_bandwidth`, `tolerable_risk` for CVEs, requiring non-empty comments for `mitigated`/`tolerable_risk`), exposed via `GET/POST/DELETE /api/security/suppressions`, UI Dismiss/Restore controls + `Show Dismissed` toggle, and synced with `.pre-commit-config.yaml` and `.github/workflows/security-gate.yml` via `scripts/check_bandit_with_suppressions.py`.

---

## Decision 44: 5-Track Harness Engineering Upgrade (Default ARIA Snapshot + Search, Batch Form/Validation, Experience Store & SessionVars, Guardrails/Tracing, Offline Evaluator)

**Date:** 2026-12-28
**Status:** Implemented ✅

### Context
Freeform execution needed higher accuracy on long accessibility trees, fewer round trips on multi-field forms, persistent cross-domain lessons and session variables, defense-in-depth against untrusted web content and destructive actions, failure-only Playwright trace bundles, and an offline benchmark evaluator against `golden_site/` — all while keeping Guided Mode (`recorded_steps` LLM bypass), 13-tier `LOCATOR_PRIORITY`, and `fallback_helpers.py`/`recorder.py`/`playwright_actions.py`/`ai.py` untouched.

### Decision
1. **Isolated Helper Modules (Rule 9):** Implemented all five capabilities in standalone modules (`snapshot_search.py`, `form_batch_helper.py`, `experience_store.py`, `prompt_guardrails.py`, `harness_optimizer.py`) with dedicated TDVC `pytest` suites before wiring into the server loop.
2. **Default-ON `aria_snapshot` + `findInSnapshot` (`snapshot_search.py`, `local_webai_server_guided.py`):** Flipped `is_aria_snapshot_mode()` default to `True` with explicit opt-out (`WEBAI_ARIA_SNAPSHOT_MODE=false` or `options={"aria_snapshot_mode": False}`), retained the untruncated `[ref=eN]` tree per round in `current_full_aria_snapshot`, and exposed `findInSnapshot` returning matching context excerpts as observations.
3. **Batch `fill_form` & Post-Navigate `validatePage` (`form_batch_helper.py`, `local_webai_server_guided.py`):** Added `fill_form` short-circuiting on the first failed field so the server triggers `force_fresh_snapshot`, and wired best-effort `validate_page_post_navigate` after `goto` commands using existing `ai.py` `validatePage`.
4. **Domain Lessons & `SessionVars` (`experience_store.py`, `local_webai_server_guided.py`):** Added `skills/experience_lessons.json` + `skills/EXPERIENCE.md` deduplicated lesson storage, `SessionVars` (`set_var` + `{{var}}` substitution + `task-complete` persistence), domain lesson injection into Freeform prompts, and post-HITL `record_domain_lesson` hooks.
5. **Security Delimiters, Destructive Gate & Failure `trace.zip` (`prompt_guardrails.py`, `job_recorder.py`):** Wrapped page context in escaped `<untrusted_page_data source="...">` delimiters, gated mutating destructive actions (`delete`, `remove`, `pay`, `purchase`, `transfer`, `confirm order`, `deactivate`, `drop`) with `request_help` confirmation when unauthorized or `allow_destructive=False` (excluding non-mutating `hover`/read actions), and added Playwright `context.tracing` saving `recordings/run_{run_id}_trace.zip` only on failure or `recording_mode == "all_jobs"`.
6. **Offline Candidate Evaluator (`harness_optimizer.py`):** Added offline `git worktree` candidate evaluation on `golden_site/` with `finally:` cleanup and regression rejection in `compare_with_baseline()`.

---

## Decision 45: Evidence-gated Freeform search and private intervention (2026-12-30)

Use a conservative per-task ledger rather than increasing planner rounds. Single quoted searches with an explicit product/item-page price requirement use current search evidence, related title/heading terms, detail controls and matching currency extraction. These are heuristics, not proof of visual identity. Unrelated tasks keep normal planning. No hardcoded store selectors.

Resume is a checkpoint, not proof of learning. Freeform no longer executes legacy recovery sequences. Only a fixed overlay advisory may be promoted and suggested under matching evidence. Other candidate guidance is not injected. Guided/skill lookups filter private, empty and typed records. No historical migration or deletion. The autonomous runner disables session media for recognized authentication tasks; an unexpected later login cannot retroactively protect an already-recording context. No new dependencies.

## Future Decisions Pending

### Decision 25: Jira Integration Approach (Pending)
**Question:** How to integrate with Jira for ticket creation?
**Options:**
1. Direct Jira REST API calls from AI server
2. Webhook to external integration service
3. Store condition results in DB, separate worker creates tickets
**Status:** Awaiting user direction

### Decision 24: Variable Persistence Model (Pending)
**Question:** How should extracted variables persist across steps for condition checks?
**Options:**
1. In-memory dict (current: `page.__extracted_data__`)
2. Server-side variable context (sent with each command)
3. Database-backed variable store
**Status:** Awaiting user direction

## Related Documents
- `systemPatterns.md` — How these decisions manifest in code
- `progress.md` — Which decisions are implemented vs pending


---

## Decision 46: Playwright MCP Gap Parity Fleet (Network Mocking, Request Details & Live CDP Attach)

**Date:** 2026-12-30
**Status:** Implemented ✅

### Context
The 2026-12-30 WebAI-vs-Playwright-MCP comparison identified three remaining implementable capability gaps while confirming two alleged gaps as already closed (BYO-LLM via `vision_llm_router.py` OpenAI-compatible providers + external agents via `webai_mcp_server.py`). Codified as the multi-agent fleet contract in `.agents/workflows/playwright_mcp_gap_parity_fleet.md` (CTO → track agents → Integrator → QA → Doc, per Rule 7 TDVC and Rule 9 isolation). The user explicitly excluded the `browser_run_code_unsafe` escape hatch (RCE-equivalent) and required Track 2's `get_request_details` to fail closed for private/auth-marked runs (Decision 45 consistency).

### Decision
1. **Track 1 — `network_control.py` (new isolated module, `@net-mock-agent`):** `add_network_route` with full `browser_route` parameter parity (mock/abort/modify/passthrough modes, `resourceType` filtering, `bodyFile` containment-checked and size-capped, per-request re-read), `clear_network_routes` / `list_network_routes` with a weak-keyed per-context registry capped at 32 routes, and `set_network_state` (`browser_network_state_set` parity) via `context.set_offline`. All calls bridged sync/async (`_maybe_await`) for mock safety; documented deviations: `allowOrigin` decorates mocked responses only, missing/unreadable body files abort deterministically.
2. **Track 2 — `job_recorder.py` additive request-detail inspection:** `PageTelemetryCollector` gains `private_task` + bounded raw-response retention, `get_request_details` (1-based index, `part` selector, containment-guarded `filename` export), header redaction (`authorization`, `cookie`, `set-cookie`, …), secret-pattern body/post_data redaction (incl. JSON string values), `[binary N bytes]` degradation, and an additive `filter_regex` on `recent_network_requests`/`get_network_requests`. **Privacy contract:** private tasks never retain raw responses and `get_request_details` returns `{"ok": False, "privacy_blocked": True}`; `attach_page_telemetry(..., private_task=...)` plumbs the flag and `run_from_task_txt_guided.py` now mirrors `run_autonomous.py`'s skip-telemetry-for-private behavior.
3. **Track 4 — `browser_attach.py` (new isolated module, `@cdp-attach-agent`):** `resolve_attach_config()` (env `WEBAI_CDP_ENDPOINT`, default OFF) and `connect_attached_browser()` reusing the live browser's default context/first open page over `connect_over_cdp`. `finalize_job_recording` gains `attached_browser: bool = False` guard: attached contexts are never closed, failure screenshots and storage-state capture are skipped, and both runners gate `browser.close()` behind `if not attached:` (recording forced off in attach mode). Default path is byte-identical to before.
4. **Integrator (single locked pass):** `ai._dispatch_command` wires `mockNetworkRequest` / `setNetworkState` / `clearNetworkRoutes` / `getNetworkRequestDetails` (+ snake_case aliases, lazy imports, camelCase argument mapping), and `local_webai_server_guided.py` adds prompt exemplars 23–25 plus an `exec_action` gate mirroring `allow_destructive`: network actions forward to the client only when `network_actions_enabled(options)` (`options["allow_network_mock"] is True` or env `WEBAI_ALLOW_NETWORK_MOCK` truthy; explicit False always fails closed; new helpers `is_network_control_action` / `network_actions_enabled` / `NETWORK_CONTROL_DISABLED_OBSERVATION` in `prompt_guardrails.py`). Guided mode, `fallback_helpers.py`, `recorder.py`, and the 13-tier `LOCATOR_PRIORITY` are untouched.
5. **QA:** TDVC suites `test_network_control.py` (`15 passed`), `test_network_request_details.py` (`8 passed`), `test_browser_attach.py` (`7 passed`), `test_network_integrator.py` (`6 passed`) plus pre-existing telemetry suites (`19 passed`) and client core units (`18 passed`). One stale fixture corrected: `test_dashboard_api.py::test_failure_traceback_and_screenshot_diagnostics` used an auth-marked task ("Click Login") that Decision 45 legitimately silences (recording off); the fixture task was changed to a non-auth phrase per the Decision 44 precedent for updating legacy fixtures to intentional behavior — assertions untouched.

- `activeContext.md` — Current open questions