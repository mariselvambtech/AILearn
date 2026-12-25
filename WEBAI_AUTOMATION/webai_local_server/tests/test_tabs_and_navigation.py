"""
TDVC Unit Tests for Explicit Multi-Tab, History & Viewport Resize Controls:
- tab_list, tab_new, tab_select, tab_close
- multi-tab active_page tracking (get_active_page + target='_blank' auto-switch)
- go_back, go_forward, reload
- resize(width, height)
- ai._dispatch_command & ai._execute_command wiring
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from playwright.async_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError

# Ensure webai_playwright_python is importable when running from webai_local_server/tests
REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

ai_mod = importlib.import_module("webai_playwright.ai")
pw = importlib.import_module("webai_playwright.playwright_actions")


class FakeResponse:
    """Minimal mock Playwright Response."""

    def __init__(self, status: int = 200) -> None:
        self.status = status


class FakeLocator:
    """Minimal mock Playwright Locator recording clicks."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.clicked: List[Dict[str, Any]] = []

    @property
    def first(self) -> "FakeLocator":
        return self

    async def click(self, **kwargs: Any) -> None:
        self.clicked.append(kwargs)


class FakeContext:
    """Mock Playwright BrowserContext managing an ordered list of pages."""

    def __init__(self, pages: Optional[List["FakePage"]] = None) -> None:
        self.pages: List[FakePage] = list(pages or [])
        self.new_page_error: Optional[Exception] = None

    async def new_page(self) -> "FakePage":
        if self.new_page_error is not None:
            raise self.new_page_error
        page = FakePage(url="about:blank", page_title="", context=self)
        self.pages.append(page)
        return page


class FakePage:
    """Mock Playwright Page supporting tabs, history navigation, and viewport resize."""

    def __init__(
        self,
        url: str = "https://example.test/",
        page_title: str = "Example",
        context: Optional[FakeContext] = None,
    ) -> None:
        self.url = url
        self._title = page_title
        self.context = context
        self._closed = False
        self.viewport_size: Optional[Dict[str, int]] = None
        self.brought_to_front_count = 0
        self.goto_calls: List[Dict[str, Any]] = []
        self.go_back_calls: List[Dict[str, Any]] = []
        self.go_forward_calls: List[Dict[str, Any]] = []
        self.reload_calls: List[Dict[str, Any]] = []
        self.close_calls = 0
        self.history_back: List[str] = []
        self.history_forward: List[str] = []
        self.locators: Dict[str, FakeLocator] = {}

        # Optional injected errors for failure/timeout tests
        self.title_error: Optional[Exception] = None
        self.bring_to_front_error: Optional[Exception] = None
        self.goto_error: Optional[Exception] = None
        self.go_back_error: Optional[Exception] = None
        self.go_forward_error: Optional[Exception] = None
        self.reload_error: Optional[Exception] = None
        self.resize_error: Optional[Exception] = None

    def is_closed(self) -> bool:
        return self._closed

    async def title(self) -> str:
        if self.title_error is not None:
            raise self.title_error
        return self._title

    async def bring_to_front(self) -> None:
        if self.bring_to_front_error is not None:
            raise self.bring_to_front_error
        self.brought_to_front_count += 1

    async def goto(self, url: str, **kwargs: Any) -> FakeResponse:
        self.goto_calls.append({"url": url, **kwargs})
        if self.goto_error is not None:
            raise self.goto_error
        if self.url and self.url != "about:blank":
            self.history_back.append(self.url)
        self.url = url
        self._title = f"Title:{url}"
        return FakeResponse(200)

    async def close(self) -> None:
        self.close_calls += 1
        self._closed = True
        if self.context is not None and self in self.context.pages:
            self.context.pages.remove(self)

    async def go_back(self, **kwargs: Any) -> Optional[FakeResponse]:
        self.go_back_calls.append(kwargs)
        if self.go_back_error is not None:
            raise self.go_back_error
        if not self.history_back:
            return None
        self.history_forward.append(self.url)
        self.url = self.history_back.pop()
        return FakeResponse(200)

    async def go_forward(self, **kwargs: Any) -> Optional[FakeResponse]:
        self.go_forward_calls.append(kwargs)
        if self.go_forward_error is not None:
            raise self.go_forward_error
        if not self.history_forward:
            return None
        self.history_back.append(self.url)
        self.url = self.history_forward.pop()
        return FakeResponse(200)

    async def reload(self, **kwargs: Any) -> Optional[FakeResponse]:
        self.reload_calls.append(kwargs)
        if self.reload_error is not None:
            raise self.reload_error
        return FakeResponse(200)

    async def set_viewport_size(self, viewport_size: Dict[str, int]) -> None:
        if self.resize_error is not None:
            raise self.resize_error
        self.viewport_size = dict(viewport_size)

    def get_by_text(self, text: str, exact: bool = False) -> FakeLocator:
        key = f"text:{text}:{exact}"
        if key not in self.locators:
            self.locators[key] = FakeLocator(key)
        return self.locators[key]

    async def wait_for_load_state(self, state: str, timeout: int = 0) -> None:
        return None


