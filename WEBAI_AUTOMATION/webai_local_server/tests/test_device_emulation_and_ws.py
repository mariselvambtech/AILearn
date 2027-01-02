"""
TDVC test suite for device/environment emulation and gated WebSocket route
mocking (``webai_playwright.device_emulation``).

Covers:
1. ``resolve_browser_engine`` (chromium/firefox/webkit/msedge, defaults, errors)
2. ``resolve_device_preset`` (built-in JSON & ``playwright_obj.devices``, case-insensitive)
3. ``emulate_environment`` (validation, device overrides, CDP calls, non-Chromium fallback)
4. ``mock_websocket_route`` (Decision 46 default-OFF gate, Decision 45 fail-closed
   privacy gate, MagicMock safety, active ``route_web_socket`` registration)
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import device_emulation  # noqa: E402


class FakeCDPSession:
    """Minimal mocked CDP session recording send() calls and detach()."""

    def __init__(self, fail_methods: Optional[Dict[str, Exception]] = None) -> None:
        self.calls: List[Tuple[str, Dict[str, Any]]] = []
        self.detached: bool = False
        self.fail_methods: Dict[str, Exception] = dict(fail_methods or {})

    async def send(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Record a CDP method call or raise a configured error."""
        if method in self.fail_methods:
            raise self.fail_methods[method]
        self.calls.append((method, dict(params or {})))
        return {}

    async def detach(self) -> None:
        """Record detach invocation."""
        self.detached = True


class FakeBrowserContext:
    """Minimal mocked Playwright BrowserContext for emulation tests."""

    def __init__(
        self,
        *,
        cdp_session: Optional[FakeCDPSession] = None,
        cdp_error: Optional[Exception] = None,
        has_cdp: bool = True,
        has_geolocation: bool = True,
        has_set_offline: bool = True,
    ) -> None:
        self._cdp_session = cdp_session or FakeCDPSession()
        self._cdp_error = cdp_error
        self.cdp_requests: List[Any] = []
        self.geolocations: List[Dict[str, float]] = []
        self.offline_states: List[bool] = []
        if has_cdp:
            self.new_cdp_session = self._new_cdp_session  # type: ignore[method-assign]
        if has_geolocation:
            self.set_geolocation = self._set_geolocation  # type: ignore[method-assign]
        if has_set_offline:
            self.set_offline = self._set_offline  # type: ignore[method-assign]

    async def _new_cdp_session(self, page: Any) -> FakeCDPSession:
        self.cdp_requests.append(page)
        if self._cdp_error is not None:
            raise self._cdp_error
        return self._cdp_session

    async def _set_geolocation(self, geo: Dict[str, float]) -> None:
        self.geolocations.append(dict(geo))

    async def _set_offline(self, offline: bool) -> None:
        self.offline_states.append(bool(offline))


class FakeEmulationPage:
    """Minimal mocked Playwright Page for viewport, media, CDP, and WebSocket routing."""

    def __init__(
        self,
        context: Optional[FakeBrowserContext] = None,
        *,
        has_route_web_socket: bool = True,
        private_flag: Optional[bool] = None,
        telemetry_private: Optional[bool] = None,
    ) -> None:
        self.context = context
        self.viewports: List[Dict[str, int]] = []
        self.media_calls: List[Dict[str, Any]] = []
        self.ws_routes: List[Tuple[str, Any]] = []
        if private_flag is not None:
            self._webai_private_task = private_flag
        if telemetry_private is not None:
            telemetry = MagicMock()
            telemetry.private_task = telemetry_private
            self._webai_telemetry = telemetry
        if has_route_web_socket:
            self.route_web_socket = self._route_web_socket  # type: ignore[method-assign]

    async def set_viewport_size(self, viewport: Dict[str, int]) -> None:
        """Record viewport updates."""
        self.viewports.append(dict(viewport))

    async def emulate_media(self, **kwargs: Any) -> None:
        """Record media emulation updates."""
        self.media_calls.append(dict(kwargs))

    async def _route_web_socket(self, pattern: str, handler: Any) -> None:
        self.ws_routes.append((pattern, handler))


