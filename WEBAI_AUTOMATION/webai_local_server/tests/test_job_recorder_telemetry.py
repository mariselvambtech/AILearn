"""
TDVC suite for Playwright HTTP 4xx/5xx and console/pageerror failure telemetry
in ``webai_playwright.job_recorder`` and its runner entrypoints.
"""
from __future__ import annotations

import asyncio
import json
import sys
import types
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))


class FakeRequest:
    """Minimal mocked Playwright Request."""

    def __init__(self, method: str = "GET", resource_type: str = "xhr") -> None:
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

    def __init__(self) -> None:
        self.listeners: Dict[str, List[Callable[..., Any]]] = {}
        self.__extracted_data__: Any = [{"row": 1}]
        self.video: Any = None

    def on(self, event: str, callback: Callable[..., Any]) -> None:
        self.listeners.setdefault(event, []).append(callback)

    def remove_listener(self, event: str, callback: Callable[..., Any]) -> None:
        cbs = self.listeners.get(event, [])
        if callback in cbs:
            cbs.remove(callback)

    def emit(self, event: str, payload: Any) -> None:
        for cb in list(self.listeners.get(event, [])):
            cb(payload)

    async def goto(self, _url: str, **_kwargs: Any) -> None:
        return None

    async def screenshot(self, path: str, **_kwargs: Any) -> None:
        Path(path).write_bytes(b"FAKEPNG")


def _ensure_playwright_stub(monkeypatch: pytest.MonkeyPatch, fake_cm: Any) -> None:
    """Ensure ``playwright.async_api`` is importable and patched with ``fake_cm``."""
    if "playwright.async_api" not in sys.modules:
        try:
            import playwright.async_api  # noqa: F401
        except ImportError:
            fake_pw = types.ModuleType("playwright")
            fake_pw_async = types.ModuleType("playwright.async_api")
            fake_pw_async.Page = object
            fake_pw_async.CDPSession = object
            fake_pw_async.Frame = object
            fake_pw_async.ElementHandle = object
            fake_pw_async.Locator = object
            fake_pw_async.TimeoutError = TimeoutError
            fake_pw_async.async_playwright = lambda: fake_cm
            monkeypatch.setitem(sys.modules, "playwright", fake_pw)
            monkeypatch.setitem(sys.modules, "playwright.async_api", fake_pw_async)
            return

    import playwright.async_api as pw_async
    monkeypatch.setattr(pw_async, "async_playwright", lambda: fake_cm)


