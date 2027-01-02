"""
Playwright Test-Assertion Primitives for WebAI Automation.

Isolated helper module (Rule 9) providing canonical locator generation and
non-crashing DOM/value assertion helpers while preserving the 13-tier
``LOCATOR_PRIORITY`` cascade and ``_iter_target_locators`` resolution.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union

from playwright.async_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
)

from .fallback_helpers import LOCATOR_PRIORITY
from .playwright_actions import _iter_target_locators

logger = logging.getLogger(__name__)

TargetType = Union[str, Dict[str, Any], List[Dict[str, Any]]]

_RUNTIME_ERRORS = (
    PlaywrightTimeoutError,
    asyncio.TimeoutError,
    TimeoutError,
    PlaywrightError,
)

_STRATEGY_ALIASES: Dict[str, str] = {
    "testid": "test-id",
    "test_id": "test-id",
    "aria_label": "aria-label",
    "selector": "css",
}

__all__ = [
    "generate_locator",
    "verify_element_visible",
    "verify_list_visible",
    "verify_text_visible",
    "verify_value",
]


@dataclass(frozen=True)
class _LocatorCandidate:
    """Normalized locator candidate paired with its canonical Playwright string."""

    strategy: str
    iter_target: Union[str, Dict[str, Any]]
    formatted: str
    priority: int


async def _maybe_await(value: Any) -> Any:
    """Await ``value`` when it is awaitable, else return it directly."""
    if inspect.isawaitable(value):
        return await value
    return value


def _validate_page(page: Any) -> None:
    """Ensure a Playwright-compatible page object was supplied."""
    if page is None:
        raise ValueError("page must not be None.")


def _validate_positive_int(value: Any, name: str, *, minimum: int = 1) -> int:
    """Validate an integer argument, rejecting booleans, non-ints, and values < ``minimum``."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {type(value).__name__}.")
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}.")
    return value


def _normalize_strategy(raw: Any) -> str:
    """Normalize strategy aliases to canonical 13-tier ``LOCATOR_PRIORITY`` names."""
    if not isinstance(raw, str):
        return ""
    cleaned = raw.strip().lower()
    return _STRATEGY_ALIASES.get(cleaned, cleaned)


def _format_playwright_locator(
    strategy: str,
    value: str,
    *,
    name: Optional[str] = None,
    exact: bool = False,
) -> str:
    """Format a strategy and value into a canonical Playwright-style locator expression."""
    exact_suffix = ", exact=True" if exact else ""

    if strategy == "test-id":
        return f"get_by_test_id({value!r})"
    if strategy == "id":
        return f"locator({f'#{value}'!r})"
    if strategy == "name":
        return f"locator({f'[name={json.dumps(value)}]'!r})"
    if strategy == "href":
        return f"locator({f'[href={json.dumps(value)}]'!r})"
    if strategy == "placeholder":
        return f"get_by_placeholder({value!r}{exact_suffix})"
    if strategy == "alt":
        return f"get_by_alt_text({value!r}{exact_suffix})"
    if strategy == "aria-label":
        return f"locator({f'[aria-label={json.dumps(value)}]'!r})"
    if strategy == "title":
        return f"get_by_title({value!r}{exact_suffix})"
    if strategy == "label":
        return f"get_by_label({value!r}{exact_suffix})"
    if strategy == "css":
        return f"locator({value!r})"
    if strategy == "role":
        if name:
            return f"get_by_role({value!r}, name={name!r}{exact_suffix})"
        return f"get_by_role({value!r}{exact_suffix})"
    if strategy == "text":
        return f"get_by_text({value!r}{exact_suffix})"
    if strategy == "xpath":
        xp = value if value.startswith("xpath=") else f"xpath={value}"
        return f"locator({xp!r})"
    raise ValueError(f"Unsupported locator strategy: {strategy!r}")


