"""
TDVC integration suite for Wave 1 Playwright MCP parity wiring:
- ``prompt_guardrails.NETWORK_CONTROL_ACTIONS`` / ``is_network_control_action`` /
  ``network_actions_enabled`` (Decision 46 fail-closed gate for WebSocket mocking)
- ``webai_playwright.ai._dispatch_command`` camelCase + snake_case dispatch for
  storage CRUD, assertions, emulation/WS mocking, mouse primitives, and visual overlays
- ``webai_playwright.ai.ai`` ``_webai_private_task`` scoping and ``finally:`` restoration
- ``local_webai_server_guided`` ``ALLOWED_ACTIONS``, ``exec_action`` Wave 1 handlers,
  Decision 45/46 server gates, and Guided Mode invariance.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
SERVER_ROOT = REPO_ROOT / "webai_local_server"
for _path in (str(CLIENT_ROOT), str(SERVER_ROOT / "webai_local_server")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

ai_mod = importlib.import_module("webai_playwright.ai")
from webai_playwright.ai import _dispatch_command, ai  # noqa: E402
from webai_playwright import visual_debug  # noqa: E402
from prompt_guardrails import (  # noqa: E402
    NETWORK_CONTROL_DISABLED_OBSERVATION,
    is_network_control_action,
    network_actions_enabled,
)
from webai_local_server import local_webai_server_guided as srv  # noqa: E402
from webai_local_server.local_webai_server_guided import (  # noqa: E402
    ALLOWED_ACTIONS,
    handle_client,
)


# ---------------------------------------------------------------------------
# Fake Playwright primitives for _dispatch_command and ai() tests
# ---------------------------------------------------------------------------


class FakeLocator:
    """Mock Playwright Locator supporting count, visibility, value, text, and bbox."""

    def __init__(
        self,
        *,
        visible: bool = True,
        count_val: int = 1,
        input_val: str = "hello",
        text_val: str = "hello",
        bbox: Optional[Dict[str, float]] = None,
    ) -> None:
        self._visible = visible
        self._count_val = count_val
        self._input_val = input_val
        self._text_val = text_val
        self._bbox = bbox or {"x": 10.0, "y": 20.0, "width": 100.0, "height": 30.0}

    @property
    def first(self) -> "FakeLocator":
        return self

    def nth(self, idx: int) -> "FakeLocator":
        return self

    async def count(self) -> int:
        return self._count_val

    async def is_visible(self) -> bool:
        return self._visible

    async def wait_for(self, *, state: str = "visible", timeout: int = 5000) -> None:
        if not self._visible:
            raise TimeoutError(f"Element not {state} within {timeout}ms")

    async def input_value(self, *, timeout: int = 5000) -> str:
        return self._input_val

    async def text_content(self, *, timeout: int = 5000) -> str:
        return self._text_val

    async def bounding_box(self, *, timeout: int = 5000) -> Optional[Dict[str, float]]:
        return dict(self._bbox)


class FakeCDPSession:
    """Mock Chromium CDP session capturing emulation commands."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, Dict[str, Any]]] = []

    async def send(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.calls.append((method, dict(params or {})))
        return {}


class FakeMouse:
    """Mock Playwright Mouse recording down/up/move operations."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, Tuple[Any, ...], Dict[str, Any]]] = []

    async def move(self, x: float, y: float, *, steps: Optional[int] = None) -> None:
        kwargs: Dict[str, Any] = {}
        if steps is not None:
            kwargs["steps"] = steps
        self.calls.append(("move", (x, y), kwargs))

    async def down(self, *, button: str = "left", click_count: int = 1) -> None:
        self.calls.append(("down", (), {"button": button, "click_count": click_count}))

    async def up(self, *, button: str = "left", click_count: int = 1) -> None:
        self.calls.append(("up", (), {"button": button, "click_count": click_count}))


class FakeWave1Context:
    """Mock BrowserContext implementing cookies, geolocation, offline, and CDP."""

    def __init__(self, initial_cookies: Optional[List[Dict[str, Any]]] = None) -> None:
        self.pages: List[Any] = []
        self._cookies: List[Dict[str, Any]] = [dict(c) for c in (initial_cookies or [])]
        self.geolocations: List[Dict[str, float]] = []
        self.offline_calls: List[bool] = []
        self.cdp_session = FakeCDPSession()

    async def cookies(self, urls: Optional[Any] = None) -> List[Dict[str, Any]]:
        if urls is None:
            return [dict(c) for c in self._cookies]
        url_list = [urls] if isinstance(urls, str) else list(urls)
        return [
            dict(c)
            for c in self._cookies
            if any(str(c.get("url") or "").startswith(u.rstrip("/")) for u in url_list)
        ]

    async def add_cookies(self, cookies: Sequence[Dict[str, Any]]) -> None:
        for item in cookies:
            self._cookies = [c for c in self._cookies if c.get("name") != item.get("name")]
            self._cookies.append(dict(item))

    async def clear_cookies(
        self,
        *,
        name: Optional[str] = None,
        domain: Optional[str] = None,
        path: Optional[str] = None,
    ) -> None:
        if name is None and domain is None and path is None:
            self._cookies.clear()
            return
        self._cookies = [
            c
            for c in self._cookies
            if not (
                (name is None or c.get("name") == name)
                and (domain is None or c.get("domain") == domain)
                and (path is None or c.get("path") == path)
            )
        ]

    async def set_geolocation(self, geo: Dict[str, float]) -> None:
        self.geolocations.append(dict(geo))

    async def set_offline(self, offline: bool) -> None:
        self.offline_calls.append(bool(offline))

    async def new_cdp_session(self, page: Any) -> FakeCDPSession:
        return self.cdp_session


class FakeWave1Page:
    """Mock Playwright Page covering storage, locators, emulation, WS routes, mouse, overlays."""

    def __init__(self, context: Optional[FakeWave1Context] = None) -> None:
        self.context = context or FakeWave1Context(
            initial_cookies=[{"name": "session_id", "value": "abc123", "url": "https://app.test"}]
        )
        self.url = "https://app.test/home"
        self.local_storage: Dict[str, str] = {"theme": "light"}
        self.session_storage: Dict[str, str] = {"step": "1"}
        self.viewports: List[Dict[str, int]] = []
        self.media_calls: List[Dict[str, Any]] = []
        self.ws_routes: List[Tuple[str, Any]] = []
        self.mouse = FakeMouse()
        self.overlays: List[Dict[str, Any]] = []
        self._locators: Dict[str, FakeLocator] = {
            "#submit": FakeLocator(input_val="go", text_val="Submit"),
            "role:button:Submit:False": FakeLocator(input_val="", text_val="Submit"),
            "text:Welcome:False": FakeLocator(text_val="Welcome"),
            ".item": FakeLocator(count_val=3),
            "#name-input": FakeLocator(input_val="Alice", text_val=""),
        }

    def locator(self, selector: str) -> FakeLocator:
        return self._locators.get(selector, FakeLocator(count_val=1))

    def get_by_role(self, role: str, name: Optional[str] = None, exact: bool = False) -> FakeLocator:
        key = f"role:{role}:{name}:{exact}"
        return self._locators.get(key, FakeLocator(count_val=1, text_val=name or role))

    def get_by_text(self, text: str, exact: bool = False) -> FakeLocator:
        key = f"text:{text}:{exact}"
        return self._locators.get(key, FakeLocator(count_val=1, text_val=text))

    def get_by_label(self, label: str, exact: bool = False) -> FakeLocator:
        return FakeLocator(count_val=1, input_val="Alice", text_val=label)

    def get_by_placeholder(self, placeholder: str, exact: bool = False) -> FakeLocator:
        return FakeLocator(count_val=1, input_val="Alice", text_val=placeholder)

    def get_by_test_id(self, test_id: str) -> FakeLocator:
        return FakeLocator(count_val=1, input_val="Alice", text_val=test_id)

    async def set_viewport_size(self, viewport: Dict[str, int]) -> None:
        self.viewports.append(dict(viewport))

    async def emulate_media(self, **kwargs: Any) -> None:
        self.media_calls.append(dict(kwargs))

    async def route_web_socket(self, pattern: str, handler: Any) -> None:
        self.ws_routes.append((pattern, handler))

    async def evaluate(self, expression: str, arg: Any = None) -> Any:
        # Handle visual_debug overlay injection & clearing
        if isinstance(arg, dict) and arg.get("attr") == visual_debug.DEBUG_OVERLAY_ATTR:
            overlays = arg.get("overlays") or []
            self.overlays.extend(overlays)
            return len(overlays)
        if isinstance(arg, str) and arg == visual_debug.DEBUG_OVERLAY_ATTR:
            removed = len(self.overlays)
            self.overlays.clear()
            return removed

        # Handle storage_crud expressions for localStorage / sessionStorage
        store: Optional[Dict[str, str]] = None
        if "window.localStorage" in expression:
            store = self.local_storage
        elif "window.sessionStorage" in expression:
            store = self.session_storage

        if store is not None:
            if ".getItem(" in expression and ".length" not in expression and "removeItem" not in expression:
                return store.get(str(arg))
            if ".setItem(" in expression:
                k, v = arg
                store[str(k)] = str(v)
                return True
            if ".length" in expression and ".key(" in expression:
                return dict(store)
            if ".removeItem(" in expression:
                existed = str(arg) in store
                store.pop(str(arg), None)
                return existed
            if ".clear(" in expression:
                count = len(store)
                store.clear()
                return count
        return None


# ---------------------------------------------------------------------------
# Part 1: prompt_guardrails Decision 46 tests
# ---------------------------------------------------------------------------


def test_is_network_control_action_matches_websocket_variants() -> None:
    """is_network_control_action recognizes camelCase and snake_case WS mocking."""
    assert is_network_control_action({"action": "mockWebSocketRoute"}) is True
    assert is_network_control_action({"action": "mock_websocket_route"}) is True
    assert is_network_control_action({"action": "mockNetworkRequest"}) is True
    assert is_network_control_action({"action": "getCookies"}) is False


def test_network_actions_enabled_default_off_and_explicit_false_wins_over_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """network_actions_enabled stays default OFF and explicit False beats env=true."""
    monkeypatch.delenv("WEBAI_ALLOW_NETWORK_MOCK", raising=False)
    assert network_actions_enabled() is False
    assert network_actions_enabled({}) is False

    monkeypatch.setenv("WEBAI_ALLOW_NETWORK_MOCK", "true")
    assert network_actions_enabled() is True
    assert network_actions_enabled({"allow_network_mock": False}) is False
    assert network_actions_enabled({"allow_network_mock": True}) is True


# ---------------------------------------------------------------------------
# Part 2: ai._dispatch_command camelCase & snake_case parity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cmd_name", "args"),
    [
        ("getCookies", {}),
        ("get_cookies", {}),
        ("setCookie", {"name": "prefs", "value": "dark", "url": "https://app.test"}),
        ("set_cookie", {"name": "prefs", "value": "light", "url": "https://app.test"}),
        ("deleteCookie", {"name": "prefs"}),
        ("delete_cookie", {"name": "session_id"}),
        ("clearCookies", {}),
        ("clear_cookies", {}),
        ("getLocalStorage", {"key": "theme"}),
        ("get_local_storage", {"key": "theme"}),
        ("setLocalStorage", {"key": "k1", "value": "v1"}),
        ("set_local_storage", {"key": "k2", "value": "v2"}),
        ("listLocalStorage", {}),
        ("list_local_storage", {}),
        ("removeLocalStorage", {"key": "theme"}),
        ("remove_local_storage", {"key": "theme"}),
        ("clearLocalStorage", {}),
        ("clear_local_storage", {}),
        ("getSessionStorage", {"key": "step"}),
        ("get_session_storage", {"key": "step"}),
        ("setSessionStorage", {"key": "s1", "value": "v1"}),
        ("set_session_storage", {"key": "s2", "value": "v2"}),
        ("listSessionStorage", {}),
        ("list_session_storage", {}),
        ("removeSessionStorage", {"key": "step"}),
        ("remove_session_storage", {"key": "step"}),
        ("clearSessionStorage", {}),
        ("clear_session_storage", {}),
        ("generateLocator", {"target": {"by": "role", "role": "button", "name": "Submit"}}),
        ("generate_locator", {"target": {"by": "role", "role": "button", "name": "Submit"}}),
        ("verifyElementVisible", {"target": {"by": "role", "role": "button", "name": "Submit"}}),
        ("verify_element_visible", {"target": {"by": "role", "role": "button", "name": "Submit"}}),
        ("verifyListVisible", {"target": ".item", "minItems": 2}),
        ("verify_list_visible", {"target": ".item", "min_items": 2}),
        ("verifyTextVisible", {"text": "Welcome"}),
        ("verify_text_visible", {"text": "Welcome"}),
        ("verifyValue", {"target": "#name-input", "expected": "Alice"}),
        ("verify_value", {"target": "#name-input", "expected": "Alice"}),
        ("resolveDevicePreset", {"name": "iPhone 13"}),
        ("resolve_device_preset", {"name": "iPhone 13"}),
        ("emulateEnvironment", {"colorScheme": "dark", "viewport": {"width": 800, "height": 600}}),
        ("emulate_environment", {"color_scheme": "light", "cpu_rate": 2}),
        ("mockWebSocketRoute", {"pattern": "**/ws", "mockResponses": ["hi"], "allowNetworkMock": True}),
        ("mock_websocket_route", {"pattern": "**/ws", "mock_responses": ["hi"], "allow_network_mock": True}),
        ("mouseDown", {"button": "left", "clickCount": 1}),
        ("mouse_down", {"button": "right", "click_count": 2}),
        ("mouseUp", {"button": "left", "clickCount": 1}),
        ("mouse_up", {"button": "right", "click_count": 2}),
        ("mouseMoveXy", {"x": 120, "y": 240, "steps": 3}),
        ("mouse_move_xy", {"x": 120, "y": 240, "steps": 3}),
        ("mouseDragXy", {"startX": 10, "startY": 20, "endX": 100, "endY": 200, "steps": 4}),
        ("mouse_drag_xy", {"start_x": 10, "start_y": 20, "end_x": 100, "end_y": 200, "steps": 4}),
        ("highlightElement", {"target": "#submit", "label": "Go", "color": "#00bcd4"}),
        ("highlight_element", {"target": "#submit", "label": "Go", "color": "#00bcd4"}),
        ("annotatePage", {"annotations": [{"target": "#submit", "label": "Btn"}]}),
        ("annotate_page", {"annotations": [{"x": 5, "y": 5, "width": 50, "height": 20, "label": "Box"}]}),
        ("clearAnnotations", {}),
        ("clear_annotations", {}),
    ],
)
def test_dispatch_command_wave1_aliases(cmd_name: str, args: Dict[str, Any]) -> None:
    """_dispatch_command handles both camelCase and snake_case for all Wave 1 actions."""
    page = FakeWave1Page()
    res = asyncio.run(_dispatch_command(page, {"name": cmd_name, "arguments": args}))
    assert isinstance(res, dict)
    assert res.get("ok") is True, f"{cmd_name} failed: {res}"


def test_dispatch_mock_websocket_route_decision46_fail_closed() -> None:
    """mockWebSocketRoute fails closed unless allowNetworkMock / allow_network_mock is True."""
    page = FakeWave1Page()

    omitted = asyncio.run(
        _dispatch_command(
            page,
            {"name": "mockWebSocketRoute", "arguments": {"pattern": "**/ws", "mockResponses": ["x"]}},
        )
    )
    assert omitted.get("ok") is False
    assert page.ws_routes == []

    explicit_false = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": "mock_websocket_route",
                "arguments": {"pattern": "**/ws", "allow_network_mock": False},
            },
        )
    )
    assert explicit_false.get("ok") is False
    assert page.ws_routes == []

    explicit_true = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": "mockWebSocketRoute",
                "arguments": {
                    "pattern": "**/ws",
                    "mockResponses": [{"msg": "ok"}],
                    "allowNetworkMock": True,
                },
            },
        )
    )
    assert explicit_true.get("ok") is True
    assert explicit_true.get("mode") == "mock"
    assert len(page.ws_routes) == 1
    assert page.ws_routes[0][0] == "**/ws"


# ---------------------------------------------------------------------------
# Part 3: ai() _webai_private_task lifecycle & finally restoration safeguard
# ---------------------------------------------------------------------------


def test_ai_private_task_sets_and_restores_page_attribute_safely(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    ai(..., options={'private_task': True}) sets _webai_private_task during the run
    (blocking storage reads and WS mocks with privacy_blocked=True) and restores/clears
    it in finally so reusing the same Page on a subsequent non-private run succeeds.
    """
    page = FakeWave1Page()
    monkeypatch.setattr(ai_mod, "TOKEN", "test-token")
    monkeypatch.delenv("WEBAI_RUN_ID", raising=False)

    sent_messages: List[Dict[str, Any]] = []

    async def fake_send_message(msg: Dict[str, Any]) -> None:
        sent_messages.append(msg)

    async def fake_get_snapshot(_page: Any) -> Dict[str, Any]:
        return {"dom": "", "screenshot": None, "pixelRatio": 1, "viewportWidth": 800, "viewportHeight": 600}

    monkeypatch.setattr(ai_mod, "send_message", fake_send_message)
    monkeypatch.setattr(ai_mod.pw, "get_snapshot", fake_get_snapshot)

    observed_during_private: Dict[str, Any] = {}

    async def listen_private(task_id: str, handler: Any) -> None:
        observed_during_private["page_flag"] = getattr(page, "_webai_private_task", None)
        observed_during_private["ctx_flag"] = getattr(page.context, "_webai_private_task", None)
        for idx, (cmd_name, cmd_args) in enumerate(
            [
                ("getCookies", {}),
                ("getLocalStorage", {"key": "theme"}),
                ("mockWebSocketRoute", {"pattern": "**/ws", "allowNetworkMock": True}),
            ]
        ):
            await handler(
                {
                    "type": "command-request",
                    "taskId": task_id,
                    "index": idx,
                    "name": cmd_name,
                    "arguments": cmd_args,
                }
            )
        await handler({"type": "task-complete", "taskId": task_id, "success": True})

    monkeypatch.setattr(ai_mod, "listen", listen_private)
    res1 = asyncio.run(ai("Check private page", page=page, options={"private_task": True}))
    assert res1.get("success") is True
    assert observed_during_private["page_flag"] is True
    assert observed_during_private["ctx_flag"] is True

    cmd_responses = [m for m in sent_messages if m.get("type") == "command-response"]
    assert len(cmd_responses) == 3
    for resp in cmd_responses:
        parsed = json.loads(resp["result"])
        assert parsed.get("ok") is False
        assert parsed.get("privacy_blocked") is True

    # Crucial safeguard: page & context must NOT remain stuck in private mode after ai() returns!
    assert not hasattr(page, "_webai_private_task")
    assert not hasattr(page.context, "_webai_private_task")

    # Second run reusing the same Page with options={} must succeed normally
    sent_messages.clear()

    async def listen_normal(task_id: str, handler: Any) -> None:
        for idx, (cmd_name, cmd_args) in enumerate(
            [
                ("getCookies", {}),
                ("getLocalStorage", {"key": "theme"}),
                ("mockWebSocketRoute", {"pattern": "**/ws", "allowNetworkMock": True}),
            ]
        ):
            await handler(
                {
                    "type": "command-request",
                    "taskId": task_id,
                    "index": idx,
                    "name": cmd_name,
                    "arguments": cmd_args,
                }
            )
        await handler({"type": "task-complete", "taskId": task_id, "success": True})

    monkeypatch.setattr(ai_mod, "listen", listen_normal)
    res2 = asyncio.run(ai("Check normal page", page=page, options={}))
    assert res2.get("success") is True
    normal_responses = [json.loads(m["result"]) for m in sent_messages if m.get("type") == "command-response"]
    assert len(normal_responses) == 3
    for parsed in normal_responses:
        assert parsed.get("ok") is True

    # Also verify restoration on exception AND restoration of pre-existing True state
    page._webai_private_task = True
    page.context._webai_private_task = True

    async def listen_raises(task_id: str, handler: Any) -> None:
        assert getattr(page, "_webai_private_task", None) is False
        raise RuntimeError("boom")

    monkeypatch.setattr(ai_mod, "listen", listen_raises)
    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(ai("Test failure cleanup", page=page, options={"private_task": False}))
    assert page._webai_private_task is True
    assert page.context._webai_private_task is True


# ---------------------------------------------------------------------------
# Part 4: Server handle_client & ALLOWED_ACTIONS integration tests
# ---------------------------------------------------------------------------


class Wave1MockWS:
    """Mock WebSocket speaking the local_webai_server_guided protocol for Wave 1 actions."""

    def __init__(self, start_msg: Dict[str, Any], state: Dict[str, Any]) -> None:
        self.path = "/?key=test"
        self._incoming: List[str] = [json.dumps(start_msg)]
        self.state = state
        self.sent_messages: List[Dict[str, Any]] = []
        self.command_requests: List[Dict[str, Any]] = []

    async def recv(self) -> str:
        if not self._incoming:
            raise RuntimeError("Wave1MockWS ran out of incoming messages")
        return self._incoming.pop(0)

    async def send(self, payload: str) -> None:
        msg = json.loads(payload)
        self.sent_messages.append(msg)
        if msg.get("type") != "command-request":
            return
        self.command_requests.append(msg)
        name = str(msg.get("name", ""))
        args = msg.get("arguments") or {}
        result = self._handle(name, args)
        self._incoming.append(
            json.dumps(
                {
                    "type": "command-response",
                    "taskId": msg.get("taskId"),
                    "index": msg.get("index"),
                    "result": json.dumps(result) if result is not None else "null",
                }
            )
        )

    def _handle(self, name: str, args: Dict[str, Any]) -> Any:
        s = self.state
        if name == "getCurrentUrl":
            return s["url"]
        if name == "getTitle":
            return s["title"]
        if name == "getInteractiveElements":
            return s["elements"]
        if name == "getAriaSnapshot":
            return s["aria_snapshot"]
        if name == "tabList":
            return {"active_index": 0, "count": 1, "tabs": []}
        if name == "navigate":
            s["url"] = str(args.get("url", s["url"]))
            s["navigate_count"] = int(s.get("navigate_count", 0)) + 1
            return True
        if name == "validatePage":
            return True
        if name == "clickWithFallback":
            s.setdefault("clicks", []).append("fallback")
            return True
        if name == "mockWebSocketRoute":
            s.setdefault("ws_mocks", []).append(dict(args))
            return {"ok": True, "pattern": args.get("pattern"), "mode": "mock"}
        if name == "getCookies":
            s.setdefault("storage_reads", []).append(("getCookies", args))
            return {"ok": True, "cookies": [{"name": "sid", "value": "v1"}], "count": 1}
        if name == "getLocalStorage":
            s.setdefault("storage_reads", []).append(("getLocalStorage", args))
            return {"ok": True, "key": args.get("key"), "value": "dark", "exists": True}
        if name == "listLocalStorage":
            s.setdefault("storage_reads", []).append(("listLocalStorage", args))
            return {"ok": True, "items": {"theme": "dark"}, "count": 1}
        if name == "getSessionStorage":
            s.setdefault("storage_reads", []).append(("getSessionStorage", args))
            return {"ok": True, "key": args.get("key"), "value": "1", "exists": True}
        if name == "listSessionStorage":
            s.setdefault("storage_reads", []).append(("listSessionStorage", args))
            return {"ok": True, "items": {"step": "1"}, "count": 1}
        if name in (
            "setCookie",
            "deleteCookie",
            "clearCookies",
            "setLocalStorage",
            "removeLocalStorage",
            "clearLocalStorage",
            "setSessionStorage",
            "removeSessionStorage",
            "clearSessionStorage",
        ):
            s.setdefault("storage_writes", []).append((name, args))
            return {"ok": True}
        if name == "generateLocator":
            return {"ok": True, "matched": "get_by_role('button', name='Submit')", "strategy": "role"}
        if name == "verifyElementVisible":
            return {"ok": True, "matched": True, "detail": "Element is visible."}
        if name == "verifyListVisible":
            return {"ok": True, "matched": 3, "detail": "Found 3 visible item(s)."}
        if name == "verifyTextVisible":
            return {"ok": True, "matched": args.get("text"), "detail": "Text is visible."}
        if name == "verifyValue":
            return {"ok": True, "matched": args.get("expected"), "detail": "Value matched."}
        if name == "resolveDevicePreset":
            return {"ok": True, "device": args.get("name"), "viewport": {"width": 390, "height": 844}}
        if name == "emulateEnvironment":
            return {"ok": True, "applied": {"color_scheme": "dark"}, "warnings": []}
        if name in ("mouseDown", "mouseUp", "mouseMoveXy", "mouseDragXy"):
            s.setdefault("mouse_ops", []).append((name, args))
            return {"ok": True}
        if name in ("highlightElement", "annotatePage", "clearAnnotations"):
            s.setdefault("visual_ops", []).append((name, args))
            return {"ok": True}
        return None


def _base_state() -> Dict[str, Any]:
    return {
        "url": "https://site.test/",
        "title": "Test Page",
        "elements": [{"tag": "button", "role": "button", "text": "Submit"}],
        "aria_snapshot": '- button "Submit"',
    }


def _make_llm_sequence(plans: List[str]) -> Tuple[Callable[..., Any], List[str]]:
    calls = {"idx": 0}
    prompts: List[str] = []

    async def _mock(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts.append(user)
        idx = calls["idx"]
        calls["idx"] += 1
        if idx >= len(plans):
            raise AssertionError(f"Unexpected LLM call #{idx + 1}")
        return plans[idx]

    return _mock, prompts


def _run_handle_client(
    ws: Wave1MockWS,
    plans: List[str],
    monkeypatch: pytest.MonkeyPatch,
) -> List[str]:
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    llm_mock, prompts = _make_llm_sequence(plans)
    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "10", "max_actions_per_round": "10", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=llm_mock):
        asyncio.run(handle_client(ws))
    return prompts


def test_allowed_actions_contains_wave1_and_excludes_unsafe_run_code() -> None:
    """ALLOWED_ACTIONS documents Wave 1 tools and excludes unsafe runCode actions."""
    expected_present = [
        "getCookies",
        "setCookie",
        "deleteCookie",
        "clearCookies",
        "getLocalStorage",
        "setLocalStorage",
        "listLocalStorage",
        "removeLocalStorage",
        "clearLocalStorage",
        "getSessionStorage",
        "setSessionStorage",
        "listSessionStorage",
        "removeSessionStorage",
        "clearSessionStorage",
        "generateLocator",
        "verifyElementVisible",
        "verifyListVisible",
        "verifyTextVisible",
        "verifyValue",
        "emulateEnvironment",
        "resolveDevicePreset",
        "mockWebSocketRoute",
        "mouseDown",
        "mouseUp",
        "mouseMoveXy",
        "mouseDragXy",
        "highlightElement",
        "annotatePage",
        "clearAnnotations",
    ]
    for name in expected_present:
        assert name in ALLOWED_ACTIONS, f"Missing {name} in ALLOWED_ACTIONS"

    assert "runCode" not in ALLOWED_ACTIONS
    assert "browser_run_code_unsafe" not in ALLOWED_ACTIONS


def test_server_network_gate_blocks_mock_websocket_route_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NetworkGate blocks mockWebSocketRoute when unset or explicitly False, even if action sets allow_network_mock=True."""
    monkeypatch.delenv("WEBAI_ALLOW_NETWORK_MOCK", raising=False)

    for opts in ({}, {"allow_network_mock": False}):
        state = _base_state()
        ws = Wave1MockWS(
            {
                "type": "task-start",
                "taskId": f"t-ws-block-{len(opts)}",
                "task": "Check page",
                "snapshot": {"screenshot": None},
                "options": opts,
            },
            state,
        )
        prompts = _run_handle_client(
            ws,
            [
                json.dumps(
                    [
                        {
                            "action": "mockWebSocketRoute",
                            "pattern": "**/ws",
                            "mock_responses": ["spoofed"],
                            "allow_network_mock": True,
                            "allowNetworkMock": True,
                        }
                    ]
                ),
                json.dumps([{"action": "done", "summary": "Continued without WS mocking."}]),
            ],
            monkeypatch,
        )
        completes = [m for m in ws.sent_messages if m.get("type") == "task-complete"]
        assert len(completes) == 1
        assert completes[0]["success"] is True
        assert state.get("ws_mocks") is None
        assert not any(req.get("name") == "mockWebSocketRoute" for req in ws.command_requests)
        assert NETWORK_CONTROL_DISABLED_OBSERVATION in prompts[1]


def test_server_network_gate_allows_mock_websocket_route_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NetworkGate forwards mockWebSocketRoute with allowNetworkMock=True when options enable it."""
    monkeypatch.delenv("WEBAI_ALLOW_NETWORK_MOCK", raising=False)
    state = _base_state()
    ws = Wave1MockWS(
        {
            "type": "task-start",
            "taskId": "t-ws-allow",
            "task": "Mock WS feed",
            "snapshot": {"screenshot": None},
            "options": {"allow_network_mock": True},
        },
        state,
    )
    prompts = _run_handle_client(
        ws,
        [
            json.dumps(
                [
                    {
                        "action": "mockWebSocketRoute",
                        "pattern": "**/stream",
                        "mock_responses": ['{"tick": 1}'],
                        "abort": False,
                        "close_code": 1000,
                    }
                ]
            ),
            json.dumps([{"action": "done", "summary": "WS mock registered."}]),
        ],
        monkeypatch,
    )
    completes = [m for m in ws.sent_messages if m.get("type") == "task-complete"]
    assert len(completes) == 1
    assert completes[0]["success"] is True
    assert len(state.get("ws_mocks", [])) == 1
    forwarded = state["ws_mocks"][0]
    assert forwarded["pattern"] == "**/stream"
    assert forwarded["allowNetworkMock"] is True
    assert forwarded["mock_responses"] == ['{"tick": 1}']
    assert forwarded["abort"] is False
    assert forwarded["close_code"] == 1000
    assert "mockWebSocketRoute" in prompts[1]


def test_server_private_task_blocks_storage_reads_without_sending_to_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Server private_task=True blocks storage reads cleanly without sending commands to client."""
    state = _base_state()
    ws = Wave1MockWS(
        {
            "type": "task-start",
            "taskId": "t-priv-storage",
            "task": "Check session",
            "snapshot": {"screenshot": None},
            "options": {"private_task": True},
        },
        state,
    )
    prompts = _run_handle_client(
        ws,
        [
            json.dumps(
                [
                    {"action": "getCookies"},
                    {"action": "getLocalStorage", "key": "token"},
                    {"action": "listLocalStorage"},
                    {"action": "getSessionStorage", "key": "step"},
                    {"action": "listSessionStorage"},
                ]
            ),
            json.dumps([{"action": "done", "summary": "Skipped private storage reads."}]),
        ],
        monkeypatch,
    )
    completes = [m for m in ws.sent_messages if m.get("type") == "task-complete"]
    assert len(completes) == 1
    assert completes[0]["success"] is True
    assert state.get("storage_reads") is None
    blocked_cmds = {
        "getCookies",
        "getLocalStorage",
        "listLocalStorage",
        "getSessionStorage",
        "listSessionStorage",
    }
    assert not any(req.get("name") in blocked_cmds for req in ws.command_requests)
    assert "Decision 45" in prompts[1]


def test_server_exec_action_dispatches_assertions_emulation_mouse_visual_and_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Freeform exec_action dispatches all Wave 1 non-private tools and feeds observations to LLM."""
    state = _base_state()
    ws = Wave1MockWS(
        {
            "type": "task-start",
            "taskId": "t-wave1-all",
            "task": "Run checks and debug visuals",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        state,
    )
    prompts = _run_handle_client(
        ws,
        [
            json.dumps(
                [
                    {"action": "getCookies"},
                    {"action": "setCookie", "name": "c1", "value": "v1", "url": "https://site.test"},
                    {"action": "setLocalStorage", "key": "theme", "value": "dark"},
                    {"action": "getLocalStorage", "key": "theme"},
                    {"action": "generateLocator", "target": {"by": "role", "role": "button", "name": "Submit"}},
                    {"action": "verifyElementVisible", "target": {"by": "role", "role": "button", "name": "Submit"}},
                    {"action": "verifyListVisible", "target": ".item", "min_items": 2},
                    {"action": "verifyTextVisible", "text": "Welcome"},
                    {"action": "verifyValue", "target": "#name-input", "expected": "Alice"},
                    {"action": "resolveDevicePreset", "name": "iPhone 13"},
                ]
            ),
            json.dumps(
                [
                    {"action": "emulateEnvironment", "color_scheme": "dark"},
                    {"action": "mouseMoveXy", "x": 20, "y": 30},
                    {"action": "mouseDown", "button": "left"},
                    {"action": "mouseUp", "button": "left"},
                    {"action": "mouseDragXy", "start_x": 10, "start_y": 10, "end_x": 50, "end_y": 60},
                    {"action": "highlightElement", "target": "#submit", "label": "Btn"},
                    {"action": "annotatePage", "annotations": [{"x": 1, "y": 2, "width": 10, "height": 10}]},
                    {"action": "clearAnnotations"},
                    {"action": "done", "summary": "All Wave 1 checks completed."},
                ]
            ),
        ],
        monkeypatch,
    )
    completes = [m for m in ws.sent_messages if m.get("type") == "task-complete"]
    assert len(completes) == 1
    assert completes[0]["success"] is True

    cmd_names = [req.get("name") for req in ws.command_requests]
    for expected_cmd in (
        "getCookies",
        "setCookie",
        "setLocalStorage",
        "getLocalStorage",
        "generateLocator",
        "verifyElementVisible",
        "verifyListVisible",
        "verifyTextVisible",
        "verifyValue",
        "resolveDevicePreset",
        "emulateEnvironment",
        "mouseMoveXy",
        "mouseDown",
        "mouseUp",
        "mouseDragXy",
        "highlightElement",
        "annotatePage",
        "clearAnnotations",
    ):
        assert expected_cmd in cmd_names

    assert "generateLocator" in prompts[1]
    assert "verifyValue" in prompts[1]


def test_guided_mode_invariance_with_recorded_steps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guided mode with recorded_steps runs deterministically without calling the LLM."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    state = _base_state()
    recorded_steps = [
        {"action": "open", "url": "https://site.test/", "name": None, "value": None, "key": None, "locators": None},
        {
            "action": "click",
            "url": "https://site.test/",
            "name": "Submit",
            "value": None,
            "key": None,
            "locators": [{"type": "role", "role": "button", "name": "Submit"}],
        },
    ]
    ws = Wave1MockWS(
        {
            "type": "task-start",
            "taskId": "t-guided-invariant",
            "task": "Open https://site.test/ and click Submit",
            "snapshot": {"screenshot": None},
            "options": {"recorded_steps": recorded_steps},
        },
        state,
    )
    llm_mock, prompts = _make_llm_sequence([])

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "6", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=llm_mock):
        asyncio.run(handle_client(ws))

    completes = [m for m in ws.sent_messages if m.get("type") == "task-complete"]
    assert len(completes) == 1
    assert completes[0]["success"] is True
    assert prompts == []
    assert state.get("navigate_count") == 1
    assert state.get("clicks") == ["fallback"]