class FakeWebSocketRoute:
    """Minimal mocked Playwright WebSocketRoute recording send/close/connect_to_server."""

    def __init__(self, url: str = "wss://example.test/ws") -> None:
        self.url = url
        self.sent: List[Any] = []
        self.closed_with: Optional[Dict[str, Any]] = None
        self.connected_to_server: bool = False

    def send(self, message: Any) -> None:
        """Record outbound mocked WebSocket frame."""
        self.sent.append(message)

    async def close(self, *, code: Optional[int] = None, reason: Optional[str] = None) -> None:
        """Record WebSocket close parameters."""
        self.closed_with = {"code": code, "reason": reason}

    def connect_to_server(self) -> "FakeWebSocketRoute":
        """Record passthrough server connection."""
        self.connected_to_server = True
        return self


# ---------------------------------------------------------------------------
# 1. resolve_browser_engine
# ---------------------------------------------------------------------------


def test_resolve_browser_engine_defaults_and_supported_engines() -> None:
    """resolve_browser_engine handles default, case-insensitive, and msedge channel mapping."""
    assert device_emulation.resolve_browser_engine() == {
        "ok": True,
        "engine": "chromium",
        "playwright_attr": "chromium",
        "launch_kwargs": {},
    }
    assert device_emulation.resolve_browser_engine(None)["engine"] == "chromium"
    assert device_emulation.resolve_browser_engine("")["engine"] == "chromium"
    assert device_emulation.resolve_browser_engine("   ")["engine"] == "chromium"

    assert device_emulation.resolve_browser_engine("Chromium") == {
        "ok": True,
        "engine": "chromium",
        "playwright_attr": "chromium",
        "launch_kwargs": {},
    }
    assert device_emulation.resolve_browser_engine("FIREFOX") == {
        "ok": True,
        "engine": "firefox",
        "playwright_attr": "firefox",
        "launch_kwargs": {},
    }
    assert device_emulation.resolve_browser_engine("WebKit") == {
        "ok": True,
        "engine": "webkit",
        "playwright_attr": "webkit",
        "launch_kwargs": {},
    }
    assert device_emulation.resolve_browser_engine("MsEdge") == {
        "ok": True,
        "engine": "msedge",
        "playwright_attr": "chromium",
        "launch_kwargs": {"channel": "msedge"},
    }


@pytest.mark.parametrize("bad_engine", ["safari", "chrome", "opera", 123, True, ["chromium"]])
def test_resolve_browser_engine_rejects_invalid_or_non_string(bad_engine: Any) -> None:
    """Unknown engines and non-string inputs raise ValueError."""
    with pytest.raises(ValueError):
        device_emulation.resolve_browser_engine(bad_engine)


# ---------------------------------------------------------------------------
# 2. resolve_device_preset
# ---------------------------------------------------------------------------


def test_resolve_device_preset_builtin_iphone_15_exact_and_case_insensitive() -> None:
    """Built-in deviceDescriptorsSource.json resolves 'iPhone 15' and case-insensitive variants."""
    exact = device_emulation.resolve_device_preset("iPhone 15")
    assert exact["ok"] is True
    assert exact["device"] == "iPhone 15"
    assert isinstance(exact["viewport"], dict)
    assert exact["viewport"]["width"] > 0 and exact["viewport"]["height"] > 0
    assert isinstance(exact["userAgent"], str) and "iPhone" in exact["userAgent"]
    assert exact["deviceScaleFactor"] >= 1
    assert exact["isMobile"] is True
    assert exact["hasTouch"] is True

    lower = device_emulation.resolve_device_preset("  iphone 15  ")
    assert lower["ok"] is True
    assert lower["device"] == "iPhone 15"
    assert lower["viewport"] == exact["viewport"]
    assert lower["userAgent"] == exact["userAgent"]


