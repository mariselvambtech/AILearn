"""
TDVC suite for multi-browser engine resolution and CDP attach guard across
``run_autonomous.py`` and ``run_from_task_txt_guided.py``.

Covers:
1. Default (``WEBAI_BROWSER`` unset) selects ``chromium`` and calls ``pw.chromium.launch(headless=...)``.
2. ``WEBAI_BROWSER=firefox`` launches ``pw.firefox.launch(...)``.
3. ``WEBAI_BROWSER=webkit`` launches ``pw.webkit.launch(...)``.
4. ``WEBAI_BROWSER=msedge`` launches ``pw.chromium.launch(..., channel="msedge")``.
5. Invalid ``WEBAI_BROWSER=opera`` raises ``ValueError``.
6. CDP attach guard: ``WEBAI_CDP_ENDPOINT`` with ``firefox`` or ``webkit`` raises ``RuntimeError``
   before attempting ``connect_over_cdp`` or ``launch``, while ``chromium`` and ``msedge`` permit
   ``connect_attached_browser`` and leave the attached browser running on teardown.
"""
from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))


class FakePage:
    """Minimal mocked Playwright Page compatible with runners and job_recorder."""

    def __init__(self) -> None:
        self.listeners: Dict[str, List[Callable[..., Any]]] = {}
        self.__extracted_data__: Any = None
        self.video: Any = None
        self.visited_urls: List[str] = []

    def on(self, event: str, callback: Callable[..., Any]) -> None:
        """Register an event listener."""
        self.listeners.setdefault(event, []).append(callback)

    def remove_listener(self, event: str, callback: Callable[..., Any]) -> None:
        """Remove a registered event listener."""
        cbs = self.listeners.get(event, [])
        if callback in cbs:
            cbs.remove(callback)

    def is_closed(self) -> bool:
        """Report page as open for browser_attach reuse."""
        return False

    async def goto(self, url: str, **_kwargs: Any) -> None:
        """Record navigation target."""
        self.visited_urls.append(url)


class FakeContext:
    """Minimal mocked Playwright BrowserContext."""

    def __init__(self, page: Optional[FakePage] = None) -> None:
        self.page = page or FakePage()
        self.pages: List[FakePage] = [self.page]
        self.close_calls: int = 0

    async def new_page(self) -> FakePage:
        """Return the mocked page."""
        return self.page

    async def close(self) -> None:
        """Record context close."""
        self.close_calls += 1


class FakeBrowser:
    """Minimal mocked Playwright Browser supporting launch and CDP attach paths."""

    def __init__(self, contexts: Optional[List[FakeContext]] = None) -> None:
        self.contexts: List[FakeContext] = list(contexts or [])
        self.close_calls: int = 0

    async def new_context(self, **_kwargs: Any) -> FakeContext:
        """Create and track a new FakeContext."""
        ctx = FakeContext()
        self.contexts.append(ctx)
        return ctx

    async def close(self) -> None:
        """Record browser close."""
        self.close_calls += 1


class FakeBrowserType:
    """Minimal mocked Playwright BrowserType recording launch and connect_over_cdp calls."""

    def __init__(self, browser: Optional[FakeBrowser] = None) -> None:
        self.browser = browser or FakeBrowser(contexts=[FakeContext()])
        self.launch_calls: List[Dict[str, Any]] = []
        self.connect_calls: List[str] = []

    async def launch(self, **kwargs: Any) -> FakeBrowser:
        """Record launch kwargs and return the FakeBrowser."""
        self.launch_calls.append(dict(kwargs))
        return self.browser

    async def connect_over_cdp(self, endpoint: str) -> FakeBrowser:
        """Record CDP attach endpoint and return the FakeBrowser."""
        self.connect_calls.append(endpoint)
        return self.browser


class FakePlaywright:
    """Mocked Playwright instance exposing chromium, firefox, and webkit engines."""

    def __init__(self) -> None:
        self.chromium = FakeBrowserType()
        self.firefox = FakeBrowserType()
        self.webkit = FakeBrowserType()

    async def __aenter__(self) -> "FakePlaywright":
        return self

    async def __aexit__(self, *_args: Any) -> None:
        return None