def test_attach_captures_http_4xx_5xx_console_error_and_pageerror_on_failure(tmp_path: Path) -> None:
    """Failure runs capture 4xx/5xx responses, console errors, and pageerrors into output JSON & timeline."""
    from webai_playwright.job_recorder import attach_page_telemetry, save_job_output

    page = FakeTelemetryPage()
    collector = attach_page_telemetry(page, run_start_ts=1000.0)
    assert collector is not None

    # 2xx/3xx and non-error console logs must be ignored
    page.emit("response", FakeResponse(200, "https://app.example.com/ok", "OK", method="GET"))
    page.emit("response", FakeResponse(302, "https://app.example.com/redir", "Found", method="GET"))
    page.emit("console", FakeConsoleMessage("log", "Normal diagnostic info"))

    # 4xx/5xx responses, console error, and pageerror must be captured and sanitized
    page.emit(
        "response",
        FakeResponse(
            404,
            "https://user:pass@app.example.com/api/items?token=secret123#frag",
            "Not Found",
            method="POST",
            resource_type="fetch",
        ),
    )
    page.emit(
        "response",
        FakeResponse(
            500,
            "https://app.example.com/api/submit",
            "Internal Server Error",
            method="POST",
            resource_type="xhr",
        ),
    )
    page.emit(
        "console",
        FakeConsoleMessage(
            "error",
            "Uncaught TypeError: Bearer eyJhbGciOiJIUzI1NiJ9 failed",
            url="https://app.example.com/static/main.js?v=9",
            line_number=42,
        ),
    )
    page.emit(
        "pageerror",
        RuntimeError("Unhandled failure for alice@example.com with api_key=topsecret99"),
    )

    gcs_saved: List[Any] = []

    class FakeGCSStorage:
        backend = "gcs"

        def save_json(self, rel: str, data: Any) -> str:
            gcs_saved.append((rel, data))
            return f"gs://bucket/{rel}"

    export_meta = {
        "filename": "report.xlsx",
        "rel_path": "recordings/run_9763245_export.xlsx",
        "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "size_bytes": 10,
    }
    out_path = save_job_output(
        client_dir=tmp_path,
        run_id=9763245,
        result={"success": False, "error": "Submit failed"},
        extracted_data=[{"row": 1}],
        storage_adapter=FakeGCSStorage(),
        error_traceback="Traceback (most recent call last): ...",
        export_file=export_meta,
        page=page,
        success=False,
    )

    out = json.loads(out_path.read_text(encoding="utf-8"))
    # Preserve existing legacy & run-9763245 export/traceback fields
    assert out["run_id"] == 9763245
    assert out["result"] == {"success": False, "error": "Submit failed"}
    assert out["extracted_data"] == [{"row": 1}]
    assert out["error_traceback"] == "Traceback (most recent call last): ..."
    assert out["export_file"] == export_meta

    telemetry = out["telemetry"]
    assert telemetry["counts"] == {
        "http_error_count": 2,
        "console_error_count": 2,
        "dropped_http_errors": 0,
        "dropped_console_errors": 0,
    }
    assert [e["status"] for e in telemetry["http_errors"]] == [404, 500]
    assert telemetry["http_errors"][0]["url"] == "https://app.example.com/api/items"
    assert "secret123" not in json.dumps(telemetry)
    assert "user:pass" not in json.dumps(telemetry)

    console_msgs = [e["message"] for e in telemetry["console_errors"]]
    assert len(console_msgs) == 2
    assert "Normal diagnostic info" not in json.dumps(telemetry)
    assert "eyJhbGciOiJIUzI1NiJ9" not in console_msgs[0]
    assert "[REDACTED]" in console_msgs[0]
    assert telemetry["console_errors"][0]["url"] == "https://app.example.com/static/main.js"
    assert telemetry["console_errors"][0]["line"] == 42
    assert telemetry["console_errors"][1]["source"] == "pageerror"
    assert "alice@example.com" not in console_msgs[1]
    assert "topsecret99" not in console_msgs[1]

    timeline = out["timeline"]
    assert len(timeline) == 4
    offsets = [ev["offset_sec"] for ev in timeline]
    assert offsets == sorted(offsets)
    assert {ev["kind"] for ev in timeline} == {"http_error", "console_error", "pageerror"}
    assert all(ev["level"] == "ERROR" and ev["summary"] for ev in timeline)

    assert len(gcs_saved) == 1
    assert gcs_saved[0][0] == "recordings/run_9763245_output.json"
    assert gcs_saved[0][1]["telemetry"] == telemetry


def test_success_run_omits_failure_telemetry_and_preserves_legacy_schema(tmp_path: Path) -> None:
    """Successful runs do not append failure telemetry or timeline onto output JSON."""
    from webai_playwright.job_recorder import attach_page_telemetry, save_job_output

    page = FakeTelemetryPage()
    attach_page_telemetry(page)
    page.emit("response", FakeResponse(404, "https://app.example.com/favicon.ico"))
    page.emit("console", FakeConsoleMessage("error", "Non-fatal widget warning"))

    out_path = save_job_output(
        client_dir=tmp_path,
        run_id=44,
        result={"success": True, "summary": "Completed"},
        extracted_data=[{"a": 1}],
        page=page,
        success=True,
    )
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert set(out.keys()) == {
        "run_id",
        "saved_at",
        "result",
        "extracted_data",
        "error_traceback",
        "export_file",
    }