def test_resolve_device_preset_uses_playwright_obj_snake_case_devices() -> None:
    """playwright_obj.devices snake_case descriptors map consistently to camelCase output."""
    fake_pw = MagicMock()
    fake_pw.devices = {
        "Pixel Mock": {
            "viewport": {"width": 412, "height": 915},
            "user_agent": "MockPixelUA/1.0",
            "device_scale_factor": 2.5,
            "is_mobile": True,
            "has_touch": False,
        }
    }
    res = device_emulation.resolve_device_preset("pixel mock", playwright_obj=fake_pw)
    assert res == {
        "ok": True,
        "device": "Pixel Mock",
        "viewport": {"width": 412, "height": 915},
        "userAgent": "MockPixelUA/1.0",
        "deviceScaleFactor": 2.5,
        "isMobile": True,
        "hasTouch": False,
    }


def test_resolve_device_preset_unknown_or_empty_returns_error() -> None:
    """Unknown or blank device names return ok=False with an error message."""
    unknown = device_emulation.resolve_device_preset("NonExistent Device 9000")
    assert unknown["ok"] is False
    assert unknown.get("error")

    for bad_name in ("", "   ", None, 42):
        bad = device_emulation.resolve_device_preset(bad_name)  # type: ignore[arg-type]
        assert bad["ok"] is False
        assert bad.get("error")


# ---------------------------------------------------------------------------
# 3. emulate_environment
# ---------------------------------------------------------------------------


def test_emulate_environment_validates_inputs_without_mutating_page() -> None:
    """Invalid cpu_rate, network_preset, color_scheme, geolocation, viewport, or device fail cleanly."""
    ctx = FakeBrowserContext()
    page = FakeEmulationPage(ctx)

    invalid_cases: List[Dict[str, Any]] = [
        {"cpu_rate": True},
        {"cpu_rate": False},
        {"cpu_rate": 0.5},
        {"cpu_rate": 0},
        {"cpu_rate": float("nan")},
        {"cpu_rate": "2"},
        {"network_preset": "5g"},
        {"network_preset": ""},
        {"color_scheme": "sepia"},
        {"geolocation": {"latitude": 91.0, "longitude": 0.0}},
        {"geolocation": {"latitude": 0.0, "longitude": -181.0}},
        {"geolocation": {"latitude": True, "longitude": 10.0}},
        {"geolocation": {"latitude": 10.0}},
        {"viewport": {"width": 0, "height": 720}},
        {"viewport": {"width": 1280, "height": False}},
        {"viewport": {"width": 1280.5, "height": 720}},
        {"device": "Unknown Phone Model X"},
    ]

    for kwargs in invalid_cases:
        res = asyncio.run(device_emulation.emulate_environment(page, **kwargs))
        assert res["ok"] is False, f"Expected ok=False for {kwargs}, got {res}"
        assert res.get("error")

    assert asyncio.run(device_emulation.emulate_environment(None))["ok"] is False
    assert page.viewports == []
    assert page.media_calls == []
    assert ctx.geolocations == []
    assert ctx.cdp_requests == []