def _extract_dict_candidate(entry: Dict[str, Any]) -> _LocatorCandidate:
    """Extract a validated ``_LocatorCandidate`` from a semantic or 13-tier locator dict."""
    if "by" in entry:
        strategy = _normalize_strategy(entry.get("by"))
        if strategy not in LOCATOR_PRIORITY:
            raise ValueError(f"Unsupported locator strategy: {entry.get('by')!r}")

        field_map: Dict[str, Tuple[str, ...]] = {
            "role": ("role", "value"),
            "label": ("label", "value"),
            "placeholder": ("placeholder", "value"),
            "text": ("text", "value"),
            "test-id": ("value", "test_id", "testId", "test-id"),
            "id": ("id", "value"),
            "name": ("name", "value"),
            "aria-label": ("aria_label", "aria-label", "value"),
            "css": ("css", "selector", "value"),
            "xpath": ("xpath", "value"),
            "href": ("href", "value"),
            "alt": ("alt", "value"),
            "title": ("title", "value"),
        }
        raw_val: Any = None
        for key in field_map[strategy]:
            candidate_val = entry.get(key)
            if isinstance(candidate_val, str) and candidate_val.strip():
                raw_val = candidate_val.strip()
                break
        if not isinstance(raw_val, str) or not raw_val:
            raise ValueError(f"Missing non-empty value for locator strategy {strategy!r}.")

        exact = bool(entry.get("exact", False))
        role_name_raw = entry.get("name") if strategy == "role" else None
        if role_name_raw is not None and not isinstance(role_name_raw, str):
            raise ValueError("role 'name' must be a string when provided.")
        role_name = role_name_raw.strip() if isinstance(role_name_raw, str) and role_name_raw.strip() else None

        if strategy in {"href", "alt", "title"}:
            iter_dict: Dict[str, Any] = {"type": strategy, "value": raw_val}
        elif strategy == "role":
            iter_dict = {"by": "role", "role": raw_val}
            if role_name:
                iter_dict["name"] = role_name
            if exact:
                iter_dict["exact"] = True
        else:
            iter_dict = {"by": strategy, "value": raw_val}
            if exact:
                iter_dict["exact"] = True

        formatted = _format_playwright_locator(strategy, raw_val, name=role_name, exact=exact)
        return _LocatorCandidate(
            strategy=strategy,
            iter_target=iter_dict,
            formatted=formatted,
            priority=LOCATOR_PRIORITY.get(strategy, 99),
        )

    if "type" in entry:
        strategy = _normalize_strategy(entry.get("type"))
        if strategy not in LOCATOR_PRIORITY:
            raise ValueError(f"Unsupported locator strategy: {entry.get('type')!r}")
        raw_val = entry.get("value")
        if not isinstance(raw_val, str) or not raw_val.strip():
            raise ValueError(f"Missing non-empty 'value' for locator type {strategy!r}.")
        clean_val = raw_val.strip()
        role_name_raw = entry.get("name") if strategy == "role" else None
        if role_name_raw is not None and not isinstance(role_name_raw, str):
            raise ValueError("role 'name' must be a string when provided.")
        role_name = role_name_raw.strip() if isinstance(role_name_raw, str) and role_name_raw.strip() else None
        exact = bool(entry.get("exact", False))

        iter_dict = {"type": strategy, "value": clean_val}
        if role_name:
            iter_dict["name"] = role_name

        formatted = _format_playwright_locator(strategy, clean_val, name=role_name, exact=exact)
        return _LocatorCandidate(
            strategy=strategy,
            iter_target=iter_dict,
            formatted=formatted,
            priority=LOCATOR_PRIORITY.get(strategy, 99),
        )

    selector_val = entry.get("selector") or entry.get("css")
    if isinstance(selector_val, str) and selector_val.strip():
        clean_sel = selector_val.strip()
        return _LocatorCandidate(
            strategy="css",
            iter_target={"selector": clean_sel},
            formatted=_format_playwright_locator("css", clean_sel),
            priority=LOCATOR_PRIORITY.get("css", 99),
        )

    raise ValueError(f"Invalid target dictionary: {entry!r}")


def _build_candidates(target: TargetType) -> List[_LocatorCandidate]:
    """Parse and priority-sort target candidates using ``LOCATOR_PRIORITY``."""
    if isinstance(target, str):
        cleaned = target.strip()
        if not cleaned:
            raise ValueError("Target selector string must not be empty.")
        strategy = "xpath" if cleaned.startswith("xpath=") else "css"
        return [
            _LocatorCandidate(
                strategy=strategy,
                iter_target=cleaned,
                formatted=_format_playwright_locator(strategy, cleaned),
                priority=LOCATOR_PRIORITY.get(strategy, 99),
            )
        ]

    if isinstance(target, dict):
        return [_extract_dict_candidate(target)]

    if isinstance(target, list):
        candidates: List[_LocatorCandidate] = []
        for item in target:
            if not isinstance(item, dict):
                continue
            try:
                candidates.append(_extract_dict_candidate(item))
            except ValueError:
                continue
        if not candidates:
            raise ValueError(f"No valid locators found in target list: {target!r}")
        return sorted(candidates, key=lambda cand: cand.priority)

    raise ValueError(f"Unsupported target type: {type(target).__name__}")


