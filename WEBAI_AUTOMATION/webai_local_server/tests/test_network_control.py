"""
TDVC suite for Playwright MCP-parity network interception via ``network_control``:
mock/abort/modify routes (``browser_route`` parameter parity) and offline/online
network-state emulation (``browser_network_state_set`` parity).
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

from webai_playwright import network_control  # noqa: E402


class FakeRouteRequest:
    """Minimal mocked Playwright Route.request."""

    def __init__(
        self,
        url: str = "https://api.example.com/v1/users",
        resource_type: str = "xhr",
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        self.url = url
        self.resource_type = resource_type
        self.headers = dict(headers or {"User-Agent": "webai-test", "Cookie": "session=abc"})


class FakeRoute:
    """Minimal mocked Playwright Route recording fulfill/abort/continue_ calls."""

    def __init__(self, request: FakeRouteRequest) -> None:
        self.request = request
        self.fulfilled: Optional[Dict[str, Any]] = None
        self.aborted: Optional[str] = None
        self.continued: List[Dict[str, Any]] = []

    async def fulfill(self, status: int = 200, body: Any = None, headers: Any = None, content_type: Any = None) -> None:
        self.fulfilled = {"status": status, "body": body, "headers": headers, "content_type": content_type}

    async def abort(self, error: Any = "failed") -> None:
        self.aborted = str(error or "failed")

    async def continue_(self, url: Any = None, headers: Any = None) -> None:
        self.continued.append({"url": url, "headers": headers})


class FakeContext:
    """Minimal mocked Playwright BrowserContext with route/unroute/set_offline recorders."""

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


class FakePage:
    """Minimal mocked Playwright Page exposing .context for target resolution."""

    def __init__(self, context: FakeContext) -> None:
        self.context = context


async def _fire_handler(context: FakeContext, route: FakeRoute, index: int = 0) -> None:
    """Invoke the registered route handler at ``index`` with ``route``."""
    _, handler = context.routes[index]
    await handler(route)


def test_add_network_route_mock_default_status_fulfills() -> None:
    """A body-only mock route fulfills with status 200 and text/plain content type."""
    ctx = FakeContext()
    res = asyncio.run(
        network_control.add_network_route(ctx, "**/v1/users", body='{"ok":true}')
    )
    assert res.get("ok") is True
    assert res.get("mode") == "mock"
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    assert route.fulfilled is not None
    assert route.fulfilled["status"] == 200
    assert route.fulfilled["body"] == '{"ok":true}'
    assert route.fulfilled["content_type"] == "text/plain"


def test_add_network_route_mock_json_status_and_content_type() -> None:
    """Explicit status/content_type mocks are honored on the fulfilled response."""
    ctx = FakeContext()
    res = asyncio.run(
        network_control.add_network_route(
            ctx,
            "**/v1/users",
            status=201,
            body='{"created":1}',
            content_type="application/json",
            headers={"X-Custom": "yes"},
        )
    )
    assert res.get("ok") is True
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    assert route.fulfilled is not None
    assert route.fulfilled["status"] == 201
    assert route.fulfilled["content_type"] == "application/json"
    assert route.fulfilled["body"] == '{"created":1}'
    assert "X-Custom" in (route.fulfilled["headers"] or {})


def test_add_network_route_registry_reported_by_list() -> None:
    """add_network_route reports mode/route_id and list_network_routes exposes registered routes."""
    ctx = FakeContext()
    res = asyncio.run(network_control.add_network_route(ctx, "**/api", abort="blocked"))
    assert res.get("ok") is True
    assert res.get("mode") == "abort"
    route_id = res.get("route_id")
    listing = asyncio.run(network_control.list_network_routes(ctx))
    assert listing.get("ok") is True
    assert listing.get("active_routes") == 1
    entry = listing["routes"][0]
    assert entry["route_id"] == route_id
    assert entry["pattern"] == "**/api"
    assert entry["mode"] == "abort"


def test_add_network_route_abort_and_conflicting_modes_rejected() -> None:
    """abort-only routes abort with the requested code; abort + mock fields are rejected."""
    ctx = FakeContext()
    res = asyncio.run(network_control.add_network_route(ctx, "**/blocked", abort="blocked"))
    assert res.get("ok") is True
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    assert route.aborted == "blocked"
    assert route.fulfilled is None

    conflict = asyncio.run(network_control.add_network_route(ctx, "**/bad", abort="failed", status=500))
    assert conflict.get("ok") is False
    conflict2 = asyncio.run(network_control.add_network_route(ctx, "**/bad2", abort="failed", body="x"))
    assert conflict2.get("ok") is False
    # Only the valid route should be registered.
    assert len(ctx.routes) == 1


def test_add_network_route_modify_headers_dict_and_remove() -> None:
    """Modify mode adds headers and removes requested request headers on continue_."""
    ctx = FakeContext()
    res = asyncio.run(
        network_control.add_network_route(
            ctx,
            "**/v1/users",
            headers={"X-Test": "1"},
            remove_headers=["Cookie"],
        )
    )
    assert res.get("ok") is True
    assert res.get("mode") == "modify"
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    assert route.fulfilled is None
    assert len(route.continued) == 1
    merged = route.continued[0]["headers"]
    assert merged == {"User-Agent": "webai-test", "X-Test": "1"}


def test_add_network_route_modify_headers_list_form_and_malformed_rejected() -> None:
    """ headers accepts 'Name: Value' list form; malformed entries abort registration."""
    ctx = FakeContext()
    bad = asyncio.run(network_control.add_network_route(ctx, "**/v1", headers=["BadEntry"]))
    assert bad.get("ok") is False
    assert len(ctx.routes) == 0

    res = asyncio.run(network_control.add_network_route(ctx, "**/v1", headers=["X-From: gateway"]))
    assert res.get("ok") is True
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    merged = route.continued[0]["headers"]
    assert merged["X-From"] == "gateway"


def test_add_network_route_upstream_rewrites_url() -> None:
    """upstream rewrites the continued request URL while merged headers pass through."""
    ctx = FakeContext()
    res = asyncio.run(
        network_control.add_network_route(
            ctx,
            "**/v1/users",
            upstream="http://127.0.0.1:9000/api/users",
            headers={"X-Proxy": "webai"},
        )
    )
    assert res.get("ok") is True
    assert res.get("mode") == "modify"
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    assert len(route.continued) == 1
    assert route.continued[0]["url"] == "http://127.0.0.1:9000/api/users"
    assert route.continued[0]["headers"]["X-Proxy"] == "webai"


def test_add_network_route_resource_type_filter_passthrough_and_match() -> None:
    """Requests with a non-matching resourceType pass through; matching ones are mocked."""
    ctx = FakeContext()
    res = asyncio.run(
        network_control.add_network_route(
            ctx,
            "**/v1/users",
            resource_type="xhr",
            body="{}",
        )
    )
    assert res.get("ok") is True

    mismatch_route = FakeRoute(FakeRouteRequest(resource_type="document"))
    asyncio.run(_fire_handler(ctx, mismatch_route))
    assert mismatch_route.continued == [{"url": None, "headers": None}]
    assert mismatch_route.fulfilled is None

    match_route = FakeRoute(FakeRouteRequest(resource_type="xhr"))
    asyncio.run(_fire_handler(ctx, match_route))
    assert match_route.fulfilled is not None


def test_add_network_route_pattern_only_passthrough() -> None:
    """A route registered with only a pattern passively continues without modifications."""
    ctx = FakeContext()
    res = asyncio.run(network_control.add_network_route(ctx, "**/passive"))
    assert res.get("ok") is True
    assert res.get("mode") == "passthrough"
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    assert route.continued == [{"url": None, "headers": None}]


def test_add_network_route_rejects_empty_or_non_string_pattern() -> None:
    """Empty or non-string patterns are rejected without registering a route."""
    ctx = FakeContext()
    empty = asyncio.run(network_control.add_network_route(ctx, ""))
    assert empty.get("ok") is False
    non_str = asyncio.run(network_control.add_network_route(ctx, 123))  # type: ignore[arg-type]
    assert non_str.get("ok") is False
    assert len(ctx.routes) == 0

    """abort-only routes abort with the requested code; abort + mock fields are rejected."""
    ctx = FakeContext()


def test_add_network_route_body_file_absolute_and_extension_content_type(tmp_path: Path) -> None:
    """ bodyFile within allowed_roots is read per request with extension-guessed content type."""
    payload = tmp_path / "payload.json"
    payload.write_text('{"file":true}', encoding="utf-8")
    ctx = FakeContext()
    res = asyncio.run(
        network_control.add_network_route(
            ctx,
            "**/v1/users",
            body_file=str(payload),
            status=200,
            allowed_roots=[tmp_path],
        )
    )
    assert res.get("ok") is True
    assert res.get("mode") == "mock"
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    assert route.fulfilled is not None
    assert route.fulfilled["body"] == '{"file":true}'
    assert route.fulfilled["content_type"] == "application/json"


def test_add_network_route_body_file_rejections_and_range_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """bodyFile escapes/missing/oversize are rejected and the per-context route cap is enforced."""
    ctx = FakeContext()
    escape_url = tmp_path.parent / "escape.txt"
    outside = asyncio.run(
        network_control.add_network_route(ctx, "**/x", body_file=str(escape_url), allowed_roots=[tmp_path])
    )
    assert outside.get("ok") is False
    relative_escape = asyncio.run(
        network_control.add_network_route(ctx, "**/x", body_file="../escape.txt", allowed_roots=[tmp_path])
    )
    assert relative_escape.get("ok") is False
    missing = asyncio.run(
        network_control.add_network_route(ctx, "**/x", body_file="missing.json", allowed_roots=[tmp_path])
    )
    assert missing.get("ok") is False
    big = tmp_path / "big.json"
    big.write_bytes(b"x" * (network_control.MAX_MOCK_BODY_BYTES + 1))
    oversize = asyncio.run(network_control.add_network_route(ctx, "**/x", body_file=str(big), allowed_roots=[tmp_path]))
    assert oversize.get("ok") is False
    assert len(ctx.routes) == 0

    monkeypatch.setattr(network_control, "MAX_REGISTERED_ROUTES", 2)
    ctx2 = FakeContext()
    assert asyncio.run(network_control.add_network_route(ctx2, "**/a", abort="failed")).get("ok") is True
    assert asyncio.run(network_control.add_network_route(ctx2, "**/b", abort="failed")).get("ok") is True
    capped = asyncio.run(network_control.add_network_route(ctx2, "**/c", abort="failed"))
    assert capped.get("ok") is False
    assert "limit" in str(capped.get("error"))
    assert len(ctx2.routes) == 2


def test_set_network_state_offline_online_and_invalid() -> None:
    """set_network_state toggles context offline/online and rejects unknown states."""
    ctx = FakeContext()
    offline = asyncio.run(network_control.set_network_state(ctx, "offline"))
    assert offline.get("ok") is True
    assert offline.get("state") == "offline"
    online = asyncio.run(network_control.set_network_state(ctx, "online"))
    assert online.get("ok") is True
    assert ctx.offline_calls == [True, False]
    invalid = asyncio.run(network_control.set_network_state(ctx, "airplane"))
    assert invalid.get("ok") is False


def test_clear_network_routes_all_and_by_route_id() -> None:
    """clear_network_routes removes all or one registered handlers via unroute."""
    ctx = FakeContext()
    first = asyncio.run(network_control.add_network_route(ctx, "**/one", abort="failed"))
    second = asyncio.run(network_control.add_network_route(ctx, "**/two", body="x"))
    assert first.get("ok") is True and second.get("ok") is True

    single = asyncio.run(network_control.clear_network_routes(ctx, route_id=first.get("route_id")))
    assert single.get("ok") is True
    assert single.get("cleared") == 1
    listing = asyncio.run(network_control.list_network_routes(ctx))
    assert listing.get("active_routes") == 1
    assert listing["routes"][0]["pattern"] == "**/two"

    remaining = asyncio.run(network_control.clear_network_routes(ctx))
    assert remaining.get("ok") is True
    assert remaining.get("cleared") == 1
    assert len(ctx.unroutes) == 2
    listing_after = asyncio.run(network_control.list_network_routes(ctx))
    assert listing_after.get("active_routes") == 0

    unknown = asyncio.run(network_control.clear_network_routes(ctx, route_id=999))
    assert unknown.get("ok") is False

    empty = asyncio.run(network_control.clear_network_routes(FakeContext()))
    assert empty.get("ok") is True
    assert empty.get("cleared") == 0


def test_page_target_resolves_to_its_context() -> None:
    """A Page target transparently uses page.context for route registration and clear."""
    ctx = FakeContext()
    page = FakePage(ctx)
    res = asyncio.run(network_control.add_network_route(page, "**/via-page", body="inline"))
    assert res.get("ok") is True
    assert len(ctx.routes) == 1
    route = FakeRoute(FakeRouteRequest())
    asyncio.run(_fire_handler(ctx, route))
    assert route.fulfilled is not None

    cleared = asyncio.run(network_control.clear_network_routes(page))
    assert cleared.get("ok") is True
    assert cleared.get("cleared") == 1

