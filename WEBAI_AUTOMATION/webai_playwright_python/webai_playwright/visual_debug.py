"""
Opt-in low-level mouse primitives and non-destructive visual debug overlays.

Isolated Rule 9 helper module providing:
1. Bounds-validated low-level mouse primitives (`mouse_down`, `mouse_up`,
   `mouse_move_xy`, `mouse_drag_xy`) delegating to Playwright ``page.mouse``.
2. Temporary, non-destructive ``pointer-events: none`` fixed DOM overlays tagged
   with ``data-webai-debug-overlay="1"`` (`highlight_element`, `annotate_page`,
   `clear_annotations`) without mutating target DOM elements.
"""
from __future__ import annotations

import asyncio
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from playwright.async_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
)

from . import playwright_actions
from .config import LOGS_ENABLED

DEBUG_OVERLAY_ATTR: str = "data-webai-debug-overlay"

MIN_COORD: float = 0.0
MAX_COORD: float = 16384.0
MIN_STEPS: int = 1
MAX_STEPS: int = 200
MIN_CLICK_COUNT: int = 1
MAX_CLICK_COUNT: int = 5
DEFAULT_TIMEOUT_MS: int = 5000
DEFAULT_OVERLAY_COLOR: str = "#ff5722"

VALID_MOUSE_BUTTONS: frozenset[str] = frozenset({"left", "right", "middle"})

_SAFE_CSS_COLOR_RE: "re.Pattern[str]" = re.compile(
    r"^(?:#[0-9a-fA-F]{3,8}|[a-zA-Z]{1,32}|(?:rgb|rgba|hsl|hsla)\(\s*[0-9.%,\s/-]+\s*\))$"
)

_PLAYWRIGHT_RUNTIME_ERRORS = (
    PlaywrightTimeoutError,
    PlaywrightError,
    asyncio.TimeoutError,
    TimeoutError,
    RuntimeError,
)

_INJECT_OVERLAYS_JS: str = """
({ attr, overlays }) => {
    const root = document.body || document.documentElement;
    if (!root || !Array.isArray(overlays)) {
        return 0;
    }
    let count = 0;
    for (const item of overlays) {
        if (!item) continue;
        const box = document.createElement("div");
        box.setAttribute(attr, "1");
        box.style.setProperty("position", "fixed", "important");
        box.style.setProperty("left", `${Number(item.x)}px`, "important");
        box.style.setProperty("top", `${Number(item.y)}px`, "important");
        box.style.setProperty("width", `${Number(item.width)}px`, "important");
        box.style.setProperty("height", `${Number(item.height)}px`, "important");
        box.style.setProperty("border", `2px solid ${item.color || "#ff5722"}`, "important");
        box.style.setProperty("background", "transparent", "important");
        box.style.setProperty("box-sizing", "border-box", "important");
        box.style.setProperty("pointer-events", "none", "important");
        box.style.setProperty("z-index", "2147483647", "important");
        box.style.setProperty("margin", "0", "important");
        box.style.setProperty("padding", "0", "important");

        if (item.label !== null && item.label !== undefined && String(item.label) !== "") {
            const badge = document.createElement("div");
            badge.textContent = String(item.label);
            badge.style.setProperty("position", "absolute", "important");
            badge.style.setProperty("left", "-2px", "important");
            badge.style.setProperty("top", Number(item.y) >= 22 ? "-22px" : "0px", "important");
            badge.style.setProperty("background", item.color || "#ff5722", "important");
            badge.style.setProperty("color", "#ffffff", "important");
            badge.style.setProperty("font-family", "system-ui, -apple-system, sans-serif", "important");
            badge.style.setProperty("font-size", "11px", "important");
            badge.style.setProperty("font-weight", "600", "important");
            badge.style.setProperty("line-height", "1.2", "important");
            badge.style.setProperty("padding", "2px 6px", "important");
            badge.style.setProperty("border-radius", "3px", "important");
            badge.style.setProperty("white-space", "nowrap", "important");
            badge.style.setProperty("pointer-events", "none", "important");
            box.appendChild(badge);
        }

        root.appendChild(box);
        count += 1;
    }
    return count;
}
""".strip()

_CLEAR_OVERLAYS_JS: str = """
(attr) => {
    const nodes = document.querySelectorAll(`[${attr}="1"]`);
    let removed = 0;
    nodes.forEach((node) => {
        if (node && typeof node.remove === "function") {
            node.remove();
            removed += 1;
        }
    });
    return removed;
}
""".strip()


