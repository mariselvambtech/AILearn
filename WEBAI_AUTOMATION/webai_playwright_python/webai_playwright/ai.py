"""
High-level AI Integration Module for the Playwright Client.

This module exposes the `ai()` function, which acts as the main entrypoint 
for executing natural language tasks. It handles connecting to the Local 
AI Server via WebSocket, extracting the accessibility tree, sending it for 
analysis, and translating the returned AI commands into Playwright actions.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

import websockets

from .config import LOGS_ENABLED

from playwright.async_api import Error as PlaywrightError, Page, TimeoutError as PlaywrightTimeoutError

from .config import PACKAGE_NAME, MAX_TASK_CHARS, TOKEN, WEBDRIVER_ELEMENT_KEY, resolve_token
from .websocket_client import send_message, listen, close_ws
from .live_screencast import start_live_screencast
from . import meta
from . import cdp
from . import playwright_actions as pw

CLIENT_DIR = Path(__file__).resolve().parent.parent


def _materialize_task_complete_artifacts(page: Page, completion: Dict[str, Any]) -> None:
    """
    Persist extracted data and base64-encoded export files from a ``task-complete``
    payload onto ``page.__extracted_data__`` and ``CLIENT_DIR`` (plus
    ``recordings/run_{WEBAI_RUN_ID}_export{ext}`` when ``WEBAI_RUN_ID`` is set).
    Skips boolean values in ``extracted_data`` so legacy boolean command acks
    never overwrite extracted values on ``page.__extracted_data__``.
    """
    if not isinstance(completion, dict):
        return

    extracted_data = completion.get("extracted_data")
    if isinstance(extracted_data, dict) and extracted_data:
        existing = getattr(page, "__extracted_data__", None)
        if not isinstance(existing, dict):
            page.__extracted_data__ = {}
        for k, v in extracted_data.items():
            if not isinstance(v, bool):
                page.__extracted_data__[k] = v

    extracted_files = completion.get("extracted_files")
    if not isinstance(extracted_files, list) or not extracted_files:
        return

    run_id = (os.getenv("WEBAI_RUN_ID") or "").strip()
    base_dir = Path(CLIENT_DIR)
    base_dir.mkdir(parents=True, exist_ok=True)
    rec_dir = base_dir / "recordings"
    mirrored_exts: set[str] = set()

    for item in extracted_files:
        if not isinstance(item, dict):
            continue
        raw_name = str(item.get("filename") or "").strip()
        b64_data = item.get("content_b64")
        safe_filename = Path(raw_name).name
        if not safe_filename or safe_filename in (".", "..") or not isinstance(b64_data, str) or not b64_data:
            continue
        try:
            raw_bytes = base64.b64decode(b64_data.encode("ascii"))
            dest_path = base_dir / safe_filename
            dest_path.write_bytes(raw_bytes)
            if run_id:
                ext = Path(safe_filename).suffix.lower() or ".bin"
                if ext not in mirrored_exts:
                    rec_dir.mkdir(parents=True, exist_ok=True)
                    (rec_dir / f"run_{run_id}_export{ext}").write_bytes(raw_bytes)
                    mirrored_exts.add(ext)
        except (ValueError, OSError) as exc:
            print(f"[client] ⚠️ Failed to materialize extracted file '{safe_filename}': {exc}")

class ClientError(RuntimeError):
    pass

def _make_error_message(msg: str) -> ClientError:
    return ClientError(f"{PACKAGE_NAME}: {msg}")

def _pretty_command_name(name: str) -> str:
    # Matches TS getPrettyCommandName() intent for logs
    return name.replace("CDP", "").replace("_", " ")

async def _send_task_start(page: Page, task_id: str, task: str, options: Optional[Dict[str, Any]]) -> None:
    """Start a task without capturing initial DOM/media in private mode."""
    snapshot = (dict(dom='', screenshot=None, pixelRatio=1, viewportWidth=0, viewportHeight=0)
                if (options or {}).get('private_task') else await pw.get_snapshot(page))
    if LOGS_ENABLED:
        try:
            snap_json = json.dumps(snapshot)
            print(f"[client] snapshot bytes={len(snap_json.encode('utf-8'))}")
        except Exception:
            pass
    
    message = {
        "type": "task-start",
        "packageVersion": meta.get_version(),
        "taskId": task_id,
        "task": task,
        "snapshot": {
            "dom": snapshot["dom"],
            "screenshot": snapshot["screenshot"],
            "pixelRatio": snapshot["pixelRatio"],
            "viewportWidth": snapshot["viewportWidth"],
            "viewportHeight": snapshot["viewportHeight"],
        },
        "options": options or {},
    }
    await send_message(message)

async def _send_command_response(index: int, task_id: str, result: Any) -> None:
    # TS sends stringified JSON or "null"
    if result is None:
        res_str = "null"
    else:
        try:
            res_str = json.dumps(result)
        except TypeError:
            res_str = json.dumps(str(result))
    message = {
        "type": "command-response",
        "packageVersion": meta.get_version(),
        "taskId": task_id,
        "index": index,
        "result": res_str,
    }
    await send_message(message)

async def _execute_command(page: Page, command: Dict[str, Any]) -> Any:
    """Execute a single AI command against the active Playwright page with timeout safety.

    Catches Playwright and asyncio TimeoutErrors gracefully to return a structured error payload.
    """
    try:
        return await _dispatch_command(page, command)
    except (PlaywrightTimeoutError, asyncio.TimeoutError, TimeoutError) as te:
        if LOGS_ENABLED:
            print(f"[client] ⏱️ TimeoutError in command '{command.get('name')}': {te}")
        return {"success": False, "error": f"Timeout: {str(te)}"}


def _optional_nth_kwargs(args: Dict[str, Any]) -> Dict[str, Any]:
    """Return ``{'nth': ...}`` only when an explicit non-None ``nth`` argument is supplied."""
    if args.get("nth") is not None:
        return {"nth": args.get("nth")}
    return {}


async def _dispatch_command(page: Page, command: Dict[str, Any]) -> Any:
    """Internal dispatcher for AI commands against the active Playwright page.

    Resolves the active tab via ``pw.get_active_page(page)`` so explicit tab
    selection (``tab_select`` / ``tab_new`` / ``tab_close``) is respected while
    preserving ``page.context.pages[-1]`` auto-switching for external popups.
    Supports ``getAriaSnapshot`` via Playwright ``locator('body').aria_snapshot(timeout=...)``
    with graceful degradation to ``None`` on timeout or unsupported errors,
    optional ``nth`` disambiguation on ``clickByRole`` / ``typeByRole`` / ``waitForRole``,
    ``extractData`` returning ``{"success": True, "key": key, "value": value}``
    (preserving truthiness while propagating extracted values to the server),
    read-only ``getRecentTelemetry`` / ``get_recent_telemetry``,
    ``getNetworkRequests`` / ``get_network_requests`` and
    ``getNetworkRequestDetails`` / ``get_network_request_details`` inspection via
    ``job_recorder``, Playwright-MCP-parity network control
    (``mockNetworkRequest`` / ``setNetworkState`` / ``clearNetworkRoutes``) via
    ``network_control``, and on-demand PDF/screenshot capture
    (``savePagePdf`` / ``takePageScreenshot``) via ``export_media``.
    """
    active_page = pw.get_active_page(page)

    name = command.get("name")
    args = command.get("arguments") or {}
    if LOGS_ENABLED:
        print(f"[client] cmd -> {name} args={str(args)[:200]}")

    # CDP (ported from src/index.ts switch)
    if name == "getDOMSnapshot":
        return await cdp.get_dom_snapshot(active_page)
    if name == "getAriaSnapshot":
        raw_timeout = args.get("timeoutMs", args.get("timeout_ms", 5000))
        try:
            timeout_ms = max(1, int(raw_timeout))
        except (TypeError, ValueError):
            timeout_ms = 5000
        try:
            snap = await active_page.locator("body").aria_snapshot(timeout=timeout_ms)
            return snap if isinstance(snap, str) and snap.strip() else None
        except (
            PlaywrightTimeoutError,
            PlaywrightError,
            asyncio.TimeoutError,
            TimeoutError,
            AttributeError,
            NotImplementedError,
            TypeError,
            ValueError,
            RuntimeError,
        ) as aria_err:
            if LOGS_ENABLED:
                print(f"[client] ⚠️ getAriaSnapshot degraded gracefully: {aria_err}")
            return None
    if name == "executeScript":
        return await cdp.execute_script(active_page, args.get("script", ""), args.get("args", []))
    if name == "getCurrentUrl":
        return await cdp.get_current_url(active_page)
    if name == "findElements":
        return await cdp.find_elements(active_page, args.get("using", ""), args.get("value", ""))
    if name == "getElementTagName":
        return await cdp.get_element_tag_name(active_page, args.get("id"))
    if name == "getElementRect":
        return await cdp.get_element_rect(active_page, args.get("id"))
    if name == "getElementAttribute":
        return await cdp.get_element_attribute(active_page, args.get("id"), args.get("name"))
    if name == "clearElement":
        return await cdp.clear_element(active_page, args.get("id"))
    if name == "get":
        await cdp.get(active_page, args.get("url", ""))
        return True
    if name == "getTitle":
        return await cdp.get_title(active_page)
    if name == "getCurrentUrl":
        return active_page.url

    if name == "scrollIntoView":
        return await cdp.scroll_into_view(active_page, args.get("id"))
    if name == "scrollElement":
        return await cdp.scroll_element(active_page, args.get("id"), args.get("target"))
    if name == "setWindowState":
        return await pw.set_window_state(active_page, args.get("state", "maximized"))

    # Actions using CDP element
    if name == "clickElement":
        return await pw.click_cdp_element(active_page, args.get("id"))
    if name == "sendKeysToElement":
        # Note: CDP sendKeysToElement expects objectId and value as [string]
        return await cdp.send_keys_to_element(active_page, args.get("id"), args.get("value", [""]))
    if name == "hoverElement":
        return await pw.hover_cdp_element(active_page, args.get("id"))

    # Actions using location
    if name == "clickLocation":
        return await pw.click_location(active_page, float(args.get("x")), float(args.get("y")))
    if name == "hoverLocation":
        return await pw.hover_location(active_page, float(args.get("x")), float(args.get("y")))
    if name == "clickAndInputLocation":
        return await pw.click_and_input_location(active_page, float(args.get("x")), float(args.get("y")), args.get("value", ""))
    if name == "getElementAtLocation":
        return await cdp.get_element_at_location(
            active_page,
            float(args.get("x")),
            float(args.get("y")),
            bool(args.get("isShadowRoot", False)),
        )

    # Device actions
    if name == "sendKeys":
        return await pw.input_text(active_page, args.get("value", ""))
    if name == "keypressEnter":
        return await pw.keypress_enter(active_page)
    if name == "navigate":
        return await pw.navigate(active_page, args.get("url", ""))

    # Script actions
    if name == "scrollPage":
        return await pw.scroll_page_script(active_page, args.get("target"))


    # ===== Commands used by latest upgraded  server =====
    if name == "getInteractiveElements":
        return await pw.get_interactive_elements(active_page)

    if name == "clickByRole":
        return await pw.click_by_role(
            active_page,
            args.get("role", ""),
            args.get("name", "") or "",
            bool(args.get("exact", False)),
            **_optional_nth_kwargs(args),
        )

    if name == "clickByText":
        return await pw.click_by_text(
            active_page,
            args.get("text", "") or "",
            bool(args.get("exact", False)),
        )

    if name == "clickByLabel":
        return await pw.click_by_label(
            active_page,
            args.get("label", "") or "",
            bool(args.get("exact", False)),
        )

    if name == "typeByLabel":
        return await pw.type_by_label(
            active_page,
            args.get("label", "") or "",
            args.get("text", "") or "",
            bool(args.get("exact", False)),
        )

    if name == "typeByPlaceholder":
        return await pw.type_by_placeholder(
            active_page,
            args.get("placeholder", "") or "",
            args.get("text", "") or "",
            bool(args.get("exact", False)),
        )

    if name == "typeByRole":
        return await pw.type_by_role(
            active_page,
            args.get("role", "") or "",
            args.get("name", "") or "",
            args.get("text", "") or "",
            bool(args.get("exact", False)),
            **_optional_nth_kwargs(args),
        )

    if name == "waitForText":
        return await pw.wait_for_text(
            active_page,
            args.get("text", "") or "",
            int(args.get("timeoutMs", 10000)),
        )

    if name == "waitForRole":
        return await pw.wait_for_role(
            active_page,
            args.get("role", "") or "",
            args.get("name", "") or "",
            bool(args.get("exact", False)),
            int(args.get("timeoutMs", 10000)),
            **_optional_nth_kwargs(args),
        )

    if name == "pressKey":
        return await pw.press_key(active_page, args.get("key", "Enter") or "Enter")

    if name == "dragAndDrop":
        return await pw.drag_and_drop_with_fallback(
            active_page,
            source_locators=args.get("source_locators", []),
            target_locators=args.get("target_locators", []),
            source_coords=args.get("source_coords"),
            target_coords=args.get("target_coords"),
        )

    if name == "scrollWheel":
        return await pw.scroll_wheel(
            active_page,
            delta_x=int(args.get("delta_x", 0)),
            delta_y=int(args.get("delta_y", 0)),
        )

    if name == "selectSmart":
        return await pw.select_smart(
            active_page,
            args.get("target") or {},
            args.get("optionText", "") or "",
        )

    if name == "selectSearchSmart":
        return await pw.select_search_smart(
            active_page,
            args.get("target") or {},
            args.get("query", "") or "",
            args.get("optionText", "") or "",
        )
    
    
    if name == "verifyUrl":
        current = active_page.url
        expected = args.get("contains", "")
        if expected not in current:
            raise ClientError(f"URL verification failed: '{expected}' not in '{current}'")
        return True

    # ================================================
    # NEW: Multi-locator type command handlers
    # ================================================
    if name == "typeById":
        return await pw.type_by_id(
            active_page,
            args.get("id", ""),
            args.get("text", ""),
        )

    if name == "typeByName":
        return await pw.type_by_name(
            active_page,
            args.get("name", ""),
            args.get("text", ""),
        )

    if name == "typeByCSS":
        return await pw.type_by_css(
            active_page,
            args.get("css", ""),
            args.get("text", ""),
        )

    if name == "typeByXPath":
        return await pw.type_by_xpath(
            active_page,
            args.get("xpath", ""),
            args.get("text", ""),
        )

    if name == "typeByAriaLabel":
        return await pw.type_by_aria_label(
            active_page,
            args.get("aria_label", ""),
            args.get("text", ""),
        )

    # ================================================
    # Fallback Strategy Commands
    # ================================================
    if name == "typeWithFallback":
        return await pw.type_with_fallback(
            active_page,
            args.get("locators", []),
            args.get("text", ""),
        )

    if name == "clickWithFallback":
        return await pw.click_with_fallback(
            active_page,
            args.get("locators", []),
        )

    if name in ("request_human_intervention", "request_help"):
        from .plugins.hitl_plugin import HITLPlugin
        hitl_plugin = None
        if hasattr(active_page, "__recorder__") and hasattr(active_page.__recorder__, "plugins"):
            for p in active_page.__recorder__.plugins:
                if isinstance(p, HITLPlugin):
                    hitl_plugin = p
                    break
        if hitl_plugin is None:
            hitl_plugin = HITLPlugin()

        if hasattr(active_page, "__recorder__"):
            active_page.__recorder__.emit("human_intervention_required", None, args)

        msg = args.get("message") or args.get("reason") or "Human intervention required"
        args["message"] = msg
        args["reason"] = msg

        return await hitl_plugin.trigger_intervention(active_page, args)

    if name == "validatePage":
        return await pw.validate_page(
            active_page,
            args.get("expected_url", ""),
            int(args.get("timeout_ms", 10000)),
        )

    if name == "extractData":
        from datetime import datetime
        from .fallback_helpers import extract_with_fallback  # NEW: Import from correct module
        
        key = args.get("key", "extracted_value")
        locators = args.get("locators", [])
        extract_type = args.get("extractType", "text")
        attribute_name = args.get("attributeName")
        
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"\n[{timestamp}]  EXTRACTING DATA:")
        print(f"   Variable: '{key}'")
        print(f"   Type: {extract_type}")
        if attribute_name:
            print(f"   Attribute: '{attribute_name}'")
        print(f"   Trying {len(locators)} locator(s)...")
        
        value = await extract_with_fallback(
            active_page, locators, extract_type, attribute_name
        )
        
        # Store in session
        if not isinstance(getattr(active_page, '__extracted_data__', None), dict):
            active_page.__extracted_data__ = {}
        active_page.__extracted_data__[key] = value

        value_preview = "" if value is None else str(value)
        print(f"\n[{timestamp}]  EXTRACTED: {key} = '{value_preview[:100]}'")
        print(f"   Stored in active_page.__extracted_data__['{key}']\n")

        return {"success": True, "key": key, "value": value}

    if name == "extractTableData":
        # NEW: Phase 8.3 - Table extraction with pagination
        from datetime import datetime
        from .fallback_helpers import extract_table_data
        
        table_selector = args.get("tableSelector", "")
        column_indices = args.get("columnIndices", [])
        columns = args.get("columns", [])
        max_pages = args.get("maxPages", 1)
        wait_per_page = args.get("waitPerPage", 2.0)
        page_timeout = args.get("pageTimeout", 10.0)
        retry_attempts = args.get("retryAttempts", 3)
        
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"\n[{timestamp}]  EXTRACTING TABLE:")
        print(f"   Selector: '{table_selector}'")
        print(f"   Columns: {columns}")
        print(f"   Max Pages: {max_pages}")
        print(f"   Wait: {wait_per_page}s, Timeout: {page_timeout}s, Retries: {retry_attempts}")
        
        result = await extract_table_data(
            active_page, table_selector, column_indices, columns, max_pages,
            wait_per_page, page_timeout, retry_attempts
        )
        
        print(f"\n[{timestamp}]  TABLE EXTRACTED: {result.get('row_count', 0)} rows")
        
        return result

    # ================================================
    # Agentic Tool Use: Data Extraction (Decision 21)
    # ================================================
    if name in ("extract_text", "extractText"):
        target = args.get("target") if isinstance(args, dict) and "target" in args else command.get("target", args)
        return await pw.extract_text(active_page, target)

    if name in ("extract_table", "extractTable"):
        target = args.get("target") if isinstance(args, dict) and "target" in args else command.get("target", args)
        return await pw.extract_table(active_page, target)

    # ================================================
    # Native Browser Actions (hover, handle_dialog, file_upload)
    # ================================================
    if name in ("hover", "hoverTarget"):
        target = args.get("target") if isinstance(args, dict) and "target" in args else None
        if target is None:
            target = args.get("locators") or args.get("selector") or command.get("target")
        timeout_ms = int(args.get("timeoutMs", args.get("timeout_ms", pw.DEFAULT_ACTION_TIMEOUT_MS)))
        return await pw.hover_target(active_page, target, timeout_ms=timeout_ms)

    if name == "hoverByText":
        timeout_ms = int(args.get("timeoutMs", args.get("timeout_ms", pw.DEFAULT_ACTION_TIMEOUT_MS)))
        return await pw.hover_by_text(
            active_page,
            args.get("text", "") or "",
            bool(args.get("exact", False)),
            timeout_ms=timeout_ms,
        )

    if name in ("handle_dialog", "handleDialog"):
        timeout_ms = int(args.get("timeoutMs", args.get("timeout_ms", pw.DEFAULT_ACTION_TIMEOUT_MS)))
        prompt_text = args.get("promptText", args.get("prompt_text"))
        wait_for_dialog = bool(args.get("waitForDialog", args.get("wait_for_dialog", False)))
        return await pw.handle_dialog(
            active_page,
            action=str(args.get("action", "accept") or "accept"),
            prompt_text=prompt_text,
            timeout_ms=timeout_ms,
            wait_for_dialog=wait_for_dialog,
        )

    if name in ("file_upload", "fileUpload"):
        target = args.get("target") if isinstance(args, dict) and "target" in args else None
        if target is None:
            target = args.get("locators") or args.get("selector") or command.get("target")
        file_paths = args.get(
            "filePaths",
            args.get("file_paths", args.get("files", args.get("file_path", args.get("path", [])))),
        )
        timeout_ms = int(args.get("timeoutMs", args.get("timeout_ms", pw.DEFAULT_ACTION_TIMEOUT_MS)))
        return await pw.file_upload(
            active_page,
            target=target,
            file_paths=file_paths,
            timeout_ms=timeout_ms,
        )

    # ================================================
    # Multi-Tab, History & Viewport Controls
    # ================================================
    if name in ("tab_list", "tabList"):
        return await pw.tab_list(active_page)

    if name in ("tab_new", "tabNew"):
        raw_timeout = args.get("timeoutMs", args.get("timeout_ms", pw.DEFAULT_NAV_TIMEOUT_MS))
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int):
            raise ValueError(f"timeoutMs must be an integer, got {type(raw_timeout).__name__}.")
        return await pw.tab_new(
            active_page,
            url=args.get("url"),
            timeout_ms=raw_timeout,
        )

    if name in ("tab_select", "tabSelect"):
        raw_index = args.get("index", args.get("tabIndex", args.get("tab_index")))
        if isinstance(raw_index, bool) or not isinstance(raw_index, int):
            raise ValueError("tab_select requires an integer 'index'.")
        return await pw.tab_select(active_page, index=raw_index)

    if name in ("tab_close", "tabClose"):
        raw_index = args.get("index", args.get("tabIndex", args.get("tab_index")))
        if raw_index is not None and (isinstance(raw_index, bool) or not isinstance(raw_index, int)):
            raise ValueError("tab_close 'index' must be an integer when provided.")
        return await pw.tab_close(active_page, index=raw_index)

    if name in ("go_back", "goBack"):
        raw_timeout = args.get("timeoutMs", args.get("timeout_ms", pw.DEFAULT_NAV_TIMEOUT_MS))
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int):
            raise ValueError(f"timeoutMs must be an integer, got {type(raw_timeout).__name__}.")
        wait_until = str(args.get("waitUntil", args.get("wait_until", "domcontentloaded")) or "domcontentloaded")
        return await pw.go_back(active_page, timeout_ms=raw_timeout, wait_until=wait_until)

    if name in ("go_forward", "goForward"):
        raw_timeout = args.get("timeoutMs", args.get("timeout_ms", pw.DEFAULT_NAV_TIMEOUT_MS))
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int):
            raise ValueError(f"timeoutMs must be an integer, got {type(raw_timeout).__name__}.")
        wait_until = str(args.get("waitUntil", args.get("wait_until", "domcontentloaded")) or "domcontentloaded")
        return await pw.go_forward(active_page, timeout_ms=raw_timeout, wait_until=wait_until)

    if name in ("reload", "reloadPage"):
        raw_timeout = args.get("timeoutMs", args.get("timeout_ms", pw.DEFAULT_NAV_TIMEOUT_MS))
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int):
            raise ValueError(f"timeoutMs must be an integer, got {type(raw_timeout).__name__}.")
        wait_until = str(args.get("waitUntil", args.get("wait_until", "domcontentloaded")) or "domcontentloaded")
        return await pw.reload(active_page, timeout_ms=raw_timeout, wait_until=wait_until)

    if name in ("resize", "setViewportSize", "set_viewport_size"):
        raw_width = args.get("width")
        raw_height = args.get("height")
        if isinstance(raw_width, bool) or not isinstance(raw_width, int):
            raise ValueError("resize requires an integer 'width'.")
        if isinstance(raw_height, bool) or not isinstance(raw_height, int):
            raise ValueError("resize requires an integer 'height'.")
        return await pw.resize(active_page, width=raw_width, height=raw_height)

    if name in ("getRecentTelemetry", "get_recent_telemetry"):
        from .job_recorder import get_recent_telemetry

        raw_limit = args.get("limit", 25) if isinstance(args, dict) else 25
        return get_recent_telemetry(active_page, limit=raw_limit)

    if name in ("getNetworkRequests", "get_network_requests"):
        from .job_recorder import get_network_requests

        args_dict = args if isinstance(args, dict) else {}
        return get_network_requests(
            active_page,
            limit=args_dict.get("limit", 50),
            status_min=args_dict.get("statusMin", args_dict.get("status_min")),
            url_contains=args_dict.get("urlContains", args_dict.get("url_contains")),
            filter_regex=args_dict.get("filterRegex", args_dict.get("filter_regex")),
        )

    if name in ("getNetworkRequestDetails", "get_network_request_details"):
        from .job_recorder import get_network_request_details

        args_dict = args if isinstance(args, dict) else {}
        return await get_network_request_details(
            active_page,
            index=args_dict.get("index", args_dict.get("requestIndex", 1)),
            part=args_dict.get("part"),
            filename=args_dict.get("filename"),
            allowed_roots=args_dict.get("allowedRoots", args_dict.get("allowed_roots")),
        )

    if name in ("mockNetworkRequest", "mock_network_request"):
        from .network_control import add_network_route

        args_dict = args if isinstance(args, dict) else {}
        return await add_network_route(
            active_page,
            args_dict.get("pattern", ""),
            resource_type=args_dict.get("resourceType", args_dict.get("resource_type")),
            abort=args_dict.get("abort"),
            status=args_dict.get("status"),
            body=args_dict.get("body"),
            body_file=args_dict.get("bodyFile", args_dict.get("body_file")),
            content_type=args_dict.get("contentType", args_dict.get("content_type")),
            headers=args_dict.get("headers"),
            remove_headers=args_dict.get("removeHeaders", args_dict.get("remove_headers")),
            allow_origin=args_dict.get("allowOrigin", args_dict.get("allow_origin")),
            upstream=args_dict.get("upstream"),
            allowed_roots=args_dict.get("allowedRoots", args_dict.get("allowed_roots")),
        )

    if name in ("clearNetworkRoutes", "clear_network_routes"):
        from .network_control import clear_network_routes

        args_dict = args if isinstance(args, dict) else {}
        return await clear_network_routes(
            active_page,
            route_id=args_dict.get("routeId", args_dict.get("route_id")),
        )

    if name in ("setNetworkState", "set_network_state"):
        from .network_control import set_network_state

        args_dict = args if isinstance(args, dict) else {}
        return await set_network_state(
            active_page,
            state=str(args_dict.get("state", args_dict.get("network_state", "online")) or "online"),
        )

    if name in ("savePagePdf", "save_page_pdf"):
        from .export_media import save_page_pdf

        args_dict = args if isinstance(args, dict) else {}
        output_path = args_dict.get("outputPath", args_dict.get("output_path", args_dict.get("path", "")))
        pdf_format = str(args_dict.get("format", "A4") or "A4")
        print_background = bool(args_dict.get("printBackground", args_dict.get("print_background", True)))
        allowed_roots = args_dict.get("allowedRoots", args_dict.get("allowed_roots"))
        return await save_page_pdf(
            active_page,
            output_path=output_path,
            format=pdf_format,
            print_background=print_background,
            allowed_roots=allowed_roots,
        )

    if name in ("takePageScreenshot", "take_page_screenshot"):
        from .export_media import take_page_screenshot

        args_dict = args if isinstance(args, dict) else {}
        output_path = args_dict.get("outputPath", args_dict.get("output_path", args_dict.get("path")))
        full_page = bool(args_dict.get("fullPage", args_dict.get("full_page", True)))
        allowed_roots = args_dict.get("allowedRoots", args_dict.get("allowed_roots"))
        return await take_page_screenshot(
            active_page,
            output_path=output_path,
            full_page=full_page,
            allowed_roots=allowed_roots,
        )

    # ================================================


    raise ClientError(f"Unsupported command: {name}")

async def ai(task: Union[str, Sequence[str]], *, page: Page, options: Optional[Dict[str, Any]] = None,
             parallelism: int = 10, fail_immediately: bool = False) -> Any:
    """
    Run a Zerostep AI step.

    Args:
      task: a prompt string or a list/tuple of prompts
      page: Playwright Page (Chromium recommended)
      options: dict supports keys: debug, model, type ('action'|'assert'|'query'), disableScroll
      parallelism: when task is a list, how many to run in parallel
      fail_immediately: when task is a list, fail as soon as any task fails

    Returns:
      The full task-complete message from Zerostep (dict), after materializing any
      propagated extracted_data and extracted_files locally.
    """
    if page is None:
        raise _make_error_message("Missing required 'page' argument.")
    if isinstance(task, (list, tuple)):
        return await _run_in_parallel(list(task), page=page, options=options, parallelism=parallelism, fail_immediately=fail_immediately)

    active_token = TOKEN or os.environ.get("TOKEN") or os.environ.get("AI_TOKEN")
    if not active_token:
        raise _make_error_message(
            "TOKEN must be defined via environment (TOKEN or AI_TOKEN) or a webai.config.json file."
        )
    if len(task) > MAX_TASK_CHARS:
        raise _make_error_message(f"Provided task string is too long, max length is {MAX_TASK_CHARS} chars")

    task_id = str(uuid.uuid4())

    await _send_task_start(page, task_id, task, options)

    completion: Dict[str, Any] = {}

    async def handler(message: Dict[str, Any]) -> bool:
        nonlocal completion
        if message.get("taskId") != task_id:
            return False
        msg_type = message.get("type")
        if msg_type == "command-request":
            idx = int(message.get("index", 0))
            try:
                result = await _execute_command(page, message)
            except (PlaywrightTimeoutError, asyncio.TimeoutError, TimeoutError) as te:
                result = {"error": f"Timeout: {str(te)}", "success": False}
            except Exception as e:
                result = {"error": str(e), "success": False}
            await _send_command_response(idx, task_id, result)
            return False
        if msg_type == "task-complete":
            completion = message
            _materialize_task_complete_artifacts(page, completion)
            if LOGS_ENABLED:
                print(f"[client] task-complete success={message.get('success')} error={message.get('error')}")
            return True
        return False

    screencast = None
    run_id = (os.getenv("WEBAI_RUN_ID") or "").strip()
    if run_id and not (options or {}).get('private_task'):
        try:
            screencast = await start_live_screencast(page, run_id=run_id)
        except Exception:
            screencast = None

    try:
        try:
            await listen(task_id, handler)
        except websockets.exceptions.ConnectionClosed:
            if completion.get("type") == "task-complete":
                if LOGS_ENABLED:
                    print("[client] WebSocket closed after task-complete received; returning completion.")
            else:
                raise
    finally:
        if screencast is not None:
            await screencast.stop()
    return completion

async def _run_in_parallel(tasks: List[str], *, page: Page, options: Optional[Dict[str, Any]],
                           parallelism: int, fail_immediately: bool) -> List[Any]:
    all_values: List[Any] = []
    for i in range(0, len(tasks), max(1, parallelism)):
        batch = tasks[i:i+parallelism]
        if fail_immediately:
            vals = await asyncio.gather(*[ai(t, page=page, options=options) for t in batch])
            all_values.extend(vals)
        else:
            results = await asyncio.gather(*[ai(t, page=page, options=options) for t in batch], return_exceptions=True)
            all_values.extend(results)
    return all_values

def ai_sync(task: Union[str, Sequence[str]], *, page, options: Optional[Dict[str, Any]] = None,
            parallelism: int = 10, fail_immediately: bool = False) -> Any:
    """Synchronous wrapper around ai() for Playwright sync API users."""
    return asyncio.get_event_loop().run_until_complete(
        ai(task, page=page, options=options, parallelism=parallelism, fail_immediately=fail_immediately)
    )

async def close() -> None:
    await close_ws()
