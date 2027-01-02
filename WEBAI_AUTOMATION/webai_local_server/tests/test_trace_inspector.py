"""
TDVC Unit & Live-Chromium Tests for Playwright Trace Inspection & Video Chapters
(``webai_playwright.trace_inspector``):
- Synthetic Playwright ``trace.zip`` inspection across ``*.trace``, ``*.network``,
  ``*.ndjson``, ``*.jsonl``, and ``*.json`` members (while ignoring ``resources/*``)
- Action pairing (``before``/``after`` by ``callId`` + standalone ``action``),
  error extraction (``console`` error/warning, ``pageError``/``error``, failed actions),
  and network extraction (``resource-snapshot`` & network entries, ``failed`` flag)
- ``filter_type`` (case-insensitive ``None | actions | errors | network``), ``limit``,
  and full ``summary`` counts
- Path containment (``allowed_roots``, ``WEBAI_EXPORT_ROOT``, ``<CLIENT_DIR>/recordings``),
  null bytes, ``..`` traversal, directories, missing files, corrupt zips, and
  uncompressed ``max_bytes`` zip-bomb guardrails
- Video chapter markers (``record_video_chapter``, ``get_video_chapters``, monotonic
  elapsed timestamps, 500-chapter cap, defensive copy isolation)
- CLI ``main(argv)`` entrypoint (``--filter``, ``--limit``, ``--json``, human output,
  and error exit codes)
- Real headless Chromium ``context.tracing`` ``trace.zip`` inspection.
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest
from playwright.async_api import async_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import trace_inspector  # noqa: E402


def _write_trace_zip(zip_path: Path, members: Dict[str, Any]) -> Path:
    """Create a zip archive from ``{member_name: str | bytes | list[dict]}``."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in members.items():
            if isinstance(content, list):
                payload = "\n".join(json.dumps(item) for item in content) + "\n"
                zf.writestr(name, payload.encode("utf-8"))
            elif isinstance(content, bytes):
                zf.writestr(name, content)
            else:
                zf.writestr(name, str(content).encode("utf-8"))
    return zip_path


def _sample_synthetic_members() -> Dict[str, Any]:
    """Build a synthetic trace zip covering actions, errors, network, and resources."""
    trace_events: List[Dict[str, Any]] = [
        {"type": "context-options", "browserName": "chromium"},
        {
            "type": "before",
            "callId": "call@1",
            "apiName": "page.goto",
            "method": "goto",
            "params": {"url": "https://app.example.test/login"},
            "startTime": 100.0,
        },
        {"type": "after", "callId": "call@1", "endTime": 165.25},
        {
            "type": "before",
            "callId": "call@2",
            "title": "Click Sign In",
            "method": "click",
            "params": {"selector": "#signin"},
            "startTime": 200.0,
        },
        {
            "type": "after",
            "callId": "call@2",
            "endTime": 240.5,
            "error": {"message": "Element is not visible"},
        },
        {
            "type": "action",
            "callId": "act@3",
            "apiName": "locator.fill",
            "url": "https://app.example.test/login",
            "startTime": 250.0,
            "endTime": 262.0,
        },
        {
            "type": "console",
            "level": "log",
            "message": "Debug init message should be ignored",
            "time": 265.0,
        },
        {
            "type": "console",
            "level": "error",
            "message": "Uncaught TypeError in bundle",
            "time": 270.0,
        },
        {
            "type": "console",
            "messageType": "warning",
            "text": "Deprecated API usage",
            "time": 280.0,
        },
        {
            "type": "pageError",
            "error": {"message": "ReferenceError: x is not defined"},
            "time": 290.0,
        },
        {
            "type": "error",
            "message": "Top-level trace error",
            "time": 300.0,
        },
    ]

    network_events: List[Dict[str, Any]] = [
        {
            "type": "resource-snapshot",
            "snapshot": {
                "time": 12.5,
                "request": {
                    "method": "GET",
                    "url": "https://app.example.test/login",
                },
                "response": {"status": 200, "statusText": "OK"},
            },
        },
        {
            "type": "resource-snapshot",
            "snapshot": {
                "time": 44.0,
                "request": {
                    "method": "POST",
                    "url": "https://app.example.test/api/auth",
                },
                "response": {"status": 500, "statusText": "Internal Server Error"},
            },
        },
        {
            "type": "resource-snapshot",
            "snapshot": {
                "time": -1,
                "request": {
                    "method": "GET",
                    "url": "https://app.example.test/api/timeout",
                },
                "response": {
                    "status": -1,
                    "_failureText": "net::ERR_CONNECTION_REFUSED",
                },
            },
        },
        {
            "type": "network",
            "url": "https://app.example.test/api/rate-limited",
            "method": "GET",
            "status": 429,
            "duration_ms": 18.2,
        },
    ]

    extra_ndjson = [
        {
            "type": "action",
            "callId": "act@4",
            "method": "waitForSelector",
            "startTime": 310.0,
            "endTime": 350.0,
        }
    ]

    # Cached response blob under resources/ must NOT be parsed as trace events
    cached_api_resource = {"type": "error", "message": "API payload body, not a trace event"}

    return {
        "trace.trace": trace_events,
        "trace.network": network_events,
        "extra.ndjson": extra_ndjson,
        "resources/abc123.json": json.dumps(cached_api_resource),
    }


