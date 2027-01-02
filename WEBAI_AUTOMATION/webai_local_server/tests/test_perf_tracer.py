"""
TDVC Unit & Live-Chromium Tests for Performance Tracing & Web Vitals Insights
(``webai_playwright.perf_tracer``):
- Decision 45 fail-closed privacy gate across ``_is_private_target``,
  ``start_perf_trace``, ``stop_perf_trace``, and ``analyze_perf_insights``
- ``start_perf_trace`` (CDP Performance.enable, custom cdp_session_factory,
  page._webai_perf_trace state, non-Chromium/mock CDP graceful degradation)
- ``stop_perf_trace`` (output_path validation BEFORE teardown: null bytes,
  directory targets, allowed_roots / WEBAI_EXPORT_ROOT / recordings containment;
  CDP getMetrics + DOM entries + Performance.disable cleanup + JSON artifact)
- ``analyze_perf_insights`` (TTFB, FCP, LCP, CLS excluding hadRecentInput,
  dom_content_loaded_ms, load_event_ms, structured insights & thresholds,
  optional CDP metrics, graceful mock/non-Chromium degradation)
- Live headless Chromium end-to-end trace & DOM performance check.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import MagicMock

import pytest
from playwright.async_api import Error as PlaywrightError, async_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import perf_tracer  # noqa: E402


PRIVACY_ERROR_MSG = (
    "Performance tracing is disabled during private/auth-marked tasks (Decision 45)."
)


class FakeTelemetry:
    """Minimal telemetry stub carrying ``private_task``."""

    def __init__(self, private_task: bool = False) -> None:
        self.private_task = private_task


class FakeCDPSession:
    """Mock Chromium CDP session recording Performance.* calls and detach()."""

    def __init__(
        self,
        *,
        metrics_payload: Optional[List[Dict[str, Any]]] = None,
        fail_methods: Optional[Dict[str, Exception]] = None,
    ) -> None:
        self.calls: List[Tuple[str, Optional[Dict[str, Any]]]] = []
        self.detached: bool = False
        self.fail_methods: Dict[str, Exception] = dict(fail_methods or {})
        self.metrics_payload: List[Dict[str, Any]] = (
            list(metrics_payload)
            if metrics_payload is not None
            else [
                {"name": "Timestamp", "value": 1234.5},
                {"name": "Documents", "value": 1.0},
                {"name": "JSHeapUsedSize", "value": 2048000.0},
                {"name": "LayoutCount", "value": 4.0},
            ]
        )

    async def send(
        self,
        method: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Record a CDP method call or raise a configured exception."""
        self.calls.append((method, dict(params) if params is not None else None))
        if method in self.fail_methods:
            raise self.fail_methods[method]
        if method == "Performance.getMetrics":
            return {"metrics": list(self.metrics_payload)}
        return {}

    async def detach(self) -> None:
        """Record CDP detach."""
        self.detached = True


class FakeBrowserContext:
    """Mock Playwright BrowserContext with optional CDP session support."""

    def __init__(
        self,
        *,
        cdp_session: Optional[FakeCDPSession] = None,
        cdp_error: Optional[Exception] = None,
        has_cdp: bool = True,
    ) -> None:
        self._cdp_session = cdp_session or FakeCDPSession()
        self._cdp_error = cdp_error
        self.cdp_requests: List[Any] = []
        if has_cdp:
            self.new_cdp_session = self._new_cdp_session  # type: ignore[method-assign]

    async def _new_cdp_session(self, page: Any) -> FakeCDPSession:
        self.cdp_requests.append(page)
        if self._cdp_error is not None:
            raise self._cdp_error
        return self._cdp_session