def test_pii_redaction_and_bounded_buffers(tmp_path: Path) -> None:
    """URLs/messages are PII-sanitized and truncated, and buffers respect max bounds."""
    from webai_playwright.job_recorder import (
        MAX_TELEMETRY_CONSOLE_ERRORS,
        MAX_TELEMETRY_HTTP_ERRORS,
        MAX_TELEMETRY_MSG_CHARS,
        MAX_TELEMETRY_TIMELINE_EVENTS,
        MAX_TELEMETRY_URL_CHARS,
        _sanitize_telemetry_message,
        _sanitize_telemetry_url,
        attach_page_telemetry,
        save_job_output,
    )

    long_path = "/api/" + ("segment/" * 60)
    sanitized_url = _sanitize_telemetry_url(f"https://u:p@example.com{long_path}?token=abc#sec")
    assert len(sanitized_url) <= MAX_TELEMETRY_URL_CHARS
    assert sanitized_url.endswith("...")
    assert "token=abc" not in sanitized_url
    assert "u:p@" not in sanitized_url
    assert _sanitize_telemetry_url("data:text/plain;base64,SGVsbG8=") == "data:[redacted]"

    long_msg = "Bearer secret_tok_123 email user@corp.io access_token=xyz " + ("X" * 700)
    sanitized_msg = _sanitize_telemetry_message(long_msg)
    assert len(sanitized_msg) <= MAX_TELEMETRY_MSG_CHARS
    assert sanitized_msg.endswith("...")
    assert "secret_tok_123" not in sanitized_msg
    assert "user@corp.io" not in sanitized_msg
    assert "xyz" not in sanitized_msg

    page = FakeTelemetryPage()
    attach_page_telemetry(page)
    for idx in range(MAX_TELEMETRY_HTTP_ERRORS + 15):
        page.emit("response", FakeResponse(500, f"https://example.com/err/{idx}"))
    for idx in range(MAX_TELEMETRY_CONSOLE_ERRORS + 15):
        page.emit("console", FakeConsoleMessage("error", f"Console failure #{idx}"))

    out_path = save_job_output(
        client_dir=tmp_path,
        run_id=77,
        result={"success": False},
        page=page,
        success=False,
    )
    out = json.loads(out_path.read_text(encoding="utf-8"))
    telemetry = out["telemetry"]
    assert len(telemetry["http_errors"]) == MAX_TELEMETRY_HTTP_ERRORS
    assert len(telemetry["console_errors"]) == MAX_TELEMETRY_CONSOLE_ERRORS
    assert telemetry["counts"]["dropped_http_errors"] == 15
    assert telemetry["counts"]["dropped_console_errors"] == 15
    assert len(out["timeline"]) == MAX_TELEMETRY_TIMELINE_EVENTS


def test_telemetry_resilience_and_listener_cleanup(tmp_path: Path) -> None:
    """Missing .on(), malformed events, and finalize_job_recording cleanup never crash."""
    from webai_playwright.job_recorder import (
        attach_page_telemetry,
        detach_page_telemetry,
        finalize_job_recording,
        save_job_output,
    )

    class MinimalPage:
        __extracted_data__ = None

    minimal = MinimalPage()
    assert attach_page_telemetry(minimal) is None
    detach_page_telemetry(minimal)
    out_path = save_job_output(
        client_dir=tmp_path,
        run_id=88,
        result={"success": False, "error": "no listeners"},
        page=minimal,
        success=False,
    )
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert "telemetry" not in out

    # Idempotent attachment and broken event payload resilience
    page = FakeTelemetryPage()
    c1 = attach_page_telemetry(page)
    c2 = attach_page_telemetry(page)
    assert c1 is c2
    assert len(page.listeners["response"]) == 1

    class BrokenResponse:
        @property
        def status(self) -> int:
            raise RuntimeError("broken response status")

    class BrokenConsole:
        type = "error"

        @property
        def text(self) -> str:
            raise AttributeError("broken console text")

    page.emit("response", BrokenResponse())
    page.emit("console", BrokenConsole())

    class FakeContext:
        async def close(self) -> None:
            return None

    saved = asyncio.run(
        finalize_job_recording(
            context=FakeContext(),
            page=page,
            recording_mode="screenshot_only",
            run_id=88,
            execution_id=None,
            success=False,
            client_dir=tmp_path,
            retention_days=7,
        )
    )
    assert saved == tmp_path / "recordings" / "run_88.png"
    assert saved.exists()
    assert page.listeners["response"] == []
    assert page.listeners["console"] == []
    assert page.listeners["pageerror"] == []


