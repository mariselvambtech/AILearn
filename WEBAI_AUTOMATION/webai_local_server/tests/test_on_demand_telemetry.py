"""
TDVC suite for on-demand, read-only Playwright network and console telemetry
inspection via ``get_recent_telemetry`` and ``ai._dispatch_command``.
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))


class FakeRequest:
    """Minimal mocked Playwright Request."""

    def __init__(self, method: str = "GET", resource_type: str = "fetch") -> None:
        self.method = method
        self.resource_type = resource_type


class FakeResponse:
    """Minimal mocked Playwright Response."""

    def __init__(
        self,
        status: int,
        url: str,
        status_text: str = "",
        method: str = "GET",
        resource_type: str = "fetch",
    ) -> None:
        self.status = status
        self.url = url
        self.status_text = status_text
        self.request = FakeRequest(method=method, resource_type=resource_type)


class FakeConsoleMessage:
    """Minimal mocked Playwright ConsoleMessage."""

    def __init__(
        self,
        msg_type: str,
        text: str,
        url: str = "",
        line_number: Optional[int] = None,
    ) -> None:
        self.type = msg_type
        self.text = text
        self.location: Dict[str, Any] = {"url": url}
        if line_number is not None:
            self.location["lineNumber"] = line_number


class FakeTelemetryPage:
    """Mocked Playwright Page supporting .on(), .remove_listener(), and .emit()."""

    def __init__(self, url: str = "https://app.example.com/") -> None:
        self.url = url
        self.listeners: Dict[str, List[Callable[..., Any]]] = {}
        self.context: Any = None
        self.video: Any = None
        self.__extracted_data__: Any = None

    def on(self, event: str, callback: Callable[..., Any]) -> None:
        self.listeners.setdefault(event, []).append(callback)

    def remove_listener(self, event: str, callback: Callable[..., Any]) -> None:
        cbs = self.listeners.get(event, [])
        if callback in cbs:
            cbs.remove(callback)

    def emit(self, event: str, payload: Any) -> None:
        for cb in list(self.listeners.get(event, [])):
            cb(payload)

    def is_closed(self) -> bool:
        return False


def test_get_recent_telemetry_slices_without_mutating_buffers() -> None:
    """get_recent_telemetry returns newest N entries and counts without mutating or clearing buffers."""
    from webai_playwright.job_recorder import (
        attach_page_telemetry,
        build_failure_telemetry,
        get_recent_telemetry,
    )

    page = FakeTelemetryPage()
    collector = attach_page_telemetry(page, run_start_ts=1000.0)
    assert collector is not None

    for idx in range(5):
        page.emit(
            "response",
            FakeResponse(
                status=500 + (idx % 4),
                url=f"https://app.example.com/api/item/{idx}?token=secret{idx}",
                status_text="Error",
                method="POST",
                resource_type="xhr",
            ),
        )
    for idx in range(4):
        page.emit(
            "console",
            FakeConsoleMessage(
                "error",
                f"Console failure {idx} for alice@example.com",
                url="https://app.example.com/app.js",
                line_number=10 + idx,
            ),
        )
    for idx in range(2):
        page.emit("pageerror", RuntimeError(f"PageError {idx}"))

    snap = get_recent_telemetry(page, limit=2)
    assert len(snap["http_errors"]) == 2
    assert [e["url"] for e in snap["http_errors"]] == [
        "https://app.example.com/api/item/3",
        "https://app.example.com/api/item/4",
    ]
    assert len(snap["console_errors"]) == 2
    assert [e["message"] for e in snap["console_errors"]] == [
        "PageError 0",
        "PageError 1",
    ]
    assert snap["counts"] == {
        "http_error_count": 5,
        "console_error_count": 6,
        "dropped_http_errors": 0,
        "dropped_console_errors": 0,
    }

    # Mutating the returned snapshot must NOT mutate the collector's internal buffers
    snap["http_errors"][0]["status"] = 999
    snap["http_errors"].clear()
    snap["console_errors"].clear()

    assert len(collector.http_errors) == 5
    assert len(collector.console_errors) == 6
    assert collector.http_errors[3]["status"] != 999

    # Subsequent failure telemetry still contains the complete untouched buffers
    failure_payload = build_failure_telemetry(page, success=False)
    assert failure_payload is not None
    assert len(failure_payload["telemetry"]["http_errors"]) == 5
    assert len(failure_payload["telemetry"]["console_errors"]) == 6


@pytest.mark.parametrize("bad_limit", [0, -1, -100, "bad", None, True, False, 1.5])
def test_get_recent_telemetry_handles_unattached_page_and_invalid_limit(bad_limit: Any) -> None:
    """Unattached pages, None pages, non-collectors, and invalid limits return {} gracefully."""
    from webai_playwright.job_recorder import attach_page_telemetry, get_recent_telemetry

    assert get_recent_telemetry(None) == {}

    unattached_page = FakeTelemetryPage()
    assert get_recent_telemetry(unattached_page) == {}

    wrong_attr_page = FakeTelemetryPage()
    wrong_attr_page._webai_telemetry = {"not": "a_collector"}  # type: ignore[attr-defined]
    assert get_recent_telemetry(wrong_attr_page) == {}

    attached_page = FakeTelemetryPage()
    collector = attach_page_telemetry(attached_page, run_start_ts=1000.0)
    assert collector is not None
    attached_page.emit("response", FakeResponse(500, "https://app.example.com/fail"))

    assert get_recent_telemetry(attached_page, limit=bad_limit) == {}
    assert len(collector.http_errors) == 1


def test_get_recent_telemetry_preserves_passing_run_output_schema(tmp_path: Path) -> None:
    """Mid-run telemetry inspection does not alter failure-only run_*_output.json on passing runs."""
    from webai_playwright.job_recorder import (
        attach_page_telemetry,
        get_recent_telemetry,
        save_job_output,
    )

    page = FakeTelemetryPage()
    attach_page_telemetry(page, run_start_ts=1000.0)
    page.emit("response", FakeResponse(404, "https://app.example.com/favicon.ico"))
    page.emit("console", FakeConsoleMessage("error", "Non-fatal warning-turned-error"))

    mid_run = get_recent_telemetry(page, limit=10)
    assert mid_run["counts"]["http_error_count"] == 1
    assert mid_run["counts"]["console_error_count"] == 1

    out_path = save_job_output(
        client_dir=tmp_path,
        run_id=88001,
        result={"success": True},
        extracted_data=[{"ok": True}],
        page=page,
        success=True,
    )
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert "telemetry" not in out
    assert "timeline" not in out
    assert out["run_id"] == 88001
    assert out["result"] == {"success": True}


def test_get_recent_telemetry_preserves_failure_run_output_schema(tmp_path: Path) -> None:
    """Mid-run sliced inspection leaves full telemetry intact for failure run_*_output.json."""
    from webai_playwright.job_recorder import (
        attach_page_telemetry,
        get_recent_telemetry,
        save_job_output,
    )

    page = FakeTelemetryPage()
    attach_page_telemetry(page, run_start_ts=1000.0)
    page.emit("response", FakeResponse(500, "https://app.example.com/api/one"))
    page.emit("response", FakeResponse(502, "https://app.example.com/api/two"))
    page.emit("console", FakeConsoleMessage("error", "First error"))
    page.emit("console", FakeConsoleMessage("error", "Second error"))

    mid_run = get_recent_telemetry(page, limit=1)
    assert len(mid_run["http_errors"]) == 1
    assert len(mid_run["console_errors"]) == 1

    out_path = save_job_output(
        client_dir=tmp_path,
        run_id=88002,
        result={"success": False, "error": "Boom"},
        page=page,
        success=False,
    )
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert out["telemetry"]["counts"]["http_error_count"] == 2
    assert out["telemetry"]["counts"]["console_error_count"] == 2
    assert len(out["telemetry"]["http_errors"]) == 2
    assert len(out["telemetry"]["console_errors"]) == 2
    assert len(out["timeline"]) == 4


@pytest.mark.asyncio
async def test_ai_dispatch_get_recent_telemetry() -> None:
    """ai._dispatch_command wires getRecentTelemetry and get_recent_telemetry onto active_page."""
    from webai_playwright.job_recorder import attach_page_telemetry

    ai_mod = importlib.import_module("webai_playwright.ai")

    page_with_telemetry = FakeTelemetryPage("https://app.example.com/main")
    attach_page_telemetry(page_with_telemetry, run_start_ts=1000.0)
    for idx in range(3):
        page_with_telemetry.emit(
            "response",
            FakeResponse(500, f"https://app.example.com/api/{idx}"),
        )
    page_with_telemetry.emit("console", FakeConsoleMessage("error", "Boom console"))

    res_camel = await ai_mod._dispatch_command(
        page_with_telemetry,
        {"name": "getRecentTelemetry", "arguments": {"limit": 2}},
    )
    assert len(res_camel["http_errors"]) == 2
    assert res_camel["http_errors"][-1]["url"] == "https://app.example.com/api/2"
    assert res_camel["counts"]["http_error_count"] == 3
    assert res_camel["counts"]["console_error_count"] == 1

    res_snake = await ai_mod._dispatch_command(
        page_with_telemetry,
        {"name": "get_recent_telemetry", "arguments": {}},
    )
    assert len(res_snake["http_errors"]) == 3
    assert len(res_snake["console_errors"]) == 1

    unattached = FakeTelemetryPage("https://app.example.com/other")
    res_unattached = await ai_mod._dispatch_command(
        unattached,
        {"name": "getRecentTelemetry", "arguments": {"limit": 5}},
    )
    assert res_unattached == {}


def test_network_requests_captures_2xx_3xx_without_polluting_http_errors_and_is_bounded(
    tmp_path: Path,
) -> None:
    """network_requests captures all HTTP statuses bounded at 100 without changing http_errors or output schema."""
    from webai_playwright.job_recorder import (
        MAX_TELEMETRY_NETWORK_REQUESTS,
        attach_page_telemetry,
        build_failure_telemetry,
        get_network_requests,
        get_recent_telemetry,
        save_job_output,
    )

    assert MAX_TELEMETRY_NETWORK_REQUESTS == 100

    page = FakeTelemetryPage()
    collector = attach_page_telemetry(page, run_start_ts=1000.0)
    assert collector is not None

    page.emit("response", FakeResponse(200, "https://app.example.com/api/users?token=secret123", method="GET", resource_type="xhr"))
    page.emit("response", FakeResponse(304, "https://app.example.com/static/app.js", method="GET", resource_type="script"))
    page.emit("response", FakeResponse(404, "https://app.example.com/api/missing?key=abc", status_text="Not Found", method="POST", resource_type="fetch"))

    # 2xx/3xx must NOT pollute http_errors or failure telemetry counts
    assert len(collector.http_errors) == 1
    assert len(collector.network_requests) == 3
    assert get_recent_telemetry(page)["counts"]["http_error_count"] == 1

    # Query params must be stripped from sanitized URL
    urls = [item["url"] for item in collector.network_requests]
    assert urls == [
        "https://app.example.com/api/users",
        "https://app.example.com/static/app.js",
        "https://app.example.com/api/missing",
    ]
    assert set(collector.network_requests[0].keys()) == {
        "timestamp",
        "offset_sec",
        "status",
        "method",
        "resource_type",
        "url",
    }

    # Passing run output schema must remain unchanged (no telemetry/network_requests on success)
    out_pass = save_job_output(
        client_dir=tmp_path,
        run_id=88003,
        result={"success": True},
        page=page,
        success=True,
    )
    pass_json = json.loads(out_pass.read_text(encoding="utf-8"))
    assert "telemetry" not in pass_json
    assert "network_requests" not in pass_json

    # Failure payload schema must keep exact existing http_errors count (only >= 400)
    fail_payload = build_failure_telemetry(page, success=False)
    assert fail_payload is not None
    assert len(fail_payload["telemetry"]["http_errors"]) == 1
    assert "network_requests" not in fail_payload["telemetry"]

    # Emit 105 more responses -> bounded at 100 with dropped counter incremented
    for idx in range(105):
        page.emit("response", FakeResponse(200, f"https://app.example.com/api/bulk/{idx}"))

    assert len(collector.network_requests) == 100
    assert collector.dropped_network_requests == 8

    # Non-mutating check
    snap = get_network_requests(page, limit=5)
    assert len(snap["network_requests"]) == 5
    snap["network_requests"][0]["status"] = 999
    snap["network_requests"].clear()
    assert len(collector.network_requests) == 100
    assert collector.network_requests[-5]["status"] == 200


@pytest.mark.asyncio
async def test_get_network_requests_filtering_and_ai_dispatch() -> None:
    """get_network_requests filters by status_min/url_contains and wires through ai._dispatch_command."""
    from webai_playwright.job_recorder import attach_page_telemetry, get_network_requests

    ai_mod = importlib.import_module("webai_playwright.ai")

    page = FakeTelemetryPage("https://app.example.com/")
    attach_page_telemetry(page, run_start_ts=1000.0)
    page.emit("response", FakeResponse(200, "https://app.example.com/api/users", method="GET"))
    page.emit("response", FakeResponse(201, "https://app.example.com/api/orders", method="POST"))
    page.emit("response", FakeResponse(302, "https://app.example.com/login", method="GET"))
    page.emit("response", FakeResponse(404, "https://app.example.com/api/missing", method="GET"))
    page.emit("response", FakeResponse(503, "https://app.example.com/api/users/health", method="GET"))

    by_status = get_network_requests(page, limit=10, status_min=400)
    assert [r["status"] for r in by_status["network_requests"]] == [404, 503]
    assert by_status["counts"]["matched_count"] == 2
    assert by_status["counts"]["total_count"] == 5

    by_url = get_network_requests(page, limit=10, url_contains="/api/users")
    assert [r["url"] for r in by_url["network_requests"]] == [
        "https://app.example.com/api/users",
        "https://app.example.com/api/users/health",
    ]

    both = get_network_requests(page, limit=1, status_min=300, url_contains="/api/")
    assert len(both["network_requests"]) == 1
    assert both["network_requests"][0]["status"] == 503
    assert both["counts"]["matched_count"] == 2
    assert both["counts"]["returned_count"] == 1

    # Invalid limits / invalid status_min / unattached pages degrade to {}
    assert get_network_requests(None) == {}
    assert get_network_requests(FakeTelemetryPage()) == {}
    assert get_network_requests(page, limit=0) == {}
    assert get_network_requests(page, limit=True) == {}  # type: ignore[arg-type]
    assert get_network_requests(page, limit=10, status_min=True) == {}  # type: ignore[arg-type]

    res_camel = await ai_mod._dispatch_command(
        page,
        {
            "name": "getNetworkRequests",
            "arguments": {"limit": 2, "statusMin": 400, "urlContains": "/api/"},
        },
    )
    assert [r["status"] for r in res_camel["network_requests"]] == [404, 503]

    res_snake = await ai_mod._dispatch_command(
        page,
        {
            "name": "get_network_requests",
            "arguments": {"limit": 5, "url_contains": "/login"},
        },
    )
    assert [r["status"] for r in res_snake["network_requests"]] == [302]