class FakePerfPage:
    """Mock Playwright Page supporting optional context CDP and page.evaluate()."""

    def __init__(
        self,
        *,
        url: str = "https://example.test/perf",
        context: Optional[FakeBrowserContext] = None,
        perf_entries: Optional[Dict[str, Any]] = None,
        eval_error: Optional[Exception] = None,
        has_evaluate: bool = True,
    ) -> None:
        self.url = url
        self.context = context
        self.perf_entries = (
            dict(perf_entries)
            if perf_entries is not None
            else {
                "supported": True,
                "navigation": [
                    {
                        "startTime": 0.0,
                        "requestStart": 20.0,
                        "responseStart": 180.0,
                        "domContentLoadedEventEnd": 450.0,
                        "loadEventEnd": 900.0,
                    }
                ],
                "paint": [
                    {"name": "first-paint", "startTime": 220.0},
                    {"name": "first-contentful-paint", "startTime": 260.0},
                ],
                "largest_contentful_paint": [
                    {"startTime": 410.0, "size": 1200},
                    {"startTime": 680.0, "size": 8400},
                ],
                "layout_shift": [
                    {"value": 0.03, "hadRecentInput": False},
                    {"value": 0.45, "hadRecentInput": True},
                    {"value": 0.02, "hadRecentInput": False},
                ],
                "resource_count": 3,
            }
        )
        self.eval_error = eval_error
        self.eval_calls: List[str] = []
        if has_evaluate:
            self.evaluate = self._evaluate  # type: ignore[method-assign]

    async def _evaluate(self, expression: str, arg: Any = None) -> Any:
        self.eval_calls.append(expression)
        if self.eval_error is not None:
            raise self.eval_error
        return dict(self.perf_entries)


# ---------------------------------------------------------------------------
# 1. Decision 45 Privacy Gate
# ---------------------------------------------------------------------------


def test_is_private_target_detection_variants() -> None:
    """_is_private_target checks kwarg, page/context flags, and is MagicMock-safe."""
    ctx = FakeBrowserContext()
    page = FakePerfPage(context=ctx)

    assert perf_tracer._is_private_target(page) is False
    assert perf_tracer._is_private_target(None) is False
    assert perf_tracer._is_private_target(None, private_task=True) is True
    assert perf_tracer._is_private_target(page, private_task=True) is True
    assert perf_tracer._is_private_target(page, private_task=1) is True  # type: ignore[arg-type]

    # Unconfigured MagicMock must NOT falsely trigger `is True` checks
    assert perf_tracer._is_private_target(MagicMock()) is False

    p_flag = FakePerfPage(context=FakeBrowserContext())
    p_flag._webai_private_task = True
    assert perf_tracer._is_private_target(p_flag) is True

    p_tel = FakePerfPage(context=FakeBrowserContext())
    p_tel._webai_telemetry = FakeTelemetry(private_task=True)
    assert perf_tracer._is_private_target(p_tel) is True

    ctx_flag = FakeBrowserContext()
    ctx_flag._webai_private_task = True
    assert perf_tracer._is_private_target(FakePerfPage(context=ctx_flag)) is True

    ctx_tel = FakeBrowserContext()
    ctx_tel._webai_telemetry = FakeTelemetry(private_task=True)
    assert perf_tracer._is_private_target(FakePerfPage(context=ctx_tel)) is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [
        "kwarg_private_task",
        "page_attr",
        "page_telemetry",
        "context_attr",
        "context_telemetry",
    ],
)
async def test_all_public_functions_fail_closed_when_private(
    tmp_path: Path,
    mode: str,
) -> None:
    """All public functions immediately fail closed with privacy_blocked=True and zero side effects."""
    cdp = FakeCDPSession()
    ctx = FakeBrowserContext(cdp_session=cdp)
    page = FakePerfPage(context=ctx)

    kw: Dict[str, Any] = {}
    if mode == "kwarg_private_task":
        kw["private_task"] = True
    elif mode == "page_attr":
        page._webai_private_task = True
    elif mode == "page_telemetry":
        page._webai_telemetry = FakeTelemetry(private_task=True)
    elif mode == "context_attr":
        ctx._webai_private_task = True
    elif mode == "context_telemetry":
        ctx._webai_telemetry = FakeTelemetry(private_task=True)

    artifact_path = tmp_path / "should_not_exist.json"
    expected = {
        "ok": False,
        "privacy_blocked": True,
        "error": PRIVACY_ERROR_MSG,
    }

    res_start = await perf_tracer.start_perf_trace(page, **kw)
    res_stop = await perf_tracer.stop_perf_trace(
        page,
        output_path=artifact_path,
        allowed_roots=[tmp_path],
        **kw,
    )
    res_insights = await perf_tracer.analyze_perf_insights(page, **kw)

    assert res_start == expected
    assert res_stop == expected
    assert res_insights == expected

    # Zero browser, CDP, state, or disk side effects occurred
    assert ctx.cdp_requests == []
    assert cdp.calls == []
    assert page.eval_calls == []
    assert getattr(page, "_webai_perf_trace", None) is None
    assert not artifact_path.exists()