def test_inspect_synthetic_trace_zip_all_buckets_and_summary(tmp_path: Path) -> None:
    """inspect_trace_zip parses actions, errors, network, and computes full summary."""
    zip_path = _write_trace_zip(tmp_path / "run.zip", _sample_synthetic_members())

    res = trace_inspector.inspect_trace_zip(zip_path, allowed_roots=[tmp_path])
    assert res["ok"] is True
    assert Path(res["path"]) == zip_path.resolve()
    assert res["filter"] is None

    summary = res["summary"]
    assert summary["total_actions"] == 4
    assert summary["total_errors"] == 5  # 2 console (error+warn) + pageError + error + 1 failed action
    assert summary["total_network"] == 4
    assert summary["failed_network"] == 3  # 500 + ERR_CONNECTION_REFUSED + 429
    assert summary["duration_ms"] == pytest.approx(250.0, rel=1e-3)  # 350.0 - 100.0

    actions = res["actions"]
    assert len(actions) == 4
    assert actions[0]["apiName"] == "page.goto"
    assert actions[0]["url"] == "https://app.example.test/login"
    assert actions[0]["duration_ms"] == pytest.approx(65.25, rel=1e-3)
    assert actions[0]["error"] is None

    assert actions[1]["title"] == "Click Sign In"
    assert actions[1]["method"] == "click"
    assert actions[1]["duration_ms"] == pytest.approx(40.5, rel=1e-3)
    assert "Element is not visible" in str(actions[1]["error"])

    errors = res["errors"]
    assert len(errors) == 5
    error_messages = " | ".join(str(e.get("message", "")) for e in errors)
    assert "Uncaught TypeError in bundle" in error_messages
    assert "Deprecated API usage" in error_messages
    assert "ReferenceError: x is not defined" in error_messages
    assert "Top-level trace error" in error_messages
    assert "Element is not visible" in error_messages
    assert "Debug init message" not in error_messages
    assert "API payload body" not in error_messages

    network = res["network"]
    assert len(network) == 4
    assert network[0]["url"] == "https://app.example.test/login"
    assert network[0]["method"] == "GET"
    assert network[0]["status"] == 200
    assert network[0]["duration_ms"] == pytest.approx(12.5, rel=1e-3)
    assert network[0]["failed"] is False

    assert network[1]["status"] == 500
    assert network[1]["failed"] is True

    assert network[2]["failed"] is True
    assert network[2]["duration_ms"] is None
    assert "ERR_CONNECTION_REFUSED" in str(network[2].get("error", ""))

    assert network[3]["status"] == 429
    assert network[3]["failed"] is True


@pytest.mark.parametrize(
    ("raw_filter", "expected_filter", "populated_key"),
    [
        ("actions", "actions", "actions"),
        ("ERRORS", "errors", "errors"),
        (" Network ", "network", "network"),
    ],
)
def test_inspect_trace_zip_filters_and_limits(
    tmp_path: Path,
    raw_filter: str,
    expected_filter: str,
    populated_key: str,
) -> None:
    """filter_type isolates the requested bucket while preserving summary totals and limit."""
    zip_path = _write_trace_zip(tmp_path / "filtered.zip", _sample_synthetic_members())

    res = trace_inspector.inspect_trace_zip(
        zip_path,
        filter_type=raw_filter,
        limit=2,
        allowed_roots=[tmp_path],
    )
    assert res["ok"] is True
    assert res["filter"] == expected_filter
    assert len(res[populated_key]) == 2
    for key in ("actions", "errors", "network"):
        if key != populated_key:
            assert res[key] == []

    # Summary must reflect full totals, unaffected by filter_type or limit
    assert res["summary"]["total_actions"] == 4
    assert res["summary"]["total_errors"] == 5
    assert res["summary"]["total_network"] == 4
    assert res["summary"]["failed_network"] == 3


