"""
TDVC suite for ``type_with_fallback`` timeout propagation in
``webai_playwright/fallback_helpers.py``.

Verifies:
1. V1 -> V2 fallback when primary locator's ``clear()`` or ``fill()`` raises
   ``playwright.async_api.TimeoutError``, ensuring ``loc_obj.clear`` receives
   ``timeout=<ms>`` before falling back to V2.
2. Strict-mode violation resolution passes ``timeout=<ms>`` to both
   ``elem.clear`` (visible match) and ``loc_obj.first.clear`` (fallback).
3. Custom ``timeout_ms`` keyword argument is propagated to all ``clear()``
   and ``fill()`` calls while preserving 3-positional-arg
   ``(page, locators, text)`` compatibility.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))


class _RecordingLocator:
    """Fake Playwright Locator recording ``clear`` and ``fill`` calls with kwargs."""

    def __init__(
        self,
        *,
        visible: bool = True,
        clear_error: Optional[BaseException] = None,
        fill_error: Optional[BaseException] = None,
        nth_children: Optional[List["_RecordingLocator"]] = None,
        first_child: Optional["_RecordingLocator"] = None,
    ) -> None:
        self._visible = visible
        self._clear_error = clear_error
        self._fill_error = fill_error
        self._nth_children: List[_RecordingLocator] = list(nth_children or [])
        self._first_child = first_child
        self.clear_calls: List[Dict[str, Any]] = []
        self.fill_calls: List[Tuple[str, Dict[str, Any]]] = []

    async def clear(self, **kwargs: Any) -> None:
        """Record ``clear`` kwargs and raise configured error if any."""
        self.clear_calls.append(dict(kwargs))
        if self._clear_error is not None:
            raise self._clear_error

    async def fill(self, text: str, **kwargs: Any) -> None:
        """Record ``fill`` text/kwargs and raise configured error if any."""
        self.fill_calls.append((text, dict(kwargs)))
        if self._fill_error is not None:
            raise self._fill_error

    async def count(self) -> int:
        """Return number of simulated matched child elements."""
        return len(self._nth_children)

    def nth(self, index: int) -> "_RecordingLocator":
        """Return the ``index``-th simulated matched locator."""
        return self._nth_children[index]

    @property
    def first(self) -> "_RecordingLocator":
        """Return the first simulated matched locator."""
        if self._first_child is not None:
            return self._first_child
        if self._nth_children:
            return self._nth_children[0]
        return self

    async def is_visible(self) -> bool:
        """Return simulated visibility."""
        return self._visible


class _FakePage:
    """Minimal Playwright Page stub routing selector strings to fake locators."""

    def __init__(self, selector_map: Dict[str, _RecordingLocator]) -> None:
        self._selector_map = selector_map
        self.context = None

    def locator(self, selector: str) -> _RecordingLocator:
        """Return the fake locator registered for ``selector``."""
        return self._selector_map[selector]


@pytest.mark.asyncio
async def test_v1_to_v2_fallback_passes_timeout_when_primary_clear_times_out() -> None:
    """V1 clear() TimeoutError passes timeout to clear() and falls back to V2."""
    from webai_playwright.fallback_helpers import type_with_fallback

    v1_loc = _RecordingLocator(clear_error=PlaywrightTimeoutError("Timeout 5000ms exceeded"))
    v2_loc = _RecordingLocator()
    page = _FakePage({"#v1-field": v1_loc, "[name='v2-field']": v2_loc})
    locators: List[Dict[str, str]] = [
        {"type": "name", "value": "v2-field"},
        {"type": "id", "value": "v1-field"},
    ]

    result = await type_with_fallback(page, locators, "hello world")

    assert result is True
    assert v1_loc.clear_calls == [{"timeout": 5000}]
    assert v1_loc.fill_calls == []
    assert v2_loc.clear_calls == [{"timeout": 5000}]
    assert v2_loc.fill_calls == [("hello world", {"timeout": 5000})]


@pytest.mark.asyncio
async def test_v1_to_v2_fallback_passes_timeout_when_primary_fill_times_out() -> None:
    """V1 fill() TimeoutError passes timeout to clear() and fill() before V2 succeeds."""
    from webai_playwright.fallback_helpers import type_with_fallback

    v1_loc = _RecordingLocator(fill_error=PlaywrightTimeoutError("Timeout waiting for fill"))
    v2_loc = _RecordingLocator()
    page = _FakePage({"#v1-field": v1_loc, "[name='v2-field']": v2_loc})
    locators: List[Dict[str, str]] = [
        {"type": "id", "value": "v1-field"},
        {"type": "name", "value": "v2-field"},
    ]

    result = await type_with_fallback(page, locators, "typed-value")

    assert result is True
    assert v1_loc.clear_calls == [{"timeout": 5000}]
    assert v1_loc.fill_calls == [("typed-value", {"timeout": 5000})]
    assert v2_loc.clear_calls == [{"timeout": 5000}]
    assert v2_loc.fill_calls == [("typed-value", {"timeout": 5000})]


@pytest.mark.asyncio
async def test_strict_mode_visible_elem_and_first_fallback_receive_timeout() -> None:
    """Strict-mode branch passes timeout to elem.clear/fill and loc_obj.first.clear/fill."""
    from webai_playwright.fallback_helpers import type_with_fallback

    # Branch A: Strict mode finds a visible nth element
    hidden_elem = _RecordingLocator(visible=False)
    visible_elem = _RecordingLocator(visible=True)
    strict_visible_loc = _RecordingLocator(
        clear_error=Exception("strict mode violation: locator('#dup') resolved to 2 elements"),
        nth_children=[hidden_elem, visible_elem],
    )
    page_visible = _FakePage({"#dup": strict_visible_loc})

    ok_visible = await type_with_fallback(
        page_visible,
        [{"type": "id", "value": "dup"}],
        "visible-text",
    )

    assert ok_visible is True
    assert strict_visible_loc.clear_calls == [{"timeout": 5000}]
    assert hidden_elem.clear_calls == []
    assert visible_elem.clear_calls == [{"timeout": 5000}]
    assert visible_elem.fill_calls == [("visible-text", {"timeout": 5000})]

    # Branch B: Strict mode finds no visible element -> falls back to loc_obj.first
    nth_hidden_0 = _RecordingLocator(visible=False)
    nth_hidden_1 = _RecordingLocator(visible=False)
    first_fallback_elem = _RecordingLocator(visible=False)
    strict_first_loc = _RecordingLocator(
        clear_error=Exception("strict mode violation: locator('#dup2') resolved to 2 elements"),
        nth_children=[nth_hidden_0, nth_hidden_1],
        first_child=first_fallback_elem,
    )
    page_first = _FakePage({"#dup2": strict_first_loc})

    ok_first = await type_with_fallback(
        page_first,
        [{"type": "id", "value": "dup2"}],
        "first-text",
    )

    assert ok_first is True
    assert strict_first_loc.clear_calls == [{"timeout": 5000}]
    assert first_fallback_elem.clear_calls == [{"timeout": 5000}]
    assert first_fallback_elem.fill_calls == [("first-text", {"timeout": 5000})]


@pytest.mark.asyncio
async def test_custom_timeout_ms_kwarg_and_positional_caller_compatibility() -> None:
    """Custom timeout_ms kwarg propagates across standard and strict-mode paths."""
    from webai_playwright.fallback_helpers import type_with_fallback

    # 1) Standard + V1->V2 fallback with custom timeout_ms=1750
    v1_loc = _RecordingLocator(clear_error=PlaywrightTimeoutError("Timeout 1750ms exceeded"))
    v2_loc = _RecordingLocator()
    page_fb = _FakePage({"#v1": v1_loc, "[name='v2']": v2_loc})

    ok_fb = await type_with_fallback(
        page_fb,
        [{"type": "id", "value": "v1"}, {"type": "name", "value": "v2"}],
        "custom-timeout",
        timeout_ms=1750,
    )

    assert ok_fb is True
    assert v1_loc.clear_calls == [{"timeout": 1750}]
    assert v2_loc.clear_calls == [{"timeout": 1750}]
    assert v2_loc.fill_calls == [("custom-timeout", {"timeout": 1750})]

    # 2) Strict-mode visible element with custom timeout_ms=2250
    vis_elem = _RecordingLocator(visible=True)
    strict_vis = _RecordingLocator(
        clear_error=Exception("strict mode violation"),
        nth_children=[vis_elem],
    )
    page_vis = _FakePage({"#sv": strict_vis})

    ok_vis = await type_with_fallback(
        page_vis,
        [{"type": "id", "value": "sv"}],
        "strict-custom",
        timeout_ms=2250,
    )

    assert ok_vis is True
    assert strict_vis.clear_calls == [{"timeout": 2250}]
    assert vis_elem.clear_calls == [{"timeout": 2250}]
    assert vis_elem.fill_calls == [("strict-custom", {"timeout": 2250})]

    # 3) Strict-mode loc_obj.first fallback with custom timeout_ms=3333
    first_elem = _RecordingLocator(visible=False)
    strict_first = _RecordingLocator(
        clear_error=Exception("strict mode violation"),
        nth_children=[_RecordingLocator(visible=False)],
        first_child=first_elem,
    )
    page_first = _FakePage({"#sf": strict_first})

    ok_first = await type_with_fallback(
        page_first,
        [{"type": "id", "value": "sf"}],
        "first-custom",
        timeout_ms=3333,
    )

    assert ok_first is True
    assert strict_first.clear_calls == [{"timeout": 3333}]
    assert first_elem.clear_calls == [{"timeout": 3333}]
    assert first_elem.fill_calls == [("first-custom", {"timeout": 3333})]