def _validate_coord(value: Any, name: str) -> float:
    """Validate a finite numeric coordinate within [0, 16384]."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be an int or float (not bool), got {type(value).__name__}.")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{name} must be a finite number (not NaN or Inf), got {value!r}.")
    if num < MIN_COORD or num > MAX_COORD:
        raise ValueError(f"{name} must be between {MIN_COORD} and {MAX_COORD}, got {num}.")
    return num


def _validate_dimension(value: Any, name: str) -> float:
    """Validate a positive finite overlay dimension within (0, 16384]."""
    num = _validate_coord(value, name)
    if num <= 0.0:
        raise ValueError(f"{name} must be > 0, got {num}.")
    return num


def _validate_button(button: Any) -> str:
    """Validate a Playwright mouse button identifier."""
    if not isinstance(button, str) or button not in VALID_MOUSE_BUTTONS:
        raise ValueError(
            f"button must be one of {sorted(VALID_MOUSE_BUTTONS)}, got {button!r}."
        )
    return button


def _validate_int_range(value: Any, name: str, min_value: int, max_value: int) -> int:
    """Validate an integer parameter (excluding bool) within [min_value, max_value]."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"{name} must be an int between {min_value} and {max_value}, got {value!r}."
        )
    if value < min_value or value > max_value:
        raise ValueError(f"{name} must be between {min_value} and {max_value}, got {value}.")
    return value


def _validate_color(color: Any) -> str:
    """Validate a CSS color string to prevent style injection."""
    if not isinstance(color, str):
        raise ValueError(f"color must be a CSS color string, got {type(color).__name__}.")
    cleaned = color.strip()
    if not cleaned or not _SAFE_CSS_COLOR_RE.match(cleaned):
        raise ValueError(f"Invalid CSS color string: {color!r}.")
    return cleaned


def _require_mouse(page: Any) -> Any:
    """Extract and validate ``page.mouse`` from a Playwright Page."""
    if page is None:
        raise ValueError("page must not be None.")
    mouse = getattr(page, "mouse", None)
    if mouse is None:
        raise ValueError("page does not expose a Playwright mouse interface.")
    return mouse


async def mouse_down(
    page: Any,
    *,
    button: str = "left",
    click_count: int = 1,
) -> Dict[str, Any]:
    """Press a mouse button down with strict button and click_count validation."""
    valid_button = _validate_button(button)
    valid_count = _validate_int_range(
        click_count, "click_count", MIN_CLICK_COUNT, MAX_CLICK_COUNT
    )
    mouse = _require_mouse(page)
    try:
        await mouse.down(button=valid_button, click_count=valid_count)
        return {
            "ok": True,
            "button": valid_button,
            "click_count": valid_count,
        }
    except _PLAYWRIGHT_RUNTIME_ERRORS as exc:
        if LOGS_ENABLED:
            print(f"[visual_debug] mouse_down failed: {exc}")
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


async def mouse_up(
    page: Any,
    *,
    button: str = "left",
    click_count: int = 1,
) -> Dict[str, Any]:
    """Release a mouse button with strict button and click_count validation."""
    valid_button = _validate_button(button)
    valid_count = _validate_int_range(
        click_count, "click_count", MIN_CLICK_COUNT, MAX_CLICK_COUNT
    )
    mouse = _require_mouse(page)
    try:
        await mouse.up(button=valid_button, click_count=valid_count)
        return {
            "ok": True,
            "button": valid_button,
            "click_count": valid_count,
        }
    except _PLAYWRIGHT_RUNTIME_ERRORS as exc:
        if LOGS_ENABLED:
            print(f"[visual_debug] mouse_up failed: {exc}")
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


async def mouse_move_xy(
    page: Any,
    x: float,
    y: float,
    *,
    steps: int = 1,
) -> Dict[str, Any]:
    """Move the mouse cursor to viewport coordinates ``(x, y)`` over ``steps`` increments."""
    valid_x = _validate_coord(x, "x")
    valid_y = _validate_coord(y, "y")
    valid_steps = _validate_int_range(steps, "steps", MIN_STEPS, MAX_STEPS)
    mouse = _require_mouse(page)
    try:
        await mouse.move(valid_x, valid_y, steps=valid_steps)
        return {
            "ok": True,
            "x": valid_x,
            "y": valid_y,
            "steps": valid_steps,
        }
    except _PLAYWRIGHT_RUNTIME_ERRORS as exc:
        if LOGS_ENABLED:
            print(f"[visual_debug] mouse_move_xy failed: {exc}")
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