def test_inspect_trace_zip_parses_jsonl_json_and_skips_malformed_lines(
    tmp_path: Path,
) -> None:
    """Supports .jsonl/.json NDJSON members and skips corrupt lines gracefully."""
    zip_path = _write_trace_zip(
        tmp_path / "mixed.zip",
        {
            "events.jsonl": '{"type": "action", "apiName": "page.reload", "startTime": 10, "endTime": 25}\n{corrupt json\n',
            "net.json": json.dumps(
                [
                    {
                        "type": "network",
                        "url": "https://example.test/ok",
                        "method": "GET",
                        "status": 204,
                        "duration_ms": 5.0,
                    },
                    {
                        "type": "network",
                        "url": "https://example.test/fail",
                        "method": "POST",
                        "error": "socket hang up",
                    },
                ]
            ),
        },
    )
    res = trace_inspector.inspect_trace_zip(zip_path, allowed_roots=[tmp_path])
    assert res["ok"] is True
    assert res["summary"]["total_actions"] == 1
    assert res["summary"]["total_network"] == 2
    assert res["summary"]["failed_network"] == 1
    assert res["network"][1]["failed"] is True


def test_inspect_trace_zip_invalid_params_and_security_guardrails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rejects bad params, path traversal, null bytes, dirs, missing files, bad zips, and zip bombs."""
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    export_root = (tmp_path / "exports").resolve()
    export_root.mkdir()
    outside_dir = (tmp_path / "outside").resolve()
    outside_dir.mkdir()
    valid_zip = _write_trace_zip(export_root / "valid.zip", _sample_synthetic_members())
    outside_zip = _write_trace_zip(outside_dir / "secret.zip", _sample_synthetic_members())

    # Invalid filter_type / limit / max_bytes
    for bad_filter in ("", "   ", "console", "unknown", 123):
        bad = trace_inspector.inspect_trace_zip(
            valid_zip,
            filter_type=bad_filter,  # type: ignore[arg-type]
            allowed_roots=[export_root],
        )
        assert bad["ok"] is False
        assert bad["error"]

    for bad_limit in (0, -5, True, False, 1.5, "10"):
        bad = trace_inspector.inspect_trace_zip(
            valid_zip,
            limit=bad_limit,  # type: ignore[arg-type]
            allowed_roots=[export_root],
        )
        assert bad["ok"] is False
        assert bad["error"]

    for bad_max in (0, -1, True, "100"):
        bad = trace_inspector.inspect_trace_zip(
            valid_zip,
            allowed_roots=[export_root],
            max_bytes=bad_max,  # type: ignore[arg-type]
        )
        assert bad["ok"] is False
        assert bad["error"]

    # Path containment & invalid path checks
    sub_dir = export_root / "nested_dir"
    sub_dir.mkdir()
    for bad_path in (
        "",
        "   ",
        "bad\x00trace.zip",
        ".",
        "..",
        "nested_dir/",
        sub_dir,
        export_root,
        "../outside/secret.zip",
        "nested_dir/../../outside/secret.zip",
        outside_zip,
        export_root / "does_not_exist.zip",
    ):
        err = trace_inspector.inspect_trace_zip(bad_path, allowed_roots=[export_root])
        assert err["ok"] is False, f"Expected failure for {bad_path!r}"
        assert err["error"]

    # Bad / corrupt zip file
    corrupt_zip = export_root / "corrupt.zip"
    corrupt_zip.write_bytes(b"definitely-not-a-zip-archive")
    bad_zip_res = trace_inspector.inspect_trace_zip(corrupt_zip, allowed_roots=[export_root])
    assert bad_zip_res["ok"] is False
    assert bad_zip_res["error"]

    # Oversized uncompressed trace file > max_bytes (zip bomb guard)
    big_line = json.dumps({"type": "action", "apiName": "page.click", "padding": "A" * 4096})
    bomb_zip = _write_trace_zip(
        export_root / "bomb.zip",
        {"trace.trace": (big_line + "\n") * 10},
    )
    bomb_res = trace_inspector.inspect_trace_zip(
        bomb_zip,
        allowed_roots=[export_root],
        max_bytes=1024,
    )
    assert bomb_res["ok"] is False
    assert "max_bytes" in bomb_res["error"].lower() or "size" in bomb_res["error"].lower() or "large" in bomb_res["error"].lower()


def test_inspect_trace_zip_env_root_and_default_export_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Respects WEBAI_EXPORT_ROOT and falls back to <CLIENT_DIR>/recordings."""
    expected_default = (REPO_ROOT / "webai_playwright_python" / "recordings").resolve(strict=False)
    assert trace_inspector.DEFAULT_EXPORT_DIR == expected_default

    env_root = (tmp_path / "env_recordings").resolve()
    outside = _write_trace_zip(tmp_path / "outside.zip", _sample_synthetic_members())
    inside = _write_trace_zip(env_root / "sub" / "run.zip", _sample_synthetic_members())
    monkeypatch.setenv("WEBAI_EXPORT_ROOT", str(env_root))

    blocked = trace_inspector.inspect_trace_zip(outside)
    assert blocked["ok"] is False

    allowed = trace_inspector.inspect_trace_zip("sub/run.zip")
    assert allowed["ok"] is True
    assert Path(allowed["path"]) == inside.resolve()

    # Fallback to patched DEFAULT_EXPORT_DIR when WEBAI_EXPORT_ROOT is unset
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    default_dir = (tmp_path / "default_recordings").resolve()
    default_zip = _write_trace_zip(default_dir / "trace.zip", _sample_synthetic_members())
    monkeypatch.setattr(trace_inspector, "DEFAULT_EXPORT_DIR", default_dir)

    default_res = trace_inspector.inspect_trace_zip("trace.zip")
    assert default_res["ok"] is True
    assert Path(default_res["path"]) == default_zip.resolve()