# =============================================================================
# tab_list tests
# =============================================================================


@pytest.mark.asyncio
async def test_tab_list_reports_active_tab_and_degrades_on_title_error() -> None:
    ctx = FakeContext()
    p0 = FakePage("https://example.test/one", "Page One", context=ctx)
    p1 = FakePage("https://example.test/two", "Page Two", context=ctx)
    p0.title_error = PlaywrightTimeoutError("title timed out")
    ctx.pages.extend([p0, p1])

    res = await pw.tab_list(p0)
    assert res["count"] == 2
    assert res["active_index"] == 1
    assert res["tabs"] == [
        {"index": 0, "url": "https://example.test/one", "title": "", "active": False},
        {"index": 1, "url": "https://example.test/two", "title": "Page Two", "active": True},
    ]

    # Single page without context still yields valid 1-tab listing
    solo = FakePage("https://example.test/solo", "Solo", context=None)
    solo_res = await pw.tab_list(solo)
    assert solo_res == {
        "active_index": 0,
        "count": 1,
        "tabs": [{"index": 0, "url": "https://example.test/solo", "title": "Solo", "active": True}],
    }


# =============================================================================
# tab_new tests
# =============================================================================


@pytest.mark.asyncio
async def test_tab_new_blank_and_navigated_and_validation() -> None:
    ctx = FakeContext()
    p0 = FakePage("https://example.test/start", "Start", context=ctx)
    ctx.pages.append(p0)

    # Blank new tab
    res_blank = await pw.tab_new(p0)
    assert res_blank["success"] is True
    assert res_blank["index"] == 1
    assert res_blank["count"] == 2
    assert res_blank["url"] == "about:blank"
    assert len(ctx.pages) == 2
    assert ctx.pages[1].brought_to_front_count == 1
    assert pw.get_active_page(p0) is ctx.pages[1]

    # New tab with URL normalization + timeout
    res_url = await pw.tab_new(p0, url="example.test/docs", timeout_ms=12000)
    assert res_url["success"] is True
    assert res_url["index"] == 2
    assert res_url["count"] == 3
    assert res_url["url"] == "https://example.test/docs"
    assert ctx.pages[2].goto_calls == [
        {"url": "https://example.test/docs", "wait_until": "domcontentloaded", "timeout": 12000}
    ]
    assert pw.get_active_page(p0) is ctx.pages[2]

    # Validation errors
    with pytest.raises(ValueError):
        await pw.tab_new(p0, url="   ")
    with pytest.raises(ValueError):
        await pw.tab_new(p0, url="https://bad\x00url")
    with pytest.raises(ValueError):
        await pw.tab_new(p0, url="https://")
    with pytest.raises(ValueError):
        await pw.tab_new(p0, timeout_ms=0)
    with pytest.raises(ValueError):
        await pw.tab_new(p0, timeout_ms=True)
    with pytest.raises(ValueError):
        await pw.tab_new(p0, timeout_ms=pw.MAX_TIMEOUT_MS + 1)

    no_ctx_page = FakePage("https://example.test/", context=None)
    with pytest.raises(RuntimeError):
        await pw.tab_new(no_ctx_page)


# =============================================================================
# tab_select & active_page tracking tests
# =============================================================================