async def _resolve_candidate_locators(
    page: Any,
    candidates: List[_LocatorCandidate],
) -> List[Any]:
    """Resolve normalized candidates into Playwright Locators via ``_iter_target_locators``."""
    if len(candidates) == 1:
        return await _iter_target_locators(page, candidates[0].iter_target)

    if all(isinstance(c.iter_target, dict) and "type" in c.iter_target for c in candidates):
        return await _iter_target_locators(page, [c.iter_target for c in candidates])  # type: ignore[arg-type]

    resolved: List[Any] = []
    for cand in candidates:
        resolved.extend(await _iter_target_locators(page, cand.iter_target))
    return resolved


async def _pick_best_candidate_on_page(
    page: Any,
    candidates: List[_LocatorCandidate],
) -> Tuple[_LocatorCandidate, str]:
    """Select the highest-priority verified locator when ``page`` supports inspection."""
    if page is None:
        top = candidates[0]
        return top, f"Generated locator without live page verification (strategy={top.strategy})."

    try:
        locators = await _resolve_candidate_locators(page, candidates)
    except (AttributeError, TypeError, ValueError) as exc:
        logger.debug("Locator resolution skipped live verification: %s", exc)
        top = candidates[0]
        return top, f"Generated highest-priority locator (strategy={top.strategy})."

    present_fallback: Optional[Tuple[_LocatorCandidate, int]] = None
    for cand, loc_obj in zip(candidates, locators):
        count_fn = getattr(loc_obj, "count", None)
        first_obj = getattr(loc_obj, "first", loc_obj)
        vis_fn = getattr(first_obj, "is_visible", None)

        if callable(count_fn):
            try:
                match_count = await _maybe_await(count_fn())
            except _RUNTIME_ERRORS + (AttributeError, TypeError, ValueError, RuntimeError):
                continue
            if isinstance(match_count, int) and match_count > 0:
                if callable(vis_fn):
                    try:
                        if await _maybe_await(vis_fn()) is True:
                            return (
                                cand,
                                f"Verified visible locator on page (strategy={cand.strategy}, matches={match_count}).",
                            )
                    except _RUNTIME_ERRORS + (AttributeError, TypeError, RuntimeError):
                        pass
                else:
                    return (
                        cand,
                        f"Verified locator on page (strategy={cand.strategy}, matches={match_count}).",
                    )
                if present_fallback is None:
                    present_fallback = (cand, match_count)
        elif callable(vis_fn):
            try:
                if await _maybe_await(vis_fn()) is True:
                    return (
                        cand,
                        f"Verified visible locator on page (strategy={cand.strategy}).",
                    )
            except _RUNTIME_ERRORS + (AttributeError, TypeError, RuntimeError):
                continue

    if present_fallback is not None:
        cand, match_count = present_fallback
        return (
            cand,
            f"Verified DOM locator on page (strategy={cand.strategy}, matches={match_count}).",
        )

    top = candidates[0]
    return top, f"Generated highest-priority locator (strategy={top.strategy})."


async def generate_locator(
    page: Any,
    target: TargetType,
) -> Dict[str, Any]:
    """Generate a canonical Playwright-style locator ranked by ``LOCATOR_PRIORITY``.

    Accepts a selector string, a semantic ``{"by": ...}`` or ``{"type": ..., "value": ...}``
    dictionary, or a list of locator dictionaries. When ``page`` supports locator
    inspection, prefers the highest-priority candidate matching the current DOM.
    Returns ``{"ok": False, "matched": None, "detail": ...}`` for empty or invalid targets.
    """
    try:
        candidates = _build_candidates(target)
    except ValueError as exc:
        return {
            "ok": False,
            "matched": None,
            "detail": str(exc),
        }

    chosen, detail = await _pick_best_candidate_on_page(page, candidates)
    return {
        "ok": True,
        "matched": chosen.formatted,
        "strategy": chosen.strategy,
        "detail": detail,
    }


async def _check_single_locator_visible(locator: Any, timeout_ms: int) -> Tuple[bool, str]:
    """Wait for and verify visibility on ``locator.first`` without raising runtime errors."""
    target_loc = getattr(locator, "first", locator)
    wait_fn = getattr(target_loc, "wait_for", None)
    vis_fn = getattr(target_loc, "is_visible", None)

    if not callable(wait_fn) and not callable(vis_fn):
        return False, "Locator does not expose wait_for() or is_visible()."

    try:
        if callable(wait_fn):
            await _maybe_await(wait_fn(state="visible", timeout=timeout_ms))
        if callable(vis_fn):
            if not bool(await _maybe_await(vis_fn())):
                return False, "Element resolved in DOM but is not visible."
        return True, "Element is visible."
    except _RUNTIME_ERRORS as exc:
        return False, f"{type(exc).__name__}: {exc}"