# ---------------------------------------------------------------------------
# Video Chapter Markers
# ---------------------------------------------------------------------------


def test_video_chapter_markers_record_get_cap_and_validation() -> None:
    """record_video_chapter & get_video_chapters manage page._webai_video_chapters safely."""

    class DummyPage:
        pass

    page = DummyPage()

    # Unset -> []
    assert trace_inspector.get_video_chapters(None) == []
    assert trace_inspector.get_video_chapters(page) == []

    # Invalid inputs fail cleanly
    assert trace_inspector.record_video_chapter(None, "Intro")["ok"] is False
    for bad_title in ("", "   ", None, 123):
        res = trace_inspector.record_video_chapter(page, bad_title)  # type: ignore[arg-type]
        assert res["ok"] is False
    for bad_ts in (-1, -0.01, float("nan"), float("inf"), True, "100"):
        res = trace_inspector.record_video_chapter(
            page,
            "Step",
            timestamp_ms=bad_ts,  # type: ignore[arg-type]
        )
        assert res["ok"] is False
    assert trace_inspector.record_video_chapter(page, "Step", category=99)["ok"] is False  # type: ignore[arg-type]
    assert trace_inspector.record_video_chapter(page, "Step", metadata=["bad"])["ok"] is False  # type: ignore[arg-type]
    assert trace_inspector.get_video_chapters(page) == []

    # Auto-initialized monotonic timestamp on first call
    r1 = trace_inspector.record_video_chapter(
        page,
        "  Login Page Loaded  ",
        category="navigation",
        metadata={"step": 1},
    )
    assert r1["ok"] is True
    assert r1["count"] == 1
    assert r1["chapter"]["title"] == "Login Page Loaded"
    assert r1["chapter"]["category"] == "navigation"
    assert r1["chapter"]["metadata"] == {"step": 1}
    assert r1["chapter"]["timestamp_ms"] >= 0.0
    assert isinstance(getattr(page, "_webai_chapter_t0_mono", None), float)

    time.sleep(0.015)
    r2 = trace_inspector.record_video_chapter(page, "Submitted Form")
    assert r2["ok"] is True
    assert r2["count"] == 2
    assert r2["chapter"]["timestamp_ms"] >= r1["chapter"]["timestamp_ms"]

    # Explicit timestamp_ms
    r3 = trace_inspector.record_video_chapter(page, "Explicit Marker", timestamp_ms=1234.5)
    assert r3["ok"] is True
    assert r3["count"] == 3
    assert r3["chapter"]["timestamp_ms"] == pytest.approx(1234.5)

    # Returned list and dicts are defensive copies
    chapters = trace_inspector.get_video_chapters(page)
    assert len(chapters) == 3
    chapters[0]["title"] = "MUTATED"
    chapters[0]["metadata"]["step"] = 999
    chapters.append({"title": "INJECTED"})

    fresh = trace_inspector.get_video_chapters(page)
    assert len(fresh) == 3
    assert fresh[0]["title"] == "Login Page Loaded"
    assert fresh[0]["metadata"]["step"] == 1

    # Unconfigured MagicMock should degrade cleanly on get_video_chapters
    assert trace_inspector.get_video_chapters(MagicMock()) == []

    # Cap at 500 chapters safely
    cap_page = DummyPage()
    for idx in range(515):
        cap_res = trace_inspector.record_video_chapter(
            cap_page,
            f"Chapter {idx}",
            timestamp_ms=float(idx * 10),
        )
        assert cap_res["ok"] is True
        assert cap_res["count"] <= 500
    stored = trace_inspector.get_video_chapters(cap_page)
    assert len(stored) == 500
    assert stored[-1]["title"] == "Chapter 514"


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def test_cli_main_entrypoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """main() supports <trace_path> [--filter ...] [--limit ...] [--json] and failure codes."""
    monkeypatch.setenv("WEBAI_EXPORT_ROOT", str(tmp_path))
    trace_zip = _write_trace_zip(tmp_path / "cli_trace.zip", _sample_synthetic_members())

    # 1. JSON mode with --filter and --limit
    rc_json = trace_inspector.main(
        [str(trace_zip), "--filter", "errors", "--limit", "2", "--json"]
    )
    assert rc_json == 0
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["ok"] is True
    assert out_json["filter"] == "errors"
    assert len(out_json["errors"]) == 2
    assert out_json["actions"] == []
    assert out_json["network"] == []
    assert out_json["summary"]["total_errors"] == 5

    # 2. Human-readable mode
    rc_human = trace_inspector.main([str(trace_zip), "--filter", "network", "--limit", "3"])
    assert rc_human == 0
    out_human = capsys.readouterr().out
    assert "network" in out_human.lower()
    assert "https://app.example.test" in out_human

    # 3. Error exit codes (missing file, traversal, bad filter, bad limit)
    assert trace_inspector.main([str(tmp_path / "missing.zip")]) != 0
    assert trace_inspector.main(["../escape.zip"]) != 0
    assert trace_inspector.main([str(trace_zip), "--filter", "invalid"]) != 0
    assert trace_inspector.main([str(trace_zip), "--limit", "0"]) != 0
    capsys.readouterr()