@pytest.mark.asyncio
async def test_tab_select_overrides_pages_tail_and_preserves_blank_popup_behavior() -> None:
    ctx = FakeContext()
    p0 = FakePage("https://example.test/first", "First", context=ctx)
    p1 = FakePage("https://example.test/second", "Second", context=ctx)
    ctx.pages.extend([p0, p1])

    # Before explicit selection, pages[-1] is active
    assert pw.get_active_page(p0) is p1

    # Select earlier tab 0: dispatch must route to p0, not pages[-1] (p1)
    sel_res = await pw.tab_select(p1, 0)
    assert sel_res == {
        "success": True,
        "index": 0,
        "count": 2,
        "url": "https://example.test/first",
        "title": "First",
    }
    assert p0.brought_to_front_count == 1
    assert pw.get_active_page(p1) is p0

    # Verify ai._dispatch_command targets p0 (verifyUrl + clickByText)
    verified = await ai_mod._dispatch_command(
        p1, {"name": "verifyUrl", "arguments": {"contains": "https://example.test/first"}}
    )
    assert verified is True

    clicked = await ai_mod._dispatch_command(
        p1, {"name": "clickByText", "arguments": {"text": "Continue", "exact": True}}
    )
    assert clicked is True
    assert len(p0.locators["text:Continue:True"].clicked) == 1
    assert "text:Continue:True" not in p1.locators

    # Simulate external target="_blank" popup opening p2 -> auto-switches to newest tab p2
    p2 = FakePage("https://example.test/popup", "Popup", context=ctx)
    ctx.pages.append(p2)
    assert pw.get_active_page(p0) is p2

    # Bounds and closed-page checks
    with pytest.raises(ValueError):
        await pw.tab_select(p0, -1)
    with pytest.raises(ValueError):
        await pw.tab_select(p0, 3)
    with pytest.raises(ValueError):
        await pw.tab_select(p0, True)

    p0._closed = True
    with pytest.raises(RuntimeError):
        await pw.tab_select(p1, 0)


# =============================================================================
# tab_close tests
# =============================================================================


@pytest.mark.asyncio
async def test_tab_close_switches_active_and_protects_last_tab() -> None:
    ctx = FakeContext()
    p0 = FakePage("https://example.test/0", "Tab 0", context=ctx)
    p1 = FakePage("https://example.test/1", "Tab 1", context=ctx)
    p2 = FakePage("https://example.test/2", "Tab 2", context=ctx)
    ctx.pages.extend([p0, p1, p2])

    await pw.tab_select(p0, 1)  # p1 active
    assert pw.get_active_page(p0) is p1

    # Closing non-active tab 0 preserves p1 as active (now at index 0)
    res0 = await pw.tab_close(p0, index=0)
    assert res0["success"] is True
    assert res0["closed_index"] == 0
    assert res0["closed_url"] == "https://example.test/0"
    assert res0["active_index"] == 0
    assert res0["count"] == 2
    assert res0["url"] == "https://example.test/1"
    assert p0.close_calls == 1
    assert pw.get_active_page(p1) is p1

    # Closing active tab (index=None) closes p1 and switches to remaining p2
    res1 = await pw.tab_close(p1)
    assert res1["success"] is True
    assert res1["closed_index"] == 0
    assert res1["active_index"] == 0
    assert res1["count"] == 1
    assert res1["url"] == "https://example.test/2"
    assert p1.close_calls == 1
    assert p2.brought_to_front_count == 1
    assert pw.get_active_page(p2) is p2

    # Closing the last remaining tab is rejected
    with pytest.raises(ValueError, match="last remaining"):
        await pw.tab_close(p2)
    assert p2.close_calls == 0

    # Out-of-bounds index raises ValueError
    with pytest.raises(ValueError):
        await pw.tab_close(p2, index=5)


# =============================================================================
# go_back, go_forward, reload tests
# =============================================================================


@pytest.mark.asyncio
async def test_history_navigation_and_reload_and_timeout_handling() -> None:
    page = FakePage("https://example.test/step2", "Step 2")
    page.history_back.append("https://example.test/step1")

    back_res = await pw.go_back(page, timeout_ms=5000, wait_until="load")
    assert back_res == {
        "success": True,
        "navigated": True,
        "url": "https://example.test/step1",
    }
    assert page.go_back_calls == [{"timeout": 5000, "wait_until": "load"}]

    # At start of history -> navigated=False
    back_empty = await pw.go_back(page)
    assert back_empty == {
        "success": True,
        "navigated": False,
        "url": "https://example.test/step1",
    }

    fwd_res = await pw.go_forward(page, timeout_ms=6000)
    assert fwd_res == {
        "success": True,
        "navigated": True,
        "url": "https://example.test/step2",
    }
    assert page.go_forward_calls == [{"timeout": 6000, "wait_until": "domcontentloaded"}]

    fwd_empty = await pw.go_forward(page)
    assert fwd_empty["navigated"] is False

    rel_res = await pw.reload(page, timeout_ms=7000, wait_until="networkidle")
    assert rel_res == {
        "success": True,
        "reloaded": True,
        "status": 200,
        "url": "https://example.test/step2",
    }
    assert page.reload_calls == [{"timeout": 7000, "wait_until": "networkidle"}]

    # Validation errors
    with pytest.raises(ValueError):
        await pw.go_back(page, wait_until="invalid_state")
    with pytest.raises(ValueError):
        await pw.go_forward(page, timeout_ms=-5)
    with pytest.raises(ValueError):
        await pw.reload(page, timeout_ms=False)

    # _execute_command wraps PlaywrightTimeoutError gracefully
    page.reload_error = PlaywrightTimeoutError("reload timed out")
    exec_res = await ai_mod._execute_command(page, {"name": "reload", "arguments": {"timeoutMs": 100}})
    assert exec_res["success"] is False
    assert "Timeout" in exec_res["error"]