def test_emulate_environment_applies_full_chromium_emulation() -> None:
    """Applies viewport, media, geolocation, and CDP CPU/network/UA emulation cleanly."""
    cdp = FakeCDPSession()
    ctx = FakeBrowserContext(cdp_session=cdp)
    page = FakeEmulationPage(ctx)

    res = asyncio.run(
        device_emulation.emulate_environment(
            page,
            cpu_rate=4.0,
            network_preset="Slow 4G",
            color_scheme="dark",
            geolocation={"latitude": 37.7749, "longitude": -122.4194},
            user_agent="WebAI-TestUA/2.0",
            viewport={"width": 1280, "height": 800},
        )
    )

    assert res["ok"] is True
    assert res["warnings"] == []
    assert page.viewports == [{"width": 1280, "height": 800}]
    assert page.media_calls == [{"color_scheme": "dark"}]
    assert ctx.geolocations == [{"latitude": 37.7749, "longitude": -122.4194}]
    assert ctx.cdp_requests == [page]
    assert cdp.detached is False

    methods = {m: p for m, p in cdp.calls}
    assert methods["Emulation.setCPUThrottlingRate"] == {"rate": 4.0}
    assert methods["Emulation.setUserAgentOverride"] == {"userAgent": "WebAI-TestUA/2.0"}
    net_params = methods["Network.emulateNetworkConditions"]
    assert net_params["offline"] is False
    assert net_params["latency"] > 0
    assert net_params["downloadThroughput"] > 0
    assert net_params["uploadThroughput"] > 0
    assert res["applied"]["network_preset"] == "slow_4g"


def test_emulate_environment_network_presets_and_normalization() -> None:
    """All supported network presets normalize hyphens/spaces and map to valid CDP conditions."""
    throughputs: Dict[str, float] = {}
    for raw_preset, canonical in [
        ("slow_3g", "slow_3g"),
        ("fast-3g", "fast_3g"),
        ("slow-4g", "slow_4g"),
        ("OFFLINE", "offline"),
        ("online", "online"),
    ]:
        cdp = FakeCDPSession()
        ctx = FakeBrowserContext(cdp_session=cdp)
        page = FakeEmulationPage(ctx)
        res = asyncio.run(
            device_emulation.emulate_environment(
                page,
                network_preset=raw_preset,
                cdp_session_factory=lambda _p, sess=cdp: sess,
            )
        )
        assert res["ok"] is True
        assert res["applied"]["network_preset"] == canonical
        assert len(cdp.calls) == 1
        method, params = cdp.calls[0]
        assert method == "Network.emulateNetworkConditions"
        if canonical == "offline":
            assert params["offline"] is True
            assert params["downloadThroughput"] == 0
        elif canonical == "online":
            assert params["offline"] is False
            assert params["downloadThroughput"] == -1
            assert params["uploadThroughput"] == -1
        else:
            assert params["offline"] is False
            assert params["downloadThroughput"] > 0
            throughputs[canonical] = params["downloadThroughput"]

    assert throughputs["slow_3g"] < throughputs["fast_3g"] < throughputs["slow_4g"]


def test_emulate_environment_device_preset_and_explicit_overrides() -> None:
    """Device preset fills viewport & userAgent unless explicitly overridden."""
    cdp1 = FakeCDPSession()
    ctx1 = FakeBrowserContext(cdp_session=cdp1)
    page1 = FakeEmulationPage(ctx1)
    res1 = asyncio.run(device_emulation.emulate_environment(page1, device="iPhone 15"))
    assert res1["ok"] is True
    assert res1["applied"]["device"] == "iPhone 15"
    assert page1.viewports == [{"width": 393, "height": 659}]
    assert any(
        m == "Emulation.setUserAgentOverride" and "iPhone" in p["userAgent"]
        for m, p in cdp1.calls
    )

    cdp2 = FakeCDPSession()
    ctx2 = FakeBrowserContext(cdp_session=cdp2)
    page2 = FakeEmulationPage(ctx2)
    res2 = asyncio.run(
        device_emulation.emulate_environment(
            page2,
            device="iphone 15",
            viewport={"width": 600, "height": 900},
            user_agent="ExplicitUA/9.9",
        )
    )
    assert res2["ok"] is True
    assert page2.viewports == [{"width": 600, "height": 900}]
    assert ("Emulation.setUserAgentOverride", {"userAgent": "ExplicitUA/9.9"}) in cdp2.calls