async def mouse_drag_xy(
    page: Any,
    start_x: float,
    start_y: float,
    end_x: float,
    end_y: float,
    *,
    steps: int = 10,
    button: str = "left",
) -> Dict[str, Any]:
    """Drag the pointer from ``(start_x, start_y)`` to ``(end_x, end_y)`` using explicit mouse calls."""
    valid_start_x = _validate_coord(start_x, "start_x")
    valid_start_y = _validate_coord(start_y, "start_y")
    valid_end_x = _validate_coord(end_x, "end_x")
    valid_end_y = _validate_coord(end_y, "end_y")
    valid_steps = _validate_int_range(steps, "steps", MIN_STEPS, MAX_STEPS)
    valid_button = _validate_button(button)
    mouse = _require_mouse(page)

    button_pressed = False
    try:
        await mouse.move(valid_start_x, valid_start_y)
        await mouse.down(button=valid_button)
        button_pressed = True
        await mouse.move(valid_end_x, valid_end_y, steps=valid_steps)
        await mouse.up(button=valid_button)
        button_pressed = False
        return {
            "ok": True,
            "start_x": valid_start_x,
            "start_y": valid_start_y,
            "end_x": valid_end_x,
            "end_y": valid_end_y,
            "steps": valid_steps,
            "button": valid_button,
        }
    except _PLAYWRIGHT_RUNTIME_ERRORS as exc:
        if button_pressed:
            try:
                await mouse.up(button=valid_button)
            except _PLAYWRIGHT_RUNTIME_ERRORS as release_exc:
                if LOGS_ENABLED:
                    print(f"[visual_debug] mouse_drag_xy cleanup up() failed: {release_exc}")
        if LOGS_ENABLED:
            print(f"[visual_debug] mouse_drag_xy failed: {exc}")
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _normalize_bbox(raw_bbox: Any) -> Optional[Dict[str, float]]:
    """Normalize a Playwright bounding box dict into finite float coordinates."""
    if not isinstance(raw_bbox, dict):
        return None
    normalized: Dict[str, float] = {}
    for key in ("x", "y", "width", "height"):
        val = raw_bbox.get(key)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None
        num = float(val)
        if not math.isfinite(num):
            return None
        normalized[key] = num
    return normalized


async def _resolve_target_bbox(
    page: Any,
    target: Union[str, Dict[str, Any], List[Dict[str, Any]]],
    timeout_ms: int,
) -> Tuple[Optional[Dict[str, float]], Optional[str]]:
    """Resolve ``target`` via ``playwright_actions._iter_target_locators`` and return its first bbox."""
    try:
        locators = await playwright_actions._iter_target_locators(page, target)
    except (ValueError, TypeError, AttributeError, RuntimeError) as exc:
        return None, str(exc)

    last_error: Optional[str] = None
    for locator in locators:
        try:
            target_loc = getattr(locator, "first", locator)
            raw_bbox = await target_loc.bounding_box(timeout=timeout_ms)
        except _PLAYWRIGHT_RUNTIME_ERRORS as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            continue
        bbox = _normalize_bbox(raw_bbox)
        if bbox is not None:
            return bbox, None
        last_error = "Target element has no bounding box."

    return None, last_error or "Target element not found."


async def _inject_overlays(page: Any, overlays: Sequence[Dict[str, Any]]) -> int:
    """Inject one or more fixed non-destructive overlay divs via ``page.evaluate``."""
    payload = {"attr": DEBUG_OVERLAY_ATTR, "overlays": list(overlays)}
    raw_count = await page.evaluate(_INJECT_OVERLAYS_JS, payload)
    if isinstance(raw_count, (int, float)) and not isinstance(raw_count, bool):
        return int(raw_count)
    return len(overlays)


async def highlight_element(
    page: Any,
    target: Union[str, Dict[str, Any], List[Dict[str, Any]]],
    *,
    label: Optional[str] = None,
    color: str = "#ff5722",
    timeout_ms: int = 5000,
) -> Dict[str, Any]:
    """Highlight a resolved target element with a temporary fixed overlay without mutating the target."""
    if page is None or not callable(getattr(page, "evaluate", None)):
        return {"ok": False, "error": "page must expose evaluate(...)."}

    valid_color = _validate_color(color)
    if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int) or timeout_ms <= 0:
        raise ValueError(f"timeout_ms must be a positive integer, got {timeout_ms!r}.")

    bbox, err = await _resolve_target_bbox(page, target, timeout_ms)
    if bbox is None:
        return {"ok": False, "error": err or "Element not found."}

    overlay = {
        "x": bbox["x"],
        "y": bbox["y"],
        "width": bbox["width"],
        "height": bbox["height"],
        "label": label,
        "color": valid_color,
    }
    try:
        await _inject_overlays(page, [overlay])
    except _PLAYWRIGHT_RUNTIME_ERRORS as exc:
        if LOGS_ENABLED:
            print(f"[visual_debug] highlight_element evaluate failed: {exc}")
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    return {"ok": True, "bbox": bbox, "label": label}