def _import_runner(runner_name: str) -> Any:
    """Import ``run_autonomous`` or ``run_from_task_txt_guided``."""
    return importlib.import_module(runner_name)


def _setup_runner_main_env(
    runner_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_pw: FakePlaywright,
) -> Any:
    """Configure isolated filesystem, Playwright stub, storage, and AI stub for ``main()``."""
    import playwright.async_api as pw_async
    import webai_playwright  # noqa: F401
    ai_mod = importlib.import_module("webai_playwright.ai")
    import webai_playwright.skill_executor as skill_exec
    import webai_playwright.storage_adapter as storage_mod

    runner = _import_runner(runner_name)

    work_dir = tmp_path / runner_name
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "recordings").mkdir(parents=True, exist_ok=True)
    task_file = work_dir / "generated_task.txt"
    task_file.write_text("Open https://example.com\nClick Login\n", encoding="utf-8")
    (work_dir / "recorded_steps.json").write_text("[]", encoding="utf-8")

    monkeypatch.chdir(work_dir)
    monkeypatch.setenv("WEBAI_NON_INTERACTIVE", "1")
    monkeypatch.setenv("WEBAI_RECORDING_MODE", "off")
    monkeypatch.setenv("WEBAI_RUN_ID", "901")
    monkeypatch.setenv("WEBAI_HEADLESS", "1")

    monkeypatch.setattr(pw_async, "async_playwright", lambda: fake_pw)
    if hasattr(runner, "async_playwright"):
        monkeypatch.setattr(runner, "async_playwright", lambda: fake_pw)

    monkeypatch.setattr(skill_exec, "resolve_headless_mode", lambda: True)
    if hasattr(runner, "resolve_headless_mode"):
        monkeypatch.setattr(runner, "resolve_headless_mode", lambda: True)

    monkeypatch.setattr(
        storage_mod,
        "get_storage_adapter",
        lambda **_kw: storage_mod.StorageAdapter(backend="local", local_base_dir=work_dir),
    )
    if hasattr(runner, "get_storage_adapter"):
        monkeypatch.setattr(
            runner,
            "get_storage_adapter",
            lambda **_kw: storage_mod.StorageAdapter(backend="local", local_base_dir=work_dir),
        )

    async def fake_ai(*_args: Any, **_kwargs: Any) -> Dict[str, Any]:
        return {"success": True, "action_history": []}

    monkeypatch.setattr(ai_mod, "ai", fake_ai)
    if hasattr(runner, "ai"):
        monkeypatch.setattr(runner, "ai", fake_ai)

    if runner_name == "run_autonomous":
        monkeypatch.setattr(runner, "CLIENT_DIR", work_dir)
        monkeypatch.setattr(runner, "_resolve_task_file", lambda: task_file)
    else:
        monkeypatch.setattr(runner, "PROJECT_ROOT", work_dir)

    return runner


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
def test_launch_configured_browser_default_chromium(
    runner_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unset WEBAI_BROWSER defaults to chromium with empty launch_kwargs."""
    runner = _import_runner(runner_name)
    monkeypatch.delenv("WEBAI_BROWSER", raising=False)
    monkeypatch.setenv("WEBAI_HEADLESS", "1")
    pw = FakePlaywright()

    browser, spec = asyncio.run(runner.launch_configured_browser(pw))

    assert browser is pw.chromium.browser
    assert spec["engine"] == "chromium"
    assert spec["playwright_attr"] == "chromium"
    assert spec["launch_kwargs"] == {}
    assert pw.chromium.launch_calls == [{"headless": True}]
    assert pw.firefox.launch_calls == []
    assert pw.webkit.launch_calls == []


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
@pytest.mark.parametrize(
    ("env_browser", "expected_attr", "expected_kwargs", "expected_engine"),
    [
        ("firefox", "firefox", {}, "firefox"),
        ("FIREFOX", "firefox", {}, "firefox"),
        ("webkit", "webkit", {}, "webkit"),
        ("msedge", "chromium", {"channel": "msedge"}, "msedge"),
        ("MsEdge", "chromium", {"channel": "msedge"}, "msedge"),
    ],
)
def test_launch_configured_browser_supported_engines(
    runner_name: str,
    env_browser: str,
    expected_attr: str,
    expected_kwargs: Dict[str, Any],
    expected_engine: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WEBAI_BROWSER resolves firefox, webkit, and msedge (with channel='msedge')."""
    runner = _import_runner(runner_name)
    monkeypatch.setenv("WEBAI_BROWSER", env_browser)
    pw = FakePlaywright()

    browser, spec = asyncio.run(runner.launch_configured_browser(pw, headless=False))

    target_launcher = getattr(pw, expected_attr)
    assert browser is target_launcher.browser
    assert spec["engine"] == expected_engine
    assert spec["playwright_attr"] == expected_attr
    assert spec["launch_kwargs"] == expected_kwargs
    assert target_launcher.launch_calls == [{"headless": False, **expected_kwargs}]
    for attr in ("chromium", "firefox", "webkit"):
        if attr != expected_attr:
            assert getattr(pw, attr).launch_calls == []


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
def test_launch_configured_browser_invalid_engine_raises_value_error(
    runner_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unsupported WEBAI_BROWSER (e.g. opera) raises ValueError without launching."""
    runner = _import_runner(runner_name)
    monkeypatch.setenv("WEBAI_BROWSER", "opera")
    pw = FakePlaywright()

    with pytest.raises(ValueError, match="opera"):
        asyncio.run(runner.launch_configured_browser(pw, headless=True))

    assert pw.chromium.launch_calls == []
    assert pw.firefox.launch_calls == []
    assert pw.webkit.launch_calls == []


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
@pytest.mark.parametrize("bad_cdp_browser", ["firefox", "webkit"])
def test_launch_configured_browser_cdp_guard_blocks_non_chromium(
    runner_name: str,
    bad_cdp_browser: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CDP attach with firefox or webkit raises RuntimeError before connect_over_cdp."""
    runner = _import_runner(runner_name)
    monkeypatch.setenv("WEBAI_BROWSER", bad_cdp_browser)
    pw = FakePlaywright()

    with pytest.raises(RuntimeError, match="Chromium/Edge"):
        asyncio.run(
            runner.launch_configured_browser(
                pw,
                cdp_endpoint="http://127.0.0.1:9222",
            )
        )

    assert pw.chromium.connect_calls == []
    assert pw.firefox.connect_calls == []
    assert pw.webkit.connect_calls == []
    assert pw.chromium.launch_calls == []
    assert pw.firefox.launch_calls == []
    assert pw.webkit.launch_calls == []


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
@pytest.mark.parametrize("cdp_browser", ["chromium", "msedge"])
def test_launch_configured_browser_cdp_permits_chromium_and_msedge(
    runner_name: str,
    cdp_browser: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CDP attach is permitted for chromium and msedge without calling launch."""
    runner = _import_runner(runner_name)
    monkeypatch.setenv("WEBAI_BROWSER", cdp_browser)
    pw = FakePlaywright()

    browser, spec = asyncio.run(
        runner.launch_configured_browser(
            pw,
            cdp_endpoint="http://127.0.0.1:9222",
        )
    )

    assert browser is pw.chromium.browser
    assert spec["engine"] == cdp_browser
    assert spec["playwright_attr"] == "chromium"
    assert pw.chromium.connect_calls == ["http://127.0.0.1:9222"]
    assert pw.chromium.launch_calls == []


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
@pytest.mark.parametrize(
    ("env_browser", "expected_attr", "expected_kwargs"),
    [
        (None, "chromium", {}),
        ("firefox", "firefox", {}),
        ("webkit", "webkit", {}),
        ("msedge", "chromium", {"channel": "msedge"}),
    ],
)
def test_runner_main_launches_configured_browser(
    runner_name: str,
    env_browser: Optional[str],
    expected_attr: str,
    expected_kwargs: Dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both runner main() entrypoints launch the engine selected by WEBAI_BROWSER."""
    monkeypatch.delenv("WEBAI_CDP_ENDPOINT", raising=False)
    if env_browser is None:
        monkeypatch.delenv("WEBAI_BROWSER", raising=False)
    else:
        monkeypatch.setenv("WEBAI_BROWSER", env_browser)

    fake_pw = FakePlaywright()
    runner = _setup_runner_main_env(runner_name, tmp_path, monkeypatch, fake_pw)

    asyncio.run(runner.main())

    target_launcher = getattr(fake_pw, expected_attr)
    assert target_launcher.launch_calls == [{"headless": True, **expected_kwargs}]
    assert target_launcher.browser.close_calls == 1
    assert fake_pw.chromium.connect_calls == []
    for attr in ("chromium", "firefox", "webkit"):
        if attr != expected_attr:
            assert getattr(fake_pw, attr).launch_calls == []


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
def test_runner_main_invalid_browser_raises_value_error(
    runner_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both runner main() entrypoints reject WEBAI_BROWSER=opera with ValueError."""
    monkeypatch.delenv("WEBAI_CDP_ENDPOINT", raising=False)
    monkeypatch.setenv("WEBAI_BROWSER", "opera")

    fake_pw = FakePlaywright()
    runner = _setup_runner_main_env(runner_name, tmp_path, monkeypatch, fake_pw)

    with pytest.raises(ValueError, match="opera"):
        asyncio.run(runner.main())

    assert fake_pw.chromium.launch_calls == []
    assert fake_pw.firefox.launch_calls == []
    assert fake_pw.webkit.launch_calls == []


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
@pytest.mark.parametrize("bad_cdp_browser", ["firefox", "webkit"])
def test_runner_main_cdp_guard_rejects_non_chromium(
    runner_name: str,
    bad_cdp_browser: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WEBAI_CDP_ENDPOINT with firefox or webkit raises RuntimeError before connect_over_cdp."""
    monkeypatch.setenv("WEBAI_CDP_ENDPOINT", "http://127.0.0.1:9222")
    monkeypatch.setenv("WEBAI_BROWSER", bad_cdp_browser)

    fake_pw = FakePlaywright()
    runner = _setup_runner_main_env(runner_name, tmp_path, monkeypatch, fake_pw)

    with pytest.raises(RuntimeError, match="Chromium/Edge"):
        asyncio.run(runner.main())

    assert fake_pw.chromium.connect_calls == []
    assert fake_pw.firefox.connect_calls == []
    assert fake_pw.webkit.connect_calls == []
    assert fake_pw.chromium.launch_calls == []
    assert fake_pw.firefox.launch_calls == []
    assert fake_pw.webkit.launch_calls == []


@pytest.mark.parametrize("runner_name", ["run_autonomous", "run_from_task_txt_guided"])
@pytest.mark.parametrize("cdp_browser", [None, "chromium", "msedge"])
def test_runner_main_cdp_attach_permits_chromium_and_msedge(
    runner_name: str,
    cdp_browser: Optional[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WEBAI_CDP_ENDPOINT with unset, chromium, or msedge attaches and preserves the live browser."""
    monkeypatch.setenv("WEBAI_CDP_ENDPOINT", "http://127.0.0.1:9222")
    if cdp_browser is None:
        monkeypatch.delenv("WEBAI_BROWSER", raising=False)
    else:
        monkeypatch.setenv("WEBAI_BROWSER", cdp_browser)

    fake_pw = FakePlaywright()
    runner = _setup_runner_main_env(runner_name, tmp_path, monkeypatch, fake_pw)

    asyncio.run(runner.main())

    assert fake_pw.chromium.connect_calls == ["http://127.0.0.1:9222"]
    assert fake_pw.chromium.launch_calls == []
    assert fake_pw.firefox.launch_calls == []
    assert fake_pw.webkit.launch_calls == []
    assert fake_pw.chromium.browser.close_calls == 0