async def verify_element_visible(
    page: Any,
    target: TargetType,
    timeout_ms: int = 5000,
) -> Dict[str, Any]:
    """Verify that the target element becomes visible within ``timeout_ms`` milliseconds."""
    _validate_page(page)
    valid_timeout = _validate_positive_int(timeout_ms, "timeout_ms", minimum=1)
    locators = await _iter_target_locators(page, target)

    if len(locators) == 1:
        ok, detail = await _check_single_locator_visible(locators[0], valid_timeout)
        return {"ok": ok, "matched": ok, "detail": detail}

    # Fast immediate pass across fallback candidates so already-visible fallbacks return immediately.
    for loc in locators:
        target_loc = getattr(loc, "first", loc)
        vis_fn = getattr(target_loc, "is_visible", None)
        if callable(vis_fn):
            try:
                if bool(await _maybe_await(vis_fn())):
                    return {"ok": True, "matched": True, "detail": "Element is visible."}
            except _RUNTIME_ERRORS:
                continue

    loop = asyncio.get_running_loop()
    deadline = loop.time() + (valid_timeout / 1000.0)
    last_detail = f"Element not visible within {valid_timeout}ms."

    for idx, loc in enumerate(locators):
        remaining_ms = max(1, int((deadline - loop.time()) * 1000))
        remaining_count = len(locators) - idx
        per_timeout = max(1, remaining_ms // remaining_count)
        ok, detail = await _check_single_locator_visible(loc, per_timeout)
        if ok:
            return {"ok": True, "matched": True, "detail": detail}
        last_detail = detail

    return {"ok": False, "matched": False, "detail": last_detail}


async def _count_visible_items(locator: Any) -> Tuple[int, Optional[str]]:
    """Count visible items matched by ``locator``, handling Playwright and mock locators."""
    count_fn = getattr(locator, "count", None)
    if not callable(count_fn):
        return 0, "Locator does not expose count()."

    try:
        total = await _maybe_await(count_fn())
        if not isinstance(total, int) or total <= 0:
            return 0, None

        nth_fn = getattr(locator, "nth", None)
        if callable(nth_fn):
            first_item = nth_fn(0)
            if callable(getattr(first_item, "is_visible", None)):
                visible_count = 0
                for idx in range(total):
                    item = locator.nth(idx)
                    if bool(await _maybe_await(item.is_visible())):
                        visible_count += 1
                return visible_count, None

        first_loc = getattr(locator, "first", locator)
        vis_fn = getattr(first_loc, "is_visible", None)
        if callable(vis_fn):
            return (total if bool(await _maybe_await(vis_fn())) else 0), None

        return total, None
    except _RUNTIME_ERRORS as exc:
        return 0, f"{type(exc).__name__}: {exc}"


async def verify_list_visible(
    page: Any,
    target: TargetType,
    min_items: int = 1,
    timeout_ms: int = 5000,
) -> Dict[str, Any]:
    """Verify that at least ``min_items`` matching elements are visible within ``timeout_ms``."""
    _validate_page(page)
    valid_min = _validate_positive_int(min_items, "min_items", minimum=1)
    valid_timeout = _validate_positive_int(timeout_ms, "timeout_ms", minimum=1)
    locators = await _iter_target_locators(page, target)

    loop = asyncio.get_running_loop()
    deadline = loop.time() + (valid_timeout / 1000.0)
    best_count = 0
    last_error: Optional[str] = None
    timed_out_indices: set[int] = set()

    while True:
        for idx, loc in enumerate(locators):
            if idx in timed_out_indices:
                continue
            vis_count, err_detail = await _count_visible_items(loc)
            if vis_count > best_count:
                best_count = vis_count
            if err_detail is not None:
                last_error = err_detail
                timed_out_indices.add(idx)
                continue
            if vis_count >= valid_min:
                return {
                    "ok": True,
                    "matched": vis_count,
                    "detail": f"Found {vis_count} visible item(s) (required >= {valid_min}).",
                }

        remaining = deadline - loop.time()
        if len(timed_out_indices) == len(locators) or remaining <= 0:
            break
        await asyncio.sleep(min(0.05, remaining))

    detail = (
        f"Expected at least {valid_min} visible item(s) within {valid_timeout}ms, "
        f"found {best_count}."
    )
    if last_error:
        detail = f"{detail} Last error: {last_error}"
    return {"ok": False, "matched": best_count, "detail": detail}


async def verify_text_visible(
    page: Any,
    text: str,
    timeout_ms: int = 5000,
    *,
    exact: bool = False,
) -> Dict[str, Any]:
    """Verify that visible ``text`` is rendered on ``page`` within ``timeout_ms``."""
    _validate_page(page)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be a non-empty string.")
    valid_timeout = _validate_positive_int(timeout_ms, "timeout_ms", minimum=1)

    locator = page.get_by_text(text, exact=bool(exact))
    ok, detail = await _check_single_locator_visible(locator, valid_timeout)
    if ok:
        return {
            "ok": True,
            "matched": text,
            "detail": f"Text {text!r} is visible.",
        }
    return {
        "ok": False,
        "matched": None,
        "detail": f"Text {text!r} not visible within {valid_timeout}ms: {detail}",
    }


async def _call_with_optional_timeout(fn: Any, timeout_ms: int) -> Any:
    """Invoke ``fn(timeout=timeout_ms)`` and fall back to ``fn()`` for simple mocks."""
    try:
        return await _maybe_await(fn(timeout=timeout_ms))
    except TypeError as exc:
        msg = str(exc)
        if "timeout" in msg or "positional" in msg or "keyword" in msg:
            return await _maybe_await(fn())
        raise


async def _read_locator_value(locator: Any, timeout_ms: int) -> Tuple[bool, Optional[str], str]:
    """Read an input value via ``.first.input_value`` with ``.first.text_content`` fallback."""
    target_loc = getattr(locator, "first", locator)
    input_fn = getattr(target_loc, "input_value", None)
    text_fn = getattr(target_loc, "text_content", None)

    loop = asyncio.get_running_loop()
    deadline = loop.time() + (timeout_ms / 1000.0)

    if callable(input_fn):
        try:
            raw_val = await _call_with_optional_timeout(input_fn, timeout_ms)
            actual = raw_val if isinstance(raw_val, str) else (None if raw_val is None else str(raw_val))
            return True, actual, "input_value"
        except (PlaywrightTimeoutError, asyncio.TimeoutError, TimeoutError) as exc:
            return False, None, f"{type(exc).__name__}: {exc}"
        except PlaywrightError as exc:
            if not callable(text_fn):
                return False, None, f"{type(exc).__name__}: {exc}"

    if callable(text_fn):
        remaining_ms = max(1, int((deadline - loop.time()) * 1000))
        try:
            raw_text = await _call_with_optional_timeout(text_fn, remaining_ms)
            actual = raw_text if isinstance(raw_text, str) else (None if raw_text is None else str(raw_text))
            return True, actual, "text_content"
        except _RUNTIME_ERRORS as exc:
            return False, None, f"{type(exc).__name__}: {exc}"

    return False, None, "Locator exposes neither input_value() nor text_content()."


async def verify_value(
    page: Any,
    target: TargetType,
    expected: str,
    timeout_ms: int = 5000,
    *,
    exact: bool = True,
) -> Dict[str, Any]:
    """Verify a target element's input value (or text content fallback) matches ``expected``."""
    _validate_page(page)
    valid_timeout = _validate_positive_int(timeout_ms, "timeout_ms", minimum=1)
    if not isinstance(expected, str):
        raise ValueError(f"expected must be a string, got {type(expected).__name__}.")

    locators = await _iter_target_locators(page, target)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + (valid_timeout / 1000.0)

    has_observed_value = False
    last_actual: Optional[str] = None
    last_error = f"Failed to read target value within {valid_timeout}ms."

    for idx, loc in enumerate(locators):
        remaining_ms = max(1, int((deadline - loop.time()) * 1000))
        remaining_count = len(locators) - idx
        per_timeout = max(1, remaining_ms // remaining_count)

        read_ok, actual, source_or_err = await _read_locator_value(loc, per_timeout)
        if not read_ok:
            last_error = source_or_err
            continue

        has_observed_value = True
        last_actual = actual
        if actual is not None:
            matched = (actual == expected) if exact else (expected in actual)
            if matched:
                mode = "exact" if exact else "substring"
                return {
                    "ok": True,
                    "matched": actual,
                    "detail": f"Value matched ({mode} via {source_or_err}): {actual!r}.",
                }

    if has_observed_value:
        mode = "exact" if exact else "substring"
        return {
            "ok": False,
            "matched": last_actual,
            "detail": f"Value mismatch ({mode}): expected {expected!r}, got {last_actual!r}.",
        }

    return {
        "ok": False,
        "matched": None,
        "detail": last_error,
    }
