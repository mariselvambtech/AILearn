import json
import re
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent.parent
TMP_DIR = ROOT / ".understand-anything" / "tmp"
INTERMEDIATE_DIR = ROOT / ".understand-anything" / "intermediate"

TAG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
VALID_COMPLEXITIES = {"simple", "moderate", "complex"}

# Domain-specific metadata keyed by exact node ID
NODE_META: Dict[str, Tuple[str, List[str], str]] = {
    # ======================== BATCH 0: FILES ========================
    "file:webai_playwright_python/run_from_task_txt.py": (
        "CLI runner that reads natural-language instructions from generated_task.txt, preloads any initial URL, and executes the task via standard ai() mode.",
        ["cli-runner", "task-execution", "playwright-client", "natural-language"],
        "simple",
    ),
    "file:webai_playwright_python/run_from_task_txt_guided.py": (
        "Guided-mode CLI client that pairs generated_task.txt with recorded_steps.json and executes browser steps via local_webai_server_guided over WebSocket.",
        ["cli-runner", "guided-mode", "playwright-client", "three-tier-architecture"],
        "simple",
    ),
    "file:webai_playwright_python/run_skill.py": (
        "Interactive CLI runner that resolves synthesized skill JSON files, prompts for schema-defined runtime parameters, and replays skills via SkillExecutor.",
        ["cli-runner", "skill-execution", "parameter-prompting", "playwright-client"],
        "moderate",
    ),
    "file:webai_playwright_python/test_agentic_extraction.py": (
        "Pytest unit test suite verifying target resolution for extract_text and extract_table, Locator evaluation in extract_table_data, and _dispatch_command routing.",
        ["unit-tests", "data-extraction", "agentic-tools", "pytest"],
        "moderate",
    ),
    "file:webai_playwright_python/test_context_elements.py": (
        "Unit test verifying playwright_actions.get_interactive_elements invokes page.evaluate and returns structured element metadata.",
        ["unit-tests", "dom-inspection", "interactive-elements", "pytest"],
        "simple",
    ),
    "file:webai_playwright_python/test_e2e_dropdowns.py": (
        "Opt-in Playwright E2E test validating select_smart against native <select> and custom ARIA combobox dropdowns on tests_e2e_page.html.",
        ["e2e-tests", "dropdown-selection", "playwright-client", "pytest"],
        "simple",
    ),
    "file:webai_playwright_python/test_multi_tab.py": (
        "Unit test confirming _execute_command selects the active tab from browser context pages when multiple tabs are open.",
        ["unit-tests", "multi-tab", "command-execution", "pytest"],
        "simple",
    ),
    "file:webai_playwright_python/test_select_smart.py": (
        "Unit tests using fake Playwright page, locator, and keyboard stubs to verify select_smart across native selects and custom role-based listboxes.",
        ["unit-tests", "dropdown-selection", "locator-fakes", "pytest"],
        "moderate",
    ),
    "file:webai_playwright_python/test_webai.py": (
        "Core client unit test suite covering snapshot capture, _execute_command dispatch, WebSocket command responses, config URL derivation, and CDP fallbacks.",
        ["unit-tests", "websocket-protocol", "cdp-integration", "pytest"],
        "moderate",
    ),
    "file:webai_playwright_python/webai_playwright/__init__.py": (
        "Package initializer re-exporting ai, ai_sync, and close entrypoints from webai_playwright.ai.",
        ["package-init", "public-api", "playwright-client"],
        "simple",
    ),
    "file:webai_playwright_python/webai_playwright/ai.py": (
        "High-level WebAI Playwright entrypoint managing WebSocket task-start handshakes, DOM/screenshot snapshots, HITL fallback hooks, and command dispatch.",
        ["ai-orchestration", "websocket-client", "command-dispatch", "playwright-client"],
        "complex",
    ),
    "file:webai_playwright_python/webai_playwright/cdp.py": (
        "Chrome DevTools Protocol wrapper caching CDPSessions per page and providing DOM snapshots, layout metrics, content quads, and interactive element extraction.",
        ["cdp-protocol", "accessibility-tree", "dom-snapshot", "browser-automation"],
        "moderate",
    ),
    "file:webai_playwright_python/webai_playwright/config.py": (
        "Client configuration loader resolving TOKEN/AI_TOKEN, WebSocket host/protocol, logging flags, and task limits from environment variables and webai.config.json.",
        ["configuration", "environment-vars", "websocket-url", "client-settings"],
        "simple",
    ),
    "file:webai_playwright_python/webai_playwright/fallback_helpers.py": (
        "Self-healing 13-strategy locator fallback engine implementing prioritized click, type, select, drag-and-drop, table pagination extraction, and URL validation.",
        ["self-healing", "locator-fallback", "table-extraction", "playwright-actions"],
        "complex",
    ),
    "file:webai_playwright_python/webai_playwright/meta.py": (
        "Package metadata reader that caches and returns the package version parsed from pyproject.toml.",
        ["package-metadata", "versioning", "pyproject-reader"],
        "simple",
    ),
    "file:webai_playwright_python/webai_playwright/playwright_actions.py": (
        "Browser action execution layer translating AI commands into Playwright and CDP interactions, smart dropdown handling, semantic locators, extraction, and snapshots.",
        ["playwright-actions", "browser-automation", "smart-selectors", "snapshot-capture"],
        "complex",
    ),
    "file:webai_playwright_python/webai_playwright/skill_executor.py": (
        "Synthesized skill replay engine supporting parameter substitution, rich element semantic verification, HITL memory self-healing, and live HITL recovery.",
        ["skill-replay", "self-healing", "semantic-verification", "hitl-recovery"],
        "complex",
    ),
    "file:webai_playwright_python/webai_playwright/websocket_client.py": (
        "Async WebSocket transport managing a shared connection lock, version-agnostic close detection, 401 auth errors, and task message streaming.",
        ["websocket-transport", "async-client", "auth-handling", "messaging"],
        "moderate",
    ),

    # ======================== BATCH 0: FUNCTIONS & CLASSES ========================
    "function:webai_playwright_python/run_from_task_txt.py:main": (
        "Reads generated_task.txt, launches headed Chromium, preloads any Open URL, runs ai(), and waits for user confirmation before closing.",
        ["cli-entrypoint", "task-runner", "playwright-launch"],
        "simple",
    ),
    "function:webai_playwright_python/run_from_task_txt_guided.py:main": (
        "Loads generated_task.txt and recorded_steps.json, launches Chromium via resolve_headless_mode(), and runs ai() in guided mode.",
        ["cli-entrypoint", "guided-execution", "recorded-steps"],
        "simple",
    ),
    "function:webai_playwright_python/run_skill.py:resolve_skill_path": (
        "Resolves a skill JSON path from an explicit file path, project-relative path, skills/ directory, or default synthesized_skill.json.",
        ["path-resolution", "skill-lookup", "cli-helper"],
        "simple",
    ),
    "function:webai_playwright_python/run_skill.py:main": (
        "Loads a synthesized skill via SkillExecutor, prompts for missing runtime parameter values, launches Chromium, and prints execution results.",
        ["cli-entrypoint", "skill-runner", "interactive-prompts"],
        "moderate",
    ),
    "function:webai_playwright_python/test_agentic_extraction.py:test_extract_text_target_resolution": (
        "Asserts playwright_actions.extract_text maps text, role, and CSS string targets to the expected fallback locator payloads.",
        ["unit-test", "text-extraction", "locator-mapping"],
        "simple",
    ),
    "function:webai_playwright_python/test_agentic_extraction.py:test_extract_table_target_resolution": (
        "Asserts playwright_actions.extract_table resolves CSS and string table selectors to Playwright locators and delegates to extract_table_data.",
        ["unit-test", "table-extraction", "locator-mapping"],
        "simple",
    ),
    "function:webai_playwright_python/test_agentic_extraction.py:test_extract_table_data_with_locator": (
        "Verifies fallback_helpers.extract_table_data evaluates directly on a Locator object rather than requiring a Page instance.",
        ["unit-test", "table-extraction", "locator-evaluation"],
        "simple",
    ),
    "function:webai_playwright_python/test_agentic_extraction.py:test_dispatch_command_extract_text_and_table": (
        "Verifies ai._dispatch_command routes extract_text and extract_table tool calls to the corresponding playwright_actions helpers.",
        ["unit-test", "command-dispatch", "agentic-extraction"],
        "simple",
    ),
    "class:webai_playwright_python/test_context_elements.py:FakePage": (
        "Minimal fake page stub recording evaluate() calls and returning a sample textbox interactive element.",
        ["test-double", "page-stub", "dom-evaluation"],
        "simple",
    ),
    "function:webai_playwright_python/test_e2e_dropdowns.py:test_e2e_native_and_custom_dropdowns": (
        "End-to-end Playwright test verifying select_smart on native select and custom ARIA combobox widgets when RUN_E2E=1.",
        ["e2e-test", "dropdown-widgets", "aria-combobox"],
        "simple",
    ),
    "function:webai_playwright_python/test_multi_tab.py:test_execute_command_uses_active_page_from_context": (
        "Asserts _execute_command evaluates verifyUrl against the last active tab in page.context.pages.",
        ["unit-test", "multi-tab", "active-page"],
        "simple",
    ),
    "class:webai_playwright_python/test_select_smart.py:FakeLocator": (
        "Mock Playwright Locator tracking count, first, click, evaluate, select_option, and nested role/text queries.",
        ["test-double", "locator-mock", "dropdown-tests"],
        "simple",
    ),
    "class:webai_playwright_python/test_select_smart.py:FakeKeyboard": (
        "Mock Playwright Keyboard recording key press sequences during dropdown tests.",
        ["test-double", "keyboard-mock", "dropdown-tests"],
        "simple",
    ),
    "class:webai_playwright_python/test_select_smart.py:FakePage": (
        "Mock Playwright Page routing role, label, placeholder, text, and CSS locator lookups to configured FakeLocator fixtures.",
        ["test-double", "page-mock", "dropdown-tests"],
        "moderate",
    ),
    "function:webai_playwright_python/test_select_smart.py:test_select_smart_native_select_by_label": (
        "Tests select_smart selecting an option on a native <select> element resolved by label.",
        ["unit-test", "native-select", "smart-dropdown"],
        "simple",
    ),
    "function:webai_playwright_python/test_select_smart.py:test_select_smart_custom_listbox_by_role": (
        "Tests select_smart opening a custom combobox trigger and clicking the matching option in a listbox popup.",
        ["unit-test", "custom-listbox", "smart-dropdown"],
        "simple",
    ),
    "class:webai_playwright_python/test_webai.py:FakeMouse": (
        "Mock Playwright Mouse recording move and click coordinates.",
        ["test-double", "mouse-mock", "client-tests"],
        "simple",
    ),
    "class:webai_playwright_python/test_webai.py:FakeKeyboard": (
        "Mock Playwright Keyboard recording typed text and pressed keys.",
        ["test-double", "keyboard-mock", "client-tests"],
        "simple",
    ),
    "class:webai_playwright_python/test_webai.py:FakePage": (
        "Mock Playwright Page stubbing screenshot bytes, goto history, and viewport evaluate responses.",
        ["test-double", "page-mock", "client-tests"],
        "simple",
    ),
    "class:webai_playwright_python/test_webai.py:FakeCDPSession": (
        "Mock CDP session returning synthetic Accessibility.getFullAXTree payloads.",
        ["test-double", "cdp-mock", "accessibility-tree"],
        "simple",
    ),
    "class:webai_playwright_python/test_webai.py:FakeContext": (
        "Mock BrowserContext returning a FakeCDPSession from new_cdp_session().",
        ["test-double", "context-mock", "cdp-mock"],
        "simple",
    ),
    "function:webai_playwright_python/test_webai.py:test_get_snapshot_base64_and_dom": (
        "Tests get_snapshot returns base64 screenshot data, serialized DOM snapshot, viewport dimensions, and layout metrics.",
        ["unit-test", "snapshot-capture", "cdp-snapshot"],
        "simple",
    ),
    "function:webai_playwright_python/test_webai.py:test_execute_command_dispatch": (
        "Tests _execute_command handles getCurrentUrl and raises ClientError on unknown commands.",
        ["unit-test", "command-dispatch", "error-handling"],
        "simple",
    ),
    "function:webai_playwright_python/test_webai.py:test_send_command_response_formats_json": (
        "Tests _send_command_response serializes command results and task metadata into JSON WebSocket payloads.",
        ["unit-test", "websocket-protocol", "json-serialization"],
        "simple",
    ),
    "function:webai_playwright_python/test_webai.py:test_ai_happy_path_with_mock_ws": (
        "Tests end-to-end ai() message exchange with mocked WebSocket send/listen handlers returning execute-command and task-complete.",
        ["unit-test", "ai-loop", "websocket-mock"],
        "moderate",
    ),
    "function:webai_playwright_python/test_webai.py:test_websocket_url_custom_env": (
        "Tests config.websocket_url builds wss/ws URLs from WEBSOCKET_PROTOCOL, WEBSOCKET_HOST, and AI_TOKEN environment overrides.",
        ["unit-test", "configuration", "websocket-url"],
        "simple",
    ),
    "function:webai_playwright_python/test_webai.py:test_click_by_role_element_fallback": (
        "Tests click_by_role falls back to matching button elements when primary role resolution needs disambiguation.",
        ["unit-test", "role-locator", "click-fallback"],
        "simple",
    ),
    "function:webai_playwright_python/test_webai.py:test_get_interactive_elements_container_tagging": (
        "Tests get_interactive_elements preserves container and semantic metadata tags returned by page evaluation.",
        ["unit-test", "interactive-elements", "container-tagging"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/ai.py:_send_task_start": (
        "Captures an initial page snapshot via get_snapshot and sends the task-start payload over WebSocket.",
        ["websocket-protocol", "task-init", "snapshot-capture"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/ai.py:_send_command_response": (
        "Serializes an action execution result and sends a command-response message back to the AI server.",
        ["websocket-protocol", "command-response", "json-serialization"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/ai.py:_execute_command": (
        "Executes a dispatched AI command on the active tab under an action timeout, raising ClientError on failures or timeouts.",
        ["command-execution", "active-tab", "timeout-guard"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command": (
        "Routes incoming server commands across CDP primitives, Playwright semantic actions, fallback helpers, HITLPlugin interventions, and data extraction.",
        ["command-router", "cdp-actions", "hitl-trigger", "data-extraction"],
        "complex",
    ),
    "function:webai_playwright_python/webai_playwright/ai.py:ai": (
        "Primary async task runner validating token and task length, sending task-start, listening for server commands, and returning task completion state.",
        ["public-api", "ai-loop", "websocket-session", "task-runner"],
        "complex",
    ),
    "function:webai_playwright_python/webai_playwright/ai.py:_run_in_parallel": (
        "Executes a sequence of tasks against ai() bounded by an asyncio.Semaphore concurrency limit.",
        ["concurrency", "batch-tasks", "async-helper"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/cdp.py:get_cdp": (
        "Lazily creates and caches a Playwright CDPSession for a Chromium page.",
        ["cdp-session", "session-cache", "chromium"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/cdp.py:execute_script": (
        "Evaluates a JavaScript function expression in the page context via CDP Runtime.evaluate or Runtime.callFunctionOn.",
        ["cdp-runtime", "js-evaluation", "browser-scripting"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/cdp.py:run_function_on": (
        "Resolves a backendNodeId to a remote object when needed and invokes a JS function via CDP Runtime.callFunctionOn.",
        ["cdp-runtime", "node-resolution", "remote-object"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/cdp.py:_get_content_quads": (
        "Scrolls a node into view via CDP and computes its viewport center coordinates from DOM.getContentQuads or getBoxModel.",
        ["cdp-dom", "element-coordinates", "viewport-geometry"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/cdp.py:click_element": (
        "Dispatches CDP mousePressed/mouseReleased events at an element's content-quad center or triggers JS click fallback.",
        ["cdp-input", "mouse-click", "element-interaction"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/cdp.py:scroll_element": (
        "Scrolls a CDP-referenced element in the requested direction or into view using Runtime.callFunctionOn.",
        ["cdp-dom", "element-scroll", "viewport-navigation"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/cdp.py:get_element_at_location": (
        "Resolves the DOM node at (x, y) viewport coordinates using CDP DOM.getNodeForLocation.",
        ["cdp-dom", "hit-testing", "coordinate-lookup"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/cdp.py:get_interactive_elements": (
        "Fetches the full CDP accessibility tree and enriches interactive nodes with bounding rects and visibility metadata.",
        ["accessibility-tree", "interactive-elements", "cdp-dom"],
        "complex",
    ),
    "function:webai_playwright_python/webai_playwright/config.py:_load_config_file": (
        "Reads and caches JSON configuration values from webai.config.json in the working directory.",
        ["config-loader", "json-config", "caching"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/config.py:get_config_value": (
        "Resolves a configuration key prioritizing AI_TOKEN/environment variables over cached webai.config.json defaults.",
        ["config-lookup", "env-override", "client-settings"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/config.py:websocket_url": (
        "Constructs the ws:// or wss:// server endpoint URL with the configured API token query parameter.",
        ["websocket-url", "endpoint-builder", "auth-token"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:_get_active_page": (
        "Returns the most recently opened tab from page.context.pages when multiple browser tabs exist.",
        ["multi-tab", "active-page", "playwright-helper"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:_create_locator_obj": (
        "Translates any of the 13 standardized locator strategy dictionaries into a Playwright Locator object.",
        ["locator-factory", "thirteen-strategies", "playwright-locator"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:drag_and_drop_with_fallback": (
        "Performs drag-and-drop using prioritized source/target locators with mouse coordinate fallback.",
        ["drag-and-drop", "locator-fallback", "mouse-fallback"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:click_with_fallback": (
        "Attempts element click across prioritized locators and iframes, enforcing optional semantic context verification via Rich Element Snapshots.",
        ["click-fallback", "iframe-traversal", "semantic-verification", "self-healing"],
        "complex",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:type_with_fallback": (
        "Attempts clear-and-fill text entry across prioritized locators and frames until one succeeds.",
        ["type-fallback", "form-input", "locator-priority"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:select_with_fallback": (
        "Attempts dropdown option selection across prioritized locators using label or value matching.",
        ["select-fallback", "dropdown-handling", "locator-priority"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:extract_with_fallback": (
        "Extracts element text or attribute values across prioritized locators and frames.",
        ["data-extraction", "locator-fallback", "attribute-reader"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:extract_table_data": (
        "Extracts structured table rows and headers with column filtering, multi-page pagination, and page-change detection.",
        ["table-extraction", "pagination", "dom-scraping"],
        "complex",
    ),
    "function:webai_playwright_python/webai_playwright/fallback_helpers.py:validate_page": (
        "Polls the active page URL until it contains the expected substring or times out.",
        ["url-validation", "navigation-check", "assertion-helper"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/meta.py:_load_meta": (
        "Parses and caches the package version from webai_playwright_python/pyproject.toml.",
        ["metadata-loader", "version-parsing", "caching"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:_post_action_wait": (
        "Waits briefly for domcontentloaded, best-effort networkidle, and settle delay after browser actions.",
        ["page-settle", "wait-helper", "playwright-timing"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:hydrate_page_dom": (
        "Performs a subtle scroll-and-restore pass to trigger lazy-loaded SPA UI components.",
        ["dom-hydration", "lazy-loading", "spa-helper"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:navigate": (
        "Navigates the page to a validated http(s) URL with fallback wait states and post-action settle.",
        ["navigation", "url-loader", "playwright-action"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:scroll_page_script": (
        "Scrolls the viewport top, bottom, up, or down using page.evaluate window scrolling.",
        ["viewport-scroll", "js-evaluation", "playwright-action"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:get_viewport_metadata": (
        "Reads visualViewport dimensions and devicePixelRatio from the page via JavaScript evaluation.",
        ["viewport-metrics", "pixel-ratio", "dom-evaluation"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:_target_locator": (
        "Resolves semantic target descriptors (role, label, placeholder, text, css, xpath, test-id) to a Playwright Locator.",
        ["locator-resolution", "semantic-target", "playwright-helper"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:cdp_element_to_playwright_handle": (
        "Converts a CDP backendNodeId element descriptor into a Playwright ElementHandle.",
        ["cdp-bridge", "element-handle", "node-conversion"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:set_window_state": (
        "Applies maximized, minimized, fullscreen, or normal browser window states via CDP.",
        ["window-management", "cdp-browser", "viewport-control"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:click_by_role": (
        "Clicks an accessible role target with exact/fuzzy matching, text fallback, and post-action settling.",
        ["semantic-click", "aria-role", "playwright-action"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:click_by_text": (
        "Clicks a visible text target with exact/substring fallback and post-action settling.",
        ["semantic-click", "text-locator", "playwright-action"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:click_by_label": (
        "Clicks an element by form label with fallback to text/role buttons when labels target controls.",
        ["semantic-click", "label-locator", "playwright-action"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:select_smart": (
        "Selects an option from either native <select> elements or custom ARIA combobox/listbox dropdowns.",
        ["smart-select", "dropdown-automation", "aria-listbox"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:select_search_smart": (
        "Opens a searchable dropdown, types a search query, and chooses the matching option item.",
        ["searchable-dropdown", "smart-select", "mui-combobox"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:extract_text": (
        "Normalizes a semantic or selector target and extracts element text via extract_with_fallback.",
        ["text-extraction", "target-normalization", "playwright-action"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:extract_table": (
        "Resolves a target table Locator and extracts structured rows with optional column selection and pagination.",
        ["table-extraction", "pagination", "playwright-action"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/playwright_actions.py:get_snapshot": (
        "Captures DOM snapshot, base64 screenshot, viewport size, pixel ratio, and CDP layout metrics for AI planning.",
        ["snapshot-capture", "cdp-dom", "vision-input"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/skill_executor.py:resolve_headless_mode": (
        "Determines Chromium headless mode from WEBAI_HEADLESS/HEADLESS env vars or Linux headless display detection.",
        ["headless-mode", "env-config", "cloud-run"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/skill_executor.py:extract_rich_snapshot": (
        "Evaluates a Playwright Locator to capture text, value, aria-label, title, and checked state.",
        ["rich-snapshot", "element-state", "semantic-guard"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/skill_executor.py:verify_semantic_context": (
        "Asserts expected_context appears in an element's Rich Element Snapshot or raises SemanticVerificationError.",
        ["semantic-verification", "pre-click-guard", "assertion"],
        "simple",
    ),
    "class:webai_playwright_python/webai_playwright/skill_executor.py:SkillExecutor": (
        "Loads parameterized skill recipes, substitutes runtime arguments, replays steps with 13-locator fallbacks, and self-heals via HITL memory or live HITLPlugin intervention.",
        ["skill-executor", "parameter-injection", "self-healing", "hitl-recovery"],
        "complex",
    ),
    "function:webai_playwright_python/webai_playwright/websocket_client.py:_is_ws_closed": (
        "Checks WebSocket connection state across multiple versions of the Python websockets library.",
        ["websocket-state", "version-compat", "connection-check"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/websocket_client.py:get_ws": (
        "Returns or establishes a locked singleton WebSocket connection, raising WebAIAuthError on HTTP 401.",
        ["websocket-connect", "singleton-client", "auth-error"],
        "simple",
    ),
    "function:webai_playwright_python/webai_playwright/websocket_client.py:listen": (
        "Streams incoming JSON WebSocket messages to an async handler until the handler signals stop.",
        ["websocket-listener", "message-loop", "async-stream"],
        "simple",
    ),

    # ======================== BATCH 4: FILES, FUNCTIONS, CLASSES ========================
    "file:webai_playwright_python/record_then_run.py": (
        "Interactive record-and-replay CLI orchestrating WebRecorder capture, AudioAligner voice alignment, SkillSynthesizer skill generation, optional ai() check, and DB import.",
        ["cli-recorder", "audio-alignment", "skill-synthesis", "workflow-orchestrator"],
        "moderate",
    ),
    "function:webai_playwright_python/record_then_run.py:ask_yes_no": (
        "Prompts the terminal user for a y/n confirmation with a configurable default response.",
        ["cli-prompt", "user-confirmation", "input-helper"],
        "simple",
    ),
    "function:webai_playwright_python/record_then_run.py:main": (
        "Runs live browser recording via WebRecorder, saves JSON/task outputs, aligns session audio, synthesizes skills, optionally executes ai(), and uploads to the API DB.",
        ["cli-entrypoint", "browser-recording", "post-processing", "db-upload"],
        "moderate",
    ),
    "file:webai_playwright_python/test_event_bus_core.py": (
        "Phase 1 test suite verifying WebRecorder pub/sub broadcasts, 13-locator payload integrity, plugin exception isolation, and DataExtractionPlugin attachment.",
        ["unit-tests", "event-bus", "plugin-isolation", "pytest"],
        "moderate",
    ),
    "function:webai_playwright_python/test_event_bus_core.py:test_event_bus_click_and_type_events": (
        "Asserts WebRecorder.emit delivers click and type Steps with all 13 locator strategies intact to subscribers.",
        ["unit-test", "event-bus", "thirteen-locators"],
        "simple",
    ),
    "function:webai_playwright_python/test_event_bus_core.py:test_plugin_exception_isolation": (
        "Asserts WebRecorder.emit catches exceptions thrown by faulty plugin subscribers without crashing the event loop.",
        ["unit-test", "exception-isolation", "event-bus"],
        "simple",
    ),
    "function:webai_playwright_python/test_event_bus_core.py:test_data_extraction_plugin_subscription": (
        "Asserts DataExtractionPlugin attaches to WebRecorder and handles emitted extract events safely.",
        ["unit-test", "data-extraction-plugin", "pub-sub"],
        "simple",
    ),
    "file:webai_playwright_python/webai_playwright/plugins/__init__.py": (
        "Plugins package initializer exporting DataExtractionPlugin.",
        ["package-init", "recorder-plugins", "public-api"],
        "simple",
    ),
    "file:webai_playwright_python/webai_playwright/plugins/data_extraction_plugin.py": (
        "Recorder plugin providing injected browser context-menu extraction dialogs and immediate Excel (.xlsx), Word (.docx), and text (.txt) persistence.",
        ["recorder-plugin", "data-extraction", "excel-word-export", "injected-ui"],
        "complex",
    ),
    "class:webai_playwright_python/webai_playwright/plugins/data_extraction_plugin.py:DataExtractionPlugin": (
        "Event-bus subscriber handling 'extract' and 'extract_table' events and persisting extracted values immediately to Excel, Word, or text logs.",
        ["extraction-plugin", "event-subscriber", "file-persistence"],
        "moderate",
    ),
    "file:webai_playwright_python/webai_playwright/recorder.py": (
        "Core browser recording engine and Event Bus injecting DOM listeners across tabs, capturing 13-strategy locators, auto-attaching plugins, and exporting JSON/task text.",
        ["browser-recorder", "event-bus", "dom-injection", "step-serialization"],
        "complex",
    ),
    "class:webai_playwright_python/webai_playwright/recorder.py:WebRecorder": (
        "Pub/sub recording engine managing browser context init scripts, multi-tab binding exposure, Step creation, plugin lifecycle, and task text generation.",
        ["recorder-engine", "event-bus", "multi-tab", "plugin-host"],
        "complex",
    ),

    # ======================== BATCH 5: FILES, FUNCTIONS, CLASSES ========================
    "file:webai_playwright_python/test_audio_transcriber.py": (
        "Unit and integration tests for get_transcriber factory switching, FasterWhisperTranscriber, SenseVoiceTranscriber, AudioAligner, and HITLPlugin transcription.",
        ["unit-tests", "audio-transcription", "strategy-pattern", "pytest"],
        "moderate",
    ),
    "function:webai_playwright_python/test_audio_transcriber.py:test_factory_model_selection": (
        "Verifies get_transcriber selects FasterWhisperTranscriber or SenseVoiceTranscriber from explicit arguments and VOICE_MODEL env var.",
        ["unit-test", "factory-pattern", "voice-model"],
        "simple",
    ),
    "function:webai_playwright_python/test_audio_transcriber.py:test_faster_whisper_transcriber": (
        "Verifies FasterWhisperTranscriber converts segment timestamps to milliseconds and joins plain text output.",
        ["unit-test", "faster-whisper", "segment-timestamps"],
        "simple",
    ),
    "function:webai_playwright_python/test_audio_transcriber.py:test_sense_voice_transcriber": (
        "Verifies SenseVoiceTranscriber post-processing and full-range 0..999999 ms segment generation.",
        ["unit-test", "sensevoice", "postprocessing"],
        "simple",
    ),
    "function:webai_playwright_python/test_audio_transcriber.py:test_audio_aligner_integration": (
        "Verifies AudioAligner delegates transcription to a BaseTranscriber strategy and aligns voice_context onto steps.",
        ["integration-test", "audio-aligner", "voice-context"],
        "simple",
    ),
    "function:webai_playwright_python/test_audio_transcriber.py:test_hitl_plugin_integration": (
        "Verifies HITLPlugin._transcribe_vocal_explanation delegates WAV transcription to ACTIVE_TRANSCRIBER.",
        ["integration-test", "hitl-plugin", "vocal-transcription"],
        "simple",
    ),
    "file:webai_playwright_python/webai_playwright/audio_aligner.py": (
        "Session audio transcription and temporal alignment utility matching spoken transcript segments onto recorded browser steps.",
        ["audio-alignment", "voice-context", "step-enrichment", "transcription"],
        "moderate",
    ),
    "class:webai_playwright_python/webai_playwright/audio_aligner.py:AudioAligner": (
        "Transcribes WAV recordings via the configured BaseTranscriber and attaches matching voice_context strings within [-1s, +2s] step windows.",
        ["audio-aligner", "temporal-matching", "transcriber-client"],
        "moderate",
    ),
    "file:webai_playwright_python/webai_playwright/audio_transcriber.py": (
        "Strategy pattern and factory module providing pluggable speech-to-text backends for faster-whisper and FunASR SenseVoice.",
        ["speech-to-text", "strategy-pattern", "faster-whisper", "sensevoice"],
        "moderate",
    ),
    "class:webai_playwright_python/webai_playwright/audio_transcriber.py:BaseTranscriber": (
        "Abstract base strategy defining transcribe_text and transcribe_segments interfaces for voice transcribers.",
        ["abstract-base", "transcriber-interface", "strategy-pattern"],
        "simple",
    ),
    "class:webai_playwright_python/webai_playwright/audio_transcriber.py:FasterWhisperTranscriber": (
        "Lazy-loading faster-whisper strategy with CUDA/CPU auto-detection, VAD filtering, and millisecond segment conversion.",
        ["faster-whisper", "vad-filtering", "whisper-strategy"],
        "moderate",
    ),
    "class:webai_playwright_python/webai_playwright/audio_transcriber.py:SenseVoiceTranscriber": (
        "Lazy-loading FunASR SenseVoice strategy with CPU fallback, rich text post-processing, and full-session segment output.",
        ["sensevoice", "funasr", "speech-recognition"],
        "moderate",
    ),
    "function:webai_playwright_python/webai_playwright/audio_transcriber.py:get_transcriber": (
        "Factory returning SenseVoiceTranscriber or FasterWhisperTranscriber based on the argument or VOICE_MODEL environment variable.",
        ["factory-function", "voice-model", "strategy-selection"],
        "simple",
    ),
    "file:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py": (
        "Human-in-the-Loop Observer Mode plugin speaking TTS cues, injecting a cross-tab Resume AI panel, capturing mic explanations, and aligning telemetry.",
        ["hitl-plugin", "observer-mode", "tts-voice", "self-healing"],
        "complex",
    ),
    "class:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py:HITLPlugin": (
        "Manages human intervention workflows across browser tabs with pyttsx3 audio prompts, mic recording, ACTIVE_TRANSCRIBER transcription, and AudioAligner telemetry alignment.",
        ["hitl-handler", "observer-ui", "voice-capture", "telemetry-alignment"],
        "complex",
    ),
}

# Semantic edges (calls=0.8, tested_by=0.5, configures=0.6) per batch index
SEMANTIC_EDGES: Dict[int, List[Tuple[str, str, str, float]]] = {
    0: [
        # CLI -> Core calls
        ("function:webai_playwright_python/run_from_task_txt.py:main", "function:webai_playwright_python/webai_playwright/ai.py:ai", "calls", 0.8),
        ("function:webai_playwright_python/run_from_task_txt_guided.py:main", "function:webai_playwright_python/webai_playwright/ai.py:ai", "calls", 0.8),
        ("function:webai_playwright_python/run_from_task_txt_guided.py:main", "function:webai_playwright_python/webai_playwright/skill_executor.py:resolve_headless_mode", "calls", 0.8),
        ("function:webai_playwright_python/run_skill.py:main", "function:webai_playwright_python/run_skill.py:resolve_skill_path", "calls", 0.8),
        ("function:webai_playwright_python/run_skill.py:main", "class:webai_playwright_python/webai_playwright/skill_executor.py:SkillExecutor", "calls", 0.8),
        ("function:webai_playwright_python/run_skill.py:main", "function:webai_playwright_python/webai_playwright/skill_executor.py:resolve_headless_mode", "calls", 0.8),
        # ai.py internal & cross-module calls
        ("function:webai_playwright_python/webai_playwright/ai.py:_run_in_parallel", "function:webai_playwright_python/webai_playwright/ai.py:ai", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:ai", "function:webai_playwright_python/webai_playwright/ai.py:_send_task_start", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:ai", "function:webai_playwright_python/webai_playwright/ai.py:_execute_command", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:ai", "function:webai_playwright_python/webai_playwright/ai.py:_send_command_response", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:ai", "function:webai_playwright_python/webai_playwright/websocket_client.py:listen", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_execute_command", "function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_send_task_start", "function:webai_playwright_python/webai_playwright/playwright_actions.py:get_snapshot", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_send_task_start", "file:webai_playwright_python/webai_playwright/meta.py", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/cdp.py:get_interactive_elements", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/cdp.py:scroll_element", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/cdp.py:get_element_at_location", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/cdp.py:execute_script", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/playwright_actions.py:click_by_role", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/playwright_actions.py:click_by_text", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/playwright_actions.py:click_by_label", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/playwright_actions.py:select_smart", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/playwright_actions.py:select_search_smart", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/playwright_actions.py:extract_text", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/playwright_actions.py:extract_table", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:click_with_fallback", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:type_with_fallback", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:drag_and_drop_with_fallback", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:validate_page", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "class:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py:HITLPlugin", "calls", 0.8),
        # websocket_client & config
        ("function:webai_playwright_python/webai_playwright/websocket_client.py:get_ws", "function:webai_playwright_python/webai_playwright/config.py:websocket_url", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/websocket_client.py:listen", "function:webai_playwright_python/webai_playwright/websocket_client.py:get_ws", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/config.py:get_config_value", "function:webai_playwright_python/webai_playwright/config.py:_load_config_file", "calls", 0.8),
        ("config:webai_playwright_python/webai.config.json", "file:webai_playwright_python/webai_playwright/config.py", "configures", 0.6),
        # cdp internal calls
        ("function:webai_playwright_python/webai_playwright/cdp.py:click_element", "function:webai_playwright_python/webai_playwright/cdp.py:_get_content_quads", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/cdp.py:_get_content_quads", "function:webai_playwright_python/webai_playwright/cdp.py:get_cdp", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/cdp.py:get_interactive_elements", "function:webai_playwright_python/webai_playwright/cdp.py:get_cdp", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/cdp.py:scroll_element", "function:webai_playwright_python/webai_playwright/cdp.py:run_function_on", "calls", 0.8),
        # fallback_helpers & skill_executor calls
        ("function:webai_playwright_python/webai_playwright/fallback_helpers.py:click_with_fallback", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:_create_locator_obj", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/fallback_helpers.py:click_with_fallback", "function:webai_playwright_python/webai_playwright/skill_executor.py:extract_rich_snapshot", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/fallback_helpers.py:click_with_fallback", "function:webai_playwright_python/webai_playwright/skill_executor.py:verify_semantic_context", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/skill_executor.py:SkillExecutor", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:click_with_fallback", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/skill_executor.py:SkillExecutor", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:type_with_fallback", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/skill_executor.py:SkillExecutor", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:extract_with_fallback", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/skill_executor.py:SkillExecutor", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:select_with_fallback", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/skill_executor.py:SkillExecutor", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:drag_and_drop_with_fallback", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/skill_executor.py:SkillExecutor", "class:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py:HITLPlugin", "calls", 0.8),
        # playwright_actions calls
        ("function:webai_playwright_python/webai_playwright/playwright_actions.py:extract_text", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:extract_with_fallback", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/playwright_actions.py:extract_table", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:extract_table_data", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/playwright_actions.py:get_snapshot", "function:webai_playwright_python/webai_playwright/playwright_actions.py:get_viewport_metadata", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/playwright_actions.py:click_by_role", "function:webai_playwright_python/webai_playwright/playwright_actions.py:_post_action_wait", "calls", 0.8),
        # Test -> Target calls & tested_by edges
        ("function:webai_playwright_python/test_agentic_extraction.py:test_extract_text_target_resolution", "function:webai_playwright_python/webai_playwright/playwright_actions.py:extract_text", "calls", 0.8),
        ("function:webai_playwright_python/test_agentic_extraction.py:test_extract_table_target_resolution", "function:webai_playwright_python/webai_playwright/playwright_actions.py:extract_table", "calls", 0.8),
        ("function:webai_playwright_python/test_agentic_extraction.py:test_extract_table_data_with_locator", "function:webai_playwright_python/webai_playwright/fallback_helpers.py:extract_table_data", "calls", 0.8),
        ("function:webai_playwright_python/test_agentic_extraction.py:test_dispatch_command_extract_text_and_table", "function:webai_playwright_python/webai_playwright/ai.py:_dispatch_command", "calls", 0.8),
        ("function:webai_playwright_python/test_e2e_dropdowns.py:test_e2e_native_and_custom_dropdowns", "function:webai_playwright_python/webai_playwright/playwright_actions.py:select_smart", "calls", 0.8),
        ("function:webai_playwright_python/test_multi_tab.py:test_execute_command_uses_active_page_from_context", "function:webai_playwright_python/webai_playwright/ai.py:_execute_command", "calls", 0.8),
        ("function:webai_playwright_python/test_select_smart.py:test_select_smart_native_select_by_label", "function:webai_playwright_python/webai_playwright/playwright_actions.py:select_smart", "calls", 0.8),
        ("function:webai_playwright_python/test_select_smart.py:test_select_smart_custom_listbox_by_role", "function:webai_playwright_python/webai_playwright/playwright_actions.py:select_smart", "calls", 0.8),
        ("function:webai_playwright_python/test_webai.py:test_get_snapshot_base64_and_dom", "function:webai_playwright_python/webai_playwright/playwright_actions.py:get_snapshot", "calls", 0.8),
        ("function:webai_playwright_python/test_webai.py:test_execute_command_dispatch", "function:webai_playwright_python/webai_playwright/ai.py:_execute_command", "calls", 0.8),
        ("function:webai_playwright_python/test_webai.py:test_send_command_response_formats_json", "function:webai_playwright_python/webai_playwright/ai.py:_send_command_response", "calls", 0.8),
        ("function:webai_playwright_python/test_webai.py:test_ai_happy_path_with_mock_ws", "function:webai_playwright_python/webai_playwright/ai.py:ai", "calls", 0.8),
        ("function:webai_playwright_python/test_webai.py:test_websocket_url_custom_env", "function:webai_playwright_python/webai_playwright/config.py:websocket_url", "calls", 0.8),
        ("function:webai_playwright_python/test_webai.py:test_click_by_role_element_fallback", "function:webai_playwright_python/webai_playwright/playwright_actions.py:click_by_role", "calls", 0.8),
        ("file:webai_playwright_python/webai_playwright/playwright_actions.py", "file:webai_playwright_python/test_agentic_extraction.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/playwright_actions.py", "file:webai_playwright_python/test_context_elements.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/playwright_actions.py", "file:webai_playwright_python/test_e2e_dropdowns.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/playwright_actions.py", "file:webai_playwright_python/test_select_smart.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/playwright_actions.py", "file:webai_playwright_python/test_webai.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/ai.py", "file:webai_playwright_python/test_agentic_extraction.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/ai.py", "file:webai_playwright_python/test_multi_tab.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/ai.py", "file:webai_playwright_python/test_webai.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/fallback_helpers.py", "file:webai_playwright_python/test_agentic_extraction.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/config.py", "file:webai_playwright_python/test_webai.py", "tested_by", 0.5),
    ],
    4: [
        ("function:webai_playwright_python/record_then_run.py:main", "class:webai_playwright_python/webai_playwright/recorder.py:WebRecorder", "calls", 0.8),
        ("function:webai_playwright_python/record_then_run.py:main", "function:webai_playwright_python/record_then_run.py:ask_yes_no", "calls", 0.8),
        ("function:webai_playwright_python/record_then_run.py:main", "function:webai_playwright_python/webai_playwright/ai.py:ai", "calls", 0.8),
        ("function:webai_playwright_python/record_then_run.py:main", "class:webai_playwright_python/webai_playwright/audio_aligner.py:AudioAligner", "calls", 0.8),
        ("function:webai_playwright_python/record_then_run.py:main", "class:webai_playwright_python/webai_playwright/skill_synthesizer.py:SkillSynthesizer", "calls", 0.8),
        ("function:webai_playwright_python/record_then_run.py:main", "file:webai_playwright_python/import_to_database.py", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/recorder.py:WebRecorder", "class:webai_playwright_python/webai_playwright/plugins/data_extraction_plugin.py:DataExtractionPlugin", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/recorder.py:WebRecorder", "class:webai_playwright_python/webai_playwright/plugins/audio_plugin.py:AudioCapturePlugin", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/recorder.py:WebRecorder", "class:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py:HITLPlugin", "calls", 0.8),
        ("function:webai_playwright_python/test_event_bus_core.py:test_event_bus_click_and_type_events", "class:webai_playwright_python/webai_playwright/recorder.py:WebRecorder", "calls", 0.8),
        ("function:webai_playwright_python/test_event_bus_core.py:test_plugin_exception_isolation", "class:webai_playwright_python/webai_playwright/recorder.py:WebRecorder", "calls", 0.8),
        ("function:webai_playwright_python/test_event_bus_core.py:test_data_extraction_plugin_subscription", "class:webai_playwright_python/webai_playwright/plugins/data_extraction_plugin.py:DataExtractionPlugin", "calls", 0.8),
        ("file:webai_playwright_python/webai_playwright/recorder.py", "file:webai_playwright_python/test_event_bus_core.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/plugins/data_extraction_plugin.py", "file:webai_playwright_python/test_event_bus_core.py", "tested_by", 0.5),
    ],
    5: [
        ("class:webai_playwright_python/webai_playwright/audio_aligner.py:AudioAligner", "class:webai_playwright_python/webai_playwright/audio_transcriber.py:FasterWhisperTranscriber", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/audio_transcriber.py:get_transcriber", "class:webai_playwright_python/webai_playwright/audio_transcriber.py:FasterWhisperTranscriber", "calls", 0.8),
        ("function:webai_playwright_python/webai_playwright/audio_transcriber.py:get_transcriber", "class:webai_playwright_python/webai_playwright/audio_transcriber.py:SenseVoiceTranscriber", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py:HITLPlugin", "class:webai_playwright_python/webai_playwright/audio_aligner.py:AudioAligner", "calls", 0.8),
        ("class:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py:HITLPlugin", "file:webai_playwright_python/webai_playwright/audio_transcriber.py", "calls", 0.8),
        ("function:webai_playwright_python/test_audio_transcriber.py:test_factory_model_selection", "function:webai_playwright_python/webai_playwright/audio_transcriber.py:get_transcriber", "calls", 0.8),
        ("function:webai_playwright_python/test_audio_transcriber.py:test_faster_whisper_transcriber", "class:webai_playwright_python/webai_playwright/audio_transcriber.py:FasterWhisperTranscriber", "calls", 0.8),
        ("function:webai_playwright_python/test_audio_transcriber.py:test_sense_voice_transcriber", "class:webai_playwright_python/webai_playwright/audio_transcriber.py:SenseVoiceTranscriber", "calls", 0.8),
        ("function:webai_playwright_python/test_audio_transcriber.py:test_audio_aligner_integration", "class:webai_playwright_python/webai_playwright/audio_aligner.py:AudioAligner", "calls", 0.8),
        ("function:webai_playwright_python/test_audio_transcriber.py:test_hitl_plugin_integration", "class:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py:HITLPlugin", "calls", 0.8),
        ("file:webai_playwright_python/webai_playwright/audio_transcriber.py", "file:webai_playwright_python/test_audio_transcriber.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/audio_aligner.py", "file:webai_playwright_python/test_audio_transcriber.py", "tested_by", 0.5),
        ("file:webai_playwright_python/webai_playwright/plugins/hitl_plugin.py", "file:webai_playwright_python/test_audio_transcriber.py", "tested_by", 0.5),
    ],
}

BATCH_0_PART1_FILES: Set[str] = {
    "webai_playwright_python/run_from_task_txt.py",
    "webai_playwright_python/run_from_task_txt_guided.py",
    "webai_playwright_python/run_skill.py",
    "webai_playwright_python/webai_playwright/__init__.py",
    "webai_playwright_python/webai_playwright/ai.py",
    "webai_playwright_python/webai_playwright/cdp.py",
    "webai_playwright_python/webai_playwright/config.py",
    "webai_playwright_python/webai_playwright/fallback_helpers.py",
    "webai_playwright_python/webai_playwright/meta.py",
    "webai_playwright_python/webai_playwright/skill_executor.py",
    "webai_playwright_python/webai_playwright/websocket_client.py",
}


def file_node_id(path: str, category: str) -> Tuple[str, str]:
    if category in ("code", "script", "markup"):
        return f"file:{path}", "file"
    if category == "config":
        return f"config:{path}", "config"
    if category == "docs":
        return f"document:{path}", "document"
    if category == "infra":
        return f"service:{path}", "service"
    return f"schema:{path}", "schema"


def build_batch(idx: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    ext = json.loads((TMP_DIR / f"ua-file-extract-results-{idx}.json").read_text(encoding="utf-8"))
    inp = json.loads((TMP_DIR / f"ua-file-analyzer-input-{idx}.json").read_text(encoding="utf-8"))

    batch_files = {item["path"]: item for item in inp["batchFiles"]}
    import_data: Dict[str, List[str]] = inp["batchImportData"]

    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    seen_nodes: Set[str] = set()
    seen_edges: Set[Tuple[str, str, str]] = set()

    def add_node(node: Dict[str, Any]) -> None:
        nid = node["id"]
        if nid in seen_nodes:
            raise ValueError(f"Duplicate node id: {nid}")
        seen_nodes.add(nid)
        summary, tags, complexity = NODE_META[nid]
        assert 3 <= len(tags) <= 5, f"Invalid tag count for {nid}: {tags}"
        assert all(TAG_RE.match(t) for t in tags), f"Invalid tag format for {nid}: {tags}"
        assert complexity in VALID_COMPLEXITIES, f"Invalid complexity for {nid}: {complexity}"
        node["summary"] = summary
        node["tags"] = tags
        node["complexity"] = complexity
        nodes.append(node)

    def add_edge(source: str, target: str, etype: str, weight: float) -> None:
        if source == target:
            return
        key = (source, target, etype)
        if key in seen_edges:
            return
        seen_edges.add(key)
        edges.append({
            "source": source,
            "target": target,
            "type": etype,
            "direction": "forward",
            "weight": weight,
        })

    for r in ext["results"]:
        path = r["path"]
        if path not in batch_files:
            raise ValueError(f"Unexpected path {path} not in batchFiles")
        category = r["fileCategory"]
        fid, ftype = file_node_id(path, category)
        add_node({
            "id": fid,
            "type": ftype,
            "name": Path(path).name,
            "filePath": path,
            "language": r["language"],
            "lineRange": [1, max(1, int(r["totalLines"]))],
        })

        for fn in r.get("functions", []):
            length = fn["endLine"] - fn["startLine"] + 1
            if length >= 10:
                fn_id = f"function:{path}:{fn['name']}"
                add_node({
                    "id": fn_id,
                    "type": "function",
                    "name": fn["name"],
                    "filePath": path,
                    "language": r["language"],
                    "lineRange": [fn["startLine"], fn["endLine"]],
                })
                add_edge(fid, fn_id, "contains", 1.0)

        for cls in r.get("classes", []):
            length = cls["endLine"] - cls["startLine"] + 1
            if len(cls.get("methods", [])) >= 2 or length >= 20:
                cls_id = f"class:{path}:{cls['name']}"
                add_node({
                    "id": cls_id,
                    "type": "class",
                    "name": cls["name"],
                    "filePath": path,
                    "language": r["language"],
                    "lineRange": [cls["startLine"], cls["endLine"]],
                })
                add_edge(fid, cls_id, "contains", 1.0)

        for target_path in import_data.get(path, []):
            add_edge(fid, f"file:{target_path}", "imports", 0.7)

    for src, tgt, etype, weight in SEMANTIC_EDGES.get(idx, []):
        add_edge(src, tgt, etype, weight)

    return nodes, edges


def write_and_verify(path: Path, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> None:
    if len(nodes) > 60 or len(edges) > 120:
        raise ValueError(f"{path.name} exceeds limits: nodes={len(nodes)}, edges={len(edges)}")
    payload = {"nodes": nodes, "edges": edges}
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert len(loaded["nodes"]) == len(nodes)
    assert len(loaded["edges"]) == len(edges)
    print(f"Wrote {path.relative_to(ROOT)}: {len(nodes)} nodes, {len(edges)} edges")


def main() -> None:
    # Batch 0 -> split into part 1 and part 2
    nodes0, edges0 = build_batch(0)
    p1_nodes = [n for n in nodes0 if n["filePath"] in BATCH_0_PART1_FILES]
    p2_nodes = [n for n in nodes0 if n["filePath"] not in BATCH_0_PART1_FILES]
    p1_ids = {n["id"] for n in p1_nodes}

    p1_edges: List[Dict[str, Any]] = []
    p2_edges: List[Dict[str, Any]] = []
    for e in edges0:
        # Place edge with its source node (or target if source is external config)
        if e["source"] in p1_ids or (e["source"].startswith("config:") and e["target"] in p1_ids):
            p1_edges.append(e)
        else:
            p2_edges.append(e)

    write_and_verify(INTERMEDIATE_DIR / "batch-0-part-1.json", p1_nodes, p1_edges)
    write_and_verify(INTERMEDIATE_DIR / "batch-0-part-2.json", p2_nodes, p2_edges)

    for idx in (4, 5):
        nodes, edges = build_batch(idx)
        write_and_verify(INTERMEDIATE_DIR / f"batch-{idx}.json", nodes, edges)


if __name__ == "__main__":
    main()