# =============================================================================
# resize tests
# =============================================================================


@pytest.mark.asyncio
async def test_resize_bounds_and_viewport_update() -> None:
    page = FakePage()

    res = await pw.resize(page, 1280, 720)
    assert res == {"success": True, "width": 1280, "height": 720}
    assert page.viewport_size == {"width": 1280, "height": 720}

    for bad_w, bad_h in [
        (0, 720),
        (-100, 720),
        (99, 720),
        (7681, 720),
        (1280, 0),
        (1280, 99),
        (1280, 4321),
        (True, 720),
        (1280, False),
        ("1280", 720),
    ]:
        with pytest.raises(ValueError):
            await pw.resize(page, bad_w, bad_h)  # type: ignore[arg-type]


# =============================================================================
# ai._dispatch_command wiring tests
# =============================================================================


@pytest.mark.asyncio
async def test_ai_dispatch_wires_tabs_nav_and_resize_commands() -> None:
    ctx = FakeContext()
    p0 = FakePage("https://example.test/a", "A", context=ctx)
    p0.history_back.append("https://example.test/prev")
    ctx.pages.append(p0)

    # tabNew / tab_list
    new_res = await ai_mod._dispatch_command(
        p0, {"name": "tabNew", "arguments": {"url": "https://example.test/b"}}
    )
    assert new_res["index"] == 1
    assert new_res["count"] == 2

    list_res = await ai_mod._dispatch_command(p0, {"name": "tab_list", "arguments": {}})
    assert list_res["count"] == 2
    assert list_res["active_index"] == 1

    # tabSelect -> switches back to tab 0
    sel_res = await ai_mod._dispatch_command(p0, {"name": "tabSelect", "arguments": {"index": 0}})
    assert sel_res["index"] == 0

    # goBack / goForward / reloadPage on active tab 0
    back_res = await ai_mod._dispatch_command(p0, {"name": "goBack", "arguments": {"timeoutMs": 4000}})
    assert back_res["navigated"] is True
    assert back_res["url"] == "https://example.test/prev"

    fwd_res = await ai_mod._dispatch_command(p0, {"name": "go_forward", "arguments": {}})
    assert fwd_res["navigated"] is True
    assert fwd_res["url"] == "https://example.test/a"

    rel_res = await ai_mod._dispatch_command(p0, {"name": "reloadPage", "arguments": {}})
    assert rel_res["reloaded"] is True

    # resize / setViewportSize on active tab 0
    rsz_res = await ai_mod._dispatch_command(
        p0, {"name": "setViewportSize", "arguments": {"width": 1024, "height": 768}}
    )
    assert rsz_res == {"success": True, "width": 1024, "height": 768}
    assert p0.viewport_size == {"width": 1024, "height": 768}

    # tabClose closes tab 1
    close_res = await ai_mod._dispatch_command(p0, {"name": "tabClose", "arguments": {"index": 1}})
    assert close_res["count"] == 1
    assert close_res["closed_index"] == 1

    # Missing required args raise ValueError
    with pytest.raises(ValueError):
        await ai_mod._dispatch_command(p0, {"name": "tab_select", "arguments": {}})
    with pytest.raises(ValueError):
        await ai_mod._dispatch_command(p0, {"name": "resize", "arguments": {"width": 800}})

    # Unknown command still raises ClientError
    with pytest.raises(ai_mod.ClientError, match="Unsupported command"):
        await ai_mod._dispatch_command(p0, {"name": "nonExistentCmd", "arguments": {}})


def test_get_active_page_ignores_unconfigured_magicmock_is_closed() -> None:
    """Unconfigured MagicMock.is_closed() returns a truthy MagicMock, not True."""
    from unittest.mock import MagicMock

    p1 = MagicMock()
    p2 = MagicMock()
    ctx = MagicMock()
    ctx.pages = [p1, p2]
    ctx._webai_active_page = None
    ctx._webai_known_pages = None
    p1.context = ctx
    p2.context = ctx

    assert pw.get_active_page(p1) is p2