def test_emulate_environment_non_chromium_degrades_gracefully_with_warnings() -> None:
    """When new_cdp_session is unsupported/missing, non-CDP features succeed and warnings are recorded."""
    ctx_err = FakeBrowserContext(cdp_error=RuntimeError("CDP sessions are only supported on Chromium"))
    page_err = FakeEmulationPage(ctx_err)
    res = asyncio.run(
        device_emulation.emulate_environment(
            page_err,
            cpu_rate=2.0,
            network_preset="offline",
            color_scheme="light",
            viewport={"width": 1024, "height": 768},
            user_agent="FirefoxUA/1.0",
        )
    )
    assert res["ok"] is True
    assert len(res["warnings"]) >= 1
    assert page_err.viewports == [{"width": 1024, "height": 768}]
    assert page_err.media_calls == [{"color_scheme": "light"}]
    assert ctx_err.offline_states == [True]
    assert res["applied"]["network_preset"] == "offline"
    assert "cpu_rate" not in res["applied"]

    ctx_no_cdp = FakeBrowserContext(has_cdp=False)
    page_no_cdp = FakeEmulationPage(ctx_no_cdp)
    res_3g = asyncio.run(
        device_emulation.emulate_environment(
            page_no_cdp,
            network_preset="slow_3g",
            geolocation={"latitude": 51.5, "longitude": -0.12},
        )
    )
    assert res_3g["ok"] is True
    assert len(res_3g["warnings"]) >= 1
    assert ctx_no_cdp.geolocations == [{"latitude": 51.5, "longitude": -0.12}]
    assert "network_preset" not in res_3g["applied"]


# ---------------------------------------------------------------------------
# 4. mock_websocket_route
# ---------------------------------------------------------------------------


def test_mock_websocket_route_decision_46_gate_default_off() -> None:
    """Decision 46: allow_network_mock=False fails closed without calling route_web_socket."""
    page = FakeEmulationPage()
    res = asyncio.run(
        device_emulation.mock_websocket_route(
            page,
            "**/ws",
            mock_responses=["hello"],
        )
    )
    assert res == {
        "ok": False,
        "error": "WebSocket mocking is disabled (allow_network_mock=False).",
    }
    assert page.ws_routes == []


def test_mock_websocket_route_decision_45_privacy_gate_fails_closed() -> None:
    """Decision 45: private_task param, page flag, or telemetry flag all fail closed."""
    page_param = FakeEmulationPage()
    r1 = asyncio.run(
        device_emulation.mock_websocket_route(
            page_param,
            "**/ws",
            mock_responses=["secret"],
            allow_network_mock=True,
            private_task=True,
        )
    )
    assert r1["ok"] is False
    assert r1["privacy_blocked"] is True
    assert "Decision 45" in r1["error"]
    assert page_param.ws_routes == []

    page_flag = FakeEmulationPage(private_flag=True)
    r2 = asyncio.run(
        device_emulation.mock_websocket_route(
            page_flag,
            "**/ws",
            mock_responses=["secret"],
            allow_network_mock=True,
        )
    )
    assert r2["ok"] is False and r2["privacy_blocked"] is True
    assert page_flag.ws_routes == []

    page_tel = FakeEmulationPage(telemetry_private=True)
    r3 = asyncio.run(
        device_emulation.mock_websocket_route(
            page_tel,
            "**/ws",
            mock_responses=["secret"],
            allow_network_mock=True,
        )
    )
    assert r3["ok"] is False and r3["privacy_blocked"] is True
    assert page_tel.ws_routes == []


def test_mock_websocket_route_magicmock_page_not_falsely_private() -> None:
    """A MagicMock page without explicit private_task=True is not falsely blocked."""
    mock_page = MagicMock()
    registered: List[Tuple[str, Any]] = []

    async def fake_route_ws(pattern: str, handler: Any) -> None:
        registered.append((pattern, handler))

    mock_page.route_web_socket = fake_route_ws
    res = asyncio.run(
        device_emulation.mock_websocket_route(
            mock_page,
            "**/echo",
            mock_responses=["pong"],
            allow_network_mock=True,
        )
    )
    assert res["ok"] is True
    assert len(registered) == 1