# ---------------------------------------------------------------------------
# 2. start_perf_trace
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_start_perf_trace_none_page_and_cdp_happy_path() -> None:
    """start_perf_trace rejects page=None and enables CDP Performance on Chromium pages."""
    bad = await perf_tracer.start_perf_trace(None)
    assert bad["ok"] is False
    assert isinstance(bad["error"], str) and bad["error"]

    cdp = FakeCDPSession()
    ctx = FakeBrowserContext(cdp_session=cdp)
    page = FakePerfPage(context=ctx)

    res = await perf_tracer.start_perf_trace(page)
    assert res == {
        "ok": True,
        "started": True,
        "cdp_enabled": True,
        "warnings": [],
    }
    assert ctx.cdp_requests == [page]
    assert [m for m, _ in cdp.calls] == ["Performance.enable"]
    trace_state = getattr(page, "_webai_perf_trace", None)
    assert isinstance(trace_state, dict)
    assert trace_state["cdp_session"] is cdp
    assert isinstance(trace_state["started_at_monotonic"], float)


@pytest.mark.asyncio
async def test_start_perf_trace_custom_cdp_session_factory_variants() -> None:
    """start_perf_trace supports sync/async 0-arg and 1-arg cdp_session_factory."""
    cdp_sync = FakeCDPSession()
    page1 = FakePerfPage()
    res1 = await perf_tracer.start_perf_trace(page1, cdp_session_factory=lambda: cdp_sync)
    assert res1["ok"] is True
    assert res1["cdp_enabled"] is True
    assert [m for m, _ in cdp_sync.calls] == ["Performance.enable"]

    cdp_async = FakeCDPSession()

    async def _async_factory(target_page: Any) -> FakeCDPSession:
        assert target_page is page2
        return cdp_async

    page2 = FakePerfPage()
    res2 = await perf_tracer.start_perf_trace(page2, cdp_session_factory=_async_factory)
    assert res2["ok"] is True
    assert res2["cdp_enabled"] is True
    assert [m for m, _ in cdp_async.calls] == ["Performance.enable"]