async def annotate_page(
    page: Any,
    annotations: Sequence[Dict[str, Any]],
    *,
    clear_existing: bool = True,
) -> Dict[str, Any]:
    """Draw multiple target-based or explicit-coordinate overlays on the page."""
    if isinstance(annotations, (str, bytes, bytearray)) or not isinstance(annotations, Sequence):
        raise ValueError("annotations must be a sequence of annotation dicts.")
    if page is None or not callable(getattr(page, "evaluate", None)):
        return {"ok": False, "count": 0, "annotations": [], "error": "page must expose evaluate(...)."}

    if clear_existing:
        clear_res = await clear_annotations(page)
        if not clear_res.get("ok"):
            return {
                "ok": False,
                "count": 0,
                "annotations": [],
                "error": clear_res.get("error", "Failed to clear existing annotations."),
            }

    overlays_to_draw: List[Dict[str, Any]] = []
    drawn_records: List[Dict[str, Any]] = []

    for item in annotations:
        if not isinstance(item, dict):
            continue

        raw_color = item.get("color", DEFAULT_OVERLAY_COLOR)
        try:
            valid_color = _validate_color(
                DEFAULT_OVERLAY_COLOR if raw_color is None else raw_color
            )
        except ValueError:
            continue

        raw_label = item.get("label")
        label: Optional[str] = None if raw_label is None else str(raw_label)

        bbox: Optional[Dict[str, float]] = None
        if item.get("target") is not None:
            raw_timeout = item.get("timeout_ms", DEFAULT_TIMEOUT_MS)
            item_timeout = (
                raw_timeout
                if isinstance(raw_timeout, int) and not isinstance(raw_timeout, bool) and raw_timeout > 0
                else DEFAULT_TIMEOUT_MS
            )
            bbox, _ = await _resolve_target_bbox(page, item["target"], item_timeout)
        elif all(k in item for k in ("x", "y", "width", "height")):
            try:
                bbox = {
                    "x": _validate_coord(item["x"], "x"),
                    "y": _validate_coord(item["y"], "y"),
                    "width": _validate_dimension(item["width"], "width"),
                    "height": _validate_dimension(item["height"], "height"),
                }
            except ValueError:
                bbox = None

        if bbox is None:
            continue

        overlays_to_draw.append(
            {
                "x": bbox["x"],
                "y": bbox["y"],
                "width": bbox["width"],
                "height": bbox["height"],
                "label": label,
                "color": valid_color,
            }
        )
        drawn_records.append(
            {
                "bbox": bbox,
                "label": label,
                "color": valid_color,
            }
        )

    if overlays_to_draw:
        try:
            await _inject_overlays(page, overlays_to_draw)
        except _PLAYWRIGHT_RUNTIME_ERRORS as exc:
            if LOGS_ENABLED:
                print(f"[visual_debug] annotate_page evaluate failed: {exc}")
            return {
                "ok": False,
                "count": 0,
                "annotations": [],
                "error": f"{type(exc).__name__}: {exc}",
            }

    return {
        "ok": True,
        "count": len(drawn_records),
        "annotations": drawn_records,
    }


async def clear_annotations(page: Any) -> Dict[str, Any]:
    """Remove all temporary ``[data-webai-debug-overlay="1"]`` elements from the page."""
    if page is None or not callable(getattr(page, "evaluate", None)):
        return {"ok": False, "removed": 0, "error": "page must expose evaluate(...)."}

    try:
        raw_removed = await page.evaluate(_CLEAR_OVERLAYS_JS, DEBUG_OVERLAY_ATTR)
    except _PLAYWRIGHT_RUNTIME_ERRORS as exc:
        if LOGS_ENABLED:
            print(f"[visual_debug] clear_annotations failed: {exc}")
        return {"ok": False, "removed": 0, "error": f"{type(exc).__name__}: {exc}"}

    removed_count = (
        int(raw_removed)
        if isinstance(raw_removed, (int, float)) and not isinstance(raw_removed, bool)
        else 0
    )
    return {"ok": True, "removed": removed_count}