def test_run_autonomous_and_guided_runner_capture_telemetry_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """run_autonomous.main() and run_from_task_txt_guided.main() attach telemetry and persist failure diagnostics."""
    import importlib
    import webai_playwright  # noqa: F401
    import webai_playwright.job_recorder as job_rec
    import webai_playwright.skill_executor as skill_exec
    import webai_playwright.storage_adapter as storage_mod

    class FakeContext:
        def __init__(self, page: FakeTelemetryPage) -> None:
            self.page = page

        async def new_page(self) -> FakeTelemetryPage:
            return self.page

        async def close(self) -> None:
            return None

    class FakeBrowser:
        def __init__(self, page: FakeTelemetryPage) -> None:
            self.page = page

        async def new_context(self, **_kwargs: Any) -> FakeContext:
            return FakeContext(self.page)

        async def close(self) -> None:
            return None

    class FakeChromium:
        def __init__(self, page: FakeTelemetryPage) -> None:
            self.page = page

        async def launch(self, **_kwargs: Any) -> FakeBrowser:
            return FakeBrowser(self.page)

    class FakePlaywrightCM:
        def __init__(self, page: FakeTelemetryPage) -> None:
            self.chromium = FakeChromium(page)

        async def __aenter__(self) -> "FakePlaywrightCM":
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    # 1. run_autonomous.py failure path
    auto_page = FakeTelemetryPage()
    _ensure_playwright_stub(monkeypatch, FakePlaywrightCM(auto_page))
    import run_autonomous
    ai_mod = importlib.import_module("webai_playwright.ai")

    task_file = tmp_path / "generated_task.txt"
    task_file.write_text("Open https://example.com\nSubmit form\n", encoding="utf-8")
    (tmp_path / "recordings").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(run_autonomous, "CLIENT_DIR", tmp_path)
    monkeypatch.setattr(run_autonomous, "_resolve_task_file", lambda: task_file)
    monkeypatch.setattr(skill_exec, "resolve_headless_mode", lambda: True)
    monkeypatch.setattr(
        storage_mod,
        "get_storage_adapter",
        lambda **kw: storage_mod.StorageAdapter(backend="local", local_base_dir=tmp_path),
    )
    monkeypatch.setenv("WEBAI_NON_INTERACTIVE", "1")
    monkeypatch.setenv("WEBAI_RUN_ID", "801")
    monkeypatch.setenv("WEBAI_RECORDING_MODE", "screenshot_only")
    monkeypatch.setenv("WEBAI_RETENTION_DAYS", "7")

    async def failing_ai(*_args: Any, **_kwargs: Any) -> Dict[str, Any]:
        auto_page.emit("response", FakeResponse(503, "https://example.com/api/save", "Service Unavailable", method="POST"))
        auto_page.emit("console", FakeConsoleMessage("error", "Save endpoint returned 503"))
        return {"success": False, "error": "Submit failed"}

    monkeypatch.setattr(ai_mod, "ai", failing_ai)

    with pytest.raises(SystemExit) as exit_info:
        asyncio.run(run_autonomous.main())
    assert exit_info.value.code == 1

    auto_out = json.loads((tmp_path / "recordings" / "run_801_output.json").read_text(encoding="utf-8"))
    assert auto_out["telemetry"]["http_errors"][0]["status"] == 503
    assert auto_out["telemetry"]["console_errors"][0]["message"] == "Save endpoint returned 503"
    assert len(auto_out["timeline"]) == 2
    assert (tmp_path / "recordings" / "run_801.png").exists()

    # 2. run_from_task_txt_guided.py exception path
    guided_dir = tmp_path / "guided"
    guided_dir.mkdir(parents=True, exist_ok=True)
    (guided_dir / "generated_task.txt").write_text("Open https://example.com\nClick Save\n", encoding="utf-8")
    (guided_dir / "recorded_steps.json").write_text("[]", encoding="utf-8")
    monkeypatch.chdir(guided_dir)

    guided_page = FakeTelemetryPage()
    _ensure_playwright_stub(monkeypatch, FakePlaywrightCM(guided_page))
    import run_from_task_txt_guided

    monkeypatch.setattr(run_from_task_txt_guided, "PROJECT_ROOT", guided_dir)
    monkeypatch.setenv("WEBAI_RUN_ID", "802")

    async def exploding_guided_ai(*_args: Any, **_kwargs: Any) -> Dict[str, Any]:
        guided_page.emit("response", FakeResponse(401, "https://example.com/auth?token=abc", "Unauthorized"))
        guided_page.emit("pageerror", RuntimeError("Auth state expired"))
        raise RuntimeError("Guided playback failed")

    monkeypatch.setattr(run_from_task_txt_guided, "ai", exploding_guided_ai)

    with pytest.raises(RuntimeError, match="Guided playback failed"):
        asyncio.run(run_from_task_txt_guided.main())

    guided_out = json.loads((guided_dir / "recordings" / "run_802_output.json").read_text(encoding="utf-8"))
    assert guided_out["telemetry"]["http_errors"][0]["status"] == 401
    assert guided_out["telemetry"]["http_errors"][0]["url"] == "https://example.com/auth"
    assert guided_out["telemetry"]["console_errors"][0]["source"] == "pageerror"
    assert len(guided_out["timeline"]) == 2
    assert (guided_dir / "recordings" / "run_802.png").exists()
