"""
TDVC suite for Playwright MCP-parity single-request inspection via
``job_recorder.get_network_request_details`` (``browser_network_request`` parity)
including the Decision 45 privacy contract: private/auth-marked runs never retain
or return raw bodies/headers and the helper fails closed (``privacy_blocked``).
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import job_recorder  # noqa: E402


class FakeDetailRequest:
    """Minimal mocked Playwright Request with headers/post_data inspection support."""

    def __init__(
        self,
        method: str = "GET",
        resource_type: str = "xhr",
        headers: Optional[Dict[str, str]] = None,
        post_data: Any = None,
    ) -> None:
        self.method = method
        self.resource_type = resource_type
        self.headers = dict(headers or {})
        self.post_data = post_data


class FakeDetailResponse:
    """Minimal mocked Playwright Response exposing async text()/body() semantics."""

    def __init__(
        self,
        status: int = 200,
        url: str = "https://api.example.com/v1/thing?token=secret",
        status_text: str = "OK",
        request: Optional[FakeDetailRequest] = None,
        headers: Optional[Dict[str, str]] = None,
        body_text: Any = '{"a": 1}',
        body_bytes: Optional[bytes] = None,
    ) -> None:
        self.status = status
        self.url = url
        self.status_text = status_text
        self.request = request or FakeDetailRequest()
        self.headers = dict(headers or {"Content-Type": "application/json"})
        self._body_text = body_text
        self._body_bytes = body_bytes

    async def text(self) -> Any:
        """Return the decoded text body or raise like Playwright when unavailable."""
        if self._body_bytes is not None:
            raise RuntimeError("Response body is not available as text")
        return self._body_text

    async def body(self) -> bytes:
        """Return the raw body bytes."""
        if self._body_bytes is not None:
            return self._body_bytes
        return str(self._body_text).encode("utf-8", errors="replace")


class FakeTelemetryPage:
    """Mocked Playwright Page supporting .on(), .emit() and _webai_telemetry attach."""

    def __init__(self) -> None:
        self.listeners: Dict[str, List[Any]] = {}

    def on(self, event: str, callback: Any) -> None:
        self.listeners.setdefault(event, []).append(callback)

    def remove_listener(self, event: str, callback: Any) -> None:
        cbs = self.listeners.get(event, [])
        if callback in cbs:
            cbs.remove(callback)

    def emit(self, event: str, payload: Any) -> None:
        for cb in list(self.listeners.get(event, [])):
            cb(payload)


def _attached_page(private_task: bool = False) -> Any:
    """Create a FakeTelemetryPage with telemetry attached and emit one response."""
    page = FakeTelemetryPage()
    job_recorder.attach_page_telemetry(page, run_start_ts=1000.0, private_task=private_task)
    return page


def test_details_retained_and_indexed_when_not_private() -> None:
    """Non-private collectors retain raw responses and expose them by 1-based index."""
    page = _attached_page(private_task=False)
    page.emit("response", FakeDetailResponse(status=200, url="https://api.example.com/v1/a?x=1"))
    page.emit("response", FakeDetailResponse(status=404, url="https://api.example.com/v1/b"))

    first = asyncio.run(job_recorder.get_network_request_details(page, index=1))
    assert first.get("ok") is True
    request = first["request"]
    assert request["status"] == 200
    assert request["method"] == "GET"
    # Query parameters are stripped for consistency with telemetry URL sanitization.
    assert request["url"].endswith("/v1/a")
    assert "?x=" not in request["url"]
    assert request["body"] == '{"a": 1}'
    assert request["response_headers"]["Content-Type"] == "application/json"

    second = asyncio.run(job_recorder.get_network_request_details(page, index=2))
    assert second.get("ok") is True
    assert second["request"]["status"] == 404

    third = asyncio.run(job_recorder.get_network_request_details(page, index=3))
    assert third.get("ok") is False
    third_zero = asyncio.run(job_recorder.get_network_request_details(page, index=0))
    assert third_zero.get("ok") is False
    bad_index = asyncio.run(job_recorder.get_network_request_details(page, index=True))
    assert bad_index.get("ok") is False


def test_privacy_fail_closed_for_private_tasks() -> None:
    """Private/auth-marked runs never retain raw responses and details fail closed (Decision 45)."""
    page = _attached_page(private_task=True)
    page.emit("response", FakeDetailResponse(status=200, url="https://api.example.com/login"))
    res = asyncio.run(job_recorder.get_network_request_details(page, index=1))
    assert res.get("ok") is False
    assert res.get("privacy_blocked") is True
    assert "private" in str(res.get("error")).lower()

    collector = getattr(page, "_webai_telemetry", None)
    assert collector is not None
    retained = list(getattr(collector, "_detailed_responses") or [])
    assert retained == []

    # Pages without an attached collector degrade gracefully.
    assert asyncio.run(job_recorder.get_network_request_details(FakeTelemetryPage(), index=1)) == {}
    assert asyncio.run(job_recorder.get_network_request_details(None, index=1)) == {}


def test_header_body_and_post_data_redaction() -> None:
    """Sensitive headers and secret-like body/postData content are redacted in detail views."""
    page = _attached_page(private_task=False)
    response = FakeDetailResponse(
        status=200,
        url="https://api.example.com/v1/session",
        headers={
            "Authorization": "Bearer super-secret",
            "Set-Cookie": "session=abc123",
            "X-Trace-Id": "trace-77",
        },
        request=FakeDetailRequest(
            method="POST",
            headers={"Authorization": "Bearer req-secret"},
            post_data='{"password": "hunter2", "note": "hello"}',
        ),
        body_text='{"token": "abc123-xyz", "count": 3}',
    )
    page.emit("response", response)

    details = asyncio.run(job_recorder.get_network_request_details(page, index=1))
    assert details.get("ok") is True
    request = details["request"]
    assert request["request_headers"]["Authorization"] == "[REDACTED]"
    assert request["response_headers"]["Authorization"] == "[REDACTED]"
    assert request["response_headers"]["Set-Cookie"] == "[REDACTED]"
    assert request["response_headers"]["X-Trace-Id"] == "trace-77"
    assert "[REDACTED]" in request["body"]
    assert "abc123-xyz" not in request["body"]
    assert "[REDACTED]" in request["post_data"]
    assert "hunter2" not in request["post_data"]
    assert "hello" in request["post_data"]


def test_binary_body_and_text_failure_fallback() -> None:
    """Undecodable bodies degrade to a [binary N bytes] placeholder instead of failing."""
    page = _attached_page(private_task=False)
    page.emit(
        "response",
        FakeDetailResponse(
            status=200,
            url="https://cdn.example.com/img.bin",
            body_bytes=b"\xff\xfe\x00\x01",
        ),
    )
    details = asyncio.run(job_recorder.get_network_request_details(page, index=1))
    assert details.get("ok") is True
    assert details["request"]["body"] == "[binary 4 bytes]"


def test_part_selector_and_unknown_part() -> None:
    """part='body' returns only that part; unknown parts return a structured error."""
    page = _attached_page(private_task=False)
    page.emit("response", FakeDetailResponse(status=200, url="https://api.example.com/v1/c"))
    full = asyncio.run(job_recorder.get_network_request_details(page, index=1))
    assert full.get("ok") is True

    body_only = asyncio.run(job_recorder.get_network_request_details(page, index=1, part="body"))
    assert body_only.get("ok") is True
    assert body_only.get("part") == "body"
    assert body_only["value"] == '{"a": 1}'

    unknown = asyncio.run(job_recorder.get_network_request_details(page, index=1, part="nonsense"))
    assert unknown.get("ok") is False



def test_filename_save_with_containment(tmp_path: Path) -> None:
    """filename saves the full detail view under containment; escapes and null bytes are rejected."""
    page = _attached_page(private_task=False)
    page.emit("response", FakeDetailResponse(status=200, url="https://api.example.com/v1/d"))

    saved = asyncio.run(
        job_recorder.get_network_request_details(
            page,
            index=1,
            filename="details/run_1.json",
            allowed_roots=[tmp_path],
        )
    )
    assert saved.get("ok") is True
    saved_path = Path(str(saved.get("saved_path")))
    assert saved_path.is_file()
    payload = json.loads(saved_path.read_text(encoding="utf-8"))
    assert payload.get("ok") is True
    assert payload["request"]["url"].endswith("/v1/d")

    escape = asyncio.run(
        job_recorder.get_network_request_details(
            page,
            index=1,
            filename="../escape.json",
            allowed_roots=[tmp_path],
        )
    )
    assert escape.get("ok") is False
    null_byte = asyncio.run(
        job_recorder.get_network_request_details(
            page,
            index=1,
            filename="bad\x00name.json",
            allowed_roots=[tmp_path],
        )
    )
    assert null_byte.get("ok") is False

    # Privacy gate applies before any file write too.
    private_page = _attached_page(private_task=True)
    private_page.emit("response", FakeDetailResponse(status=200, url="https://api.example.com/v1/e"))
    blocked_save = asyncio.run(
        job_recorder.get_network_request_details(
            private_page,
            index=1,
            filename="nope.json",
            allowed_roots=[tmp_path],
        )
    )
    assert blocked_save.get("ok") is False
    assert blocked_save.get("privacy_blocked") is True


def test_recent_network_requests_regex_filter() -> None:
    """recent_network_requests supports an additive regex filter with graceful invalid handling."""
    page = _attached_page(private_task=False)
    page.emit("response", FakeDetailResponse(status=200, url="https://api.example.com/api/users"))
    page.emit("response", FakeDetailResponse(status=500, url="https://api.example.com/static/app.js"))
    page.emit("response", FakeDetailResponse(status=404, url="https://api.example.com/api/orders"))

    collector = getattr(page, "_webai_telemetry", None)
    assert collector is not None
    filtered = collector.recent_network_requests(limit=10, filter_regex=r"/api/")
    assert filtered["counts"]["matched_count"] == 2
    assert all("/api/" in str(entry.get("url")) for entry in filtered["network_requests"])

    combined = collector.recent_network_requests(limit=10, status_min=500, filter_regex=r"\.js$")
    assert combined["counts"]["matched_count"] == 1

    invalid = collector.recent_network_requests(limit=10, filter_regex="(([")
    assert invalid == {}

    # Legacy call style remains byte-compatible.
    legacy = collector.recent_network_requests(limit=5)
    assert legacy["counts"]["returned_count"] == 3

    legacy_fn = job_recorder.get_network_requests(
        page, limit=10, filter_regex="/api/orders"
    )
    assert legacy_fn["counts"]["matched_count"] == 1


def test_private_flag_not_retaining_raw_responses_mid_run() -> None:
    """A collector flipped private after attach instantly stops retaining raw responses."""
    page = _attached_page(private_task=False)
    page.emit("response", FakeDetailResponse(status=200, url="https://api.example.com/v1/f"))
    collector = getattr(page, "_webai_telemetry", None)
    assert collector is not None
    collector.private_task = True
    page.emit("response", FakeDetailResponse(status=200, url="https://api.example.com/v1/g"))
    blocked = asyncio.run(job_recorder.get_network_request_details(page, index=1))
    assert blocked.get("ok") is False
    assert blocked.get("privacy_blocked") is True
    assert len(list(collector._detailed_responses)) == 1  # only the pre-private response

