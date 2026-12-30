"""
TDVC suite for the Decision 46 Integrator pass: client-side ``ai._dispatch_command``
wiring for Playwright-MCP-parity network actions plus the server-side
``prompt_guardrails.network_actions_enabled`` gate (default OFF).
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
SERVER_ROOT = REPO_ROOT / "webai_local_server"
for path in (str(CLIENT_ROOT), str(SERVER_ROOT / "webai_local_server")):
    if path not in sys.path:
        sys.path.insert(0, path)

from webai_playwright.ai import _dispatch_command  # noqa: E402
from webai_playwright import job_recorder  # noqa: E402
from prompt_guardrails import (  # noqa: E402
    is_network_control_action,
    network_actions_enabled,
)


class FakeDispatchContext:
    """BrowserContext fake with empty pages so pw.get_active_page falls back to the page."""

    def __init__(self) -> None:
        self.pages: List[Any] = []
        self.routes: List[Any] = []
        self.unroutes: List[Any] = []
        self.offline_calls: List[bool] = []

    async def route(self, pattern: Any, handler: Any) -> None:
        self.routes.append((pattern, handler))

    async def unroute(self, pattern: Any, handler: Any) -> None:
        self.unroutes.append((pattern, handler))

    async def set_offline(self, offline: bool) -> None:
        self.offline_calls.append(bool(offline))


class FakeDispatchPage:
    """Page fake whose context has no live pages, so get_active_page returns it unchanged."""

    def __init__(self, context: FakeDispatchContext) -> None:
        self.context = context
        self.listeners: Dict[str, List[Any]] = {}

    def on(self, event: str, callback: Any) -> None:
        self.listeners.setdefault(event, []).append(callback)

    def emit(self, event: str, payload: Any) -> None:
        for cb in list(self.listeners.get(event, [])):
            cb(payload)


def test_is_network_control_action() -> None:
    """The action classifier accepts camelCase and snake_case network control actions."""
    assert is_network_control_action({"action": "mockNetworkRequest"}) is True
    assert is_network_control_action({"action": "mock_network_request"}) is True
    assert is_network_control_action({"action": "setNetworkState"}) is True
    assert is_network_control_action({"action": "clearNetworkRoutes"}) is True
    assert is_network_control_action({"action": "click"}) is False


def test_network_actions_enabled_default_off_and_gates(monkeypatch: pytest.MonkeyPatch) -> None:
    """Network actions stay off by default; options/env opt-in; explicit False fails closed."""
    monkeypatch.delenv("WEBAI_ALLOW_NETWORK_MOCK", raising=False)
    assert network_actions_enabled() is False
    assert network_actions_enabled({"allow_network_mock": True}) is True
    assert network_actions_enabled({"allow_network_mock": False}) is False

    monkeypatch.setenv("WEBAI_ALLOW_NETWORK_MOCK", "true")
    assert network_actions_enabled() is True
    assert network_actions_enabled({"allow_network_mock": False}) is False
    monkeypatch.setenv("WEBAI_ALLOW_NETWORK_MOCK", "not-truthy")
    assert network_actions_enabled() is False


def test_dispatch_mock_network_request_registers_route() -> None:
    """mockNetworkRequest dispatch registers a mock route on the page's context."""
    ctx = FakeDispatchContext()
    page = FakeDispatchPage(ctx)
    res = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": "mockNetworkRequest",
                "arguments": {"pattern": "**/api/quotes", "body": '{"price": 10}', "status": 200},
            },
        )
    )
    assert res.get("ok") is True
    assert res.get("mode") == "mock"
    assert len(ctx.routes) == 1
    assert ctx.routes[0][0] == "**/api/quotes"


def test_dispatch_set_network_state_and_clear() -> None:
    """setNetworkState toggles offline and clearNetworkRoutes unroutes registered handlers."""
    ctx = FakeDispatchContext()
    page = FakeDispatchPage(ctx)
    add = asyncio.run(
        _dispatch_command(
            page,
            {"name": "mockNetworkRequest", "arguments": {"pattern": "**/x", "abort": "failed"}},
        )
    )
    assert add.get("ok") is True

    offline = asyncio.run(
        _dispatch_command(page, {"name": "setNetworkState", "arguments": {"state": "offline"}})
    )
    assert offline.get("ok") is True
    assert ctx.offline_calls == [True]

    cleared = asyncio.run(
        _dispatch_command(page, {"name": "clearNetworkRoutes", "arguments": {}})
    )
    assert cleared.get("ok") is True
    assert cleared.get("cleared") == 1
    assert len(ctx.unroutes) == 1


def test_dispatch_get_network_request_details() -> None:
    """getNetworkRequestDetails dispatch inspects the telemetry-attached page."""
    ctx = FakeDispatchContext()
    page = FakeDispatchPage(ctx)
    job_recorder.attach_page_telemetry(page, run_start_ts=1.0, private_task=False)

    class _FakeResponse:
        status = 200
        url = "https://api.example.com/v1/quote"
        status_text = "OK"

        class request:  # noqa: N801
            method = "GET"
            resource_type = "xhr"
            headers = {}
            post_data = None

        async def text(self) -> str:
            return '{"price": 10}'

    page.emit("response", _FakeResponse())
    res = asyncio.run(
        _dispatch_command(
            page,
            {"name": "getNetworkRequestDetails", "arguments": {"index": 1}},
        )
    )
    assert res.get("ok") is True
    assert res["request"]["body"] == '{"price": 10}'


def test_server_has_network_gate_and_prompt_examples() -> None:
    """The server keeps the network gate plus documented new prompt exemplar actions."""
    source = (SERVER_ROOT / "webai_local_server" / "local_webai_server_guided.py").read_text(
        encoding="utf-8"
    )
    assert "network_actions_enabled(options)" in source
    assert '"mockNetworkRequest"' in source
    assert '"setNetworkState"' in source
    assert "allow_network_mock" in source

    assert is_network_control_action({}) is False