# ---------------------------------------------------------------------------
# Real Playwright context.tracing Integration (Headless Chromium)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_live_chromium_context_tracing_inspection(tmp_path: Path) -> None:
    """Capture a real Playwright trace.zip in headless Chromium and inspect it."""

    class _TraceBenchHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/api/ok":
                body = b'{"status":"ok"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/fail":
                body = b'{"error":"server_boom"}'
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                html = (
                    b"<!doctype html><html><body>"
                    b"<button id='trigger' onclick=\"console.error('live_console_err'); "
                    b"console.warn('live_console_warn'); throw new Error('live_page_err');\">"
                    b"Trigger</button>"
                    b"<script>"
                    b"window.__netDone = Promise.all(["
                    b"fetch('/api/ok').then(r => r.text()),"
                    b"fetch('/api/fail').then(r => r.text())"
                    b"]);"
                    b"</script>"
                    b"</body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _TraceBenchHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    trace_zip = (tmp_path / "live_playwright_trace.zip").resolve()

    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context()
            await context.tracing.start(screenshots=False, snapshots=True, sources=False)
            page = await context.new_page()
            await page.goto(f"http://127.0.0.1:{port}/")
            await page.evaluate("() => window.__netDone")
            await page.click("#trigger")
            try:
                await page.click("#missing-selector", timeout=150)
            except Exception:
                pass
            await context.tracing.stop(path=str(trace_zip))
            await browser.close()
    finally:
        server.shutdown()
        server.server_close()

    assert trace_zip.is_file()

    inspected = trace_inspector.inspect_trace_zip(
        trace_zip,
        limit=50,
        allowed_roots=[tmp_path],
    )
    assert inspected["ok"] is True
    summary = inspected["summary"]
    assert summary["total_actions"] >= 4
    assert summary["total_errors"] >= 4
    assert summary["total_network"] >= 3
    assert summary["failed_network"] >= 1
    assert summary["duration_ms"] > 0.0

    action_names = [str(a.get("apiName") or a.get("method") or "") for a in inspected["actions"]]
    assert any("goto" in name for name in action_names)
    assert any("click" in name for name in action_names)
    assert any(a.get("error") for a in inspected["actions"])

    error_text = " | ".join(str(e.get("message") or "") for e in inspected["errors"])
    assert "live_console_err" in error_text
    assert "live_console_warn" in error_text
    assert "live_page_err" in error_text
    assert "150ms" in error_text or "Timeout" in error_text

    urls_by_status = {str(n.get("url")): n for n in inspected["network"]}
    assert any(u.endswith("/api/ok") and n["status"] == 200 and n["failed"] is False for u, n in urls_by_status.items())
    assert any(u.endswith("/api/fail") and n["status"] == 500 and n["failed"] is True for u, n in urls_by_status.items())