def test_mock_websocket_route_registers_mock_abort_close_and_passthrough() -> None:
    """Active route_web_socket registration sends mock_responses, closes on abort/close_code, or connects."""
    # Mock responses (str + dict serialized to JSON)
    page_mock = FakeEmulationPage()
    res_mock = asyncio.run(
        device_emulation.mock_websocket_route(
            page_mock,
            "**/chat",
            mock_responses=["welcome", {"event": "ready"}],
            allow_network_mock=True,
        )
    )
    assert res_mock["ok"] is True
    assert res_mock["pattern"] == "**/chat"
    assert res_mock["mode"] == "mock"
    assert len(page_mock.ws_routes) == 1

    ws_mock = FakeWebSocketRoute()
    _, handler_mock = page_mock.ws_routes[0]
    asyncio.run(handler_mock(ws_mock))
    assert ws_mock.sent[0] == "welcome"
    assert json.loads(ws_mock.sent[1]) == {"event": "ready"}
    assert ws_mock.closed_with is None

    # Abort mode
    page_abort = FakeEmulationPage()
    res_abort = asyncio.run(
        device_emulation.mock_websocket_route(
            page_abort,
            "**/blocked",
            abort=True,
            allow_network_mock=True,
        )
    )
    assert res_abort["ok"] is True
    assert res_abort["mode"] == "abort"
    ws_abort = FakeWebSocketRoute()
    asyncio.run(page_abort.ws_routes[0][1](ws_abort))
    assert ws_abort.closed_with is not None
    assert ws_abort.closed_with["code"] is not None

    # Explicit close_code mode
    page_close = FakeEmulationPage()
    res_close = asyncio.run(
        device_emulation.mock_websocket_route(
            page_close,
            "**/gone",
            close_code=4001,
            allow_network_mock=True,
        )
    )
    assert res_close["ok"] is True
    assert res_close["mode"] == "close"
    ws_close = FakeWebSocketRoute()
    asyncio.run(page_close.ws_routes[0][1](ws_close))
    assert ws_close.closed_with == {"code": 4001, "reason": None}

    # Passthrough mode
    page_pass = FakeEmulationPage()
    res_pass = asyncio.run(
        device_emulation.mock_websocket_route(
            page_pass,
            "**/live",
            allow_network_mock=True,
        )
    )
    assert res_pass["ok"] is True
    assert res_pass["mode"] == "passthrough"
    ws_pass = FakeWebSocketRoute()
    asyncio.run(page_pass.ws_routes[0][1](ws_pass))
    assert ws_pass.connected_to_server is True


def test_mock_websocket_route_validation_and_missing_capability() -> None:
    """Rejects empty/non-string patterns, bad close_code, and pages lacking route_web_socket."""
    page = FakeEmulationPage()
    assert asyncio.run(
        device_emulation.mock_websocket_route(page, "", allow_network_mock=True)
    )["ok"] is False
    assert asyncio.run(
        device_emulation.mock_websocket_route(page, "   ", allow_network_mock=True)
    )["ok"] is False
    assert asyncio.run(
        device_emulation.mock_websocket_route(
            page, "**/ws", close_code=999, allow_network_mock=True
        )
    )["ok"] is False
    assert asyncio.run(
        device_emulation.mock_websocket_route(
            page, "**/ws", mock_responses="not-a-list", allow_network_mock=True
        )
    )["ok"] is False

    page_no_ws = FakeEmulationPage(has_route_web_socket=False)
    no_ws_res = asyncio.run(
        device_emulation.mock_websocket_route(
            page_no_ws, "**/ws", mock_responses=["hi"], allow_network_mock=True
        )
    )
    assert no_ws_res["ok"] is False
    assert no_ws_res.get("error")
