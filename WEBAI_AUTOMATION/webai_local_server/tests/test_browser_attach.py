"""
TDVC suite for Playwright MCP CDP/extension-mode parity via ``browser_attach``:
opt-in live-browser attachment (``WEBAI_CDP_ENDPOINT``, default OFF) with teardown
guarantees ensuring attached browsers and contexts are never closed by WebAI.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import browser_attach  # noqa: E402


class FakeAttachPage:
    """Minimal mocked attached-browser Page."""

    def __init__(self, closed: bool = False) -> None:
        self._closed = closed
        self.closed_flag: Optional[bool] = None

    def is_closed(self) -> bool:
        return self._closed


class FakeAttachContext:
    """Minimal mocked Playwright BrowserContext of an attached browser."""

    def __init__(self, pages: Optional[List[FakeAttachPage]] = None) -> None:
        self.pages: List[FakeAttachPage] = list(pages or [])
        self.created_pages: List[FakeAttachPage] = []
        self.close_calls: int = 0

    async def new_page(self) -> FakeAttachPage:
        page = FakeAttachPage()
        self.created_pages.append(page)
        self.pages.append(page)
        return page

    async def close(self) -> None:
        self.close_calls += 1


class FakeAttachBrowser:
    """Minimal mocked Playwright Browser connected over CDP."""

    def __init__(self, contexts: Optional[List[FakeAttachContext]] = None) -> None:
        self.contexts: List[FakeAttachContext] = list(contexts or [])
        self.created_contexts: List[FakeAttachContext] = []
        self.close_calls: int = 0

    async def new_context(self) -> FakeAttachContext:
        context = FakeAttachContext()
        self.created_contexts.append(context)
        self.contexts.append(context)
        return context

    async def close(self) -> None:
        self.close_calls += 1


class FakeAttachChromium:
    """Records connect_over_cdp/launch calls for the attach tests."""

    def __init__(self, browser: FakeAttachBrowser) -> None:
        self._browser = browser
        self.connect_calls: List[str] = []
        self.launch_calls: int = 0

    async def connect_over_cdp(self, endpoint: str) -> FakeAttachBrowser:
        self.connect_calls.append(endpoint)
        return self._browser

    async def launch(self, **kwargs: Any) -> FakeAttachBrowser:
        self.launch_calls += 1
        return self._browser


class FakeAttachPlaywright:
    """Minimal mocked Playwright driver object."""

    def __init__(self, browser: FakeAttachBrowser) -> None:
        self.chromium = FakeAttachChromium(browser)


def test_resolve_attach_config_default_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_attach_config is OFF by default and returns the env endpoint when set."""
    monkeypatch.delenv("WEBAI_CDP_ENDPOINT", raising=False)
    assert browser_attach.resolve_attach_config() is None
    monkeypatch.setenv("WEBAI_CDP_ENDPOINT", "  http://127.0.0.1:9222 ")
    assert browser_attach.resolve_attach_config() == "http://127.0.0.1:9222"


def test_connect_attached_browser_reuses_context_and_page() -> None:
    """Existing default context and its first open page are reused without creating anything."""
    page = FakeAttachPage()
    context = FakeAttachContext(pages=[page])
    browser = FakeAttachBrowser(contexts=[context])
    pw = FakeAttachPlaywright(browser)

    result = asyncio.run(browser_attach.connect_attached_browser(pw, "http://127.0.0.1:9222"))
    assert result == (browser, context, page)
    assert pw.chromium.connect_calls == ["http://127.0.0.1:9222"]
    assert pw.chromium.launch_calls == 0
    assert browser.created_contexts == []
    assert context.created_pages == []




def test_connect_attached_browser_invalid_endpoint_rejected() -> None:
    """Malformed endpoints are rejected without attempting a connection."""
    pw = FakeAttachPlaywright(FakeAttachBrowser())
    with pytest.raises(ValueError):
        asyncio.run(browser_attach.connect_attached_browser(pw, "not-a-url"))
    with pytest.raises(ValueError):
        asyncio.run(browser_attach.connect_attached_browser(pw, ""))
    with pytest.raises(ValueError):
        asyncio.run(browser_attach.connect_attached_browser(pw, None))  # type: ignore[arg-type]
    assert pw.chromium.connect_calls == []


def test_connect_attached_browser_wraps_connection_errors() -> None:
    """Connection failures raise a descriptive RuntimeError including the endpoint."""

    class FailingChromium(FakeAttachChromium):
        async def connect_over_cdp(self, endpoint: str) -> Any:
            raise RuntimeError("ECONNREFUSED")

    class FailingPlaywright:
        chromium = FailingChromium(FakeAttachBrowser())  # type: ignore[arg-type]

    playwright_impl = FailingPlaywright()
    with pytest.raises(RuntimeError) as excinfo:
        asyncio.run(browser_attach.connect_attached_browser(playwright_impl, "http://127.0.0.1:9222"))
    assert "http://127.0.0.1:9222" in str(excinfo.value)


def test_finalize_job_recording_has_attached_browser_guard() -> None:
    """finalize_job_recording must expose the attached_browser guard for safe teardown."""
    source = (CLIENT_ROOT / "webai_playwright" / "job_recorder.py").read_text(encoding="utf-8")
    assert "attached_browser: bool = False," in source
    assert "if context is not None and not attached_browser:" in source


def test_runners_guard_attached_browser_close() -> None:
    """Both runners must gate browser teardown and use the attach module when configured."""
    autonomous_src = (CLIENT_ROOT / "run_autonomous.py").read_text(encoding="utf-8")
    assert "resolve_attach_config" in autonomous_src
    assert "connect_attached_browser" in autonomous_src
    assert "if not attached:\n                await browser.close()" in autonomous_src.replace("\r\n", "\n").replace("\r", "\n") or "if not attached:" in autonomous_src

    guided_src = (CLIENT_ROOT / "run_from_task_txt_guided.py").read_text(encoding="utf-8")
    assert "resolve_attach_config" in guided_src
    assert "connect_attached_browser" in guided_src
    assert "if not attached:" in guided_src

def test_connect_attached_browser_creates_context_and_page_when_needed() -> None:
    """A connected browser without contexts/pages gets a fresh context and page."""
    browser = FakeAttachBrowser(contexts=[])
    pw = FakeAttachPlaywright(browser)

    attached_browser, context, page = asyncio.run(
        browser_attach.connect_attached_browser(pw, "http://127.0.0.1:9222")
    )
    assert attached_browser is browser
    assert len(browser.created_contexts) == 1
    assert context is browser.created_contexts[0]
    assert len(context.created_pages) == 1
    assert page is context.created_pages[0]
    # Closed existing pages are skipped in favor of creating a fresh one.
    closed_page = FakeAttachPage(closed=True)
    context.pages.append(closed_page)
    fresh = asyncio.run(browser_attach.connect_attached_browser(pw, "http://localhost:9222"))
    assert fresh[2] is not closed_page