@pytest.mark.asyncio
async def test_start_perf_trace_graceful_non_chromium_degradation() -> None:
    """Non-Chromium browsers and mocks lacking CDP degrade gracefully with warnings."""
    # Case 1: Page with no context / no new_cdp_session
    page_no_cdp = FakePerfPage(context=FakeBrowserContext(has_cdp=False))
    res1 = await perf_tracer.start_perf_trace(page_no_cdp)
    assert res1["ok"] is True
    assert res1["started"] is True
    assert res1["cdp_enabled"] is False
    assert len(res1["warnings"]) >= 1
    assert isinstance(getattr(page_no_cdp, "_webai_perf_trace", None), dict)

    # Case 2: new_cdp_session raises PlaywrightError (e.g., Firefox/WebKit)
    page_ff = FakePerfPage(
        context=FakeBrowserContext(cdp_error=PlaywrightError("CDP not supported on Firefox"))
    )
    res2 = await perf_tracer.start_perf_trace(page_ff)
    assert res2["ok"] is True
    assert res2["started"] is True
    assert res2["cdp_enabled"] is False
    assert any("Firefox" in w or "CDP" in w for w in res2["warnings"])

    # Case 3: Performance.enable fails inside CDP session
    cdp_fail = FakeCDPSession(fail_methods={"Performance.enable": NotImplementedError("unsupported")})
    page_fail_enable = FakePerfPage(context=FakeBrowserContext(cdp_session=cdp_fail))
    res3 = await perf_tracer.start_perf_trace(page_fail_enable)
    assert res3["ok"] is True
    assert res3["started"] is True
    assert res3["cdp_enabled"] is False
    assert any("Performance.enable" in w for w in res3["warnings"])

    # Case 4: Non-callable cdp_session_factory
    res4 = await perf_tracer.start_perf_trace(FakePerfPage(), cdp_session_factory="not-callable")
    assert res4["ok"] is True
    assert res4["started"] is True
    assert res4["cdp_enabled"] is False
    assert len(res4["warnings"]) >= 1


# ---------------------------------------------------------------------------
# 3. stop_perf_trace & path validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stop_perf_trace_without_and_with_output_path(tmp_path: Path) -> None:
    """stop_perf_trace collects CDP + DOM entries, disables CDP, clears state, and writes JSON."""
    cdp = FakeCDPSession()
    ctx = FakeBrowserContext(cdp_session=cdp)
    page = FakePerfPage(context=ctx)

    await perf_tracer.start_perf_trace(page)
    res_no_file = await perf_tracer.stop_perf_trace(page)

    assert res_no_file["ok"] is True
    assert res_no_file["path"] is None
    assert res_no_file["warnings"] == []
    assert isinstance(res_no_file["duration_ms"], float) and res_no_file["duration_ms"] >= 0.0
    assert res_no_file["metrics"]["Documents"] == 1.0
    assert res_no_file["metrics"]["JSHeapUsedSize"] == 2048000.0
    assert len(res_no_file["entries"]["navigation"]) == 1
    assert len(res_no_file["entries"]["paint"]) == 2
    assert [m for m, _ in cdp.calls] == [
        "Performance.enable",
        "Performance.getMetrics",
        "Performance.disable",
    ]
    assert getattr(page, "_webai_perf_trace", None) is None

    # Second run writing JSON artifact inside allowed_roots
    cdp2 = FakeCDPSession()
    page2 = FakePerfPage(context=FakeBrowserContext(cdp_session=cdp2))
    export_root = (tmp_path / "exports").resolve()

    await perf_tracer.start_perf_trace(page2)
    res_file = await perf_tracer.stop_perf_trace(
        page2,
        output_path="nested/perf_run.json",
        allowed_roots=[export_root],
    )
    expected_path = (export_root / "nested" / "perf_run.json").resolve()
    assert res_file["ok"] is True
    assert Path(res_file["path"]) == expected_path
    assert expected_path.is_file()
    saved = json.loads(expected_path.read_text(encoding="utf-8"))
    assert saved["metrics"]["JSHeapUsedSize"] == 2048000.0
    assert len(saved["entries"]["paint"]) == 2
    assert getattr(page2, "_webai_perf_trace", None) is None


