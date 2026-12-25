"""
Action execution layer mapping semantic AI commands to Playwright primitives.

This module is responsible for taking the structured JSON commands (like `click`, 
`type`, `hover`) emitted by the local AI Brain and translating them into robust 
Playwright interactions on the actual browser page, handling waiting and targeting.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

from playwright.async_api import (
    Dialog,
    ElementHandle,
    Error as PlaywrightError,
    FileChooser,
    Frame,
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)

from . import cdp

from .fallback_helpers import (
    LOCATOR_PRIORITY,
    _create_locator_obj,
    type_with_fallback,
    click_with_fallback,
    validate_page,
    drag_and_drop_with_fallback,
    extract_with_fallback,
    extract_table_data,
)

ScrollType = str


DEFAULT_NAV_TIMEOUT_MS = 30000
DEFAULT_ACTION_TIMEOUT_MS = 15000
MAX_TIMEOUT_MS = 300000
MIN_VIEWPORT_WIDTH = 100
MAX_VIEWPORT_WIDTH = 7680
MIN_VIEWPORT_HEIGHT = 100
MAX_VIEWPORT_HEIGHT = 4320
VALID_WAIT_UNTIL = {"load", "domcontentloaded", "networkidle", "commit"}
_ACTIVE_PAGE_ATTR = "_webai_active_page"
_KNOWN_PAGES_ATTR = "_webai_known_pages"


async def _post_action_wait(page: Page, settle_ms: int = 250) -> None:
    """Small, safe waits after actions to let navigation / DOM updates settle."""
    try:
        await page.wait_for_load_state("domcontentloaded", timeout=5000)
    except Exception:
        pass

    # Some pages never reach networkidle; treat as best-effort
    try:
        await page.wait_for_load_state("networkidle", timeout=3000)
    except Exception:
        pass

    await asyncio.sleep(max(0, settle_ms) / 1000.0)



async def hydrate_page_dom(page: Page) -> None:
    """
    Scrolls down slightly and back up to trigger lazy-loaded React/Vue components 
    (such as product variant selectors and checkout buttons) without losing scroll position.
    """
    try:
        scroll_script = """
        () => {
            const initialY = window.scrollY;
            window.scrollBy({ top: 350, behavior: 'instant' });
            setTimeout(() => {
                window.scrollTo({ top: initialY, behavior: 'instant' });
            }, 150);
        }
        """
        await page.evaluate(scroll_script)
        await asyncio.sleep(0.2)
    except Exception:
        pass


async def hover_cdp_element(page: Page, element_id: str) -> bool:
    coords = await cdp._get_content_quads(page, int(element_id))
    await page.mouse.move(coords["centerX"], coords["centerY"])
    return True


async def click_cdp_element(page: Page, element_id: str) -> bool:
    coords = await cdp._get_content_quads(page, int(element_id))
    await page.mouse.click(coords["centerX"], coords["centerY"])
    return True


async def click_and_input_cdp_element(page: Page, element_id: str, value: str) -> bool:
    coords = await cdp._get_content_quads(page, int(element_id))
    await page.mouse.click(coords["centerX"], coords["centerY"])
    await page.keyboard.type(value)
    return True


async def scroll_cdp_element(page: Page, element_id: str, target: ScrollType) -> Any:
    return await cdp.scroll_element(page, int(element_id), target)


async def hover_location(page: Page, x: float, y: float) -> bool:
    await page.mouse.move(x, y)
    return True


async def click_location(page: Page, x: float, y: float) -> bool:
    await page.mouse.click(x, y)
    return True


async def click_and_input_location(page: Page, x: float, y: float, value: str) -> bool:
    await page.mouse.click(x, y)
    await page.keyboard.type(value)
    return True


async def hover(page: Page, selector: str, timeout_ms: int = DEFAULT_ACTION_TIMEOUT_MS) -> bool:
    """Hover over an element matching a Playwright selector string."""
    clean_selector = (selector or "").strip()
    if not clean_selector:
        raise ValueError("hover requires a non-empty selector.")
    await page.locator(clean_selector).hover(timeout=timeout_ms)
    await _post_action_wait(page, settle_ms=150)
    return True


async def click(page: Page, selector: str) -> bool:
    await page.locator(selector).click()
    return True


async def input_text(page: Page, selector: str, value: str) -> bool:
    await page.locator(selector).fill(value)
    return True


async def keypress_enter(page: Page) -> bool:
    await page.keyboard.press("Enter")
    return True


async def keypress_select_all(page: Page) -> bool:
    await page.keyboard.press("Control+A")
    return True


async def keypress_backspace(page: Page) -> bool:
    await page.keyboard.press("Backspace")
    return True


async def navigate(page: Page, url: str) -> bool:
    url = (url or "").strip()

    # If the AI planner sends placeholders like "url", don't crash.
    if not url or url.lower() in {"url", "http://", "https://"}:
        print(f"[WARN] Skipping navigation: invalid url='{url}'")
        return False

    # If user provided domain without scheme, normalize
    if not (url.startswith("http://") or url.startswith("https://")):
        url = "https://" + url

    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=DEFAULT_NAV_TIMEOUT_MS)
        
        # Best-effort stabilization: networkidle may timeout on pages with long polling
        try:
            await page.wait_for_load_state("networkidle", timeout=4000)
        except Exception:
            pass

        # Trigger hydration scroll to expose dynamic buttons/variant selectors
        await hydrate_page_dom(page)
        await asyncio.sleep(0.3)
        return True
    except Exception as e:
        print(f"[WARN] Navigation failed for url='{url}': {e}")
        return False



async def scroll_page_script(page: Page, target: ScrollType) -> Any:
    if target == "down":
        return await page.evaluate("window.scrollBy(0, window.innerHeight)")
    if target == "up":
        return await page.evaluate("window.scrollBy(0, -window.innerHeight)")
    if target == "top":
        return await page.evaluate("window.scrollTo(0, 0)")
    if target == "bottom":
        return await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    return None


async def scroll_wheel(page: Page, delta_x: int = 0, delta_y: int = 0) -> Any:
    """Scroll page by accumulated pixel wheel offsets (delta_x, delta_y)."""
    try:
        if hasattr(page, "mouse") and hasattr(page.mouse, "wheel"):
            await page.mouse.wheel(delta_x, delta_y)
            return True
    except Exception:
        pass
    return await page.evaluate(f"window.scrollBy({delta_x}, {delta_y})")


async def get_viewport_metadata(page: Page) -> Dict[str, Any]:
    return await page.evaluate(
        """() => {
        return {
            devicePixelRatio: window.devicePixelRatio,
            innerWidth: window.innerWidth,
            innerHeight: window.innerHeight,
            outerWidth: window.outerWidth,
            outerHeight: window.outerHeight,
        };
    }"""
    )


async def get_dom_snapshot(page: Page) -> Dict[str, Any]:
    dom_snapshot = await cdp.get_dom_snapshot(page)
    return {"dom": json.dumps(dom_snapshot)}


async def get_page_screenshot(page: Page) -> Dict[str, Any]:
    data = await page.screenshot(type="png", full_page=True)
    return {"imageBase64": base64.b64encode(data).decode("utf-8")}


async def get_page_title(page: Page) -> str:
    return await page.title()


async def get_page_url(page: Page) -> str:
    return page.url


async def _target_locator(page: Page, target: Dict[str, Any]) -> Locator:
    by = (target.get("by") or "").strip().lower()
    exact = bool(target.get("exact", False))

    if by == "label":
        return page.get_by_label(target.get("label", ""), exact=exact)

    if by == "placeholder":
        return page.get_by_placeholder(target.get("placeholder", ""), exact=exact)

    if by == "text":
        return page.get_by_text(target.get("text", ""), exact=exact)

    if by == "role":
        role = target.get("role", "")
        name = target.get("name", "")
        return page.get_by_role(role, name=name, exact=exact)

    # fallback
    return page.get_by_text(target.get("text", ""), exact=exact)


async def cdp_element_to_playwright_handle(page: Page, element: Dict[str, Any]) -> Optional[ElementHandle]:
    # Converts a CDP node into a playwright handle using backendNodeId.
    try:
        backend_node_id = element.get("backendNodeId")
        if backend_node_id is None:
            return None
        resolved = await cdp.resolve_node(page, backend_node_id=int(backend_node_id))
        object_id = resolved.get("object", {}).get("objectId")
        if not object_id:
            return None
        handle = await page.context.new_cdp_session(page).send("Runtime.callFunctionOn", {
            "functionDeclaration": "function() { return this; }",
            "objectId": object_id,
            "returnByValue": False,
        })
        # If the above fails in some environments, you may already have alternate helpers in cdp.py.
        return None
    except Exception:
        return None


async def get_element_at_location(page: Page, x: float, y: float) -> Optional[Dict[str, Any]]:
    return await cdp.get_element_at_point(page, x, y)


VALID_WINDOW_STATES = {"normal", "minimized", "maximized", "fullscreen"}

async def set_window_state(page: Page, state: str) -> bool:
    """
    Sets the browser window state.
    Allowed states: normal, minimized, maximized, fullscreen.
    """
    state_clean = (state or "").strip().lower()
    if state_clean not in VALID_WINDOW_STATES:
        raise ValueError(f"Invalid window state: '{state}'. Allowed states: {VALID_WINDOW_STATES}")

    if hasattr(cdp, "set_window_state"):
        await cdp.set_window_state(page, state_clean)
        return True

    # Fallback to direct CDP session
    try:
        session = await page.context.new_cdp_session(page)
        win = await session.send("Browser.getWindowForTarget")
        window_id = win.get("windowId")
        if window_id is not None:
            await session.send("Browser.setWindowBounds", {
                "windowId": window_id,
                "bounds": {"windowState": state_clean}
            })
    except Exception:
        pass
    return True


async def get_interactive_elements(page: Page) -> List[Dict[str, Any]]:
    return await cdp.get_interactive_elements(page)


def _validate_nth_index(nth: Optional[int]) -> Optional[int]:
    """Validate an optional 0-based ``nth`` match index (rejecting bool, float, or negative values)."""
    if nth is None:
        return None
    if isinstance(nth, bool) or not isinstance(nth, int) or nth < 0:
        raise ValueError(f"nth must be a non-negative integer, got {nth!r}.")
    return nth


def _select_role_locator(loc: Locator, nth: Optional[int]) -> Locator:
    """Return ``loc.nth(nth)`` when ``nth`` is specified, or ``loc.first`` otherwise."""
    validated = _validate_nth_index(nth)
    if validated is not None:
        return loc.nth(validated)
    return loc.first


async def click_by_role(
    page: Page,
    role: str,
    name: str,
    exact: bool = False,
    nth: Optional[int] = None,
) -> bool:
    """Click an element matching ARIA ``role`` and accessible ``name``, optionally targeting match ``nth``."""
    _validate_nth_index(nth)
    clean_role = (role or "").strip().lower()
    if clean_role == "element" or not clean_role:
        print(f"[playwright_actions] Invalid ARIA role '{role}'. Falling back directly to click_by_text(name='{name}').")
        return await click_by_text(page, name, exact=exact)

    try:
        loc = page.get_by_role(role, name=name, exact=exact)
        target_loc = _select_role_locator(loc, nth)
        try:
            await target_loc.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
        except Exception as e:
            err_msg = str(e).lower()
            if any(term in err_msg for term in ["intercepts pointer events", "is receiving the click", "overlay", "covered"]):
                print(f"[playwright_actions] Pointer interception detected for click_by_role('{role}', '{name}'). Pressing Escape and retrying with force=True...")
                try:
                    await page.keyboard.press("Escape")
                    await asyncio.sleep(0.3)
                except Exception:
                    pass
                await target_loc.click(timeout=DEFAULT_ACTION_TIMEOUT_MS, force=True)
            else:
                raise
        await _post_action_wait(page)
        return True
    except Exception as exc:
        print(f"[playwright_actions] click_by_role('{role}', '{name}') failed: {exc}. Retrying fallback click_by_text(name='{name}')...")
        try:
            return await click_by_text(page, name, exact=False)
        except Exception:
            raise exc


async def click_by_text(page: Page, text: str, exact: bool = False) -> bool:
    loc = page.get_by_text(text, exact=exact)
    try:
        await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    except Exception as e:
        err_msg = str(e).lower()
        if any(term in err_msg for term in ["intercepts pointer events", "is receiving the click", "overlay", "covered"]):
            print(f"[playwright_actions] Pointer interception detected for click_by_text('{text}'). Pressing Escape and retrying with force=True...")
            try:
                await page.keyboard.press("Escape")
                await asyncio.sleep(0.3)
            except Exception:
                pass
            await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS, force=True)
        else:
            raise
    await _post_action_wait(page)
    return True


async def click_by_label(page: Page, label: str, exact: bool = False) -> bool:
    """
    Labels are for inputs/controls. If the model tries label for a link/button,
    fallback to text to avoid timeouts.
    """
    # Try label with full timeout (not 4s which is too short!)
    try:
        loc = page.get_by_label(label, exact=exact)
        await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)  # Use full 15s timeout
        await _post_action_wait(page)
        return True
    except Exception:
        pass

    # Fallback: visible text
    loc2 = page.get_by_text(label, exact=exact)
    await loc2.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await _post_action_wait(page)
    return True


async def type_by_label(page: Page, label: str, text: str, exact: bool = False) -> bool:
    loc = page.get_by_label(label, exact=exact)
    await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await loc.first.fill(text)
    await _post_action_wait(page)
    return True


async def type_by_placeholder(page: Page, placeholder: str, text: str, exact: bool = False) -> bool:
    loc = page.get_by_placeholder(placeholder, exact=exact)
    await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await loc.first.fill(text)
    await _post_action_wait(page)
    return True


async def type_by_role(
    page: Page,
    role: str,
    name: str,
    text: str,
    exact: bool = False,
    nth: Optional[int] = None,
) -> bool:
    """Click and fill an element matching ARIA ``role`` and accessible ``name``, optionally at index ``nth``."""
    loc = page.get_by_role(role, name=name, exact=exact)
    target_loc = _select_role_locator(loc, nth)
    await target_loc.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await target_loc.fill(text)
    await _post_action_wait(page)
    return True


# NEW: Multi-locator strategy type functions
async def type_by_id(page: Page, element_id: str, text: str) -> bool:
    """Type into element by ID"""
    loc = page.locator(f"#{element_id}")
    await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await loc.first.fill(text)
    await _post_action_wait(page)
    return True


async def type_by_name(page: Page, name: str, text: str) -> bool:
    """Type into element by name attribute"""
    loc = page.locator(f"[name='{name}']")
    await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await loc.first.fill(text)
    await _post_action_wait(page)
    return True


async def type_by_css(page: Page, css: str, text: str) -> bool:
    """Type into element by CSS selector"""
    loc = page.locator(css)
    await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await loc.first.fill(text)
    await _post_action_wait(page)
    return True


async def type_by_xpath(page: Page, xpath: str, text: str) -> bool:
    """Type into element by XPath"""
    loc = page.locator(f"xpath={xpath}")
    await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await loc.first.fill(text)
    await _post_action_wait(page)
    return True


async def type_by_aria_label(page: Page, aria_label: str, text: str) -> bool:
    """Type into element by aria-label attribute"""
    loc = page.locator(f"[aria-label='{aria_label}']")
    await loc.first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await loc.first.fill(text)
    await _post_action_wait(page)
    return True
# End of multi-locator type functions


async def wait_for_text(page: Page, text: str, timeout_ms: int = 10000) -> bool:
    await page.get_by_text(text, exact=False).first.wait_for(timeout=timeout_ms)
    return True


async def wait_for_role(
    page: Page,
    role: str,
    name: str,
    exact: bool = False,
    timeout_ms: int = 10000,
    nth: Optional[int] = None,
) -> bool:
    """Wait until an element matching ARIA ``role`` and accessible ``name`` (optionally ``nth``) is visible."""
    target_loc = _select_role_locator(page.get_by_role(role, name=name, exact=exact), nth)
    await target_loc.wait_for(timeout=timeout_ms)
    return True


async def press_key(page: Page, key: str) -> bool:
    await page.keyboard.press(key)
    await _post_action_wait(page, settle_ms=150)
    return True


_ARMED_DIALOG_HANDLER_ATTR = "_webai_dialog_handler"


def _iter_target_locators_sync_dict(page: Page, target: Dict[str, Any]) -> Locator:
    """Resolve a semantic target dictionary (`{"by": ...}`) into a Playwright Locator."""
    by = (target.get("by") or "").strip().lower()
    exact = bool(target.get("exact", False))

    if by == "label":
        return page.get_by_label(target.get("label") or target.get("value", ""), exact=exact)
    if by == "placeholder":
        return page.get_by_placeholder(target.get("placeholder") or target.get("value", ""), exact=exact)
    if by == "text":
        return page.get_by_text(target.get("text") or target.get("value", ""), exact=exact)
    if by == "role":
        role = target.get("role", "")
        name = target.get("name")
        return page.get_by_role(role, name=name, exact=exact)
    if by in ("test-id", "testid", "test_id"):
        val = target.get("value") or target.get("test_id") or target.get("testId") or ""
        return page.get_by_test_id(val)
    if by == "id":
        val = target.get("id") or target.get("value") or ""
        return page.locator(f"#{val}")
    if by == "name":
        val = target.get("name") or target.get("value") or ""
        return page.locator(f"[name='{val}']")
    if by in ("aria-label", "aria_label"):
        val = target.get("aria_label") or target.get("value") or ""
        return page.locator(f"[aria-label='{val}']")
    if by in ("css", "selector"):
        val = target.get("css") or target.get("selector") or target.get("value") or ""
        return page.locator(val)
    if by == "xpath":
        val = target.get("xpath") or target.get("value") or ""
        return page.locator(f"xpath={val}")

    raise ValueError(f"Unsupported locator strategy in target: {by!r}")


async def _iter_target_locators(
    page: Page,
    target: Union[str, Dict[str, Any], List[Dict[str, Any]]],
) -> List[Locator]:
    """Resolve a selector string, semantic target dict, or prioritized locator list into Playwright Locators."""
    if isinstance(target, str):
        clean_selector = target.strip()
        if not clean_selector:
            raise ValueError("Target selector string must not be empty.")
        return [page.locator(clean_selector)]

    if isinstance(target, dict):
        if "by" in target:
            return [_iter_target_locators_sync_dict(page, target)]
        if "type" in target and "value" in target:
            loc_obj = await _create_locator_obj(page, target)
            if loc_obj is None:
                raise ValueError(f"Unsupported locator entry: {target!r}")
            return [loc_obj]
        selector_val = target.get("selector") or target.get("css")
        if isinstance(selector_val, str) and selector_val.strip():
            return [page.locator(selector_val.strip())]
        raise ValueError(f"Invalid target dictionary: {target!r}")

    if isinstance(target, list):
        sorted_locs = sorted(
            (loc for loc in target if isinstance(loc, dict)),
            key=lambda item: LOCATOR_PRIORITY.get(item.get("type"), 99),
        )
        resolved: List[Locator] = []
        for loc_dict in sorted_locs:
            loc_obj = await _create_locator_obj(page, loc_dict)
            if loc_obj is not None:
                resolved.append(loc_obj)
        if not resolved:
            raise ValueError(f"No valid locators found in target list: {target!r}")
        return resolved

    raise ValueError(f"Unsupported target type: {type(target).__name__}")


async def hover_by_text(
    page: Page,
    text: str,
    exact: bool = False,
    timeout_ms: int = DEFAULT_ACTION_TIMEOUT_MS,
) -> bool:
    """Hover over the first element matching the given visible text."""
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("hover_by_text requires non-empty text.")
    await page.get_by_text(clean_text, exact=exact).first.hover(timeout=timeout_ms)
    await _post_action_wait(page, settle_ms=150)
    return True


async def hover_target(
    page: Page,
    target: Union[str, Dict[str, Any], List[Dict[str, Any]]],
    timeout_ms: int = DEFAULT_ACTION_TIMEOUT_MS,
) -> bool:
    """Hover over a target resolved from a CSS selector, semantic target dict, or 13-tier locator list."""
    locators = await _iter_target_locators(page, target)
    last_exc: Optional[Exception] = None
    for locator in locators:
        try:
            await locator.first.hover(timeout=timeout_ms)
            await _post_action_wait(page, settle_ms=150)
            return True
        except (PlaywrightTimeoutError, PlaywrightError, RuntimeError) as exc:
            last_exc = exc
            continue
    if last_exc is not None:
        raise last_exc
    return False


def _validate_upload_paths(
    file_paths: Union[str, Sequence[str]],
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> List[str]:
    """Validate upload file paths, optionally enforcing allowed root directories."""
    if isinstance(file_paths, str):
        raw_list: List[str] = [file_paths]
    elif isinstance(file_paths, Sequence):
        raw_list = [str(p) for p in file_paths]
    else:
        raise ValueError(f"file_paths must be a path string or sequence of paths, got {type(file_paths).__name__}")

    if not raw_list:
        raise ValueError("file_paths must contain at least one file path.")

    roots_to_check: List[Path] = []
    if allowed_roots:
        roots_to_check = [Path(r).expanduser().resolve(strict=False) for r in allowed_roots]
    else:
        env_root = (os.getenv("WEBAI_UPLOAD_ROOT") or "").strip()
        if env_root:
            roots_to_check = [Path(env_root).expanduser().resolve(strict=False)]

    validated: List[str] = []
    for raw_path in raw_list:
        cleaned = raw_path.strip()
        if not cleaned or "\x00" in cleaned:
            raise ValueError(f"Invalid upload file path: {raw_path!r}")

        resolved = Path(cleaned).expanduser().resolve(strict=False)
        if roots_to_check and not any(resolved.is_relative_to(root) for root in roots_to_check):
            raise PermissionError(f"Upload path '{resolved}' is outside allowed upload directories.")
        if not resolved.exists():
            raise FileNotFoundError(f"Upload file not found: '{resolved}'")
        if not resolved.is_file():
            raise ValueError(f"Upload path is not a regular file: '{resolved}'")
        validated.append(str(resolved))

    return validated


async def file_upload(
    page: Page,
    target: Union[str, Dict[str, Any], List[Dict[str, Any]]],
    file_paths: Union[str, Sequence[str]],
    timeout_ms: int = DEFAULT_ACTION_TIMEOUT_MS,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Dict[str, Any]:
    """Upload one or more validated files via `locator.set_input_files` with `file_chooser` fallback."""
    validated_paths = _validate_upload_paths(file_paths, allowed_roots=allowed_roots)
    locators = await _iter_target_locators(page, target)

    last_exc: Optional[Exception] = None
    for locator in locators:
        try:
            await locator.first.set_input_files(validated_paths, timeout=timeout_ms)
            await _post_action_wait(page, settle_ms=200)
            return {
                "success": True,
                "method": "set_input_files",
                "files": validated_paths,
            }
        except (PlaywrightTimeoutError, TimeoutError) as exc:
            last_exc = exc
            continue
        except (PlaywrightError, RuntimeError, TypeError, ValueError) as exc:
            # Non-file-input triggers (e.g., styled upload buttons) require native file_chooser interception.
            last_exc = exc
            try:
                async with page.expect_file_chooser(timeout=timeout_ms) as fc_info:
                    await locator.first.click(timeout=timeout_ms)
                file_chooser: FileChooser = await fc_info.value
                await file_chooser.set_files(validated_paths)
                await _post_action_wait(page, settle_ms=200)
                return {
                    "success": True,
                    "method": "file_chooser",
                    "files": validated_paths,
                }
            except (PlaywrightTimeoutError, PlaywrightError, TimeoutError, RuntimeError, ValueError) as fc_exc:
                last_exc = fc_exc
                continue

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("Failed to upload files: no matching upload locator succeeded.")


async def handle_dialog(
    page: Page,
    action: str = "accept",
    prompt_text: Optional[str] = None,
    timeout_ms: int = DEFAULT_ACTION_TIMEOUT_MS,
    wait_for_dialog: bool = False,
) -> Dict[str, Any]:
    """Safely arm or await a one-shot Playwright `dialog` listener without leaking handlers."""
    clean_action = (action or "").strip().lower()
    if clean_action not in {"accept", "dismiss"}:
        raise ValueError(f"Invalid dialog action: {action!r}. Expected 'accept' or 'dismiss'.")

    if not hasattr(page, "on") or not hasattr(page, "remove_listener"):
        raise TypeError("Page object must support 'on' and 'remove_listener' for dialog handling.")

    prev_handler = getattr(page, _ARMED_DIALOG_HANDLER_ATTR, None)
    if prev_handler is not None:
        try:
            page.remove_listener("dialog", prev_handler)
        except (AttributeError, RuntimeError, TypeError):
            pass
        setattr(page, _ARMED_DIALOG_HANDLER_ATTR, None)

    loop = asyncio.get_running_loop()
    dialog_future: asyncio.Future[Dict[str, Any]] = loop.create_future()

    async def _on_dialog(dialog: Dialog) -> None:
        try:
            page.remove_listener("dialog", _on_dialog)
        except (AttributeError, RuntimeError, TypeError):
            pass
        if getattr(page, _ARMED_DIALOG_HANDLER_ATTR, None) is _on_dialog:
            setattr(page, _ARMED_DIALOG_HANDLER_ATTR, None)

        try:
            dialog_type = str(getattr(dialog, "type", "") or "")
            dialog_message = str(getattr(dialog, "message", "") or "")
            if clean_action == "accept":
                if prompt_text is not None:
                    await dialog.accept(prompt_text)
                else:
                    await dialog.accept()
            else:
                await dialog.dismiss()

            payload: Dict[str, Any] = {
                "handled": True,
                "action": clean_action,
                "dialog_type": dialog_type,
                "message": dialog_message,
            }
            if not dialog_future.done():
                dialog_future.set_result(payload)
        except (PlaywrightError, PlaywrightTimeoutError, RuntimeError, ValueError, TypeError) as exc:
            if not dialog_future.done():
                dialog_future.set_exception(exc)

    setattr(page, _ARMED_DIALOG_HANDLER_ATTR, _on_dialog)
    page.on("dialog", _on_dialog)

    if not wait_for_dialog:
        return {
            "armed": True,
            "action": clean_action,
            "prompt_text": prompt_text,
        }

    try:
        return await asyncio.wait_for(dialog_future, timeout=max(0.001, timeout_ms / 1000.0))
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise TimeoutError(f"Timed out after {timeout_ms}ms waiting for browser dialog.") from exc
    finally:
        try:
            page.remove_listener("dialog", _on_dialog)
        except (AttributeError, RuntimeError, TypeError):
            pass
        if getattr(page, _ARMED_DIALOG_HANDLER_ATTR, None) is _on_dialog:
            setattr(page, _ARMED_DIALOG_HANDLER_ATTR, None)


async def select_smart(page: Page, target: Dict[str, Any], option_text: str) -> bool:
    """
    Works for:
    - Native <select> (uses select_option)
    - Custom dropdowns (click dropdown -> click option text)
    """
    dropdown = (await _target_locator(page, target)).first

    # Try native select first
    try:
        tag = await dropdown.evaluate("el => (el && el.tagName ? el.tagName.toLowerCase() : '')")
        if tag == "select":
            try:
                await dropdown.select_option(label=option_text)
            except Exception:
                await dropdown.select_option(value=option_text)
            await _post_action_wait(page)
            return True
    except Exception:
        pass

    # Custom dropdown fallback
    await dropdown.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)

    # Try typical option roles first, then text fallback
    try:
        await page.get_by_role("option", name=option_text, exact=False).first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
        await _post_action_wait(page)
        return True
    except Exception:
        pass

    await page.get_by_text(option_text, exact=False).first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await _post_action_wait(page)
    return True


async def select_search_smart(page: Page, target: Dict[str, Any], query: str, option_text: str) -> bool:
    """
    For searchable dropdowns (MUI/React etc.):
    click dropdown -> type query -> click option_text
    """
    dropdown = (await _target_locator(page, target)).first
    await dropdown.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)

    if query:
        await page.keyboard.type(query)
        # small wait for dropdown to filter options
        await asyncio.sleep(0.25)

    try:
        await page.get_by_role("option", name=option_text, exact=False).first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
        await _post_action_wait(page)
        return True
    except Exception:
        pass

    await page.get_by_text(option_text, exact=False).first.click(timeout=DEFAULT_ACTION_TIMEOUT_MS)
    await _post_action_wait(page)
    return True


# =============================================================================
# Agentic Data Extraction Wrappers (Decision 21)
# =============================================================================

async def extract_text(page: Page, target: Any) -> str:
    """
    Extract visible text from the target element using fallback locators.
    """
    locators = []
    if isinstance(target, str):
        locators = [{"type": "css", "value": target}, {"type": "text", "value": target}]
    elif isinstance(target, dict):
        by = (target.get("by") or "").strip().lower()
        if by == "label":
            locators = [{"type": "label", "value": target.get("label", "")}]
        elif by == "placeholder":
            locators = [{"type": "placeholder", "value": target.get("placeholder", "")}]
        elif by == "text":
            locators = [{"type": "text", "value": target.get("text", "")}]
        elif by == "role":
            locators = [{"type": "role", "value": target.get("role", ""), "name": target.get("name", "")}]
        elif by == "id":
            locators = [{"type": "id", "value": target.get("id", target.get("value", ""))}]
        elif by == "css":
            locators = [{"type": "css", "value": target.get("css", target.get("selector", target.get("value", "")))}]
        elif by == "xpath":
            locators = [{"type": "xpath", "value": target.get("xpath", target.get("value", ""))}]
        elif "type" in target and "value" in target:
            locators = [target]
        else:
            val = target.get("text") or target.get("label") or target.get("name") or target.get("value") or ""
            if val:
                locators = [{"type": "text", "value": val}]
    elif isinstance(target, list):
        locators = target

    if not locators:
        raise ValueError(f"extract_text requires a valid target locator, got: {target}")

    return await extract_with_fallback(page, locators, extract_type="text")


async def extract_table(page: Page, target: Any) -> Dict[str, Any]:
    """
    Extract tabular data from the target table element with auto-detected columns and pagination.
    Resolves the target to a Playwright Locator first to avoid document.querySelector syntax errors.
    """
    table_selector = "table"
    columns = []
    column_indices = []
    max_pages = 1
    locator = None

    if isinstance(target, str):
        table_selector = target
        locator = page.locator(table_selector)
    elif isinstance(target, dict):
        by = (target.get("by") or "").strip().lower()
        if by == "css" or "css" in target:
            table_selector = target.get("css") or target.get("selector") or "table"
            locator = page.locator(table_selector)
        elif by == "id" or "id" in target:
            table_selector = f"#{target.get('id')}"
            locator = page.locator(table_selector)
        elif by == "text" or "text" in target:
            val = target.get("text", "")
            if val:
                locator = page.locator(f"table:has-text('{val}')")
                table_selector = f"table:has-text('{val}')"
            else:
                locator = page.locator("table")
                table_selector = "table"
        elif target.get("selector"):
            table_selector = target.get("selector")
            locator = page.locator(table_selector)
        else:
            locator = page.locator("table")

        columns = target.get("columns") or []
        column_indices = target.get("column_indices") or []
        max_pages = int(target.get("max_pages", 1))
    elif hasattr(target, "first") and hasattr(target, "evaluate"):
        locator = target

    target_node = locator if locator is not None else page.locator(table_selector)

    return await extract_table_data(
        target_node,
        table_selector=table_selector,
        column_indices=column_indices,
        columns=columns,
        max_pages=max_pages,
    )


# -----------------------------------------------------------------------------
# Compatibility shim:
# ai.py expects playwright_actions.get_snapshot(page)
# Some versions only implement get_dom_snapshot(page).
# -----------------------------------------------------------------------------

import base64
from typing import Any, Dict
from playwright.async_api import Page

async def get_snapshot(page: Page) -> Dict[str, Any]:
    """
    Returns a snapshot payload compatible with ai.py:
      {
        "dom": <dom_snapshot>,
        "screenshot": <base64 jpeg>,
        "pixelRatio": <float>,
        "viewportWidth": <int>,
        "viewportHeight": <int>,
        "layoutMetrics": <layout_metrics>,
      }
    """
    # DOM snapshot
    dom_payload = await get_dom_snapshot(page)
    if isinstance(dom_payload, dict):
        dom_string = dom_payload.get("dom") if "dom" in dom_payload else json.dumps(dom_payload)
    else:
        dom_string = str(dom_payload or "")

    # Smaller screenshot to avoid websocket payload bloat
    screenshot_bytes = await page.screenshot(type="jpeg", quality=45, scale="css")
    if not isinstance(screenshot_bytes, (bytes, bytearray)):
        screenshot_bytes = str(screenshot_bytes or "").encode("utf-8")

    # Layout metrics (if supported by cdp)
    layout_metrics = None
    if hasattr(cdp, "get_layout_metrics"):
        try:
            layout_metrics = await cdp.get_layout_metrics(page)
        except Exception:
            pass

    # Viewport info via page evaluation
    vp = {}
    try:
        vp_eval = await page.evaluate("() => ({ viewportWidth: window.innerWidth, viewportHeight: window.innerHeight, pixelRatio: window.devicePixelRatio })")
        if isinstance(vp_eval, dict):
            vp.update(vp_eval)
    except Exception:
        pass

    if layout_metrics and isinstance(layout_metrics, dict):
        cs = layout_metrics.get("contentSize") or layout_metrics.get("cssContentSize") or {}
        if cs.get("width") and not vp.get("viewportWidth"):
            vp["viewportWidth"] = cs.get("width")
        if cs.get("height") and not vp.get("viewportHeight"):
            vp["viewportHeight"] = cs.get("height")

    res = {
        "dom": dom_string,
        "screenshot": base64.b64encode(screenshot_bytes).decode("utf-8"),
        "pixelRatio": vp.get("pixelRatio", 1),
        "viewportWidth": vp.get("viewportWidth", 0),
        "viewportHeight": vp.get("viewportHeight", 0),
    }
    if layout_metrics is not None:
        res["layoutMetrics"] = layout_metrics
    return res


# =============================================================================
# Explicit Multi-Tab, History & Viewport Resize Controls
# =============================================================================


def _is_page_closed(page: Any) -> bool:
    """Return True if a Playwright Page explicitly reports itself closed."""
    is_closed_fn = getattr(page, "is_closed", None)
    if callable(is_closed_fn):
        try:
            return is_closed_fn() is True
        except (AttributeError, RuntimeError, TypeError):
            return False
    return False


def _live_context_pages(page: Page) -> List[Page]:
    """Return all non-closed pages from ``page.context.pages`` in creation order."""
    ctx = getattr(page, "context", None)
    raw_pages = getattr(ctx, "pages", None) if ctx is not None else None
    if ctx is not None and isinstance(raw_pages, (list, tuple)):
        return [p for p in raw_pages if not _is_page_closed(p)]
    return []


def _set_active_page(
    context: Any,
    target_page: Page,
    live_pages: Optional[Sequence[Page]] = None,
) -> None:
    """Persist explicit active tab tracking on the browser context."""
    if context is None:
        return
    setattr(context, _ACTIVE_PAGE_ATTR, target_page)
    if live_pages is not None:
        snapshot = list(live_pages)
    else:
        raw_pages = getattr(context, "pages", None)
        snapshot = [p for p in raw_pages if not _is_page_closed(p)] if isinstance(raw_pages, (list, tuple)) else []
    setattr(context, _KNOWN_PAGES_ATTR, snapshot)


def get_active_page(page: Page) -> Page:
    """Resolve the active Playwright Page, honoring explicit tab selection.

    Falls back to ``page.context.pages[-1]`` when no tab was explicitly selected
    or when an external popup/``target="_blank"`` tab opens after selection.
    """
    ctx = getattr(page, "context", None)
    live_pages = _live_context_pages(page)
    if ctx is None or not live_pages:
        return page

    tracked = getattr(ctx, _ACTIVE_PAGE_ATTR, None)
    known = getattr(ctx, _KNOWN_PAGES_ATTR, None)

    if tracked is not None and any(p is tracked for p in live_pages) and not _is_page_closed(tracked):
        if isinstance(known, list):
            new_tab_opened = any(all(p is not k for k in known) for p in live_pages)
            if new_tab_opened:
                latest = live_pages[-1]
                _set_active_page(ctx, latest, live_pages)
                return latest
        return tracked

    return live_pages[-1]


def _validate_timeout_ms(timeout_ms: int, default_ms: int = DEFAULT_NAV_TIMEOUT_MS) -> int:
    """Validate an explicit millisecond timeout within ``1..MAX_TIMEOUT_MS``."""
    if timeout_ms is None:
        return default_ms
    if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int):
        raise ValueError(f"timeout_ms must be an integer, got {type(timeout_ms).__name__}.")
    if timeout_ms < 1 or timeout_ms > MAX_TIMEOUT_MS:
        raise ValueError(f"timeout_ms must be between 1 and {MAX_TIMEOUT_MS}, got {timeout_ms}.")
    return timeout_ms


def _validate_wait_until(wait_until: str) -> str:
    """Validate Playwright navigation ``wait_until`` lifecycle state."""
    clean = (wait_until or "").strip().lower()
    if clean not in VALID_WAIT_UNTIL:
        raise ValueError(
            f"Invalid wait_until: {wait_until!r}. Expected one of {sorted(VALID_WAIT_UNTIL)}."
        )
    return clean


def _validate_tab_index(index: int, count: int) -> int:
    """Validate a 0-based tab index against the current tab count."""
    if isinstance(index, bool) or not isinstance(index, int):
        raise ValueError(f"Tab index must be an integer, got {type(index).__name__}.")
    if index < 0 or index >= count:
        raise ValueError(f"Tab index {index} out of bounds (0..{count - 1}).")
    return index


def _normalize_tab_url(url: str) -> str:
    """Validate and normalize a URL supplied to ``tab_new``."""
    if not isinstance(url, str):
        raise ValueError(f"url must be a string, got {type(url).__name__}.")
    cleaned = url.strip()
    if not cleaned or "\x00" in cleaned or cleaned.lower() in {"url", "http://", "https://"}:
        raise ValueError(f"Invalid tab URL: {url!r}.")
    if not (
        cleaned.startswith("http://")
        or cleaned.startswith("https://")
        or cleaned.startswith("about:")
        or cleaned.startswith("data:")
        or cleaned.startswith("file://")
    ):
        cleaned = "https://" + cleaned
    return cleaned


async def _safe_page_title(page: Page) -> str:
    """Fetch ``await page.title()`` safely, returning ``''`` on timeout or unsupported errors."""
    title_fn = getattr(page, "title", None)
    if not callable(title_fn):
        return ""
    try:
        title_val = await title_fn()
        return str(title_val or "")
    except (
        PlaywrightTimeoutError,
        PlaywrightError,
        asyncio.TimeoutError,
        TimeoutError,
        AttributeError,
        RuntimeError,
        TypeError,
    ):
        return ""


async def _bring_to_front_best_effort(page: Page) -> None:
    """Focus a Playwright Page when supported without failing headless/mock contexts."""
    bring_fn = getattr(page, "bring_to_front", None)
    if not callable(bring_fn):
        return
    try:
        await bring_fn()
    except (PlaywrightError, PlaywrightTimeoutError, AttributeError, RuntimeError, TypeError):
        pass


async def tab_list(page: Page) -> Dict[str, Any]:
    """List open browser tabs with 0-based indices, URLs, titles, and active state."""
    live_pages = _live_context_pages(page)
    if not live_pages:
        live_pages = [page]
    active = get_active_page(page)

    tabs: List[Dict[str, Any]] = []
    active_index = 0
    for idx, tab in enumerate(live_pages):
        is_active = tab is active
        if is_active:
            active_index = idx
        tabs.append(
            {
                "index": idx,
                "url": str(getattr(tab, "url", "") or ""),
                "title": await _safe_page_title(tab),
                "active": is_active,
            }
        )

    return {
        "active_index": active_index,
        "count": len(tabs),
        "tabs": tabs,
    }


async def tab_new(
    page: Page,
    url: Optional[str] = None,
    timeout_ms: int = DEFAULT_NAV_TIMEOUT_MS,
) -> Dict[str, Any]:
    """Open a new browser tab, optionally navigate to ``url``, and mark it active."""
    validated_timeout = _validate_timeout_ms(timeout_ms, DEFAULT_NAV_TIMEOUT_MS)
    normalized_url = _normalize_tab_url(url) if url is not None else None

    ctx = getattr(page, "context", None)
    if ctx is None or not callable(getattr(ctx, "new_page", None)):
        raise RuntimeError("Browser context is unavailable for opening a new tab.")

    new_page = await ctx.new_page()
    live_pages = _live_context_pages(new_page) or [new_page]
    _set_active_page(ctx, new_page, live_pages)
    await _bring_to_front_best_effort(new_page)

    if normalized_url is not None:
        await new_page.goto(normalized_url, wait_until="domcontentloaded", timeout=validated_timeout)
        await _post_action_wait(new_page, settle_ms=150)

    live_pages = _live_context_pages(new_page) or [new_page]
    idx = next((i for i, p in enumerate(live_pages) if p is new_page), len(live_pages) - 1)
    return {
        "success": True,
        "index": idx,
        "count": len(live_pages),
        "url": str(getattr(new_page, "url", "") or ""),
        "title": await _safe_page_title(new_page),
    }


async def tab_select(page: Page, index: int) -> Dict[str, Any]:
    """Select an open browser tab by 0-based index and persist it as the active tab."""
    ctx = getattr(page, "context", None)
    raw_pages = getattr(ctx, "pages", None) if ctx is not None else None
    if ctx is not None and isinstance(raw_pages, (list, tuple)):
        pages_list = list(raw_pages)
    else:
        pages_list = [page]

    idx = _validate_tab_index(index, len(pages_list))
    target = pages_list[idx]
    if _is_page_closed(target):
        raise RuntimeError(f"Tab at index {idx} is already closed.")

    live_pages = [p for p in pages_list if not _is_page_closed(p)]
    _set_active_page(ctx, target, live_pages)
    await _bring_to_front_best_effort(target)

    return {
        "success": True,
        "index": idx,
        "count": len(live_pages),
        "url": str(getattr(target, "url", "") or ""),
        "title": await _safe_page_title(target),
    }


async def tab_close(page: Page, index: Optional[int] = None) -> Dict[str, Any]:
    """Close a browser tab by index (or the active tab when ``index`` is None).

    Refuses to close the last remaining tab to avoid destroying the browser context.
    """
    ctx = getattr(page, "context", None)
    live_pages = _live_context_pages(page)
    if not live_pages:
        raise RuntimeError("No open tabs available to close.")

    prev_active = get_active_page(page)
    if index is None:
        target_index = next(
            (i for i, p in enumerate(live_pages) if p is prev_active),
            len(live_pages) - 1,
        )
    else:
        target_index = _validate_tab_index(index, len(live_pages))

    if len(live_pages) <= 1:
        raise ValueError("Cannot close the last remaining browser tab.")

    target = live_pages[target_index]
    closed_url = str(getattr(target, "url", "") or "")
    await target.close()

    remaining = [p for p in _live_context_pages(page) if p is not target]
    if not remaining:
        raise RuntimeError("No remaining tabs after close.")

    if prev_active is not target and any(p is prev_active for p in remaining):
        new_active = prev_active
    else:
        fallback_idx = min(target_index, len(remaining) - 1)
        new_active = remaining[fallback_idx]

    _set_active_page(ctx, new_active, remaining)
    await _bring_to_front_best_effort(new_active)
    active_idx = next((i for i, p in enumerate(remaining) if p is new_active), 0)

    return {
        "success": True,
        "closed_index": target_index,
        "closed_url": closed_url,
        "active_index": active_idx,
        "count": len(remaining),
        "url": str(getattr(new_active, "url", "") or ""),
    }


async def go_back(
    page: Page,
    timeout_ms: int = DEFAULT_NAV_TIMEOUT_MS,
    wait_until: str = "domcontentloaded",
) -> Dict[str, Any]:
    """Navigate back one entry in browser history with bounded timeout and state validation."""
    validated_timeout = _validate_timeout_ms(timeout_ms, DEFAULT_NAV_TIMEOUT_MS)
    validated_wait = _validate_wait_until(wait_until)
    resp = await page.go_back(timeout=validated_timeout, wait_until=validated_wait)
    if resp is not None:
        await _post_action_wait(page, settle_ms=150)
    return {
        "success": True,
        "navigated": resp is not None,
        "url": str(getattr(page, "url", "") or ""),
    }


async def go_forward(
    page: Page,
    timeout_ms: int = DEFAULT_NAV_TIMEOUT_MS,
    wait_until: str = "domcontentloaded",
) -> Dict[str, Any]:
    """Navigate forward one entry in browser history with bounded timeout and state validation."""
    validated_timeout = _validate_timeout_ms(timeout_ms, DEFAULT_NAV_TIMEOUT_MS)
    validated_wait = _validate_wait_until(wait_until)
    resp = await page.go_forward(timeout=validated_timeout, wait_until=validated_wait)
    if resp is not None:
        await _post_action_wait(page, settle_ms=150)
    return {
        "success": True,
        "navigated": resp is not None,
        "url": str(getattr(page, "url", "") or ""),
    }


async def reload(
    page: Page,
    timeout_ms: int = DEFAULT_NAV_TIMEOUT_MS,
    wait_until: str = "domcontentloaded",
) -> Dict[str, Any]:
    """Reload the current page with bounded timeout and wait_until validation."""
    validated_timeout = _validate_timeout_ms(timeout_ms, DEFAULT_NAV_TIMEOUT_MS)
    validated_wait = _validate_wait_until(wait_until)
    resp = await page.reload(timeout=validated_timeout, wait_until=validated_wait)
    await _post_action_wait(page, settle_ms=150)
    return {
        "success": True,
        "reloaded": True,
        "status": getattr(resp, "status", None),
        "url": str(getattr(page, "url", "") or ""),
    }


async def resize(page: Page, width: int, height: int) -> Dict[str, Any]:
    """Resize the Playwright page viewport within strict width/height bounds."""
    if isinstance(width, bool) or not isinstance(width, int):
        raise ValueError(f"width must be an integer, got {type(width).__name__}.")
    if isinstance(height, bool) or not isinstance(height, int):
        raise ValueError(f"height must be an integer, got {type(height).__name__}.")
    if width < MIN_VIEWPORT_WIDTH or width > MAX_VIEWPORT_WIDTH:
        raise ValueError(
            f"width must be between {MIN_VIEWPORT_WIDTH} and {MAX_VIEWPORT_WIDTH}, got {width}."
        )
    if height < MIN_VIEWPORT_HEIGHT or height > MAX_VIEWPORT_HEIGHT:
        raise ValueError(
            f"height must be between {MIN_VIEWPORT_HEIGHT} and {MAX_VIEWPORT_HEIGHT}, got {height}."
        )

    await page.set_viewport_size({"width": width, "height": height})
    return {
        "success": True,
        "width": width,
        "height": height,
    }