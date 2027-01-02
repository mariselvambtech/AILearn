"""
TDVC regression tests for ``network_control._resolve_browser_context``.

Covers Playwright ``Page`` targets that expose ``.route`` and ``.unroute``
alongside ``.context`` (where ``set_offline`` exists only on ``.context``),
real headless Chromium ``Page`` instances, and backward compatibility with
direct ``BrowserContext`` stubs and un-specced ``MagicMock()`` contexts.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, List
from unittest.mock import MagicMock

from playwright.async_api import async_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import network_control  # noqa: E402


class StubContext:
    """Direct BrowserContext stub with .route, .unroute, and .set_offline (no .context)."""

    def __init__(self) -> None:
        self.routes: List[Any] = []
        self.unroutes: List[Any] = []
        self.offline_calls: List[bool] = []

    async def route(self, pattern: Any, handler: Any) -> None:
        self.routes.append((pattern, handler))

    async def unroute(self, pattern: Any, handler: Any) -> None:
        self.unroutes.append((pattern, handler))

    async def set_offline(self, offline: bool) -> None:
        self.offline_calls.append(bool(offline))


class StubPlaywrightPage:
    """Mock Playwright Page exposing .route, .unroute, and .context (no .set_offline)."""

    def __init__(self, context: StubContext) -> None:
        self.context = context
        self.page_routes: List[Any] = []
        self.page_unroutes: List[Any] = []

    async def route(self, pattern: Any, handler: Any) -> None:
        self.page_routes.append((pattern, handler))

    async def unroute(self, pattern: Any, handler: Any) -> None:
        self.page_unroutes.append((pattern, handler))


def test_mock_page_with_route_unroute_delegates_to_context() -> None:
    """A Page with .route/.unroute/.context resolves to page.context for state and routes."""
    ctx = StubContext()
    page = StubPlaywrightPage(ctx)
    assert not hasattr(page, "set_offline")

    offline = asyncio.run(network_control.set_network_state(page, "offline"))
    assert offline.get("ok") is True, offline
    assert offline.get("state") == "offline"

    online = asyncio.run(network_control.set_network_state(page, "online"))
    assert online.get("ok") is True, online
    assert online.get("state") == "online"
    assert ctx.offline_calls == [True, False]

    added = asyncio.run(network_control.add_network_route(page, "**/api/test", body="ok"))
    assert added.get("ok") is True, added
    assert len(ctx.routes) == 1
    assert page.page_routes == []

    listed = asyncio.run(network_control.list_network_routes(ctx))
    assert listed.get("active_routes") == 1

    cleared = asyncio.run(network_control.clear_network_routes(page))
    assert cleared.get("ok") is True, cleared
    assert cleared.get("cleared") == 1
    assert len(ctx.unroutes) == 1
    assert page.page_unroutes == []
    assert network_control._resolve_browser_context(page) is ctx


def test_real_playwright_chromium_page_set_network_state() -> None:
    """Real headless Playwright Chromium Page succeeds for offline/online set_network_state."""

    async def _run() -> None:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            try:
                context = await browser.new_context()
                page = await context.new_page()

                offline = await network_control.set_network_state(page, "offline")
                assert offline.get("ok") is True, offline
                assert offline.get("state") == "offline"

                online = await network_control.set_network_state(page, "online")
                assert online.get("ok") is True, online
                assert online.get("state") == "online"

                assert network_control._resolve_browser_context(page) is context
            finally:
                await browser.close()

    asyncio.run(_run())


def test_backward_compat_direct_context_stub_and_unspecced_magicmock() -> None:
    """Direct BrowserContext stub and un-specced MagicMock() resolve directly without unwrapping."""
    ctx = StubContext()
    assert network_control._resolve_browser_context(ctx) is ctx

    offline = asyncio.run(network_control.set_network_state(ctx, "offline"))
    assert offline == {"ok": True, "state": "offline"}
    online = asyncio.run(network_control.set_network_state(ctx, "online"))
    assert online == {"ok": True, "state": "online"}
    assert ctx.offline_calls == [True, False]

    added = asyncio.run(network_control.add_network_route(ctx, "**/direct", abort="failed"))
    assert added.get("ok") is True, added
    assert len(ctx.routes) == 1
    cleared = asyncio.run(network_control.clear_network_routes(ctx))
    assert cleared.get("ok") is True
    assert cleared.get("cleared") == 1

    mock_ctx = MagicMock()
    assert network_control._resolve_browser_context(mock_ctx) is mock_ctx
    mock_res = asyncio.run(network_control.set_network_state(mock_ctx, "offline"))
    assert mock_res == {"ok": True, "state": "offline"}
    mock_ctx.set_offline.assert_called_once_with(True)
    mock_ctx.context.set_offline.assert_not_called()