@pytest.mark.asyncio
async def test_stop_perf_trace_validates_paths_before_teardown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Null bytes, directory targets, and traversal paths fail BEFORE trace teardown."""
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    export_root = (tmp_path / "exports").resolve()
    export_root.mkdir(parents=True)
    existing_dir = export_root / "existing_dir"
    existing_dir.mkdir()
    outside_dir = (tmp_path / "outside").resolve()
    outside_dir.mkdir(parents=True)

    cdp = FakeCDPSession()
    page = FakePerfPage(context=FakeBrowserContext(cdp_session=cdp))
    await perf_tracer.start_perf_trace(page)
    prior_state = page._webai_perf_trace

    invalid_candidates: List[Any] = [
        "",
        "   ",
        "bad\x00trace.json",
        ".",
        "..",
        existing_dir,
        "sub/",
        "../outside/escaped.json",
        str(outside_dir / "nested_escape" / "trace.json"),
    ]
    for bad_path in invalid_candidates:
        res = await perf_tracer.stop_perf_trace(
            page,
            output_path=bad_path,
            allowed_roots=[export_root],
        )
        assert res["ok"] is False
        assert isinstance(res["error"], str) and res["error"]

    # Trace teardown MUST NOT have run on validation failure
    assert page._webai_perf_trace is prior_state
    assert [m for m, _ in cdp.calls] == ["Performance.enable"]
    assert page.eval_calls == []
    assert not (outside_dir / "nested_escape").exists()


@pytest.mark.asyncio
async def test_stop_perf_trace_env_root_and_default_recordings_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """stop_perf_trace respects WEBAI_EXPORT_ROOT and falls back to <CLIENT_DIR>/recordings."""
    env_root = (tmp_path / "env_exports").resolve()
    outside = (tmp_path / "forbidden.json").resolve()
    monkeypatch.setenv("WEBAI_EXPORT_ROOT", str(env_root))

    page = FakePerfPage(context=FakeBrowserContext())
    await perf_tracer.start_perf_trace(page)

    rejected = await perf_tracer.stop_perf_trace(page, output_path=str(outside))
    assert rejected["ok"] is False
    assert isinstance(getattr(page, "_webai_perf_trace", None), dict)

    accepted = await perf_tracer.stop_perf_trace(page, output_path="env_trace.json")
    assert accepted["ok"] is True
    assert Path(accepted["path"]) == (env_root / "env_trace.json").resolve()
    assert Path(accepted["path"]).is_file()

    # Unset WEBAI_EXPORT_ROOT -> uses DEFAULT_EXPORT_DIR (<CLIENT_DIR>/recordings)
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    expected_client_recordings = (
        REPO_ROOT / "webai_playwright_python" / "recordings"
    ).resolve(strict=False)
    assert perf_tracer.DEFAULT_EXPORT_DIR == expected_client_recordings

    fake_recordings = (tmp_path / "recordings").resolve()
    monkeypatch.setattr(perf_tracer, "DEFAULT_EXPORT_DIR", fake_recordings)
    page2 = FakePerfPage(context=FakeBrowserContext())
    await perf_tracer.start_perf_trace(page2)
    default_res = await perf_tracer.stop_perf_trace(page2, output_path="default_trace.json")
    assert default_res["ok"] is True
    assert Path(default_res["path"]) == (fake_recordings / "default_trace.json").resolve()
    assert Path(default_res["path"]).is_file()


@pytest.mark.asyncio
async def test_stop_perf_trace_cleanup_on_cdp_failure_and_without_prior_start() -> None:
    """Performance.disable and trace clear still run if getMetrics fails; unstarted stop degrades cleanly."""
    cdp_err = FakeCDPSession(
        fail_methods={"Performance.getMetrics": PlaywrightError("Target crashed")}
    )
    page = FakePerfPage(context=FakeBrowserContext(cdp_session=cdp_err))
    await perf_tracer.start_perf_trace(page)

    res = await perf_tracer.stop_perf_trace(page)
    assert res["ok"] is True
    assert res["metrics"] == {}
    assert any("Performance.getMetrics" in w for w in res["warnings"])
    assert [m for m, _ in cdp_err.calls] == [
        "Performance.enable",
        "Performance.getMetrics",
        "Performance.disable",
    ]
    assert getattr(page, "_webai_perf_trace", None) is None

    # Stop without start
    page_unstarted = FakePerfPage(context=FakeBrowserContext(has_cdp=False))
    res_unstarted = await perf_tracer.stop_perf_trace(page_unstarted)
    assert res_unstarted["ok"] is True
    assert res_unstarted["duration_ms"] is None
    assert len(res_unstarted["entries"]["navigation"]) == 1
    assert len(res_unstarted["warnings"]) >= 1

    # None page
    res_none = await perf_tracer.stop_perf_trace(None)
    assert res_none["ok"] is False


# ---------------------------------------------------------------------------
# 4. analyze_perf_insights
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_analyze_perf_insights_good_vitals_and_cls_filtering() -> None:
    """analyze_perf_insights extracts Web Vitals, filters hadRecentInput CLS, and scores insights."""
    cdp = FakeCDPSession()
    page = FakePerfPage(context=FakeBrowserContext(cdp_session=cdp))

    res = await perf_tracer.analyze_perf_insights(page)
    assert res["ok"] is True
    assert res["warnings"] == []

    vitals = res["vitals"]
    assert vitals["ttfb_ms"] == 180.0
    assert vitals["fcp_ms"] == 260.0
    assert vitals["lcp_ms"] == 680.0
    # 0.03 + 0.02 = 0.05 (hadRecentInput=True 0.45 MUST be excluded)
    assert vitals["cls"] == pytest.approx(0.05, abs=1e-4)
    assert vitals["dom_content_loaded_ms"] == 450.0
    assert vitals["load_event_ms"] == 900.0

    assert res["cdp_metrics"]["JSHeapUsedSize"] == 2048000.0
    assert [m for m, _ in cdp.calls] == [
        "Performance.enable",
        "Performance.getMetrics",
        "Performance.disable",
    ]
    assert cdp.detached is True

    by_metric = {item["metric"]: item for item in res["insights"]}
    for key in ("ttfb_ms", "fcp_ms", "lcp_ms", "cls"):
        assert by_metric[key]["status"] == "good"
        assert isinstance(by_metric[key]["recommendation"], str) and by_metric[key]["recommendation"]


@pytest.mark.asyncio
async def test_analyze_perf_insights_poor_vitals_and_preserves_active_trace() -> None:
    """Poor/needs_improvement vitals emit actionable insights; active trace is not torn down."""
    poor_entries = {
        "supported": True,
        "navigation": [
            {
                "startTime": 0.0,
                "responseStart": 2200.0,  # poor (> 1800)
                "domContentLoadedEventEnd": 3500.0,
                "loadEventEnd": 6200.0,
            }
        ],
        "paint": [{"name": "first-contentful-paint", "startTime": 2400.0}],  # needs_improvement
        "largest_contentful_paint": [{"startTime": 4600.0, "size": 9000}],  # poor (> 4000)
        "layout_shift": [{"value": 0.32, "hadRecentInput": False}],  # poor (> 0.25)
    }
    cdp = FakeCDPSession()
    page = FakePerfPage(context=FakeBrowserContext(cdp_session=cdp), perf_entries=poor_entries)

    await perf_tracer.start_perf_trace(page)
    res = await perf_tracer.analyze_perf_insights(page)

    assert res["ok"] is True
    by_metric = {item["metric"]: item for item in res["insights"]}
    assert by_metric["ttfb_ms"]["status"] == "poor"
    assert by_metric["fcp_ms"]["status"] == "needs_improvement"
    assert by_metric["lcp_ms"]["status"] == "poor"
    assert by_metric["cls"]["status"] == "poor"

    # Active trace session must remain intact and NOT be disabled by analyze_perf_insights
    assert isinstance(getattr(page, "_webai_perf_trace", None), dict)
    assert [m for m, _ in cdp.calls] == ["Performance.enable", "Performance.getMetrics"]
    assert cdp.detached is False


@pytest.mark.asyncio
async def test_analyze_perf_insights_degrades_gracefully_on_mocks_and_errors() -> None:
    """analyze_perf_insights degrades cleanly without CDP, on eval failure, MagicMock, or None page."""
    bad = await perf_tracer.analyze_perf_insights(None)
    assert bad["ok"] is False

    # No CDP + evaluate failure
    broken_page = FakePerfPage(
        context=FakeBrowserContext(has_cdp=False),
        eval_error=RuntimeError("Execution context destroyed"),
    )
    res_broken = await perf_tracer.analyze_perf_insights(broken_page)
    assert res_broken["ok"] is True
    assert res_broken["cdp_metrics"] == {}
    assert all(v is None for v in res_broken["vitals"].values())
    assert len(res_broken["warnings"]) >= 2
    assert all(item["status"] == "unavailable" for item in res_broken["insights"])

    # Unconfigured MagicMock must NOT trigger privacy gate or await TypeError
    mock_page = MagicMock()
    res_mock = await perf_tracer.analyze_perf_insights(mock_page)
    assert res_mock["ok"] is True
    assert res_mock.get("privacy_blocked") is not True


# ---------------------------------------------------------------------------
# 5. Live Headless Chromium DOM Performance Check
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_live_headless_chromium_perf_trace_and_insights(tmp_path: Path) -> None:
    """Exercise start_perf_trace, analyze_perf_insights, and stop_perf_trace on live Chromium."""
    html = """
    <!doctype html>
    <html>
      <head><title>Perf Bench</title></head>
      <body style="margin:0;padding:24px;font-family:sans-serif;">
        <h1 style="font-size:48px;">Live Chromium Performance Test</h1>
        <div id="hero" style="width:320px;height:120px;background:#1976d2;color:#fff;padding:16px;">
          Primary Hero Block
        </div>
        <div id="sub" style="margin-top:12px;">Initial copy</div>
      </body>
    </html>
    """
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 800, "height": 600})

            started = await perf_tracer.start_perf_trace(page)
            assert started["ok"] is True
            assert started["started"] is True
            assert started["cdp_enabled"] is True
            assert started["warnings"] == []
            assert isinstance(getattr(page, "_webai_perf_trace", None), dict)

            await page.set_content(html)
            await page.wait_for_timeout(60)

            insights_res = await perf_tracer.analyze_perf_insights(page)
            assert insights_res["ok"] is True
            vitals = insights_res["vitals"]
            assert vitals["fcp_ms"] is not None and vitals["fcp_ms"] >= 0.0
            assert vitals["lcp_ms"] is not None and vitals["lcp_ms"] >= 0.0
            assert vitals["dom_content_loaded_ms"] is not None
            assert vitals["load_event_ms"] is not None
            assert vitals["cls"] is not None and vitals["cls"] >= 0.0
            assert "Documents" in insights_res["cdp_metrics"]
            assert "JSHeapUsedSize" in insights_res["cdp_metrics"]
            assert len(insights_res["insights"]) >= 4

            # Active trace should still be running after analyze_perf_insights
            assert isinstance(getattr(page, "_webai_perf_trace", None), dict)

            stopped = await perf_tracer.stop_perf_trace(
                page,
                output_path="live_chromium_perf.json",
                allowed_roots=[tmp_path],
            )
            assert stopped["ok"] is True
            assert stopped["duration_ms"] >= 0.0
            assert "JSHeapUsedSize" in stopped["metrics"]
            assert len(stopped["entries"]["paint"]) >= 1
            assert getattr(page, "_webai_perf_trace", None) is None

            artifact = Path(str(stopped["path"]))
            assert artifact.is_file()
            payload = json.loads(artifact.read_text(encoding="utf-8"))
            assert payload["metrics"]["JSHeapUsedSize"] == stopped["metrics"]["JSHeapUsedSize"]

            # Decision 45 on live Chromium page blocks immediately
            page._webai_private_task = True
            blocked = await perf_tracer.analyze_perf_insights(page)
            assert blocked == {
                "ok": False,
                "privacy_blocked": True,
                "error": PRIVACY_ERROR_MSG,
            }
        finally:
            await browser.close()
